"""Reproducibly build static/akis-chrome-extension.zip from eklenti/."""

import argparse
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = ROOT / 'eklenti'
OUTPUT_ZIP = ROOT / 'static' / 'akis-chrome-extension.zip'
TEXT_EXTENSIONS = {'.js', '.css', '.html', '.json', '.svg', '.md', '.txt'}
FIXED_DATE_TIME = (2026, 1, 1, 0, 0, 0)


def iter_extension_files():
    for path in sorted(SOURCE_DIR.rglob('*')):
        if path.is_file():
            rel = path.relative_to(SOURCE_DIR).as_posix()
            data = path.read_bytes()
            if path.suffix.lower() in TEXT_EXTENSIONS:
                data = data.replace(b'\r\n', b'\n')
            yield rel, data


def build_zip(output_path: Path = OUTPUT_ZIP) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix('.zip.tmp')
    with zipfile.ZipFile(tmp_path, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel, data in iter_extension_files():
            info = zipfile.ZipInfo(rel, date_time=FIXED_DATE_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)
    tmp_path.replace(output_path)
    return output_path


def verify_zip(zip_path: Path = OUTPUT_ZIP) -> list[str]:
    problems = []
    if not zip_path.is_file():
        return [f'Missing archive: {zip_path}']
    expected = dict(iter_extension_files())
    with zipfile.ZipFile(zip_path, 'r') as zf:
        actual = {}
        for name in zf.namelist():
            if name.endswith('/'):
                continue
            raw = zf.read(name)
            if Path(name).suffix.lower() in TEXT_EXTENSIONS:
                raw = raw.replace(b'\r\n', b'\n')
            actual[name] = raw
    for name in sorted(expected.keys() | actual.keys()):
        if name not in expected:
            problems.append(f'Extra file in zip: {name}')
        elif name not in actual:
            problems.append(f'Missing file in zip: {name}')
        elif expected[name] != actual[name]:
            problems.append(f'Out-of-sync content in zip: {name}')
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Only verify static/akis-chrome-extension.zip matches eklenti/')
    args = parser.parse_args(argv)
    if args.check:
        problems = verify_zip()
        if problems:
            for item in problems:
                print(item)
            return 1
        print('OK: static/akis-chrome-extension.zip matches eklenti/')
        return 0
    built = build_zip()
    print(f'Built {built.relative_to(ROOT)} from eklenti/')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
