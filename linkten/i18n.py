"""Extensible internationalization (i18n) engine for Linkten."""
from __future__ import annotations

import hashlib
import html as _html
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
import threading

from flask import g, has_request_context, request

ROOT = Path(__file__).resolve().parent.parent
LOCALES_DIR = ROOT / 'static' / 'locales'
DEFAULT_LANG = 'tr'
LANG_COOKIE = 'linkten_lang'

_DEFAULT_META = {
    'tr': {'code': 'tr', 'name': 'Türkçe', 'native': 'Türkçe', 'og_locale': 'tr_TR', 'bcp47': 'tr-TR'},
    'en': {'code': 'en', 'name': 'English', 'native': 'English', 'og_locale': 'en_US', 'bcp47': 'en-US'},
    'de': {'code': 'de', 'name': 'Deutsch', 'native': 'Deutsch', 'og_locale': 'de_DE', 'bcp47': 'de-DE'},
    'es': {'code': 'es', 'name': 'Español', 'native': 'Español', 'og_locale': 'es_ES', 'bcp47': 'es-ES'},
    'fr': {'code': 'fr', 'name': 'Français', 'native': 'Français', 'og_locale': 'fr_FR', 'bcp47': 'fr-FR'},
    'pt': {'code': 'pt', 'name': 'Português', 'native': 'Português', 'og_locale': 'pt_BR', 'bcp47': 'pt-BR'},
}

_CACHE_LOCK = threading.RLock()
_LOCALE_CACHE: dict[str, tuple[float, dict]] = {}
_PATTERN_CACHE: dict[str, list[tuple[re.Pattern[str], str]]] = {}
_HTML_CACHE: dict[tuple[str, str, str, bool], str] = {}
_CLIENT_VERSIONS_CACHE: tuple[tuple[tuple[str, float], ...], dict[str, str]] | None = None
_SUPPORTED_CODES_CACHE: tuple[float, tuple[str, ...]] | None = None
_HTML_CACHE_MAX = 128

_RUNTIME_UI_PREFIXES = ('theme.', 'common.', 'platform.', 'share.', 'lang.', 'profile.', 'profile_view.', 'settings.lang_', 'settings.theme_', 'settings.sc_desc_', 'settings.upload_cover', 'mix.', 'js.', 'admin.')

_VOID_TAGS = frozenset({
    'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input',
    'link', 'meta', 'param', 'source', 'track', 'wbr',
})


def _load_locale(code: str) -> dict:
    clean = str(code or '').strip().lower()
    if not re.fullmatch(r'[a-z]{2,8}', clean):
        clean = DEFAULT_LANG
    path = LOCALES_DIR / f'{clean}.json'
    if not path.is_file():
        if clean != DEFAULT_LANG:
            return _load_locale(DEFAULT_LANG)
        return {'_meta': _DEFAULT_META['tr'], 'ui': {}, 'backend_exact': {}, 'backend_patterns': []}
    mtime = path.stat().st_mtime
    with _CACHE_LOCK:
        cached = _LOCALE_CACHE.get(clean)
        if cached and cached[0] == mtime:
            return cached[1]
        data = json.loads(path.read_text(encoding='utf-8'))
        meta = dict(_DEFAULT_META.get(clean) or {'code': clean, 'name': clean.upper(), 'native': clean.upper(), 'og_locale': clean, 'bcp47': clean})
        if isinstance(data.get('_meta'), dict):
            meta.update(data['_meta'])
        data['_meta'] = meta
        data.setdefault('ui', {})
        data.setdefault('backend_exact', {})
        data.setdefault('backend_patterns', [])
        _LOCALE_CACHE[clean] = (mtime, data)
        compiled = []
        for entry in data['backend_patterns']:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                compiled.append((re.compile(entry[0]), str(entry[1])))
        _PATTERN_CACHE[clean] = compiled
        _HTML_CACHE.clear()
        return data


