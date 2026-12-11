"""Private, sequential yt-dlp worker; its pipes are owned by the panel service."""
import contextlib
import io
import json
import os
import sys
import traceback

import yt_dlp
from yt_dlp.networking.common import RequestDirector

if __package__:
    from .network_guard import _wrap_create_connection, allow_local_proxy, install, validate_destination
else:
    from network_guard import _wrap_create_connection, allow_local_proxy, install, validate_destination

MAX_RUNS = int(os.environ.get('EXTRACTOR_MAX_RUNS', '24'))
MAX_CAPTURE_BYTES = 8 * 1024 * 1024
_SHARED_ADAPTERS = {}
_EPHEMERAL_ACTIVE = False
_DIRECTOR_GUARDED = False
_HELPER_CONN_GUARDED = False
_EXTERNAL_FD_GUARDED = False


class _BoundedOutputBuffer:
    """In-memory text buffer capped at MAX_CAPTURE_BYTES so sensitive output never hits disk."""

    def __init__(self, max_bytes=MAX_CAPTURE_BYTES):
        self._buf = io.StringIO()
        self._max_bytes = max_bytes
        self._written = 0
        self.overflow = False

    def write(self, data):
        text = str(data)
        encoded_len = len(text.encode('utf-8', 'replace'))
        if self._written + encoded_len > self._max_bytes:
            self.overflow = True
            raise ValueError('Output exceeded maximum capture size')
        self._written += encoded_len
        return self._buf.write(text)

    def flush(self):
        self._buf.flush()

    def getvalue(self):
        return self._buf.getvalue()


def _install_ytdlp_connection_guard():
    """Wrap yt_dlp.networking._helper.create_connection with network_guard."""
    global _HELPER_CONN_GUARDED
    if _HELPER_CONN_GUARDED:
        return
    with contextlib.suppress(Exception):
        import yt_dlp.networking._helper as ytdlp_helper
        if hasattr(ytdlp_helper, 'create_connection'):
            orig = ytdlp_helper.create_connection
            if not getattr(orig, '_akis_guarded', False):
                wrapped = _wrap_create_connection(orig)
                wrapped._akis_guarded = True
                ytdlp_helper.create_connection = wrapped
    _HELPER_CONN_GUARDED = True


def _install_director_guard():
    """Guard every yt-dlp RequestDirector dispatch (urllib, requests, curl_cffi, redirects)."""
    global _DIRECTOR_GUARDED
    if _DIRECTOR_GUARDED:
        return
    orig_director_send = RequestDirector.send

    def guarded_director_send(self, request):
        allow_loopback = os.environ.get('AKIS_ALLOW_LOOPBACK_WRITE_URL') == '1'
        validate_destination(request.url, allow_loopback=allow_loopback)
        return orig_director_send(self, request)

    RequestDirector.send = guarded_director_send
    _DIRECTOR_GUARDED = True


def _install_external_fd_guard():
    """Block native external downloaders (FFmpegFD/ExternalFD/CurlFD/WgetFD/etc.) outside network_guard."""
    global _EXTERNAL_FD_GUARDED
    if _EXTERNAL_FD_GUARDED:
        return
    from yt_dlp.downloader import external as ytdlp_external

    def _reject_external_download(self, filename, info_dict):
        raise ValueError('Harici indirici güvenlik politikası gereği devre dışı.')

    for cls_name in ('ExternalFD', 'FFmpegFD', 'CurlFD', 'WgetFD', 'Aria2cFD', 'AxelFD', 'HttpieFD'):
        cls = getattr(ytdlp_external, cls_name, None)
        if cls is not None and hasattr(cls, 'real_download'):
            cls.real_download = _reject_external_download
    _EXTERNAL_FD_GUARDED = True


def _register_request_proxies(argv):
    if not isinstance(argv, list):
        return
    for idx, token in enumerate(argv):
        if token == '--':
            break
        if token == '--proxy' and idx + 1 < len(argv):
            allow_local_proxy(argv[idx + 1])
        elif isinstance(token, str) and token.startswith('--proxy='):
            allow_local_proxy(token.split('=', 1)[1])


