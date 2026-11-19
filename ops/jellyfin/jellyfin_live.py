"""Maintain the existing Jellyfin tuner without changing stream IDs or source URLs.

EPG and metadata are pulled from the operator's existing Xtream configuration.
Only identical playlist entries are removed. Alternative broadcasts remain usable.
"""
import argparse
import collections
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import urllib.parse
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
import uuid
from contextlib import closing

BASE = Path('/opt/jellyfin')
LIMIT = 40 * 1024 * 1024


def atomic(path, data, mode=0o600):
    path = Path(path)
    temp = path.with_suffix(path.suffix + '.tmp')
    with temp.open('wb') as handle:
        os.chmod(temp, mode)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)


def parse_playlist(text):
    entries = []
    current = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('#EXTINF:'):
            quoted = False
            split = None
            for i, char in enumerate(line):
                if char == '"': quoted = not quoted
                if char == ',' and not quoted:
                    split = i
                    break
            if split is None: raise ValueError('Invalid EXTINF')
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', line[:split]))
            current = {'attrs': attrs, 'name': line[split+1:].strip(), 'options': []}
        elif current is not None and line.startswith('#'):
            current['options'].append(line)
        elif current is not None and line:
            if urllib.parse.urlsplit(line).scheme not in ('http', 'https'):
                raise ValueError('Unsupported source protocol')
            current['url'] = line
            entries.append(current)
            current = None
    if not entries: raise ValueError('Empty playlist')
    return entries


def clean(value):
    return re.sub(r'[\r\n\x00-\x1f"<>]', '', str(value or '')).strip()[:2048]


def stream_id(url):
    return Path(urllib.parse.urlsplit(url).path).stem


def identity(entry):
    return hashlib.sha256((entry['url']+'|'+entry['attrs'].get('tvg-id','')).encode()).hexdigest()


def render(entries):
    lines = ['#EXTM3U']
    for entry in entries:
        attrs = ' '.join(k+'="'+clean(v)+'"' for k,v in entry['attrs'].items())
        lines.extend(['#EXTINF:-1 '+attrs+','+entry['name'], *entry['options'], entry['url']])
    return '\n'.join(lines)+'\n'


def _source_status_request(entry, result):
    headers={'User-Agent':'VLC/3.0.20 LibVLC/3.0.20','Range':'bytes=0-187'}
    try:
        with urllib.request.urlopen(urllib.request.Request(entry['url'],headers=headers),timeout=8) as response:
            response.read(188)
            result.put(response.status)
    except urllib.error.HTTPError as error: result.put(error.code)
    except Exception: result.put(0)


def source_status(entry):
    # DNS and redirect chains can exceed urllib's per-socket timeout.
    import multiprocessing
    context=multiprocessing.get_context('fork')
    result=context.Queue(1)
    process=context.Process(target=_source_status_request,args=(entry,result))
    process.start();process.join(9)
    if process.is_alive():
        process.terminate();process.join(1)
        if process.is_alive():process.kill();process.join()
        result.close();return 0
    try:return result.get(timeout=0.2)
    except Exception:return 0
    finally:result.close()


def quarantine_missing(text, streams, state, now, probe=source_status):
    """Only hide provider-removed sources with three separated permanent failures.

    401/403, network timeouts, or a single failed request never hide a channel.
    Archived entries are rechecked and restored automatically on recovery.
    """
    entries=parse_playlist(text)
    seen={identity(e) for e in entries}
    for entry in state.get('quarantined',[]):
        if identity(entry) not in seen:
            entries.append(entry);seen.add(identity(entry))
    known={str(s.get('stream_id')) for s in streams}
    health=dict(state.get('health',{}))
    missing=[e for e in entries if stream_id(e['url']) not in known]
    missing.sort(key=lambda e:health.get(identity(e),{}).get('last',0))
    checked=0
    for entry in missing[:8]:
        key=identity(entry);old=health.get(key,{})
        if now-old.get('last',0)<6*3600:continue
        code=probe(entry);checked+=1
        if code in (404,410):
            health[key]={'count':old.get('count',0)+1,'first':old.get('first',now),'last':now,'status':code}
        else:
            health[key]={'count':0,'first':now,'last':now,'status':code}
    archived=[];active=[]
    for entry in entries:
        key=identity(entry);record=health.get(key,{})
        if stream_id(entry['url']) in known:
            health.pop(key,None);active.append(entry)
        elif record.get('count',0)>=3 and now-record.get('first',now)>=12*3600:
            archived.append(entry)
        else:active.append(entry)
    if len(archived)>len(entries)*0.05:
        raise ValueError('Too many failing channels; previous playlist retained')
    return render(active), {'health':health,'quarantined':archived}, {'health_checked':checked,'quarantined_channels':len(archived)}


