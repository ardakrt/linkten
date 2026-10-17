# AKIŞ — iOS Kestirmeler ve Dinamik Ada entegrasyonu

**İnceleme tarihi:** 16 Ekim 2026  
**Kapsam:** Mevcut sistemin analizi ve geliştirme önerisi. Uygulama kodunda veya sunucu ayarlarında değişiklik yapılmadı.

## Sonuç

Tarayıcı açmadan bağlantıyı gönderme, en yüksek kalitede hazırlama, Fotoğraflar’a kaydetme ve tamamlanınca bildirim gösterme akışı mevcut API’lerle kurulabilir. Kesintisiz arka plan çalışması ve AKIŞ’a ait gerçek bir Dinamik Ada göstergesi ise yalnızca Kestirmeler ile sağlanamaz; ek bir iOS uygulaması gerekir.

İlk aşamada mevcut API’leri kullanan bir kestirme, ikinci aşamada ActivityKit ve arka plan aktarımı destekleyen küçük bir iOS uygulaması önerilir.

## 1. İncelenen mevcut sistem

- Frontend: HTML, CSS ve JavaScript.
- Backend: Flask; Gunicorn üzerinden sunuluyor.
- İndirme: Sunucuda yt-dlp.
- Medya işleme: FFmpeg ile ses/video birleştirme ve MP4 paketleme.
- Kuyruk: Tek indirme işçisi, kullanıcı sahipliği ve kapasite kontrolleri.
- Kalıcılık: İş kayıtları ve hesap bilgileri SQLite’ta tutuluyor.
- Dosya sunumu: Uygulama üzerinden veya etkinleştirildiğinde Nginx iç yönlendirmesiyle.

İlgili kaynaklar:

- `app.py`: Yetkilendirme, API, kuyruk ve indirme hattı.
- `media.py`: Kalite seçimi ve çıktı seçenekleri.
- `progress_info.py`: yt-dlp ilerleme verisinin işlenmesi.
- `job_state.py`: İşlerin kalıcı kayıtları ve kuyruk.
- `accounts.py`: Üyelik, kişisel kestirme anahtarları ve erişim denetimi.
- `static/app.js`: Mevcut tarayıcı üzerinden paylaşım akışı.
- `static/settings.js`: Kestirme anahtarı yönetimi.

Sunucudaki `app.py`, `media.py` ve `progress_info.py` dosyalarının yerel dosyalarla SHA256 eşleşmesi ve oturum endpoint’inin HTTP 200 yanıtı doğrulandı. Bu analiz sırasında yeni video indirme işi başlatılmadı. Fiziksel iPhone üzerinde bu analiz kapsamında test yapılmadı.

## 2. Mevcut API adresleri ve HTTP metotları

API kökü:

```text
https://video.ardakaratas.com.tr/indir/api
```

### İşi başlatma

```http
POST /shortcut/inspect
```

Video bağlantısını alır, `quality: best` ve `mode: video` kullanarak otomatik hazırlamayı başlatır. Kullanıcıdan kalite seçmesi istenmez.

### İş durumunu sorgulama

```http
GET /shortcut/jobs/{id}
```

İşin durumunu, başlığını, mevcut kalite seçeneklerini, sunucudaki ilerlemesini ve hata açıklamasını döndürür.

### Tamamlanmış dosyayı alma

```http
GET /shortcut/jobs/{id}/file
```

Hazır MP4 dosyasını doğrudan döndürür. Dosya tamamlanmamışsa veya erişim süresi dolmuşsa HTTP 404 döner.

### Mevcut ek indirme endpoint’i

```http
POST /shortcut/jobs/{id}/download
```

Mevcut kalite seçme akışını destekler. Yeni otomatik en yüksek kalite akışında çağırmak gerekmez. Boş JSON gövdesinde varsayılan kalite `best` olur; endpoint’in çağrılabilmesi için işin kalite seçimine hazır durumda olması gerekir.

### Kişisel anahtar yönetimi

```http
GET /shortcut-key
POST /shortcut-key
```

Bu iki adres tarayıcı oturumu ister; kestirme Bearer anahtarıyla yönetilemez.

Oluşturma:

```json
{"action":"create"}
```

İptal etme:

```json
{"action":"revoke"}
```

İlk kurulumda sitedeki Ayarlar → iOS Kestirmeler bölümünden bir kez kişisel anahtar alınır. Sonraki indirmeler için tarayıcı açılmaz. Anahtar yalnızca oluşturulduğunda gösterilir; veritabanında anahtarın özeti saklanır. Yeni anahtar oluşturmak önceki anahtarı geçersiz kılar.

