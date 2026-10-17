from pathlib import Path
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
