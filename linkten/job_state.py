"""Private snapshots and a shared queue with a reserved metadata lane."""
import json
import os
import queue
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path


class JobState:
    def __init__(self, path):
        self.path = str(path)
        self._lock = threading.RLock()
        self._conn = None
        self.on_change = None
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA synchronous=NORMAL')
            db.execute('CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY, body TEXT NOT NULL)')
            db.execute('''CREATE TABLE IF NOT EXISTS share_links (
                token TEXT PRIMARY KEY,
                job_id TEXT NOT NULL,
                owner TEXT NOT NULL,
                title TEXT NOT NULL,
                platform TEXT NOT NULL,
                media_type TEXT NOT NULL,
                mode TEXT NOT NULL,
                ext TEXT NOT NULL,
                size INTEGER NOT NULL,
                expires_at REAL NOT NULL,
                created REAL NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0,
                downloads INTEGER NOT NULL DEFAULT 0,
                thumbnail TEXT NOT NULL DEFAULT '',
                duration REAL,
                quality TEXT NOT NULL DEFAULT ''
            )''')
            share_cols = {row[1] for row in db.execute('PRAGMA table_info(share_links)').fetchall()}
            if 'downloads' not in share_cols:
                db.execute('ALTER TABLE share_links ADD COLUMN downloads INTEGER NOT NULL DEFAULT 0')
            if 'thumbnail' not in share_cols:
                db.execute("ALTER TABLE share_links ADD COLUMN thumbnail TEXT NOT NULL DEFAULT ''")
            if 'duration' not in share_cols:
                db.execute('ALTER TABLE share_links ADD COLUMN duration REAL')
            if 'quality' not in share_cols:
                db.execute("ALTER TABLE share_links ADD COLUMN quality TEXT NOT NULL DEFAULT ''")
            db.execute('CREATE INDEX IF NOT EXISTS share_links_active ON share_links(revoked, expires_at)')
            db.execute('CREATE INDEX IF NOT EXISTS share_links_owner_job ON share_links(owner, job_id, revoked, expires_at)')
        Path(self.path).chmod(0o600)

    @contextmanager
    def db(self):
        if os.name == 'posix':
            with self._lock:
                if self._conn is None:
                    self._conn = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
                    self._conn.execute('PRAGMA busy_timeout=5000')
                    self._conn.execute('PRAGMA journal_mode=WAL')
                    self._conn.execute('PRAGMA synchronous=NORMAL')
                    self._conn.execute('PRAGMA temp_store=MEMORY')
                    self._conn.execute('PRAGMA cache_size=-8000')
                    self._conn.execute('PRAGMA wal_autocheckpoint=1000')
                with self._conn:
                    yield self._conn
        else:
            db = sqlite3.connect(self.path, timeout=10)
            try:
                db.execute('PRAGMA busy_timeout=5000')
                db.execute('PRAGMA journal_mode=WAL')
                db.execute('PRAGMA synchronous=NORMAL')
                db.execute('PRAGMA temp_store=MEMORY')
                with db:
                    yield db
            finally:
                db.close()

    def save(self, job, *, notify=True):
        if not job.get('id') or not job.get('owner'):
            return
        if job.get('_purge'):
            self.delete(job['id'], notify=notify)
            return
        body = json.dumps({
            k: v for k, v in list(job.items())
            if k not in ('_started', '_observed_process_phase')
        })
        with self.db() as db:
            db.execute('INSERT INTO snapshots VALUES (?,?) ON CONFLICT(id) DO UPDATE '
                       'SET body=excluded.body WHERE snapshots.body!=excluded.body', (job['id'], body))
        if notify and self.on_change:
            self.on_change()

    def delete(self, key, *, notify=True):
        with self.db() as db:
            db.execute('DELETE FROM snapshots WHERE id=?', (key,))
        if notify and self.on_change:
            self.on_change()

    def load(self):
        with self.db() as db:
            return [json.loads(row[0]) for row in db.execute('SELECT body FROM snapshots')]

    def create_share(
        self, token, job_id, owner, *, title, platform, media_type, mode, ext, size, expires_at,
        thumbnail='', duration=None, quality='',
    ):
        now = time.time()
        clean_thumb = str(thumbnail or '').strip()[:1024]
        if not clean_thumb.startswith('https://'):
            clean_thumb = ''
        clean_dur = float(duration) if isinstance(duration, (int, float)) and duration > 0 else None
        clean_q = '' if quality is None else str(quality).strip()[:24]
        with self.db() as db:
            db.execute(
                '''INSERT INTO share_links
                (token, job_id, owner, title, platform, media_type, mode, ext, size, expires_at, created, revoked, thumbnail, duration, quality)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?,?,?)''',
                (
                    token, job_id, owner, str(title or 'Dosya')[:180], str(platform or 'Medya')[:40],
                    str(media_type or 'video')[:16], str(mode or 'video')[:16], str(ext or 'mp4')[:12],
                    int(size or 0), float(expires_at), now, clean_thumb, clean_dur, clean_q,
                ),
            )

    def get_share(self, token):
        now = time.time()
        with self.db() as db:
            row = db.execute(
                'SELECT token, job_id, owner, title, platform, media_type, mode, ext, size, expires_at, created, revoked, downloads, thumbnail, duration, quality '
                'FROM share_links WHERE token=?',
                (token,),
            ).fetchone()
        if not row:
            return None
        keys = (
            'token', 'job_id', 'owner', 'title', 'platform', 'media_type', 'mode', 'ext',
            'size', 'expires_at', 'created', 'revoked', 'downloads', 'thumbnail', 'duration', 'quality',
        )
        data = dict(zip(keys, row))
        if data['revoked'] or data['expires_at'] <= now:
            return None
        return data

    def find_active_share(self, owner, job_id):
        now = time.time()
        with self.db() as db:
            row = db.execute(
                'SELECT token, job_id, owner, title, platform, media_type, mode, ext, size, expires_at, created, revoked, downloads, thumbnail, duration, quality '
                'FROM share_links WHERE owner=? AND job_id=? AND revoked=0 AND expires_at>? '
                'ORDER BY created DESC LIMIT 1',
                (owner, job_id, now),
            ).fetchone()
        if not row:
            return None
        keys = (
            'token', 'job_id', 'owner', 'title', 'platform', 'media_type', 'mode', 'ext',
            'size', 'expires_at', 'created', 'revoked', 'downloads', 'thumbnail', 'duration', 'quality',
        )
        return dict(zip(keys, row))

    def shared_job_ids(self, now=None):
        """Keep files pinned independently of queue visibility and private download expiry."""
        with self.db() as db:
            return {row[0] for row in db.execute(
                'SELECT job_id FROM share_links WHERE revoked=0 AND expires_at>?',
                (time.time() if now is None else now,),
            )}

    def owner_shares(self, owner):
        with self.db() as db:
            rows = db.execute(
                'SELECT token, title, expires_at FROM share_links '
                'WHERE owner=? AND revoked=0 AND expires_at>? ORDER BY created DESC',
                (owner, time.time()),
            ).fetchall()
        return [dict(token=token, title=title, expires_at=expires) for token, title, expires in rows]

    def count_active_shares(self, owner):
        now = time.time()
        with self.db() as db:
            row = db.execute(
                'SELECT COUNT(*) FROM share_links WHERE owner=? AND revoked=0 AND expires_at>?',
                (owner, now),
            ).fetchone()
        return int(row[0] or 0) if row else 0

    def increment_share_downloads(self, token, *, limit=None):
        now = time.time()
        with self.db() as db:
            if limit is not None:
                cur = db.execute(
                    'UPDATE share_links SET downloads = downloads + 1 '
                    'WHERE token=? AND revoked=0 AND expires_at>? AND downloads < ?',
                    (token, now, int(limit)),
                )
            else:
                cur = db.execute(
                    'UPDATE share_links SET downloads = downloads + 1 '
                    'WHERE token=? AND revoked=0 AND expires_at>?',
                    (token, now),
                )
            if cur.rowcount == 0:
                return None
            row = db.execute('SELECT downloads FROM share_links WHERE token=?', (token,)).fetchone()
        return int(row[0]) if row else None

    def revoke_owner_shares(self, owner):
        with self.db() as db:
            job_ids = [
                row[0] for row in db.execute(
                    'SELECT DISTINCT job_id FROM share_links WHERE owner=? AND revoked=0',
                    (owner,),
                ).fetchall()
            ]
            db.execute('UPDATE share_links SET revoked=1 WHERE owner=? AND revoked=0', (owner,))
        return job_ids

    def revoke_job_shares(self, job_id):
        with self.db() as db:
            cur = db.execute('UPDATE share_links SET revoked=1 WHERE job_id=? AND revoked=0', (job_id,))
            return cur.rowcount

    def revoke_share(self, token, owner):
        with self.db() as db:
            row = db.execute('SELECT owner, revoked FROM share_links WHERE token=?', (token,)).fetchone()
            if not row:
                return 'missing'
            if row[0] != owner:
                return 'forbidden'
            db.execute('UPDATE share_links SET revoked=1 WHERE token=?', (token,))
        return 'ok'

    def list_active_shares(self, limit=50):
        now = time.time()
        with self.db() as db:
            rows = db.execute(
                'SELECT token, job_id, owner, title, platform, media_type, mode, ext, size, expires_at, created '
                'FROM share_links WHERE revoked=0 AND expires_at>? ORDER BY created DESC LIMIT ?',
                (now, int(limit)),
            ).fetchall()
        keys = ('token', 'job_id', 'owner', 'title', 'platform', 'media_type', 'mode', 'ext', 'size', 'expires_at', 'created')
        return [dict(zip(keys, row)) for row in rows]

    def revoke_share_admin(self, token):
        with self.db() as db:
            cur = db.execute('UPDATE share_links SET revoked=1 WHERE token=? AND revoked=0', (token,))
            return cur.rowcount > 0

    def purge_expired_shares(self):
        with self.db() as db:
            cur = db.execute('DELETE FROM share_links WHERE revoked=1 OR expires_at<=?', (time.time(),))
            return cur.rowcount


