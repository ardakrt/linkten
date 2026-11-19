<strong>Türkçe</strong> · [English](README.en.md)

# Sunucu bildirimleri

## Klasör yapısı

- `ops/akis/`: Akış yedekleme (`backup_akis.py`, `akis-restore`, `restore.md`), sağlık kontrolü (`healthcheck_akis.py`), Telegram (`/durum` botu `telegram_ops.py` ve `ops_alerts.py`), üyelik sarmalayıcısı (`akis-members`) ve `install_ops.sh`.
- `ops/jellyfin/`: Jellyfin indeksleme, Canlı TV, Xtream artımlı eşitleme, TMDB araştırma/görsel tamamlama ve kurucu (`install_*.py`) betikleri.
- `ops/infra/`: Nginx (`nginx-*.conf*`), WireGuard (`wg-easy-netfilter.conf`) ve dashboard systemd credential/state yapılandırmaları.

Mevcut Telegram botuyla ayrıntılı sorun/düzelme mesajları ve özel sohbetten `/durum` sorgusu. Python standart kütüphanesini kullanır; ek paket veya dışarı açılan port gerekmez.

## Davranış

- `ops_alerts.py` her kontrolü ayrı izler. Yeni hata ve önem değişimi, başka bir olayın hatırlatma süresini beklemez. Aynı olayın hatırlatması varsayılan altı saattir; değişen sayısal ölçümler tek başına bildirim üretmez.
- Mesajlar önem, ilk tespit, geçen süre, art arda kontrol sayısı, son sağlıklı kontrol, bulgu ve dashboard bağlantısını içerir. Düzelme mesajında ilk sağlıklı tespit ve kesinti süresi bulunur. Saatler TSİ'dir.
- Eşikler korunur: sunucu izleyicisinde Jellyfin/Drive üç, disk/yedekler bir ardışık kontrol; Akış'ta bir kontrol. Kontroller beş dakika aralıklıdır. Aynı disk uyarısını iki izleyici birden göndermez.
- Telegram kabul etmeden olay teslim edilmiş sayılmaz. Başarısız gönderim sonraki çalışmada tekrar denenir. Her teslimden sonra kayıt yazılır; süreç yarıda kesilirse önceki başarılı gönderimler korunur. Ağ zaman aşımında Telegram'ın mesajı alıp almadığı belirsiz kalabilir; tam bir kere teslim garantisi yoktur.
- `telegram_ops.py` yalnızca yapılandırılmış özel sohbet ve sahibi için `/durum` kabul eder. Diğer kullanıcılar/gruplar, botlar ve üç dakikadan eski komutlar yanıtlanmaz. Komut servisleri başlatmaz, dosya silmez veya shell çalıştırmaz.
- Durum raporu son izleme kayıtları, RAM, yük ortalaması ve çalışma süresini içerir. On beş dakikadan eski kayıt açıkça işaretlenir. Sorgu yeni platform indirmesi veya ağır Drive taraması başlatmaz.

## Dosyalar ve kurulum

Çalışma dizini `/opt/akis-ops`; özel yapılandırma `/etc/jellypanel/telegram-alerts.env`. Mevcut `TELEGRAM_BOT_TOKEN` korunur. `TELEGRAM_CHAT_ID` ve `TELEGRAM_OWNER_ID` isteğe bağlıdır; bu kişisel sunucunun mevcut özel sohbeti varsayılandır. Grup sohbeti desteklenmez. Anahtarları depoya veya loglara koymayın.

`install_ops.sh` Akış dosyalarını ve komut servisini yerleştirir; `jellypanel-monitor.py` mevcut sunucu izleyicisinin kaynak kopyasıdır ve otomatik üzerine yazılmaz. Başka sunucuda yolları/servisleri ve mevcut izleyiciyle farkları inceleyin. Disk koruma ve Drive kontrol kodunu koruyun. Dağıtımdan önce dosya hash'lerini doğrulayın, yedekleyin, yalnızca kontrol zamanlayıcılarını kısa süre durdurup çalışan kontrollerin bitmesini bekleyin. Uygulama servislerini yeniden başlatmak gerekmez.

