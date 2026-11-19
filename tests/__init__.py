"""Shared test environment bootstrap; isolates test data and disables background workers."""

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault('SESSION_SECRET', 'test-only-secret-key-32-bytes-minimum')
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')
if 'DATA_DIR' not in os.environ:
    _test_data_dir = tempfile.mkdtemp(prefix='akis-test-data-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, True)
