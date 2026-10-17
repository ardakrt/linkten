# AKIŞ iPhone ikinci hız iyileştirmesi — 16 Ekim 2026

## Değişiklik

- Yalnızca iPhone profili için, seçilmiş kaynağın çözünürlük/FPS/SDR özellikleriyle birebir eşleşen ayrı H264 video akışı varsa tercih ediliyor. Seçilmiş ses akışı korunuyor. Eksik FPS, HDR, düşük çözünürlük/FPS veya ses içeren alternatif bu yolu etkinleştirmiyor. ID'ler format seçicisine eklenmeden doğrulanıyor. Kaynak yenilenirse eski ID tercihi sıfırlanıyor.
- Dönüşümde CRF 18, çözünürlük ve kare hızı hedefi korunarak adaptif kuantalama ve hızlı alt piksel araması etkinleştirildi. Çözücü ve kodlayıcı iki iş parçacığıyla sınırlandı.
- Yalnızca `video-downloader.service`: CPUQuota %100 → %200, CPUShares 128, Nice 15. Sunucu iki çekirdekli. Hizmet boş kaynakları kullanabilir; CPU çekişmesinde düşük paylaşım ağırlığı ve öncelik uygulanır. Diğer hizmetlerin ayarları değiştirilmedi.
- Kalıcı dosya `/etc/systemd/system/video-downloader.service.d/zz-iphone-throughput.conf`. İlk `99-` adı mevcut `performance.conf` öncesinde işlendiğinden kota etkisiz kaldı; dosya yeniden adlandırıldı ve gerçek `CPUQuotaPerSecUSec=2s` doğrulandı. Aynı değerler geçici systemd özelliği olarak da uygulandı.
- İmza, anahtar veya kestirme dosyası değişmedi. Normal web format seçimi aynı kaldı.

## Ölçüm

Kaynak aynı 55,335011 saniyelik VP9/AAC Instagram videosudur. Kullanıcının dosyası değiştirilmeden özel kopyalar üzerinde karşılaştırıldı.

- Önceki tam dönüşüm: 91,936 saniye, 169.973.088 bayt.
- Yeni tam dönüşüm, %200 CPU kotası / CPUShares 128 / Nice 15 / MemoryMax 768M altında: **62,420 saniye, 123.092.911 bayt**.
- Boyut ve kare doğrulaması: **1080×1920, 60 FPS, 3.320 kare**, süre değişmedi. Kaynak hash'i değişmedi. Çıktı H264/yuv420p + AAC.
- Sekiz saniyelik örnekte SSIM: önceki ayar 0,990519; yeni sıkıştırma ayarı 0,991754. Bu ölçüm tüm içeriklerde kayıpsızlık veya görsel eşitlik garantisi değildir.
- İlk canlı web karşılaştırması: aynı video 6,332 saniyede hazır, 27.292.139 bayt VP9 dosya; yetkili dosya GET başarılı.
- İlk canlı iPhone karşılaştırması: 80,575 saniyede hazır, 123.092.911 bayt; dosya GET 1,092 saniye. Bu iş başladıktan sonra eski kota çakışması düzeltildiği için tüm işlem boyunca yeni CPU kotasıyla çalışmadı. Fiziksel telefona aktarım süresi değildir.
- Yeni kota en baştan etkinken ikinci canlı iPhone testi: **71,690 saniyede hazır**, dosya GET 0,834 saniye; aynı 123.092.911 bayt, 1080×1920 / 60 FPS / 3.320 kare. Hazırlama zamanlamaları: inceleme 1,422 saniye, aktarım/birleştirme 4,420 saniye, toplam iş 71,255 saniye. Bu değerler fiziksel iPhone'daki toplam süre değildir.

## Doğrulama

- Tam test paketi: 88 başarılı. Sonradan eklenen iki işlem hattı senaryosu dahil `test_pipeline.py` yeniden çalıştırıldı: 11 başarılı.
- Hazır H264 tercihi, orijinal ses akışının korunması, düşük FPS/çözünürlüğe geçilmemesi, HDR/belirsiz meta verinin korunması, ID enjeksiyonunun reddi, tarayıcı seçiminin değişmemesi ve süresi dolan kaynağın yenilenmesi denetlendi.
- Dağıtım önceki dosyaların hash'ini ve etkin iş bulunmadığını kontrol etti; geri dönüş kopyaları `/home/opc/akis-iphone-throughput/backup` altında. Backend ve genel HTTPS 200.
- Canlı testlerde geçici üyelik/anahtar kullanıldı ve silindi. Fiziksel iPhone'da son değişiklikle kayıt testi yapılmadı. Dosya aktarımı ve Fotoğraflar'a kaydetme süresi telefona ve bağlantıya bağlıdır.

Kaynaklar: [yt-dlp biçim seçimi](https://github.com/yt-dlp/yt-dlp#format-selection), [FFmpeg codec seçenekleri](https://ffmpeg.org/ffmpeg-codecs.html).
