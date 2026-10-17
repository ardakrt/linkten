# Akış

Oracle Linux ARM64 üzerinde çalışan, Türkçe ve koyu renkli kişisel video paneli.

## Kullanım

Canlı adres: https://video.ardakaratas.com.tr/ (otomatik `/indir/` yönlendirmesi). Cloudflare'daki `video` A kaydı `92.5.165.10` adresine **DNS only** olarak gider; video dosyaları doğrudan sunucudan aktarılır. HTTP istekleri HTTPS'e yönlendirilir. Let's Encrypt sertifikası 12 Ocak 2027'ye kadar geçerlidir; `certbot-renew.timer` ve mevcut Nginx deploy hook'ları otomatik yenilemeyi sağlar. Nginx yapılandırması `deploy/video-domain.conf`, sunucudaki karşılığı `/etc/nginx/conf.d/video-domain.conf` dosyasıdır. HTTPS oturum çerezi `Secure` olarak gönderilir; eski IP adresi de HTTPS alan adına yönlendirilir.

Panel `/indir/` yolundadır. Onaylı e-posta adresin ve şifrenle giriş yap, video bağlantısını yapıştır ve bulunan kalitelerden birini seç. Seçime tıklandığında hazırlama hemen başlar; seçimden önce indirme başlamaz. Hazır dosyayı MP4 olarak indir. 30 dakika ve 500 MB sınırları devam eder.

Akış logosu ve SVG favicon `static/akis.svg` dosyasındadır. Çıkış düğmesinin yanındaki **İndirme geçmişi**, bu özellik eklendikten sonra indirilmeye başlanan dosyaları hesaba özel listeler. Kayıtlar SQLite `download_history` tablosunda kalıcıdır; aralık istekleri aynı işi çoğaltmaz. Dosya mevcutsa tekrar indirilebilir; süresi dolduğunda bağlantıdan yeniden hazırlanabilir. Geçmiş 50 kayıtlık sayfalarla gösterilir ve üyelik silinince ilgili geçmiş de silinir.

YouTube, X, TikTok ve Instagram için yt-dlp kullanılır. Platform desteği her bağlantının çalışacağını garanti etmez. YouTube doğrudan sunucu IP'sinden bot doğrulaması istedi. ProxyScrape örneklemindeki bir proxy üzerinden kısa bir YouTube videosu çerez olmadan indirildi. X, TikTok ve Instagram örnekleri de gerçek dosya indirmesiyle doğrulandı.

## YouTube proxy

`/etc/video-downloader.env` içinde isteğe bağlı `YOUTUBE_PROXY` yalnızca YouTube isteklerine uygulanır. Değişiklik sonrası sadece `video-downloader` servisi yeniden başlatılır. Değeri kaldırmak doğrudan bağlantıya döndürür. Ücretsiz proxy otomatik yenilenmez; erişim veya hız sorunlarında yeniden test edilmelidir. Test kayıtları sunucuda `/home/opc/proxyscrape-probe/` içindedir. TLS sertifika doğrulaması açık tutulur.

### WARP yerel proxy (14 Ekim 2026)

Aktif YouTube çıkışı `YOUTUBE_PROXY=socks5://127.0.0.1:40000` olarak ayarlandı. Resmî ARM64 `cloudflare-warp` paketi, `warp-svc` altında MASQUE ve `proxy` modunda çalışır. Genel sunucu rotası ve DNS değiştirilmez; diğer platformların istekleri doğrudan çıkar. Dinleme adresi yalnızca `127.0.0.1:40000` olur. Kullanıcının sağladığı lisansla WARP+ Unlimited etkinleştirildi; hesap türü `Unlimited`, proxy trace sonucu `warp=plus` olarak doğrulandı. Lisans değeri kaynak dosyalarına kaydedilmez.

Panel üzerinden `jNQXAC9IVRw` videosu 533.915 bayt MP4 olarak indirilip HTTP 200 ile alındı. `warp-svc` yeniden başlatıldıktan sonra proxy bağlantısı ayrıca kontrol edilir. Bu test tüm videoların veya gelecekteki erişimin garantisi değildir.

Kontrol: `warp-cli --accept-tos status` ve `curl --proxy socks5h://127.0.0.1:40000 https://www.cloudflare.com/cdn-cgi/trace` (`warp=on`). Proxy verilmeden IPv4 trace sonucu `92.5.165.10` ve `warp=off` olmalıdır. Geri alma için `/etc/video-downloader.env.pre-warp` dosyasını geri yükleyip yalnızca `video-downloader` servisini yeniden başlat; ardından `warp-cli --accept-tos disconnect` ve `systemctl disable --now warp-svc` kullan. Önceki ücretsiz proxy artık çalışmayabilir. Deneme kayıtları: `/home/opc/warp-youtube-test/`.

