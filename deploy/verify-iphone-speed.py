"""Full-length regression of the reported reel in an isolated directory."""
import hashlib,json,shutil,subprocess,sys,tempfile,time
from pathlib import Path
stage=Path(sys.argv[1]) if len(sys.argv)>1 else Path('/home/opc/akis-iphone-speed')
sys.path.insert(0,str(stage))
from ios_media import prepare_photos,inspect_streams,photos_compatible
tools='/opt/video-downloader/bin';root=Path('/home/opc/akis-native-audit')
source=root/'source-best.mp4'
def probe(path):
    return json.loads(subprocess.check_output([tools+'/ffprobe','-v','error','-show_entries',
        'stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,nb_frames:format=duration',
        '-of','json',str(path)],text=True))
def video(info):return next(s for s in info['streams'] if s['codec_type']=='video')
original=hashlib.sha256(source.read_bytes()).hexdigest();before=probe(source)
with tempfile.TemporaryDirectory(prefix='full-proof-',dir=stage) as directory:
    target=Path(directory)/'video.mp4';shutil.copyfile(source,target)
    def run(args):
        with (stage/'full-proof.log').open('wb') as log:
            subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=300,check=True)
    start=time.monotonic();assert prepare_photos(target,tools,run)
    elapsed=round(time.monotonic()-start,3);after=probe(target)
    assert photos_compatible(inspect_streams(target,tools))
    for name in ('width','height','r_frame_rate','nb_frames'):
        assert video(before)[name]==video(after)[name], name
    assert abs(float(before['format']['duration'])-float(after['format']['duration']))<0.1
    assert hashlib.sha256(source.read_bytes()).hexdigest()==original
    report=dict(source_unchanged=True,before=before,after=after,seconds=elapsed,bytes=target.stat().st_size)
    (stage/'full-proof.json').write_text(json.dumps(report));print(json.dumps(report),flush=True)
