"""Authenticated dashboard review API and a durable queue consumed by the TMDB worker."""
import datetime as dt
import fcntl
import hashlib
import json
from pathlib import Path
import threading
import time
import urllib.parse
import urllib.request
import unicodedata

STATE = Path('/opt/jellyfin/tmdb-meta-state.json')
DECISIONS = Path('/opt/jellyfin/tmdb-manual-decisions.json')
LOCK = threading.RLock()
_catalog = (0, {})

def read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}

def allowed(path):
    p = Path(path)
    return (p.is_file() and not p.is_symlink() and p.resolve() == p and
            ((str(p).startswith('/opt/media/movies/') and p.suffix == '.nfo') or
             (str(p).startswith('/opt/media/shows/') and p.name == 'tvshow.nfo')))

def catalog():
    global _catalog
    with LOCK:
        if time.monotonic() - _catalog[0] < 15:
            return _catalog[1]
        state = read(STATE)
        manual = state.get('manual_review', {})
        keys = set(state.get('done', [])) | set(state.get('failed', [])) | set(manual)
        rows = {}
        for key in keys:
            # Validate the chosen file on use; don't stat all 20k paths per request.
            if not key.startswith(('/opt/media/movies/', '/opt/media/shows/')):
                continue
            p = Path(key)
            if (key.startswith('/opt/media/shows/') and p.name != 'tvshow.nfo') or p.suffix != '.nfo':
                continue
            info = manual.get(key, {})
            ident = hashlib.sha256(key.encode()).hexdigest()[:24]
            rows[ident] = dict(id=ident, path=key, title=info.get('title') or p.parent.name,
                year=info.get('year'), kind='tv' if '/shows/' in key else 'movie',
                classification=info.get('classification'), pending=key in manual or key in state.get('failed', []))
        _catalog = (time.monotonic(), rows)
        return rows

def mutate(ident, patch, expected=None):
    with LOCK, Path(str(DECISIONS) + '.lock').open('a') as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        store = read(DECISIONS)
        row = dict(store.get(ident, {}))
        if expected is not None and row.get('status') not in expected:
            return None
        row.update(patch)
        row['updated_utc'] = dt.datetime.now(dt.timezone.utc).isoformat()
        store[ident] = row
        temp = DECISIONS.with_suffix('.tmp')
        temp.write_text(json.dumps(store, ensure_ascii=False),encoding='utf-8'); temp.chmod(0o600); temp.replace(DECISIONS)
        return row

def source_key(item):
    title=' '.join(unicodedata.normalize('NFKC',str(item.get('title',''))).casefold().split())
    return hashlib.sha256(json.dumps([item.get('kind'),title,str(item.get('year') or '')],ensure_ascii=False).encode()).hexdigest()


def is_excluded(item, decisions=None, keys=None):
    decisions=read(DECISIONS) if decisions is None else decisions
    own=decisions.get(item['id'],{})
    if own.get('status')=='skipped':return True
    if own.get('exclusion_override'):return False
    key=source_key(item)
    return key in (keys if keys is not None else {r.get('source_key') for r in decisions.values() if r.get('status')=='skipped'})


def exclude(item, reason, code='no_reliable_match'):
    return mutate(item['id'],dict(status='skipped',path=item['path'],kind=item['kind'],
        source_key=source_key(item),reason=str(reason)[:600],decision_code=code,
        excluded_utc=dt.datetime.now(dt.timezone.utc).isoformat(),error=None),
        expected=(None,'pending','error','skipped'))