```sh
sudo python3 /opt/akis-ops/telegram_ops.py --preflight
sudo systemctl enable --now akis-telegram.service
sudo journalctl -u akis-telegram -n 30
```

Mevcut webhook varsa değiştirilmez. Başka bir long-poll tüketicisi varsa HTTP 409 ile komut servisi durur; iki tüketici birlikte çalıştırılmamalıdır. Telegram komut menüsüne `/durum` yalnızca yetkili sohbet kapsamında eklenir, mevcut diğer komutlar korunur.

Kayıtlar: `/var/lib/jellypanel-monitor/alerts-v2.json`, `/var/lib/akis-ops/alerts-v2.json`, `/var/lib/akis-telegram/state.json`. Dosyalar 0600 izinlidir. Eski kontrol ve yedek kayıtları korunur.

## Jellyfin yeni sezon doğrulaması

`jellyfin_index.py`, Xtream'ın oluşturduğu STRM yollarını Jellyfin veritabanında salt okunur olarak doğrular. HTTP 204 yalnızca isteğin kabulüdür. Yeni sezon henüz tanınmıyorsa mevcut dizi; sezon tanınıyorsa ilgili sezon, resimleri veya elle girilen bilgileri değiştirmeden hedefli yenilenir. Kayıtlar oluşmadan bekleyen liste silinmez.

`media-index-repair.timer` iki dakikada bir kontrol eder. Hedefli yenilemeden sonra hâlâ eksik varsa genel tarama güvenlik adımı vardır: mevcut taramayı çoğaltmaz, bir saatlik bekleme uygular, etkin oynatmada veya 5 GiB altında boş alanda erteler. Jellyfin'i otomatik yeniden başlatmaz. Takılmış bir Jellyfin kuyruğu için gönderilen yeni bir HTTP isteği de sonuç garantisi değildir; durum dosyası doğrulanmamış işleri tamamlandı göstermez.

`install_index_guard.py --expected-sha256 HASH` mevcut köprüyü hash denetimi ve `/opt/jellyfin/maintenance-backups/index-guard-*` yedeğiyle günceller. Yapımcı bekleyen yolları ağ çağrılarından önce diske yazar; yapımcı ve doğrulayıcı aynı kilidi kullanır. Oracle SELinux dosya etiketleri korunur. Geri dönüş: yeni timer'ı durdurup devre dışı bırakın, yedekteki `xtream-sync.py` ve `resume_after_scan.py` dosyalarını geri koyun; Jellyfin veritabanına yazılmaz.

11 test Windows ve Oracle Linux üzerinde geçti (`test_jellyfin_index.py`). 23 Ekim canlı örneğinde Çekiç ve Gül 4. sezonun 8 bölümü ana kullanıcı API'sinde doğrulandı; alternatif kaynakta da 8 bölüm veritabanına işlendi. Önceden kalan diğer eksik işler bekleyen listede tutulur. Olay sırasında iptalde takılan Jellyfin kuyruğu, etkin oynatma yokken bir kez yeniden başlatıldı; Minecraft ve Akış yeniden başlatılmadı.

## Yeni bölümlerin TMDB görselleri

`tmdb_episode_refresh.py`, eşleşmesi tamamlanmış dizilerin bölüm envanterini izler. Yeni sezon veya bölüm, dizinin eski `done` kaydına takılmaz. Değişmemiş eski diziler yeniden indirilmez; değişen sezonlar ve bekleyen eksikler işlenir. Yeni eşleşen diziler için de aynı iş akışı çalışır.

