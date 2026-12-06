"""Spotify public metadata extraction, YouTube Music matching with SQLite cache, and ID3/cover tagging."""
from difflib import SequenceMatcher
import html
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from .download_errors import DownloadError, TransientError

logger = logging.getLogger(__name__)

SPOTIFY_URL_RE = re.compile(
    r'^(?:/intl-[a-z]{2}(?:-[a-z]{2})?)?/(track|playlist|album)/([A-Za-z0-9]{10,32})$'
)
SPOTIFY_HOSTS = {'open.spotify.com', 'play.spotify.com'}
SPOTIFY_CDN_HOSTS = {
    'i.scdn.co',
    'mosaic.scdn.co',
    'image-cdn-ak.spotifycdn.com',
    'image-cdn-fa.spotifycdn.com',
    'seeded-session-images.scdn.co',
    'wrapped-images.spotifycdn.com',
    'blend-playlist-covers.spotifycdn.com',
    'charts-images.scdn.co',
    'dailymix-images.scdn.co',
    'lineup-images.scdn.co',
    'newjams-images.scdn.co',
    'pickasso.spotifycdn.com',
    'thisis-images.spotifycdn.com',
}
MUSIC_COVER_HOSTS = SPOTIFY_CDN_HOSTS | {
    'yt3.googleusercontent.com',
    'lh3.googleusercontent.com',
    'i.ytimg.com',
}
USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
    'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36'
)
YTM_SONGS_PARAMS = 'EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D'
CACHE_TTL_SECONDS = 30 * 86400
SEARCH_CACHE_TTL_SECONDS = 60
MAX_COLLECTION_TRACKS = 100
MAX_COVER_BYTES = 4 * 1024 * 1024
_MUSIC_SEARCH_LOCK = threading.Lock()
_MUSIC_SEARCH_CACHE = {}

_PENALTY_TERMS = (
    'karaoke', 'instrumental', 'slowed', 'reverb', 'nightcore', 'sped up', 'speed up',
    '8d', 'cover', 'reaction', 'tutorial', 'piano version', 'guitar lesson', 'live',
    'concert', 'remix', 'mashup', 'parody', 'bass boosted', 'type beat', 'acapella',
    'behind the scenes', 'making of', 'teaser', 'trailer', 'short',
)
_SOFT_PENALTY_TERMS = ('lyrics', 'lyric video')

_cache_lock = threading.Lock()
_api_token_lock = threading.Lock()
_api_token = {'token': None, 'expires_at': 0.0}
_odesli_lock = threading.Lock()
_odesli_cooldown_until = 0.0


def parse_spotify_url(url):
    """Return (kind, spotify_id) for a valid public Spotify track/playlist/album HTTPS URL, or None."""
    try:
        parts = urllib.parse.urlsplit(str(url or '').strip())
    except ValueError:
        return None
    host = (parts.hostname or '').lower()
    if parts.scheme != 'https' or host not in SPOTIFY_HOSTS or parts.username or parts.password or parts.port not in (None, 443):
        return None
    path = parts.path.rstrip('/')
    match = SPOTIFY_URL_RE.fullmatch(path)
    if not match:
        return None
    return match.group(1), match.group(2)


def canonical_spotify_url(kind, spotify_id):
    return f'https://open.spotify.com/{kind}/{spotify_id}'


_TURKISH_FOLD = str.maketrans({
    'İ': 'i', 'I': 'i', 'ı': 'i',
    'Ş': 's', 'ş': 's',
    'Ğ': 'g', 'ğ': 'g',
    'Ü': 'u', 'ü': 'u',
    'Ö': 'o', 'ö': 'o',
    'Ç': 'c', 'ç': 'c',
})


def _clean_text(value):
    if not isinstance(value, str):
        return ''
    cleaned = re.sub(r'[\x00-\x1f\x7f]+', ' ', value.replace('\u00a0', ' '))
    return re.sub(r'\s+', ' ', cleaned).strip()


def _normalize_match_text(value):
    folded = _clean_text(value).translate(_TURKISH_FOLD)
    decomposed = unicodedata.normalize('NFKD', folded)
    text = ''.join(ch for ch in decomposed if unicodedata.category(ch) != 'Mn').casefold()
    text = re.sub(r'\b(feat|ft|featuring|with)\b\.?', ' ', text)
    text = re.sub(r'[\(\[\{].*?[\)\]\}]', ' ', text)
    text = re.sub(r'[\W_]+', ' ', text, flags=re.UNICODE)
    return re.sub(r'\s+', ' ', text).strip()


def _pick_best_image(entity):
    """Select the highest-resolution HTTPS cover art URL from a Spotify embed entity."""
    candidates = []
    for key in ('visualIdentity',):
        block = entity.get(key)
        if isinstance(block, dict):
            for img in (block.get('image') or []):
                if isinstance(img, dict) and isinstance(img.get('url'), str) and img['url'].startswith('https://'):
                    w = int(img.get('maxWidth') or img.get('width') or 0)
                    candidates.append((w, img['url']))
    cover_art = entity.get('coverArt')
    if isinstance(cover_art, dict):
        for img in (cover_art.get('sources') or []):
            if isinstance(img, dict) and isinstance(img.get('url'), str) and img['url'].startswith('https://'):
                w = int(img.get('width') or 640)
                candidates.append((w, img['url']))
    if isinstance(entity.get('images'), list):
        for img in entity['images']:
            if isinstance(img, dict) and isinstance(img.get('url'), str) and img['url'].startswith('https://'):
                w = int(img.get('width') or 0)
                candidates.append((w, img['url']))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    url = candidates[0][1]
    # Upgrade 300px Spotify album art code (ab67616d00001e02) to 640px (ab67616d0000b273) when possible.
    if 'ab67616d00001e02' in url:
        return url.replace('ab67616d00001e02', 'ab67616d0000b273')
    return url


from .network_guard import validate_destination


class _ValidatedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        if req.full_url.startswith('https://') and not target.startswith('https://'):
            raise urllib.error.URLError('HTTPS downgrade blocked')
        try:
            validate_destination(target)
        except ValueError as exc:
            raise urllib.error.URLError(str(exc)) from exc
        return super().redirect_request(req, fp, code, msg, headers, target)


