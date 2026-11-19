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
python -m unittest discover -s tests/dashboard -p test_assistant_dialogue.py
```

14 yalıtılmış test Windows ve Oracle Linux üzerinde geçti. Kimlik doğrulamalı canlı API sohbetinde aynı oturumda selamlaşma, dizi sorgusu, 5./4. sezon devam soruları, iki adaydan ikinciyi seçme ve yedek konusuna geçiş kontrol edildi. Açıkça yazılan başlık ve sezon numarası modelin tahmininden önceliklidir. Bu, tarayıcı arayüzü testi değildir.

`install_assistant_dialogue.py --expected-sha256 HASH`, kaynakları doğrular ve mevcut asistanı/yüklenmiş bağlam yardımcısını `/opt/jellyfin/maintenance-backups/assistant-dialogue-*` altına yedekler. Yalnız dashboard/yönetim aracı yeniden yüklenir; giriş ucunun hazır olması beklenir. Başlatma veya hazırlık kontrolü başarısızsa önceki kaynaklar geri yüklenir. Kaynak dosyaları anahtar içermez ve her iki süreç tarafından okunabilmesi için 0644'tür.

## Çalışan yapı

### Asistan görünümü ve düğme konumu

Sidebar'daki **Asistan** (mobilde **Diğer → Asistan**) aynı sohbeti geniş çalışma alanında açar. **Genişlet/Küçült** geçişi mevcut mesajları, tercihleri, onay kartlarını ve devam eden isteği korur; ikinci sohbet paneli veya istek oluşturmaz. **Asistan işlemleri** eski işlem geçmişi ekranıdır ve ayrı kalır.

Yüzen düğme fare/dokunmatik pointer olaylarıyla sürüklenebilir. Altı piksellik hareket eşiği tıklama ile taşımayı ayırır; sürüklemeyi bırakmak sohbeti açmaz. Konum `localStorage` içinde bu tarayıcıya özgü, ekran boyutuna oranlı saklanır; pencere/klavye boyutu değişince görünür alana sınırlandırılır. Klavyede düğmeye odaklanıp **Alt + oklar** ile taşıyabilir, **Alt + Home** ile varsayılan konuma dönebilirsin. Açılan küçük pencere düğmeye yakın, ekran içinde yerleşir. Düğmenin konumunu kaydetmek sohbet metnini kalıcılaştırmaz.

Canlı tarayıcı doğrulaması: sürüklemede yanlış tıklama olmaması, yenilemede konumun korunması, 390px görünümde sınırlar, klavye sıfırlama, sidebar/mobil menü, aynı konuşmayla genişletme/küçültme, yanıt devam ederken geçiş ve açık/koyu tema. Tek `panel-chat` öğesi ve tek kullanıcı isteği kaldığı denetlendi; JavaScript sözdizimi ve tarayıcı hata kayıtları kontrol edildi. Bu kontroller fiziksel iPhone dokunma testi değildir.

### Asistanın ek araçları

- **Teşhis:** `diagnose`, platformun son 12 örneğindeki tamamlanmış işlerin toplam/aşama sürelerini ve son izleme olaylarını okur. Eksik süre tahmin edilmez; farklı video/kaliteler karşılaştırmalı performans testi sayılmaz. Gerekirse mevcut `logs` aracıyla günlükler ayrıca okunur. Yetersiz ölçümden “tıkanıklık yok” sonucu çıkarılmaz.
- **Katalog ayrıntıları:** `library_recent` ana kütüphanelerin indeks oluşturulma sırasını gösterir. `library_details` son indekslenmiş bölüm numarasını ve mevcut sezon/bölüm numaraları arasındaki boşlukları gösterir. Yayımlanmış tam bölüm listesiyle eşitleme veya oynatma testi değildir.
- **Değişiklikler:** `changes`, son 24 saatin kaydedilmiş başlayan/düzelen olaylarını ve gözlem başladıktan sonra ilk kez görülen başlıkları karşılaştırır. İlk katalog fotoğrafındaki mevcut içerikler yeni sayılmaz; kalite kopyaları yeni başlık sayılmaz. Katalog beş dakikada bir gözlenir. Önceki tarihler için geçmiş üretilmez.
- **İlgili yere gitme:** Yanıtın altında izin verilen dashboard bölümleri ve doğrulanmış Jellyfin öğe kimlikleriyle sabit alan adına bağlantılar bulunur. Model serbest URL üretemez.
- **İş takibi:** Kabul edilen yedek, eşitleme, metadata/izleme işi ve onaylanan kütüphane taraması kalıcı gözlem listesine alınır. Dakikalık gözlemci yeni çalıştırma/bitiş kanıtı arar; önceki başarılı sonucu yeni işin başarısı saymaz. Başarı/hata/belirsiz sonuç ayrıdır; altı saat içinde doğrulanmayan iş başarılı sayılmaz. Tarayıcı kapalıyken gözlem sürer, açılınca sonuç listesi görünür; açık sohbet 15 saniyede bir yenilenip bitişte yerel bildirim gösterir. Bu özellik yeni Telegram veya tarayıcı push aboneliği oluşturmaz.
- **Tercihler:** Asistan içindeki açılır alandan kısa/ayrıntılı yanıt tercihi ve isteğe bağlı varsayılan dizi kaydedilebilir, görüntülenebilir ve silinebilir. Bunlar açık seçimle yönetici hesabına bağlıdır. Sohbet metni kalıcı tercih kaydına yazılmaz; tercih hiçbir değişiklik yetkisi vermez. Kanıttan biçimlendirilen operasyon özetleri sabit kısa biçimi korur.
- **Kaynak/zaman:** Her araç sonucu için kontrol zamanı, kaynak ve veri alınamadı durumu gösterilir. Tarihler Türkiye saatindedir; geçmiş bir kayıt bugün kontrol edildi diye olayın bugün gerçekleştiği iddia edilmez.

Bu araçların operasyon özetleri modelin serbest metninden değil, ilgili yapılandırılmış sonuçtan üretilir. Mevcut katalog/sohbet korumaları sürer. Tercih ve takip sorguları aynı kimlik doğrulamalı, aynı kaynak kontrollü `POST /dashboard/api/chat` üzerinde `mode` alanıyla çalışır. Yönetici adı HTTP oturumundan alınır; istemcinin `_actor` alanı ezilir. RPC izinleri genişletilmez.

`assistant_features.py` verileri `/var/lib/jellypanel-assistant/assistant.sqlite3` içinde tutar: dizin 0700, veritabanı 0600. Biten iş kayıtları 30 gün sonra temizlenir; tercihler silinene kadar tutulur. Yeni verinin dış yedek kapsamına dahil olduğu varsayılmaz. `jellypanel-assistant.timer` dakikalık, yalnız okuyan gözlemciyi çalıştırır; yeni medya/yedek işi başlatmaz. CPU bütçesi %10, bellek sınırı 128 MiB'dir.

`install_assistant_features.py`, yanındaki `expected.json` dosyasında her hedef için beklenen SHA-256 (yeni dosya için null) ister. Kaynakları doğrular, değişen hedefi ezmez, `/opt/jellyfin/maintenance-backups/assistant-suite-*` altına yedekler. Dashboard/yönetim aracısı yeniden başlar; hazır olma ve gözlemci çalışması başarısızsa kaynaklar geri alınır. Minecraft/Jellyfin/Akış yeniden başlatılmaz. Kalıcı yeni kayıtlar geri dönüşte silinmez.

Doğrulama: `test_assistant_dialogue.py`, `test_assistant_features.py`, `test_library_catalog.py` toplam 34 test; Windows ve Oracle Linux. Kimlik doğrulamalı canlı testler beş yeni okuma aracını, tercihleri kaydetme/silme, geçersiz parametre/çapraz kaynak reddini ve gerçek izleme işinin bitiş takibini kapsar. Tercihler ve kaynak/bağlantı gösterimi masaüstü ve 390px tarayıcı görünümünde kontrol edildi. Uzun süreli yük testi yapılmadı.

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
python -m unittest discover -s tests/dashboard -p test_control_center.py
python -m unittest discover -s tests/ops -p test_ops_alerts.py
node --check dashboard/ui/control-center.js
```

