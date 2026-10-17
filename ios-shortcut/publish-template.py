"""Publish empty v10 with optional video quality selection."""
import hashlib
import json
from pathlib import Path
import plistlib
import subprocess
import urllib.parse
import urllib.request

root = Path(__file__).resolve().parent
unsigned = plistlib.loads(next(root.glob('*_unsigned.shortcut')).read_bytes())
assert unsigned['WFWorkflowActions'][0]['WFWorkflowActionParameters']['WFTextActionText'] == ''
receipt = json.loads((root/'signing-receipt.json').read_text(encoding='utf-8'))
source = root/'AKIŞ ile İndir.shortcut'
digest = hashlib.sha256(source.read_bytes()).hexdigest()
assert receipt['file']['signed_sha256'] == digest and receipt['workflow_actions_match_source']
assert receipt['file']['input_sha256'] == hashlib.sha256(next(root.glob('*_unsigned.shortcut')).read_bytes()).hexdigest()
key = str(Path.home()/'.ssh/oci-2026-09-14.key')
common = ['-i',key,'-o','BatchMode=yes']
subprocess.run(['scp',*common,str(source),'opc@203.0.113.10:/home/opc/akis-empty-template.shortcut'],check=True)
# A UTF-8 Python file avoids PowerShell/SSH quoting errors with the Turkish filename.
installer = root/'publish-static.remote.py'
installer.write_text('''from pathlib import Path
import hashlib, os
source = Path('/home/opc/akis-empty-template.shortcut')
target = Path('/opt/video-downloader/static/ios/AKIS-v10.shortcut')
target.parent.mkdir(exist_ok=True, mode=0o755)
assert not target.exists(), 'Refusing to overwrite an existing published file'
target.write_bytes(source.read_bytes())
target.chmod(0o644)
old = target.parent/'AKIŞ ile İndir.shortcut'
if old.exists():
    assert hashlib.sha256(old.read_bytes()).hexdigest() == '760a990b4321a687fd3017e48cce09b9874907baa42d9fdaadf84a07f2882e80', 'Unexpected published version'
replacement = target.parent/'akis-update.tmp'
replacement.write_bytes(source.read_bytes())
replacement.chmod(0o644)
os.replace(str(replacement), str(old))
source.unlink()
print(hashlib.sha256(target.read_bytes()).hexdigest())
''',encoding='utf-8')
subprocess.run(['scp',*common,str(installer),'opc@203.0.113.10:/home/opc/akis-publish-static.py'],check=True)
result = subprocess.run(['ssh',*common,'opc@203.0.113.10','python3 /home/opc/akis-publish-static.py'],capture_output=True,text=True,check=True)
assert result.stdout.strip() == digest
url = 'https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v10.shortcut'
with urllib.request.urlopen(url, timeout=30) as response:
    downloaded = response.read()
    assert response.status == 200 and hashlib.sha256(downloaded).hexdigest() == digest
    content_type = response.headers.get('Content-Type')
with urllib.request.urlopen('https://video.ardakaratas.com.tr/indir/',timeout=30) as response:
    assert response.status == 200
report = dict(url=url,sha256=digest,bytes=len(downloaded),content_type=content_type,
              https_download_verified=True,homepage_http_status=200,
              backend_changed=True,service_restarted=True,
              backend_change='Opt-in select_quality flow, vm.tiktok extractor allowlist, clearer oversized video failure; older automatic-best clients retained')
(root/'publication.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
print(json.dumps(report,indent=2,ensure_ascii=False))