_SAFE_OPENER = urllib.request.build_opener(_ValidatedRedirectHandler())


def _safe_urlopen(req, *, timeout=10):
    target = req.full_url if isinstance(req, urllib.request.Request) else str(req)
    try:
        validate_destination(target)
    except ValueError as exc:
        raise urllib.error.URLError(str(exc)) from exc
    return _SAFE_OPENER.open(req, timeout=timeout)


def _http_get_text(url, *, headers=None, timeout=12):
    req_headers = {'User-Agent': USER_AGENT, 'Accept-Language': 'en-US,en;q=0.9'}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    try:
        with _safe_urlopen(req, timeout=timeout) as resp:
            return resp.read(2 * 1024 * 1024).decode('utf-8', 'replace')
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise DownloadError('Spotify içeriği bulunamadı veya gizli. Herkese açık bir şarkı, albüm ya da çalma listesi bağlantısı kullan.', 'no_media') from exc
        if exc.code == 429:
            raise TransientError('Spotify şu an yoğun. Birkaç saniye sonra tekrar dene.', 'rate_limit') from exc
        raise TransientError('Spotify bilgileri şu an alınamadı. Kısa bir aradan sonra tekrar dene.', 'network') from exc
    except urllib.error.URLError as exc:
        raise TransientError('Spotify bağlantısına ulaşılamadı. Kısa bir aradan sonra tekrar dene.', 'network') from exc


def _extract_release_year(raw):
    if isinstance(raw, dict):
        raw = raw.get('isoString') or raw.get('year') or ''
    matched = re.search(r'\b(19\d{2}|20\d{2})\b', str(raw or ''))
    return matched.group(1) if matched else ''


def _spotify_credentials_configured():
    return bool(os.environ.get('SPOTIFY_CLIENT_ID', '').strip() and os.environ.get('SPOTIFY_CLIENT_SECRET', '').strip())


def _spotify_api_token():
    client_id = os.environ.get('SPOTIFY_CLIENT_ID', '').strip()
    client_secret = os.environ.get('SPOTIFY_CLIENT_SECRET', '').strip()
    if not client_id or not client_secret:
        return None
    import base64
    with _api_token_lock:
        now = time.time()
        if _api_token['token'] and _api_token['expires_at'] > now + 30:
            return _api_token['token']
    auth = base64.b64encode(f'{client_id}:{client_secret}'.encode('utf-8')).decode('ascii')
    body = urllib.parse.urlencode({'grant_type': 'client_credentials'}).encode('ascii')
    req = urllib.request.Request(
        'https://accounts.spotify.com/api/token',
        data=body,
        headers={
            'Authorization': f'Basic {auth}',
            'Content-Type': 'application/x-www-form-urlencoded',
            'User-Agent': USER_AGENT,
        },
    )
    try:
        with _safe_urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read(65536).decode('utf-8', 'replace'))
    except Exception:
        return None
    token = data.get('access_token')
    expires = int(data.get('expires_in') or 3600)
    if not token:
        return None
    with _api_token_lock:
        _api_token['token'] = token
        _api_token['expires_at'] = time.time() + max(60, expires)
    return token


def _fetch_via_web_api(kind, spotify_id):
    token = _spotify_api_token()
    if not token:
        return None
    endpoint = f'https://api.spotify.com/v1/{kind}s/{spotify_id}'
    try:
        data = json.loads(_http_get_text(endpoint, headers={'Authorization': f'Bearer {token}'}, timeout=10))
    except Exception:
        return None
    if kind == 'track':
        artists = [_clean_text(a.get('name')) for a in (data.get('artists') or []) if isinstance(a, dict) and a.get('name')]
        artist_str = ', '.join(artists) or 'Spotify'
        title = _clean_text(data.get('name')) or 'Şarkı'
        album_obj = data.get('album') or {}
        thumb = _pick_best_image(album_obj)
        dur = round(float(data.get('duration_ms') or 0) / 1000.0, 3) or None
        return dict(
            kind='track',
            id=spotify_id,
            url=canonical_spotify_url('track', spotify_id),
            title=title,
            artists=artists,
            artist=artist_str,
            album=_clean_text(album_obj.get('name')),
            release_year=_extract_release_year(album_obj.get('release_date')),
            duration=dur,
            thumbnail=thumb,
            isrc=(data.get('external_ids') or {}).get('isrc') or '',
        )
    thumb = _pick_best_image(data)
    title = _clean_text(data.get('name')) or ('Albüm' if kind == 'album' else 'Çalma Listesi')
    owner = (
        ', '.join(_clean_text(a.get('name')) for a in (data.get('artists') or []) if isinstance(a, dict) and a.get('name'))
        if kind == 'album'
        else _clean_text((data.get('owner') or {}).get('display_name'))
    )
    tracks_obj = data.get('tracks') or {}
    raw_items = list(tracks_obj.get('items') or [])
    total = int(tracks_obj.get('total') or len(raw_items))
    tracks = []
    for raw in raw_items:
        item = raw.get('track') if kind == 'playlist' and isinstance(raw, dict) else raw
        if not isinstance(item, dict) or item.get('type') not in (None, 'track'):
            continue
        tid = item.get('id')
        if not isinstance(tid, str) or not re.fullmatch(r'[A-Za-z0-9]{10,32}', tid):
            continue
        artists = [_clean_text(a.get('name')) for a in (item.get('artists') or []) if isinstance(a, dict) and a.get('name')]
        album_obj = item.get('album') if isinstance(item.get('album'), dict) else {}
        t_thumb = _pick_best_image(album_obj) or thumb
        dur = round(float(item.get('duration_ms') or 0) / 1000.0, 3) or None
        tracks.append(dict(
            index=len(tracks) + 1,
            id=tid,
            url=canonical_spotify_url('track', tid),
            title=_clean_text(item.get('name')) or 'Şarkı',
            artists=artists,
            artist=', '.join(artists),
            album=_clean_text(album_obj.get('name')) or (title if kind == 'album' else ''),
            duration=dur,
            thumbnail=t_thumb,
        ))
        if len(tracks) >= MAX_COLLECTION_TRACKS:
            break
    if not tracks:
        return None
    return dict(
        kind=kind,
        id=spotify_id,
        url=canonical_spotify_url(kind, spotify_id),
        title=title,
        owner=owner,
        thumbnail=thumb,
        total_tracks=max(total, len(tracks)),
        tracks=tracks,
    )