def supported_languages() -> list[dict]:
    """Return metadata dicts for all installed locale JSON files (tr & en first)."""
    global _SUPPORTED_CODES_CACHE
    ordered: tuple[str, ...]
    if LOCALES_DIR.is_dir():
        try:
            dir_mtime = LOCALES_DIR.stat().st_mtime
        except OSError:
            dir_mtime = -1.0
        with _CACHE_LOCK:
            if _SUPPORTED_CODES_CACHE and _SUPPORTED_CODES_CACHE[0] == dir_mtime:
                ordered = _SUPPORTED_CODES_CACHE[1]
            else:
                codes = [
                    p.stem for p in sorted(LOCALES_DIR.glob('*.json'))
                    if re.fullmatch(r'[a-z]{2,8}', p.stem)
                ]
                ordered_list = [c for c in ('tr', 'en') if c in codes] + [c for c in codes if c not in ('tr', 'en')]
                ordered = tuple(ordered_list) if ordered_list else ('tr',)
                _SUPPORTED_CODES_CACHE = (dir_mtime, ordered)
    else:
        ordered = ('tr',)
    return [_load_locale(c)['_meta'] for c in ordered]


def supported_codes() -> tuple[str, ...]:
    return tuple(item['code'] for item in supported_languages())


def lang_meta(lang: str | None) -> dict:
    clean = normalize_lang(lang) or DEFAULT_LANG
    return _load_locale(clean)['_meta']


