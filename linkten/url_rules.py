"""URL validation, Facebook share redirect resolution, and cache key canonicalization."""
import html
import ipaddress
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from .download_errors import DownloadError, TransientError
from .network_guard import validate_host
from .spotify_media import parse_spotify_url

DOMAINS = {
    'youtube.com': 'YouTube', 'youtu.be': 'YouTube',
    'x.com': 'X', 'twitter.com': 'X',
    'tiktok.com': 'TikTok',
    'instagram.com': 'Instagram',
    'facebook.com': 'Facebook', 'fb.watch': 'Facebook',
    'spotify.com': 'Spotify',
    'reddit.com': 'Reddit', 'v.redd.it': 'Reddit',
    'soundcloud.com': 'SoundCloud',
    'twitch.tv': 'Twitch',
    'pinterest.com': 'Pinterest', 'pin.it': 'Pinterest',
    'threads.net': 'Threads', 'threads.com': 'Threads',
    'bsky.app': 'Bluesky',
    'vimeo.com': 'Vimeo',
}
HOSTS = {
    'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be',
    'x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com',
    'tiktok.com', 'www.tiktok.com', 'm.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com',
    'instagram.com', 'www.instagram.com',
    'facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'mbasic.facebook.com',
    'fb.watch', 'www.fb.watch',
    'open.spotify.com', 'play.spotify.com',
    'reddit.com', 'www.reddit.com', 'old.reddit.com', 'new.reddit.com', 'np.reddit.com', 'v.redd.it',
    'soundcloud.com', 'www.soundcloud.com', 'on.soundcloud.com', 'm.soundcloud.com',
    'twitch.tv', 'www.twitch.tv', 'clips.twitch.tv', 'm.twitch.tv',
    'pinterest.com', 'www.pinterest.com', 'tr.pinterest.com', 'pin.it',
    'threads.net', 'www.threads.net', 'threads.com', 'www.threads.com',
    'bsky.app', 'www.bsky.app',
    'vimeo.com', 'www.vimeo.com', 'player.vimeo.com',
}
_REAL_GETADDRINFO = socket.getaddrinfo


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _valid_facebook_url(host, path, query):
    if host in ('fb.watch', 'www.fb.watch'):
        return bool(re.fullmatch(r'/[A-Za-z0-9._-]+', path))
    qs = parse_qs(query)
    if path in ('/watch', '/watch/live', '/video.php', '/video/video.php'):
        return bool(re.fullmatch(r'[A-Za-z0-9._-]+', (qs.get('v') or qs.get('video_id') or [''])[0]))
    if path == '/video/embed':
        return bool(re.fullmatch(r'[A-Za-z0-9._-]+', qs.get('video_id', [''])[0]))
    if path in ('/permalink.php', '/story.php'):
        return bool(re.fullmatch(r'[A-Za-z0-9._-]+', (qs.get('story_fbid') or qs.get('v') or [''])[0]))
    return bool(re.fullmatch(
        r'/(?:reel|reels)/[A-Za-z0-9._-]+'
        r'|/share/(?:[rvp]/)?[A-Za-z0-9._-]+'
        r'|/[^/]+/videos/(?:[^/]+/)?[A-Za-z0-9._-]+'
        r'|/[^/]+/posts/[A-Za-z0-9._-]+'
        r'|/groups/[^/]+/(?:permalink|posts)/[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)?'
        r'|/events/[A-Za-z0-9._-]+(?:/posts/[A-Za-z0-9._-]+)?',
        path,
    ))


def _canonical_facebook_url(url):
    u = urlsplit(url)
    if u.path.startswith('/reels/'):
        return u._replace(path='/reel/' + u.path[len('/reels/'):]).geturl()
    return url


def _facebook_share_target(html_text):
    for pattern in (
        r'<meta[^>]+property=["\']og:url["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:url["\']',
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
    ):
        matched = re.search(pattern, html_text, re.IGNORECASE)
        if matched:
            return html.unescape(matched.group(1)).strip()
    return None


def _unwrap_facebook_redirect(nxt):
    """Unwrap Facebook /login/?next=... redirects when valid, or report login_required."""
    parts = urlsplit(nxt)
    host = (parts.hostname or '').lower()
    path = parts.path.rstrip('/')
    if host in HOSTS and host.endswith('facebook.com'):
        if path in ('/login', '/login.php'):
            next_target = parse_qs(parts.query).get('next', [''])[0]
            if next_target:
                return next_target
            raise DownloadError('Facebook bu gönderi için oturum doğrulaması istiyor.', 'login_required')
        if path.startswith('/checkpoint'):
            raise DownloadError('Facebook bu gönderi için oturum doğrulaması istiyor.', 'login_required')
    return nxt


