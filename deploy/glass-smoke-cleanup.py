import json,sys,re,shutil
from pathlib import Path
sys.path.insert(0,'/opt/video-downloader')
from accounts import Accounts
uid=json.loads(Path('/tmp/glass-smoke.local').read_text(encoding='utf-8-sig'))['id']
store=Accounts('/var/lib/video-downloader/members.sqlite3')
with store.db() as db:
    member=db.execute('SELECT email FROM members WHERE id=?',(uid,)).fetchone()
    assert member and member['email'].startswith('glass-smoke-') and member['email'].endswith('@example.invalid')
    keys=[row[0] for row in db.execute('SELECT job_id FROM job_metrics WHERE member_id=?',(uid,))]
for key in keys:
    assert re.fullmatch('[a-f0-9]{32}',key)
    path=(Path('/var/lib/video-downloader')/key).resolve()
    assert path.parent==Path('/var/lib/video-downloader')
    shutil.rmtree(path,ignore_errors=True)
store.manage(uid,'delete')
print('Temporary visual-test account removed.')
