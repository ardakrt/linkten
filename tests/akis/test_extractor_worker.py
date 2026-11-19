import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class ExtractorWorkerTests(unittest.TestCase):
    def test_reuse_error_recovery_and_recycling(self):
        with tempfile.TemporaryDirectory() as directory:
            worker = subprocess.Popen([os.environ.get('EXTRACTOR_TEST_PYTHON',sys.executable), '-u', 'extractor_worker.py'],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                for index in range(24):
                    args = ['--version'] if index != 1 else ['--nonexistent-option-for-test']
                    log = Path(directory) / f'{index}.log'
                    worker.stdin.write(json.dumps(dict(args=args, log=str(log))) + '\n')
                    worker.stdin.flush()
                    response = json.loads(worker.stdout.readline())
                    self.assertEqual(response['returncode'], 2 if index == 1 else 0)
                    self.assertEqual(response['retire'], index == 23)
                    self.assertTrue(log.stat().st_size)
                self.assertEqual(worker.wait(timeout=10), 0)
            finally:
                if worker.poll() is None:
                    worker.kill()
                worker.wait()
                worker.stdin.close()
                worker.stdout.close()


if __name__ == '__main__':
    unittest.main()