def _extract_track_id_from_uri(uri):
    if not isinstance(uri, str):
        return None
    match = re.search(r'spotify:track:([A-Za-z0-9]{10,32})$', uri.strip())
    return match.group(1) if match else None


def _parse_embed_entity(kind, spotify_id, entity):
    if kind == 'track':
        artists = [
            _clean_text(a.get('name'))
            for a in (entity.get('artists') or [])
            if isinstance(a, dict) and a.get('name')
        ]
        if not artists and entity.get('subtitle'):
            artists = [_clean_text(part) for part in _clean_text(entity['subtitle']).split(',') if _clean_text(part)]
        title = _clean_text(entity.get('name') or entity.get('title')) or 'Şarkı'
        dur_ms = entity.get('duration') or 0
        dur = round(float(dur_ms) / 1000.0, 3) if dur_ms else None
        thumb = _pick_best_image(entity)
        return dict(
            kind='track',
            id=spotify_id,
            url=canonical_spotify_url('track', spotify_id),
            title=title,
            artists=artists,
            artist=', '.join(artists) or 'Spotify',
            album=_clean_text(entity.get('albumName') or ''),
            release_year=_extract_release_year(entity.get('releaseDate')),
            duration=dur,
            thumbnail=thumb,
            isrc='',
        )
    thumb = _pick_best_image(entity)
    title = _clean_text(entity.get('name') or entity.get('title')) or ('Albüm' if kind == 'album' else 'Çalma Listesi')
    owner = _clean_text(entity.get('subtitle') or '')
    raw_list = entity.get('trackList') or []
    tracks = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        tid = _extract_track_id_from_uri(item.get('uri'))
        if not tid:
            continue
        artist_raw = _clean_text(item.get('subtitle') or '')
        artists = [a.strip() for a in artist_raw.split(',') if a.strip()]
        dur_ms = item.get('duration') or 0
        dur = round(float(dur_ms) / 1000.0, 3) if dur_ms else None
        tracks.append(dict(
            index=len(tracks) + 1,
            id=tid,
            url=canonical_spotify_url('track', tid),
            title=_clean_text(item.get('title')) or 'Şarkı',
            artists=artists,
            artist=', '.join(artists) or owner,
            album=title if kind == 'album' else '',
            duration=dur,
            thumbnail=thumb,
        ))
        if len(tracks) >= MAX_COLLECTION_TRACKS:
            break
    if not tracks:
        raise DownloadError('Bu Spotify listesinde indirilebilecek herkese açık şarkı bulunamadı.', 'no_media')
    return dict(
        kind=kind,
        id=spotify_id,
        url=canonical_spotify_url(kind, spotify_id),
        title=title,
        owner=owner,
        thumbnail=thumb,
        total_tracks=len(raw_list),
        tracks=tracks,
    )


def _fetch_track_oembed_fallback(spotify_id):
    canonical = canonical_spotify_url('track', spotify_id)
    oembed_url = 'https://open.spotify.com/oembed?url=' + urllib.parse.quote(canonical, safe='')
    data = json.loads(_http_get_text(oembed_url, timeout=10))
    raw_title = _clean_text(data.get('title'))
    thumb = data.get('thumbnail_url') if isinstance(data.get('thumbnail_url'), str) and data['thumbnail_url'].startswith('https://') else None
    if not raw_title:
        raise DownloadError('Spotify şarkı bilgileri alınamadı.', 'no_media')
    return dict(
        kind='track',
        id=spotify_id,
        url=canonical,
        title=raw_title,
        artists=[],
        artist='',
        album='',
        release_year='',
        duration=None,
        thumbnail=thumb,
        isrc='',
    )


def fetch_spotify_metadata(url):
    """Fetch public Spotify metadata for a track, playlist, or album."""
    parsed = parse_spotify_url(url)
    if not parsed:
        raise ValueError('Geçerli bir herkese açık Spotify şarkı, albüm veya çalma listesi bağlantısı gir.')
    kind, spotify_id = parsed
    via_api = _fetch_via_web_api(kind, spotify_id)
    if via_api:
        return via_api
    embed_url = f'https://open.spotify.com/embed/{kind}/{spotify_id}'
    html_text = _http_get_text(embed_url, timeout=12)
    match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html_text, re.S)
    if match:
        try:
            payload = json.loads(match.group(1))
            entity = (
                payload.get('props', {})
                .get('pageProps', {})
                .get('state', {})
                .get('data', {})
                .get('entity', {})
            )
            if isinstance(entity, dict) and (entity.get('name') or entity.get('title') or entity.get('trackList')):
                return _parse_embed_entity(kind, spotify_id, entity)
        except (json.JSONDecodeError, KeyError, TypeError):
            pass
    if kind == 'track':
        return _fetch_track_oembed_fallback(spotify_id)
    raise DownloadError(
        'Spotify çalma listesi veya albümü okunamadı. Listenin herkese açık olduğundan emin ol.',
        'no_media',
    )


# --- SQLite Match Cache ---

_cache_conns = {}
_mem_match_cache = {}
_MEM_MATCH_CACHE_MAX = 1024


def cache_db_path(data_dir):
    """Return the SQLite match cache file path inside data_dir."""
    return Path(data_dir) / 'spotify_cache.sqlite3'


_cache_db_path = cache_db_path


def clear_match_cache(data_dir=None):
    """Clear in-memory and optionally persistent Spotify match cache entries."""
    with _cache_lock:
        if data_dir:
            prefix = str(data_dir)
            for key in [k for k in _mem_match_cache if k[0] == prefix]:
                _mem_match_cache.pop(key, None)
        else:
            _mem_match_cache.clear()
        if not data_dir:
            return 0
        path = cache_db_path(data_dir)
        if not path.is_file():
            return 0
        try:
            conn, should_close = _open_cache(data_dir)
            try:
                cur = conn.execute('DELETE FROM spotify_matches')
                conn.commit()
                return int(cur.rowcount or 0)
            finally:
                if should_close:
                    conn.close()
        except sqlite3.Error:
            return 0


