"""Incremental artwork for already-matched shows; owned by the TMDB worker."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time
import urllib.parse
import xml.etree.ElementTree as ET

DB=Path('/opt/jellyfin/config/data/jellyfin.db')


def inventory(show,pattern):
    files={}
    for stream in show.rglob('*.strm'):
        match=pattern.search(stream.name)
        if match:files[(int(match[1]),int(match[2]))]=stream
    signature=hashlib.sha256(json.dumps(sorted((str(p.relative_to(show)),p.stat().st_size,p.stat().st_mtime_ns) for p in files.values())).encode()).hexdigest()
    return files,signature


def add_episode_fields(nfo,episode,url):
    try:tree=ET.parse(nfo);root=tree.getroot()
    except (OSError,ET.ParseError):return False
    changed=False
    for name,value in [('thumb',url),('plot',episode.get('overview')),('aired',episode.get('air_date'))]:
        if value and not root.findtext(name):
            node=root.find(name)
            if node is None:node=ET.SubElement(root,name)
            node.text=str(value);changed=True
    if changed:
        # Existing episode NFOs may be hard-linked into the alternate source.
        # Updating this same inode preserves that link and all existing fields.
        nfo.write_text(ET.tostring(root,encoding='unicode')+'\n',encoding='utf-8')
    return changed


def ensure_image(module,token,item,url,budget=None):
    parsed=urllib.parse.urlsplit(url or '')
    if parsed.scheme!='https' or parsed.hostname!='image.tmdb.org':return False
    headers=module.jf_headers(token)
    images=module.http_json(module.JF+'/Items/'+item+'/Images',headers=headers) or []
    if any(i.get('ImageType')=='Primary' for i in images):return True
    if budget is not None:
        if budget[0]<=0:return False
        budget[0]-=1
    module.http_json(module.JF+'/Items/'+item+'/RemoteImages/Download?'+urllib.parse.urlencode({'type':'Primary','imageUrl':url}),data=b'',headers=headers,method='POST')
    images=module.http_json(module.JF+'/Items/'+item+'/Images',headers=headers) or []
    return any(i.get('ImageType')=='Primary' for i in images)


def refresh(module,nfo,state,token,max_images=16,force=False):
    key=str(nfo)
    root=ET.parse(nfo).getroot()
    ident=next((e.text for e in root.findall('uniqueid') if e.get('type')=='tmdb'),None)
    if not ident or not ident.isdigit():return
    files,signature=inventory(nfo.parent,module.EPISODE)
    cache=state.setdefault('episode_artwork',{});previous=cache.get(key,{})
    now=time.time()
    if not force and previous.get('signature')==signature and previous.get('retry_after',0)>now:return
    seasons={str(s):hashlib.sha256(json.dumps(sorted((str(p),p.stat().st_mtime_ns,p.stat().st_size) for (sn,_),p in files.items() if sn==s)).encode()).hexdigest() for s in {sn for sn,_ in files}}
    if force:watch={int(s) for s in seasons}
    elif previous:
        watch={int(s) for s,value in seasons.items() if previous.get('seasons',{}).get(s)!=value}|set(previous.get('watch',[]))
    else:
        # Seed already-completed, unchanged shows without re-fetching the archive.
        watch={s for (s,_),p in files.items() if p.stat().st_mtime_ns>nfo.stat().st_mtime_ns}
    if not watch:
        cache[key]={'signature':signature,'seasons':seasons,'watch':[],'retry_after':now+10*365*86400}
        return
    pending=unavailable=verified=0
    changed=[];budget=[max_images]
    with closing(sqlite3.connect('file:'+str(DB)+'?mode=ro',uri=True,timeout=5)) as con:
        for season in sorted(watch):
            if not any(s==season for s,_ in files):continue
            module.wait_idle()
            data=module.season_details(int(ident),season)
            if not data:
                unavailable+=sum(s==season for s,_ in files);continue
            by_episode={int(e['episode_number']):e for e in data.get('episodes',[]) if e.get('episode_number') is not None}
            # Season posters follow the same missing-only rule as episode stills.
            season_dir=next(p.parent for (s,_),p in files.items() if s==season)
            targets=[]
            if data.get('poster_path'):
                targets.append((season_dir,module.img_url(data['poster_path'],'w500')))
            for (sn,en),stream in files.items():
                if sn!=season:continue
                ep=by_episode.get(en,{})
                url=module.img_url(ep.get('still_path'),'w500')
                if not url:unavailable+=1;continue
                episode_nfo=stream.with_suffix('.nfo')
                if add_episode_fields(episode_nfo,ep,url):changed.append(str(stream).replace('/opt/media/','/media/',1))
                targets.append((stream,url))
            for path,url in targets:
                jf_path=str(path).replace('/opt/media/','/media/',1)
                row=con.execute('SELECT Id FROM BaseItems WHERE Path=? LIMIT 1',(jf_path,)).fetchone()
                if not row:pending+=1;continue
                if ensure_image(module,token,row[0].replace('-',''),url,budget):verified+=1
                else:pending+=1
    # NFOs are already present locally; notify only changed episodes, no full scan.
    if changed:
        module.http_json(module.JF+'/Library/Media/Updated',data=json.dumps({'Updates':[{'Path':p,'UpdateType':'Modified'} for p in changed]}).encode(),headers={**module.jf_headers(token),'Content-Type':'application/json'},method='POST')
    cache[key]={'signature':signature,'seasons':seasons,'watch':sorted(watch) if pending or unavailable else [],'retry_after':now+(300 if pending else 86400),'verified_images':verified,'missing_in_tmdb':unavailable,'pending':pending,'checked':now}
    with module.LOCK:module.save_state(state)
    module.log(f'episode artwork {nfo.parent.name}: verified={verified} unavailable={unavailable} pending={pending}')
