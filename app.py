"""WSGI entry point kept at the repository root for ``gunicorn app:app``.

The implementation lives in :mod:`linkten.app`. This module aliases it so both
``gunicorn app:app`` and legacy ``import app`` statements keep working.
"""
import sys

import linkten.app as _app

sys.modules[__name__] = _app
