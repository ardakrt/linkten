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
                revoked INTEGER NOT NULL DEFAULT 0
            )''')
        Path(self.path).chmod(0o600)

    @contextmanager
    def db(self):
        if os.name == 'posix':
            with self._lock:
                if self._conn is None:
                    self._conn = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
                    self._conn.execute('PRAGMA journal_mode=WAL')
                    self._conn.execute('PRAGMA synchronous=NORMAL')
                with self._conn:
                    yield self._conn
        else:
            db = sqlite3.connect(self.path, timeout=10)
            try:
                db.execute('PRAGMA synchronous=NORMAL')
                with db:
                    yield db
            finally:
                db.close()

    def save(self, job):
        if not job.get('id') or not job.get('owner'):
            return
        if job.get('_purge'):
            self.delete(job['id'])
            return
        body = json.dumps({k: v for k, v in job.items() if k != '_started'})
        with self.db() as db:
            db.execute('INSERT INTO snapshots VALUES (?,?) ON CONFLICT(id) DO UPDATE '
                       'SET body=excluded.body WHERE snapshots.body!=excluded.body', (job['id'], body))
        if self.on_change:
            self.on_change()

    def delete(self, key):
        with self.db() as db:
            db.execute('DELETE FROM snapshots WHERE id=?', (key,))
        if self.on_change:
            self.on_change()

    def load(self):
        with self.db() as db:
            return [json.loads(row[0]) for row in db.execute('SELECT body FROM snapshots')]

    def create_share(self, token, job_id, owner, *, title, platform, media_type, mode, ext, size, expires_at):
        now = time.time()
        with self.db() as db:
            db.execute(
                '''INSERT INTO share_links
                (token, job_id, owner, title, platform, media_type, mode, ext, size, expires_at, created, revoked)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,0)''',
                (
                    token, job_id, owner, str(title or 'Dosya')[:180], str(platform or 'Medya')[:40],
                    str(media_type or 'video')[:16], str(mode or 'video')[:16], str(ext or 'mp4')[:12],
                    int(size or 0), float(expires_at), now,
                ),
            )

    def get_share(self, token):
        now = time.time()
        with self.db() as db:
            row = db.execute(
                'SELECT token, job_id, owner, title, platform, media_type, mode, ext, size, expires_at, created, revoked '
                'FROM share_links WHERE token=?',
                (token,),
            ).fetchone()
        if not row:
            return None
        keys = ('token', 'job_id', 'owner', 'title', 'platform', 'media_type', 'mode', 'ext', 'size', 'expires_at', 'created', 'revoked')
        data = dict(zip(keys, row))
        if data['revoked'] or data['expires_at'] <= now:
            return None
        return data

    def revoke_share(self, token, owner):
        with self.db() as db:
            row = db.execute('SELECT owner, revoked FROM share_links WHERE token=?', (token,)).fetchone()
            if not row:
                return 'missing'
            if row[0] != owner:
                return 'forbidden'
            db.execute('UPDATE share_links SET revoked=1 WHERE token=?', (token,))
        return 'ok'

    def purge_expired_shares(self):
        with self.db() as db:
            db.execute('DELETE FROM share_links WHERE revoked=1 OR expires_at<=?', (time.time(),))


class JobQueue(queue.Queue):
    def __init__(self, jobs, state, maximum=120):
        super().__init__(maximum)
        self.jobs, self.state = jobs, state
        self.last_owner = None

    def _get(self):
        # Prioritize fast metadata inspections before heavy transfers while rotating owners.
        inspects = [i for i, item in enumerate(self.queue) if item[1] == 'inspect']
        candidates = inspects or range(len(self.queue))
        index = next((i for i in candidates
                      if self.jobs[self.queue[i][0]]['owner'] != self.last_owner), candidates[0])
        item = self.queue[index]
        del self.queue[index]
        self.last_owner = self.jobs[item[0]]['owner']
        return item

    def _put(self, item):
        key, action = item
        job = self.jobs[key]
        job.update(_action=action, _order=time.time_ns())
        self.state.save(job)
        super()._put(item)
        self.not_empty.notify_all()

    def get_inspection(self, timeout=None):
        """Reserve capacity for interactive metadata; automatic downloads use normal workers."""
        deadline = None if timeout is None else time.monotonic() + timeout
        with self.not_empty:
            while True:
                candidates = [i for i, (key, action) in enumerate(self.queue)
                              if action == 'inspect' and not self.jobs[key].get('auto_prepare')]
                if candidates:
                    index = next((i for i in candidates if self.jobs[self.queue[i][0]]['owner']
                                  != self.last_owner), candidates[0])
                    item = self.queue[index]
                    del self.queue[index]
                    self.last_owner = self.jobs[item[0]]['owner']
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
            self.unfinished_tasks -= len(items)
            self.not_full.notify_all()
            if not self.unfinished_tasks:
                self.all_tasks_done.notify_all()

    def move(self, key, owner, direction):
        # Exchange only this owner's slots; other owners keep their positions.
        with self.mutex:
            items = list(self.queue)
            slots = [i for i, item in enumerate(items) if self.jobs[item[0]]['owner'] == owner]
            selected = next((i for i in slots if items[i][0] == key), None)
            if selected is None:
                raise ValueError('İşlem başlamış olabilir. Listeyi yenile.')
            target = slots.index(selected) + direction
            if not 0 <= target < len(slots):
                return
            other = slots[target]
            a, b = self.jobs[items[selected][0]], self.jobs[items[other][0]]
            a['_order'], b['_order'] = b['_order'], a['_order']
            items[selected], items[other] = items[other], items[selected]
            # Commit both snapshots together so a restart cannot undo half a move.
            with self.state.db() as db:
                for job in (a, b):
                    db.execute('INSERT OR REPLACE INTO snapshots VALUES (?,?)',
                               (job['id'], json.dumps({k:v for k,v in job.items() if k!='_started'})))
            self.queue.clear()
            self.queue.extend(items)
