"""Validated download names and bounded media sections, independent of shell syntax."""
import math
import re


def seconds(value):
    if value in (None, ''):
        return None
    if type(value) in (int, float):
        result = float(value)
    elif isinstance(value, str) and re.fullmatch(r'\d+(?::[0-5]\d){0,2}(?:\.\d{1,3})?', value.strip()):
        result = 0.0
        for part in value.strip().split(':'):
            result = result * 60 + float(part)
    else:
        raise ValueError('Süreyi saniye veya dakika:saniye biçiminde gir. Örnek: 01:30.')
    if not math.isfinite(result) or not 0 <= result <= 1800:
        raise ValueError('Başlangıç ve bitiş 0–30 dakika arasında olmalı.')
    return round(result, 3)


def settings(payload, duration=None):
    name = payload.get('download_name', '')
    if not isinstance(name, str) or len(name) > 100:
        raise ValueError('Dosya adı en fazla 100 karakter olabilir.')
    name = name.strip().rstrip('.')
    if re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', name) or re.fullmatch(r'(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', name):
        raise ValueError('Dosya adında özel işaret veya ayrılmış sistem adı kullanma.')
    start, end = seconds(payload.get('clip_start')), seconds(payload.get('clip_end'))
    if start is not None or end is not None:
        start = start or 0
        if duration is not None:
            if not math.isfinite(duration) or duration <= 0:
                raise ValueError('Bu videonun süresi bilinmediği için kırpma yapılamıyor.')
            if end is None:
                end = min(duration, 1800)
            if start >= duration or end > duration + .05:
                raise ValueError('Kırpma aralığı video süresini aşamaz.')
        if end is not None and end - start < .5:
            raise ValueError('Bitiş, başlangıçtan en az yarım saniye sonra olmalı.')
    return dict(download_name=name, clip_start=start, clip_end=end)


def trim_options(job, source, target):
    if job.get('clip_start') is None and job.get('clip_end') is None:
        return []
    start = job.get('clip_start') or 0
    end = job.get('clip_end')
    options=['-nostdin','-y','-ss',f'{start:g}','-i',str(source)]
    if end is not None:options+=['-t',f'{end-start:g}']
    if job.get('mode')=='audio':
        options+=['-vn','-c:a','libmp3lame','-b:a',str(job['quality'])+'k','-threads','1']
    else:
        options+=['-map','0:v:0?','-map','0:a:0?','-c:v','libx264','-preset','veryfast','-crf','20',
                  '-threads','1','-c:a','aac','-b:a','192k','-movflags','+faststart']
    return options+[str(target)]
