"""Persistent dashboard authentication; no raw tokens or passwords on disk."""
from contextlib import closing, contextmanager
import hashlib
import hmac
import ipaddress
import os
from pathlib import Path
import secrets
import sqlite3
import time

LIFETIME=7*86400


def bucket(address):
    try:
        ip=ipaddress.ip_address(address)
        if isinstance(ip,ipaddress.IPv6Address) and ip.ipv4_mapped:ip=ip.ipv4_mapped
        return str(ipaddress.ip_network(str(ip)+'/64',strict=False)) if ip.version==6 else str(ip)
    except ValueError:return 'unknown'


class Security:
    def __init__(self,path,password):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        key=self.path.with_suffix('.key')
        try:
            with key.open('xb') as handle:
                os.chmod(key,0o600);handle.write(secrets.token_bytes(32))
        except FileExistsError:pass
        self.secret=key.read_bytes()
        if len(self.secret)!=32:raise ValueError('Invalid authentication key')
        version=hmac.new(self.secret,password.encode(),hashlib.sha256).hexdigest()
        with self.db() as con:
            con.executescript('''
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,digest TEXT UNIQUE NOT NULL,created REAL NOT NULL,seen REAL NOT NULL,expires REAL NOT NULL,ip TEXT NOT NULL,device TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS limits(bucket TEXT PRIMARY KEY,started REAL NOT NULL,count INTEGER NOT NULL,locked REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,at REAL NOT NULL,kind TEXT NOT NULL,ip TEXT NOT NULL,device TEXT NOT NULL);
            ''')
            con.execute('BEGIN IMMEDIATE')
            row=con.execute("SELECT value FROM meta WHERE key='credential'").fetchone()
            if row and not hmac.compare_digest(row['value'],version):
                con.execute('DELETE FROM sessions');self.event(con,'credentials_changed','','',time.time())
            con.execute("INSERT OR REPLACE INTO meta VALUES('credential',?)",(version,))
        os.chmod(self.path,0o600)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path,timeout=5)) as con:
            con.row_factory=sqlite3.Row
            with con:yield con

    def digest(self,token):
        return hmac.new(self.secret,token.encode(),hashlib.sha256).hexdigest()

    def event(self,con,kind,ip,device,now):
        device=''.join(c for c in device[:250] if ord(c)>=32)
        con.execute('INSERT INTO events(at,kind,ip,device) VALUES(?,?,?,?)',(now,kind,ip[:64],device))
        con.execute('DELETE FROM events WHERE at<? OR id NOT IN (SELECT id FROM events ORDER BY id DESC LIMIT 5000)',(now-30*86400,))

    def attempt(self,correct,ip,device):
        now=time.time();group=bucket(ip)
        with self.db() as con:
            con.execute('BEGIN IMMEDIATE')
            con.execute('DELETE FROM limits WHERE locked<? AND started<?',(now,now-86400))
            limit=con.execute('SELECT * FROM limits WHERE bucket=?',(group,)).fetchone()
            if limit and limit['locked']>now:
                self.event(con,'login_locked',ip,device,now)
                return {'locked':True,'retry_after':max(1,int(limit['locked']-now)+1)}
            if not correct:
                count=limit['count']+1 if limit and now-limit['started']<600 else 1
                started=limit['started'] if limit and now-limit['started']<600 else now
                locked=now+900 if count>=5 else 0
                con.execute('INSERT OR REPLACE INTO limits VALUES(?,?,?,?)',(group,started,count,locked))
                self.event(con,'login_failure',ip,device,now)
                return {'locked':bool(locked),'retry_after':900 if locked else 0,'remaining':max(0,5-count)}
            con.execute('DELETE FROM limits WHERE bucket=?',(group,))
            con.execute('DELETE FROM sessions WHERE expires<=?',(now,))
            con.execute('DELETE FROM sessions WHERE id NOT IN (SELECT id FROM sessions ORDER BY created DESC LIMIT 99)')
            token=secrets.token_hex(24)
            con.execute('INSERT INTO sessions VALUES(?,?,?,?,?,?,?)',(secrets.token_hex(16),self.digest(token),now,now,now+LIFETIME,ip[:64],device[:250]))
            self.event(con,'login_success',ip,device,now)
            return {'token':token}

    def authenticate(self,token):
        if not isinstance(token,str) or not 1<=len(token)<=128:return None
        now=time.time()
        with self.db() as con:
            row=con.execute('SELECT * FROM sessions WHERE digest=? AND expires>?',(self.digest(token),now)).fetchone()
            if row and row['seen']<=now-300:
                con.execute('UPDATE sessions SET seen=? WHERE id=?',(now,row['id']))
            return dict(row,user='arda') if row else None

    def view(self,token):
        current=self.authenticate(token)
        if not current:raise PermissionError('Oturum sona erdi.')
        with self.db() as con:
            rows=con.execute('SELECT id,created,seen,expires,ip,device FROM sessions WHERE expires>? ORDER BY created DESC',(time.time(),)).fetchall()
            events=con.execute('SELECT at,kind,ip,device FROM events ORDER BY id DESC LIMIT 30').fetchall()
        return {'items':[dict(r,current=r['id']==current['id']) for r in rows],'events':[dict(r) for r in events]}

    def revoke(self,token,mode,ident=None):
        if mode not in ('one','others','all'):raise ValueError('Geçersiz işlem.')
        now=time.time()
        with self.db() as con:
            con.execute('BEGIN IMMEDIATE')
            current=con.execute('SELECT * FROM sessions WHERE digest=? AND expires>?',(self.digest(token),now)).fetchone()
            if not current:raise PermissionError('Oturum sona erdi.')
            if mode=='one':
                if not isinstance(ident,str) or len(ident)!=32:raise ValueError('Geçersiz oturum.')
                con.execute('DELETE FROM sessions WHERE id=?',(ident,))
            elif mode=='others':con.execute('DELETE FROM sessions WHERE id<>?',(current['id'],))
            else:con.execute('DELETE FROM sessions')
            self.event(con,'sessions_revoked',current['ip'],current['device'],now)
        return {'ok':True,'signed_out':mode=='all' or mode=='one' and ident==current['id']}

    def logout(self,token):
        if token and len(token)<=128:
            with self.db() as con:
                row=con.execute('SELECT * FROM sessions WHERE digest=?',(self.digest(token),)).fetchone()
                if row:
                    con.execute('DELETE FROM sessions WHERE id=?',(row['id'],))
                    self.event(con,'logout',row['ip'],row['device'],time.time())
