"""Parse machine-readable yt-dlp progress without exposing upstream URLs."""
import json


def observe_process_phase(job, observed_at, *, finished=False):
    """Accumulate sampled transfer/conversion time for one managed process."""
    prior = job.get('_observed_process_phase')
    if prior and (finished or prior[0] != job.get('phase')):
        phase, started = job.pop('_observed_process_phase')
        field = 'source_transfer_observed' if phase == 'download' else 'conversion_observed'
        timings = job.setdefault('timings', {})
        timings[field] = round(timings.get(field, 0) + max(0, observed_at - started), 3)
    if not finished and job.get('phase') in ('download', 'merge', 'convert'):
        job.setdefault('_observed_process_phase', (job['phase'], observed_at))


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