def _open_cache(data_dir):
    path = _cache_db_path(data_dir)
    key = str(path.resolve())
    if os.name != 'nt':
        conn = _cache_conns.get(key)
        if conn is not None:
            return conn, False
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=5, check_same_thread=False)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA synchronous=NORMAL')
    conn.execute(
        'CREATE TABLE IF NOT EXISTS spotify_matches ('
        'spotify_id TEXT PRIMARY KEY, '
        'youtube_id TEXT NOT NULL, '
        'yt_title TEXT, '
        'duration REAL, '
        'matched_at REAL NOT NULL)'
    )
    if os.name != 'nt':
        _cache_conns[key] = conn
        return conn, False
    return conn, True


def get_cached_match(data_dir, spotify_id):
    if not data_dir or not spotify_id:
        return None
    mem_key = (str(data_dir), spotify_id)
    now = time.time()
    with _cache_lock:
        hit = _mem_match_cache.get(mem_key)
        if hit is not None:
            matched_at, value = hit
            if now - matched_at <= CACHE_TTL_SECONDS:
                return dict(value)
            _mem_match_cache.pop(mem_key, None)
        try:
            conn, should_close = _open_cache(data_dir)
            try:
                row = conn.execute(
                    'SELECT youtube_id, yt_title, duration, matched_at FROM spotify_matches WHERE spotify_id = ?',
                    (spotify_id,),
                ).fetchone()
            finally:
                if should_close:
                    conn.close()
        except sqlite3.Error:
            return None
        if not row:
            return None
        yt_id, yt_title, dur, matched_at = row
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}', str(yt_id or '')):
            return None
        ts = float(matched_at or 0)
        if now - ts > CACHE_TTL_SECONDS:
            return None
        result = {'youtube_id': yt_id, 'title': yt_title or '', 'duration': dur}
        if len(_mem_match_cache) >= _MEM_MATCH_CACHE_MAX:
            _mem_match_cache.clear()
        _mem_match_cache[mem_key] = (ts, result)
        return dict(result)


_last_cache_prune = 0.0


def save_cached_match(data_dir, spotify_id, youtube_id, yt_title='', duration=None):
    global _last_cache_prune
    if not data_dir or not spotify_id or not re.fullmatch(r'[A-Za-z0-9_-]{11}', str(youtube_id or '')):
        return
    now = time.time()
    clean_title = str(yt_title or '')[:200]
    mem_key = (str(data_dir), spotify_id)
    with _cache_lock:
        if len(_mem_match_cache) >= _MEM_MATCH_CACHE_MAX:
            expired_mem = [k for k, (ts_val, _) in _mem_match_cache.items() if now - ts_val > CACHE_TTL_SECONDS]
            for k in expired_mem:
                _mem_match_cache.pop(k, None)
            if len(_mem_match_cache) >= _MEM_MATCH_CACHE_MAX:
                _mem_match_cache.clear()
        _mem_match_cache[mem_key] = (now, {'youtube_id': youtube_id, 'title': clean_title, 'duration': duration})
        try:
            conn, should_close = _open_cache(data_dir)
            try:
                conn.execute(
                    'INSERT OR REPLACE INTO spotify_matches (spotify_id, youtube_id, yt_title, duration, matched_at) '
                    'VALUES (?, ?, ?, ?, ?)',
                    (spotify_id, youtube_id, clean_title, duration, now),
                )
                if now - _last_cache_prune >= 3600:
                    conn.execute('DELETE FROM spotify_matches WHERE matched_at < ?', (now - CACHE_TTL_SECONDS,))
                    _last_cache_prune = now
                conn.commit()
            finally:
                if should_close:
                    conn.close()
        except sqlite3.Error:
            pass


def invalidate_cached_match(data_dir, spotify_id):
    if not data_dir or not spotify_id:
        return
    mem_key = (str(data_dir), spotify_id)
    with _cache_lock:
        _mem_match_cache.pop(mem_key, None)
        try:
            conn, should_close = _open_cache(data_dir)
            try:
                conn.execute('DELETE FROM spotify_matches WHERE spotify_id = ?', (spotify_id,))
                conn.commit()
            finally:
                if should_close:
                    conn.close()
        except sqlite3.Error:
            pass


# --- YouTube Music Matching & Scoring ---

def _parse_clock_seconds(text):
    matched = re.fullmatch(r'(?:(\d{1,2}):)?(\d{1,2}):(\d{2})', (text or '').strip())
    if not matched:
        return None
    hours = int(matched.group(1) or 0)
    minutes = int(matched.group(2))
    seconds = int(matched.group(3))
    return hours * 3600 + minutes * 60 + seconds


def _extract_yt_id(url):
    if not isinstance(url, str):
        return None
    matched = re.search(r'(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})', url)
    return matched.group(1) if matched else None


def _try_odesli_match(spotify_id):
    global _odesli_cooldown_until
    api_key = os.environ.get('ODESLI_API_KEY', '').strip()
    if not api_key:
        return None
    with _odesli_lock:
        if time.time() < _odesli_cooldown_until:
            return None
    canonical = canonical_spotify_url('track', spotify_id)
    url = (
        'https://api.song.link/v1-alpha.1/links?url='
        + urllib.parse.quote(canonical, safe='')
        + '&key=' + urllib.parse.quote(api_key, safe='')
    )
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    try:
        with _safe_urlopen(req, timeout=4) as resp:
            data = json.loads(resp.read(512 * 1024).decode('utf-8', 'replace'))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 429):
            with _odesli_lock:
                _odesli_cooldown_until = time.time() + 300
        return None
    except Exception:
        return None
    links = data.get('linksByPlatform') or {}
    for key in ('youtubeMusic', 'youtube'):
        link = links.get(key) or {}
        yt_id = _extract_yt_id(link.get('url'))
        if yt_id:
            entity = (data.get('entitiesByUniqueId') or {}).get(link.get('entityUniqueId')) or {}
            return {'youtube_id': yt_id, 'title': _clean_text(entity.get('title')), 'duration': None}
    return None