## YouTube oturumu

YouTube için isteğe bağlı Netscape biçimindeki çerez dosyası `/var/lib/video-downloader/youtube-cookies.txt` konumundan okunur. Farklı yol için `YOUTUBE_COOKIES_FILE` kullanılabilir. Dosya yalnızca YouTube isteklerine eklenir; X, TikTok ve Instagram isteklerine gönderilmez. Sunucuda `videodl:videodl`, izin `600` olmalıdır. Dosya eklemek veya yenilemek için servis yeniden başlatmak gerekmez.

Bu dosya hesap oturumu içerir. Sohbette paylaşılmamalı veya HTTP panelinden yüklenmemeli; sadece kullanıcının açık izniyle SSH üzerinden aktarılmalıdır. Ana hesap yerine ayrı bir hesap tercih edilir. Çerez eklenmesi indirmeyi garanti etmez; gerçek bağlantıda test gerekir. Resmi rehber: https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies

## İşletim

### Nginx ile dosya aktarımı

`NGINX_ACCEL=1` olduğunda Flask oturum ve dosya sahipliğini kontrol edip `X-Accel-Redirect` döndürür. Nginx yalnızca `internal` olarak tanımlı `/_video_files/<32 hex iş kimliği>/video.mp4` yolundan tamamlanan dosyayı `sendfile` ile gönderir; istemcinin bu yola doğrudan isteği 404 alır. Range istekleri Nginx tarafından işlenir. Geliştirmede değişken kapalıysa Flask aktarımı kullanılır.

Sunucuda veri köküne `setfacl -m u:nginx:--x /var/lib/video-downloader` uygulanır. Uygulama tamamlanan iş klasörüne yalnızca geçiş, `video.mp4` dosyasına yalnızca okuma ACL izni verir; çerez ve işlem kayıtlarına okuma izni eklemez. `setfacl` kurulu olmalıdır. SELinux için kalıcı `httpd_sys_content_t` dosya bağlamı `/var/lib/video-downloader(/.*)?` üzerinde tanımlanıp `restorecon -R /var/lib/video-downloader` uygulanır. Servisin CPU sınırı korunur.

Canlı doğrulama: dosya GET 200 / 533.915 bayt, Range 206 / 1.024 bayt; doğrudan iç yol 404, oturumsuz istek 401, başka oturum sahibinin dosyası 404. Bu kontroller aktarım mekanizmasını doğrular; kullanıcı bağlantısındaki hız artışı ayrıca büyük dosyayla ölçülmelidir. Dağıtım öncesi uygulama, Nginx ayarı ve ortam dosyası `.pre-accel` uzantısıyla yedeklendi. Geri almak için bu dosyaları geri yükle, `nginx -t` ardından Nginx reload ve yalnızca `video-downloader` restart uygula.

- Uygulama: `/opt/video-downloader`
- Geçici dosyalar: `/var/lib/video-downloader`
- Gizli ayarlar: `/etc/video-downloader.env` (root, 600)
- Servis: `video-downloader.service`
- Backend: `127.0.0.1:8188`; Nginx `/indir/` yolunu iletir.
- Tek Gunicorn worker gereklidir; iş sırası ve durumlar bellektedir. Servis yeniden başlayınca mevcut işlemler kaybolur. Eski dosyalar temizlenir.
- En fazla 30 dakika, 500 MB; varsayılan 16 MiB/sn indirme (`DOWNLOAD_RATE` ile ayarlanabilir); tek işlem sırası; CPU kotası %100 (bir çekirdek) ve bellek sınırı 768 MB.
- Hazır dosyalar son dosya isteğinden bir saat sonra, en fazla bir dakikalık temizlik gecikmesiyle silinir. Diskte 3 GB altında boş alan varsa yeni işlem başlamaz.
- IP adresi HTTPS alan adına yönlendirilir; üyelik oturum çerezi her zaman Secure ve HttpOnly olarak gönderilir.
- Eski ortak panel şifresi (artık giriş için kullanılmaz) yerel `.env` içindedir; Git'e dahil edilmez. Sunucuda şifrenin yalnızca SHA-256 özeti tutulur.

## Kontrol

