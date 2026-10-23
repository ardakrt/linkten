"""Lightweight systemd-triggered research dispatch, never a resident AI loop."""
import datetime as dt, fcntl, subprocess, time
import ai_tmdb as ai
import ai_provider as provider

def tick():
    with (ai.ROOT/'tmdb-ai-dispatch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        s=ai.load()
        if not s.get('automatic'):return 'Otomatik araştırma kapalı.'
        if s.get('stop'):return 'Kullanıcı durdurdu; Devam et bekleniyor.'
        active=subprocess.run(['systemctl','is-active','tmdb-ai.service'],capture_output=True,text=True,timeout=4).stdout.strip()
        if active in ('active','activating','deactivating'):return 'Mevcut araştırma çalışıyor.'
        try:ai.apply_saved_strong()
        except ValueError:return 'Kaydedilmiş eşleşmelerin TMDB doğrulaması bekliyor.'
        if s.get('input_tokens',0)>1_000_000 or s.get('output_tokens',0)>500_000:return 'Yerel token sınırı nedeniyle otomatik araştırma bekliyor.'
        now=time.time()
        rows=provider.pool_status()['entries']
        if not any(r['configured'] and r['cooldown_until']<=now and r['research_cooldown_until']<=now for r in rows):return 'AI bağlantılarının kota/bekleme süresi dolunca devam edecek.'
        mode='resume' if s.get('queue') else 'automatic'
        try:return ai.start_locked({'mode':mode,'auto_apply':s.get('auto_apply') is True})['message']
        except ValueError as error:return str(error)

if __name__=='__main__':
    message=tick()
    ai.change(lambda s:s.update(auto_note=message,auto_last_check=dt.datetime.now(dt.timezone.utc).isoformat()))
    print(message,flush=True)
