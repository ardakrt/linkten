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
            self._remote_reserve_bytes = max(1, int(os.environ.get('OCI_REMOTE_RESERVE_BYTES', str(256 * 1024 * 1024))))
        except ValueError:
            self._remote_reserve_bytes = 256 * 1024 * 1024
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
            db.execute("CREATE INDEX IF NOT EXISTS oci_downloads_job ON oci_downloads(bucket, job_id)")
            db.execute("CREATE INDEX IF NOT EXISTS oci_downloads_expires ON oci_downloads(bucket, expires)")
            db.execute("CREATE INDEX IF NOT EXISTS oci_job_refs_source ON oci_job_refs(source_job_id)")

    def enabled(self):
        return bool(self.bucket)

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

    def download_url(self, job_id, expires):
        try:
            with self._link_lock:
                with self.state.db() as db:
                    item = db.execute(
                        "SELECT name, access_uri FROM oci_downloads WHERE bucket=? AND job_id=? "
                        "AND expires=? AND expires>? AND uploaded=1 ORDER BY rowid DESC LIMIT 1",
                        (self.bucket, job_id, expires, time.time()),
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
        """Register a remotely uploaded OCI object and retire its one-time write PAR."""
        try:
            if write_par_id:
                threading.Thread(target=self._retire_write_par, args=(write_par_id,), daemon=True).start()
            if not size or size <= 0 or size > self.max_bytes or time.time() >= expires:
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
                    if used + size > self.max_bytes:
                        db.execute("DELETE FROM oci_downloads WHERE name=?", (name,))
                        quota_exceeded = True
                    else:
                        db.execute(
                            "INSERT OR REPLACE INTO oci_downloads (name,bucket,job_id,bytes,expires,uploaded,par_id,access_uri) VALUES (?,?,?,?,?,1,NULL,NULL)",
                            (name, self.bucket, job_id, int(size), float(expires)),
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
            with self.state.db() as db:
                pending_pars = [
                    row[0] for row in db.execute(
                        "SELECT par_id FROM oci_pending_par_deletes ORDER BY created LIMIT 100"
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
                    "ORDER BY expires LIMIT 100",
                    (self.bucket, time.time()),
                ).fetchall()
            for pending_par_id in pending_pars:
                try:
                    self._delete('delete_link', pending_par_id, 'PreauthenticatedRequestNotFound')
                    with self.state.db() as db:
                        db.execute("DELETE FROM oci_pending_par_deletes WHERE par_id=?", (pending_par_id,))
                except Exception as error:
                    self._report("retire write par", error)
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
                    if current is None:
                        continue
                    par_id, remaining, uploaded = current
                if remaining > 0 or not uploaded:
                    self._delete('delete_object', name, 'ObjectNotFound')
                    with self.state.db() as db:
                        db.execute("UPDATE oci_downloads SET bytes=0, uploaded=0 WHERE name=?", (name,))
                if par_id:
                    self._delete('delete_link', par_id, 'PreauthenticatedRequestNotFound')
                with self._link_lock:
                    with self.state.db() as db:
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