def prepare_playlist(text, streams, categories, state):
    entries = parse_playlist(text)
    known = {str(s.get('stream_id')): s for s in streams}
    groups = {str(c.get('category_id')): clean(c.get('category_name')) for c in categories}
    numbers = dict(state.get('numbers', {}))
    next_number = max([int(n) for n in numbers.values()] + [0]) + 1
    seen, names, result = set(), collections.Counter(), []
    changed_names = changed_logos = duplicate = missing_source = 0
    for entry in entries:
        attrs = entry['attrs']
        # Retain tvg-id and URL: Jellyfin derives its stable channel ID from them.
        fingerprint = identity(entry)
        if fingerprint in seen:
            duplicate += 1
            continue
        seen.add(fingerprint)
        source = known.get(stream_id(entry['url']))
        if source:
            name = clean(source.get('name')) or entry['name']
            category = groups.get(str(source.get('category_id')))
            if category:
                attrs['group-title'] = category.replace('ßeIN', 'beIN')
            icon = source.get('stream_icon') or ''
            if urllib.parse.urlsplit(icon).scheme in ('https', 'http'):
                if attrs.get('tvg-logo') != icon: changed_logos += 1
                attrs['tvg-logo'] = icon
        else:
            name = entry['name']
            missing_source += 1  # An API omission alone must never delete a channel.
        if re.match(r'^\d+(?:\.\d+)?[ .-]+', name):
            name = 'Kanal ' + name  # Native M3U parser otherwise strips 360/24/etc.
        names[name.casefold()] += 1
        if names[name.casefold()] > 1:
            name += ' (Alternatif '+str(names[name.casefold()])+')'
        if name != entry['name']: changed_names += 1
        entry['name'] = attrs['tvg-name'] = clean(name)[:200]
        if fingerprint not in numbers:
            numbers[fingerprint] = next_number
            next_number += 1
        attrs['tvg-chno'] = str(numbers[fingerprint])
        result.append(entry)
    if len(result) < len(entries)*0.95:
        raise ValueError('Unexpected playlist reduction; existing playlist retained')
    return render(result), {**state,'numbers': numbers}, {
        'channels': len(result), 'exact_duplicates_removed': duplicate,
        'names_updated': changed_names, 'logos_updated': changed_logos,
        'not_in_provider_retained': missing_source,
    }


def cached_logo_paths(database):
    """Preserve native artwork references; do not walk the remote metadata mount.

    This is not a filesystem integrity check. Missing artwork remains a normal
    Jellyfin image-repair concern; existing valid logos avoid repeated downloads.
    """
    result={}
    try:
        with closing(sqlite3.connect('file:'+str(database)+'?mode=ro',uri=True,timeout=2)) as con:
            rows=con.execute("SELECT b.ExternalId,i.Path FROM BaseItems b JOIN BaseItemImageInfos i ON i.ItemId=b.Id WHERE b.Type LIKE '%LiveTvChannel%' AND i.ImageType=0 LIMIT 2000").fetchall()
        for external,path in rows:
            if not re.fullmatch(r'/config/metadata/livetv/[a-f0-9]{32}/metadata/poster\.(?:png|jpg|jpeg|webp)',path or ''):continue
            result[(external or '')[-32:]]=path
    except (OSError,sqlite3.Error):pass
    return result


def reuse_logos(text,state,paths):
    entries=parse_playlist(text);sources=dict(state.get('logo_sources',{}));reused=0
    for entry in entries:
        key=identity(entry);remote=entry['attrs'].get('tvg-logo','')
        # Jellyfin GetMD5 uses UTF-16LE and Guid byte ordering.
        native=uuid.UUID(bytes_le=hashlib.md5(entry['url'].encode('utf-16le')).digest()).hex
        path=paths.get(native)
        if path and (key not in sources or sources[key]==remote):
            entry['attrs']['tvg-logo']=path;reused+=1
        sources[key]=remote
    return render(entries),{**state,'logo_sources':sources},reused


def xmltv_time(value):
    try: return dt.datetime.strptime(value, '%Y%m%d%H%M%S %z').timestamp()
    except (ValueError, TypeError): return 0


def validate_epg(raw, playlist, now):
    if len(raw) > LIMIT: raise ValueError('EPG too large')
    root = ET.fromstring(raw)
    channels = {c.get('id') for c in root.findall('channel')}
    programmes = root.findall('programme')
    future = [p for p in programmes if xmltv_time(p.get('stop')) > now]
    if root.tag != 'tv' or not channels or not future:
        raise ValueError('Guide has no current or future programmes; previous guide retained')
    if not any(xmltv_time(p.get('start')) <= now < xmltv_time(p.get('stop')) for p in future):
        raise ValueError('Guide has no currently airing programmes')
    ids = {e['attrs'].get('tvg-id') for e in parse_playlist(playlist)} - {None, ''}
    mapped = ids & channels
    return {'guide_channels': len(channels), 'programmes': len(programmes),
            'future_programmes': len(future), 'mapped_guide_ids': len(mapped),
            'unmapped_guide_ids': len(ids - channels),
            'last_programme_utc': dt.datetime.fromtimestamp(max(xmltv_time(p.get('stop')) for p in future),dt.timezone.utc).isoformat()}