### Yetkilendirme

Tüm `/shortcut/` isteklerinde şu üstbilgi gerekir:

```http
Authorization: Bearer akis_KISISEL_ANAHTAR
```

POST isteklerinde ayrıca:

```http
Content-Type: application/json
```

Anahtar URL’ye eklenmemeli veya başkalarıyla paylaşılmamalıdır. Dosya GET isteğinde de Authorization gönderilmelidir. Aynı anahtar başka üyelerin işlerine erişemez.

## 3. Örnek istek ve yanıt JSON’ları

Aşağıdaki örnekler mevcut kodun sözleşmesine uygun temsili örneklerdir; bu analiz sırasında oluşturulmuş canlı iş kayıtları değildir.

### Videoyu hazırlama

```http
POST https://video.ardakaratas.com.tr/indir/api/shortcut/inspect
Authorization: Bearer akis_KISISEL_ANAHTAR
Content-Type: application/json
```

```json
{
  "url": "https://www.youtube.com/watch?v=jNQXAC9IVRw"
}
```

HTTP 202 yanıtı:

```json
{
  "id": "0123456789abcdef0123456789abcdef"
}
```

Uygun mevcut iş yeniden kullanılıyorsa yanıt ek olarak `reused: true` veya `cached: true` içerebilir. İlk yanıt dosyanın hazır olduğu anlamına gelmez.

### Durum sorgulama

```http
GET https://video.ardakaratas.com.tr/indir/api/shortcut/jobs/0123456789abcdef0123456789abcdef
Authorization: Bearer akis_KISISEL_ANAHTAR
```

```json
{
  "id": "0123456789abcdef0123456789abcdef",
  "status": "downloading",
  "title": "Örnek video",
  "choices": ["1080p", "720p", "480p", "360p"],
  "progress": 62.4,
  "error": ""
}
```

Tamamlanma örneği:

```json
{
  "id": "0123456789abcdef0123456789abcdef",
  "status": "complete",
  "title": "Örnek video",
  "choices": ["1080p", "720p", "480p", "360p"],
  "progress": 100,
  "error": ""
}
```

`choices` alanı otomatik en yüksek kalite kestirmesinde kullanılmaz.

### Durumların anlamı

- `queued`: İş sırada.
- `inspecting`: Kaynak video bilgileri alınıyor.
- `ready`: Bilgiler hazır. Otomatik hazırlamada kısa süreli görülebilir; kestirme beklemeye devam etmeli.
- `downloading`: Sunucuda indirme, birleştirme veya çıktı kontrolü sürüyor.
- `cancelling`: İptal ediliyor.
- `cancelled`: İptal edildi; bekleme durdurulmalı.
- `error`: İş başarısız; hata açıklaması gösterilmeli.
- `complete`: Sunucudaki dosya hazır; dosya GET isteği yapılabilir.

Birleştirme ve doğrulama ayrı üst düzey status değerleri değildir. İç iş kaydında bunlar `phase` üzerinden takip edilir; mevcut kestirme durum endpoint’i `phase` alanını henüz döndürmez.

### Hata yanıtları

HTTP düzeyindeki hatalar genellikle şu biçimdedir:

```json
{
  "error": "Açıklayıcı hata mesajı"
}
```

İstemci HTTP hata durumlarını da kontrol etmelidir. Örneğin geçersiz istek 400, yetkisiz erişim 401, bulunamayan iş/dosya 404, kapasite sınırı 429 olabilir. İşlem başladıktan sonra ortaya çıkan indirme hataları durum endpoint’inde `status: error` ile bildirilir.

## 4. Dosyanın doğrudan indirilmesi

```http
GET https://video.ardakaratas.com.tr/indir/api/shortcut/jobs/{id}/file
Authorization: Bearer akis_KISISEL_ANAHTAR
```

Başarılı yanıtta JSON veya web sayfası yerine dosya baytları döner:

```http
Content-Type: video/mp4
Content-Disposition: attachment; ...
```

Kestirmede **URL İçeriğini Al** eyleminin çıktısı doğrudan **Fotoğraf Albümüne Kaydet** eylemine bağlanır. **URL’leri Aç** kullanılmaz; böylece Safari veya Chrome açılmaz.

Mevcut sınırlar:

- En fazla 30 dakikalık, canlı yayın olmayan tek video.
- En fazla 500 MiB çıktı dosyası.
- Tamamlanan dosya için yaklaşık 1 saat erişim süresi.
- Kullanıcı başına aktif/bekleyen iş sınırı ve disk kotası.
- Desteklenen platformlarda herkese açık, geçerli video bağlantısı gerekir; profil ve oynatma listesi bağlantıları kabul edilmez.