Eksik sezon afişleri ve bölüm kareleri Jellyfin'in görsel API'siyle yüklenir, ardından kayıtları doğrulanır. Mevcut görseller, başlıklar ve açıklamalar korunur; yalnızca eksik NFO alanları doldurulur. İndirici yalnızca HTTPS `image.tmdb.org` adreslerini kabul eder; dizi başına bir geçişte en fazla 16 eksik görsel indirilir. Eksik indeks/indirme işleri sonraki geçişlerde, TMDB'de bulunmayan kareler günlük yeniden kontrol edilir. İşçi mevcut yük/disk korumalarını kullanır ve tek metadata durum yazıcısı olmaya devam eder.

`install_episode_artwork.py --expected-sha256 HASH` mevcut işçiyi yedekleyip dar kapsamlı günceller; yalnızca TMDB işçisi yeniden başlar. Geri dönüş için işçiyi durdurun, `/opt/jellyfin/maintenance-backups/episode-artwork-*` altındaki `tmdb-metadata.py` dosyasını geri koyup yeniden başlatın. Yardımcı dosya kullanılmadan kalabilir; kullanıcı hesapları değiştirilmez ve medya veritabanı dosyasına doğrudan yazılmaz.

6 test Windows ve Oracle Linux üzerinde geçti (`test_episode_artwork.py`). Canlı Çekiç ve Gül 4. sezon örneğinde sezon afişi ile 6 bölüm karesi doğrulandı; altı görsel HTTP 200 ve JPEG döndürdü. TMDB'de 2. ve 3. bölüm için kare bulunmadığından bunlar kaynak eksiği olarak kaydedildi, başarılı indirme sayılmadı.

## Artımlı kaynak kontrolü

`xtream-incremental.timer` 15 dakikada bir yalnızca Xtream dizi listesini karşılaştırır. Yeni kimlik veya değişen `last_modified` varsa ilgili dizinin bölüm listesini alıp mevcut içe aktarıcıyla eksik STRM/NFO dosyalarını ekler. Değişmeyen katalog için bölüm ayrıntısı, görsel indirmesi veya Jellyfin taraması istenmez. Kaynak kontrolü ile Jellyfin'in iki dakikalık indeks doğrulaması farklı işlerdir.

Her tur en fazla dört dizi ayrıntısı işler; kalan değişiklikler sonraki turlarda yeniden seçilir. Sonuç vermeyen ayrıntılar 30 dakika ertelenir, önceki kayıtlar korunur. Kaynak zaman damgasını doğru güncellemiyorsa anlık tespit garantisi yoktur; değişiklik yokken en fazla altı saatte bir tek eski kayıt ayrıca denetlenir. Bu denetim tüm arşivi dolaşan bir bölüm taraması değildir.

Mevcut altı saatlik film/dizi bakım işi korunur. Eski iş, yeni kontrol ve görsel tamamlama köprüsü aynı `xtream-sync.lock` kilidini kullanır. Her biten dizi, ağ bildiriminden önce diske ve indeks kuyruğuna yazılır. Yeni servis CPU %20, RAM 256 MiB ve sekiz dakika çalışma sınırıyla kısıtlıdır. Oturumları veya Jellyfin/Minecraft/Akış servislerini yeniden başlatmaz.

`install_xtream_incremental.py --expected-sync-sha256 HASH` mevcut içe aktarıcıyı değiştirmeden kurar. Durum: `/opt/jellyfin/xtream-incremental-status.json`; kayıtlar: `journalctl -u xtream-incremental.service`. Geri dönüş: yeni timer'ı durdurup devre dışı bırakın; altı saatlik iş çalışmaya devam eder. 8 test Windows ve Oracle Linux üzerinde geçti (`test_xtream_incremental.py`).

## Doğrulama ve geri dönüş

```sh
python -m unittest discover -s tests/ops -p test_ops_alerts.py
```

Testler olay değişimleri, teslim hatası, süreç kesintisi, eski kayıt ve yetkisiz komutları kapsar. Canlı sunucuda gerçek durum raporunun Telegram tarafından kabul edilmesi ve poller ilerlemesi ayrıca doğrulanır; kullanıcıdan gerçek bir `/durum` mesajı gelmeden bu kullanıcı etkileşimi test edilmiş sayılmaz.

