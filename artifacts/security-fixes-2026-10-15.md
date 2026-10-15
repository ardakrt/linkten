# Akış güvenlik düzeltmeleri

15 Ekim 2026 · Canlıya uygulandı

## Kapatılan dört bulgu

1. **Hesap üzerinden giriş kilitleme:** E-posta genelindeki kilit yerine IP + e-posta çifti sınırı uygulanıyor. Başarılı giriş ilgili sayacı temizliyor. IP başına sınır korunuyor; aynı anda parola doğrulaması da iki işlemle sınırlandı. Başka IP'nin yanlış denemelerinden sonra doğru giriş testi geçti.
2. **Ortak kuyruk tekelleştirme:** Üye başına aynı anda 4 aktif iş, saatlik 60 kuyruk işlemi ve üyeler arasında sırayla seçim var. İnceleme, toplu ekleme, yeniden deneme ve kalite seçimi aynı kabul kontrolünden geçiyor. Bir üye kotayı doldurduğunda diğer üyenin iş ekleyebildiği test edildi. Bu sınırlar sunucunun bütün olası kötüye kullanımlarını önlediği iddiası değildir.
3. **Erişim iptalinden sonra çalışan işler:** İş başlamadan önce, tekrar denemelerde, çıkarıcı çalışırken yaklaşık saniyede bir ve sonuç kaydedilmeden önce üyelik yetkisi kontrol ediliyor. Yönetici iptal/silme işlemi bekleyen işleri kuyruktan çıkarıyor; çalışan işlere iptal sinyali veriliyor ve süreç grubu durduruluyor.
4. **Silinen üyenin iş kayıtları:** Üye silme ayrı iş veritabanındaki kopyaları da temizliyor. Çalışan işin sonradan kaydı geri yazmasını önleyen silme işareti eklendi. Geçici dosyalar da temizleniyor. İzole testte silme sonrası kayıt kalmadı; çalışan işten tekrar kayıt yazma engellendi.

## Uygulanan ek önlemler

- Dosya tamamlanınca sabit son kullanma zamanı belirleniyor. HEAD, GET ve önbellekten yeniden kullanım bu zamanı uzatmıyor. Süresi dolmuş dosya, temizleyici henüz çalışmasa da indirilemiyor.
- Üye başına 2 GiB geçici dosya kotası var; yeni iş kabulünde ve çalışan indirici sırasında kontrol ediliyor. Mevcut 500 MB dosya sınırı ve sunucuda boş alan koruması korunuyor.
- **Oturumlar** sayfasında açık oturumlar görülebiliyor; tek oturum veya tüm cihazlar kapatılabiliyor. Kalıcı “beni hatırla” oturumları kullanıcının istediği şekilde korunuyor. Başka üyeye ait oturumu iptal etme testi engellendi. Toplu çıkış hem HTTP testinde hem gerçek tarayıcıda doğrulandı.
- Dashboard HTTP servisi `jellypanel-web` kullanıcısına taşındı. Root yetkileri kaldırıldı; dosya sistemi salt okunur, yetki yükseltme kapalı, Linux capability listesi boş. Gerekli iki sır systemd credentials ile veriliyor; özgün gizli dosyaların izinleri genişletilmedi.
- Ayrı `jellypanel-admin` yardımcısı yalnızca yerel Unix soketi üzerinde, belirlenen kullanıcı kimliğinden gelen sabit işlem listesini kabul ediyor. Web'den gelen ham komut veya modül adı çalıştırılmıyor. Yardımcı mevcut yönetim işlemleri için root olarak çalışmaya devam ediyor; tüm sistem yönetiminin ayrıcalıksız olduğu iddia edilmiyor. Bilinmeyen işlem ve yanlış kullanıcı kimliği testleri reddedildi.
- Dashboard yanıtlarına HSTS, CSP çerçeve engeli, `nosniff` ve izin başlıkları eklendi; Nginx konum bazlı başlık mirası da düzeltildi. Video alan adında da güvenlik başlıkları ve bir yıllık HSTS yayında. Canlı HTTPS yanıtları kontrol edildi.
- İndirici kullanıcısının özel ağ, localhost yönetim portları ve Oracle metadata adresine yeni bağlantıları işletim sistemi seviyesinde sınırlandı. Yalnızca mevcut WARP SOCKS portu ve Oracle DNS portu istisna. IPv4 ve IPv6 kuralları açılışta yükleniyor; Minecraft/Jellyfin kullanıcısına uygulanmıyor. Çıkarıcının HTTP istekleri ve yönlendirmeleri için ayrıca hedef IP doğrulaması var. Dahili dashboard portuna indirici kullanıcısından bağlantının engellendiği doğrulandı. Kurulumdaki curl_cffi yok; urllib/requests yolları denetlendi. Bu, bütün olası SSRF varyantlarına karşı tam sızma testi değildir.
- Uygulama Python 3.11 ortamına, Flask 3.1.3 ve Gunicorn 26.0.0'a taşındı. Werkzeug 3.1.9. Paket uyumluluk kontrolü geçti. [Flask düzeltmesi](https://github.com/pallets/flask/security/advisories/GHSA-68rp-wp8r-4726), [Gunicorn destek politikası](https://github.com/benoitc/gunicorn/security).
- Değişiklik öncesi kod, yapılandırma ve veritabanı yedeği root erişimli dizinde korundu. Bu güvenlik yedeği için 7 günlük temizlik kuralı eklendi; sistemin günlük temizlik zamanlayıcısı etkin. Önceki, bağımsız tarihsel yedekler topluca silinmedi.