`deploy/smoke.ps1` gerçek bağlantılarda inceleme, hazırlama ve dosya indirme akışını test eder. Yerel `.env` gerektirir. `deploy/install.sh` ilk kurulum içindir; mevcut uygulamanın üzerine çalışmaz. Güncellemelerde yalnızca bu uygulamanın dosyaları ve servisi değiştirilir.

## Hazırlama performansı (15 Ekim 2026)

- Bilgiler bir kez çıkarılır; işe özel, 600 izinli `source.info.json` indirmede `--load-info-json` ile kullanılır. Bu dosya HTTP üzerinden sunulmaz. Beş dakikadan eski bilgi yeniden çıkarılır; önbellekteki medya URL'si 403/404/410 döndürürse bir kez tazelenir.
- `/api/inspect` isteğine `quality: "best"` veya sayısal kalite eklenirse indirme aynı işçi içinde otomatik devam eder. Eski iki aşamalı API de desteklenir. Kalite kontrolü ve dosya boyutu/süre sınırları korunur.
- DASH/HLS için dört eşzamanlı parça; varsayılan 16 MiB/sn hız sınırı. Tek işçi, Nice=15, 768 MB bellek sınırı korunur; CPU bütçesi bir çekirdekle sınırlıdır. Nginx dosya aktarımını yapmaya devam eder.
- İlk karşılaştırmada aynı kısa örnekler: YouTube 8.586 → 4.387 ms, Instagram 12.211 → 4.995 ms. Dosyalar HTTP 200 ile alındı. Bunlar tekil örnek ölçümlerdir; uzun videolar, anlık ağ ve platform yanıtları farklı süreler verebilir.
- Tekrar ölçmek için `deploy/benchmark.ps1 -Auto`; geriye uyumlu akış için parametresiz çalıştır. `tests/test_pipeline.py` otomatik kaliteyi, tek çıkarımı ve süresi dolan bağlantının bir kez yenilenmesini sınar (Flask kurulu Python ortamında proje kökünden).
- Canlı servisin CPU ayarı `/etc/systemd/system/video-downloader.service.d/performance.conf` içindedir. Uygulama ve JS/HTML yedekleri `.pre-perf` uzantılıdır.
## Bellekte indirici ve hazır dosya önbelleği (15 Ekim 2026)

- `YTDLP_WORKER_PYTHON=/opt/video-downloader/yt-runtime/bin/python` ile ayrı Python 3.11 ortamındaki, aynı sürüm yt-dlp bellekte tutulur. Her komut yeni YoutubeDL bağlamı kullanır; YouTube proxy'si diğer platformlara taşınmaz. İşçi, panelin özel stdin/stdout borularıyla haberleşir; ağ portu açılmaz. 24 komut sonunda kontrollü yenilenir; süre/boyut aşımında süreç grubu sonlandırılır. Değişken kaldırılırsa önceki bağımsız çalıştırılabilir dosyaya dönülür. Flask'ın Python ortamı değiştirilmedi.
- Aynı oturum + video + istenen kalite için tamamlanmış dosya yeniden kullanılır. YouTube watch/shorts/youtu.be bağlantıları video kimliğiyle eşlenir; izleme parametreleri yeni indirme oluşturmaz. Başka oturum, farklı kalite, silinmiş dosya veya bir saatlik süresi dolmuş kayıt önbelleğe isabet etmez. Aynı devam eden isteğin tekrarı mevcut iş kimliğini döndürür. İşler bellektedir; servis yeniden başlatılırsa bu önbellek sıfırlanır.
- Sürüm parametreli JS/CSS dosyaları tarayıcıda bir gün saklanır; HTML, API ve özel video yanıtları `no-store` kalır. Arayüz dosyası değiştirildiğinde HTML'deki sürüm parametresi artırılmalıdır.
- Canlı kısa örnekler: YouTube 4.387 → 2.194 ms, Instagram 4.995 → 2.180 ms. Aynı YouTube videosunun youtu.be biçimiyle tekrar isteği 62 ms'de aynı iş kimliğini döndürdü (`cached=true`); dosya Range 206 ile alındı. Dört platformdan gerçek dosya indirmesi başarılı. Bunlar tekil örnek ölçümleridir; hız garantisi değildir.
- Dokuz pipeline/cache testi ve bir kalıcı işçi testi geçti; işçi testi hatadan sonra devam etmeyi ve 24 komutta yenilenmeyi kapsar. `tests/test_extractor_worker.py` çıkarıcı Python ortamında proje kökünden çalıştırılır.
- Ek araştırma: yt-dlp'nin resmî Python kullanım yolu kullanıldı; ayrı süreçte tutularak panelin zaman aşımı ve bellek kısıtları korundu. Resmî belgelerdeki unpackaged ikili ve lazy extractor seçenekleri de incelendi. Daha yüksek eşzamanlılık ve harici indirme aracı için bu sunucuda ölçülmüş ek fayda yok; tek iş sırası ve dört parça ayarı korundu. En yüksek kaliteyi düşürerek hız kazanılmadı.
- Kaynaklar: https://github.com/yt-dlp/yt-dlp#embedding-yt-dlp ve https://github.com/yt-dlp/yt-dlp#compile .
- Geri alma: `app.py.pre-warm-cache` ve `/etc/video-downloader.env.pre-warm-cache` dosyalarını geri yükleyip sadece video-downloader servisini yeniden başlat. Yeni çıkarıcı ortamı kullanılmadan diskte kalabilir.