def _install_fast_paths():
    """Keep TLS sockets warm across non-ephemeral runs and avoid wasted IG round-trips."""
    with contextlib.suppress(Exception):
        from yt_dlp.extractor import facebook, instagram, tiktok, twitter, youtube  # noqa: F401
        import requests
        import urllib3
        from yt_dlp.networking._requests import RequestsHTTPAdapter, RequestsRH, RequestsSession
        with contextlib.suppress(Exception):
            import curl_cffi  # noqa: F401
            from yt_dlp.networking import _curlcffi  # noqa: F401

        orig_create = RequestsRH._create_instance
        orig_clear = RequestsRH._clear_instances

        def pooled_create_instance(self, cookiejar, legacy_ssl_support=None):
            if _EPHEMERAL_ACTIVE:
                return orig_create(self, cookiejar, legacy_ssl_support=legacy_ssl_support)
            key = (self.source_address, bool(legacy_ssl_support))
            adapter = _SHARED_ADAPTERS.get(key)
            if adapter is None:
                adapter = RequestsHTTPAdapter(
                    ssl_context=self._make_sslcontext(legacy_ssl_support=legacy_ssl_support),
                    source_address=self.source_address,
                    max_retries=urllib3.util.retry.Retry(False),
                    pool_connections=16,
                    pool_maxsize=16,
                )
                _SHARED_ADAPTERS[key] = adapter
            session = RequestsSession()
            session.adapters.clear()
            session.headers = requests.models.CaseInsensitiveDict()
            session.mount('https://', adapter)
            session.mount('http://', adapter)
            session.cookies = cookiejar
            session.trust_env = False
            return session

        def pooled_clear_instances(self):
            if _EPHEMERAL_ACTIVE:
                return orig_clear(self)
            self._InstanceStoreMixin__instances.clear()

        RequestsRH._create_instance = pooled_create_instance
        RequestsRH._clear_instances = pooled_clear_instances

        ig_cls = instagram.InstagramIE
        orig_ig_init = ig_cls._real_initialize
        orig_ig_extract = ig_cls._real_extract
        orig_ig_extract_product = ig_cls._extract_product
        traverse_obj = instagram.traverse_obj

        def _ig_music_from_product(product_info):
            if not isinstance(product_info, dict):
                return None
            containers = []
            mm = product_info.get('music_metadata')
            if isinstance(mm, dict):
                containers.append(mm.get('music_info'))
            cm = product_info.get('clips_metadata')
            if isinstance(cm, dict):
                containers.append(cm)
                containers.append(cm.get('music_info'))
            for container in containers:
                if not isinstance(container, dict):
                    continue
                asset = container.get('music_asset_info') or container.get('original_sound_info')
                if not isinstance(asset, dict):
                    continue
                music_url = asset.get('progressive_download_url')
                if isinstance(music_url, str) and music_url.startswith('https://'):
                    cinfo = container.get('music_consumption_info') or asset.get('consumption_info') or {}
                    start_ms = cinfo.get('audio_asset_start_time_in_ms')
                    if start_ms is None and isinstance(asset.get('highlight_start_times_in_ms'), list) and asset['highlight_start_times_in_ms']:
                        start_ms = asset['highlight_start_times_in_ms'][0]
                    dur_ms = cinfo.get('overlap_duration_in_ms') or asset.get('duration_in_ms')
                    music = {'url': music_url, 'ext': 'm4a'}
                    if isinstance(start_ms, (int, float)) and start_ms > 0:
                        music['start_ms'] = int(start_ms)
                    if isinstance(dur_ms, (int, float)) and dur_ms > 0:
                        music['duration_ms'] = int(dur_ms)
                    return music
            return None

        def wrapped_ig_extract_product(self, product_info, video_id=None, get_comments=True):
            info_dict = orig_ig_extract_product(self, product_info, video_id=video_id, get_comments=get_comments)
            if isinstance(info_dict, dict):
                has_videos = bool(info_dict.get('formats')) or any(
                    isinstance(e, dict) and e.get('formats') for e in (info_dict.get('entries') or [])
                )
                if not has_videos:
                    item = product_info[0] if isinstance(product_info, list) and product_info else product_info
                    music = _ig_music_from_product(item)
                    if music:
                        info_dict['_akis_music'] = music
            return info_dict

        def fast_ig_init(self):
            if self._is_logged_in or self._can_impersonate:
                return orig_ig_init(self)

        def fast_ig_extract(self, url):
            if self._is_logged_in or self._can_impersonate:
                return orig_ig_extract(self, url)
            video_id, clean_url = self._match_valid_url(url).group('id', 'url')
            try:
                webpage, urlh = self._download_webpage_handle(
                    f'https://www.instagram.com/p/{video_id}', video_id, impersonate=False)
                if not self._is_login_redirect(urlh.url):
                    media = traverse_obj(webpage, (
                        {self._SJS_RE.findall}, ..., {json.loads},
                        'require', ..., ..., ..., '__bbox', 'require',
                        lambda _, v: v[0] == 'RelayPrefetchedStreamCache', ...,
                        lambda _, v: v['__bbox']['result']['data']['xig_polaris_media'],
                        '__bbox', 'result', 'data', 'xig_polaris_media', {dict}, any))
                    product_info = traverse_obj(media, ('if_not_gated_logged_out', {dict}))
                    if product_info:
                        info_dict = self._extract_product(product_info, video_id=video_id, get_comments=False)
                        if info_dict.get('_type') == 'playlist' or info_dict.get('formats'):
                            return info_dict
            except Exception:
                pass
            orig_ig_init(self)
            return orig_ig_extract(self, clean_url)

        ig_cls._extract_product = wrapped_ig_extract_product
        ig_cls._real_initialize = fast_ig_init
        ig_cls._real_extract = fast_ig_extract


