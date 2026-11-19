"""Isolated gallery metadata adapter. Never treats video covers as photos."""
import json
import logging
import sys
import re
from urllib.parse import urlsplit
from akis.download_errors import DownloadError, classify_download_error, make_error

def mobile_post_url(url):
    parsed=urlsplit(url)
    match=re.fullmatch(r'/v/(\d+)\.html',parsed.path)
    if parsed.scheme=='https' and parsed.hostname in ('m.tiktok.com','www.tiktok.com') and match:
        return 'https://www.tiktok.com/@/video/'+match[1]
    return None

def extract(url):
    from gallery_dl import config, job
    config.set(('extractor',),'timeout',15)
    config.set(('extractor',),'retries',1)
    config.set(('extractor',),'image-range','1-21')
    config.set(('extractor','tiktok'),'audio',False)
    config.set(('extractor','tiktok'),'covers',False)
    config.set(('extractor','twitter'),'retweets',False)
    config.set(('extractor','twitter'),'quoted',False)
    task=job.DataJob(url,file=None,resolve=1)
    task.run()
    if not any(m[0]==3 for m in task.data):
        # Some short links redirect to m.tiktok.com/v/ID.html. gallery-dl's
        # forced Post extractor leaves these as unresolved queue messages.
        canonical=next((mobile_post_url(m[1]) for m in task.data
                        if m[0]==6 and mobile_post_url(m[1])),None)
        if canonical:
            task=job.DataJob(canonical,file=None,resolve=1)
            task.run()
    return image_metadata(task.data, url, task.exception)

def image_metadata(messages,url,error=None):
    entries=[];has_video=False
    for message in messages:
        if message[0]!=3:continue
        _,media,meta=message
        extension=str(meta.get('extension','')).lower()
        if extension in ('mp4','webm','m3u8') or meta.get('type')=='video':
            has_video=True;continue
        if extension not in ('jpg','jpeg','png','webp','avif') and meta.get('type')!='image':continue
        if not media.startswith('https://'):continue
        entries.append(dict(id=str(len(entries)),title=meta.get('title') or meta.get('content') or 'Fotoğraflar',
                            formats=[],thumbnails=[dict(url=media,**({'ext':extension} if extension in ('jpg','jpeg','png','webp','avif') else {}))],http_headers={'Referer':url}))
    if entries and has_video:raise ValueError('Fotoğraf ve video karışık albümler henüz desteklenmiyor.')
    if not entries:
        if error:raise classify_download_error(type(error).__name__+': '+str(error))
        raise make_error('no_media')
    return dict(_type='playlist',entries=entries,title=entries[0]['title'])

if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    try:print(json.dumps(extract(sys.argv[1])))
    except Exception as error:
        reason=error if isinstance(error,DownloadError) else classify_download_error(type(error).__name__+': '+str(error))
        print('AKIS_ERROR '+json.dumps(dict(code=reason.code)),file=sys.stderr)
        sys.exit(1)
