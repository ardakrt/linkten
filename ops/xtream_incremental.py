"""Bounded series change polling; reuses the existing importer and its lock/state."""
import importlib.util
import json
from pathlib import Path
import sys
import time

BASE=Path('/opt/jellyfin')
STATUS=BASE/'xtream-incremental-status.json'
MAX_DETAILS=4
AUDIT_INTERVAL=6*3600


def select_changes(rows,known,meta,now,limit=MAX_DETAILS):
    valid={str(r.get('series_id')):r for r in rows if isinstance(r,dict) and r.get('series_id') and (r.get('name') or '').strip()}
    retries=meta.get('retry_after',{})
    changed=[];unchanged=[]
    for ident,row in valid.items():
        old=known.get(ident,{})
        # Legacy imports intentionally cached only name/update stamp. Missing
        # episode IDs alone must not turn the entire old catalog into changes.
        different=(not old or str(row.get('last_modified') or '')!=str(old.get('last_modified') or ''))
        if retries.get(ident,0)>now:continue
        (changed if different else unchanged).append(row)
    def modified(row):
        try:return int(row.get('last_modified') or 0)
        except (ValueError,TypeError):return 0
    changed.sort(key=modified,reverse=True)
    selected=[(row,'changed') for row in changed[:limit]]
    # A bounded occasional audit catches some providers that omit update stamps.
    # No claim is made that a missing provider signal can be detected instantly.
    if not selected and unchanged and now-meta.get('last_audit',now)>=AUDIT_INTERVAL:
        checked=meta.get('checked',{})
        selected=[(min(unchanged,key=lambda r:checked.get(str(r['series_id']),0)),'audit')]
    return selected,len(changed)


def checkpoint(sync,state,paths,posters):
    state['pending_notifications']=list(dict.fromkeys(state.get('pending_notifications',[])+paths))
    state['pending_posters']={**state.get('pending_posters',{}),**posters}
    # Importer state and target queue precede notification/network work.
    sync.save_state(state)
    sync.jellyfin_index.queue(paths)


def run(sync,now=None):
    started=time.monotonic();now=time.time() if now is None else now
    cfg=sync.load_config()
    alternate=json.loads(sync.XAMARIN_CONFIG_FILE.read_text())
    sync.XAMARIN_HOST=alternate['host'];sync.XAMARIN_USER=alternate['username'];sync.XAMARIN_PASS=alternate['password']
    state=sync.load_state()
    meta=state.setdefault('incremental_series',{'last_audit':now})
    original=sync.fetch_xtream
    rows=original('get_series',cfg['host'].rstrip('/'),cfg['username'],cfg['password'])
    if not isinstance(rows,list) or not rows:raise ValueError('Empty or invalid series list; state retained')
    selected,eligible=select_changes(rows,state.get('series',{}),meta,now)
    created=[];posters={};failed=0;fetched=0;completed=0
    for row,reason in selected:
        # The service also has a hard runtime limit; each completed series is saved.
        if time.monotonic()-started>420:break
        ident=str(row['series_id']);detail_ok=False
        def fetch(action,*args,**kwargs):
            nonlocal fetched,detail_ok
            if action=='get_series':return [row]
            if action!='get_series_info':raise ValueError('Unexpected incremental API action')
            fetched+=1
            result=original(action,*args,**kwargs)
            detail_ok=isinstance(result,dict) and isinstance(result.get('episodes'),dict)
            if not detail_ok:raise ValueError('Invalid series detail; retained for retry')
            return result
        sync.fetch_xtream=fetch
        try:
            paths,images=sync.sync_series(cfg,state,force=True)
        finally:sync.fetch_xtream=original
        if not detail_ok:
            failed+=1;meta.setdefault('retry_after',{})[ident]=now+1800
            sync.save_state(state);continue
        meta.setdefault('checked',{})[ident]=now
        meta.setdefault('retry_after',{}).pop(ident,None)
        if reason=='audit':meta['last_audit']=now
        checkpoint(sync,state,paths,images)
        created.extend(paths);posters.update(images);completed+=1
        if paths:
            token=sync.get_jf_auth_token()
            if token:
                rejected=sync.notify_jellyfin(token,paths)
                accepted=set(paths)-set(rejected)
                state['pending_notifications']=[p for p in state['pending_notifications'] if p not in accepted]
                sync.save_state(state)
    # Unchanged lists cause no detail request, image download or Jellyfin scan.
    meta['last_poll']=now;sync.save_state(state)
    return {'state':'Partial' if failed or completed<len(selected) or eligible>completed else 'Completed','checked':now,'series_count':len(rows),'eligible_changes':eligible,'selected':len(selected),'detail_requests':fetched,'processed':completed,'failed':failed,'created_paths':len(created),'remaining_changes':max(0,eligible-completed),'elapsed_seconds':round(time.monotonic()-started,2)}


def write_status(value):
    temporary=STATUS.with_suffix('.tmp');temporary.write_text(json.dumps(value));temporary.chmod(0o600);temporary.replace(STATUS)
    print(json.dumps(value),flush=True)


def main():
    import fcntl
    with Path('/run/lock/xtream-sync.lock').open('a') as handle:
        try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print('Existing sync running; incremental poll skipped',flush=True);return
        sys.path.insert(0,str(BASE))
        spec=importlib.util.spec_from_file_location('incremental_sync',BASE/'xtream-sync.py')
        sync=importlib.util.module_from_spec(spec);sys.modules[spec.name]=sync;spec.loader.exec_module(sync)
        try:
            write_status({'state':'Running','checked':time.time()})
            write_status(run(sync))
        except Exception as error:
            # No credential-bearing request URL in logs/status.
            write_status({'state':'Failed','checked':time.time(),'error':type(error).__name__})
            raise SystemExit(1)


if __name__=='__main__':main()