def normalize_lang(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    clean = value.strip().lower().replace('_', '-')
    if '-' in clean:
        clean = clean.split('-', 1)[0]
    if clean in supported_codes():
        return clean
    return None


def normalize_lang_choice(value: str | None) -> str:
    if not isinstance(value, str):
        return 'auto'
    clean = value.strip().lower()
    if clean in ('', 'auto'):
        return 'auto'
    norm = normalize_lang(clean)
    return norm if norm else 'auto'


_COUNTRY_LANG_MAP: dict[str, str] = {
    'TR': 'tr',
    'DE': 'de',
    'AT': 'de',
    'ES': 'es',
    'MX': 'es',
    'AR': 'es',
    'CO': 'es',
    'CL': 'es',
    'PE': 'es',
    'FR': 'fr',
    'BR': 'pt',
    'PT': 'pt',
}


def _country_to_lang(country: str | None) -> str | None:
    if not country or not isinstance(country, str):
        return None
    code = country.strip().upper()
    lang = _COUNTRY_LANG_MAP.get(code)
    if lang and lang in supported_codes():
        return lang
    return None


def _parse_accept_language_weights(header: str | None) -> tuple[list[tuple[str, float]], set[str]]:
    if not header or not isinstance(header, str):
        return [], set()
    codes = set(supported_codes())
    best_by_lang: dict[str, float] = {}
    rejected: set[str] = set()
    order: list[str] = []
    for raw_part in header.split(','):
        part = raw_part.strip()
        if not part:
            continue
        pieces = [p.strip() for p in part.split(';')]
        tag = pieces[0].lower().replace('_', '-')
        primary = tag.split('-', 1)[0]
        if primary not in codes:
            continue
        q = 1.0
        for param in pieces[1:]:
            if param.lower().startswith('q='):
                try:
                    q = float(param[2:].strip())
                except ValueError:
                    q = 0.0
        if not math.isfinite(q) or q <= 0:
            if primary not in best_by_lang:
                rejected.add(primary)
            continue
        rejected.discard(primary)
        if primary not in best_by_lang:
            order.append(primary)
            best_by_lang[primary] = q
        elif q > best_by_lang[primary]:
            best_by_lang[primary] = q
    ranked = sorted(((lang, best_by_lang[lang]) for lang in order), key=lambda item: -item[1])
    return ranked, rejected


def parse_accept_language(header: str | None) -> str | None:
    ranked, _rejected = _parse_accept_language_weights(header)
    return ranked[0][0] if ranked else None


_SEARCH_CRAWLER_UA_RE = re.compile(
    r'googlebot|google-inspectiontool|googleother|adsbot-google|mediapartners-google|'
    r'bingbot|msnbot|yandex|duckduckbot|applebot|slurp',
    re.IGNORECASE,
)


def is_search_crawler(user_agent: str | None) -> bool:
    return bool(user_agent and _SEARCH_CRAWLER_UA_RE.search(str(user_agent)))


def resolve_lang(
    *,
    explicit: str | None = None,
    cookie_val: str | None = None,
    user_pref: str | None = None,
    accept_lang: str | None = None,
    country: str | None = None,
    user_agent: str | None = None,
) -> str:
    for candidate in (explicit, cookie_val, user_pref):
        if candidate and str(candidate).strip().lower() != 'auto':
            norm = normalize_lang(candidate)
            if norm:
                return norm
    # Keep canonical default-language URLs (hreflang="tr" / x-default) deterministic for
    # search crawlers regardless of crawler IP geolocation (e.g. Googlebot US IPs).
    if is_search_crawler(user_agent):
        return DEFAULT_LANG
    ranked, rejected = _parse_accept_language_weights(accept_lang)
    country_lang = _country_to_lang(country)
    if ranked:
        best_lang = ranked[0][0]
        # Prefer the visitor's local country language when no explicit preference was set:
        # - For Linkten's default locale country (TR), Chrome Incognito / anti-fingerprinting
        #   often truncates English-first profiles (e.g. "en-US,tr,en") down to only "en-US"
        #   or "en-US,en;q=0.9". Unless Turkish is explicitly rejected (q=0) or a non-English
        #   language is primary (de/fr/es/pt), default to Turkish in TR.
        # - For other mapped countries (DE/ES/FR/PT...), prefer the local language when it is
        #   explicitly present behind English in a bilingual Accept-Language header.
        if best_lang == 'en' and country_lang and country_lang != 'en' and country_lang not in rejected:
            if country_lang == DEFAULT_LANG or any(lang == country_lang for lang, _q in ranked[1:]):
                return country_lang
        return best_lang
    raw_accept = str(accept_lang or '').strip()
    if raw_accept and raw_accept != '*' and 'en' in supported_codes():
        return 'en'
    return country_lang or DEFAULT_LANG


def get_locale_section(lang: str | None, section: str) -> dict:
    """Return a server-only locale dictionary section with fallback to en then tr."""
    clean = normalize_lang(lang) or DEFAULT_LANG
    for candidate in (clean, 'en', DEFAULT_LANG):
        data = _load_locale(candidate).get(section)
        if isinstance(data, dict) and data:
            return data
    return {}


def footer_lang_select_html(lang: str | None = None, preference: str = 'auto') -> str:
    """Render the compact footer language <select> populated with all installed locales."""
    clean = normalize_lang(lang) or DEFAULT_LANG
    pref = normalize_lang_choice(preference)
    lang_lbl = _html.escape(t('settings.lang_label', clean, default='Dil'))
    auto_lbl = _html.escape(t('settings.lang_auto', clean, default='Otomatik'))
    active_native = _html.escape(lang_meta(clean).get('native') or clean.upper())
    sel_auto = ' selected' if pref == 'auto' else ''
    opts = [f'<option value="auto"{sel_auto}>{auto_lbl} ({active_native})</option>']
    for item in supported_languages():
        code = _html.escape(item['code'])
        native = _html.escape(item.get('native') or item.get('name') or code.upper())
        sel = ' selected' if pref == item['code'] else ''
        opts.append(f'<option value="{code}"{sel}>{native}</option>')
    return (
        f'<label class="footer-lang">'
        f'<svg class="footer-lang-icon" viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">'
        f'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>'
        f'</svg>'
        f'<select class="footer-lang-select" data-lang-select aria-label="{lang_lbl}">'
        f'{"".join(opts)}</select>'
        f'<svg class="footer-lang-chevron" viewBox="0 0 24 24" width="12" height="12" aria-hidden="true">'
        f'<path d="m7 10 5 5 5-5"/></svg>'
        f'</label>'
    )


def get_request_lang() -> str:
    if not has_request_context():
        return DEFAULT_LANG
    forced = getattr(g, 'forced_lang', None)
    if forced in supported_codes():
        g.lang = forced
        return forced
    cached = getattr(g, 'lang', None)
    if cached in supported_codes():
        return cached
    explicit = request.args.get('lang')
    cookie_val = request.cookies.get(LANG_COOKIE)
    user_pref = None
    user = getattr(g, 'video_user', None)
    if isinstance(user, dict):
        user_pref = user.get('lang') or (user.get('preferences') or {}).get('lang')
    lang = resolve_lang(
        explicit=explicit,
        cookie_val=cookie_val,
        user_pref=user_pref,
        accept_lang=request.headers.get('Accept-Language'),
        country=request.headers.get('CF-IPCountry'),
        user_agent=request.headers.get('User-Agent'),
    )
    g.lang = lang
    return lang


def get_ui_bundle(lang: str | None = None) -> dict:
    clean = normalize_lang(lang) or get_request_lang()
    base_ui = dict(_load_locale(DEFAULT_LANG).get('ui') or {})
    if clean != DEFAULT_LANG:
        base_ui.update(_load_locale(clean).get('ui') or {})
    return base_ui


def t(key: str, lang: str | None = None, default: str | None = None, **params) -> str:
    clean = normalize_lang(lang) or get_request_lang()
    loc = _load_locale(clean)
    val = (loc.get('ui') or {}).get(key)
    if val is None and clean != DEFAULT_LANG:
        val = (_load_locale(DEFAULT_LANG).get('ui') or {}).get(key)
    if val is None:
        val = default if default is not None else key
    if params and isinstance(val, str):
        try:
            return val.format(**params)
        except (KeyError, ValueError, IndexError):
            return val
    return str(val)


def translate_backend_text(text: str, lang: str | None = None) -> str:
    if not isinstance(text, str) or not text:
        return text
    clean = normalize_lang(lang) or get_request_lang()
    if clean == DEFAULT_LANG:
        return text
    loc = _load_locale(clean)
    exact = loc.get('backend_exact') or {}
    if text in exact:
        return exact[text]
    stripped = text.strip()
    if stripped in exact:
        return exact[stripped]
    for pat, repl in _PATTERN_CACHE.get(clean, ()):
        matched = pat.fullmatch(stripped)
        if matched:
            return pat.sub(repl, stripped)
    return text


_TRANSLATABLE_JSON_KEYS = frozenset({
    'error', 'message', 'preview_error', 'plan_label', 'plan_name',
    'status_label', 'badge_text', 'expiry_label', 'tagline', 'billing_label', 'provider_label',
})


def translate_api_payload(payload, lang: str | None = None):
    clean = normalize_lang(lang) or get_request_lang()
    if clean == DEFAULT_LANG:
        return payload
    if isinstance(payload, dict):
        out = {}
        for k, v in payload.items():
            if k in _TRANSLATABLE_JSON_KEYS and isinstance(v, str):
                out[k] = translate_backend_text(v, clean)
            elif k == 'device' and isinstance(v, str) and 'client_type' in payload:
                out[k] = translate_backend_text(v, clean)
            elif k == 'highlights' and isinstance(v, list):
                out[k] = [translate_backend_text(item, clean) if isinstance(item, str) else item for item in v]
            elif k in ('jobs', 'items', 'plans') and isinstance(v, list):
                out[k] = [translate_api_payload(item, clean) for item in v]
            elif k in ('job', 'subscription', 'plan') and isinstance(v, dict):
                out[k] = translate_api_payload(v, clean)
            elif k == 'sessions' and isinstance(v, list):
                out[k] = [
                    {**s, 'device': translate_backend_text(s['device'], clean)}
                    if isinstance(s, dict) and isinstance(s.get('device'), str) else s
                    for s in v
                ]
            else:
                out[k] = v
        return out
    if isinstance(payload, list):
        return [translate_api_payload(item, clean) for item in payload]
    return payload


class _I18nHtmlTranslator(HTMLParser):
    def __init__(self, ui: dict, lang: str):
        super().__init__(convert_charrefs=False)
        self.ui = ui
        self.meta = lang_meta(lang)
        self.lang = self.meta['code']
        self.out: list[str] = []
        self.depth = 0
        self.skip_until_depth: int | None = None

    @staticmethod
    def _render_attrs(attrs: list[tuple[str, str | None]]) -> str:
        parts = []
        for k, v in attrs:
            if v is None:
                parts.append(f' {k}')
            else:
                parts.append(f' {k}="{_html.escape(v, quote=True)}"')
        return ''.join(parts)

    def handle_decl(self, decl: str) -> None:
        self.out.append(f'<!{decl}>')

    def handle_comment(self, data: str) -> None:
        if self.skip_until_depth is None:
            self.out.append(f'<!--{data}-->')

    def handle_entityref(self, name: str) -> None:
        if self.skip_until_depth is None:
            self.out.append(f'&{name};')

    def handle_charref(self, name: str) -> None:
        if self.skip_until_depth is None:
            self.out.append(f'&#{name};')

    def handle_data(self, data: str) -> None:
        if self.skip_until_depth is None:
            self.out.append(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._handle_tag(tag, attrs, self_closing=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._handle_tag(tag, attrs, self_closing=True)

    def _handle_tag(self, tag: str, attrs: list[tuple[str, str | None]], *, self_closing: bool) -> None:
        if self.skip_until_depth is not None:
            if not self_closing and tag not in _VOID_TAGS:
                self.depth += 1
            return

        attr_map = {k: v for k, v in attrs}
        new_attrs = list(attrs)

        def set_attr(name: str, val: str) -> None:
            for idx, (k, _) in enumerate(new_attrs):
                if k == name:
                    new_attrs[idx] = (name, val)
                    return
            new_attrs.append((name, val))

        if tag == 'html':
            set_attr('lang', self.lang)
        if tag == 'meta' and attr_map.get('property') == 'og:locale':
            set_attr('content', self.meta['og_locale'])
        if tag == 'button' and 'data-lang-choice' in attr_map:
            set_attr('aria-pressed', 'true' if attr_map['data-lang-choice'] == self.lang else 'false')

        for src_attr, target_attr in (
            ('data-i18n-placeholder', 'placeholder'),
            ('data-i18n-title', 'title'),
            ('data-i18n-aria-label', 'aria-label'),
            ('data-i18n-content', 'content'),
            ('data-i18n-alt', 'alt'),
            ('data-i18n-value', 'value'),
        ):
            key = attr_map.get(src_attr)
            if key and key in self.ui:
                set_attr(target_attr, str(self.ui[key]))

        is_void = self_closing or tag in _VOID_TAGS
        if not is_void:
            self.depth += 1

        self.out.append(f'<{tag}{self._render_attrs(new_attrs)}{" /" if self_closing else ""}>')

        if not is_void:
            html_key = attr_map.get('data-i18n-html')
            text_key = attr_map.get('data-i18n')
            if html_key and html_key in self.ui:
                self.out.append(str(self.ui[html_key]))
                self.skip_until_depth = self.depth
            elif text_key and text_key in self.ui:
                self.out.append(_html.escape(str(self.ui[text_key]), quote=False))
                self.skip_until_depth = self.depth

    def handle_endtag(self, tag: str) -> None:
        if tag in _VOID_TAGS:
            return
        if self.skip_until_depth is not None:
            if self.depth == self.skip_until_depth:
                self.skip_until_depth = None
                self.depth -= 1
                self.out.append(f'</{tag}>')
            else:
                self.depth -= 1
            return
        self.depth -= 1
        self.out.append(f'</{tag}>')


def client_versions() -> dict[str, str]:
    """Return cache-busting versions for lazy-fetched *.client.json bundles."""
    global _CLIENT_VERSIONS_CACHE
    if not LOCALES_DIR.is_dir():
        return {}
    entries = []
    for p in sorted(LOCALES_DIR.glob('*.client.json')):
        code = p.name[:-len('.client.json')]
        if re.fullmatch(r'[a-z]{2,8}', code):
            entries.append((code, p, p.stat().st_mtime))
    sig = tuple((code, mt) for code, _, mt in entries)
    with _CACHE_LOCK:
        if _CLIENT_VERSIONS_CACHE and _CLIENT_VERSIONS_CACHE[0] == sig:
            return dict(_CLIENT_VERSIONS_CACHE[1])
        versions = {}
        for code, path, _ in entries:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            versions[code] = str((int(digest[:8], 16) % 8999999) + 1000000)
        _CLIENT_VERSIONS_CACHE = (sig, versions)
        return dict(versions)


def _build_inline_bundle(clean: str, pref: str, *, slim_payload: bool = False) -> dict:
    bundle: dict = {
        'lang': clean,
        'preference': pref,
        'meta': lang_meta(clean),
        'supported': supported_languages(),
        'client_versions': client_versions(),
    }
    if clean != DEFAULT_LANG and not slim_payload:
        full_ui = get_ui_bundle(clean)
        bundle['ui'] = {k: v for k, v in full_ui.items() if k.startswith(_RUNTIME_UI_PREFIXES)}
    return bundle


_I18N_SCRIPT_RE = re.compile(r'(<script\b[^>]*\bsrc=["\'][^"\']*i18n\.js[^"\']*["\'][^>]*>)', re.IGNORECASE)


def _embed_bundle_tag(html_text: str, clean: str, pref: str, *, slim_payload: bool = False) -> str:
    if 'id="linktenI18nData"' in html_text:
        return html_text
    bundle = _build_inline_bundle(clean, pref, slim_payload=slim_payload)
    payload_json = json.dumps(bundle, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    tag = f'<script id="linktenI18nData" type="application/json">{payload_json}</script>'
    m = _I18N_SCRIPT_RE.search(html_text)
    if m:
        return html_text[:m.start()] + tag + '\n  ' + m.group(1) + html_text[m.end():]
    if '</head>' in html_text:
        return html_text.replace('</head>', f'{tag}\n</head>', 1)
    return html_text


def inject_html_bundle(html_text: str, lang: str | None = None, *, preference: str = 'auto') -> str:
    clean = normalize_lang(lang) or get_request_lang()
    pref = normalize_lang_choice(preference)
    return _embed_bundle_tag(html_text, clean, pref)


def translate_html_document(html_text: str, lang: str | None = None, *, preference: str = 'auto', include_payload: bool = True, slim_payload: bool = False) -> str:
    clean = normalize_lang(lang) or get_request_lang()
    pref = normalize_lang_choice(preference)
    digest = hashlib.sha256(html_text.encode('utf-8')).hexdigest()
    versions_sig = tuple(sorted(client_versions().items()))
    cache_key = (digest, clean, pref, include_payload, slim_payload, versions_sig)
    with _CACHE_LOCK:
        hit = _HTML_CACHE.get(cache_key)
        if hit is not None:
            return hit

    if clean == DEFAULT_LANG:
        result = html_text
    else:
        ui = get_ui_bundle(clean)
        parser = _I18nHtmlTranslator(ui, clean)
        parser.feed(html_text)
        parser.close()
        result = ''.join(parser.out)

    if include_payload:
        result = _embed_bundle_tag(result, clean, pref, slim_payload=slim_payload)

    with _CACHE_LOCK:
        if len(_HTML_CACHE) >= _HTML_CACHE_MAX:
            _HTML_CACHE.clear()
        _HTML_CACHE[cache_key] = result
    return result
