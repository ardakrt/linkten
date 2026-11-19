"""Private, sequential yt-dlp worker; its pipes are owned by the panel service."""
import contextlib
import json
import os
import sys
import traceback

import yt_dlp
from akis.network_guard import install

MAX_RUNS = int(os.environ.get('EXTRACTOR_MAX_RUNS', '24'))


def main():
    install()
    # Recycle periodically to bound growth in library caches.
    for index in range(MAX_RUNS):
        line = sys.stdin.readline()
        if not line:
            return
        request = json.loads(line)
        code = 0
        force_retire = bool(request.get('ephemeral'))
        with open(request['log'], 'w', encoding='utf-8', buffering=1) as log:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                try:
                    yt_dlp.main(request['args'])
                except SystemExit as exc:
                    code = exc.code if isinstance(exc.code, int) else int(bool(exc.code))
                except Exception:
                    traceback.print_exc()
                    code = 1
        print(json.dumps({'returncode': code, 'retire': force_retire or index == MAX_RUNS - 1}), flush=True)
        if force_retire:
            return


if __name__ == '__main__':
    main()