12 kontrol merkezi ve 19 bildirim testi Windows ile Oracle Linux üzerinde geçti. Bakım kaydı okunamıyorsa bildirimler kesilmez; testler üretim veritabanına bağımlı değildir.

23 Ekim 2026 dağıtımı hash kontrollü yedeklerle yapıldı. Geri dönüş dosyaları `/home/opc/dashboard-20261023/before`, `before-functional-fix`, `before-final-functions`, `before-polish` altındadır. Yalnızca dashboard/yönetim aracısı ve Telegram komut dinleyicisi yeniden başlatıldı; medya uygulamaları yeniden başlatılmadı. Yeni örnekleyicinin bütçesi CPU %10 ve RAM 96 MiB'dir.

Canlı doğrulama; yedi JSON ucunun oturum kontrolünü, hatalı parametreleri, çapraz kaynak reddini, bakım kapsamını/bitirmeyi, oturumdan alınan aktörü ve mevcut üyelik uçlarında başarısız işlemin kaydını kapsadı. Doğrulama amaçlı kısa bakım başlatılıp bitirildi; gerçek üyeler değiştirilmedi. Kontrol amacıyla reddedilen üyelik isteği yönetim geçmişinde gerçek bir başarısız doğrulama kaydı olarak kalır. Arayüz masaüstü ve 390 px mobilde, açık/koyu temada incelendi.

