<strong>Türkçe</strong> · [English](README.en.md)

# JellyPanel kontrol merkezi

Mevcut `dashboard.ardakaratas.com.tr` yönetim paneline eklenen yedi işlev. Bu klasör bağımsız bir Jellyfin dağıtımı değil, mevcut panelin kaynak uzantısıdır.

## Eklenenler

- **Bildirim merkezi:** Sunucu/Akış Telegram kontrolleri ile mevcut panel uyarıları aynı olay listesinde. Açık/düzelen filtreleri, arama, ilk tespit, süre, kaynak, son sağlıklı kontrol ve inceleyen yönetici.
- **Genel bakış:** Mevcut sağlık şeridi, kaynak ölçümleri, açık olaylar, yedek doğrulamaları ve bakım özeti. Mobilde sorunlar ölçümlerden önce gelir.
- **Kaynak geçmişi:** Panel kapalıyken de dakikalık CPU, RAM, kök disk ve ağ ölçümleri. Bir saat, bir gün, yedi gün aralıkları; eksik aralıklar veya ilk CPU/ağ ölçümü uydurulmaz. Uzun aralıklar sırasıyla 5/30 dakikalık gruplardır.
- **Akış yönetimi:** Canlı işler, kuyruk/kalite bekleyenler, son hazırlamalar ve platform toplamları. Toplam süre ve mevcutsa bilgi alma, indirme/birleştirme, iPhone dönüşümü ayrı gösterilir. Eski kayıtların bilinmeyen alanları açıkça belirtilir. Hata oranının paydası tamamlanan ve hata veren işlerdir; iptal/bekleyen işler paydaya eklenmez.
- **Yedek takvimi:** Akış, Jellyfin ve Minecraft zamanlayıcıları; biriken manifest geçmişi. Tamamlanma, yükleme ve örnek geri yükleme kanıtları ayrı tutulur. Bir arşivin okunabilmesi tek başına örnek geri yükleme sayılmaz.
- **Yönetim geçmişi:** Oturumdaki yöneticinin adı, zaman, işlem, sonuç ve sınırlı hedef bilgisi. Üyelik, bakım, inceleme ve mevcut yönetim POST'ları izlenir. Şifreler, anahtarlar ve sohbet içeriği yazılmaz. Eski asistan geçmişi korunur.
- **Bakım:** Kapsam, açıklama ve 15–240 dakika süre. Kontroller ve servisler çalışır; yalnızca eşleşen Telegram gönderimleri susturulur. Her gönderici süreyi kendisi denetler; arayüz kapansa veya örnekleyici dursa da süresi dolan kayıt susturmaz. Erken bitirilebilir; bakım sonrası süren hata tekrar bildirilebilir.

## Asistanla katalog arama

`library_search`, “Çekiç ve Gül var mı?” veya “4. sezonu var mı?” sorularını Jellyfin'in gerçek yerel indeksinden yanıtlar. Türkçe karakterler ve ASCII karşılıkları eşleşir. Ana dizi/film kütüphaneleri aranır; alternatif kaynaklar ve sanal kayıtlar kapsam dışıdır. Aynı başlığın kalite kopyaları birleştirilir, bölüm numaraları tekrar sayılmaz. Metadata numarası henüz boşsa yalnızca Jellyfin'de zaten indekslenmiş dosya adındaki SxxExx kullanılır.

Birden fazla başlık varsa seçenekler belirtilir; bulunamadı ile veri okunamadı ayrıdır. Soru sormak senkronizasyon, metadata işi veya tarama başlatmaz. Araç salt okunur bağlantı, parametreli SQL, iki saniyelik SQLite işlem sınırı ve en fazla beş sonuç kullanır. Sonuç, oynatma bağlantısının çalıştığını kanıtlamaz.