_YOUTUBE_HOSTS = frozenset({'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'})
_PLAYLIST_ID_RE = re.compile(r'^(?!WL$|LL$)[A-Za-z0-9_-]{10,120}$')


def is_youtube_playlist_url(value):
    """Return (list_id, is_youtube_music) when URL points to a supported YouTube playlist, else None."""
    try:
        u = urlsplit(str(value or '').strip())
    except ValueError:
        return None
    host = (u.hostname or '').lower()
    if u.scheme != 'https' or host not in _YOUTUBE_HOSTS:
        return None
    if u.path.rstrip('/') != '/playlist':
        return None
    list_id = (parse_qs(u.query).get('list') or [''])[0].strip()
    if not _PLAYLIST_ID_RE.fullmatch(list_id):
        return None
    return list_id, host == 'music.youtube.com'


def video_key(url, platform, video_index=None):
    u = urlsplit(url)
    path = u.path.rstrip('/')
    if platform == 'YouTube':
        yt_pl = is_youtube_playlist_url(url)
        if yt_pl:
            list_id, is_ytm = yt_pl
            identity = ('ytm_playlist:' if is_ytm else 'playlist:') + list_id
        else:
            identity = parse_qs(u.query).get('v', [''])[0] if path == '/watch' else path.split('/')[-1]
    elif platform == 'X':
        identity = re.search(r'/status/(\d+)', path).group(1)
        video = re.search(r'/video/([1-8])$', path)
        idx = int(video_index) if video_index is not None else (int(video.group(1)) if video else 1)
        identity += ':video:' + str(idx)
    elif platform == 'Facebook':
        qs = parse_qs(u.query)
        host = u.hostname.lower()
        fb_host = 'facebook.com' if (host == 'facebook.com' or host.endswith('.facebook.com')) else host
        if path in ('/watch', '/watch/live', '/video.php', '/video/video.php', '/video/embed'):
            vid = (qs.get('v') or qs.get('video_id') or [''])[0]
            identity = 'v:' + vid
        elif path in ('/permalink.php', '/story.php'):
            story = (qs.get('story_fbid') or qs.get('v') or [''])[0]
            page_id = qs.get('id', [''])[0]
            identity = 'story:' + story + (':' + page_id if page_id else '')
        else:
            norm_path = '/reel/' + path[len('/reels/'):] if path.startswith('/reels/') else path
            identity = fb_host + norm_path
    elif platform == 'Spotify':
        parsed = parse_spotify_url(url)
        identity = f'{parsed[0]}:{parsed[1]}' if parsed else u.hostname.lower() + path
    elif platform == 'Vimeo':
        qs = parse_qs(u.query)
        h_tok = (qs.get('h') or [''])[0].strip()
        identity = u.hostname.lower() + path + (f':h:{h_tok}' if h_tok else '')
    elif platform == 'SoundCloud':
        qs = parse_qs(u.query)
        sc_tok = (qs.get('secret_token') or [''])[0].strip()
        identity = u.hostname.lower() + path + (f':st:{sc_tok}' if sc_tok else '')
    else:
        identity = u.hostname.lower() + path
        if video_index is not None and int(video_index) > 1:
            identity += ':video:' + str(int(video_index))
    return platform + ':' + identity


def _valid_reddit_url(host, path):
    if host == 'v.redd.it':
        return bool(re.fullmatch(r'/[A-Za-z0-9]+', path))
    return bool(re.fullmatch(
        r'/(?:r/[^/]+/(?:comments|s)|user/[^/]+/comments|comments)/[A-Za-z0-9]+(?:/[^/]+)*',
        path,
    ))


_SOUNDCLOUD_FEED_TABS = frozenset({
    'tracks', 'likes', 'reposts', 'albums', 'sets',
    'popular-tracks', 'following', 'followers', 'comments',
})


def _valid_soundcloud_url(host, path):
    if host == 'on.soundcloud.com':
        return bool(re.fullmatch(r'/[A-Za-z0-9_-]+', path))
    match = re.fullmatch(r'/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)', path)
    if not match:
        return False
    artist, slug = match.group(1).lower(), match.group(2).lower()
    if artist in ('sets', 'discover', 'stream', 'search', 'you', 'charts') or slug in _SOUNDCLOUD_FEED_TABS:
        return False
    return True


