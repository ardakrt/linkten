"""Conservative provider-error classification; never expose raw provider text."""
import json

class DownloadError(ValueError):
    retryable=False
    def __init__(self,message,code='unknown'):
        super().__init__(message);self.code=code

class TransientError(DownloadError):
    retryable=True
    def __init__(self,message,code='network'):
        super().__init__(message,code)

def classify_download_error(details):
    for line in details.splitlines():
        if line.startswith('AKIS_ERROR '):
            try:
                code=json.loads(line[11:])['code']
                if code in MESSAGES:return make_error(code)
            except (ValueError,KeyError,TypeError):pass
    text=details.lower()
    rules=[
        ('private',('private video','video is private','private account','private tweet','private post','only available for registered users who follow','account is private','protected tweet','protected account')),
        ('removed',('has been removed','was removed','has been deleted','was deleted','tweet has been deleted','video has been deleted','does not exist')),
        ('region',('not available in your country','not available in your region','geo-restricted','georestricted','status code 10231','cross_border_violation')),
        ('rate_limit',('http error 429','status code 429','too many requests','ratelimiterror','rate limit exceeded')),
        ('network',('timed out','timeout','connection reset','connection aborted','remote end closed','temporary failure','network is unreachable','connectionerror','nameresolutionerror','connection refused','unable to resolve')),
        ('platform_temporary',('http error 500','http error 502','http error 503','http error 504','status code 503','service unavailable','bad gateway')),
        ('platform_blocked',("not a bot",'captcha','cloudflare','http error 403','status code 403','access denied','forbidden','your ip address is blocked','blocked from accessing','status code 10204')),
        ('login_required',('loginrequired','authenticationerror','authorizationerror','sign in','log in','login required','login is required','requires authentication','cookies are required','age-restricted','confirm your age')),
        ('unsupported',('unsupported url','no suitable extractor')),
        ('unavailable',('http error 404','notfounderror','not found','video unavailable','content is not available','video not available')),
        ('no_media',('no video could be found','no video formats found','no downloadable media','no photos found')),
    ]
    for code,phrases in rules:
        if any(phrase in text for phrase in phrases):return make_error(code)
    return make_error('unknown')

MESSAGES={
    'private':('Bu gönderi özel veya yalnızca onaylı takipçilere açık. Herkese açık bir gönderi paylaş.',False),
    'removed':('Platform, gönderinin kaldırıldığını veya artık mevcut olmadığını bildiriyor. Bağlantıyı kaynak uygulamada kontrol et.',False),
    'region':('Bu içerik sunucunun bulunduğu bölgede kullanılamıyor.',False),
    'rate_limit':('Platform çok fazla istek nedeniyle erişimi geçici olarak sınırladı. Otomatik denemeler sonuç vermedi; biraz sonra tekrar dene.',True),
    'network':('Platformla bağlantı kurulamadı veya bağlantı kesildi. Otomatik denemeler sonuç vermedi; biraz sonra tekrar dene.',True),
    'platform_temporary':('Platform geçici bir sunucu hatası veriyor. Otomatik denemeler sonuç vermedi; biraz sonra tekrar dene.',True),
    'platform_blocked':('Platform sunucudan gelen isteği engelledi veya doğrulama istiyor. Bu engel otomatik olarak giderilemedi.',False),
    'login_required':('Bu içerik için platformda oturum açılması gerekiyor. Linkten şu anda bu gönderiye erişemiyor.',False),
    'unsupported':('Bu bağlantı türü henüz desteklenmiyor. Gönderinin kendi paylaşım bağlantısını kullan.',False),
    'unavailable':('Platform bu gönderiye erişim vermiyor. İçerik kaldırılmış, özel veya geçici olarak erişilemez olabilir; bağlantıyı kaynak uygulamada kontrol et.',False),
    'no_media':('Bu gönderide indirilebilir fotoğraf veya video bulunamadı.',False),
    'unknown':('İçerik alınamadı; platform kesin bir neden bildirmedi. Bağlantıyı kaynak uygulamada kontrol et.',False),
}

def make_error(code):
    message,retry=MESSAGES[code]
    return (TransientError if retry else DownloadError)(message,code)