`install_catalog_assistant.py --expected-sha256 HASH` mevcut asistanı yedekleyip araç ve yönergeleri ekler. Yardımcı kaynak modülü web geçidi ve aracı tarafından içe aktarıldığından 0644'tür; veri/anahtar içermez ve veritabanı izinlerini değiştirmez. Yalnız dashboard/yönetim aracı yeniden yüklenir. Geri dönüş: `/opt/jellyfin/maintenance-backups/catalog-assistant-*` altındaki `panel_chat.py` dosyasını geri koyup yönetim aracını yeniden başlatın.

9 test Windows ve Oracle Linux üzerinde geçti (`test_library_catalog.py`). Canlı kimlik doğrulamalı sohbet uçlarında mevcut 4. sezon ve olmayan başlık, `library_search` kullanılarak HTTP 200 ile yanıtlandı; değişiklik/onay işlemi oluşmadı.

## Asistanın sohbet bağlamı ve doğrulama

`panel_chat.py`, her soruya büyük bir sunucu özeti eklemek yerine son sekiz tam soru-cevap çiftini tutar. Araç dökümleri geçmişe taşınmaz; dizi başlığı/yıl referansları kısa tutulur. “Peki 5. sezonu?” ve “ikincisinin 4. sezonu?” gibi devam soruları önceki konuyla ilişkilendirilir; birden fazla aday arasında seçim belirsizse kullanıcıya sorulur. Konu değişince eski dizi yeni soruya taşınmaz.

Katalog, yedek, disk ve sağlık soruları ilgili güncel okuma aracıyla doğrulanır. Okuma hatası “içerik yok” sayılmaz. Model gerekli kontrolü yapamazsa kesin bilgi vermek yerine doğrulamanın tamamlanamadığı belirtilir. Genel selamlaşmalar sunucu durumu iddiası üretmez. Bu kontroller modelin bütün serbest metin ifadelerinin doğru olacağını garanti etmez.

Aynı mesajdaki aynı araç/parametre yalnız bir kez çalışır. Eski konuşmadaki komutlar yeni değişiklik izni değildir; salt bilgi sorusunda modelin önerdiği değişiklikler başlatılmaz. Mevcut kritik işlem onayları korunur. Arka plan işinin kabul edilmesi tamamlanma olarak bildirilmez.

Bağlam giriş oturumuna bağlı sunucu belleğindedir: en fazla sekiz çift, toplam 22.000 karakter bütçesi ve iki saat hareketsizlik sınırı. Süreç yeniden başlatıldığında kaybolur; kalıcı veya cihazlar arası sohbet hafızası değildir. Mevcut istek aralığı, kullanım sınırı ve aynı oturumda eşzamanlı istek koruması sürer.

```sh
python -m unittest discover -s tests -p test_assistant_dialogue.py
```

14 yalıtılmış test Windows ve Oracle Linux üzerinde geçti. Kimlik doğrulamalı canlı API sohbetinde aynı oturumda selamlaşma, dizi sorgusu, 5./4. sezon devam soruları, iki adaydan ikinciyi seçme ve yedek konusuna geçiş kontrol edildi. Açıkça yazılan başlık ve sezon numarası modelin tahmininden önceliklidir. Bu, tarayıcı arayüzü testi değildir.

`install_assistant_dialogue.py --expected-sha256 HASH`, kaynakları doğrular ve mevcut asistanı/yüklenmiş bağlam yardımcısını `/opt/jellyfin/maintenance-backups/assistant-dialogue-*` altına yedekler. Yalnız dashboard/yönetim aracı yeniden yüklenir; giriş ucunun hazır olması beklenir. Başlatma veya hazırlık kontrolü başarısızsa önceki kaynaklar geri yüklenir. Kaynak dosyaları anahtar içermez ve her iki süreç tarafından okunabilmesi için 0644'tür.

## Çalışan yapı

`gateway_core.py` mevcut yetkisiz HTTP geçidini genişletir. `dashboard_admin.py` mevcut UID denetimli aracıya yalnızca `control.query`, `control.mutate`, `control.audit` işlemlerini ekler. Dinamik komut, yol veya servis adı kabul edilmez.