Kanıtlar yerel geliştirme dizinindeki `artifacts/dashboard-live-proof.json`, `artifacts/dashboard-visual-proof.json` ve `.impeccable/review/dashboard/` içindedir; oturum veya parola içermez ve depoya eklenmez.

## Arama, servis haritası ve kişisel ana sayfa

Genel arama (`Ctrl/⌘ K`), dizi/film kataloğu, üyeler, indirme işleri, servisler ve olay kayıtlarını salt okunur sorgular. Sorgu 2–120 karakterdir; kapsam ve sonuç sınırları arayüzde açıklanır. Okunamayan kaynak, eşleşme bulunamadı olarak gösterilmez. Üye parolaları, oturumlar ve kaynak video adresleri sonuçlara alınmaz. Yeni uçlar `/dashboard/control/{search,service-map,disk-forecast}` mevcut yönetici oturumunu gerektirir; yeni yönetim yetkisi eklenmez.

Servis haritası sekiz sabit servisin gerçek durumunu, tanımlı uygulama veri akışıyla birlikte gösterir. Canlı ağ keşfi veya tüm systemd bağımlılıklarının gösterimi değildir. Düğüm seçimi olası etkiyi açıklar; bir servisin bozuk olması bağlı servislerin bozuk olduğunu kanıtlamaz. Minecraft bu web akışından bağımsız gösterilir.

Disk tahmini mevcut örnekleyicinin son sekiz günlük kayıtlarını saatlik toplar; yeni arka plan taraması oluşturmaz. En az 24 saatlik, 24 noktalı ve %70 kapsamlı güncel geçmiş gerekir. 90 dakikadan eski son ölçüm, %2 kapasite değişimi veya tutarsız büyümede tarih verilmez. Doğrusal eğilim yalnızca yeterli büyüme ve R² ≥ 0,5 durumunda %90/tam doluluk için koşullu süre üretir. Gelecekteki indirmeler ve temizlikler bilinmez. Mevcut üretim geçmişi henüz kısa olduğundan ilk doğrulamada tarih hesaplanmadı.

Ana sayfa bölümleri gizlenebilir, yukarı/aşağı taşınabilir ve sabit hedeflerden kısayollar seçilebilir. Sağlık uyarıları her zaman görünür. Tercihler `jellypanel.home.v1` anahtarıyla yalnız bu tarayıcıda saklanır; varsayılan düzene dönülebilir. Sidebar dört ana giriş ve Medya / Sunucu / Kayıtlar gruplarına ayrılmıştır. Mobilde dört hedef ve Diğer menüsü korunur.

24 Ekim doğrulaması: sekiz keşif testi ve 12 kontrol merkezi testi Windows/Oracle Linux üzerinde geçti. Kimliksiz erişim reddi, geçersiz arama parametreleri, güvenli sonuç alanları ve gerçek servis durumları canlı API üzerinden kontrol edildi. Masaüstü ve 390 px tarayıcı görünümünde menü, açık/koyu tema ve yenileme sonrası ana sayfa tercihlerinin korunması incelendi; fiziksel iPhone testi yapılmadı. Dağıtım yalnız dashboard ve yetkili aracıyı yeniden yükledi. Yeni modül sunucuda `/opt/jellypanel-web/dashboard_discovery.py` konumundadır.

## Jellyfin medya kontrolleri

Kütüphane ekranındaki **Sezon ve bölüm kontrolü** tek dizinin kaynak dosyaları ile Jellyfin indeksini karşılaştırır. Sezon afişi, bölüm görseli, genel bölüm adı ve TMDB kimliği ayrı değerlendirilir. Kaynak okunamadığında veya indeks/kapsam sınırlı olduğunda eksik dosya hükmü verilmez. Kaynak taraması 10.000 dizin girdisi, 1.000 klasör ve iki saniye ile; Jellyfin sorgusu 5.000 çocuk kayıtla sınırlıdır. TMDB'deki yayımlanmış tam bölüm listesini veya video oynatılabilirliğini doğrulamaz; hiçbir medya dosyasını değiştirmez.

Mevcut Nginx afiş önbelleği 2 GiB olarak korunur. `proxy_cache_path` için `min_free=5g` eklenmiştir; Nginx sınır aşımında en az kullanılan önbellekleri kademeli temizler. Orijinal Drive görselleri silinmez. Kimlik doğrulaması ve kullanıcıya göre değişen önbellek anahtarı korunur. Panel kullanım ölçümünü en fazla dakikada bir yeniler; bu sunucunun tamamı için disk garantisi değildir. Canlı iki görüntü isteği `MISS → HIT` verdi; farklı istemci/yetki/URL boyutları aynı önbellek girdisi olmak zorunda değildir. [Nginx belgesi](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_cache_path)

