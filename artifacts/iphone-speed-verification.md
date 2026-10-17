# AKIŞ iPhone dönüşüm hızlandırması — 16 Ekim 2026

Yayındaki `ios_media.py` güncellendi. Kestirme dosyası ve normal web indirme yolu değiştirilmedi. Sunucunun mevcut %100 CPU kotası korundu.

- Kaynak: kullanıcının bildirdiği 55,335 saniyelik Instagram videosunun özel test kopyası; VP9, 1080×1920, 60 FPS.
- Eski `veryfast / CRF 18`: 12 saniyelik örnek 43,162 saniye, 14.202.843 bayt.
- Seçilen `ultrafast / CRF 18 / cabac=1:bframes=2`: aynı örnek 19,493 saniye, 33.333.331 bayt.
- İlk dört saniyenin kaynakla SSIM karşılaştırması: eski 0,988383; yeni 0,989022. Bu ölçüm tüm içeriklerde görsel eşitlik garantisi değildir.
- Yeni ayarla tam video: 91,936 saniye, 169.973.088 bayt. H264/yuv420p + AAC; çözünürlük, 60 FPS, 3.320 kare ve 55,335011 saniyelik süre doğrulandı. Kaynak dosyanın hash'i değişmedi.
- AAC ses yeniden kodlanmadan kopyalanıyor. Yalnızca ses dönüşümü gereken H264 videonun görüntüsü de kopyalanıyor.
- Birim/regresyon testleri: 81 başarılı.
- Yayında geçici üyelik ve anahtarla POST inspect → GET job → yetkili MP4 indirme akışı başarılı; test dosyası 19,021 saniye, H264/AAC. Geçici hesap ve dosya silindi.
- Dağıtım önceki yardımcı dosyanın hash'ini ve etkin iş bulunmadığını denetledi; yedek `/home/opc/akis-iphone-speed/backup`. Yerel backend ve herkese açık HTTPS uç noktası 200 döndü.

Sınırlar: daha hızlı sıkıştırma daha büyük dosya üretiyor; telefona aktarım süresi ve 500 MiB dosya sınırı geçerli. Bu turda fiziksel iPhone'da yeniden kayıt testi yapılmadı. Önceki yaklaşık 208 saniyelik dönüşüm gözlemine göre tam video yaklaşık 2,3 kat hızlı; webdeki doğrudan dosya indirmeyle aynı süre beklenmemeli. Kalıcı çok kısa süreler için donanımla hızlandırılmış dönüşüm veya aynı çözünürlük/FPS'de hazır H264 kaynak gerekir.
