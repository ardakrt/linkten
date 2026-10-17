"""Show only media characteristics from the reported job's saved metadata."""
import json
from pathlib import Path
root=Path('/var/lib/video-downloader/71658da81a675f0794a55ff9d08e6a24')
info=json.loads((root/'source.info.json').read_text())
print(json.dumps({'duration':info.get('duration'),'formats':[
    {k:f.get(k) for k in ('format_id','ext','vcodec','acodec','width','height','fps','tbr','dynamic_range','audio_channels')}
    for f in info.get('formats',[])]}))
