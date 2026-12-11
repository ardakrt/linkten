"""Private, temporary delivery of Linkten downloads through OCI Object Storage."""
import json
import os
import socket
import threading
import time
from uuid import uuid4


class OciOperationError(Exception):
    def __init__(self, code, status):
        super().__init__(code)
        self.code = code
        self.status = status


class OciDownloads:
    # A reused job can be the last live reference to its source object.
    # Keep the owner's private deadline separate from public link retention.
    _SHARED_OBJECTS = (
        "SELECT COALESCE(r.source_job_id, s.job_id) AS object_id, MAX(s.expires_at) AS until_ts "
        "FROM share_links s LEFT JOIN oci_job_refs r ON r.job_id=s.job_id "
        "WHERE s.revoked=0 AND s.expires_at>? GROUP BY COALESCE(r.source_job_id, s.job_id)"
    )

    def __init__(self, state, bucket, max_bytes, logger, socket_path='/run/akis-oci-downloads/oci.sock'):
        self.state = state
        self.bucket = bucket
        self.max_bytes = max_bytes
        self.logger = logger
        self.socket_path = socket_path
        self._link_lock = threading.Lock()
        self._transfer_lock = threading.Lock()
        self._uploading = set()
        try:
            self._max_inflight_remote = max(1, int(os.environ.get('OCI_MAX_INFLIGHT_REMOTE', '6')))
        except ValueError:
            self._max_inflight_remote = 6
        try:
            self._remote_reserve_bytes = max(1, int(os.environ.get('OCI_REMOTE_RESERVE_BYTES', str(512 * 1024 * 1024))))
        except ValueError:
            self._remote_reserve_bytes = 512 * 1024 * 1024
        with self.state.db() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS oci_downloads (
                    name TEXT PRIMARY KEY, bucket TEXT NOT NULL, job_id TEXT NOT NULL,
                    bytes INTEGER NOT NULL, expires REAL NOT NULL, uploaded INTEGER NOT NULL DEFAULT 0,
                    par_id TEXT, access_uri TEXT
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS oci_job_refs (
                    job_id TEXT PRIMARY KEY,
                    source_job_id TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS oci_pending_par_deletes (
                    par_id TEXT PRIMARY KEY,
                    created REAL NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS oci_read_pars (
                    par_id TEXT PRIMARY KEY,
                    bucket TEXT NOT NULL,
                    job_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    access_uri TEXT NOT NULL,
                    expires REAL NOT NULL,
                    scope TEXT NOT NULL DEFAULT 'share'
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS oci_downloads_job ON oci_downloads(bucket, job_id)")
            db.execute("CREATE INDEX IF NOT EXISTS oci_downloads_expires ON oci_downloads(bucket, expires)")
            db.execute("CREATE INDEX IF NOT EXISTS oci_job_refs_source ON oci_job_refs(source_job_id)")
            db.execute("CREATE INDEX IF NOT EXISTS oci_read_pars_job ON oci_read_pars(bucket, job_id)")
            db.execute("CREATE INDEX IF NOT EXISTS oci_read_pars_expires ON oci_read_pars(bucket, expires)")

    def enabled(self):
        return bool(self.bucket)

    def stats(self):
        """Return read-only summary metrics of OCI Object Storage usage and state."""
        now = time.time()
        max_b = int(self.max_bytes or 0)
        if not self.enabled():
            return {
                'enabled': False,
                'bucket': None,
                'used_bytes': 0,
                'max_bytes': max_b,
                'used_pct': 0.0,
                'object_count': 0,
                'inflight_count': 0,
                'active_refs': 0,
                'pending_par_deletes': 0,
            }
        try:
            with self.state.db() as db:
                row = db.execute(
                    "SELECT COALESCE(SUM(bytes), 0), "
                    "COALESCE(SUM(CASE WHEN uploaded=1 THEN 1 ELSE 0 END), 0), "
                    "COALESCE(SUM(CASE WHEN uploaded=0 AND expires>? THEN 1 ELSE 0 END), 0) "
                    "FROM oci_downloads WHERE bucket=?",
                    (now, self.bucket),
                ).fetchone()
                used_bytes = int(row[0] or 0) if row else 0
                object_count = int(row[1] or 0) if row else 0
                db_inflight = int(row[2] or 0) if row else 0
                active_refs = int(db.execute("SELECT COUNT(*) FROM oci_job_refs").fetchone()[0] or 0)
                pending_par_deletes = int(
                    db.execute("SELECT COUNT(*) FROM oci_pending_par_deletes").fetchone()[0] or 0
                )
            with self._transfer_lock:
                mem_inflight = len(self._uploading)
            inflight_count = max(db_inflight, mem_inflight)
            used_pct = round((100.0 * used_bytes) / max_b, 1) if max_b > 0 else 0.0
            return {
                'enabled': True,
                'bucket': self.bucket,
                'used_bytes': used_bytes,
                'max_bytes': max_b,
                'used_pct': used_pct,
                'object_count': object_count,
                'inflight_count': inflight_count,
                'active_refs': active_refs,
                'pending_par_deletes': pending_par_deletes,
            }
        except Exception as error:
            self._report("stats", error)
            return {
                'enabled': True,
                'bucket': self.bucket,
                'used_bytes': 0,
                'max_bytes': max_b,
                'used_pct': 0.0,
                'object_count': 0,
                'inflight_count': 0,
                'active_refs': 0,
                'pending_par_deletes': 0,
            }

    def has_object(self, job_id):
        """Return True if an active uploaded OCI object exists for job_id."""
        if not self.enabled() or not job_id:
            return False
        try:
            with self.state.db() as db:
                row = db.execute(
                    "SELECT 1 FROM oci_downloads WHERE bucket=? AND job_id=? AND uploaded=1 AND expires>? LIMIT 1",
                    (self.bucket, job_id, time.time()),
                ).fetchone()
            return row is not None
        except Exception:
            return False

    def register_ref(self, job_id, source_job_id):
        """Track a reused job reference so the shared OCI object is not purged while active."""
        if not job_id or not source_job_id or job_id == source_job_id:
            return
        try:
            with self.state.db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO oci_job_refs (job_id, source_job_id) VALUES (?,?)",
                    (job_id, source_job_id),
                )
        except Exception as error:
            self._report("register ref", error)

    def _call(self, action, *, fd=None, **details):
        payload = json.dumps(dict(action=action, bucket=self.bucket, **details)).encode() + b'\n'
        with socket.socket(socket.AF_UNIX) as conn:
            conn.settimeout(135 if fd is not None else 15)
            conn.connect(self.socket_path)
            if fd is not None:
                sent = socket.send_fds(conn, [payload], [fd])
                conn.sendall(payload[sent:])
            else:
                conn.sendall(payload)
            with conn.makefile('rb') as response:
                result = json.loads(response.readline(8192))
        if 'error' in result:
            raise OciOperationError(result['error'], result.get('status'))
        return result

    def _report(self, operation, error):
        # OCI errors may include URLs or other authentication details.
        self.logger.warning("OCI downloads %s failed (%s, status=%s)",
                            operation, type(error).__name__, getattr(error, "status", None))

    def upload(self, job_id, path, expires, content_type, disposition):
        name = f"akis/{uuid4().hex}/{path.name}"
        try:
            size = path.stat().st_size
            if size <= 0 or size > self.max_bytes or time.time() >= expires:
                return False
            with self._transfer_lock:
                with self.state.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    used, = db.execute(
                        "SELECT COALESCE(SUM(bytes), 0) FROM oci_downloads WHERE bucket=?",
                        (self.bucket,),
                    ).fetchone()
                    if used + size > self.max_bytes:
                        return False
                    db.execute("INSERT INTO oci_downloads (name,bucket,job_id,bytes,expires) VALUES (?,?,?,?,?)",
                               (name, self.bucket, job_id, size, expires))
                self._uploading.add(name)
            succeeded = False
            try:
                with path.open("rb") as stream:
                    self._call('upload', fd=stream.fileno(), name=name, size=size,
                               content_type=content_type, disposition=disposition)
                with self.state.db() as db:
                    db.execute("UPDATE oci_downloads SET uploaded=1 WHERE name=?", (name,))
                succeeded = True
                return True
            finally:
                if not succeeded:
                    try:
                        self._delete('delete_object', name, 'ObjectNotFound')
                    except Exception:
                        pass
                    try:
                        with self.state.db() as db:
                            db.execute("DELETE FROM oci_downloads WHERE name=? AND uploaded=0", (name,))
                    except Exception:
                        pass
                with self._transfer_lock:
                    self._uploading.discard(name)
        except Exception as error:
            self._report("upload", error)
            return False

    def download_url(self, job_id, expires, *, ttl_s=None):
        try:
            now = time.time()
            with self._link_lock:
                if ttl_s is not None:
                    ttl_val = float(ttl_s)
                    if ttl_val <= 0:
                        return None
                    with self.state.db() as db:
                        item = db.execute(
                            "SELECT d.name, MAX(d.expires, COALESCE(p.until_ts, 0)) "
                            "FROM oci_downloads d LEFT JOIN (" + self._SHARED_OBJECTS + ") p ON p.object_id=d.job_id "
                            "WHERE d.bucket=? AND d.job_id=? AND d.uploaded=1 "
                            "AND (d.expires>? OR p.until_ts IS NOT NULL) ORDER BY d.rowid DESC LIMIT 1",
                            (now, self.bucket, job_id, now),
                        ).fetchone()
                        if item is None:
                            return None
                        name, obj_expires = item
                        max_exp = min(float(obj_expires), float(expires) if expires else float(obj_expires))
                        if max_exp <= now:
                            return None
                        reuse_floor = now + min(60.0, ttl_val * 0.5)
                        cached_share = db.execute(
                            "SELECT access_uri FROM oci_read_pars WHERE bucket=? AND job_id=? AND name=? "
                            "AND scope='share' AND expires>? AND expires<=? ORDER BY expires DESC LIMIT 1",
                            (self.bucket, job_id, name, reuse_floor, max_exp),
                        ).fetchone()
                    if cached_share is not None:
                        return cached_share[0]
                    par_expires = min(max_exp, now + ttl_val)
                    if par_expires <= now:
                        return None
                    par = self._call('link', name=name, expires=par_expires)
                    access_uri = par['url']
                    with self.state.db() as db:
                        db.execute(
                            "INSERT OR REPLACE INTO oci_read_pars (par_id, bucket, job_id, name, access_uri, expires, scope) "
                            "VALUES (?,?,?,?,?,?,?)",
                            (par['id'], self.bucket, job_id, name, access_uri, par_expires, 'share'),
                        )
                    return access_uri
                with self.state.db() as db:
                    item = db.execute(
                        "SELECT name, access_uri FROM oci_downloads WHERE bucket=? AND job_id=? "
                        "AND expires=? AND expires>? AND uploaded=1 ORDER BY rowid DESC LIMIT 1",
                        (self.bucket, job_id, expires, now),
                    ).fetchone()
                if item is None:
                    return None
                name, access_uri = item
                if access_uri is None:
                    par = self._call('link', name=name, expires=expires)
                    access_uri = par['url']
                    with self.state.db() as db:
                        db.execute("UPDATE oci_downloads SET par_id=?, access_uri=? WHERE name=?",
                                   (par['id'], access_uri, name))
                return access_uri
        except Exception as error:
            self._report("download link", error)
            return None

    def share_download_url(self, job_id, expires, *, ttl_s=300):
        """Mint or reuse a short-lived (default 5-minute) read PAR for public share redirects."""
        return self.download_url(job_id, expires, ttl_s=ttl_s)

    _ALLOWED_MEDIA_CONTENT_TYPES = frozenset((
        'video/mp4', 'audio/mpeg', 'audio/mp4', 'audio/ogg', 'audio/flac',
        'audio/wav', 'audio/x-wav', 'image/gif', 'image/webp',
        'application/octet-stream',
    ))

    def revoke_read_par(self, job_id):
        """Immediately invalidate cached read PAR(s) for job_id (and any reused source_job_id) and delete them in OCI."""
        if not self.enabled() or not job_id:
            return False
        par_ids = []
        try:
            with self._link_lock:
                with self.state.db() as db:
                    target_ids = [job_id]
                    ref_row = db.execute(
                        "SELECT source_job_id FROM oci_job_refs WHERE job_id=?",
                        (job_id,),
                    ).fetchone()
                    if ref_row and ref_row[0] and ref_row[0] not in target_ids:
                        target_ids.append(ref_row[0])
                    placeholders = ','.join('?' for _ in target_ids)
                    rows = db.execute(
                        f"SELECT name, par_id FROM oci_downloads WHERE bucket=? AND job_id IN ({placeholders}) "
                        "AND uploaded=1 AND (par_id IS NOT NULL OR access_uri IS NOT NULL)",
                        (self.bucket, *target_ids),
                    ).fetchall()
                    for name, pid in rows:
                        if pid:
                            par_ids.append(pid)
                        db.execute("UPDATE oci_downloads SET par_id=NULL, access_uri=NULL WHERE name=?", (name,))
                    share_rows = db.execute(
                        f"SELECT par_id FROM oci_read_pars WHERE bucket=? AND job_id IN ({placeholders})",
                        (self.bucket, *target_ids),
                    ).fetchall()
                    for (pid,) in share_rows:
                        if pid:
                            par_ids.append(pid)
                    db.execute(
                        f"DELETE FROM oci_read_pars WHERE bucket=? AND job_id IN ({placeholders})",
                        (self.bucket, *target_ids),
                    )
            if not par_ids:
                return False
            for pid in dict.fromkeys(par_ids):
                try:
                    self._delete('delete_link', pid, 'PreauthenticatedRequestNotFound')
                except Exception as error:
                    self._report("revoke read par", error)
                    try:
                        with self.state.db() as db:
                            db.execute(
                                "INSERT OR IGNORE INTO oci_pending_par_deletes (par_id, created) VALUES (?,?)",
                                (pid, time.time()),
                            )
                    except Exception:
                        pass
            return True
        except Exception as error:
            self._report("revoke read par", error)
            return False

    def prepare_remote_upload(self, job_id, filename, expires):
        """Create a short-lived ObjectWrite PAR URL for direct worker upload to OCI."""
        name = f"akis/{uuid4().hex}/{filename}"
        reserved = False
        try:
            now = time.time()
            if now >= expires:
                return None
            write_exp = min(float(expires), now + 1800)
            reserve_bytes = min(self._remote_reserve_bytes, max(1, int(self.max_bytes) // self._max_inflight_remote))
            with self._transfer_lock:
                with self.state.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    used, = db.execute(
                        "SELECT COALESCE(SUM(bytes), 0) FROM oci_downloads WHERE bucket=?",
                        (self.bucket,),
                    ).fetchone()
                    inflight, = db.execute(
                        "SELECT COUNT(*) FROM oci_downloads WHERE bucket=? AND uploaded=0 AND expires>?",
                        (self.bucket, now),
                    ).fetchone()
                    if inflight >= self._max_inflight_remote or used >= self.max_bytes or used + reserve_bytes > self.max_bytes:
                        return None
                    db.execute(
                        "INSERT INTO oci_downloads (name,bucket,job_id,bytes,expires,uploaded,par_id,access_uri) VALUES (?,?,?,?,?,0,NULL,NULL)",
                        (name, self.bucket, job_id, reserve_bytes, write_exp),
                    )
                    reserved = True
            par = self._call('write_link', name=name, expires=write_exp)
            with self._transfer_lock:
                with self.state.db() as db:
                    db.execute(
                        "UPDATE oci_downloads SET par_id=? WHERE name=?",
                        (par['id'], name),
                    )
            return {'name': name, 'write_url': par['url'], 'write_par_id': par['id']}
        except Exception as error:
            if reserved:
                try:
                    with self.state.db() as db:
                        db.execute("DELETE FROM oci_downloads WHERE name=? AND uploaded=0 AND par_id IS NULL", (name,))
                except Exception:
                    pass
            self._report("write link", error)
            return None

    def presign_download_async(self, job_id, expires):
        """Warm the read PAR URL in SQLite right after upload so /file redirects take <1ms."""
        if not job_id or not expires:
            return
        threading.Thread(target=self.download_url, args=(job_id, expires), daemon=True).start()

    def _retire_write_par(self, write_par_id):
        if not write_par_id:
            return
        try:
            self._delete('delete_link', write_par_id, 'PreauthenticatedRequestNotFound')
        except Exception:
            try:
                with self.state.db() as db:
                    db.execute(
                        "INSERT OR IGNORE INTO oci_pending_par_deletes (par_id, created) VALUES (?,?)",
                        (write_par_id, time.time()),
                    )
            except Exception:
                pass

    def complete_remote_upload(self, job_id, name, write_par_id, size, expires):
        """Synchronously retire the one-time write PAR, verify authoritative OCI metadata, and register the object."""
        try:
            if write_par_id:
                self._retire_write_par(write_par_id)
            auth_size = int(size or 0)
            use_head = os.path.exists(self.socket_path) or getattr(self._call, '__func__', None) is not OciDownloads._call
            if use_head:
                head = self._call('head_object', name=name)
                if isinstance(head, dict) and head:
                    head_size = head.get('size')
                    head_ct = str(head.get('content_type') or '').split(';', 1)[0].strip().lower()
                    head_disp = str(head.get('content_disposition') or '')
                    if (
                        type(head_size) is not int
                        or head_size <= 0
                        or head_size > self.max_bytes
                        or head_ct not in self._ALLOWED_MEDIA_CONTENT_TYPES
                        or not head_disp.startswith('attachment; ')
                        or '\r' in head_disp or '\n' in head_disp
                    ):
                        self._delete('delete_object', name, 'ObjectNotFound')
                        with self.state.db() as db:
                            db.execute("DELETE FROM oci_downloads WHERE name=?", (name,))
                        return False
                    auth_size = head_size
                elif os.path.exists(self.socket_path):
                    self._delete('delete_object', name, 'ObjectNotFound')
                    with self.state.db() as db:
                        db.execute("DELETE FROM oci_downloads WHERE name=?", (name,))
                    return False
            if not auth_size or auth_size <= 0 or auth_size > self.max_bytes or time.time() >= expires:
                self._delete('delete_object', name, 'ObjectNotFound')
                with self.state.db() as db:
                    db.execute("DELETE FROM oci_downloads WHERE name=?", (name,))
                return False
            quota_exceeded = False
            with self._transfer_lock:
                with self.state.db() as db:
                    db.execute("BEGIN IMMEDIATE")
                    used, = db.execute(
                        "SELECT COALESCE(SUM(bytes), 0) FROM oci_downloads WHERE bucket=? AND name!=?",
                        (self.bucket, name),
                    ).fetchone()
                    if used + auth_size > self.max_bytes:
                        db.execute("DELETE FROM oci_downloads WHERE name=?", (name,))
                        quota_exceeded = True
                    else:
                        db.execute(
                            "INSERT OR REPLACE INTO oci_downloads (name,bucket,job_id,bytes,expires,uploaded,par_id,access_uri) VALUES (?,?,?,?,?,1,NULL,NULL)",
                            (name, self.bucket, job_id, int(auth_size), float(expires)),
                        )
            if quota_exceeded:
                self._delete('delete_object', name, 'ObjectNotFound')
                return False
            return True
        except Exception as error:
            self._report("complete remote upload", error)
            return False

    def abort_remote_upload(self, name, write_par_id):
        """Best-effort cleanup if a remote worker upload was cancelled or failed."""
        try:
            if write_par_id:
                try:
                    self._delete('delete_link', write_par_id, 'PreauthenticatedRequestNotFound')
                except Exception:
                    try:
                        with self.state.db() as db:
                            db.execute(
                                "INSERT OR IGNORE INTO oci_pending_par_deletes (par_id, created) VALUES (?,?)",
                                (write_par_id, time.time()),
                            )
                    except Exception:
                        pass
            if name:
                self._delete('delete_object', name, 'ObjectNotFound')
                with self.state.db() as db:
                    db.execute("DELETE FROM oci_downloads WHERE name=?", (name,))
        except Exception:
            pass

    def purge_expired(self):
        try:
            now = time.time()
            with self.state.db() as db:
                pending_pars = [
                    row[0] for row in db.execute(
                        "SELECT par_id FROM oci_pending_par_deletes ORDER BY created LIMIT 100"
                    ).fetchall()
                ]
                expired_read_pars = [
                    row[0] for row in db.execute(
                        "SELECT par_id FROM oci_read_pars WHERE bucket=? AND (expires<=? OR NOT EXISTS "
                        "(SELECT 1 FROM oci_downloads d WHERE d.name=oci_read_pars.name)) LIMIT 100",
                        (self.bucket, now),
                    ).fetchall()
                ]
                db.execute(
                    "DELETE FROM oci_job_refs WHERE NOT EXISTS "
                    "(SELECT 1 FROM snapshots WHERE snapshots.id=oci_job_refs.job_id)"
                )
                items = db.execute(
                    "SELECT name FROM oci_downloads WHERE bucket=? "
                    "AND (expires<=? OR (NOT EXISTS "
                    "(SELECT 1 FROM snapshots WHERE snapshots.id=oci_downloads.job_id) "
                    "AND NOT EXISTS "
                    "(SELECT 1 FROM oci_job_refs r JOIN snapshots s ON s.id=r.job_id "
                    "WHERE r.source_job_id=oci_downloads.job_id))) "
                    "AND job_id NOT IN (SELECT object_id FROM (" + self._SHARED_OBJECTS + ")) "
                    "ORDER BY expires LIMIT 100",
                    (self.bucket, now, now),
                ).fetchall()
            for pending_par_id in pending_pars:
                try:
                    self._delete('delete_link', pending_par_id, 'PreauthenticatedRequestNotFound')
                    with self.state.db() as db:
                        db.execute("DELETE FROM oci_pending_par_deletes WHERE par_id=?", (pending_par_id,))
                except Exception as error:
                    self._report("retire write par", error)
            for read_par_id in expired_read_pars:
                try:
                    self._delete('delete_link', read_par_id, 'PreauthenticatedRequestNotFound')
                    with self.state.db() as db:
                        db.execute("DELETE FROM oci_read_pars WHERE par_id=?", (read_par_id,))
                except Exception as error:
                    self._report("retire read par", error)
            if not items:
                return
            for name, in items:
                with self._transfer_lock:
                    if name in self._uploading:
                        continue
                # Read the latest state outside blocking OCI RPCs so active downloads never stall on cleanup.
                with self._link_lock:
                    with self.state.db() as db:
                        current = db.execute(
                            "SELECT par_id, bytes, uploaded FROM oci_downloads WHERE name=?", (name,),
                        ).fetchone()
                        extra_pars = [
                            row[0] for row in db.execute(
                                "SELECT par_id FROM oci_read_pars WHERE name=?", (name,),
                            ).fetchall()
                        ]
                    if current is None:
                        continue
                    par_id, remaining, uploaded = current
                if remaining > 0 or not uploaded:
                    self._delete('delete_object', name, 'ObjectNotFound')
                    with self.state.db() as db:
                        db.execute("UPDATE oci_downloads SET bytes=0, uploaded=0 WHERE name=?", (name,))
                if par_id:
                    self._delete('delete_link', par_id, 'PreauthenticatedRequestNotFound')
                for extra_pid in extra_pars:
                    if extra_pid:
                        self._delete('delete_link', extra_pid, 'PreauthenticatedRequestNotFound')
                with self._link_lock:
                    with self.state.db() as db:
                        db.execute("DELETE FROM oci_read_pars WHERE name=?", (name,))
                        db.execute("DELETE FROM oci_downloads WHERE name=?", (name,))
        except Exception as error:
            self._report("cleanup", error)

    def _delete(self, operation, identifier, not_found):
        try:
            self._call(operation, name=identifier)
        except OciOperationError as error:
            if error.status != 404 or error.code != not_found:
                raise

    def cleaner(self):
        while True:
            self.purge_expired()
            time.sleep(60)