def main():
    global _EPHEMERAL_ACTIVE
    os.environ.setdefault('AKIS_IS_EXTRACTOR_WORKER', '1')
    install()
    _install_ytdlp_connection_guard()
    _install_director_guard()
    _install_external_fd_guard()
    _install_fast_paths()
    # Recycle periodically to bound growth in library caches.
    for index in range(MAX_RUNS):
        line = sys.stdin.readline()
        if not line:
            return
        request = json.loads(line)
        code = 0
        req_args = request.get('args') or []
        force_retire = bool(request.get('ephemeral'))
        capture_in_memory = bool(
            request.get('capture')
            or not request.get('log')
            or '--dump-single-json' in req_args
        )
        _EPHEMERAL_ACTIVE = force_retire
        _register_request_proxies(req_args)
        captured_output = None
        overflow = False
        if capture_in_memory:
            buf = _BoundedOutputBuffer()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    yt_dlp.main(req_args)
                except SystemExit as exc:
                    code = exc.code if isinstance(exc.code, int) else int(bool(exc.code))
                except Exception:
                    if buf.overflow:
                        overflow = True
                        code = 1
                    else:
                        with contextlib.suppress(ValueError):
                            traceback.print_exc()
                        code = 1
            captured_output = '' if overflow else buf.getvalue()
        else:
            with open(request['log'], 'w', encoding='utf-8', buffering=1) as log:
                with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                    try:
                        yt_dlp.main(req_args)
                    except SystemExit as exc:
                        code = exc.code if isinstance(exc.code, int) else int(bool(exc.code))
                    except Exception:
                        traceback.print_exc()
                        code = 1
        reply = {'returncode': code, 'retire': force_retire or index == MAX_RUNS - 1}
        if captured_output is not None:
            reply['output'] = captured_output
        if overflow:
            reply['overflow'] = True
        print(json.dumps(reply), flush=True)
        if force_retire:
            return


if __name__ == '__main__':
    main()