## E-posta üyelikleri ve yönetici onayı (15 Ekim 2026)

- Video paneli `/indir/api/register` ile kayıt alır; yeni hesaplar onaysız ve erişimsizdir. E-posta ve 10–128 karakter şifre gerekir. E-posta gönderimi/doğrulaması veya şifre sıfırlama e-postası eklenmedi.
- Yönetim: https://dashboard.ardakaratas.com.tr/dashboard/video-members . Dashboard'un mevcut yönetici oturumu kullanılır; menüde “Video üyeliklerini yönet”, mobilde “Diğer → Video üyelikleri” bağlantısı vardır. Üye listeleme, e-posta arama, durum filtresi, onaylayıp erişim verme, erişim kapatma/açma, silme ve doğrudan onaylı üye oluşturma desteklenir. İlk kişisel hesabını buradaki Üye ekle formuyla oluşturabilirsin.
- `accounts.py` veriyi `/var/lib/video-downloader/members.sqlite3` içinde tutar (600, videodl). Şifreler tuzlu PBKDF2-SHA256 / 1.000.000 tur ile saklanır. Oturumlarda sadece rastgele token'ın SHA256 özeti saklanır. DB dosyası ve varsa WAL dosyası geçici video temizliğinin dışında kalır. Üyelik yedeği için SQLite backup API kullanılmalı; canlı WAL veritabanı yalnızca dosya kopyalayarak yedeklenmemeli.
- “Beni hatırla” seçilirse veritabanı oturumunun süre sonu yoktur. Secure/HttpOnly/SameSite=Strict, yalnızca video alan adına ait 400 günlük çerez her API kullanımında yenilenir. Tarayıcı çerezlerini silmek, özel mod veya tarayıcının kendi saklama sınırları tekrar giriş gerektirebilir. Seçilmezse çerez tarayıcı oturumuna aittir ve sunucuda 12 saat geçerlidir.
- Her API/dosya isteğinde üyelik onayı ve erişimi DB'den kontrol edilir. Çıkış mevcut cihazın token'ını siler. Erişim kapatma ve üyelik silme tüm cihazların token'larını siler; yeniden erişim vermek eski token'ı canlandırmaz. Eski ortak şifre ve eski imzalı Flask oturumu tek başına giriş hakkı vermez. İş sahibi üyelik ID'sidir; aynı üyenin cihazları aynı geçici dosyalarını kullanabilir.
- Dashboard köprüsü `/opt/jellyfin/video_members.py` ve mevcut `dashboard.py` içindeki dar kapsamlı yönlendirmelerden oluşur. Sadece yönetici oturumu doğrulandıktan sonra localhost `/internal/video-members` yoluna özel anahtarla erişir. Bu yol Nginx'te yayımlanmaz; anahtar `/etc/video-downloader-members.key` (root 600) ve servis EnvironmentFile içinde tutulur. İç servis yanlış anahtar ve loopback dışı istemciyi reddeder.
- 17 yerel test ve sunucuda 16 üyelik/pipeline testi geçti. `deploy/test_members_live.py` kayıt, onay, giriş, gerçek YouTube Range 206 indirmesi, servis yeniden başlatma sonrası oturum, erişim iptali, silme, yeniden erişim ve yönetici yetkilendirmesini canlı doğruladı; oluşturduğu deneme hesaplarını kaldırdı. PowerShell smoke/benchmark araçları artık onaylı üye için PSCredential alır.
- Geçiş yedeği `/opt/backups/video-members-20261014-220128` içindedir (root 700). Eski IP Nginx yapılandırmasının yedeği `/etc/nginx/conf.d/video-downloader.conf.pre-members`. Geri alma eski ortak şifre sistemini yeniden açacağından yalnızca bilinçli olarak yapılmalı; üyelik DB'si silinmemeli.