def download(config, endpoint, params):
    query = urllib.parse.urlencode({'username':config['username'], 'password':config['password'], **params})
    url = config['host'].rstrip('/')+'/'+endpoint+'?'+query
    start = time.monotonic()
    request = urllib.request.Request(url, headers={'User-Agent':'IPTVSmartersPro'})
    with urllib.request.urlopen(request, timeout=35) as response:
        chunks, size = [], 0
        while True:
            chunk = response.read(65536)
            if not chunk: break
            size += len(chunk)
            if size > LIMIT or time.monotonic()-start > 100:
                raise ValueError('Provider response exceeded bounds')
            chunks.append(chunk)
    return b''.join(chunks)


def jellyfin(path, method='GET', body=None):
    key = (BASE/'maintenance-api.key').read_text().strip()
    auth = 'MediaBrowser Client="live-maintenance", Device="vm", DeviceId="live-maintenance", Version="1", Token="'+key+'"'
    request = urllib.request.Request('http://127.0.0.1:8097/'+path,
        data=None if body is None else json.dumps(body).encode(), method=method,
        headers={'Authorization':auth, 'Content-Type':'application/json'})
    with urllib.request.urlopen(request,timeout=20) as response:
        raw = response.read()
        return json.loads(raw) if raw else None


def refresh_guide():
    tasks = jellyfin('ScheduledTasks')
    task = next(t for t in tasks if t.get('Key') == 'RefreshGuide')
    if task.get('State') != 'Running':
        jellyfin('ScheduledTasks/Running/'+task['Id'], 'POST', {})


def expire_guide_cache():
    # Native XMLTV keeps a one-hour copy even when a local source file changes.
    root=ET.parse(BASE/'config/config/livetv.xml').getroot()
    for provider in root.findall('./ListingProviders/ListingsProviderInfo'):
        key=provider.findtext('Id','')
        if provider.findtext('Path')=='/config/xtream-epg.xml' and re.fullmatch('[a-fA-F0-9]{32}',key):
            path=BASE/'cache/xmltv'/(key+'.xml')
            if path.is_file():os.utime(path,(0,0))


def run(staged=None):
    import fcntl
    with (BASE/'live-maintenance.lock').open('a') as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return {'skipped':'already running'}
        status_path = BASE/'live-maintenance-status.json'
        if not staged:
            try:
                if time.time()-json.loads(status_path.read_text()).get('at',0)<6*3600:
                    return {'skipped':'guide refreshed within six hours'}
            except (OSError,ValueError): pass
        # Avoid tuner refresh while someone is watching or recording.
        sessions = jellyfin('Sessions')
        if any(s.get('NowPlayingItem',{}).get('Type') == 'TvChannel' for s in sessions) or jellyfin('LiveTv/Recordings?IsInProgress=true').get('Items'):
            return {'skipped':'live playback or recording active'}
        status = {'at':time.time()}
        source = BASE/'config/xtream-live.m3u'
        epg = BASE/'config/xtream-epg.xml'
        state_path = BASE/'live-maintenance-state.json'
        try: state = json.loads(state_path.read_text())
        except (OSError,ValueError): state = {}
        config = json.loads((BASE/'xtream.json').read_text())
        def get(name, endpoint, params):
            return (Path(staged)/name).read_bytes() if staged else download(config,endpoint,params)
        # Fetch and validate all inputs before changing either published file.
        streams = json.loads(get('get_live_streams.json','player_api.php',{'action':'get_live_streams'}))
        categories = json.loads(get('get_live_categories.json','player_api.php',{'action':'get_live_categories'}))
        if not isinstance(streams,list) or not streams or not isinstance(categories,list): raise ValueError('Invalid provider metadata')
        checked, health_state, health_counts = quarantine_missing(source.read_text(),streams,state,time.time())
        playlist, new_state, counts = prepare_playlist(checked,streams,categories,{**state,**health_state})
        counts.update(health_counts)
        paths=cached_logo_paths(BASE/'config/data/jellyfin.db')
        playlist,new_state,reused=reuse_logos(playlist,new_state,paths)
        counts['native_logos_reused']=reused
        raw = get('epg.xml','xmltv.php',{})
        guide = validate_epg(raw,playlist,time.time())
        previous_playlist, previous_epg = source.read_bytes(), epg.read_bytes()
        # A single bounded rollback set, never credentials in logs or public status.
        atomic(source.with_suffix('.m3u.previous'),previous_playlist)
        atomic(epg.with_suffix('.xml.previous'),previous_epg)
        try:
            atomic(source,playlist.encode(),0o644)
            atomic(epg,raw,0o644)
            expire_guide_cache()
            refresh_guide()
        except Exception:
            atomic(source,previous_playlist,0o644);atomic(epg,previous_epg,0o644)
            raise
        atomic(state_path,json.dumps(new_state).encode())
        status.update(counts);status.update(guide);status['refresh_requested']=True
        atomic(BASE/'live-maintenance-status.json',json.dumps(status).encode())
        return status


if __name__ == '__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--staged');args=parser.parse_args()
    try: print(json.dumps(run(args.staged),ensure_ascii=False))
    except Exception as error:
        # urllib exceptions may contain credential-bearing URLs: log only type.
        print(json.dumps({'error':type(error).__name__,'previous_files_retained':True}));raise SystemExit(1)