Oynatma ekranından aktif içerik veya Jellyfin içerik bağlantısıyla sorun raporu açılır. İçerik ve saat; mevcut oturum bilgileri ve son beş dakikanın içerikle eşleşen en fazla 10 günlük satırıyla ilişkilendirilir. Eşleşen günlük yoksa kök neden bilinmiyor kabul edilir. Anahtarlar ve kaynak URL'leri ayıklanır. Raporlar yönetici oturumuna özeldir; aynı içerik/aktör için 60 saniyede tekrar oluşturulmaz, aktör başına saatte 10 rapor sınırı vardır. Yerel kayıt `/var/lib/jellypanel-control/media-care.sqlite3` (0600), saklama 90 gündür. Çözüldü işareti operatör kararıdır; otomatik oynatma testi sayılmaz. Asistan `media_reports` salt okunur aracıyla son beş raporu okuyabilir.

Sunucuda `media_care.py` ve `assistant_media.py` `/opt/jellypanel-web/` altında bulunur. Mevcut `/opt/jellyfin/panel_chat.py` sonunda `assistant_media.register(globals(), context, insights)` çağrısıyla yalnız rapor okuma aracı kaydedilir. HTTP uçları `/dashboard/control/{library-health,image-cache,media-reports}` ve mevcut aynı-kaynak kontrollü `control/action` kullanılır; aktör istemciden alınmaz. Yeni sidebar sekmesi veya sürekli arka plan taraması eklenmez.

Doğrulama: 11 medya ve 12 kontrol merkezi testi Windows/Oracle Linux üzerinde geçti. Canlı kontroller kaynak–indeks karşılaştırması, gerçek cache HIT, yetkisiz erişimin reddi, kimlik doğrulama, rapor tekrarını önleme ve asistanın raporu okumasını kapsadı. Açılan test raporu gerçek arıza olmadığı belirtilerek kapatıldı. Medya servisleri yeniden başlatılmadan dashboard/aracı yeniden yüklendi ve Nginx yapılandırması doğrulanarak yenilendi.

## Panel oturum güvenliği

Üst çubuktaki kilit düğmesi açık oturumları ve son 30 giriş hareketini gösterir. Tek cihazı, diğer cihazları veya tüm oturumları kapatabilirsin. Panel oturumları en fazla yedi gün geçerlidir; yeniden başlatmada korunur. Yönetici şifre **dosyası** değişince systemd izleyicisi paneli yeniden başlatır; yeni kimlik bilgisiyle açılan güvenlik deposu eski oturumları iptal eder. Bu işlem Jellyfin içindeki bağımsız parola değişikliğini algıladığı iddiasını taşımaz; panelin kullandığı `/opt/jellyfin/admin.pass` dosyası güncellenmelidir.

`panel_security.py` tokenları HMAC özeti olarak `/var/lib/jellypanel-web/security.sqlite3` içinde saklar. Anahtar ve veritabanı 0600, durum dizini 0700'dür. Hatalı giriş kilitleri yeniden başlatmada kaybolmaz; IPv6 adresleri /64 altında gruplanır. Güvenlik hareketleri 30 gün/en fazla 5.000 satır saklanır; şifre ve ham token kaydedilmez. Oturum başına son kullanım en fazla beş dakikada bir güncellenir.

Çerez yolu `/dashboard` ile sınırlıdır; eski `/` çerezi giriş/çıkışta silinir. Çıkış ve oturum iptali POST + tam HTTPS Origin denetimi gerektirir. Yönetim betikleri ve ek stil dosyası oturum gerektirir; giriş sayfasının ortak CSS'i ve PWA tanımları açık kalır. CSP betikleri aynı kaynakla sınırlar; mevcut arayüzün satır içi stilleri korunur. VPN zorunluluğu yoktur.

Dağıtım: `ops/infra/dashboard-security-state.conf` dashboard servis ek yapılandırmasıdır; `ops/infra/dashboard-credentials.{path,service}` şifre dosyası izleyicisidir. Nginx örneği `ops/infra/nginx-dashboard-https.conf.example` içindedir; `/vpn/` üzerindeki politika sıkılaştırılmamıştır. Yeni `panel_security.py` HTTP gateway ile aynı modül dizinine kurulmalıdır. Testler: `tests/dashboard/test_panel_security.py`, `tests/akis/test_session_hardening.py`, `tests/dashboard/test_dashboard_cookies.py` ve `tests/dashboard/test_control_center.py`. Canlı doğrulama yalnız test için açılan oturumun iptalini, yeniden başlatma sonrası oturumun korunmasını ve CSRF/varlık korumalarını kapsar; gerçek kullanıcıların diğer oturumları test amacıyla kapatılmaz.
