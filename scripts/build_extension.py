#!/usr/bin/env python3
"""Dual-package Chrome Extension builder for Linkten v2.0.

Outputs:
1. static/linkten-chrome-extension.zip
   Full 14-platform Direct Edition (byte-for-byte identical to eklenti/, keeps RSA `key`
   for deterministic extension ID `hpaokmhincbidigdafdodmiihkljahje`).
2. artifacts/linkten-chrome-web-store.zip
   Chrome Web Store Policy-Compliant Edition (removes `key` for new CWS uploads and
   strips YouTube host permissions / metadata so CWS review approves cleanly).
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EKLENTI_DIR = ROOT / 'eklenti'
DIRECT_ZIP = ROOT / 'static' / 'linkten-chrome-extension.zip'
CWS_ZIP = ROOT / 'artifacts' / 'linkten-chrome-web-store.zip'

TEXT_SUFFIXES = {'.json', '.js', '.css', '.html', '.svg', '.txt', '.md'}
SKIP_NAMES = {'.DS_Store', 'Thumbs.db', 'desktop.ini'}

CWS_DESCRIPTIONS = {
    'tr': 'Desteklenen sosyal medya ve müzik platformlarından tek tıkla MP4, MP3, FLAC ve fotoğraf galerisi indirin.',
    'en': 'One-click MP4, MP3, FLAC, and photo gallery downloader for supported social and music platforms.',
    'de': 'MP4-, MP3-, FLAC- und Fotogalerie-Downloader mit einem Klick für unterstützte soziale und Musikplattformen.',
    'es': 'Descargador en un clic de MP4, MP3, FLAC y galerías de fotos para plataformas sociales y musicales compatibles.',
    'fr': 'Téléchargeur en un clic de MP4, MP3, FLAC et galeries photo pour les plateformes sociales et musicales prises en charge.',
    'pt': 'Baixador em um clique de MP4, MP3, FLAC e galerias de fotos para plataformas sociais e de música compatíveis.',
}

FIXED_ZIP_DT = (2026, 1, 1, 0, 0, 0)


def normalize_lf_files(base_dir: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(base_dir.rglob('*'), key=lambda p: p.relative_to(base_dir).as_posix()):
        if not path.is_file() or path.name in SKIP_NAMES or '.git' in path.parts:
            continue
        if path.suffix.lower() in TEXT_SUFFIXES:
            raw = path.read_bytes()
            normalized = raw.replace(b'\r\n', b'\n').replace(b'\r', b'\n')
            if normalized != raw:
                path.write_bytes(normalized)
        files.append(path)
    return files


def write_zip_entry(zf: zipfile.ZipFile, arcname: str, payload: bytes) -> None:
    info = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_DT)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    zf.writestr(info, payload)


def transform_for_cws(rel_posix: str, payload: bytes) -> bytes:
    if rel_posix == 'manifest.json':
        manifest = json.loads(payload.decode('utf-8'))
        manifest.pop('key', None)
        manifest['host_permissions'] = [
            perm for perm in manifest.get('host_permissions', [])
            if 'youtube.com' not in perm and 'youtu.be' not in perm
        ]
        for cs in manifest.get('content_scripts', []):
            cs['matches'] = [
                m for m in cs.get('matches', [])
                if 'youtube.com' not in m and 'youtu.be' not in m
            ]
        return (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode('utf-8')

    m = re.match(r'^_locales/([a-z]{2})/messages\.json$', rel_posix)
    if m:
        lang = m.group(1)
        messages = json.loads(payload.decode('utf-8'))
        if lang in CWS_DESCRIPTIONS and 'extDescription' in messages:
            messages['extDescription']['message'] = CWS_DESCRIPTIONS[lang]
        return (json.dumps(messages, ensure_ascii=False, indent=2) + '\n').encode('utf-8')

    return payload


def build_packages() -> dict[str, object]:
    files = normalize_lf_files(EKLENTI_DIR)
    DIRECT_ZIP.parent.mkdir(parents=True, exist_ok=True)
    CWS_ZIP.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(DIRECT_ZIP, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z_direct:
        for file_path in files:
            rel_posix = file_path.relative_to(EKLENTI_DIR).as_posix()
            write_zip_entry(z_direct, rel_posix, file_path.read_bytes())

    with zipfile.ZipFile(CWS_ZIP, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z_cws:
        for file_path in files:
            rel_posix = file_path.relative_to(EKLENTI_DIR).as_posix()
            raw = file_path.read_bytes()
            write_zip_entry(z_cws, rel_posix, transform_for_cws(rel_posix, raw))

    return {
        'file_count': len(files),
        'direct_zip': str(DIRECT_ZIP.relative_to(ROOT).as_posix()),
        'direct_bytes': DIRECT_ZIP.stat().st_size,
        'cws_zip': str(CWS_ZIP.relative_to(ROOT).as_posix()),
        'cws_bytes': CWS_ZIP.stat().st_size,
    }


if __name__ == '__main__':
    report = build_packages()
    print(json.dumps(report, ensure_ascii=False, indent=2))