def spotify_source(candidate):
    """Describe the YouTube record selected for a Spotify track."""
    video_id = candidate['youtube_id']
    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        return None
    url = f'https://www.youtube.com/watch?v={video_id}'
    title = _clean_text(candidate.get('title'))[:300]
    if not title:
        endpoint = 'https://www.youtube.com/oembed?' + urllib.parse.urlencode({'url': url, 'format': 'json'})
        request = urllib.request.Request(endpoint, headers={'User-Agent': USER_AGENT})
        try:
            with _safe_urlopen(request, timeout=3) as response:
                details = json.loads(response.read(16384))
            if isinstance(details, dict):
                title = _clean_text(details.get('title'))[:300]
        except (OSError, ValueError):
            pass
    return dict(title=title, url=url)


def _iter_ytm_renderers(node):
    if isinstance(node, dict):
        renderer = node.get('musicResponsiveListItemRenderer')
        if isinstance(renderer, dict):
            yield renderer
        for value in node.values():
            yield from _iter_ytm_renderers(value)
    elif isinstance(node, list):
        for item in node:
            yield from _iter_ytm_renderers(item)


def _runs_text(column):
    runs = (column or {}).get('musicResponsiveListItemFlexColumnRenderer', {}).get('text', {}).get('runs') or []
    return ''.join(r.get('text', '') for r in runs if isinstance(r, dict))