### MP4 ve Fotoğraflar uyumluluğu

Mevcut `best` seçimi en iyi kaynağı alıp MP4’e yeniden paketlemeye çalışır. Bu işlem her durumda H.264 video ve AAC ses üretmez. MP4 uzantısı, Fotoğraflar’a sorunsuz kaydetme garantisi değildir.

Öneri: Yalnızca iOS istemcisi için isteğe bağlı bir çıktı profili eklemek. Uyumlu kaynak korunur; gerekiyorsa H.264/AAC MP4’e dönüştürülür. Böylece mevcut web indirmelerinin kalite ve biçim davranışı değiştirilmez.

## 5. iPhone Kestirmeler üzerinden çalışma

### Bir defalık kurulum

1. Siteden kişisel kestirme anahtarını al.
2. Kestirmeler’de **AKIŞ ile İndir** oluştur.
3. **Paylaşım Sayfasında Göster** seçeneğini aç.
4. URL ve metin girdilerini kabul et.
5. Anahtarı yalnızca kendi kestirmendeki Authorization üstbilgilerinde kullan.

İlk çalıştırmada alan adına erişim ve Fotoğraflar izinleri istenebilir. İzinleri önceden verilmiş sonraki çalıştırmalar daha az etkileşim gerektirir.

### Çalışma sırası

1. Kestirme Girişi içinden URL’leri çıkar; ilk desteklenen video bağlantısını seç.
2. `/shortcut/inspect` adresine video URL’sini POST gönder.
3. Dönen `id` değerini sakla.
4. Yaklaşık 2–3 saniyede bir `/shortcut/jobs/{id}` adresini GET ile sorgula.
5. `error` veya `cancelled` durumunda açıklama gösterip dur.
6. `complete` olduğunda `/shortcut/jobs/{id}/file` adresine GET gönder.
7. Gelen dosyayı **Fotoğraf Albümüne Kaydet** ile kaydet.
8. Kaydetme başarılı olduktan sonra **Bildirim Göster**: “Video Fotoğraflar’a kaydedildi.”

Bekleme döngüsü sınırsız olmamalı. Zaman aşımında job ID korunmalı; ikinci çalıştırma aynı işten devam edebilmelidir. Bu devam akışı henüz hazır bir kestirme olarak teslim edilmiş değildir.

Apple kaynakları:

- [Kestirmeler ile API isteği](https://support.apple.com/en-az/guide/shortcuts/apd58d46713f/ios)
- [Kaydetme ve paylaşım eylemleri](https://support.apple.com/en-gb/guide/shortcuts/apdaf74d75a5/9.0/ios/26)
- [Bildirim Göster eylemi](https://support.apple.com/en-ke/guide/shortcuts/apd2175adcab/ios)

## 6. Arka plan çalışmasının sınırları

İki farklı işlem vardır:

1. **Platformdan AKIŞ sunucusuna indirme:** Sunucuda gerçekleşir. Kestirme kapansa veya telefon kilitlense bile sunucudaki iş devam eder.
2. **AKIŞ sunucusundan iPhone’a indirme ve Fotoğraflar’a kayıt:** Telefonda gerçekleşir. Kestirmeler’in bu işlemi her koşulda kesintisiz tamamlayacağı garanti edilemez.

Telefon kilidi, başka uygulamaya geçme, uzun bekleme ve ağ kesilmesi gerçek cihazda test edilmelidir. Kestirmeler için her koşulda geçerli sabit bir arka plan çalışma süresi varsayılmamalıdır.

Yerel iOS uygulamasında background URLSession, hazır dosyayı uygulama askıdayken indirebilir. Fakat bu özellik uygulamaya sunucu hazırlığını sürekli sorgulamak için sınırsız arka plan süresi vermez. Sunucu hazır olduğunda aktarımın nasıl başlatılacağı ayrıca tasarlanmalıdır; arka plan bildirimlerinin anında uygulama çalıştıracağı varsayılmamalıdır. Kullanıcının uygulamayı zorla kapatması da arka plan davranışını etkiler.

Kaynaklar:

- [Apple — Arka planda dosya indirme](https://developer.apple.com/documentation/foundation/downloading-files-in-the-background?changes=_8)
- [Apple — Background URLSession ve zorla kapatma sınırı](https://developer.apple.com/documentation/foundation/urlsessionconfiguration/background%28withidentifier%3A%29)

## 7. Job ID, status ve progress değerlendirmesi

- **Job ID gereklidir:** İlk HTTP isteği bitince işi sorgulamak, dosyayı almak ve kesinti sonrası devam etmek için kullanılır.
- **Status gereklidir:** Bekleme, hata ve tamamlanma kararları bu alandan verilir.
- **Progress yararlıdır:** Kullanıcıya ilerleme göstermek içindir. Dosyayı alma kararı yalnızca yüzdeye göre verilmemelidir.

Mevcut `progress`, sunucudaki hazırlığın ilerlemesidir. İndirme sırasında yaklaşık değerler kullanılır; birleştirme ve doğrulama aşamaları tamamlanana kadar yüzde 100 yapılmaz. iPhone’a aktarım veya Fotoğraflar’a kayıt bu yüzdeye dahil değildir.

Dinamik Ada’da ayrı aşamalar gösterilmelidir:

- Sunucuda hazırlanıyor.
- iPhone’a aktarılıyor.
- Fotoğraflar’a kaydediliyor.
- Kaydedildi veya hata oluştu.

Backend `complete` durumuna geldiğinde yalnızca “Sunucuda hazır” denebilir. “Fotoğraflar’a kaydedildi” bildirimi, telefondaki kayıt işlemi başarılı olduktan sonra verilmelidir.

## 8. Dinamik Ada entegrasyonu

### Yalnızca Kestirmeler ile

Kestirmeler tek başına AKIŞ’a özel başlık, yüzde ve durum içeren bir Live Activity oluşturmaz. iOS’un gösterebileceği sistem kestirme göstergesi, AKIŞ’ın kontrol edebildiği özel bir indirme göstergesi değildir.

Uygun bir yardımcı iOS uygulaması bazı işlevler sağlayabilir; ancak sonuç, o uygulamanın sunduğu kestirme ve Live Activity yeteneklerine bağlıdır. Böyle bir uygulama bu incelemede seçilmedi veya doğrulanmadı.

### Gerçek AKIŞ Live Activity için

- Küçük bir AKIŞ iOS uygulaması.
- ActivityKit.
- SwiftUI/WidgetKit uzantısı.
- Kullanıcı izni ve Live Activities desteği.
- Uygulama arka plandayken sunucu güncellemeleri için APNs entegrasyonu.

Live Activity’nin kendisi ağa bağlanamaz, durum endpoint’ini sorgulayamaz veya MP4 indiremez. İçeriği uygulama ya da ActivityKit push güncellemeleri sağlar. Live Activity push’u almak, uygulamanın mutlaka çalışıp indirmeye başlayacağı anlamına gelmez.

APNs güncellemeleri bütçe ve sistem sınırlamalarına tabidir. Her saniye kesin yüzde güncellemesi vaat edilmemelidir. Aşama değişiklikleri ve anlamlı ilerleme aralıkları gönderilmelidir.

Kaynaklar:

- [ActivityKit](https://developer.apple.com/documentation/ActivityKit)
- [Live Activity ağ ve veri sınırları](https://developer.apple.com/documentation/activitykit/displaying-live-data-with-live-activities?changes=_6)
- [ActivityKit push bildirimleri](https://developer.apple.com/documentation/ActivityKit/starting-and-updating-live-activities-with-activitykit-push-notifications)

## 9. Eksikler ve geriye uyumlu geliştirme önerileri

### A. iOS uyumlu çıktı profili

İsteğe bağlı bir iOS profili eklenebilir. Amaç, kullanıcıya kalite sormadan uyumlu en yüksek çıktıyı hazırlamaktır. Mevcut web varsayılanları korunmalıdır.

### B. Durum yanıtını ek alanlarla zenginleştirme

Mevcut alanlar kaldırılmadan şu alanlar eklenebilir:

- `phase`: Sunucudaki indirme/birleştirme/doğrulama aşaması.
- `size_bytes`: Hazır dosyanın boyutu.
- `expires_at`: Dosyanın son erişim zamanı.
- `poll_after_seconds`: Önerilen sorgulama aralığı.
- `error_code`: İstemcinin işleyebileceği sabit hata kodu.

**Önerilen örnek yanıt — henüz uygulanmış değildir:**

```json
{
  "id": "0123456789abcdef0123456789abcdef",
  "status": "downloading",
  "progress": 96,
  "phase": "merge",
  "title": "Örnek video",
  "choices": ["1080p", "720p"],
  "error": "",
  "error_code": null,
  "size_bytes": null,
  "expires_at": null,
  "poll_after_seconds": 3
}
```

### C. Kestirme kesintisinden devam etme

Job ID telefonda korunmalı; yeniden çalıştırma aynı işi sorgulamalıdır. Mevcut sunucu önbelleği aynı işi yeniden kullanabilir, ancak telefondaki devam deneyimi ayrıca kurulmalıdır.

### D. Kestirme için iptal ve yeniden deneme

Tarayıcı tarafında mevcut iptal/yeniden deneme API’leri bulunuyor. Kestirme anahtarına uygun, kullanıcı sahipliği kontrollü karşılıkları eklenebilir. Mevcut endpoint’lerin yetkilendirmesi gereksiz yere genişletilmemelidir.

### E. Yerel iOS uygulaması

Önerilen bileşenler:

- App Intent veya paylaşım uzantısıyla URL alma.
- Anahtarı Keychain’de saklama.
- Mevcut backend kuyruğuyla iş başlatma.
- Sunucu hazırlığını ActivityKit/APNs ile gösterme.
- Hazır MP4’ü background URLSession ile indirme.
- PhotoKit ile Fotoğraflar’a kaydetme.
- Kayıt başarılı olduktan sonra yerel tamamlanma bildirimi.

Fotoğraflar için yalnızca ekleme izni hedeflenebilir; gereksiz okuma izni istenmemelidir. İzin reddi veya kayıt hatasında dosya uygulama içinde korunup kullanıcıya yeniden kaydetme olanağı verilmelidir.

Backend tarafında cihaz/aktivite kaydı, kullanıcıya ait işlerle eşleştirme ve APNs olay gönderimi gerekir. Bu bileşenler mevcut projede bulunmuyor. Yeni entegrasyon mevcut indirme işçisini kullanmalı; paralel ve bağımsız ikinci bir indirme sistemi kurmamalıdır.

Kaynak: [Apple — Fotoğraflar erişimi ve yalnızca ekleme izni](https://developer.apple.com/documentation/PhotoKit/delivering-an-enhanced-privacy-experience-in-your-photos-app?changes=latest_major%2Clatest_major%2Clatest_major%2Clatest_major&language=objc_5%2Cobjc_5%2Cobjc_5)

## 10. Windows kullanan kullanıcı için yol

### Kestirme sürümü

Mac gerekmez. Backend Windows’tan yönetilebilir; kestirme iPhone’da oluşturulup test edilebilir.

### Yerel iOS uygulaması

Kaynak kod Windows’ta hazırlanabilir. Apple’ın iOS derleme ve imzalama araç zinciri için macOS/Xcode ortamı gerekir. Kendi Mac’ini satın almadan uzak Mac veya macOS CI kullanılabilir. İmzalanan uygulama uygun Apple geliştirici hesabı ve dağıtım yapılandırmasıyla TestFlight üzerinden iPhone’da denenebilir.

Bulut derlemesi, gerçek iPhone üzerinde paylaşım, ekran kilidi, Dinamik Ada, aktarım ve Fotoğraflar davranışlarını test etme ihtiyacını ortadan kaldırmaz.

Kaynaklar:

- [Xcode sistem gereksinimleri](https://developer.apple.com/xcode/system-requirements)
- [GitHub Actions macOS çalıştırıcıları](https://docs.github.com/en/actions/how-tos/manage-runners/github-hosted-runners/customize-runners)
- [Apple — Beta ve TestFlight dağıtımı](https://developer.apple.com/documentation/Xcode/distributing-your-app-for-beta-testing-and-releases?changes=l_6)

## 11. Önerilen uygulama sırası

1. Mevcut API’lerle tarayıcı açmayan bir kestirme oluştur.
2. Gerçek iPhone 15 üzerinde kısa video, uzun video, ekran kilidi, izin reddi ve ağ kesintisini dene.
3. Fotoğraflar uyumluluğu için isteğe bağlı iOS çıktı profili ekle.
4. Durum API’sini geriye uyumlu ek alanlarla zenginleştir; job ID ile devam etmeyi tamamla.
5. Dinamik Ada ve daha sağlam arka plan aktarımı için küçük yerel iOS uygulamasına geç.

**Hedeflenen ilk sürüm:** Paylaş → AKIŞ ile İndir → en yüksek kalitede hazırlama → dosyayı alma → Fotoğraflar’a kaydetme → bildirim.

**Ek uygulama gerektiren hedef:** AKIŞ’a özel Dinamik Ada görünümü ve iOS’un arka plan aktarım mekanizmalarını kullanan indirme yönetimi. Tüm cihaz durumlarında tamamen kesintisiz çalışma garantisi verilmemelidir.