class JobQueue(queue.Queue):
    def __init__(self, jobs, state, maximum=120, starvation_age=5.0):
        super().__init__(maximum)
        self.jobs, self.state = jobs, state
        self.last_owner = None
        self.starvation_age = float(starvation_age)
        self._enqueued_at = {}

    def _prune_stale_unlocked(self):
        stale_indices = [i for i, (key, _action) in enumerate(self.queue) if key not in self.jobs]
        if stale_indices:
            for idx in reversed(stale_indices):
                key, _action = self.queue[idx]
                self._enqueued_at.pop(key, None)
                del self.queue[idx]
            self.unfinished_tasks = max(0, self.unfinished_tasks - len(stale_indices))
            self.not_full.notify_all()
            if not self.unfinished_tasks:
                self.all_tasks_done.notify_all()

    def _qsize(self):
        self._prune_stale_unlocked()
        return len(self.queue)

    def _get(self):
        # Prioritize fast metadata inspections before heavy transfers while preventing download starvation.
        self._prune_stale_unlocked()
        if not self.queue:
            raise queue.Empty
        now_m = time.monotonic()
        inspects = [i for i, item in enumerate(self.queue) if item[1] == 'inspect']
        aged_non_inspects = [
            i for i, item in enumerate(self.queue)
            if item[1] != 'inspect' and (now_m - self._enqueued_at.get(item[0], now_m)) >= self.starvation_age
        ]
        if aged_non_inspects:
            candidates = aged_non_inspects
        elif inspects:
            candidates = inspects
        else:
            candidates = list(range(len(self.queue)))
        index = next((i for i in candidates
                      if (self.jobs.get(self.queue[i][0]) or {}).get('owner') != self.last_owner), candidates[0])
        item = self.queue[index]
        del self.queue[index]
        self._enqueued_at.pop(item[0], None)
        owner = (self.jobs.get(item[0]) or {}).get('owner')
        if owner is not None:
            self.last_owner = owner
        return item

    def _put(self, item):
        key, action = item
        job = self.jobs.get(key)
        if job is not None:
            job.update(_action=action, _order=time.time_ns())
            # Never fire on_change while Queue.mutex is held, or callers using ctx.lock -> pending() deadlock.
            self.state.save(job, notify=False)
        self._enqueued_at[key] = time.monotonic()
        super()._put(item)
        self.not_empty.notify_all()

    def put(self, item, block=True, timeout=None):
        super().put(item, block=block, timeout=timeout)
        if self.state.on_change:
            self.state.on_change()

    def get_inspection(self, timeout=None):
        """Reserve capacity for interactive metadata; automatic downloads use normal workers."""
        deadline = None if timeout is None else time.monotonic() + timeout
        with self.not_empty:
            while True:
                stale_indices = [i for i, (key, _action) in enumerate(self.queue) if key not in self.jobs]
                if stale_indices:
                    for idx in reversed(stale_indices):
                        stale_key, _stale_act = self.queue[idx]
                        self._enqueued_at.pop(stale_key, None)
                        del self.queue[idx]
                    self.unfinished_tasks = max(0, self.unfinished_tasks - len(stale_indices))
                    self.not_full.notify_all()
                    if not self.unfinished_tasks:
                        self.all_tasks_done.notify_all()
                candidates = [i for i, (key, action) in enumerate(self.queue)
                              if action == 'inspect' and not (self.jobs.get(key) or {}).get('auto_prepare')]
                if candidates:
                    index = next((i for i in candidates if (self.jobs.get(self.queue[i][0]) or {}).get('owner')
                                  != self.last_owner), candidates[0])
                    item = self.queue[index]
                    del self.queue[index]
                    self._enqueued_at.pop(item[0], None)
                    owner = (self.jobs.get(item[0]) or {}).get('owner')
                    if owner is not None:
                        self.last_owner = owner
                    self.not_full.notify()
                    return item
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    raise queue.Empty
                self.not_empty.wait(remaining)

    def pending(self):
        with self.mutex:
            return list(self.queue)

    def discard(self, key):
        with self.mutex:
            items = [item for item in self.queue if item[0] == key]
            for item in items:
                self.queue.remove(item)
            self._enqueued_at.pop(key, None)
            self.unfinished_tasks = max(0, self.unfinished_tasks - len(items))
            self.not_full.notify_all()
            if not self.unfinished_tasks:
                self.all_tasks_done.notify_all()
            return len(items)

    def move(self, key, owner, direction):
        # Exchange only this owner's slots; other owners keep their positions.
        with self.mutex:
            items = list(self.queue)
            slots = [i for i, item in enumerate(items) if (self.jobs.get(item[0]) or {}).get('owner') == owner]
            selected = next((i for i in slots if items[i][0] == key), None)
            if selected is None:
                raise ValueError('İşlem başlamış olabilir. Listeyi yenile.')
            target = slots.index(selected) + direction
            if not 0 <= target < len(slots):
                return
            other = slots[target]
            a, b = self.jobs.get(items[selected][0]), self.jobs.get(items[other][0])
            if a is None or b is None:
                raise ValueError('İşlem başlamış olabilir. Listeyi yenile.')
            a['_order'], b['_order'] = b['_order'], a['_order']
            items[selected], items[other] = items[other], items[selected]
            # Commit both snapshots together so a restart cannot undo half a move.
            with self.state.db() as db:
                for job in (a, b):
                    snap = {
                        k: v for k, v in list(job.items())
                        if k not in ('_started', '_observed_process_phase')
                    }
                    db.execute('INSERT OR REPLACE INTO snapshots VALUES (?,?)',
                               (job['id'], json.dumps(snap)))
            self.queue.clear()
            self.queue.extend(items)
