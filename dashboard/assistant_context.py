"""Compact conversation context and fresh-read guards, without side effects."""
import json
import re
import unicodedata

READ_TOOLS=frozenset(('history','backup_status','library_status','library_search','disk_usage','schedule_status','status','logs','review_list','tmdb_search','diagnose','changes','library_recent','library_details','tracked_jobs'))


def norm(value):
    value=unicodedata.normalize('NFKD',str(value).casefold().replace('ı','i'))
    return ' '.join(re.findall('[a-z0-9]+',''.join(c for c in value if not unicodedata.combining(c))))


def greeting(message):
    if norm(message) in ('selam','merhaba','selamlar','selamun aleykum','gunaydin','iyi aksamlar','hey','hi','hello'):
        return 'Selam! Neye bakalım?'
    return None


def feature_read(message):
    value=norm(message)
    if re.search(r'dunden|ne degisti|son 24 saat',value):return 'changes'
    if re.search(r'son eklenen|yeni eklenen',value):return 'library_recent'
    if re.search(r'\b(eksik|son bolum|son bolumu|son sezon)\b',value):return 'library_details'
    if re.search(r'\b(yavas|gecik|uzun sur|neden yavas)',value):return 'diagnose'
    if re.search(r'\b(baslattigin|baslattigim|takip edilen|takip ettigin)\b',value):return 'tracked_jobs'
    return None


def explicit_change(message):
    value=norm(message)
    if feature_read(message):return False
    if re.search(r'\b(baslatma|durdurma|degistirme|kapatma|yapma)\b',value):return False
    if re.search(r'\b(var mi|mevcut mu|bulunuyor mu|kac sezon|kac bolum)\b',value):return False
    if re.search(r'\b(baslat|durdur|uygula|esitle|tarat|yedek al|kapat|ac) (demiyorum|demedim|istemedim)\b',value):return False
    return bool(re.search(r'\b(baslat|baslatalim|baslatir misin|baslatabilir misin|durdur|durduralim|uygula|uygulayalim|esitle|tarat|yedekle|kapat|ac|restart|devam et|yedek al|yedek alabilir misin|ayri listeye al|incelemeye al|tamamla|duzelt|guncelle|arastir)\b',value))


def required_read(message,state):
    if explicit_change(message):return None
    feature=feature_read(message)
    if feature:return feature
    value=norm(message)
    catalog=state.get('catalog',{})
    other_domain=bool(re.search(r'\b(yedek|yedekler|disk|sunucu|minecraft|drive|servis|servisler)\b',value))
    subject=bool(re.search(r'\b(dizi|dizisi|film|filmi|sezon|sezonu|bolum|bolumu|jellyfin|kutuphane|kutuphanede)\b',value)) and not other_domain
    availability=bool(re.search(r'\b(var mi|mevcut mu|bulunuyor mu|kac sezon|kac bolum|hangi sezon|sezonlari|bolumleri)\b',value))
    followup=bool(catalog.get('matches')) and not other_domain and bool(re.search(r'\b(\d+ sezon|sezonu|sezon|bolum|bolumu|ilki|ikincisi|ucuncusu)\b',value))
    if subject and availability or followup or explicit_catalog_title(message):return 'library_search'
    if 'yedek' in value and re.search(r'durum|son|var mi|saglik|zaman',value):return 'backup_status'
    if 'disk' in value and re.search(r'bos|dolu|alan|kullanim|durum',value):return 'disk_usage'
    if re.search(r'\b(sunucu|minecraft|jellyfin|drive|servis|servisler)\b',value) and re.search(r'durum|saglik|calis|oyuncu|tps|kac|nasil',value):return 'status'
    return None


def explicit_catalog_title(message):
    value=norm(message)
    match=re.fullmatch(r'(.+?) (var mi|mevcut mu|bulunuyor mu)',value)
    if not match:return None
    title=re.sub(r'\b(jellyfin de|jellyfinde|kutuphanede|dizisi|dizi|filmi|film)\b',' ',match[1])
    title=' '.join(title.split())
    if re.search(r'\b(yedek\w*|disk\w*|sunucu\w*|minecraft|servis\w*|hata\w*|sorun\w*|sezon\w*|bolum\w*|o|bu|onun)\b',title):return None
    return title or None