## MP3, toplu işlemler ve kullanım ölçümü (15 Ekim 2026)

- Video bilgileri alındıktan sonra MP4 çözünürlüğü veya MP3 için 128/192/320 kbps seçilir; seçim hemen hazırlamayı başlatır. MP3, kaynak sesi FFmpeg/libmp3lame ile dönüştürür. Daha yüksek bit hızı kaynakta olmayan ayrıntıyı geri getirmez.
- Kalite seçenekleri yaklaşık boyutu gösterir. Kaynak boyutu/bit hızı ve süre kullanılır; yt-dlp format tercih sırası ve MP4/M4A tercihi izlenir. Bilinmeyen boyut açıkça belirtilir. Son dosya boyutu ve mevcut süre/boyut kontrolleri esas alınır.
- Bir defada en fazla 10 bağlantı toplu eklenebilir. Her satırda ayrı MP4/MP3 ve kalite seçimi vardır. Tüm inceleme/hazırlamalar mevcut tek işçi sırasında yürür; kuyruk 12, üyeye ait iş sınırı 24, toplam iş sınırı 96'dır. Tarayıcı listesi en fazla 20 satır tutar.
- İptal, yalnızca ilgili işin aktif indirici süreç grubunu durdurur. Kalıcı indirici sonraki işte yeniden açılır; çalışan işin yarım dosyaları temizlenir. Hazır/bekleyen işler indirmeye başlamadan iptal edilir. Diğer servisler etkilenmez.
- Geçmişte başlık araması Türkçe büyük/küçük harflere duyarsızdır; platform filtresi, sayfalama ve iki tıklamalı kayıt kaldırma vardır. Kaldırma yalnızca o üyenin geçmiş satırını siler; dosya ve kullanım sayacını silmez. Üye silme tüm ilişkili kayıtları kaldırır.
- Manifest, 192/512 PNG simgeleri ve `/indir/sw.js` ile PWA kabuğu eklendi. Ana ekrana ekle düğmesi destekleniyorsa tarayıcının yükleme ekranını açar; aksi halde cihaz yönergelerini gösterir. Çevrimdışı yalnızca genel arayüz saklanır; API, hesap/geçmiş verileri ve medya önbelleğe alınmaz. Video hazırlama internet ve sunucu gerektirir.
- Dashboard üyelik sayfasında indirme başlatılan farklı dosya sayısı, hazırlanan toplam boyut, kullanıcı başına gönderilen trafik ve son 15 hata görünür. Eski mevcut geçmiş satırları dosya sayacına alınır. Yeni trafik ölçümü önceki trafiği geriye dönük tahmin etmez.
- Trafik Nginx `$body_bytes_sent` üzerinden 200/206 GET isteklerinden sayılır. Yarım indirme, tekrar indirme ve Range parçaları gerçekten gönderilen bayt kadar eklenir. `akis-traffic.timer` 30 saniyede bir `traffic_meter.py` çalıştırır; inode/offset ve benzersiz olay kimliğiyle yeniden sayım önlenir, günlük döndürme desteklenir.
- Günlük `/var/log/nginx/akis-downloads.bytes` (nginx:videodl 640); mevcut `*.log` döndürmesine çakışmaz. `/etc/logrotate.d/akis-traffic` haftalık dört kopya tutar. Günlük yalnızca zaman, HTTP durumu, gönderilen bayt ve dosya istek yolunu içerir; oturum çerezi veya IP içermez. Sayaç yalnızca üye/iş ID'si ve bayt sayısını saklar.
- Yeni istatistik köprüsü `/dashboard/video-members/statistics` mevcut yönetici girişi arkasındadır. İç `/internal/video-statistics` loopback ve mevcut üyelik anahtarını gerektirir; Nginx'te dışarı açılmaz.
- Dağıtım yedeği `/opt/backups/akis-features-20261014-230423`, küçük son düzeltme yedeği `/opt/backups/akis-features-final-20261014-231100`. Üyelik DB'si ilk yedekte SQLite backup API ile tutarlı kopyalanmıştır. Mevcut üyeler ve oturumlar korunmuştur.
- Doğrulama: 34 yerel test; sunucudaki ayrı Flask/yt-dlp Python ortamlarında aynı test paketi; `deploy/test_features_live.py` ile gerçek MP3 codec'i, MP4 Range 206, çalışan indirme iptali/temizliği, iptal sonrası indirici toparlanması, toplu kalite seçimi, geçmiş filtre/silme, yönetici yetkisi ve gerçek trafik baytları kontrol edilir. Script yalnızca `/tmp/glass-smoke.local` içindeki geçici test üyesini kullanır. Ekranlar masaüstü ve yaklaşık 390 px telefon görünümünde kontrol edildi.

