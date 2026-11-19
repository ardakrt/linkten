"""Prepare actual Jellyfin client image sizes, without changing source metadata.

Uses only the local Jellyfin API and a private progress database. Playback, disk,
memory, load, daily request and per-run time limits apply before warming images.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request

BASE = 'http://127.0.0.1:8097'
ROOT = Path('/var/lib/jellyfin-artwork-warm')
CACHE = Path('/opt/jellyfin/cache/images')
GIB = 1024 ** 3
DAILY_LIMIT = 6000
MAX_BODY = 6 * 1024 ** 2
HEX_ID = re.compile(r'^[a-fA-F0-9]{32}$')
KINDS = {'Movie', 'Series', 'Season', 'Episode'}
MAX_USERS = 12
MAX_SELECTION_READS = 48
MAX_SELECTION_SECONDS = 25
MAX_SELECTED = 320
MAX_RELATED_SERIES = 4
MAX_RELATED_EPISODES = 48
MAX_RELATED_SEASONS = 32
# Exact shapes observed in this server's Nginx image cache. Avoid rounding client
# dimensions: Jellyfin otherwise has to generate a different resized image.
POSTERS = (
    'maxWidth=320&maxHeight=480',
    'maxWidth=400&maxHeight=600',
    'maxWidth=440&maxHeight=660',
    'fillWidth=297&fillHeight=446&quality=96',
    'maxWidth=600&quality=90',
    'fillWidth=600&fillHeight=600&quality=90',
    'maxWidth=240&quality=90',
)
AIO_EPISODES = tuple('maxWidth=' + str(width) + '&quality=90'
                     for width in (400, 640, 480, 320, 800, 960))
SEASON_POSTERS = tuple('maxWidth=' + str(width) + '&quality=90'
                       for width in (120, 160, 240)) + POSTERS
LEGACY_EPISODES = (
    'fillWidth=474&fillHeight=267&quality=96',
    'fillWidth=355&fillHeight=200&quality=96',
    'maxWidth=480&quality=80',
)
EPISODES = AIO_EPISODES + LEGACY_EPISODES
BACKDROPS = ('maxWidth=900&quality=90', 'maxWidth=1920&quality=90',
             'maxWidth=2560&quality=90')
LOGOS = ('fillWidth=672&fillHeight=288&quality=90',)
FORMATS = ('jpeg', 'webp')


class Client:
    def __init__(self, token):
        if not re.fullmatch(r'[a-fA-F0-9]{32}', token):
            raise ValueError('Invalid local artwork credential')
        self.headers = {'Authorization': 'MediaBrowser Client="ArtworkWarm", '
                        'Device="Server", DeviceId="jellypanel-artwork-warm", '
                        'Version="1.0", Token="' + token + '"'}

    def json(self, path):
        request = urllib.request.Request(BASE + path, headers=self.headers)
        with urllib.request.urlopen(request, timeout=8) as response:
            return json.load(response)

    def image(self, job):
        headers = dict(self.headers)
        headers['Accept'] = 'image/webp' if job['format'] == 'webp' else 'image/jpeg'
        request = urllib.request.Request(BASE + job['path'], headers=headers)
        with urllib.request.urlopen(request, timeout=10) as response:
            kind = response.headers.get('Content-Type', '').split(';')[0]
            if kind not in ('image/jpeg', 'image/webp', 'image/png'):
                raise ValueError('Unexpected image response')
            body = response.read(MAX_BODY + 1)
            if not body or len(body) > MAX_BODY:
                raise ValueError('Empty or oversized image')
            return len(body)


def ident(value):
    value = str(value or '').replace('-', '')
    return value.lower() if HEX_ID.fullmatch(value) else None


def recent_image_items(limit=32):
    """Only extract item IDs from the query-free, existing safe access log."""
    try:
        result = subprocess.run(['tail', '-n', '6000', '/var/log/nginx/jellyfin-access.log'],
                                capture_output=True, text=True, check=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return []
    selected = []
    for line in reversed(result.stdout.splitlines()):
        match = re.search(r'"GET /Items/([a-fA-F0-9-]{32,36})/Images/', line, re.I)
        value = ident(match.group(1)) if match else None
        if value and value not in selected:
            selected.append(value)
            if len(selected) >= limit:
                break
    return selected


def variants(item):
    """Only request artwork advertised by the API; never fetch arbitrary URLs."""
    item_id = ident(item.get('Id'))
    if not item_id or item.get('Type') not in KINDS:
        return []
    tags = item.get('ImageTags') or {}
    images = []
    if tags.get('Primary'):
        shapes = (EPISODES if item['Type'] == 'Episode' else
                  SEASON_POSTERS if item['Type'] == 'Season' else POSTERS)
        images.extend(('Primary', str(tags['Primary']), query) for query in shapes)
    if item.get('BackdropImageTags'):
        images.extend(('Backdrop/0', str(item['BackdropImageTags'][0]), query)
                      for query in BACKDROPS)
    if tags.get('Logo'):
        images.extend(('Logo', str(tags['Logo']), query) for query in LOGOS)
    if tags.get('Thumb'):
        images.extend(('Thumb', str(tags['Thumb']), query)
                      for query in AIO_EPISODES[:2] + LEGACY_EPISODES[:2])
    jobs, seen = [], set()
    for image, revision, query in images:
        for fmt in FORMATS:
            # Format is negotiated just like client Accept headers, rather than
            # adding an unused format= variant to the request query.
            path = '/Items/' + item_id + '/Images/' + image + '?' + query
            key = hashlib.sha256((path + '|' + revision + '|' + fmt).encode()).hexdigest()
            if key in seen:
                continue
            seen.add(key)
            jobs.append({'key': key, 'path': path, 'format': fmt,
                         'kind': item['Type'].lower() + '_' + image.split('/')[0].lower()})
    return jobs


def select_items(client, series_id=None):
    """Select hot items and bounded related episode rows using GET requests only."""
    selected = {}
    selected_sources = {}
    sources = Counter()
    partial = 0
    hot = []
    preferred = []
    reads = 0
    exhausted = False
    started = time.monotonic()

    def read(path):
        nonlocal reads, partial, exhausted
        if exhausted:
            return None
        if reads >= MAX_SELECTION_READS or time.monotonic() - started >= MAX_SELECTION_SECONDS:
            exhausted = True
            partial += 1
            return None
        reads += 1
        try:
            return client.json(path)
        except urllib.error.HTTPError as error:
            if error.code not in (400, 404):
                raise
            partial += 1
            return None

    def add(items, source, is_hot=False, prioritize=False):
        for item in items:
            item_id = ident(item.get('Id'))
            if not item_id or item.get('Type') not in KINDS:
                continue
            if is_hot:
                hot.append(item)
            if prioritize and item_id not in preferred:
                preferred.append(item_id)
            if item_id not in selected and len(selected) >= MAX_SELECTED and prioritize:
                # Related rows must not disappear simply because recent titles
                # filled the initial candidate set. Replace only cold entries.
                cold = next((key for key in reversed(selected) if key not in preferred), None)
                if cold:
                    selected.pop(cold)
                    old_source = selected_sources.pop(cold)
                    sources[old_source] -= 1
                    if not sources[old_source]:
                        del sources[old_source]
            if item_id not in selected and len(selected) < MAX_SELECTED:
                selected[item_id] = dict(item)
                selected_sources[item_id] = source
                sources[source] += 1
            if prioritize and item_id in selected:
                selected[item_id]['_hot_artwork'] = True

    if series_id is not None:
        series_id = ident(series_id)
        if not series_id:
            raise ValueError('Invalid series ID')
        data = read('/Items?Ids=' + series_id + '&Limit=1&Fields=SeriesId,SeasonId,ParentId') or {}
        target = [i for i in data.get('Items', [])
                  if ident(i.get('Id')) == series_id and i.get('Type') == 'Series']
        if not target:
            raise ValueError('Series unavailable')
        add(target[:1], 'requested_series', is_hot=True, prioritize=True)
    else:
        users = read('/Users') or []
        enabled = [u for u in users if not u.get('Policy', {}).get('IsDisabled')][:MAX_USERS]
        for user in enabled:
            user_id = ident(user.get('Id'))
            if not user_id or exhausted:
                continue
            for path, source in (
                ('/Users/' + user_id + '/Items/Resume?Limit=8&MediaTypes=Video'
                 '&Fields=SeriesId,SeasonId,ParentId', 'resume'),
                ('/Shows/NextUp?UserId=' + user_id + '&Limit=8'
                 '&Fields=SeriesId,SeasonId,ParentId', 'next_up'),
            ):
                data = read(path) or {}
                add(data.get('Items', [])[:8], source, is_hot=True, prioritize=True)
        browsed = recent_image_items()
        if browsed:
            data = read('/Items?Ids=' + ','.join(browsed[:32])
                        + '&Limit=32&Fields=SeriesId,SeasonId,ParentId') or {}
            # A newly browsed series takes expansion priority over an older
            # resume entry, even when that entry was already selected above.
            previous_hot = hot[:]
            hot.clear()
            # Jellyfin may return Ids in database/title order. Preserve the
            # safe log's newest-first rank before the four-series expansion cap.
            by_id = {ident(i.get('Id')): i for i in data.get('Items', [])}
            ranked = [by_id[value] for value in browsed[:32] if value in by_id]
            add(ranked, 'recently_browsed', is_hot=True, prioritize=True)
            hot.extend(previous_hot)
        latest = read('/Items?Recursive=true&IncludeItemTypes=Movie,Series,Episode'
                      '&SortBy=DateCreated&SortOrder=Descending&Limit=64'
                      '&Fields=SeriesId,SeasonId,ParentId') or {}
        add(latest.get('Items', [])[:64], 'recent')
    parents = []
    for item in list(selected.values()):
        for field in ('SeriesId', 'SeasonId', 'ParentId'):
            value = ident(item.get(field))
            if value and value not in selected and value not in parents:
                parents.append(value)
    for offset in range(0, min(len(parents), 96), 32):
        data = read('/Items?Ids=' + ','.join(parents[offset:offset + 32])
                    + '&Limit=32&Fields=SeriesId,SeasonId,ParentId') or {}
        add(data.get('Items', [])[:32], 'parent')

    related = {}
    for item in hot + [i for i in selected.values() if i.get('Type') == 'Series']:
        sid = ident(item.get('Id') if item.get('Type') == 'Series' else item.get('SeriesId'))
        if not sid or (sid not in related and len(related) >= MAX_RELATED_SERIES):
            continue
        season = (ident(item.get('SeasonId') or item.get('ParentId'))
                  if item.get('Type') == 'Episode' else None)
        if sid not in related or (season and not related[sid]):
            related[sid] = season
    for sid, current_season in related.items():
        if exhausted:
            break
        if sid in selected:
            selected[sid]['_hot_artwork'] = True
            if sid not in preferred:
                preferred.append(sid)
        data = read('/Shows/' + sid + '/Seasons?Fields=SeriesId,SeasonId,ParentId') or {}
        season_items = data.get('Items', [])[:MAX_RELATED_SEASONS]
        path = ('/Shows/' + sid + '/Episodes?Limit=' + str(MAX_RELATED_EPISODES)
                + '&Fields=SeriesId,SeasonId,ParentId')
        # An episode viewed or resumed in a later season must warm that season,
        # not silently fall back to S01. Explicit --series covers its first 48
        # episodes across seasons, including all 27 Anne episodes.
        if current_season and series_id is None:
            path += '&SeasonId=' + current_season
        data = read(path) or {}
        add(data.get('Items', [])[:MAX_RELATED_EPISODES], 'related_episode', prioritize=True)
        add(season_items, 'related_season', prioritize=True)
    ordered = [selected[i] for i in preferred if i in selected]
    preferred_set = set(preferred)
    ordered.extend(item for key, item in selected.items() if key not in preferred_set)
    return ordered, dict(sources), partial


def build_queue(items):
    # One shape across the hot set before the next shape. A large first item's
    # backdrops must not starve all other posters at the end of a short batch.
    groups = [variants(item) for item in items]
    queue, seen = [], set()
    urgent = []
    for item, jobs in zip(items, groups):
        if not item.get('_hot_artwork'):
            continue
        if item.get('Type') == 'Episode':
            urgent.append([j for j in jobs if '/Images/Primary?' in j['path']][:4])
        elif item.get('Type') == 'Season':
            urgent.append([j for j in jobs if '/Images/Primary?' in j['path']][:6])
        elif item.get('Type') == 'Series':
            urgent.append([j for j in jobs if '/Images/Backdrop/0?' in j['path']
                           and any('maxWidth=' + str(width) + '&' in j['path']
                                   for width in (1920, 2560))])
    # Put both formats and the useful 1x/2x episode sizes of an opened series
    # ahead of archive poster variants. Round-robin within each tier preserves
    # whole-row fairness rather than spending a short batch on one image.
    for tier in (urgent, groups):
        for index in range(max((len(g) for g in tier), default=0)):
            for group in tier:
                if index < len(group) and group[index]['key'] not in seen:
                    queue.append(group[index])
                    seen.add(group[index]['key'])
    return queue


def open_state(path):
    state = sqlite3.connect(str(path), timeout=3)
    state.execute('PRAGMA journal_mode=WAL')
    state.execute('CREATE TABLE IF NOT EXISTS ready '
                  '(key TEXT PRIMARY KEY, done REAL NOT NULL, retry REAL NOT NULL)')
    state.execute('CREATE TABLE IF NOT EXISTS budget (day TEXT PRIMARY KEY, attempts INTEGER)')
    state.commit()
    return state


def pending(state, queue, now):
    previous = {key: (done, retry) for key, done, retry in state.execute('SELECT * FROM ready')}
    return [j for j in queue if j['key'] not in previous or
            (previous[j['key']][1] <= now and previous[j['key']][0] < now - 7 * 86400)]


def resource_reason(load, available, free, cache_bytes):
    if free < 20 * GIB:
        return 'paused_disk'
    if cache_bytes >= 8 * GIB:
        return 'paused_cache_budget'
    if load > 1.5 or available < 2500 * 1024 ** 2:
        return 'paused_resources'
    return None


def local_pressure(cache_bytes):
    mem = {k: int(v.split()[0]) for k, v in
           (line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())}
    return resource_reason(os.getloadavg()[0], mem.get('MemAvailable', 0) * 1024,
                           shutil.disk_usage('/').free, cache_bytes)


def active_playback(sessions):
    return any(s.get('NowPlayingItem') and not s.get('PlayState', {}).get('IsPaused', False)
               for s in sessions)


def warm_batch(state, queue, client, pressure, status, save, max_requests=160,
               seconds=145, now=time.time, monotonic=time.monotonic, sleep=time.sleep):
    started = monotonic()
    current = now()
    day = time.strftime('%Y-%m-%d', time.gmtime(current))
    state.execute('INSERT OR IGNORE INTO budget VALUES (?, 0)', (day,))
    used = state.execute('SELECT attempts FROM budget WHERE day=?', (day,)).fetchone()[0]
    jobs = pending(state, queue, current)
    status.update(remaining=len(jobs), daily_attempts=used,
                  total_ready=state.execute('SELECT count(*) FROM ready WHERE done>0').fetchone()[0])
    state.commit()
    errors = 0
    timings = []
    for job in jobs[:max_requests]:
        if monotonic() - started >= seconds:
            status['state'] = 'batch_complete'
            break
        reason = pressure()
        if reason:
            status['state'] = reason
            break
        if used >= DAILY_LIMIT:
            status['state'] = 'daily_budget'
            break
        # Charge before the HTTP call, including failures or interrupted runs.
        state.execute('UPDATE budget SET attempts=attempts+1 WHERE day=?', (day,))
        state.commit()
        used += 1
        status['attempted'] += 1
        status['daily_attempts'] = used
        st = monotonic()
        try:
            size = client.image(job)
            state.execute('INSERT OR REPLACE INTO ready VALUES (?, ?, 0)', (job['key'], now()))
            status['ready'] += 1
            status['by_kind'][job['kind']] = status['by_kind'].get(job['kind'], 0) + 1
            status['bytes_prepared'] += size
            status['last_image_ms'] = round((monotonic() - st) * 1000)
            timings.append(status['last_image_ms'])
            errors = 0
        except (OSError, ValueError) as error:
            code = getattr(error, 'code', None)
            transient = code is None and isinstance(error, (TimeoutError, urllib.error.URLError))
            delay = 86400 if code == 404 else 300 if transient else 21600
            state.execute('INSERT OR REPLACE INTO ready VALUES (?, 0, ?)',
                          (job['key'], now() + delay))
            status['failed'] += 1
            status['last_error'] = type(error).__name__ + (':' + str(code) if code else '')
            errors = errors + 1 if code != 404 else 0
            if code in (401, 403):
                status['state'] = 'paused_auth'
            elif errors >= 3:
                status['state'] = 'paused_errors'
        state.commit()
        status['remaining'] -= 1
        save()
        if status['state'] in ('paused_auth', 'paused_errors'):
            break
        sleep(0.2)
    else:
        status['state'] = 'batch_complete'
    status['total_ready'] = state.execute('SELECT count(*) FROM ready WHERE done>0').fetchone()[0]
    if timings:
        ordered = sorted(timings)
        status.update(image_ms_p50=ordered[len(ordered) // 2],
                      image_ms_p95=ordered[int((len(ordered) - 1) * .95)],
                      image_ms_max=ordered[-1])
    save()


@contextmanager
def locks(root):
    import fcntl
    handles = []
    try:
        # Existing workers already honor these locks. Read-only opening the
        # poster lock also works under the artwork service's ProtectSystem.
        for path, mode in ((root / 'lock', 'a'),
                           (Path('/var/lib/jellyfin-poster-warm/lock'), 'r')):
            if mode == 'r' and not path.exists():
                continue
            handle = path.open(mode)
            handles.append(handle)
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        for handle in reversed(handles):
            handle.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--plan', action='store_true', help='Read-only job plan; no image downloads')
    parser.add_argument('--max-requests', type=int, default=160)
    parser.add_argument('--series', help='Prepare one series, its seasons and up to 48 episodes')
    args = parser.parse_args()
    if not 1 <= args.max_requests <= 160:
        parser.error('max-requests must be between 1 and 160')
    if args.series is not None and not ident(args.series):
        parser.error('series must be a Jellyfin item ID')
    client = Client((ROOT / 'api-token').read_text().strip())
    started = time.monotonic()
    status = {'version': 3, 'state': 'running', 'attempted': 0, 'ready': 0,
              'failed': 0, 'by_kind': {}, 'bytes_prepared': 0}
    try:
        previous = json.loads((ROOT / 'status.json').read_text())
        for key in ('total_ready', 'remaining', 'selected_items', 'sources'):
            if key in previous:
                status[key] = previous[key]
    except (OSError, ValueError):
        pass

    def save():
        status.update(updated=time.time(), elapsed=round(time.monotonic() - started, 2))
        temporary = ROOT / 'status.tmp'
        with temporary.open('w') as handle:
            os.chmod(temporary, 0o600)
            json.dump(status, handle)
        temporary.replace(ROOT / 'status.json')

    def cache_size():
        result = subprocess.run(['du', '-sb', str(CACHE)], capture_output=True,
                                text=True, check=True, timeout=15)
        return int(result.stdout.split()[0])

    sessions = client.json('/Sessions')
    cache_bytes = cache_size()
    reason = local_pressure(cache_bytes)
    if active_playback(sessions):
        reason = 'paused_playback'
    if args.preflight:
        print(json.dumps({'auth': True, 'playing': active_playback(sessions),
                          'pause_reason': reason, 'cache_bytes': cache_bytes}))
        return
    if args.plan:
        items, sources, partial = select_items(client, series_id=args.series)
        print(json.dumps({'items': len(items), 'sources': sources, 'partial_sources': partial,
                          'pause_reason': reason, 'jobs': build_queue(items)}))
        return
    try:
        with locks(ROOT):
            if reason:
                status['state'] = reason
                save()
                return
            items, sources, partial = select_items(client, series_id=args.series)
            status.update(selected_items=len(items), sources=sources,
                          partial_sources=partial, cache_bytes=cache_bytes)
            session_checked = [time.monotonic()]

            def pressure():
                value = local_pressure(cache_bytes + status['bytes_prepared'])
                if value:
                    return value
                if time.monotonic() - session_checked[0] >= 10:
                    try:
                        if active_playback(client.json('/Sessions')):
                            return 'paused_playback'
                    except (OSError, ValueError):
                        return 'paused_health'
                    session_checked[0] = time.monotonic()
                return None

            with open_state(ROOT / 'hotset-v2.sqlite3') as state:
                warm_batch(state, build_queue(items), client, pressure, status, save,
                           max_requests=args.max_requests, seconds=max(1, 145 - (time.monotonic() - started)))
    except BlockingIOError:
        status['state'] = 'paused_other_warmer'
        save()
    print(json.dumps(status), flush=True)


if __name__ == '__main__':
    main()