23 Ekim 2026 dağıtım yedekleri `/home/opc/akis-notifications-20261023/before-retry1` altındadır. Geri dönüşte komut servisini durdurup devre dışı bırakın; kontrol zamanlayıcılarını kısa süre durdurup yedekteki izleyici/sağlık dosyalarını geri koyun, ardından zamanlayıcıları eski durumlarına getirin. Yeni olay kayıtlarını silmek gerekmez; eski sürüm onları kullanmaz. Jellyfin, Minecraft ve Akış servisleri yeniden başlatılmaz.

## Paralel TMDB araştırması

`ai_tmdb.py`, Oracle araştırma çalışanının kaynak kopyasıdır. Tek koordinatör en fazla iki başlığı paralel araştırır, sonuçları başlık kimliğiyle kaydeder ve mevcut metadata uygulama kuyruğuna sırayla kabul eder. Başlık tamamlanmadan kalıcı kuyruktan çıkarılmaz; kesinti veya uygulama hatasından sonra kaydedilen sonuç yeniden kullanılır. Süreç kilidi ikinci bir koordinatörü engeller. Durdurma, yeni iş almadan devam eden sonuçları kaydeder; başarısız başlıklar devam ettirilebilir. Mevcut sağlayıcı hız/kota sınırları, sıkı ad/yıl/tür eşleşmesi, yedekleme ve 8 GiB boş alan koruması korunur. Başlık başına sabit sekiz saniye bekleme kaldırılmıştır. Jellyfin metadata yazımları paralelleştirilmez; ortak API sınırları altında sabit hızlanma garantisi yoktur.

Yalıtılmış testler: `python -m unittest discover -s tests/ops -p test_tmdb_parallel.py`. Üretim bağımlılıkları (`tmdb_review`, `ai_provider`) ve kimlik bilgileri sunucuda kalır; bu modülle dağıtılmaz.

### AI karar akışı (v2)

Ana işlem artık yalnız öneri üretmek yerine araştırır ve uygular. Başarılı araştırmada sıkı eşleşme kontrolünü geçen sonuç mevcut tek uygulama kuyruğuna gönderilir; eşleşmeyen ve belirsiz sonuçlar nedenleriyle kalıcı `skipped` kararı alır. AI/TMDB bağlantı hataları ayrılma sayılmaz, devam ettirilebilir işi duraklatır. Kaynak parmak izi (tür, normalize ad, yıl), aynı kaynak farklı kimlikle yeniden oluşsa da kararı korur. Yalnız açık bir elle yeniden inceleme kararı bunu geçersiz kılar. Uygulama hataları ayrı teknik hata kategorisindedir; kullanıcının önceki 23 ayırma kararı korunur.

Paneldeki beş sayaç güncel kararlardan hesaplanır: bekleyen, uygulama bekleyen (araştırılmış ve yer bekleyenler dahil), gerçekten uygulanmış, kalıcı ayrılmış, teknik hata. Geçmiş `auto_queued` işaretleri canlı kuyruk sayısı değildir. Sayaçlar kataloğu, ilerleme mevcut araştırma grubunu kapsar. Yeni uygun başlıklar on başlık birikmesi beklenmeden beş dakikada bir kontrol edilir. Kuyrukta yer açıldıkça kaydedilmiş uygun sonuçlar aktarılır; mevcut metadata işleyicisinin oynatma/kütüphane taraması/yedek korumaları devam eder. Araştırma bitmişken uygulama bu nedenle bekleyebilir. Linux'ta 23 akış/koordinatör testi çalışır; gerçek dosya süreç kilidi testi Windows'ta atlanır. Canlı geçiş 68 uygulanmış kaydı korudu ve kalan uygun olmayanları kalıcı ayrılanlar listesine taşıdı.

### WireGuard netfilter ön kontrolü

