"""Publish signed LINKTEN-v16.shortcut to production and verify live HTTPS SHA-256."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import urllib.parse
import urllib.request

root = Path(__file__).resolve().parent
unsigned = plistlib.loads(next(root.glob('*_unsigned.shortcut')).read_bytes())
assert unsigned['WFWorkflowActions'][0]['WFWorkflowActionParameters']['WFTextActionText'] == ''
receipt = json.loads((root / 'signing-receipt.json').read_text(encoding='utf-8'))
source = root / 'Linkten ile İndir.shortcut'
local_v16 = root / 'LINKTEN-v16.shortcut'
shutil.copy2(source, local_v16)

digest = hashlib.sha256(source.read_bytes()).hexdigest()
assert receipt['file']['signed_sha256'] == digest and receipt['workflow_actions_match_source']
assert receipt['file']['input_sha256'] == hashlib.sha256(next(root.glob('*_unsigned.shortcut')).read_bytes()).hexdigest()

key = os.environ.get('SSH_KEY') or str(Path.home() / '.ssh/oci-2026-09-14.key')
target_host = os.environ.get('OCI_HOST') or ''
if not target_host:
    raise SystemExit('Set OCI_HOST=user@your-server before publishing.')
common = ['-i', key, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10']
subprocess.run(['scp', *common, str(source), f'{target_host}:/tmp/linkten-v16-signed.shortcut'], check=True)

remote_script = f'''from pathlib import Path
import hashlib, os, subprocess

expected = {digest!r}
src = Path('/tmp/linkten-v16-signed.shortcut')
assert hashlib.sha256(src.read_bytes()).hexdigest() == expected

ios_dir = Path('/opt/video-downloader/static/ios')

for name in ('LINKTEN-v16.shortcut', 'Linkten ile İndir.shortcut'):
    dst = ios_dir / name
    tmp = ios_dir / (name + '.tmp')
    tmp.write_bytes(src.read_bytes())
    tmp.chmod(0o644)
    os.replace(tmp, dst)
    subprocess.run(['restorecon', '-F', str(dst)], check=False)

src.unlink(missing_ok=True)
print(hashlib.sha256((ios_dir / 'LINKTEN-v16.shortcut').read_bytes()).hexdigest())
'''

proc = subprocess.run(
    ['ssh', *common, target_host, 'sudo /opt/video-downloader/.venv/bin/python -'],
    input=remote_script.encode('utf-8'),
    capture_output=True,
    check=True,
)
assert proc.stdout.decode('utf-8').strip() == digest

public_origin = os.environ.get('PUBLIC_ORIGIN', 'https://linkten.app').rstrip('/')
for pub_url in (
    f'{public_origin}/static/ios/LINKTEN-v16.shortcut',
    f'{public_origin}/static/ios/' + urllib.parse.quote('Linkten ile İndir.shortcut'),
):
    with urllib.request.urlopen(pub_url, timeout=30) as r:
        body = r.read()
        assert r.status == 200 and hashlib.sha256(body).hexdigest() == digest, pub_url
        ct = r.headers.get('Content-Type')

report = dict(
    url=f'{public_origin}/static/ios/LINKTEN-v16.shortcut',
    named_url=f'{public_origin}/static/ios/' + urllib.parse.quote('Linkten ile İndir.shortcut'),
    sha256=digest,
    bytes=len(body),
    content_type=ct,
    https_download_verified=True,
)
(root / 'publication-v16.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
print(json.dumps(report, indent=2, ensure_ascii=False))