`control_center.py` yetkili aracıda çalışır; ayrı `jellypanel-control.timer` her dakika yalnızca yerel `/proc` ölçümleri, izleme kayıtları, iş veritabanları ve mevcut yedek manifestlerini okur. Yedek veya medya işi başlatmaz. Panelin zaten aldığı durum yanıtları da olay geçmişine işlenir; bu panel uyarıları yeni bir arka plan taraması değildir.

Dosyalar mevcut sunucuda şu konumlardadır:

- `/opt/jellypanel-web/{gateway_core.py,dashboard_admin.py,control_center.py}`
- `/opt/jellyfin/ui/{dashboard.html,control-center.css,control-center.js}`
- `/opt/akis-ops/ops_alerts.py`
- `/etc/systemd/system/jellypanel-control.{service,timer}`

Mevcut `/opt/jellyfin` panel/telemetri modülleri ile kimlik bilgisi ve üyelik köprüleri gereklidir. Bu klasörü doğrudan çalıştırmak onları yeniden kurmaz.

## Kayıtlar ve korumalar

Yeni kayıtlar `/var/lib/jellypanel-control/control.sqlite3` içinde tutulur: ölçümler ve aşama kayıtları 8 gün, yedek/çözülmüş olay geçmişi 90 gün, yönetim kaydı 180 gün. Açık olaylar silinmez. Dizin 0700, veritabanı 0600; web kullanıcısı doğrudan okuyamaz. Yeni yerel kayıtların mevcut dış yedek kapsamına kendiliğinden dahil olduğu varsayılmaz.

Özel JSON uçları `/dashboard/control/{summary,incidents,resources,akis,backups,audit,maintenance}` yönetici oturumu gerektirir. Değişiklikler JSON `POST /dashboard/control/action` üzerinden, aynı kaynak denetimiyle yapılır. Aktör istemciden alınmaz. Bakım kayıtları ve bildirim göndericileri aynı SQLite kaydını okur; ayrı bir JSON kopyasının tutarlılığına bağımlılık yoktur.

Yeni işlerin aşama süreleri saklanır; eski toplamlar üyelik ölçüm tablosundan okunur. Artık canlı olmayan eski kuyruk kayıtları etkin iş gibi gösterilmez. Başlangıçtan önceki kaynak veya yedek geçmişi uydurulmaz.

## Doğrulama ve dağıtım

```sh
python -m unittest discover -s tests -p test_control_center.py
python -m unittest discover -s tests -p test_ops_alerts.py
node --check dashboard/ui/control-center.js
```

12 kontrol merkezi ve 19 bildirim testi Windows ile Oracle Linux üzerinde geçti. Bakım kaydı okunamıyorsa bildirimler kesilmez; testler üretim veritabanına bağımlı değildir.

23 Ekim 2026 dağıtımı hash kontrollü yedeklerle yapıldı. Geri dönüş dosyaları `/home/opc/dashboard-20261023/before`, `before-functional-fix`, `before-final-functions`, `before-polish` altındadır. Yalnızca dashboard/yönetim aracısı ve Telegram komut dinleyicisi yeniden başlatıldı; medya uygulamaları yeniden başlatılmadı. Yeni örnekleyicinin bütçesi CPU %10 ve RAM 96 MiB'dir.

Canlı doğrulama; yedi JSON ucunun oturum kontrolünü, hatalı parametreleri, çapraz kaynak reddini, bakım kapsamını/bitirmeyi, oturumdan alınan aktörü ve mevcut üyelik uçlarında başarısız işlemin kaydını kapsadı. Doğrulama amaçlı kısa bakım başlatılıp bitirildi; gerçek üyeler değiştirilmedi. Kontrol amacıyla reddedilen üyelik isteği yönetim geçmişinde gerçek bir başarısız doğrulama kaydı olarak kalır. Arayüz masaüstü ve 390 px mobilde, açık/koyu temada incelendi.

Kanıtlar yerel geliştirme dizinindeki `artifacts/dashboard-live-proof.json`, `artifacts/dashboard-visual-proof.json` ve `.impeccable/review/dashboard/` içindedir; oturum veya parola içermez ve depoya eklenmez.
