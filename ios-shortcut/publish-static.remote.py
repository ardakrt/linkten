from pathlib import Path
import hashlib, os
source = Path('/home/opc/akis-empty-template.shortcut')
target = Path('/opt/video-downloader/static/ios/AKIS-v12.shortcut')
target.parent.mkdir(exist_ok=True, mode=0o755)
assert not target.exists(), 'Refusing to overwrite an existing published file'
old = target.parent/'AKIŞ ile İndir.shortcut'
if old.exists():
    assert hashlib.sha256(old.read_bytes()).hexdigest() == '4c133da8cda9e1b387e9308a880f8f6da35319bf0348ea6760aae7bc1f07399b', 'Unexpected published version'
target.write_bytes(source.read_bytes())
target.chmod(0o644)
replacement = target.parent/'akis-update.tmp'
replacement.write_bytes(source.read_bytes())
replacement.chmod(0o644)
os.replace(str(replacement), str(old))
source.unlink()
print(hashlib.sha256(target.read_bytes()).hexdigest())
