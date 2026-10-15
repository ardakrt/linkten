# Akış güvenlik incelemesi

15 Ekim 2026 · Kaynak kodu, canlı yapılandırma ve izole uygulama testleri

## Sonuç

**Üç orta önem düzeyinde sorun ve bir düşük önem düzeyinde veri temizleme eksikliği doğrulandı.** Test edilen alanlarda hesap ele geçirme, kullanıcılar arası dosya erişimi veya uzaktan kod çalıştırma kanıtı bulunmadı. Bu sonuç uygulamanın tüm saldırılara karşı güvenli olduğu anlamına gelmez.

Canlı servis değiştirilmedi. Canlı kullanıcı hesaplarında saldırı denemesi, yük testi veya gerçek video indirme yapılmadı. Kimlik bilgileri rapora alınmadı.

## 1. Orta — E-posta adresi üzerinden kullanıcı girişini kilitleme

**Yer:** `app.py:416`, `accounts.py:118`.

Girişte e-posta başına 5 dakikada 10 istek sınırı, parola kontrolünden önce uygulanıyor. Sayaç başarılı girişleri de sayıyor. Bir saldırgan hedefin e-posta adresini biliyorsa hatalı parola denemeleriyle bu kotayı tüketebiliyor. Gerçek kullanıcı doğru parolayı girse bile süre dolana kadar 429 alıyor. Bunun için saldırganın üyeliği olması gerekmiyor.

**Kanıt:** Geçici test hesabının başarılı girişinden sonra farklı IP ile 9 hatalı giriş yapıldı. Üçüncü IP'den doğru parolayla giriş 429 döndü. Toplam eşik 10; yeni bir hesap için saldırganın tek başına kotayı doldurması da mümkün.

**Çözüm:** Parola denemelerini IP ve hesap bağlamında birlikte, kademeli gecikme veya doğrulama adımıyla sınırla. Saldırganın başarısız denemeleri doğru kimlik bilgilerine sahip kullanıcıya koşulsuz hesap kilidi koymamalı. Başarılı doğrulama ilgili başarısız deneme sayacını temizlemeli. Kaba kuvvet koruması korunmalı.

## 2. Orta — Tek onaylı üye bütün ortak kuyruğu doldurabiliyor

**Yer:** `app.py:518`, `job_state.py:42`.

Ortak kuyruk 12 iş alıyor; üye başına iş sınırı 24. Dolayısıyla tek bir onaylı üye diğerlerinden önce bütün bekleme yerlerini kapatabiliyor. Kuyruk boşaldıkça yeniden doldurarak diğer üyelerin hizmet almasını zorlaştırabilir.

**Kanıt:** İşçi çalıştırılmadan yapılan izole testte bir üyenin 12 isteği 202 aldı; farklı onaylı üyenin isteği 429 aldı. Üretimde kesinti oluşturulmadı ve kesintinin süresi ölçülmedi. Normal yoğunlukta da kuyruk dolabilir; güvenlik sorunu tek üyeye bütün kapasiteyi kullanma izni verilmesi.

**Çözüm:** Üye başına daha küçük bekleyen iş kotası, üyeler arasında adil iş seçimi ve zaman aralığı başına iş/veri bütçesi uygula. Kuyruğu büyütmek tek başına çözüm değil.

## 3. Orta — Erişim kaldırılınca sıradaki işler yetkiyi yeniden kontrol etmiyor

**Yer:** `accounts.py:197`, `app.py:295`.

Erişim kaldırma ve üye silme tarayıcı oturumlarını doğru şekilde iptal ediyor. Ancak işçi, daha önce kuyruğa alınan işi başlatmadan önce üyeliğin hâlâ onaylı ve yetkili olduğunu kontrol etmiyor. Yönetici erişimi kaldırdıktan sonra da önceden verilmiş işler sunucu kaynaklarını tüketebiliyor.

**Kanıt:** Geçici üyenin erişimi kaldırıldıktan sonra oturum isteği 401 döndü; aynı üyeye ait bekleyen iş, işlem fonksiyonunun test taklidine yine gönderildi. Gerçek indirme başlatılmadı. Bu bulgu erişimi kaldırılan kullanıcının API'ye veya dosyalara erişmeye devam ettiğini göstermiyor.

**Çözüm:** İş başlamadan önce güncel üyelik yetkisini doğrula. Erişim kaldırma/silme işlemini ilgili bekleyen işleri iptal edecek şekilde bağla; çalışan işlemler için de kontrollü iptal uygula.

## 4. Düşük — Üye silme, ayrı iş veritabanındaki kayıtları hemen temizlemiyor

**Yer:** `accounts.py:206`, `job_state.py:26`.

Üyelik veritabanındaki silme işlemi ayrı `jobs.sqlite3` içindeki iş kopyalarını kapsamıyor. URL, başlık ve sahip kimliği gibi bilgiler normal iş temizliği gerçekleşene kadar kalabiliyor. Bekleyen işler de silmeyle iptal edilmiyor.

**Kanıt:** Test üyesi silindikten sonra ona ait 12 iş kaydı ayrı veritabanında kaldı. Mevcut süreli temizlik ve uygulama açılışındaki kontroller bulunduğundan bu kayıtların süresiz kaldığı iddia edilmiyor. Diğer üyelerin bu kayıtları okuyabildiği görülmedi; veritabanı dosya izinleri kısıtlı.