WG-Easy kendi ağ alanında eski iptables tablolarını kullanıyor. Sunucu açıldıktan sonra `iptable_nat`/filter/mangle modülleri yüklenmediğinde `Table does not exist` hatası ve yeniden başlatma döngüsü oluştu; konteynerde ana sunucunun `/lib/modules` dizini bulunmadığından bunları kendisi yükleyemedi. `ops/infra/wg-easy-netfilter.conf`, `/etc/systemd/system/wg-easy.service.d/10-netfilter.conf` olarak kurulur ve mevcut VPN komutundan önce gerekli modülleri yükler. Kimlik bilgilerini, güvenlik duvarı politikalarını veya konteyner argümanlarını değiştirmez. Canlı düzeltmede arayüz dinleme portu, mevcut NAT kuralı, panel HTTP 200 ve sabit yeniden başlatma sayacı kontrol edildi; gerçek uzak istemci tüneli denenmedi.

### Cihazların kullandığı görselleri önceden hazırlama

28 Ekim bölüm/sezon güncellemesi: AIOStreams'in `maxWidth=400/640&quality=90` bölüm ve `maxWidth=120/160/240&quality=90` sezon istekleri doğrudan hazırlanır; arka plan yolu `/Backdrop/0` ile eşleşir. Son açılan en fazla dört dizinin sezonları ve mevcut sezonundan 48'e kadar bölüm kuyruğa eklenir. API'nin karışık kimlik sırası, son görüntüleme önceliğini bozmaz. `--series KIMLIK` belirli bir diziyi, sezonlarını ve ilk 48 bölümünü diğer içerikleri seçmeden hazırlar. Seçim 320 içerik, 48 API okuması ve 25 saniyeyle sınırlıdır. Yavaş ilk Drive okumasındaki zaman aşımı beş dakika sonra yeniden denenir; bu istek hazır sayılmaz. Bir dizinin seçilmesi tüm varyantların o anda hazır olduğunu göstermez.

Son görüntülenen içerikler de mevcut, sorgu parametresi içermeyen güvenli Nginx kaydından en fazla 32 içerik kimliği okunarak önceliklendirilir. Kullanıcı kimlik bilgileri ve istek başlıkları kayda veya hazırlama planına eklenmez.

`artwork_hotset.py`, etkin kullanıcıların izlemeye devam ve sıradaki bölümlerini, son eklenenleri ve ilgili dizi/sezonları seçer. Sezon veya bölüm numarasıyla sınırlanmaz. Sunucunun gerçek görsel isteklerinde kullanılan boyutları JPEG ve WebP olarak Jellyfin'in mevcut yerel görsel önbelleğine hazırlar. Orijinal görsellere, metadata kayıtlarına veya medya dosyalarına yazmaz; Nginx yetkilendirme ve cache anahtarlarını değiştirmez. Eski 300 piksel afiş hazırlayıcısı arşiv için çalışmayı sürdürür; ortak kilit iki hazırlayıcının aynı anda yük oluşturmasını engeller.

Yeni işçi mevcut `jellyfin-artwork-warm.service` altında beş dakikada bir, en fazla 160 istek ve yaklaşık 145 saniyelik turlarla çalışır. Günlük sınır 6.000 istektir. Etkin oynatmada, yük ortalaması 1,5 üzerinde, kullanılabilir RAM 2.500 MiB altında veya disk boşluğu 20 GiB altında olduğunda bekler. Jellyfin görsel önbelleği 8 GiB olduğunda da yeni hazırlama durur; bu sınır istemcilerin kendi isteklerini engellemez veya eski görselleri silmez. Görsel etiketi değiştiğinde yeniden hazırlanır, değişmeyenler yedi gün sonra yeniden kontrol edilir. Hatalı indirme hazır sayılmaz; 404 bir gün, diğer hatalar altı saat ertelenir. Durum ve günlük bütçe yeniden başlatmalardan sonra korunur.

