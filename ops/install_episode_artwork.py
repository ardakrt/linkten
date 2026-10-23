"""Hash-guarded patch to the existing TMDB worker; no credential/state replacement."""
import argparse,ast,datetime,hashlib,shutil,subprocess
from pathlib import Path


def patch_worker(source):
    if 'import tmdb_episode_refresh' in source:return source
    for anchor in ['import tmdb_review as review\n','    if key in done and forced_id is None:\n        return','            if str(nfo) in done or state.get("retry_after", {}).get(str(nfo), 0) > time.time():']:
        assert source.count(anchor)==1,'Unexpected TMDB worker layout'
    source=source.replace('import tmdb_review as review\n','import tmdb_review as review\nimport tmdb_episode_refresh\nimport sys\n',1)
    source=source.replace('    if key in done and forced_id is None:\n        return','    if key in done and forced_id is None:\n        if kind == "tv":\n            tmdb_episode_refresh.refresh(sys.modules[__name__], nfo, state, token)\n        return',1)
    source=source.replace('            if str(nfo) in done or state.get("retry_after", {}).get(str(nfo), 0) > time.time():','            if state.get("retry_after", {}).get(str(nfo), 0) > time.time():',1)
    anchor='        write_episode_nfos(nfo.parent, tmdb_id, meta.get("seasons") or [])'
    assert source.count(anchor)==1
    source=source.replace(anchor,anchor+'\n        tmdb_episode_refresh.refresh(sys.modules[__name__], nfo, state, token, force=True)',1)
    ast.parse(source);return source


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--expected-sha256',required=True);args=parser.parse_args()
    worker=Path('/opt/jellyfin/tmdb-metadata.py');raw=worker.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==args.expected_sha256,'Live worker changed'
    updated=patch_worker(raw.decode('utf-8-sig'))
    backup=worker.parent/'maintenance-backups'/('episode-artwork-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    backup.mkdir(mode=0o700);shutil.copy2(worker,backup/worker.name)
    # The worker is the sole metadata state writer; stop it before replacing code.
    subprocess.run(['systemctl','stop','tmdb-metadata.service'],check=True)
    helper=worker.parent/'tmdb_episode_refresh.py'
    helper.write_bytes(Path(__file__).with_name(helper.name).read_bytes());helper.chmod(0o640)
    tmp=worker.with_suffix('.new');tmp.write_text(updated);tmp.chmod(0o644);tmp.replace(worker)
    subprocess.run(['restorecon',str(worker),str(helper)],check=True)
    subprocess.run(['systemctl','start','tmdb-metadata.service'],check=True)
    print('Backup:',backup)


if __name__=='__main__':main()
