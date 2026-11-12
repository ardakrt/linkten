"""Media selection and explicit approximate-size estimates."""
import os
AUDIO_RATES=(128,192,320)


def shortcut_quality_labels(formats):
    """Map conventional short-edge labels to the extractor's height selector."""
    labels={}
    for fmt in formats:
        height=fmt.get('height');width=fmt.get('width')
        if fmt.get('vcodec')=='none' or type(height) not in (int,float) or not 1<=height<=8640:
            continue
        height=int(height)
        short=min(int(width),height) if type(width) in (int,float) and width>=1 else height
        label=str(short)+'p'
        labels[label]=max(height,labels.get(label,0))
    return labels

def extension(job):
    return 'mp3' if job.get('mode')=='audio' else 'mp4'

def estimate_sizes(info,qualities):
    seconds=info.get('duration') or 0
    formats=info.get('formats') or []
    def size(f):
        return f.get('filesize') or f.get('filesize_approx') or ((f.get('tbr') or f.get('abr') or 0)*1000*seconds/8)
    audio_formats=[f for f in formats if f.get('vcodec')=='none' and f.get('acodec') not in (None,'none')]
    # yt-dlp supplies formats in increasing preference order, including codec efficiency.
    compatible_audio=[f for f in audio_formats if f.get('ext')=='m4a'] or audio_formats
    audio=size(compatible_audio[-1]) if compatible_audio else 0
    result={}
    for height in qualities:
        choices=[f for f in formats if f.get('height') and f['height']<=height and f.get('vcodec') not in (None,'none')]
        mp4=[f for f in choices if f.get('ext')=='mp4']
        if choices:
            chosen=sorted(mp4 or choices,key=lambda f:f.get('height') or 0)[-1]
            value=size(chosen)+(audio if chosen.get('acodec')=='none' else 0)
            result[str(height)]=round(value) if value else None
    return {'video':result,'audio':{str(rate):round(seconds*rate*1000/8) if seconds else None for rate in AUDIO_RATES}}

def summarize_video_formats(info, select_quality=False):
    """Extract sorted resolutions, bitrate-aware estimates, audio availability, and thumbnail."""
    formats = info.get('formats') or []
    heights = sorted({int(f['height']) for f in formats if f.get('height') and f.get('vcodec') != 'none'})
    maximum = max(heights) if heights else None
    qualities = [h for h in (360, 480, 720, 1080, 1440, 2160) if maximum and maximum >= h]
    if maximum and maximum not in qualities:
        qualities.append(maximum)
    if select_quality:
        qualities = sorted(h for h in heights if 1 <= h <= 8640)
    return dict(
        title=info.get('title') or 'Video',
        duration=info.get('duration'),
        thumbnail=info.get('thumbnail'),
        qualities=['best'] + sorted(qualities),
        max_height=maximum,
        estimates=estimate_sizes(info, qualities),
        audio_available=any(f.get('acodec') not in (None, 'none') for f in formats),
    )


def transfer_profile(platform):
    """Bounded, independently tunable profiles; preserve proven defaults until measured."""
    key={'YouTube':'YOUTUBE','Instagram':'INSTAGRAM','TikTok':'TIKTOK','X':'X','Facebook':'FACEBOOK'}.get(platform,'DEFAULT')
    def bounded(name, default, low, high):
        try:return max(low,min(high,int(os.environ.get('DOWNLOAD_'+key+'_'+name,default))))
        except ValueError:return default
    return bounded('FRAGMENTS',10,1,16),bounded('CHUNK_MIB',10,1,10)


def output_options(directory,quality,mode,rate,platform=None):
    template='download:AKIS_PROGRESS {"format":%(info.format_id)j,"progress":{"downloaded_bytes":%(progress.downloaded_bytes|0)s,"total_bytes":%(progress.total_bytes|0)s,"total_bytes_estimate":%(progress.total_bytes_estimate|0)s,"speed":%(progress.speed|0)s}}'
    fragments,chunk=transfer_profile(platform)
    common=['--newline','--progress','--progress-delta','0.5','--progress-template',template,'--no-colors','--limit-rate',rate,
            '--concurrent-fragments',str(fragments),'--buffer-size','64K','--http-chunk-size',str(chunk)+'M']
    if mode=='audio':
        return common+['-f','ba[ext=m4a]/ba/b','-x','--audio-format','mp3','--audio-quality',str(quality)+'K',
                       '--postprocessor-args','ExtractAudio+ffmpeg:-threads 2','-o',str(directory/'video.%(ext)s')]
    fmt=('bv*+ba/b' if quality=='best' else f'bv*[height<={quality}][ext=mp4]+ba[ext=m4a]/b[height<={quality}][ext=mp4]/bv*[height<={quality}]+ba/b[height<={quality}]/b')
    return common+['-f',fmt,'--merge-output-format','mp4','--remux-video','mp4',
                   '--postprocessor-args','Merger+ffmpeg:-threads 2','-o',str(directory/'video.%(ext)s')]

