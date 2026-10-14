"""Parse machine-readable yt-dlp progress without exposing upstream URLs."""
import json


def update_progress(job, text):
    parts = job.setdefault('_parts', {})
    for line in text.splitlines():
        if not line.startswith('AKIS_PROGRESS '):
            continue
        try:
            data = json.loads(line[len('AKIS_PROGRESS '):])
            progress = data['progress']
            key = str(data.get('format') or 'media')
            downloaded = max(0, float(progress.get('downloaded_bytes') or 0))
            total = max(downloaded, float(progress.get('total_bytes') or progress.get('total_bytes_estimate') or 0))
            parts[key] = dict(downloaded=downloaded, total=total)
            speed = progress.get('speed')
            job.update(phase='download', downloaded_bytes=round(sum(p['downloaded'] for p in parts.values())),
                       speed=round(speed) if isinstance(speed,(int,float)) and speed>0 else None)
            expected = job.get('estimates',{}).get(job.get('mode','video'),{}).get(str(job.get('quality')))
            total = max(sum(p['total'] for p in parts.values()), expected or 0)
            job['total_bytes'] = round(total) if total else None
            job['eta'] = round(max(0,total-job['downloaded_bytes'])/speed) if total and isinstance(speed,(int,float)) and speed>0 else None
            if total:
                job['progress'] = max(job.get('progress',0), min(95, 95*job['downloaded_bytes']/total))
        except (ValueError,TypeError,KeyError):
            continue
    if any(mark in text for mark in ('[Merger]', '[VideoRemuxer]', '[ExtractAudio]', '[AudioConvertor]')):
        job.update(phase='convert' if job.get('mode')=='audio' else 'merge', speed=None, eta=None,
                   progress=max(96,job.get('progress',0)))
