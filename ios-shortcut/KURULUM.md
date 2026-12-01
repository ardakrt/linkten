# Linkten ile İndir — iPhone kestirmesi

Son güncelleme: 1 Aralık 2026.

## Güncel sürüm: v16 — Linkten (`linkten.app`), başlık destekli menü, gerçek YouTube kaliteleri ve tek paket albüm

[İmzalı Linkten v16 dosyasını indir](https://linkten.app/static/ios/LINKTEN-v16.shortcut) (veya doğrudan [Linkten ile İndir.shortcut](https://linkten.app/static/ios/Linkten%20ile%20%C4%B0ndir.shortcut)). Önceki kestirmeyi bununla değiştir ve mevcut kişisel anahtarını ilk boş **Metin** alanına yapıştır (`akis_...` ve `lnk_...` anahtarların her ikisi de geçerlidir). Anahtarını yeniden oluşturman gerekmez. Kurulu kestirme kendiliğinden güncellenmez.

- **Dinamik menü başlığı ve v16 uzun yoklama (`?v=16`):** Sunucudan gelen `menu_prompt` alanı (video/gönderi başlığı + işlem türü) kalite seçim listesinin başlığında gösterilir; başlık yoksa `Kalite seç` kullanılır. Kestirmede `delay` eylemi bulunmaz; durum geçişleri sunucu tarafında `v >= 14` uyumlu uzun yoklama (`inline_state` + 12 sn bekleme penceresi) ile sıfır gecikmeyle döner.
- **Gerçek YouTube kaliteleri ve sunucudan yönetilen indirme modları:** Web panelindeki **Ayarlar → Bağlantılar → Kestirme indirme modu** üzerinden kestirmeyi yeniden kurmadan 5 mod seçilebilir: `Kaliteyi sor` (kısa sosyal videolarda anında menü, YouTube'da gerçek 1440p/4K + `· Anında` + 2 GB ön kontrolü), `Gerçek kaliteler (Anında + boyut)` (tüm platformlarda gerçek format ve boyut kontrolü), `Tek kaliteyse sorma`, `Sormadan en yüksek` ve `Sormadan 720p (Hızlı)`.
- **Video, filigranlı video, MP3 ses, ZIP fotoğraf albümü ve müzikli fotoğraf videosu:**
  - Videolar iPhone uyumlu H.264/AAC (CRF 23, CABAC + deblocking, kaynak bitrate tavanlı) olarak hazırlanır ve doğrudan **Fotoğraflar**'a kaydedilir. `En yüksek kalite - filigranlı` seçeneği tek geçişte sağ alt köşeye Linkten rozetini basar.
  - `Sadece Ses (MP3)` seçimi 320 kbps MP3 indirir ve Dosyalar'a kaydetme ekranını açar.
  - Fotoğraf/albüm gönderilerinde (Instagram, TikTok, X) tek veya 20'ye kadar görsel sıkıştırmasız tek `LINKTEN-<id>.zip` paketinde indirilir, açılır, görsel sayısı doğrulanır ve topluca **Fotoğraflar**'a kaydedilir. Arka plan müzikli fotoğraf gönderilerinde `Fotoğraf`, `Video · Müzikli MP4` ve `Sadece Ses (MP3)` seçenekleri sunulur.
  - İmzalı v16 SHA-256: `e553c9977d05985f93961ee4ff81fae41f633be60797091b47a4635fee4674b9`.

## Önceki sürümler: v15 ve v14

- **v15** (`AKIS-v15.shortcut`, SHA-256: `79f9528e97b42d6a7fa10338e8dea9bcb42c8007184d248bb74c3979f5312676`): iOS `Get Name` eyleminin `Content-Disposition` içindeki `.zip` uzantısını kırpmasına karşı arşiv adı kontrolü düzeltildi (`(?:\.zip$|^AKIS-[a-f0-9]{32}$)`), fotoğraf gönderilerinde Fotoğraf / Müzikli MP4 / MP3 seçimi eklendi.
- **v14** (`AKIS-v14.shortcut`): `delay` döngüsü kaldırılıp `inline_state` + uzun yoklamaya geçildi, çoklu fotoğraf indirmesi Base64 döngüsünden tek `ZIP_STORED` arşiv indirmesine taşındı, `Sadece Ses (MP3)` ve genel HTTPS bağlantı desteği eklendi.

## Önceki sürüm: v13 — tekrar kodlamadan Fotoğraflar'a kayıt

19 Ekim sunucu düzeltmesi: kalite seçiminden sonra beklemeyi azaltmak için Instagram'ın `veryfast` profili kaldırıldı; iPhone dönüşümü tekrar `ultrafast` kullanır. Aynı kaynakla, iki çekirdek CPU sınırı altında ölçümde kodlama 6,28 saniyeden 3,87 saniyeye indi. Bunun karşılığında örnek MP4 1,5 MB yerine 6,2 MB olur; yavaş mobil bağlantıda aktarım daha uzun sürebilir. Çözünürlük, kare hızı, CRF 18 ve AAC kopyalama korunur. Durum kaydında dönüşüm süresi ayrıca `timings.iphone_prepare` olarak ölçülür. v13'te kaldırılan telefondaki ikinci kodlama geri eklenmedi. Bu sunucu düzeltmesi için kestirmeyi yeniden kurmak gerekmez. Aşağıdaki v13 yayımlama ölçümleri tarihsel sonuçlardır.

Dağıtım sonrası aynı 16 saniyelik örneğin canlı iPhone hazırlığı 7,36 → 4,40 saniye oldu (metadata önbelleğiyle, yaklaşık %40 daha kısa); dönüşümün kendisi 4,18 saniye ölçüldü. 1080×1920, 30 fps, 480 kare, H.264/AAC doğrulandı. Bunlar telefon aktarımı ve Fotoğraflar kaydını kapsamaz. 8 medya ve 19 işçi testi geçti. Aktif iş kontrolü ve hash korumasıyla yalnızca video-downloader yeniden başlatıldı; yerel/genel API 200. Kanıt: `artifacts/instagram59-live-proof.json`; geri dönüş: `/home/opc/akis-instagram59/release/before`.

[İmzalı AKIŞ v13 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v13.shortcut). Önceki kestirmeyi bununla değiştir ve mevcut kişisel anahtarını ilk boş **Metin** alanına ekle. Anahtarını yeniden oluşturman gerekmez. Kurulu kestirme kendiliğinden güncellenmez.

Sunucu iPhone için H.264/AAC MP4 hazırladığı için kestirmedeki ikinci **Medyayı Kodla** adımı kaldırıldı. Dosya `.mp4` olarak adlandırılıp doğrudan Fotoğraflar'a kaydedilir. Yerel ağ veya Fotoğraflar izin hatası başarı bildiriminden önce kestirmeyi durdurur; kayıt eyleminin boş dönebilen çıktısı hata sayılmaz. Fotoğraf albümü akışı korunur. Durum sorgusu 2 yerine 1 saniye aralıkla yapılır; 600 sorguyla yaklaşık 10 dakikalık bekleme bütçesi korunur. Boyut uyarısı güncel 2 GB sınırını gösterir.

Instagram'ın dönüştürülmesi gereken videolarında H.264 `veryfast` profili kullanılır; diğer platformların profili değişmez. CRF 18, kaynak çözünürlük ve kare hızı korunur, AAC ses tekrar kodlanmaz. Bu profil CPU'da biraz daha uzun sürebilir fakat telefona gönderilen dosyayı küçültür; tüm bağlantılarda toplam süreyi azaltma garantisi değildir.

Gönderilen `Deo4Nxut8CK` videosunda 1080×1920, 30 fps, 480 kare ve 16,047 saniye doğrulandı. Eski iPhone dosyası 6.167.143, yenisi 1.500.686 bayt (%75,7 daha küçük). Kontrollü kodlama karşılaştırması ultrafast 5,03 s / veryfast 6,20 s; canlı yeni iPhone hazırlığı metadata önbelleğiyle 7,36 s sürdü. Bu süre telefon aktarımı ve Fotoğraflar kaydını içermez. Aynı çözünürlükte hazır H.264 bulunmadı; mevcut 720p kopyaya sessizce düşürülmedi. Derlenmiş kestirmede 41 senaryo geçti. İmzalı dosyanın eylemleri boş anahtarlı kaynakla eşleşti; fiziksel iPhone testi henüz yapılmadı. Canlı ölçümler: `artifacts/instagram58-live-proof.json`. Geri dönüş yedeği: `/home/opc/akis-instagram58/release/before`.

## Önceki sürüm: v12 — tek başarı bildirimi, TikTok ve X fotoğrafları

18 Ekim sunucu güncellemesi — anlaşılır hata nedenleri: video ve fotoğraf indiricisi yanıtları ortak `download_errors.py` üzerinden sınıflandırılır. Özel/takipçilere açık içerik, kaldırılma bildirimi, oturum gereksinimi, bölge kısıtı, doğrulama/erişim engeli, istek sınırı, geçici ağ/sunucu sorunu, desteklenmeyen bağlantı ve belirsiz erişilemezlik ayrılır. Genel 404 veya “unavailable” yanıtı, kesin silinme olarak gösterilmez. Bilinmeyen neden açıkça belirtilir; ham platform hata metni kullanıcıya iletilmez.

Ağ ve 5xx hatalarında en fazla üç otomatik deneme yapılır; aralar 2 ve 4 saniyedir. 429/istek sınırında aralar 10 ve 20 saniyedir. Bekleme sırasında iptal denetlenir. Özel, kaldırılmış, oturum isteyen ve desteklenmeyen içerikler tekrar döngüsüne girmez. Mevcut YouTube bağlantı kurtarma yolu korunur. Fotoğraf çıkarıcısı, hata nedenini `AKIS_ERROR` koduyla işçiye aktarır. Durum API'si eski `error` metnini korur ve `error_code`, `retryable` alanlarını ekler. v12'yi yeniden kurmak gerekmez; ara bildirimler kapalı kalır.

Bu güncellemede 42 ilgili test geçti. İşçi denemelerinin üçle sınırlanması, kalıcı hatada tek deneme ve neden sınıflandırması test edildi. Canlı API'de TikTok ve X fotoğrafları, YouTube videosu ve yalnızca takipçilere açık Instagram gönderisi kontrol edildi; sonuncusu `error_code:private`, `retryable:false`, `retry_count:0` döndürdü. Kanıt: `artifacts/error-reasons-live-proof.json`. Ağ arızası/429 senaryoları kontrollü testlerle doğrulandı; canlı platformlarda kasıtlı hata oluşturulmadı. Yedek: `/home/opc/akis-error-reasons/backup/`. Fiziksel iPhone testi yapılmadı.

[İmzalı AKIŞ v12 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v12.shortcut).

İlk boş **Metin** alanına kendi anahtarını gir; paylaşım menüsünde yeni sürümü kullan. Bu sürümde aşama, aktarım ve kaydetme bildirimleri kaldırıldı. Başarılı kayıt eyleminden sonra yalnızca **“Kaydedildi”** bildirimi gösterilir; ayrıca başarı uyarısı açılmaz. Hata, izin ve kalite seçimi ekranları gerektiğinde görünür. iOS'un kendi çalışma göstergeleri kestirme tarafından kaldırılamaz.

TikTok ve X fotoğraf gönderileri, video indiricisi fotoğrafı çözemediğinde ayrı bir fotoğraf çıkarıcısıyla hazırlanır. Mevcut Instagram akışı korunur. TikTok `/photo/` adresleri kabul edilir. Gerçek fotoğraflar alınır; video kapağı fotoğraf gönderisi olarak kaydedilmez. Fotoğraf/video karışık albümler henüz desteklenmez; en fazla 20 fotoğraf ve fotoğraf başına 20 MiB sınırı korunur. `.jpeg` uzantısını bırakan indirici çıktısı, doğrulama öncesi `.jpg` adına taşınır. Her dosya ffprobe ile JPEG olarak doğrulanır.

Yeni bağımlılık [gallery-dl](https://github.com/mikf/gallery-dl) 1.32.16, yalnızca `/opt/video-downloader/photo-runtime` ortamına kuruldu; Flask ve video indirici ortamları değiştirilmedi. `photo_extract.py` bu ortamda çalışır. Metadata sorguları mevcut iptal/zaman aşımı denetimli işçi üzerinden yürür; Bearer, sahiplik ve dosya erişim kontrolleri korunur. Sunucu yeniden kurulacaksa bu ayrı ortamda `gallery-dl==1.32.16` kurulmalıdır. Gerekirse `PHOTO_EXTRACT_PYTHON` ile Python yolu verilir.

17 Ekim ek düzeltmesi: bazı TikTok kısa bağlantıları `https://m.tiktok.com/v/ID.html` adresine yönlenir. gallery-dl bu adresi çözülmemiş kuyruk mesajı olarak bırakabiliyordu. Yalnızca HTTPS, TikTok alan adı ve sayısal gönderi kimliğiyle eşleşen bu adresler standart gönderi adresine dönüştürülüp yeniden çözülür. Bu sunucu düzeltmesi için v12'yi yeniden kurmak gerekmez. Kullanıcının yeni başarısız gönderisi canlı API'de 2160×3840 JPEG olarak indirildi ve ham JPEG/Base64 eşleşmesi doğrulandı. Kanıt: `artifacts/photo-mobile-live-proof.json`; yedek: `/home/opc/akis-photo-mobile/backup/photo_extract.py`.

Doğrulama: 24 ilgili backend testi, 41 derlenmiş kestirme senaryosu geçti. Başarılı akışlarda ara bildirim ve başarı uyarısı olmadığı kontrol edildi. Canlı API'de kullanıcının başarısız TikTok gönderisi bir adet 2160×3840 JPEG, X gönderisi iki adet JPEG olarak hazırlandı. Instagram fotoğrafı da 720×711 JPEG olarak doğrulandı. Fotoğraf API'sinin ham JPEG ve JSON/Base64 çıktıları eşleşti. Kanıt dosyası: `artifacts/photo-fix-live-proof.json`. Bunlar sunucu testleridir; fiziksel iPhone'da yeni sürümün Fotoğraflar kaydı henüz doğrulanmadı.

Yedekler: `/home/opc/akis-photo-fix/backup/app.py`, `jpeg-backup/instagram_photos.py`, `x-backup/app.py`. Her değişiklik hash ve aktif iş kontrolü sonrası yapıldı; yerel ve genel HTTPS 200 doğrulandı. İmzalı dosya SHA-256: `127a68d133031d36f3f7ff5ce8b8e88bf6459002970a27fe81cb8cb65ef7888e`.

## Önceki sürüm: v11 — boyut, işlem aşamaları, kalite önerisi ve tekrar deneme

[İmzalı AKIŞ v11 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v11.shortcut).

Kestirmeyi ekle, ilk boş **Metin** alanına mevcut kişisel anahtarını yapıştır. Paylaşım menüsünde yeni kestirmeyi seç; karışıklığı önlemek için eski sürümü kaldırabilirsin. Dosyada kişisel anahtar bulunmaz; tarayıcı açma eylemi yoktur.

- Kalite menüsünde yaklaşık **kaynak dosya boyutu** gösterilir. Bilgi yoksa “boyut bilinmiyor” yazar. Bu, son iPhone dosyasının boyutu değildir: dönüşüm sonucunda dosya büyüyebilir.
- Aşama değiştiğinde sessiz bildirim gösterilir: bilgi alma, indirme, iPhone için hazırlama, telefona aktarma ve Fotoğraflar'a kaydetme. Kestirmeler bildirim izni gerekir; bu bir Live Activity veya kesintisiz arka plan çalışma garantisi değildir. İndirme yüzdesi, dönüşüm yüzdesi gibi sunulmaz.
- Tahmini kaynak boyutu mevcut 500 MiB sınırını aşarsa daha düşük seçenekler sunulur. Kullanıcı seçmeden indirme başlamaz ve kalite kendiliğinden düşmez. Son dosya sınırı aşarsa hata sonrası daha düşük kaliteyle tekrar denenebilir.
- Sunucuda geçici bağlantı hatası olduğunda aynı iş için “Tekrar dene” sunulur. Sunucunun mevcut üç denemesinden sonra en fazla iki kullanıcı tekrarına izin verilir. Kalıcı hatalar, süresi dolmuş işler ve hâlâ çalışan işlemler tekrar başlatılmaz. iOS'un kendi ağ veya Fotoğraflar hatalarını bu menü yakalamaz; bu hatalar kestirmeyi durdurabilir.

API eski alanları korur; durum yanıtına `menu_choices`, `quality_options`, `stage_key`, `stage_message`, `recovery_choices`, `error_kind`, `retry_count`, aktarım baytları ve ETA eklenmiştir. `POST /indir/api/shortcut/jobs/{id}/download` için `quality_feedback:true`, boyut sınırında `accepted:"no"` ve `suggested_choices` döndürür. Normal kabul yanıtı `accepted:"yes"` olur. `POST /indir/api/shortcut/jobs/{id}/retry` aynı kimliği korur; JSON `quality` alanı “Tekrar dene” veya sunucunun önerdiği boyutlu kalite etiketi olabilir. Her istekte Bearer zorunludur. Eski düz kalite etiketleri ve otomatik en yüksek kalite akışı korunur.

Doğrulama: ilgili backend test çalıştırmasında 55 test, derlenmiş kestirme için 41 mock senaryo geçti. 273 eylem ve 33 kontrol grubu denetlendi. Canlı TikTok indirmesi 720×1280 H264/AAC; YouTube'da boyut uyarısının iş başlatmadığı ve boyut hatasından sonra aynı kimlikle 144p indirme tamamlandığı doğrulandı. Kanıt: `artifacts/shortcut-extras-live-proof.json`. Fiziksel iPhone kurulumu ve Fotoğraflar kaydı bu sürümde henüz test edilmedi.

Sunucuda hash kontrolü, aktif iş kontrolü ve yedek sonrası yalnızca video-downloader servisi yeniden başlatıldı. Yerel API ve genel HTTPS 200 döndü. Yedek: `/home/opc/akis-shortcut-extras/backup/app.py`; yeni yardımcı modül `shortcut_details.py` eklendi. İmzalı boş anahtarlı dosyanın SHA-256 değeri: `4c133da8cda9e1b387e9308a880f8f6da35319bf0348ea6760aae7bc1f07399b`.

## Önceki sürüm: v10 — video kalitesi seçimi ve TikTok kısa bağlantıları

[İmzalı AKIŞ v10 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v10.shortcut).

Yeni kestirmeyi ekle ve ilk boş **Metin** alanına mevcut kişisel anahtarını yapıştır. Videoyu paylaşınca incelemenin ardından **Video kalitesini seç** listesi açılır. “En yüksek kalite” veya kaynakta gerçekten bulunan çözünürlüklerden birini seç. İptal edersen indirme başlatılmaz. Fotoğraf gönderilerinde kalite menüsü açılmaz. Tarayıcı açma eylemi yoktur.

API: `POST /indir/api/shortcut/inspect` JSON'una `select_quality:true` eklenir. Bu açık seçenek yalnızca Bearer kestirme yolunda video otomatik indirmesini durdurur. Eski istemcilerde en yüksek kalite varsayılanı korunur. `ready` durumunda `choices` listesinden seçim alınır; `POST /indir/api/shortcut/jobs/{id}/download` gövdesi örneğin `{"quality":"720p"}` olur. `ok` yanıtı denetlenir; yeniden gelen ready yanıtı ikinci menü açmaz. Durum sorgusu ve dosya indirme yine Bearer ile yapılır. Fotoğraf sayaç ve JSON/Base64 akışı korunur.

Yalnızca bu yeni profilde kalite listesi gerçek kaynak formatlarından üretilir; web arayüzünün listeleme davranışı değiştirilmez. 17 Ekim'deki etiket düzeltmesiyle dikey videolarda kısa kenar kullanılır: 1080×1920 → 1080p, 720×1280 → 720p, 540×960 → 540p, 360×640 → 360p. Menü adı, backend'in gerçek yükseklik seçicisine eşlenir; örneğin 720p seçimi 1280 yükseklikli dikey kaynağı ister. Kaynakta bulunmayan çözünürlük üretilmez. Genişlik bilgisi yoksa yükseklik etiketi korunur. Etiket eşlemesi boş olan eski işler önceki davranışını korur; yeni liste için bağlantıyı yeniden paylaş. Kestirme v10'u tekrar kurmak gerekmez.

Etiket düzeltmesi: 27 backend testi geçti; dikey/yatay etiketler, eksik boyut bilgisi ve 720p → 1280 indirme eşlemesi denetlendi. Uygulama ve media.py hash kontrolü, aktif iş kontrolü ve yedek sonrası yayımlandı. Yedek `/home/opc/akis-shortcut-labels/backup`. Yerel ve genel HTTPS 200 ile doğrulandı. Canlı dikey video doğrulaması `artifacts/shortcut-labels-live-proof.json` dosyasındadır.

TikTok'taki başarısız kısa bağlantının indiricisi `vm.tiktok`, mevcut dar izin listesinde bulunmuyordu. Listeye yalnızca bu indirici eklendi; genel amaçlı indiriciler açılmadı. Aynı eski başarısız bağlantı düzeltmeden önce “Unsupported URL” döndürüyor, düzeltmeyle metadata alınabiliyor.

Başarısız YouTube örneği 567 saniyelik videoydu; en iyi görüntü akışı 611.747.295 bayt, ses akışı ayrıca 9.092.752 bayttı. Mevcut 500 MiB sınırını aşıyor. iPhone/best profilinde kesin dosya boyutu metadatada biliniyorsa bu sınır aktarım başlamadan denetlenir. İndiricinin max-filesize nedeniyle dosyayı atladığı durumlarda da genel “hazırlanamadı” yerine daha düşük kalite seçilmesini isteyen açık hata gösterilir. Sınır yükseltilmez, kalite sessizce düşürülmez.

Doğrulama: 24 backend testi, 35 derlenmiş kestirme mock senaryosu geçti. 186 eylem ve 22 ayrı kontrol grubu denetlendi. İptal, boş liste, 720p isteğinin Bearer ile iletilmesi, download hatası, yinelenen ready, fotoğraflarda menünün atlanması kontrol edildi. Fiziksel iPhone'da yeni kalite menüsü ve kayıt henüz doğrulanmadı. Canlı API testlerinin sonucu `artifacts/shortcut-quality-live-proof.json` dosyasında tutulur.

Canlı uçtan uca sonuç: aynı başarısız TikTok kısa bağlantısı gerçek 1024p seçimiyle 4,96 saniyede **576×1024 H264/AAC**, 4.162.178 bayt olarak alındı. Aynı başarısız YouTube bağlantısı 360p seçimiyle 55,95 saniyede **640×360 H264/AAC**, 566,822 saniye ve 135.252.428 bayt olarak indirildi. Instagram fotoğrafı 2,53 saniyede, kalite seçimi olmadan 59.667 bayt JPEG olarak alındı. Geçici test hesabı ve anahtarı kaldırıldı. Bunlar sunucu/API ve indirilen medya doğrulamalarıdır; telefonda Fotoğraflar'a kayıt kanıtı değildir.

Sunucu geri dönüş yedekleri: kalite eklenmeden önceki uygulama `/home/opc/akis-quality-deploy/backup/app.py`; gerçek format listesinden önceki sürüm `/home/opc/akis-quality-final/backup/app.py`. Her dağıtım öncesi hash ve aktif iş kontrol edildi, sadece video-downloader servisi yeniden başlatıldı; yerel ve genel HTTPS oturum endpoint'leri 200 döndü.

İmzalı boş anahtarlı dosyanın SHA-256 değeri: `4ebd48b1bd914ac5c4fea1ea964dd488f6bcc234eb5a2de724d902e95be6e40d`.

## Önceki sürüm: v9 — açık fotoğraf sayacı

[İmzalı AKIŞ v9 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v9.shortcut).

Kestirmeyi ekle ve ilk boş **Metin** alanına mevcut kişisel anahtarını yapıştır. Paylaşımda yeni sürümü seç; Son Kaydedilenler'de gerçek kaydı kontrol et.

v8 cihaz ekranında işlem kimliği dolu, “Fotoğraf:” alanı boştu; `content_base64` ve hata açıklaması da alınamamıştı. Ekrandaki iş (`dd0895b5fc4856495bca3f0ae2320918`) sunucuda salt okunur incelendi: complete, tek fotoğraf, index 0; dosya JPEG, 736×666, 60.414 bayt ve ffprobe ile açılıyor. Bu kanıt fotoğrafın hazırlanmış olduğunu gösterir; cihazdaki boş indeksin tam nedenini kanıtlamaz. Önceki mock yorumlayıcı Repeat Item değişkenini doğrudan dolduruyordu; gerçek iOS bağlama davranışını test etmiyordu.

v9, Repeat Each / Repeat Item ve öğe sözlüğünden index okuma zincirini kaldırır. Liste sayısı 1–20 olarak doğrulanır, açık photoIndex sayacı 0 ile başlar ve her kayıt sonrasında 1 artar. İndirme URL'sindeki sıra numarası bu değişkenden gelir. İndislerin 0..n-1 sırasıyla dolu olduğu derlenmiş iş akışı testinde denetlenir. Görsel aktarımı v8'deki JSON/Base64 yöntemiyle devam eder; video akışı değişmedi. Backend değiştirilmedi ve servis yeniden başlatılmadı.

152 eylem, 17 kontrol grubu, 30 mock senaryo geçti. Yeni testler öğe sözlükleri boşken iki fotoğrafın doğru adreslerden alınmasını, 20 öğenin sırasını ve 21 öğenin reddini kapsar. Bunlar fiziksel iPhone testi değildir. İmzalı kaynak eşleşmesi ve yayımlanan HTTPS indirmesinin SHA-256 değeri doğrulandı: `760a990b4321a687fd3017e48cce09b9874907baa42d9fdaadf84a07f2882e80`.

## Önceki sürüm: v8 — JSON üzerinden fotoğraf aktarımı

[İmzalı AKIŞ v8 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v8.shortcut).

Yeni kestirmeyi ekle; ilk boş **Metin** adımına mevcut kişisel anahtarını yapıştır ve paylaşım menüsünde yeni kestirmeyi kullan. İlk çalıştırmada izin istenebilir. Kaydı Fotoğraflar → Son Kaydedilenler'de kontrol et.

v7'de cihazda “İndirilen dosyadan fotoğraf okunamadı” hatası bildirildi. Son iki sunucu işi salt okunur incelendi: dosyalar gerçek, ffprobe ile açılabilen JPEG idi. Bu, cihazdaki hatanın kesin nedenini kanıtlamaz. v8, ham HTTP dosyasının tür dönüşümüne alternatif olarak aynı yetkili uç noktayı `?encoding=base64` ile çağırır. Yanıt `content_base64`, `filename`, `mime_type` alanlarını içerir. Anahtar yine yalnızca Bearer başlığındadır. Veri iPhone'da Base64 Çöz → Adı Ayarla (.jpg) → Girdiden Görüntüleri Al → Öğeleri Say → Fotoğraflar'a Kaydet zincirinden geçer. Görüntü sayısı sıfırsa kayda gönderilmez. Sunucu JSON hatası varsa açıklaması ve işlem kimliği gösterilir. Kayıt mesajı arşivin sorgulandığını iddia etmez.

Görsel yeniden sıkıştırılmaz. JSON taşıması Base64 nedeniyle yaklaşık üçte bir ek veri taşır. Parametresiz JPEG endpoint'i ve video akışı değişmez; mevcut sahiplik, Bearer ve süre sonu kontrolleri yeni yanıt biçiminde de geçerlidir. Yeni yanıt no-store ile sunulur.

Doğrulama: 9 API testi ve 27 derlenmiş kestirme senaryosu geçti (143 eylem, 16 kontrol grubu). Canlı geçici hesapla gerçek Instagram JPEG'i indirildi: **720×711, 59.667 bayt**. JSON'dan çözülen veri ham JPEG ile birebir eşleşti. Video testi H264/AAC dosyasıyla geçti. Geçici hesap ve anahtar kaldırıldı. Servis öncesi aktif iş olmadığı kontrol edildi; sadece uygulama dosyası değiştirildi. Geri dönüş: `/home/opc/akis-photo-transport/backup/app.py`. Yerel ve genel HTTP yanıtları 200 ile doğrulandı. Fiziksel iPhone'da v8 kayıt henüz doğrulanmadı.

İmzalı boş anahtarlı dosya kaynakla karşılaştırıldı; genel HTTPS indirmesi doğrulandı. SHA-256: `fc51af761279c3b9592607687d7a04c5e9b2b569c80380bf1e90394890843417`.

## Önceki sürüm: v7 — fotoğraf girdisi ve kayıt kontrolü

[İmzalı AKIŞ v7 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v7.shortcut).

Yeni kestirmeyi ekle, ilk boş **Metin** adımına mevcut kişisel anahtarını yapıştır ve yeni kestirmeyle paylaş. Anahtar dosyaya gömülmez. Eski sürümü, yeni sürümle kayıt sonucunu gördükten sonra kaldırabilirsin.

v6'da görülen “Bir fotoğrafın kaydı doğrulanamadı” mesajı, Fotoğraflar'a Kaydet çıktısının boş olmasına dayanıyordu. Bu, arşivde kayıt olmadığını tek başına kanıtlamaz. v7, her indirilen JPEG dosyasını önce **Girdiden Görüntüleri Al** eyleminden geçirir; görüntü çıkarılamazsa kayda göndermeden açık hata verir. Kayıt eylemine görüntü çıktısı açıkça bağlanır. Kaydın boş dönüşü artık fotoğraf dalında başarısızlık sayılmaz. Yerel iOS ağ ve Fotoğraflar hataları işlemi durdurur; bunlardan sonra tamamlanma mesajı çalışmaz. Tamamlanma mesajı kayıt adımının bittiğini bildirir, arşivi sorgulayarak doğruladığını iddia etmez. Video dalı değiştirilmedi.

129 eylem, 15 farklı kontrol grubu ve 26 mock senaryo geçti. Okunamayan görüntü, boş kayıt dönüşü, fotoğraf dalında izin hatası ve mevcut video akışı kontrol edildi. Bu testler fiziksel iOS yürütümü değildir; gerçek arşiv kaydı iPhone'da kontrol edilmelidir. Sunucu kodu değiştirilmedi, servis yeniden başlatılmadı.

Boş anahtarlı dosya imzalandı; açılan AEA eylemleri kaynakla karşılaştırıldı ve genel HTTPS indirmesinin SHA-256 değeri doğrulandı: `b63edeb372b9777bc986871b7223cfd92a3ca04aa5fc1bc622788d7808f96064`.

Apple'ın [içerik türü dönüşümü açıklaması](https://support.apple.com/guide/shortcuts/the-content-graph-engine-apd4618db957/ios), eylemler arasındaki dosya/görüntü dönüşümünü açıklar; v7 bu dönüşümü açık bir eylemle yapar. Bu belge cihazdaki hatanın kesin nedenini kanıtlamaz.

## Önceki sürüm: v6 — Instagram fotoğrafları

[İmzalı AKIŞ v6 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v6.shortcut).

1. Yeni kestirmeyi iPhone'a ekle ve ilk boş **Metin** adımına mevcut kişisel anahtarını yapıştır. Anahtarı paylaşma; bu dosyada anahtar bulunmaz.
2. Instagram gönderisinde **Paylaş → AKIŞ v6** yolunu kullan. Adını istersen AKIŞ ile İndir olarak değiştirebilirsin.
3. Yeni sürümle bir fotoğraf ve video kaydını kontrol ettikten sonra eski kestirmeyi kaldırabilirsin.

Tek fotoğraf ve yalnızca fotoğraf içeren albümler desteklenir (en fazla 20 fotoğraf). Fotoğraf ve videonun karışık olduğu albümler açık hata verir; içerik sessizce atlanmaz. Fotoğraflar JPEG olarak, Medyayı Kodla adımı kullanılmadan Fotoğraflar'a gönderilir. Video yolu önceki gibi devam eder. İlk Fotoğraflar erişiminde iOS izin isteyebilir.

Yeni istek alanı `include_photos:true`; yalnızca Bearer ile çağrılan kestirme uç noktasında etkinleşir. Tamamlanan fotoğraf işinde durum yanıtı `media_type:image`, `image_count` ve sıralı `items` döndürür. Her fotoğraf `GET /indir/api/shortcut/jobs/{id}/items/{index}/file` ile aynı Bearer başlığı kullanılarak alınır. Sahiplik, süre sonu ve dosya varlığı denetlenir; anonim erişim reddedilir. Mevcut video endpoint'leri korunur.

Kullanıcının `DedvoaAiS7y` gönderisi canlı API testinde 2,074 saniyede hazırlandı; Instagram'dan alınan dosya **720×711 JPEG, 59.667 bayt** olarak doğrulandı. Aynı yeni istemci parametreleriyle video testi 3,047 saniyede tamamlandı; H264/AAC ve 19,021 saniyelik süre doğrulandı. Geçici test hesabı ve anahtarı silindi. Kestirme 127 eylem, 15 kontrol grubu ve 24 derlenmiş iş akışı senaryosuyla denetlendi. Albüm sıralaması mock testinde kontrol edildi; gerçek çoklu gönderi ve fiziksel iPhone kayıt testi yapılmadı.

İmzalı dosyanın açılan AEA içeriği boş anahtarlı kaynak eylemlerle karşılaştırıldı; yayımlanan HTTPS dosyasının SHA-256 değeri doğrulandı: `37020347817e1d818ea8602e89cfd5a48aea8d425a21dc3262f9efa018145452`. Bu doğrulama Apple'ın cihazdaki güven politikasını taklit etmez.

## Önceki sürüm: v5 — iPhone video biçimi ve kayıt sonucu

Kullanıcı v4'te Fotoğraflar izni verdikten sonra yalnızca tik gördüğünü, videoyu bulamadığını ve tamamlanma bildirimi gelmediğini bildirdi. Tik, Fotoğraflar'a kayıt kanıtı olarak kabul edilmedi. Sunucudaki örnek dosyanın video akışı **VP9, 1080×1920**, ses akışı AAC idi. Bu bulgu bir codec uyumluluğu adayını gösterir; iPhone'daki sessiz bitişin kesin nedeni cihazda doğrulanmış değildir.

[İmzalı AKIŞ v5 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v5.shortcut). Eski kestirmeyi kaldırıp bunu ekle; ilk Metin alanına aynı kişisel anahtarını gir. Kaynak için yine `best` kalite seçilir. Yeni kestirme inspect JSON'una `ios_compatible:true` ekler. Yalnızca Bearer ile çağrılan kestirme yolunda bu seçenek etkinleşir. Normal web indirmeleri değişmez; eski istemciler de önceki davranışını sürdürür.

Backend, bu profilde hazırlanmış dosyada H.264/yuv420p video ve AAC ses doğrular. Uyumsuz çıktı iki encoder iş parçacığıyla CRF 18 H.264/AAC'ye çevrilir; kaynak çözünürlüğü korunur (tek sayılı boyutlar gerekirse bir piksel doldurulur), büyütme yapılmaz. Bu işlem yeniden kodlama içerir; kayıpsız olduğu iddia edilmez. İşlem mevcut iptal, süre, disk ve erişim kontrollerinden geçer; dönüştürme başarısızsa iş tamamlandı sayılmaz. iPhone ve normal profil önbellekleri birbirine karışmaz. Uyumlu kaynak yeniden kodlanmaz.

Kestirme indirilen dosyayı yerel Medyayı Kodla/Passthrough eyleminden geçirerek medya girdisi olarak Fotoğraflar'a verir. Kayıt eyleminin çıktısı boşsa açık uyarı gösterir ve başarı bildirimi çalışmaz. Çıktı varsa bildirimden sonra **AKIŞ · Kayıt tamamlandı** mesajı gösterir. Bu mesaj, yerel kayıt eyleminin sonuç döndürdüğünü bildirir; gerçek arşiv kaydının cihazda görülmesi gerekir. Artık yalnızca sistem tiki başarı kanıtı sayılmaz.

Backend değişikliği yalnızca `app.py` ve yeni `ios_media.py` modülüdür. Yayından önce canlı app hash'i doğrulandı, aktif iş bulunmadığı kontrol edildi, yedek alındı; sadece `video-downloader` servisi yeniden başlatıldı. Yerel backend ve genel HTTPS endpoint'i 200 ile doğrulandı. Geri dönüş yedeği sunucuda `/home/opc/akis-iphone-photos/backup` dizinindedir.

Doğrulamalar: backend genel test seti geçti; yeni önbellek ayrımı testi ve dört medya dönüşüm testi geçti. Derlenmiş kestirmede **95 eylem, 11 kontrol grubu, 20 yerel senaryo** doğrulandı. Geçici hesapla canlı inspect → durum → Bearer ile dosya indirme zinciri tamamlandı; dosya H.264/yuv420p + AAC ve 19,021 saniye olarak doğrulandı; geçici hesap ve dosya temizlendi. Kullanıcının VP9 örneğinin ayrı bir geçici kopyasıyla ayrıca dönüşüm testi yapılır; özgün kullanıcı dosyası değiştirilmez. Fiziksel iPhone'da v5 Fotoğraflar kaydı henüz doğrulanmadı.

Ek canlı dönüşüm kanıtı: bildirilen VP9 dosyasının geçici kopyası **21,07 saniyede** H.264/yuv420p + AAC'ye dönüştürüldü; **1080×1920** boyutları korundu ve özgün kullanıcı dosyasının SHA-256 değeri değişmedi. Geçici kopya temizlendi.

v5 SHA-256: `2017d65d410863aae1312f355f0ae0464a2dab56315df2a6e4c5aa8a377617ae`.

## Önceki sürüm: v4 — boş hata alanı için yanlış alarm düzeltildi

Kullanıcının cihazında v3 eklendi, anahtar kabul edildi ve işlem oluşturuldu. Cihazda boş açıklamayla **AKIŞ · İşlem hatası** uyarısı çıktı. Yalnızca o işin salt okunur sunucu kaydı incelendi: `status=complete`, `progress=100`, `error=null`, `quality=best`, `mode=video`. MP4 dosyası da vardı. Dolayısıyla bu denemede sunucu indirmesi tamamlanmıştı; kestirme durumdaki JSON `null` değerini genel “değeri var” koşuluyla hata sayarak durdu.

[İmzalı v4 dosyası](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v4.shortcut). Önceki kestirmeyi kaldırıp v4'ü ekle; kişisel anahtarı ilk Metin adımına yeniden gir. Kurulum sorusu yoktur. Durum yanıtındaki `error` alanı artık yalnızca `status=error` dalında açıklama olarak okunur; normal hazırlama ve tamamlanma durumlarında boş/null hata alanıyla ilgili bir koşul çalışmaz. Başlatma yanıtı da `error` alanının varlığıyla değil, geçerli işlem ID'siyle doğrulanır. Backend ve mevcut API'ler değiştirilmedi.

v4: **87 eylem, 10 kontrol grubu, 19 yerel senaryo**. Regresyon testinde `null`, boş görüntülenen ama “değeri var” koşulunu sağlayabilen bir nesne olarak modellenir. `complete/error:null`, ara aşamalarda null, başlatmada geçerli ID yanında null ve gerçek hata durumunda null açıklama ayrıca denetlendi. İmza ve içerik karşılaştırıldı; yayımlanan HTTPS dosyasının hash'i doğrulandı. Yeni sürümün Fotoğraflar'a kayıt adımı fiziksel iPhone'da henüz doğrulanmadı.

v4 SHA-256: `05286e14a473c9f00cadf58c618925b6a7ccb03d09847c00e930a37a92e324e5`.

## Önceki sürüm: v3 — kurulum sorusu yok

Kullanıcı v2'de **Kestirme Ekle** düğmesinin tepki vermediğini bildirdi. Bu cihaz davranışının nedeni henüz doğrulanamadı; anahtar kontrolünün düzeltilmesi içe aktarma sorununu çözmedi.

[Kurulum sorusu olmayan imzalı v3 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v3.shortcut). Bu dosyada kurulum soruları bulunmaz. Dosyalar uygulamasından açıp ekledikten sonra video uygulamasında Paylaş menüsünden çalıştır. Anahtar ilk Metin adımında boşsa çalışma sırasında sorulur; bu giriş kendiliğinden kalıcı kaydedilmez. Her seferinde sorulmaması için Kestirmeler'de düzenle → ilk Metin adımına kişisel anahtarı ekle. Dosya adı `AKIS-v3` görünürse kestirme adını `AKIŞ ile İndir` yapabilirsin.

v3 de eklenmezse [tek eylemli kurulum testini](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-Kurulum-Testi.shortcut) dene. Bu dosya yalnızca bir uyarı gösterir; kurulum sorusu, ağ isteği veya kişisel anahtar içermez. İki dosyanın da eklenememesi, sorunun yalnızca AKIŞ indirme adımlarından kaynaklandığı varsayımını zayıflatır; imza kabulü ve cihazın içe aktarma davranışı incelenmelidir. Testin eklenmesi ise tam iş akışının yapısını incelemeyi gerektirir. Her iki dosya da imzalıdır; imzalı paket açılıp içindeki eylemler kaynakla karşılaştırıldı. Bu denetim iPhone'da eklenebildiğini kanıtlamaz.

v3 imzalı dosya SHA-256: `ccbaaa8d3d567c306e1537117931dd84643809df5e209805e00e755b433ede72`.
Tek eylemli test SHA-256: `3ff62d7d2a398bbbb528b82a5ef49a4e8f1a47d37d3c8fa924b423046e5d54f4`.
Her iki dosya HTTPS üzerinden yeniden indirilerek doğrulandı. Backend kodu değiştirilmedi ve servis yeniden başlatılmadı. Aşağıdaki v2 bölümü önceki düzeltmenin kaydıdır; güncel kullanımda kurulum sorusu yoktur.

## Önceki v2 düzeltmesi — anahtar girildiği hâlde yok sayılması

İlk dosyada hata vardı: derleme betiği `is.workflow.actions.text.match` eyleminin doğru `text` parametresini yanlışlıkla `WFInput` olarak değiştiriyordu. Anahtar, bağlantı ve job ID doğrulamaları bu nedenle boş girişle çalışabiliyordu. Önceki yerel yorumlayıcı da aynı hatalı varsayımı kullandığından ilk testler bu hatayı yakalamadı. Bu, kullanıcı anahtarının yanlış olduğunu göstermez.

v2'de yanlış dönüşüm kaldırıldı. Parametre adı [dışa aktarılmış kestirmeleri temel alan kaynakla](https://github.com/findlaywebb/shortcut-lib/blob/main/docs/wire-format-quirks.md) karşılaştırıldı. Hatalı v1 yapısını özellikle reddeden regresyon denetimi eklendi. Kurulum sorusu kısaltıldı; kurulum atlanmışsa kestirme çalışırken anahtar sorar. Bu yedek giriş yalnızca o çalıştırma için kullanılır; tekrar sorulmasını istemiyorsan ilk Metin adımına anahtarı kaydet. Kişisel anahtar hiçbir dağıtım dosyasına eklenmedi.

[Güncel imzalı v2 dosyası](https://video.ardakaratas.com.tr/indir/static/ios/AKI%C5%9E%20ile%20%C4%B0ndir-v2.shortcut). Eski kestirmeyi silip bunu ekle. Eski dosya URL'si de yeni içerikle güncellendi; tarayıcı önbelleğini aşmak için v2 bağlantısını kullan. İlk kurulum ekranındaki düğmenin iPhone'da neden tepki vermediği ayrı olarak doğrulanamadı; **Ayarlamayı Atla** seçeneği ve çalışma sırasındaki yedek anahtar sorusu bu ekranı atlayarak kuruluma devam etmeyi sağlar. Yeni sürüm de fiziksel iPhone'da henüz denenmedi.

**Gerçek, imzalanmış `.shortcut` dosyası üretildi.** İmzasız plist dosyası kurulum dosyası olarak sunulmuyor. İmzalı paketin kriptografik imzası, içindeki sertifikanın açık anahtarıyla doğrulandı; paketteki tüm kestirme adımları kaynakla karşılaştırıldı. Apple sertifika zincirinin tamamı veya iPhone'un kabul politikası bağımsız olarak doğrulanmadı. Fiziksel iPhone'da kurulum, paylaşım menüsü ve Fotoğraflar'a kayıt henüz denenmedi; bunlar için cihaz testi gerekir.

## iPhone'a kurulum

1. [İmzalı AKIŞ ile İndir v5 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v5.shortcut). Dosyayı **Dosyalar → İndirilenler** içinde aç; Kestirmeler'in içe aktarma ekranında eklemeyi onayla. Önizleme açılmazsa Dosyalar'da dosyaya dokun. Bunun için kendi Mac bilgisayarın gerekmez.
2. AKIŞ hesabında **Ayarlar → iOS Kestirmeler → Bağlantıyı etkinleştir → Authorization değerini kopyala** yoluyla kişisel anahtarını al. Mevcut anahtarını biliyorsan tekrar üretmen gerekmez; yeniden üretmek önceki anahtarı iptal eder.
3. Kestirmeyi düzenle; **ilk Metin adımına** bu değeri yapıştır veya çalıştırırken sorulduğunda gir. `akis_…` veya `Bearer akis_…` kabul edilir. Kestirme adını **AKIŞ ile İndir** yapabilirsin.
4. Video uygulamasında **Paylaş → AKIŞ ile İndir** seç. İlk kullanımda `video.ardakaratas.com.tr` bağlantısına ve Fotoğraflar'a kaydetmeye izin ver. Bildirim izni sorulursa onayla.

Kurulum dosyasını indirmek veya ilk kez web hesabından anahtarı almak tarayıcı kullanabilir. Kurulan kestirmenin video indirme akışında tarayıcı açan bir eylem yoktur. Paylaşım menüsünde görünmezse Kestirmeler'de kestirmenin ayrıntılarında **Paylaşım Sayfasında Göster** açık olmalı; dosyada bu ayar URL, metin ve web sayfası girişleri için açık hazırlandı.

## Anahtarın saklanması

- Yayımlanan dosyada, kaynakta ve imza hizmetine gönderilen şablonda kişisel anahtar yoktur. Kurulum alanı boştur.
- Anahtarını yalnızca kendi iPhone'unda gir. Anahtar, kurduğun kişisel kestirmenin Metin adımında saklanır; bu yöntem **Keychain değildir**. Kestirmeyi düzenleyen biri anahtarı görebilir. Kestirmeler için iCloud eşzamanlaması açıksa kişisel kopya iCloud'a da eşzamanlanabilir.
- Anahtar eklenmiş kişisel kopyanı dışa aktarma, iCloud bağlantısıyla paylaşma veya ekran görüntüsünü paylaşma. Başkalarıyla yalnızca yukarıdaki boş şablon bağlantısını paylaş.
- Anahtar yanlış veya iptal edilmişse kişisel kestirmeyi düzenleyip ilk Metin adımını güncelle. İçe aktarma sorusu gösterilmezse de bu ilk Metin adımına değeri girebilirsin. Anahtarı bize göndermen gerekmez.

## Hazır dosyanın yaptığı işler

1. Paylaşım girişinden ilk URL'yi alır. YouTube, TikTok, Instagram ve X/Twitter için HTTPS bağlantısını kontrol eder; asıl uygunluk denetimi backend'dedir.
2. `POST https://video.ardakaratas.com.tr/indir/api/shortcut/inspect` isteğinde JSON gövdesi olarak `{"url":"paylaşılan bağlantı"}` gönderir.
3. Dönen 32 karakterli job ID'yi doğrular. `GET /indir/api/shortcut/jobs/{id}` ile sorgular. `ready` dahil ara durumlarda bekler; `complete` durumunda dosyaya geçer.
4. `GET /indir/api/shortcut/jobs/{id}/file` ile MP4 dosyasını alır.
5. Dosyayı Fotoğraflar'a kaydeder; **kayıt eylemi başarıyla bittikten sonra** tamamlanma bildirimi çalışır.

Üç HTTP eyleminin tamamında `Authorization: Bearer <kişisel anahtar>` vardır; dosya URL'si tarayıcıya veya başka uygulamaya devredilmez. Kalite seçimi yoktur; mevcut `/shortcut/inspect` endpoint'inin otomatik `best` video davranışı kullanılır. Ek bir `/download` isteği gerekmez. Mevcut frontend ve backend kodu değiştirilmedi; sunucuya yalnızca yeni statik kestirme dosyası eklendi, servis yeniden başlatılmadı.

## Hatalar ve sınırlar

- Eksik/geçersiz anahtar, eksik/desteklenmeyen URL, geçersiz job ID ve eksik durum yanıtı için açıklamalı uyarı vardır.
- JSON `error`, `status:error` ve `status:cancelled` durumlarında durur. İşlem uyarılarında ilgili job ID gösterilir.
- En fazla **300 durum sorgusu**, aralarında **2 saniye** bekleme vardır. Bu yaklaşık 10 dakika bekleme **artı ağ isteklerinin süresidir**; kesin 10 dakikalık duvar saati sınırı değildir. Sınıra ulaşınca uyarır. iOS daha erken sonlandırabilir.
- Ağ kesintisi, HTTP yetki hatası, geçersiz JSON, sistem ağ zaman aşımı veya Fotoğraflar'a kayıt hatası native Kestirmeler hatasıyla akışı durdurabilir. Bu tür sistem hataları için genel `try/catch` veya otomatik yeniden deneme yoktur; başarılı kayıt bildirimi çalışmaz. Ağ isteğinin kendi zaman aşımını iOS belirler.
- Sunucudaki iş, telefonun kestirmesi dursa da tamamlanabilir. Telefonun Fotoğraflar'a kaydetmesi için kestirmenin çalışır kalması gerekir. Ekran kilitliyken veya başka uygulamadayken devam garantisi yoktur; ilk denemeyi kısa bir videoyla, ekran açıkken yap.
- Bu dosya Live Activity/Dinamik Ada indirme yüzdesi sağlamaz. Görülebilecek sistem kestirme göstergesi indirme ilerleme göstergesi değildir.
- Backend'in mevcut `best` MP4 çıktısı kullanılır. MP4 kapsayıcısı tek başına Fotoğraflar codec uyumluluğunu garanti etmez; kayıt hatası alınan örnekte iPhone uyumlu codec/transcode çözümü ayrıca değerlendirilmelidir. Backend bu teslimatta değiştirilmedi.

## İmza ve Windows yöntemi

Kestirme Windows'ta [Cherri](https://cherrilang.org/getting-started.html) ile derlendi. Boş anahtarlı şablon [Shortcuty imza hizmetine](https://github.com/Shortcuty/Signing-Server-API-Documentation/blob/main/README.md) gönderildi; hizmet `anyone` modunda `AEA1` imzalı dosya döndürdü. Kişisel anahtar veya hesap bilgisi bu hizmete gönderilmedi. Kendi Mac'in gerekmedi; imzalama uzak hizmet üzerinden sağlandı. Apple'ın kendi [kestirme imzalama komutu Mac'te çalışır](https://support.apple.com/en-md/guide/shortcuts-mac/apd455c82f02/mac).

iCloud paylaşım bağlantısı üretilmedi. Bunun için Apple Kestirmeler uygulamasından gerçek paylaşım yapılması gerekir. Bu teslimatta doğrudan imzalı dosya bağlantısı kullanılıyor; imzasız dosya veya uydurma iCloud bağlantısı yoktur.

## Doğrulama kanıtı

- Gerçek derlenmiş v2 plist: **99 eylem, 12 ayrı kontrol akışı grubu**. Bearer başlıkları, boş kurulum sorusu, paylaşım girişi, doğru `text.match` parametresi ve tarayıcı eylemi bulunmadığı denetlendi.
- Derlenmiş v2 plist üzerinde çalışan yerel sahte API yorumlayıcısında **15 senaryo geçti**: normal başarı, ara `ready`, Bearer temizleme, atlanan kurulumdan sonra anahtar girişi, başlatma hatası, eksik ID, iş hatası, iptal, eksik durum, 300 sorgu sınırı, boş anahtar, eksik/desteklenmeyen URL, ağ hatası ve Fotoğraflar izni reddi. Ek regresyon denetimi yanlış `WFInput` alanını reddeder. Bu yorumlayıcı iOS çalışma ortamının yerine geçmez.
- Canlı HTTPS API üzerinde geçici test hesabıyla inspect → durum → Bearer ile MP4 indirme tamamlandı. `best` video çıktısı ve **19,021 saniyelik** dosya süresi ffprobe ile doğrulandı. Geçici hesap ve test dosyası temizlendi. Bu test Apple Kestirmeler veya Fotoğraflar testi değildir.
- İmza AEA içeriğinden açıldı; kestirme eylemleri kaynakla bire bir aynı. İmzalayıcı istemci sürümü metadatasını güncelledi; boş tetikleyici listesini ve `WFWorkflowName` metadatasını kaldırdı. Değişiklikler imza makbuzunda kayıtlı. İmza, paket içindeki sertifikanın açık anahtarıyla doğrulandı; Apple tam güven zinciri doğrulaması yapılmadı.
- Yayımlanan dosya HTTPS üzerinden tekrar indirilip SHA-256 karşılaştırıldı. Ana sayfa HTTP 200 yanıt verdi.
- İmzalı v2 dosya SHA-256: `9e4103ea0d6dd0eb694dd82d856b8452b7254a0d5b101214c2b315322f14a674`.
- Fiziksel iPhone'da içe aktarma, kurulum sorusu, native HTTP eylemleri ve Fotoğraflar'a kayıt **henüz denenmedi**. İlk cihaz denemesiyle bunlar doğrulanmalıdır; yalnızca imza doğrulamasından kurulumun kesin çalıştığı sonucu çıkarılmamalıdır.

## Kaynak ve yeniden üretim

- `AKIŞ ile İndir.shortcut`: imzalı dağıtım dosyası.
- `AKIŞ ile İndir_unsigned.shortcut`: inceleme/yeniden üretim girdisi; iPhone'a kurulum için kullanma.
- `akis-ile-indir.cherri`: okunabilir kaynak. Derlenen XML iş akışı `build-template.py` tarafından depo kökündeki `artifacts/ios-shortcut/workflow.plist` konumuna yazılır ve Git'e eklenmez.
- `build-template.py`: yerel Cherri ile derler; `matchText` için doğru `text` parametresini ve benzersiz kontrol gruplarını doğrular. `--derive-uuids` bu sürümde kontrol gruplarını çakıştırdığı için kullanılmaz.
- `verify-template.py`: gerçek derlenmiş plist için yapısal ve sahte API senaryoları.
- `sign-template.py`: yalnızca anahtar alanı boş şablonu uzak hizmetle imzalar ve içeriği karşılaştırır; `python-aea` bağımlılığı gerekir.
- `signing-receipt.json`, `verification.json`: imza ve yerel doğrulama için makinece okunabilir kanıtlar.

Kullanılan Cherri kaynak commit'i: `bcc0095754e2cc0baaeb4d93dae172b8153b4716`. Windows'ta derlemeden önce gömülü `actions/*.cherri` dosyaları LF satır sonuna çevrildi; aksi durumda bu derleyici sürümü CRLF ile hata veriyor. Yeniden üretmek dosyadaki rastgele UUID'leri ve imzayı değiştirir; dosya hash'inin aynı kalması beklenmez.

Bu dizinde `python build-template.py`, ardından `python verify-template.py`, ardından `python sign-template.py` çalıştırılabilir. Son komut boş şablonu üçüncü taraf imza hizmetine yükler; kişisel anahtar eklenmiş dosyayla çalıştırılmamalıdır. Bu komutlar sunucudaki yayımlanmış dosyaları değiştirmez.

Paylaşım menüsünün iOS'taki davranışı için: [Apple — başka uygulamadan kestirme çalıştırma](https://support.apple.com/guide/shortcuts/run-a-shortcut-from-another-app-apd163eb9f95/ios).