def _ytm_search(query, *, songs_only=True, timeout=10):
    payload = {
        'context': {
            'client': {
                'clientName': 'WEB_REMIX',
                'clientVersion': '1.20260101.01.00',
                'hl': 'en',
                'gl': 'US',
            }
        },
        'query': query,
    }
    if songs_only:
        payload['params'] = YTM_SONGS_PARAMS
    req = urllib.request.Request(
        'https://music.youtube.com/youtubei/v1/search?prettyPrint=false',
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'User-Agent': USER_AGENT,
            'Content-Type': 'application/json',
            'Origin': 'https://music.youtube.com',
            'Referer': 'https://music.youtube.com/',
        },
    )
    try:
        with _safe_urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read(2 * 1024 * 1024).decode('utf-8', 'replace'))
    except Exception:
        return []
    candidates = []
    seen = set()
    for renderer in _iter_ytm_renderers(data):
        vid = (renderer.get('playlistItemData') or {}).get('videoId')
        if not vid:
            vid = (
                renderer.get('overlay', {})
                .get('musicItemThumbnailOverlayRenderer', {})
                .get('content', {})
                .get('musicPlayButtonRenderer', {})
                .get('playNavigationEndpoint', {})
                .get('watchEndpoint', {})
                .get('videoId')
            )
        if not isinstance(vid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{11}', vid) or vid in seen:
            continue
        seen.add(vid)
        cols = renderer.get('flexColumns') or []
        title = _clean_text(_runs_text(cols[0])) if len(cols) > 0 else ''
        meta_text = _clean_text(_runs_text(cols[1])) if len(cols) > 1 else ''
        parts = [p.strip() for p in re.split(r'\s*[•·]\s*', meta_text) if p.strip()]
        dur = None
        if parts:
            parsed_dur = _parse_clock_seconds(parts[-1])
            if parsed_dur is not None:
                dur = parsed_dur
                parts = parts[:-1]
        if parts and parts[0].lower() in ('song', 'video', 'şarkı', 'single'):
            parts = parts[1:]
        artist_text = parts[0] if parts else ''
        album_text = parts[1] if len(parts) > 1 else ''
        thumbs = (
            renderer.get('thumbnail', {})
            .get('musicThumbnailRenderer', {})
            .get('thumbnail', {})
            .get('thumbnails')
            or []
        )
        thumb_url = None
        if thumbs:
            best_t = max(
                (t for t in thumbs if isinstance(t, dict) and isinstance(t.get('url'), str) and t['url'].startswith('https://')),
                key=lambda t: int(t.get('width') or 0),
                default=None,
            )
            if best_t:
                thumb_url = re.sub(r'=w\d+-h\d+-', '=w320-h320-', best_t['url'])
        candidates.append(dict(
            youtube_id=vid,
            title=title,
            artist=artist_text,
            album=album_text,
            meta=meta_text,
            duration=dur,
            thumbnail=thumb_url,
            is_song_catalog=songs_only,
        ))
        if len(candidates) >= 12:
            break
    return candidates


def score_candidate(track, candidate):
    """Score a YouTube/YTM candidate against a Spotify track (higher is better)."""
    sp_title = _normalize_match_text(track.get('title') or '')
    sp_artists = [_normalize_match_text(a) for a in (track.get('artists') or []) if _normalize_match_text(a)]
    if not sp_artists and track.get('artist'):
        sp_artists = [_normalize_match_text(a) for a in str(track['artist']).split(',') if _normalize_match_text(a)]

    c_title_raw = _clean_text(candidate.get('title') or '')
    c_artist_raw = _clean_text(candidate.get('artist') or '')
    c_title = _normalize_match_text(c_title_raw)
    c_artist = _normalize_match_text(c_artist_raw)
    c_combined = f'{c_artist} {c_title}'.strip()

    score = 0.0
    if candidate.get('is_song_catalog'):
        score += 18.0

    # Title similarity (0..50)
    if sp_title and c_title:
        ratio = SequenceMatcher(None, sp_title, c_title).ratio()
        if sp_title == c_title:
            score += 50.0
        elif sp_title in c_title or c_title in sp_title:
            score += 36.0 + 10.0 * ratio
        else:
            score += 42.0 * ratio

    # Artist overlap (0..32)
    if sp_artists:
        primary = sp_artists[0]
        if primary and (primary in c_artist or primary in c_combined):
            score += 26.0
        else:
            best_artist_ratio = max(
                SequenceMatcher(None, primary, c_artist).ratio() if c_artist else 0.0,
                SequenceMatcher(None, primary, c_title).ratio() if c_title else 0.0,
            )
            score += 22.0 * best_artist_ratio
        if len(sp_artists) > 1 and any(a in c_combined for a in sp_artists[1:]):
            score += 6.0

    # Duration proximity (-40..+45)
    sp_dur = track.get('duration')
    c_dur = candidate.get('duration')
    if sp_dur and c_dur:
        diff = abs(float(c_dur) - float(sp_dur))
        if diff <= 3.0:
            score += 45.0
        elif diff <= 8.0:
            score += 32.0
        elif diff <= 16.0:
            score += 14.0
        elif diff <= 30.0:
            score -= 6.0
        elif diff <= 60.0:
            score -= 22.0
        else:
            score -= 42.0

    # Official channel / topic signal
    if 'topic' in c_artist_raw.lower() or 'vevo' in c_artist_raw.lower():
        score += 6.0

    # Penalize unwanted variants unless Spotify title itself asks for them
    sp_raw_lower = _clean_text(track.get('title') or '').lower()
    cand_lower = f'{c_title_raw} {c_artist_raw} {candidate.get("meta") or ""}'.lower()
    for term in _PENALTY_TERMS:
        if term in cand_lower and term not in sp_raw_lower:
            score -= 28.0
            break
    else:
        for term in _SOFT_PENALTY_TERMS:
            if term in cand_lower and term not in sp_raw_lower:
                score -= 4.0
                break

    return round(score, 2)


def _ytdlp_search_fallback(track, ytdlp_search_fn):
    if not callable(ytdlp_search_fn):
        return []
    artist = (track.get('artists') or [track.get('artist') or ''])[0]
    query = f'{artist} {track.get("title") or ""}'.strip()
    try:
        entries = ytdlp_search_fn(query) or []
    except Exception:
        return []
    candidates = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        vid = item.get('id')
        if not isinstance(vid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{11}', vid):
            continue
        candidates.append(dict(
            youtube_id=vid,
            title=_clean_text(item.get('title') or ''),
            artist=_clean_text(item.get('uploader') or item.get('channel') or ''),
            meta='',
            duration=item.get('duration'),
            is_song_catalog=False,
        ))
    return candidates


def match_spotify_candidates(track, *, data_dir=None, ytdlp_search_fn=None, exclude_ids=None, include_fallback=False, limit=4):
    """Return a ranked list of YouTube candidate dicts for a Spotify track, skipping excluded IDs."""
    excluded = set(exclude_ids or ())
    spotify_id = track.get('id') or ''
    if not include_fallback:
        cached = get_cached_match(data_dir, spotify_id)
        if cached and cached['youtube_id'] not in excluded:
            return [dict(
                youtube_id=cached['youtube_id'],
                url=f'https://www.youtube.com/watch?v={cached["youtube_id"]}',
                title=cached.get('title') or cached.get('yt_title') or '',
                duration=cached.get('duration'),
                score=100.0,
                from_cache=True,
            )]

        odesli = _try_odesli_match(spotify_id)
        if odesli and odesli['youtube_id'] not in excluded:
            return [dict(
                youtube_id=odesli['youtube_id'],
                url=f'https://www.youtube.com/watch?v={odesli["youtube_id"]}',
                title=odesli.get('title') or '',
                duration=odesli.get('duration'),
                score=99.0,
                from_cache=False,
            )]

    primary_artist = (track.get('artists') or [track.get('artist') or ''])[0]
    query = f'{primary_artist} {track.get("title") or ""}'.strip()
    if not query:
        raise DownloadError('Spotify şarkı adı çözülemedi.', 'no_media')

    raw_candidates = []
    if not include_fallback:
        raw_candidates.extend(_ytm_search(query, songs_only=True))
        usable = [c for c in raw_candidates if c.get('youtube_id') not in excluded]
        if not usable or max(score_candidate(track, c) for c in usable) < 55.0:
            raw_candidates.extend(_ytm_search(query, songs_only=False))
        usable = [c for c in raw_candidates if c.get('youtube_id') not in excluded]
        if not usable or max(score_candidate(track, c) for c in usable) < 42.0:
            raw_candidates.extend(_ytdlp_search_fallback(track, ytdlp_search_fn))
    else:
        # Fallback mode after an unavailable/geo-blocked Art Track: prefer playable YouTube video uploads.
        raw_candidates.extend(_ytm_search(query, songs_only=False))
        raw_candidates.extend(_ytdlp_search_fallback(track, ytdlp_search_fn))

    by_id = {}
    for cand in raw_candidates:
        vid = cand.get('youtube_id')
        if not vid or vid in excluded:
            continue
        sc = score_candidate(track, cand)
        prev = by_id.get(vid)
        if prev is None or sc > prev['score']:
            by_id[vid] = dict(
                youtube_id=vid,
                url=f'https://www.youtube.com/watch?v={vid}',
                title=cand.get('title') or '',
                duration=cand.get('duration'),
                score=sc,
                from_cache=False,
            )

    min_score = 15.0 if include_fallback else 20.0
    ranked = sorted((c for c in by_id.values() if c['score'] >= min_score), key=lambda c: c['score'], reverse=True)
    return ranked[:limit]


def match_spotify_track(track, *, data_dir=None, ytdlp_search_fn=None):
    """Resolve a Spotify track dict to a verified YouTube watch URL using cache + YTM Songs + fallback."""
    candidates = match_spotify_candidates(track, data_dir=data_dir, ytdlp_search_fn=ytdlp_search_fn, limit=1)
    if not candidates:
        raise DownloadError('Bu Spotify şarkısı için eşleşen bir ses kaynağı bulunamadı.', 'no_media')
    best = candidates[0]
    if not best.get('from_cache'):
        save_cached_match(data_dir, track.get('id') or '', best['youtube_id'], best.get('title', ''), best.get('duration'))
    return best['url'], best['youtube_id']


def search_spotify_tracks(query, *, limit=10):
    """Search Spotify Web API tracks when client credentials are configured; return None if unconfigured."""
    token = _spotify_api_token()
    if not token:
        return None
    q = _clean_text(query)[:140]
    if not q:
        return []
    params = urllib.parse.urlencode({'q': q, 'type': 'track', 'limit': str(max(1, min(15, int(limit))))})
    endpoint = f'https://api.spotify.com/v1/search?{params}'
    try:
        data = json.loads(_http_get_text(endpoint, headers={'Authorization': f'Bearer {token}'}, timeout=8))
    except Exception:
        return []
    out = []
    for item in ((data.get('tracks') or {}).get('items') or []):
        if not isinstance(item, dict):
            continue
        sid = str(item.get('id') or '').strip()
        if not sid:
            continue
        artists = [_clean_text(a.get('name')) for a in (item.get('artists') or []) if isinstance(a, dict) and a.get('name')]
        album_obj = item.get('album') or {}
        out.append(dict(
            source='spotify',
            source_label='Spotify',
            id=sid,
            url=canonical_spotify_url('track', sid),
            title=_clean_text(item.get('name')) or 'Şarkı',
            artist=', '.join(artists) or 'Spotify',
            artists=artists,
            album=_clean_text(album_obj.get('name')),
            duration=round(float(item.get('duration_ms') or 0) / 1000.0, 3) or None,
            thumbnail=_pick_best_image(album_obj),
        ))
    return out


def search_music_tracks(query, *, source='all', limit=12):
    """Search YouTube Music and optionally Spotify tracks with a short in-memory cache."""
    q = _clean_text(query)[:140]
    if len(q) < 2:
        return {'items': [], 'spotify_configured': _spotify_credentials_configured()}
    src = source if source in ('all', 'ytm', 'spotify') else 'all'
    cap = max(1, min(20, int(limit)))
    cache_key = (src, q.lower(), cap)
    now = time.monotonic()
    with _MUSIC_SEARCH_LOCK:
        cached = _MUSIC_SEARCH_CACHE.get(cache_key)
        if cached and now - cached[0] < SEARCH_CACHE_TTL_SECONDS:
            return cached[1]

    has_spotify = bool(_spotify_api_token())
    ytm_items = []
    sp_items = []

    def _run_ytm():
        for cand in _ytm_search(q, songs_only=True, timeout=8)[:cap]:
            vid = cand['youtube_id']
            ytm_items.append(dict(
                source='ytm',
                source_label='YouTube Music',
                id=vid,
                url=f'https://music.youtube.com/watch?v={vid}',
                title=cand.get('title') or 'Şarkı',
                artist=cand.get('artist') or 'YouTube Music',
                artists=[cand['artist']] if cand.get('artist') else [],
                album=cand.get('album') or '',
                duration=cand.get('duration'),
                thumbnail=cand.get('thumbnail'),
            ))

    def _run_spotify():
        res = search_spotify_tracks(q, limit=cap)
        if isinstance(res, list):
            sp_items.extend(res)

    if src == 'ytm':
        _run_ytm()
    elif src == 'spotify':
        if has_spotify:
            _run_spotify()
    else:
        if has_spotify:
            t1 = threading.Thread(target=_run_ytm, daemon=True)
            t2 = threading.Thread(target=_run_spotify, daemon=True)
            t1.start()
            t2.start()
            t1.join(timeout=9)
            t2.join(timeout=9)
        else:
            _run_ytm()

    combined = []
    if src == 'all' and sp_items and ytm_items:
        for i in range(max(len(sp_items), len(ytm_items))):
            if i < len(sp_items):
                combined.append(sp_items[i])
            if i < len(ytm_items):
                combined.append(ytm_items[i])
        combined = combined[:cap]
    elif src == 'spotify':
        combined = sp_items[:cap]
    else:
        combined = (sp_items or ytm_items)[:cap]

    result = {'items': combined, 'spotify_configured': has_spotify}
    with _MUSIC_SEARCH_LOCK:
        for k in [k for k, (ts, _) in _MUSIC_SEARCH_CACHE.items() if now - ts >= SEARCH_CACHE_TTL_SECONDS]:
            _MUSIC_SEARCH_CACHE.pop(k, None)
        if len(_MUSIC_SEARCH_CACHE) >= 128:
            oldest = min(_MUSIC_SEARCH_CACHE, key=lambda k: _MUSIC_SEARCH_CACHE[k][0])
            _MUSIC_SEARCH_CACHE.pop(oldest, None)
        _MUSIC_SEARCH_CACHE[cache_key] = (now, result)
    return result


# --- Cover Art Download & FFmpeg ID3 Tag Embedding ---

def _download_spotify_cover(url, dest_path, *, timeout=4.5):
    if not isinstance(url, str) or not url.startswith('https://'):
        return None
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or '').lower()
    if host not in MUSIC_COVER_HOSTS:
        return None
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    try:
        with _safe_urlopen(req, timeout=timeout) as resp:
            raw = resp.read(MAX_COVER_BYTES + 1)
    except Exception:
        return None
    if not raw or len(raw) > MAX_COVER_BYTES:
        return None
    if not (raw.startswith(b'\xff\xd8\xff') or raw.startswith(b'\x89PNG\r\n\x1a\n') or (raw[:4] == b'RIFF' and raw[8:12] == b'WEBP')):
        return None
    dest_path = Path(dest_path)
    tmp_path = dest_path.with_name(f'{dest_path.name}.{threading.get_ident()}.tmp')
    try:
        tmp_path.write_bytes(raw)
        tmp_path.replace(dest_path)
    except OSError:
        tmp_path.unlink(missing_ok=True)
        return None
    return dest_path


def download_spotify_cover(url, dest_path):
    return _download_spotify_cover(url, dest_path)


def _ffmpeg_binary(ffmpeg_dir):
    ffmpeg_bin = str(Path(ffmpeg_dir) / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg'))
    return ffmpeg_bin if Path(ffmpeg_bin).is_file() else str(Path(ffmpeg_dir) / 'ffmpeg')


def _append_cover_and_id3(cmd, track, cover_file, *, audio_codec_args, audio_format='mp3', embed_cover=True):
    """Append audio codec, optional square-cropped cover art mapping, and metadata flags to an FFmpeg command."""
    fmt = audio_format if audio_format in ('mp3', 'm4a', 'opus', 'flac', 'wav') else 'mp3'
    attach_cover = bool(embed_cover and cover_file and fmt not in ('opus', 'wav'))
    if attach_cover:
        cmd.extend(['-max_pixels', '36000000', '-protocol_whitelist', 'file,pipe', '-i', str(cover_file), '-map', '0:a:0', '-map', '1:v:0', *audio_codec_args])
        cmd.extend([
            '-vf', "crop='min(iw,ih)':'min(iw,ih)',scale='min(1000,iw)':-2",
            '-c:v', 'mjpeg', '-q:v', '3',
            '-disposition:v:0', 'attached_pic',
            '-metadata:s:v', 'title=Album cover',
            '-metadata:s:v', 'comment=Cover (front)',
        ])
    else:
        cmd.extend(['-map', '0:a:0', *audio_codec_args])
    if fmt == 'mp3':
        cmd.extend(['-id3v2_version', '3'])
    elif fmt == 'm4a':
        cmd.extend(['-movflags', '+faststart'])
    for key, tag_name in (('title', 'title'), ('artist', 'artist'), ('album', 'album'), ('release_year', 'date')):
        val = _clean_text(track.get(key) or '')
        if val:
            cmd.extend(['-metadata', f'{tag_name}={val}'])
    cmd.extend(['-metadata', 'comment=linkten.app'])


def _audio_codec_args_for_format(audio_format, bitrate=320):
    fmt = audio_format if audio_format in ('mp3', 'm4a', 'opus', 'flac', 'wav') else 'mp3'
    rate = int(bitrate) if isinstance(bitrate, (int, float)) and bitrate in (128, 192, 320) else 320
    if fmt == 'wav':
        return ['-threads', '1', '-c:a', 'pcm_s16le']
    if fmt == 'flac':
        return ['-threads', '1', '-c:a', 'flac', '-compression_level', '5']
    if fmt == 'm4a':
        return ['-threads', '1', '-c:a', 'aac', '-b:a', f'{rate}K']
    if fmt == 'opus':
        return ['-threads', '1', '-c:a', 'libopus', '-b:a', f'{rate}K']
    return ['-threads', '1', '-c:a', 'libmp3lame', '-b:a', f'{rate}K', '-compression_level', '7']


def _run_spotify_ffmpeg(
    source_path, dest_audio, tmp_name, track, directory, ffmpeg_dir, run_process,
    *, audio_codec_args, audio_format='mp3', embed_cover=True, prefetched_cover=None, label='tag',
):
    """Run FFmpeg with optional square cover art + metadata tags, propagating Cancelled and logging failures."""
    source_path = Path(source_path)
    dest_audio = Path(dest_audio)
    if not source_path.is_file() or not isinstance(track, dict):
        return False
    fmt = audio_format if audio_format in ('mp3', 'm4a', 'opus', 'flac', 'wav') else 'mp3'
    want_cover = bool(embed_cover and fmt not in ('opus', 'wav'))
    cover_file = None
    if want_cover:
        cover_file = prefetched_cover if (prefetched_cover and Path(prefetched_cover).is_file()) else _download_spotify_cover(
            track.get('thumbnail'), Path(directory) / f'spotify-cover-{threading.get_ident()}.img',
        )
    elif prefetched_cover and Path(prefetched_cover).is_file():
        Path(prefetched_cover).unlink(missing_ok=True)
    tmp_out = dest_audio.with_name(tmp_name)
    try:
        cmd = [_ffmpeg_binary(ffmpeg_dir), '-nostdin', '-y', '-v', 'error', '-protocol_whitelist', 'file,pipe', '-i', str(source_path)]
        _append_cover_and_id3(
            cmd, track, cover_file,
            audio_codec_args=audio_codec_args, audio_format=fmt, embed_cover=want_cover,
        )
        cmd.append(str(tmp_out))
        run_process(cmd)
        if tmp_out.is_file() and tmp_out.stat().st_size > 0:
            tmp_out.replace(dest_audio)
            return True
    except Exception as exc:
        if type(exc).__name__ == 'Cancelled':
            raise
        logger.warning('Spotify FFmpeg %s failed: %s: %s', label, type(exc).__name__, exc)
        return False
    finally:
        tmp_out.unlink(missing_ok=True)
        if cover_file:
            cover_file.unlink(missing_ok=True)
    return False


def transcode_and_tag_spotify_audio(
    source_path, dest_audio, track, directory, ffmpeg_dir, run_process,
    *, audio_format='mp3', bitrate=320, embed_cover=True, prefetched_cover=None,
):
    """Encode raw downloaded audio to MP3/M4A/Opus/FLAC/WAV and embed metadata + square cover art in one pass."""
    fmt = audio_format if audio_format in ('mp3', 'm4a', 'opus', 'flac', 'wav') else 'mp3'
    return _run_spotify_ffmpeg(
        source_path, dest_audio, f'video.encoding.{fmt}', track, directory, ffmpeg_dir, run_process,
        audio_codec_args=_audio_codec_args_for_format(fmt, bitrate),
        audio_format=fmt, embed_cover=embed_cover, prefetched_cover=prefetched_cover, label=f'transcode-{fmt}',
    )


def tag_spotify_audio(
    audio_path, track, directory, ffmpeg_dir, run_process,
    *, audio_format='mp3', embed_cover=True, prefetched_cover=None,
):
    """Embed metadata and square cover art into an encoded MP3/M4A/Opus/FLAC/WAV file without re-encoding audio."""
    fmt = audio_format if audio_format in ('mp3', 'm4a', 'opus', 'flac', 'wav') else 'mp3'
    return _run_spotify_ffmpeg(
        audio_path, audio_path, f'video.tagged.{fmt}', track, directory, ffmpeg_dir, run_process,
        audio_codec_args=['-c:a', 'copy'],
        audio_format=fmt, embed_cover=embed_cover, prefetched_cover=prefetched_cover, label=f'tag-{fmt}',
    )


def transcode_and_tag_spotify_mp3(
    source_path, dest_mp3, track, directory, ffmpeg_dir, run_process,
    *, bitrate=320, prefetched_cover=None,
):
    """Encode raw downloaded audio to MP3 and embed ID3v2.3 tags + cover art in a single FFmpeg pass."""
    return transcode_and_tag_spotify_audio(
        source_path, dest_mp3, track, directory, ffmpeg_dir, run_process,
        audio_format='mp3', bitrate=bitrate, embed_cover=True, prefetched_cover=prefetched_cover,
    )


def tag_spotify_mp3(mp3_path, track, directory, ffmpeg_dir, run_process, prefetched_cover=None):
    """Embed ID3v2.3 metadata and square Spotify cover art into an MP3 file without re-encoding audio."""
    return tag_spotify_audio(
        mp3_path, track, directory, ffmpeg_dir, run_process,
        audio_format='mp3', embed_cover=True, prefetched_cover=prefetched_cover,
    )
