#!/usr/bin/python3
"""Read-only /durum bot, limited to the configured private chat AND owner."""
import argparse
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from ops_alerts import atomic,load,status_text

ENV=Path(os.environ.get('TELEGRAM_ENV','/etc/jellypanel/telegram-alerts.env'))
BOT_STATE=Path(os.environ.get('AKIS_BOT_STATE','/var/lib/akis-telegram/state.json'))
PATHS=[('Sunucu kontrolleri','/var/lib/jellypanel-monitor/alerts-v2.json'),
       ('Linkten kontrolleri','/var/lib/akis-ops/alerts-v2.json')]


def config():
    values={}
    for raw in ENV.read_text().splitlines():
        if '=' in raw and not raw.lstrip().startswith('#'):
            key,value=raw.split('=',1);values[key.strip()]=value.strip().strip('"\'')
    token=values.get('TELEGRAM_BOT_TOKEN','')
    chat=int(values.get('TELEGRAM_CHAT_ID','1412120896'))
    owner=int(values.get('TELEGRAM_OWNER_ID',str(chat)))
    if not re.fullmatch(r'\d+:[A-Za-z0-9_-]+',token) or chat<=0 or owner<=0:
        raise RuntimeError('Özel sohbet için Telegram yapılandırması geçersiz')
    return token,chat,owner


class Telegram:
    def __init__(self,token):self.token=token

    def call(self,method,payload=None,timeout=20):
        request=urllib.request.Request('https://api.telegram.org/bot'+self.token+'/'+method,
            data=json.dumps(payload or {}).encode(),headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(request,timeout=timeout) as response:result=json.load(response)
        except urllib.error.HTTPError as error:
            raise RuntimeError('Telegram HTTP '+str(error.code)) from None
        except Exception as error:
            raise RuntimeError('Telegram bağlantı hatası: '+type(error).__name__) from None
        if not result.get('ok'):raise RuntimeError('Telegram isteği kabul edilmedi')
        return result['result']

    def send(self,chat,text):
        self.call('sendMessage',{'chat_id':chat,'text':text[:3900],'disable_web_page_preview':True,
            'reply_markup':{'inline_keyboard':[[{'text':'Dashboard’u aç','url':'https://dashboard.ardakaratas.com.tr/'}]]}})
        return True


def metrics():
    try:
        mem=dict((k,int(v.split()[0])) for k,v in (line.split(':',1) for line in Path('/proc/meminfo').read_text().splitlines()))
        ram=f'RAM: {(mem["MemTotal"]-mem["MemAvailable"])/1024**2:.1f} / {mem["MemTotal"]/1024**2:.1f} GiB'
        loadavg=Path('/proc/loadavg').read_text().split()[0]
        uptime=float(Path('/proc/uptime').read_text().split()[0])/3600
        return f'{ram}\nYük ortalaması (1 dk): {loadavg}\nÇalışma süresi: {uptime:.1f} saat'
    except (OSError,ValueError,KeyError):return 'Kaynak ölçümü alınamadı'


def handle(update,chat,owner,send,render,now=None,bot_name=None):
    now=time.time() if now is None else now
    message=update.get('message') or {}
    if message.get('chat',{}).get('id')!=chat or message.get('chat',{}).get('type')!='private':return False
    if message.get('from',{}).get('id')!=owner or message.get('from',{}).get('is_bot'):return False
    age=now-message.get('date',0)
    if age>180 or age< -30:return False
    command=(message.get('text') or '').split()
    if not command:return False
    name,_,target=command[0].partition('@')
    if target and (not bot_name or target.lower()!=bot_name.lower()):return False
    if name=='/durum':send(chat,render());return True
    if name in ('/start','/help'):
        send(chat,'Sunucu ve Linkten kontrollerini görmek için /durum yaz. Bu bot yalnızca yetkili özel sohbetten bilgi verir.');return True
    return False


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--preflight',action='store_true')
    parser.add_argument('--send-status',action='store_true');args=parser.parse_args()
    token,chat,owner=config();api=Telegram(token)
    me=api.call('getMe');webhook=api.call('getWebhookInfo')
    if webhook.get('url'):raise RuntimeError('Bot webhook kullanıyor; mevcut bağlantı değiştirilmedi')
    if args.preflight:
        print(json.dumps({'bot':me['username'],'webhook':False,'private_chat_configured':True}));return
    render=lambda:status_text(PATHS,metrics())
    if args.send_status:api.send(chat,render());print('Telegram durum raporu teslim edildi');return
    import fcntl
    BOT_STATE.parent.mkdir(parents=True,exist_ok=True)
    with (BOT_STATE.parent/'lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        state=load(BOT_STATE);offset=state.get('offset',0);last_reply=0
        commands=api.call('getMyCommands',{'scope':{'type':'chat','chat_id':chat}})
        commands=[c for c in commands if c.get('command')!='durum']
        api.call('setMyCommands',{'scope':{'type':'chat','chat_id':chat},
            'commands':[{'command':'durum','description':'Sunucu ve Linkten durumunu göster'},*commands][:100]})
        print('READY: private /durum polling',flush=True)
        while True:
            try:
                updates=api.call('getUpdates',{'offset':offset,'timeout':25,'allowed_updates':['message']},timeout=35)
                state['last_poll_ok']=time.time();atomic(BOT_STATE,state)
                for item in updates:
                    if time.time()-last_reply>=5:
                        if handle(item,chat,owner,api.send,render,bot_name=me['username']):last_reply=time.time()
                    offset=item['update_id']+1
                    state.update(offset=offset);atomic(BOT_STATE,state)
            except RuntimeError as error:
                print(str(error),flush=True)
                # Never compete with another poller, or remove its webhook.
                if '409' in str(error):raise SystemExit(78)
                time.sleep(10)


if __name__=='__main__':main()
