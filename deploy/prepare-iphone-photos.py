"""Prepare non-secret deployment baseline and disposable live API test."""
import hashlib,json
from pathlib import Path

root=Path(__file__).resolve().parent.parent
baseline=root/'artifacts/iphone-photos-baseline'
(baseline/'baseline.json').write_text(json.dumps({'app.py':hashlib.sha256((baseline/'app.py').read_bytes()).hexdigest()}))
source=(root/'deploy/verify-shortcut41-live.py').read_text()
source=source.replace("dict(url='https://youtu.be/jNQXAC9IVRw')", "dict(url='https://youtu.be/jNQXAC9IVRw',ios_compatible=True)")
needle="    print('LIVE PASS:"
source=source.replace(needle, """    codecs=subprocess.check_output(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries','stream=codec_name,pix_fmt,codec_type','-of','json',str(target)],text=True)
    from ios_media import photos_compatible
    assert photos_compatible(json.loads(codecs)['streams'])
    print('H264/yuv420p and AAC verified',flush=True)
"""+needle)
(root/'deploy/verify-iphone-photos-live.py').write_text(source)