def listing(query):
    term = str(query.get('q', [''])[0])[:120].casefold()
    scope = str(query.get('scope', ['pending'])[0])
    if scope not in ('pending', 'skipped', 'applied', 'error', 'all'):
        raise ValueError('Geçersiz liste filtresi.')
    page = max(1, min(2000, int(query.get('page', ['1'])[0])))
    decisions = read(DECISIONS)
    keys={r.get('source_key') for r in decisions.values() if r.get('status')=='skipped'}
    rows = []
    counts = dict(pending=0, skipped=0, applied=0, queued=0, error=0)
    for ident, item in catalog().items():
        choice = decisions.get(ident, {})
        status = choice.get('status', 'pending' if item['pending'] else 'catalog')
        if status not in ('applied','queued','processing') and is_excluded(item,decisions,keys):status='skipped'
        is_pending = status in ('pending', 'queued', 'processing')
        counts['error'] += int(status=='error')
        counts['pending'] += int(is_pending)
        counts['skipped'] += int(status == 'skipped')
        counts['applied'] += int(status == 'applied')
        counts['queued'] += int(status in ('queued', 'processing'))
        if scope == 'pending' and not is_pending or scope in ('skipped', 'applied', 'error') and status != scope:
            continue
        if term and term not in (item['title'] + ' ' + Path(item['path']).parent.name).casefold():
            continue
        rows.append({k: v for k, v in item.items() if k not in ('path', 'pending')} |
                    dict(status=status, selected_title=choice.get('selected_title'),
                         tmdb_id=choice.get('tmdb_id'), error=choice.get('error'), reason=choice.get('reason')))
    rows.sort(key=lambda x: x['title'].casefold())
    page = min(page, max(1, (len(rows) + 19) // 20))
    return dict(items=rows[(page - 1) * 20:page * 20], total=len(rows), page=page,
                pages=max(1, (len(rows) + 19) // 20), counts=counts)

def tmdb(endpoint, **params):
    key = Path('/opt/jellyfin/tmdb.key').read_text().strip()
    params.update(api_key=key, language='tr-TR')
    url = 'https://api.themoviedb.org/3/' + endpoint + '?' + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'JellyPanel-review/1'}), timeout=8) as response:
            return json.load(response)
    except Exception:
        raise ValueError('TMDB yanıtı alınamadı. Biraz sonra yeniden dene.') from None

def candidate(row, kind):
    date = row.get('release_date') or row.get('first_air_date') or ''
    poster = row.get('poster_path')
    return dict(id=row['id'], kind=kind, title=row.get('title') or row.get('name'),
        original_title=row.get('original_title') or row.get('original_name'), year=date[:4],
        overview=(row.get('overview') or '')[:900],
        poster='https://image.tmdb.org/t/p/w185' + poster if poster and poster.startswith('/') else None)

def search(query):
    ident = query.get('id', [''])[0]
    item = catalog().get(ident)
    if not item or not allowed(item['path']):
        raise ValueError('Bu başlık artık bulunamıyor. Listeyi yenile.')
    text = query.get('q', [''])[0].strip()[:120]
    if len(text) < 2:
        raise ValueError('Aramak için en az iki karakter yaz.')
    rows = tmdb('search/' + item['kind'], query=text, include_adult='false').get('results', [])
    return dict(kind=item['kind'], results=[candidate(x, item['kind']) for x in rows[:10] if x.get('id')])

def decide(body):
    ident = str(body.get('id', ''))
    item = catalog().get(ident)
    if not item or not allowed(item['path']):
        raise ValueError('Başlık dosyası bulunamadı veya kapsam dışında.')
    action = body.get('action')
    existing = read(DECISIONS)
    if existing.get(ident, {}).get('status') == 'processing':
        raise ValueError('Bu başlık şu anda işleniyor. Tamamlanmasını bekle.')
    patch = dict(path=item['path'], kind=item['kind'], error=None)
    if action == 'match':
        if sum(x.get('status') in ('queued', 'processing') for x in existing.values()) >= 10:
            raise ValueError('Kuyrukta 10 seçim var. İşlenmelerini bekle.')
        value = body.get('tmdb_id')
        if isinstance(value, bool) or not isinstance(value, int) or not 0 < value < 10**9:
            raise ValueError('Geçerli bir TMDB kaydı seç.')
        row = tmdb(item['kind'] + '/' + str(value))
        if row.get('id') != value:
            raise ValueError('Seçilen TMDB kaydı doğrulanamadı.')
        patch.update(status='queued', tmdb_id=value, selected_title=row.get('title') or row.get('name'), reason=None)
        message = 'Seçim kaydedildi. TMDB işleyicisi uygun olduğunda uygulayacak.'
    elif action == 'skip':
        reason = str(body.get('reason', '')).strip()[:300]
        if not reason:
            raise ValueError('Ayırma nedenini yaz.')
        patch.update(status='skipped', reason=reason,source_key=source_key(item),exclusion_override=False)
        message = 'Başlık ayrı listeye alındı. Dosyası silinmedi.'
    elif action == 'reopen':
        patch.update(status='pending', reason=None,exclusion_override=True,source_key=None)
        message = 'Başlık yeniden inceleme listesine alındı.'
    else:
        raise ValueError('Geçersiz işlem.')
    mutate(ident, patch)
    return dict(status='ok', message=message)

def queued():
    return [(ident, row) for ident, row in read(DECISIONS).items() if row.get('status') in ('queued', 'processing')]