## Doğrulama

- Yerelde **55 test geçti**. Paketlerin yeni sunucu ortamında `pip check` kontrolü geçti; sunucuda 8 güvenlik ve 2 yönlendirme/özel ağ hedef testi geçti.
- Gerçek HTTPS üzerinden geçici üyeyle giriş, oturum listesi, tüm cihazlardan çıkış ve çıkış sonrasında 401 doğrulandı.
- Dashboard'a mevcut yönetici kimliğiyle giriş yapılarak sekiz salt okunur uç nokta kontrol edildi: durum, video üyeleri, istatistikler, inceleme, AI durumu, oynatma, geçmiş, yedekler; hepsi 200 döndü. Yönetici sırrı çıktıya veya rapora yazılmadı.
- Gerçek tarayıcıda Oturumlar ekranı açıldı; sayfa içi toplu çıkış onayı ve giriş ekranına dönüş görüldü. Geçici test üyeleri silindi.
- Video, dashboard ve yerel yardımcı servisler çalışıyor. Minecraft ve Jellyfin çalışıyor; başlangıç zamanları sırasıyla 28 Eylül ve 10 Ekim, bu işlemde yeniden başlatılmadılar.

## YouTube testiyle ilgili ayrı durum

İki herkese açık YouTube videosunun canlı testi bot doğrulamasına takıldı. Değiştirilmemiş eski yt-dlp CLI'siyle, aynı proxy ayarı üzerinden de aynı bot hatası alındı. WARP+ bağlantısı `warp=plus` döndü. Dolayısıyla bu işlemde gerçek YouTube dosyasının başarıyla indirildiği doğrulanamadı; bunu başarılı test olarak saymıyorum. İzole indirme/format/birleştirme testleri geçti.

## Geri dönüş ve kapsam

Yedek: `/opt/backups/akis-security-20261015` (root erişimi).
Sunucuda hazırlanmış geri dönüş betiği: `/home/opc/akis-security-20261015/deploy/install-security.py rollback`.
Geri dönüş kod/yapılandırmayı eski haline getirir; canlı üyelik veritabanını eski yedekle ezmez. Güvenlik değişikliklerini geri aldığı için yalnızca gerçek bir gerileme durumunda kullanılmalı.

Tam işletim sistemi CVE taraması, yük testi veya güvenlik garantisi değildir. Uygulama ve ilgili dashboard kapsamındaki bulgular giderildi; mevcut hizmetlerin kullanıcıya dönük davranışında güvenlikle ilgili kotalar dışında tasarım değişikliği hedeflenmedi.
