"""Isolated gallery metadata adapter. Never treats video covers as photos."""
import json
import logging
import os
import sys
import re
from urllib.parse import urlsplit
from .download_errors import DownloadError, classify_download_error, make_error
from . import network_guard

_NET_GUARD_INSTALLED = False


def _ensure_network_guard():
    global _NET_GUARD_INSTALLED
    if not _NET_GUARD_INSTALLED:
        os.environ.setdefault('AKIS_IS_EXTRACTOR_WORKER', '1')
        network_guard.install()
        _NET_GUARD_INSTALLED = True

def mobile_post_url(url):
    parsed=urlsplit(url)
    match=re.fullmatch(r'/v/(\d+)\.html',parsed.path)
    if parsed.scheme=='https' and parsed.hostname in ('m.tiktok.com','www.tiktok.com') and match:
        return 'https://www.tiktok.com/@/video/'+match[1]
    return None

_ALLOWED_QUEUE_HOSTS = frozenset((
    'tiktok.com', 'www.tiktok.com', 'm.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com',
    'x.com', 'www.x.com', 'mobile.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com',
    'instagram.com', 'www.instagram.com',
))


def _allowed_queue_redirect(url):
    if not isinstance(url, str) or not url.startswith('https://'):
        return None
    canonical = mobile_post_url(url)
    if canonical:
        return canonical
    parsed = urlsplit(url)
    host = (parsed.hostname or '').lower()
    if parsed.scheme == 'https' and host in _ALLOWED_QUEUE_HOSTS and not parsed.username and not parsed.password:
        return url
    return None


def extract(url):
    _ensure_network_guard()
    from gallery_dl import config, job
    config.set(('extractor',),'timeout',15)
    config.set(('extractor',),'retries',1)
    config.set(('extractor',),'image-range','1-21')
    config.set(('extractor','tiktok'),'audio',True)
    config.set(('extractor','tiktok'),'covers',False)
    config.set(('extractor','twitter'),'retweets',False)
    config.set(('extractor','twitter'),'quoted',False)
    # Disable automatic recursive extractor resolution (resolve=0) so queued URLs
    # cannot dispatch arbitrary gallery_dl extractors or directlink hosts.
    task=job.DataJob(url,file=None,resolve=0)
    task.run()
    if not any(m[0]==3 for m in task.data):
        # Some short links redirect to m.tiktok.com/v/ID.html or canonical post URLs.
        # Follow only explicitly allowlisted platform URLs (max 1 hop).
        canonical=next((_allowed_queue_redirect(m[1]) for m in task.data
                        if m[0]==6 and _allowed_queue_redirect(m[1])),None)
        if canonical and canonical != url:
            task=job.DataJob(canonical,file=None,resolve=0)
            task.run()
    return image_metadata(task.data, url, task.exception)

def image_metadata(messages,url,error=None):
    entries=[];has_video=False;music=None
    for message in messages:
        if message[0]!=3:continue
        _,media,meta=message
        extension=str(meta.get('extension','')).lower()
        if meta.get('type')=='audio' or (extension in ('mp3','m4a','aac','ogg','opus') and meta.get('type')!='image'):
            if isinstance(media,str) and media.startswith('https://') and music is None:
                music={'url':media,'ext':extension if extension in ('mp3','m4a','aac','ogg','opus') else 'mp3'}
                if isinstance(meta.get('duration'),(int,float)) and meta['duration']>0:
                    music['duration']=float(meta['duration'])
            continue
        if extension in ('mp4','webm','m3u8') or meta.get('type')=='video':
            has_video=True;continue
        if extension not in ('jpg','jpeg','png','webp','avif') and meta.get('type')!='image':continue
        if not media.startswith('https://'):continue
        if music is None and isinstance(meta.get('audio_url'),str) and meta['audio_url'].startswith('https://'):
            music={'url':meta['audio_url'],'ext':'m4a'}
            if isinstance(meta.get('audio_duration'),(int,float)) and meta['audio_duration']>0:
                music['duration_ms']=int(float(meta['audio_duration'])*1000)
            ts=meta.get('audio_timestamps')
            if isinstance(ts,list) and ts and isinstance(ts[0],(int,float)) and ts[0]>0:
                music['start_ms']=int(ts[0])
        entries.append(dict(id=str(len(entries)),title=meta.get('title') or meta.get('content') or 'Fotoğraflar',
                            formats=[],thumbnails=[dict(url=media,**({'ext':extension} if extension in ('jpg','jpeg','png','webp','avif') else {}))],http_headers={'Referer':url}))
    if entries and has_video:raise DownloadError('Fotoğraf ve video karışık albümler henüz desteklenmiyor.','unsupported')
    if not entries:
        if error:raise classify_download_error(type(error).__name__+': '+str(error))
        raise make_error('no_media')
    result=dict(_type='playlist',entries=entries,title=entries[0]['title'])
    if music:result['music']=music
    return result

if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    try:print(json.dumps(extract(sys.argv[1])))
    except Exception as error:
        reason=error if isinstance(error,DownloadError) else classify_download_error(type(error).__name__+': '+str(error))
        print('AKIS_ERROR '+json.dumps(dict(code=reason.code)),file=sys.stderr)
        sys.exit(1)
