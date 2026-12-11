#!/usr/bin/env python3
"""Deterministic asset cache-busting (?v=<hash>) and pre-compressed .gz generator."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / 'static'
ADMIN_ASSETS_DIR = ROOT / 'admin_assets'

COMPRESS_EXTS = {'.css', '.js', '.svg', '.webmanifest'}
SKIP_GZ_NAMES = {'sw.js'}  # Service worker script must always be fresh; nginx still compresses dynamically if requested.

TEXT_TARGETS = [
    *sorted(STATIC_DIR.glob('*.html')),
    STATIC_DIR / 'sw.js',
    ADMIN_ASSETS_DIR / 'admin.html',
    ROOT / 'linkten' / 'legal.py',
    ROOT / 'linkten' / 'job_routes.py',
    ROOT / 'linkten' / 'web_routes.py',
]

PROFILE_VIEW_PATHS = [
    ROOT / 'profile_view.py',
    ROOT / 'linkten' / 'profile_view.py',
]

ASSET_RE = re.compile(r'(?P<prefix>(?:static/locales|static|admin/assets)/(?P<name>[A-Za-z0-9._-]+))\?v=[A-Za-z0-9._-]+')
BARE_STATIC_ASSET_RE = re.compile(r'(?P<name>icon-192\.png|icon-512\.png|grain\.svg)\?v=[A-Za-z0-9._-]+')
SW_CACHE_RE = re.compile(r"(const CACHE = 'linkten-shell-v)([^']+)(';)")


def numeric_hash(path: Path) -> str:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    # Deterministic 7-digit positive integer string compatible with \?v=\d+ checks.
    return str((int(digest[:8], 16) % 8999999) + 1000000)


def rewrite_bare_static_refs() -> int:
    """Update bare asset ?v= references in manifest.webmanifest and style.css before hashing them."""
    changed = 0
    for target in (STATIC_DIR / 'manifest.webmanifest', STATIC_DIR / 'style.css'):
        if not target.is_file():
            continue
        raw = target.read_text(encoding='utf-8')

        def _replace_bare(match: re.Match[str]) -> str:
            name = match.group('name')
            asset = STATIC_DIR / name
            if not asset.is_file():
                return match.group(0)
            return f'{name}?v={numeric_hash(asset)}'

        updated = BARE_STATIC_ASSET_RE.sub(_replace_bare, raw)
        if updated != raw:
            target.write_bytes(updated.replace('\r\n', '\n').encode('utf-8'))
            changed += 1
    return changed


def build_version_map() -> dict[str, str]:
    versions: dict[str, str] = {}
    if STATIC_DIR.is_dir():
        for item in STATIC_DIR.iterdir():
            if item.is_file() and item.suffix != '.gz':
                versions[f'static/{item.name}'] = numeric_hash(item)
        locales_dir = STATIC_DIR / 'locales'
        if locales_dir.is_dir():
            for item in sorted(locales_dir.glob('*.json')):
                if item.is_file():
                    versions[f'static/locales/{item.name}'] = numeric_hash(item)
    if ADMIN_ASSETS_DIR.is_dir():
        for item in ADMIN_ASSETS_DIR.iterdir():
            if item.is_file() and item.suffix != '.gz':
                versions[f'admin/assets/{item.name}'] = numeric_hash(item)
    return versions


def rewrite_text_targets(versions: dict[str, str], *, include_python: bool = True) -> int:
    changed = 0

    def _replace(match: re.Match[str]) -> str:
        prefix = match.group('prefix')
        ver = versions.get(prefix)
        if not ver:
            return match.group(0)
        return f'{prefix}?v={ver}'

    sw_target = STATIC_DIR / 'sw.js'
    non_sw_targets = [
        target for target in TEXT_TARGETS
        if target != sw_target and (include_python or target.suffix != '.py')
    ]
    for target in non_sw_targets:
        if not target.is_file():
            continue
        raw = target.read_text(encoding='utf-8')
        updated = ASSET_RE.sub(_replace, raw)
        if updated != raw:
            target.write_bytes(updated.replace('\r\n', '\n').encode('utf-8'))
            changed += 1

    if sw_target.is_file():
        raw = sw_target.read_text(encoding='utf-8')
        updated = ASSET_RE.sub(_replace, raw)
        # Exclude sw.js itself and re-hash precached HTML shells after their asset
        # query strings are finalized so running optimize_static.py twice is idempotent.
        sig_entries = [
            f'{k}={versions[k]}'
            for k in sorted(versions)
            if k != 'static/sw.js' and not k.endswith('.html')
        ]
        for html_name in ('index.html', 'offline.html'):
            html_path = STATIC_DIR / html_name
            if html_path.is_file():
                sig_entries.append(f'static/{html_name}={numeric_hash(html_path)}')
        shell_sig = hashlib.sha256('\n'.join(sig_entries).encode('utf-8')).hexdigest()
        sw_ver = str((int(shell_sig[:8], 16) % 8999999) + 1000000)
        updated = SW_CACHE_RE.sub(lambda m: f'{m.group(1)}{sw_ver}{m.group(3)}', updated, count=1)
        if updated != raw:
            sw_target.write_bytes(updated.replace('\r\n', '\n').encode('utf-8'))
            changed += 1

    if not include_python:
        return changed

    mapping = {
        'STYLE_VERSION': versions.get('static/style.css'),
        'PROFILE_CSS_VERSION': versions.get('static/profile.css'),
        'MOBILE_VERSION': versions.get('static/mobile.css'),
        'THEME_VERSION': versions.get('static/theme.js'),
        'I18N_VERSION': versions.get('static/i18n.js'),
        'SVG_VERSION': versions.get('static/linkten.svg'),
        'ICON_192_VERSION': versions.get('static/icon-192.png'),
        'PUBLIC_JS_VERSION': versions.get('static/public-profile.js'),
    }
    for pv_path in PROFILE_VIEW_PATHS:
        if not pv_path.is_file():
            continue
        raw_pv = pv_path.read_text(encoding='utf-8')
        updated_pv = raw_pv
        for const_name, ver in mapping.items():
            if not ver:
                continue
            updated_pv = re.sub(
                rf"^({const_name}\s*=\s*')([^']+)(')",
                rf'\g<1>{ver}\g<3>',
                updated_pv,
                count=1,
                flags=re.MULTILINE,
            )
        mobile_ver = versions.get('static/mobile.css')
        if mobile_ver:
            updated_pv = re.sub(
                r'static/mobile\.css\?v=[A-Za-z0-9._-]+',
                f'static/mobile.css?v={mobile_ver}',
                updated_pv,
            )
        if updated_pv != raw_pv:
            pv_path.write_bytes(updated_pv.replace('\r\n', '\n').encode('utf-8'))
            changed += 1

    return changed


def write_precompressed_gz() -> tuple[int, int]:
    written = 0
    removed = 0
    for folder in (STATIC_DIR, ADMIN_ASSETS_DIR):
        if not folder.is_dir():
            continue
        for item in sorted(folder.iterdir()):
            if not item.is_file():
                continue
            if item.suffix == '.gz':
                raw_target = item.with_suffix('')
                if (
                    not raw_target.is_file()
                    or raw_target.suffix not in COMPRESS_EXTS
                    or raw_target.name in SKIP_GZ_NAMES
                ):
                    item.unlink()
                    removed += 1
                continue
            if item.suffix not in COMPRESS_EXTS or item.name in SKIP_GZ_NAMES:
                continue
            raw_bytes = item.read_bytes()
            gz_bytes = gzip.compress(raw_bytes, compresslevel=9, mtime=0)
            gz_path = item.with_name(item.name + '.gz')
            if len(gz_bytes) >= len(raw_bytes):
                if gz_path.is_file():
                    gz_path.unlink()
                    removed += 1
                continue
            if not gz_path.is_file() or gz_path.read_bytes() != gz_bytes:
                gz_path.write_bytes(gz_bytes)
                written += 1

    locales_dir = STATIC_DIR / 'locales'
    if locales_dir.is_dir():
        for gz_item in sorted(locales_dir.glob('*.gz')):
            if not gz_item.is_file():
                continue
            raw_target = gz_item.with_suffix('')
            if not raw_target.is_file() or not gz_item.name.endswith('.client.json.gz'):
                gz_item.unlink()
                removed += 1

    return written, removed


def generate_client_locales() -> None:
    """Emit slim client-only <lang>.client.json (+.gz) bundles and purge legacy i18n-bundles.js."""
    for legacy in (STATIC_DIR / 'i18n-bundles.js', STATIC_DIR / 'i18n-bundles.js.gz'):
        if legacy.is_file():
            legacy.unlink()
    locales_dir = STATIC_DIR / 'locales'
    if not locales_dir.is_dir():
        return
    base_ui = {}
    tr_file = locales_dir / 'tr.json'
    if tr_file.is_file():
        base_ui = (json.loads(tr_file.read_text(encoding='utf-8'))).get('ui') or {}
    for p in sorted(locales_dir.glob('*.json')):
        if not re.fullmatch(r'[a-z]{2,8}', p.stem):
            continue
        data = json.loads(p.read_text(encoding='utf-8'))
        merged_ui = dict(base_ui)
        if p.stem != 'tr':
            merged_ui.update(data.get('ui') or {})
        entry: dict = {
            '_meta': data.get('_meta') or {},
            'ui': merged_ui,
        }
        body = json.dumps(entry, ensure_ascii=False, separators=(',', ':'))
        target = locales_dir / f'{p.stem}.client.json'
        if not target.is_file() or target.read_text(encoding='utf-8') != body:
            target.write_bytes(body.encode('utf-8'))
        raw_bytes = target.read_bytes()
        gz_bytes = gzip.compress(raw_bytes, compresslevel=9, mtime=0)
        gz_path = locales_dir / f'{p.stem}.client.json.gz'
        if len(gz_bytes) >= len(raw_bytes):
            if gz_path.is_file():
                gz_path.unlink()
        elif not gz_path.is_file() or gz_path.read_bytes() != gz_bytes:
            gz_path.write_bytes(gz_bytes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Sync static asset ?v= hashes and precompressed .gz files.')
    parser.add_argument(
        '--static-only',
        action='store_true',
        help='Skip updating Python source targets under linkten/ (only update static/ and admin_assets/).',
    )
    args = parser.parse_args(argv)
    generate_client_locales()
    changed_files = rewrite_bare_static_refs()
    versions = build_version_map()
    changed_files += rewrite_text_targets(versions, include_python=not args.static_only)
    written_gz, removed_gz = write_precompressed_gz()
    print(f'Synced {len(versions)} assets across {changed_files} files; wrote {written_gz} .gz files, removed {removed_gz} stale .gz files.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
