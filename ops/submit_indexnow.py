#!/usr/bin/env python3
"""Submit Linkten's canonical sitemap URLs to IndexNow (Bing, Yandex, Naver, Seznam, Yep)."""
import argparse
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from linkten import seo  # noqa: E402

INDEXNOW_ENDPOINTS = (
    'https://api.indexnow.org/indexnow',
    'https://yandex.com/indexnow',
)


def submit_to_endpoint(endpoint: str, urls: list[str], *, timeout: float = 20.0) -> tuple[int, str]:
    key = seo.INDEXNOW_KEY
    payload = {
        'host': 'linkten.app',
        'key': key,
        'keyLocation': f'{seo.PUBLIC_ORIGIN}/{key}.txt',
        'urlList': urls,
    }
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(
        endpoint,
        data=body,
        method='POST',
        headers={
            'Content-Type': 'application/json; charset=utf-8',
            'User-Agent': 'Linkten-IndexNow/1.1',
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode('utf-8', 'replace')
    except Exception as exc:
        return 0, str(exc)


def submit(urls: list[str], *, dry_run: bool = False, timeout: float = 20.0) -> tuple[int, str]:
    key = seo.INDEXNOW_KEY
    payload = {
        'host': 'linkten.app',
        'key': key,
        'keyLocation': f'{seo.PUBLIC_ORIGIN}/{key}.txt',
        'urlList': urls,
    }
    if dry_run:
        return 0, json.dumps(payload, ensure_ascii=False, indent=2)
    results = {}
    best_status = 0
    for ep in INDEXNOW_ENDPOINTS:
        st, detail = submit_to_endpoint(ep, urls, timeout=timeout)
        results[ep] = {'status': st, 'detail': detail[:160]}
        if st in (200, 202):
            best_status = st
        elif best_status == 0:
            best_status = st
    return best_status, json.dumps(results, ensure_ascii=False)


def main() -> int:
    parser = argparse.ArgumentParser(description='Notify IndexNow search engines of Linkten URLs.')
    parser.add_argument('--dry-run', action='store_true', help='Print payload without sending.')
    args = parser.parse_args()
    urls = seo.all_sitemap_urls()
    status, detail = submit(urls, dry_run=args.dry_run)
    if args.dry_run:
        print(detail)
        return 0
    print(json.dumps({'ok': status in (200, 202), 'status': status, 'submitted_urls': len(urls), 'detail': detail}, ensure_ascii=False))
    return 0 if status in (200, 202) else 1


if __name__ == '__main__':
    raise SystemExit(main())