`python3 artwork_hotset.py --preflight` yetki ve korumaları; `--plan` yalnız seçilecek işleri denetler. Anahtar mevcut `/var/lib/jellyfin-artwork-warm/api-token` dosyasında kalır. Durum `/var/lib/jellyfin-artwork-warm/status.json`, yeni ilerleme veritabanı `hotset-v2.sqlite3` dosyasındadır. Test: `python -m unittest discover -s tests/ops -p test_artwork_hotset.py`.

`install_artwork_hotset.py` kaynak ve mevcut dosya hash'lerini doğrular, yalnız ilgili zamanlayıcıyı durdurur, çalışan tur varsa kurulumu reddeder ve `/opt/jellyfin/maintenance-backups/artwork-hotset-*` altında geri dönüş kopyaları oluşturur. Jellyfin, Drive bağlantısı, Minecraft ve Akış yeniden başlatılmaz. Geri dönüşte yalnız görsel hazırlama zamanlayıcısını durdurup çalışan turun bitmesini bekleyin; yedekteki `jellyfin-artwork-warm.py` dosyasını `/usr/local/sbin/` altına, `timer-override.conf` dosyasını `/etc/systemd/system/jellyfin-artwork-warm.timer.d/override.conf` üzerine geri koyun, dosya etiketlerini düzeltin, `systemctl daemon-reload` çalıştırıp zamanlayıcıyı yeniden başlatın. Yeni ilerleme veritabanının kalması eski sürümü etkilemez.

### Bölüm ve sezon kaynaklarını yerelde hazır tutma

`episode_source_cache.py`, Jellyfin veritabanını salt okunur açıp bölüm ve sezonların mevcut ana görsel yollarını toplar. Yalnız izinli metadata kütüphanesi altındaki JPEG/PNG/WebP dosyalarını mevcut Drive bağlantısı üzerinden okur; bu normal okumalar rclone'un yerel disk önbelleğini doldurur. Orijinallere, Jellyfin veritabanına veya rclone'un iç kayıtlarına yazmaz, ikinci bir Drive bağlantısı açmaz. Böylece farklı bir görsel boyutu ilk kez istendiğinde de kaynak dosyanın ağdan beklenmesi azaltılır.

Yeni `jellyfin-episode-source-cache.timer` beş dakikada bir, boyut hazırlayıcısından iki dakika sonra çalışır; ortak kilit eşzamanlı hazırlamayı engeller. En fazla 120 dosya/145 saniye, günde 20.000 okuma, dosya başına 6 MiB ve tur başına 64 MiB sınırı vardır. Her okuma ayrı süreçte on saniyeyle sınırlanır. Oynatma, 1,5 yük, 2.500 MiB kullanılabilir RAM ve 20 GiB boş alan korumaları korunur; mevcut VFS önbelleğinin toplam disk kullanımı 7 GiB'a ulaşırsa hazırlama durur. Mevcut 8 GiB/yedi günlük rclone ayarları değiştirilmez. Başarılı kaynaklar beş günde yeniden okunur; revizyon değişirse hemen yeniden seçilebilir. Son eklenenlerle kalıcı imleçli arşiv taraması birlikte işlenir; tüm katalog ilk turda hazır sayılmaz.

İlerleme ve durum `/var/lib/jellyfin-episode-source-cache/` altındadır; yalnız bu özel dizine yazılır. `--preflight` korumaları, `--plan` uygun kaynak sayısını gösterir; `--max-files 8` küçük bir deneme turudur. Testler: `python -m unittest discover -s tests/ops -p test_episode_source_cache.py`. Kurulum `ops/jellyfin/install_episode_source_cache.py --source-sha256 HASH` ile, servis dosyaları mevcut değilse yapılır ve bakım yedeğine manifest eklenir. Geri dönüş için yalnız yeni timer'ı durdurup devre dışı bırakın ve çalışan turun bitmesini bekleyin; uygulamalar ve mevcut yerel önbellek çalışmaya devam eder.