**Çözüm:** Üye silme akışında ilgili işleri iptal et; iş kayıtlarını ve geçici dosyaları da koordineli temizle. Yedeklerde tutulacak verilerin süresini ayrıca belirle.

## Ek önlemler — doğrulanmış açıklardan ayrı

- **Dosya saklama süresi:** Dosya uç noktasına HEAD isteği gövde indirmeden `updated` zamanını yeniliyor. İzole testte 200 ve sıfır bayt yanıtla doğrulandı. Böylece kendi dosyasını tutmak isteyen üye saklama süresini uzatabilir. İstekten bağımsız mutlak son kullanma zamanı ve üye başına disk kotası eklenmeli. Diskin dolduğu bir üretim testi yapılmadı.
- **Dashboard izolasyonu:** Dashboard servisi root olarak ve systemd kısıtlamaları olmadan çalışıyor. Bu, ileride oluşabilecek bir uygulama açığının etkisini artırır; kendi başına uzaktan kod çalıştırma kanıtı değildir. Yönetim komutlarını dar yetkili bir yardımcıya ayırmak ve servisi kısıtlamak uygun olur.
- **Dashboard HTTP başlıkları:** Canlı oturumsuz GET isteğinde `/dashboard/video-members` 302 ile girişe yönlendirildi; yanıtta HSTS ve çerçevelemeyi engelleyen başlıklar yoktu. İncelenen yapılandırmada da bu korumalar eksik. Giriş ve oturumlu sayfalarda tutarlı HSTS, CSP `frame-ancestors` ve `nosniff` uygulanmalı. SameSite cookie nedeniyle doğrudan kimlik doğrulanmış clickjacking gösterilmedi. Video uygulamasında CSP `frame-ancestors 'none'` ve 7 günlük HSTS mevcut.
- **Kalıcı oturumlar:** Kullanıcının özellikle istediği süresiz “beni hatırla” davranışı hata olarak sayılmadı. Cihazları listeleme ve tüm cihazlardan çıkış eklemek, çalınan oturumu iptal etmeyi kolaylaştırır.
- **Ağ erişimi:** İlk video URL'si doğrulanıyor; çıkarıcının takip ettiği tüm yönlendirme ve medya adresleri için aynı denetim gösterilmedi. Uçtan uca SSRF kanıtı yok. İşçi için özel ağ/hedef erişim kısıtlaması savunmayı güçlendirir.

## Paket bakımı

Canlı Flask sürümü 3.1.2. Flask'ın düşük önem düzeyindeki CVE-2026-27205 düzeltmesi 3.1.3'te bulunuyor. Ancak bu açık için belirtilen önbellek/oturum koşulları bu uygulamada gösterilmedi: incelenen API yanıtları `no-store` kullanıyor. Bu nedenle uygulamaya ait doğrulanmış veri sızıntısı olarak sayılmadı. [Resmî Flask duyurusu](https://github.com/pallets/flask/security/advisories/GHSA-68rp-wp8r-4726).

Gunicorn 23.0.0, projenin güncel güvenlik destek tablosunda desteklenmiyor. Uyum testiyle desteklenen sürüme geçilmeli; bu incelemede mevcut sürüm üzerinden çalışan bir istismar bulunmadı. [Resmî Gunicorn güvenlik politikası](https://github.com/benoitc/gunicorn/security).

## Çalışan korumalar ve kapsam sınırı

- İzole testte başka üyeye ait iş ve dosya isteği 404 aldı.
- Sahte oturum 401, farklı Origin ile istek 403 ve yönetim anahtarı olmayan iç API isteği 403 aldı.
- Dört güvenilmeyen URL örneği reddedildi. Bu, bütün yönlendirme senaryolarının güvenli olduğunu kanıtlamaz.
- Canlı oturumsuz `/indir/api/jobs` isteği 401 aldı; dashboard üye sayfası girişe yönlendirdi.
- Dosya servisi için Nginx `internal` kısıtlaması, yerel backend bağlantıları ve gizli dosyalar/veritabanları için kısıtlı izinler incelendi.
- Kaynakta bulunan bazı yeni güvenlik başlıkları canlı sürümde henüz yok; değerlendirmede canlı dosya kopyası esas alındı.

İnceleme tam sızma testi, tüm işletim sistemi paketlerinin CVE taraması veya yük testi değildir. Minecraft ve Jellyfin servislerinde değişiklik yapılmadı.

## Tekrarlanabilir kanıt

`security-audit-checks.py` üretimden alınan uygulama kodunu geçici dizin/veritabanıyla yükler. İşçi iş parçacıkları ve gerçek indirme fonksiyonu testte durdurulur/taklit edilir. Sonuçlar `security-audit-evidence.json` içindedir. `.private/security-audit/live-app.py` dosyası gerekli; gerçek kullanıcı veritabanı veya kimlik bilgisi kullanılmaz.

Öncelik: giriş kilitlemesini ve ortak kuyruk kotasını düzelt; ardından üyelik iptali/silme ile iş yaşam döngüsünü birleştir. Paket bakımı ve servis izolasyonunu uyum testinden sonra uygula.