Kalite arayüzü sadeleştirmesi: v14 sürümünde seçenekler kompakt çözünürlük/bit hızı düğmeleridir; yalnızca bilinen yaklaşık boyut gösterilir. Tekrarlanan HD/format etiketleri kaldırıldı. Bilinmeyen boyut açıklaması düğmenin title bilgisindedir. Güncelleme yalnızca statik dosyalarla, servis yeniden başlatılmadan yayımlandı; yedek `/opt/backups/akis-quality-ui-20261014-231516`.

## Hazırlama sırasında yeni bağlantılar (v16)
Ana bağlantı alanı hazırlama sırasında açık kalır; yeni yapıştırılan bağlantılar mevcut işi sıfırlamadan işlem listesine eklenir. Sunucudaki tek işçi sırası ve kapasite sınırları korunur. Tamamlanan/kalite bekleyen ana sonuç, başka bağlantı açılırken listeye taşınır; indirme düğmesi kaybolmaz. Geçmişten yeniden hazırlama da mevcut iş sürerken sıraya eklenebilir. İkinci inspect isteğinin reddedilmemesi ve kuyruk sınırlarının korunması için iki regresyon testi eklendi; toplam 36 test yerelde ve sunucuda geçti. Backend yedeği `/opt/backups/akis-link-queue-20261014-232027`.
# Kalıcı kuyruk ve servis sağlığı (v17)

- İşlemler özel `jobs.sqlite3` kaydına yazılır. Giriş/sayfa yenilemede hesaba ait liste geri gelir; servis başlangıcında yarım kalan işler aynı kalite/tür ile sıraya döner. Tamamlanan dosyalar mevcut bir saatlik süre boyunca kullanılabilir.
- Geçici ağ/zaman aşımı/5xx hatalarında en fazla iki otomatik yeniden deneme; erişim engeli ve oturum hataları otomatik tekrarlanmaz. Hatalı/iptal işlemler tek düğmeyle tekrar başlatılır; seçilmiş MP4/MP3 kalitesi korunur.
- Gerçek yt-dlp aktarım verisinden hız, yaklaşık kalan süre, aktarılmış boyut ve indirme/birleştirme/dönüştürme/kontrol aşaması gösterilir. Birleştirme süresi için yapay geri sayım yapılmaz.
- Bekleyenleri iptal, yalnızca sahibinin henüz başlamamış işlerine uygulanır. Öne/geri taşıma başka üyelerin sıra konumlarını değiştirmez.
- Yönetimde gerçek disk alanı, kuyruk/kapasite, çalışan işçi, aktif işler ve platformlara göre hata oranı/ortalama hazırlama süresi; görünür sekmede 15 saniyede bir yenilenir.
- Bildirim izni veya tarayıcı bildirimi eklenmedi.



## Dosya adı ve favori kalite

İsteğe bağlı dosya adı boşsa video adı kullanılır; MP4/MP3 uzantısı otomatik eklenir. Güvenli olmayan dosya adları sunucuda reddedilir.

Ayarlar → İndirme tercihleri bölümünden varsayılan MP4/MP3 türünü ve favori video/ses kalitesini seç. Tercihler bu tarayıcıda saklanır.

Geçmişteki Yeniden hazırla, kayıtlı kalite, dosya türü ve dosya adını kullanarak tam videoyu hazırlar.

## iPhone paylaşım kestirmesi

`/indir/#url=` sonrasına URL kodlanmış video bağlantısı eklenerek Safari’de açılır. Giriş yoksa bağlantı sayfa içinde giriş tamamlanana kadar bekler; girişten sonra en yüksek kalitede MP4 hazırlanır. Hazır dosyanın indirmesi açılır; tarayıcı engellerse Dosyayı indir kullanılır. URL, hash bölümünden alındıktan sonra adres çubuğundan temizlenir. Kişisel anahtar gerekmez.

API tabanlı kestirmelerde `/api/shortcut/inspect`, kalite sorulmadan `best` video hazırlamayı başlatır; tamamlanma durumunu beklemek ve dosyayı kaydetmek yeterlidir.