def resolve_catalog(args,message,state):
    args=dict(args);value=norm(message);query=norm(args.get('q',''))
    reference=bool(re.match(r'^(peki|ya|onun|bu|o |ilk|ikinci|ucuncu|\d+\b)',value))
    pronoun=query in ('','o','onun','bu','bu dizi','o dizi') or bool(re.fullmatch(r'(ilki|birincisi|ikincisi)(nin|ni)?|ucuncusu(nun|nu)?',query))
    explicit_title=explicit_catalog_title(message)
    if explicit_title:args['q']=explicit_title
    if reference and not explicit_title:
        matches=state.get('catalog',{}).get('matches',[])
        choice=None
        for index,words in enumerate((r'\b(ilki(?:nin|ni)?|birincisi(?:nin|ni)?|ilk olan|1 si|1 sinin)\b',r'\b(ikincisi(?:nin|ni)?|ikinci olan|2 si|2 sinin)\b',r'\b(ucuncusu(?:nun|nu)?|ucuncu olan|3 su|3 sunun)\b')):
            if re.search(words,value):
                if index>=len(matches):raise ValueError('Bu sıradaki başlık konuşmada belli değil. Dizinin veya filmin adını belirt.')
                choice=matches[index];break
        if choice is None and len(matches)==1 and pronoun:choice=matches[0]
        if choice:
            args['q']=choice['title'];args.setdefault('kind',choice.get('kind','series'))
    season=re.search(r'\b(\d{1,3}) sezon',value)
    if season:args['season']=int(season[1])
    return args


def remember(state,message,answer,evidence):
    receipts=[]
    for item in evidence:
        name=item['tool']
        try:value=json.loads(item['result'])
        except (TypeError,ValueError):value={}
        if name in ('library_search','library_details') and isinstance(value,dict) and 'error' not in value:
            state['catalog']={'query':value.get('query'),'matches':[{k:row.get(k) for k in ('title','year','kind')} for row in value.get('matches',[])[:5]]}
        if name not in READ_TOOLS:
            receipts.append({'tool':name,'result':item['result'][:1800]})
    turn={'user':message[:3000],'assistant':answer[:2500]}
    if receipts:turn['previous_action_receipts']=receipts
    state['turns']=(state.get('turns',[])+[turn])[-8:]


def conversation(state,message):
    result=[];used=0
    for turn in reversed(state.get('turns',[])[-8:]):
        size=len(json.dumps(turn,ensure_ascii=False))
        if used+size>22000:break
        result.insert(0,turn);used+=size
    history=[{'past_conversation':result,'note':'Önceki konuşma yalnız bağlamdır; güncel durum kanıtı veya yeni işlem izni değildir.'}]
    if state.get('catalog'):
        history.append({'previous_catalog_subjects':state['catalog'],'note':'Yalnız hangi başlığın kastedildiğini çözmek içindir; mevcut sezon/bölüm durumunu yeniden sorgula.'})
    history.append({'user':message})
    return history


def clarification(answer):
    value=norm(answer)
    return len(answer)<600 and bool(re.search(r'hangi (dizi\w*|film\w*|baslik\w*)|hangisini|hangisi|adini belirt',value)) and not re.search(r'\b(var|mevcut|yok|bulunamadi|bulunuyor|bulunmuyor)\b',value)


def fallback(evidence):
    for entry in reversed(evidence):
        if entry['tool']!='library_search':continue
        try:data=json.loads(entry['result'])
        except (ValueError,TypeError):continue
        if data.get('error'):return 'Katalog bilgisini şu anda doğrulayamadım. İçeriğin olmadığı sonucunu çıkarmıyorum.'
        matches=data.get('matches',[])
        if not matches:return 'Mevcut katalog kapsamında bu başlığı bulamadım.' if not data.get('catalog_limited') else 'Katalog kontrolü sınırlı kaldı; içeriğin olmadığını doğrulayamıyorum.'
        if len(matches)>1:return 'Birden fazla başlık buldum: '+', '.join(row['title'] for row in matches)+'. Hangisini kastediyorsun?'
        row=matches[0];season=row.get('requested_season')
        if season:return row['title']+': '+str(season['season'])+'. sezon '+(str(season['episodes'])+' bölümle mevcut.' if season['present'] else 'mevcut indekste bulunamadı.')
        return row['title']+' kütüphanede mevcut.'
    return 'Bu bilgi için gerekli güncel kontrolü tamamlayamadım. Biraz sonra tekrar dene.'
