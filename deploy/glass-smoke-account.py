import sys,json,secrets
sys.path.insert(0,'/opt/video-downloader')
from accounts import Accounts
store=Accounts('/var/lib/video-downloader/members.sqlite3')
email='glass-smoke-'+secrets.token_hex(5)+'@example.invalid'
password=secrets.token_urlsafe(24)
uid=store.create(email,password,approved=True)
print(json.dumps({'email':email,'password':password,'id':uid}))
