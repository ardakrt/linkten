"""Convert a private copy of the reported VP9 video; never change the user's job."""
import hashlib,json,shutil,subprocess,sys,tempfile,time
from pathlib import Path
sys.path.insert(0,'/opt/video-downloader')
from ios_media import prepare_photos,inspect_streams,photos_compatible

source=Path('/var/lib/video-downloader/d641600604fa8fe6a9ae13f03cc0fb7b/video.mp4')
original_hash=hashlib.sha256(source.read_bytes()).hexdigest()
tools='/opt/video-downloader/bin'
with tempfile.TemporaryDirectory(prefix='vp9-proof-',dir='/home/opc/akis-iphone-photos') as directory:
    target=Path(directory)/'video.mp4';shutil.copyfile(source,target)
    before=inspect_streams(target,tools);start=time.monotonic()
    def run(args):
        subprocess.run(args,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=120,check=True)
    converted=prepare_photos(target,tools,run)
    after=inspect_streams(target,tools)
    assert converted and photos_compatible(after)
    assert hashlib.sha256(source.read_bytes()).hexdigest()==original_hash
    report=dict(converted=True,source_unchanged=True,before=before,after=after,
                elapsed_seconds=round(time.monotonic()-start,2))
    print(json.dumps(report))
