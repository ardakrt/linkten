"""Gunicorn/Flask WSGI entrypoint for Akış; aliases the packaged server module."""

import sys

from akis import server as _server

if __name__ == '__main__':
    _server.app.run(host='127.0.0.1', port=8188)
else:
    # Preserve single module identity so Gunicorn (`app:app`) and test patches
    # targeting `app.<attr>` operate directly on the live server context.
    sys.modules[__name__] = _server