def _valid_twitch_url(host, path):
    if host == 'clips.twitch.tv':
        return bool(re.fullmatch(r'/[A-Za-z0-9_-]+', path))
    return bool(re.fullmatch(r'/[A-Za-z0-9_]+/clip/[A-Za-z0-9_-]+|/videos/\d+', path))


def _valid_pinterest_url(host, path):
    if host == 'pin.it':
        return bool(re.fullmatch(r'/[A-Za-z0-9_-]+', path))
    return bool(re.fullmatch(r'/pin/[A-Za-z0-9_-]+', path))


def _valid_threads_url(path):
    return bool(re.fullmatch(r'/@[^/]+/post/[A-Za-z0-9_-]+(?:/media)?|/t/[A-Za-z0-9_-]+', path))


def _valid_bluesky_url(path):
    return bool(re.fullmatch(r'/profile/[^/]+/post/[A-Za-z0-9_-]+', path))


def _valid_vimeo_url(host, path):
    if host == 'player.vimeo.com':
        return bool(re.fullmatch(r'/video/\d+', path))
    return bool(re.fullmatch(r'/\d+(?:/[A-Za-z0-9]+)?|/channels/[^/]+/\d+', path))


def register_url_rules(ctx):
    """Register URL validation, Facebook share resolution, and video_key on ctx."""

    def validate_url(value):
        if not isinstance(value, str) or len(value) > 2048:
            raise ValueError('Geçerli bir video bağlantısı gir.')
        cleaned = value.strip()
        if not cleaned or any(ord(ch) <= 32 or ord(ch) == 127 for ch in cleaned):
            raise ValueError('Geçerli bir video bağlantısı gir.')
        u = urlsplit(cleaned)
        host = (u.hostname or '').lower()
        if u.scheme != 'https' or '@' in u.netloc or u.username or u.password or u.port not in (None, 443):
            raise ValueError('https:// ile başlayan bir video bağlantısı gir.')
        raw_path = u.path
        decoded_once = unquote(raw_path)
        decoded_twice = unquote(decoded_once)
        for path_variant in (raw_path, decoded_once, decoded_twice):
            low_variant = path_variant.lower()
            if '%2f' in low_variant or '%5c' in low_variant or '\\' in path_variant:
                raise ValueError('Geçerli bir video bağlantısı gir.')
            if any(seg in ('.', '..') for seg in path_variant.split('/')):
                raise ValueError('Geçerli bir video bağlantısı gir.')
        platform = next((name for domain, name in DOMAINS.items()
                         if host == domain or host.endswith('.' + domain)), None)
        if not platform or host not in HOSTS:
            raise ValueError('YouTube, X, TikTok, Instagram, Facebook veya Spotify bağlantısı kullan.')
        path = u.path.rstrip('/')
        if platform == 'YouTube':
            valid = bool(re.fullmatch(r'/[A-Za-z0-9_-]{11}', path)) if host == 'youtu.be' else (
                (path == '/watch' and bool(re.fullmatch(r'[A-Za-z0-9_-]{11}', parse_qs(u.query).get('v', [''])[0])))
                or bool(re.fullmatch(r'/(shorts|embed)/[A-Za-z0-9_-]{11}', path))
                or bool(is_youtube_playlist_url(cleaned)))
        elif platform == 'X':
            valid = bool(re.fullmatch(r'/(?:[^/]+/status|i/(?:web/)?status)/\d+(?:/video/[1-8])?', path))
        elif platform == 'Instagram':
            valid = bool(re.fullmatch(r'/(p|reel|reels|tv)/[A-Za-z0-9_-]+', path))
        elif platform == 'Facebook':
            valid = _valid_facebook_url(host, path, u.query)
        elif platform == 'Spotify':
            valid = bool(parse_spotify_url(cleaned))
        elif platform == 'Reddit':
            valid = _valid_reddit_url(host, path)
        elif platform == 'SoundCloud':
            valid = _valid_soundcloud_url(host, path)
        elif platform == 'Twitch':
            valid = _valid_twitch_url(host, path)
        elif platform == 'Pinterest':
            valid = _valid_pinterest_url(host, path)
        elif platform == 'Threads':
            valid = _valid_threads_url(path)
        elif platform == 'Bluesky':
            valid = _valid_bluesky_url(path)
        elif platform == 'Vimeo':
            valid = _valid_vimeo_url(host, path)
        else:
            valid = bool(re.fullmatch(r'/[A-Za-z0-9_-]+', path)) if host in ('vm.tiktok.com', 'vt.tiktok.com') else bool(
                re.fullmatch(r'/@[^/]+/(?:video|photo)/\d+|/t/[A-Za-z0-9_-]+', path))
        if not valid:
            raise ValueError('Profil veya yönlendirme yerine geçerli bir video ya da Spotify şarkı/liste bağlantısı kullan.')
        getaddr = None if ctx.socket.getaddrinfo is _REAL_GETADDRINFO else ctx.socket.getaddrinfo
        try:
            validate_host(host, 443, getaddrinfo_fn=getaddr)
        except (ValueError, OSError) as err:
            raise ValueError('Bu bağlantıya erişilemiyor.') from err
        return u.geturl(), platform

    def resolve_facebook_share_url(url):
        """Safely follow SSRF-checked HTTPS redirects for fb.watch and facebook.com/share/ links."""
        current = url
        opener = ctx.urllib.request.build_opener(_NoRedirectHandler())
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        for _ in range(5):
            u = urlsplit(current)
            host = (u.hostname or '').lower()
            needs_resolve = host in ('fb.watch', 'www.fb.watch') or u.path.startswith('/share/')
            if not needs_resolve:
                return _canonical_facebook_url(current)
            ctx.validate_destination(current)
            req = ctx.urllib.request.Request(current, headers=headers, method='HEAD')
            location = None
            try:
                with opener.open(req, timeout=10) as resp:
                    location = resp.headers.get('Location')
            except urllib.error.HTTPError as exc:
                if exc.code in (301, 302, 303, 307, 308):
                    location = exc.headers.get('Location')
                elif exc.code in (405, 403):
                    location = ''
                else:
                    break
            except urllib.error.URLError as exc:
                raise TransientError('Facebook bağlantısı şu an açılamadı. Kısa bir aradan sonra tekrar dene.', 'network') from exc
            if not location:
                req_get = ctx.urllib.request.Request(current, headers=headers, method='GET')
                try:
                    with opener.open(req_get, timeout=10) as resp:
                        location = resp.headers.get('Location')
                        if not location and resp.status == 200:
                            snippet = resp.read(65536).decode('utf-8', 'replace')
                            location = _facebook_share_target(snippet)
                except urllib.error.HTTPError as inner:
                    if inner.code in (301, 302, 303, 307, 308):
                        location = inner.headers.get('Location')
                    else:
                        break
                except urllib.error.URLError as exc:
                    raise TransientError('Facebook bağlantısı şu an açılamadı. Kısa bir aradan sonra tekrar dene.', 'network') from exc
            if not location:
                break
            raw_next = _unwrap_facebook_redirect(urljoin(current, location))
            nxt = urljoin(current, raw_next)
            ctx.validate_destination(nxt)
            canonical, platform = ctx.validate_url(nxt)
            if platform != 'Facebook':
                raise ValueError('Paylaşılan Facebook bağlantısı farklı bir adrese yönlendiriyor.')
            if canonical == current:
                break
            current = canonical
        u = urlsplit(current)
        host = (u.hostname or '').lower()
        if host in ('fb.watch', 'www.fb.watch') or u.path.startswith('/share/'):
            raise DownloadError(
                'Paylaşılan Facebook bağlantısı doğrudan video adresine çözülemedi. Videoyu açıp tam bağlantıyı yapıştır veya eklentiyi kullan.',
                'platform_blocked',
            )
        return _canonical_facebook_url(current)

    def _resolve_job_url(job):
        """Return the extractor-ready URL for a job, resolving Facebook share redirects once."""
        if job.get('platform') != 'Facebook':
            return job['url']
        resolved = job.get('_resolved_url')
        if resolved:
            return resolved
        resolved = ctx.resolve_facebook_share_url(job['url'])
        job['_resolved_url'] = resolved
        return resolved

    for name, value in dict(
        DOMAINS=DOMAINS,
        HOSTS=HOSTS,
        _NoRedirectHandler=_NoRedirectHandler,
        validate_url=validate_url,
        resolve_facebook_share_url=resolve_facebook_share_url,
        _resolve_job_url=_resolve_job_url,
        video_key=video_key,
    ).items():
        setattr(ctx, name, value)
