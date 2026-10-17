# Instagram fotoğraf desteği — 16 Ekim 2026

Kapsam: iPhone kestirmesi için açıkça istenen `include_photos:true` profili. Web video akışı ve eski kestirme API davranışı korunur.

- `app.py`, yeni `instagram_photos.py`, fotoğraf kayıt dalı içeren v6 kestirmesi.
- Fotoğraf tespiti: Instagram, video formatı ve süre içermeyen, gerçek görsel adayları olan tek gönderi veya yalnızca fotoğraf içeren en fazla 20 öğelik albüm. Video + fotoğraf karışımı reddedilir; fotoğraflar video önizlemesiyle karıştırılmaz.
- Aynı yt-dlp / ağ kontrolleri / iptal ve disk kontrolleri kullanılır; yeni dış hizmet veya hesap eklenmedi. Geçici ve son görseller iş klasöründe tutulur. Bilinmeyen boyutlu thumbnail ID'lerinin alfabetik sıralaması sağlayıcı kalite sırasını bozmaması için aday tercihi açıkça korunur. JPEG ve pozitif boyutlar ffprobe ile doğrulanır; her görsel en fazla 20 MiB.
- Yeni yetkili uç nokta: `GET /indir/api/shortcut/jobs/{id}/items/{index}/file`. Sahiplik, tamamlanma, süre sonu ve indeks denetimleri; JPEG MIME; anonim çağrı 401.
- Fotoğraf önbelleği profil ve sahip ile ayrılır. Tüm dosyaların varlığı denetlenir.
- Canlı gönderi `DedvoaAiS7y`: **2,074 saniye**, **720×711 JPEG / 59.667 bayt**. Önbellek yeniden kullanımı ve anonim erişim reddi başarılı.
- Aynı include_photos + ios_compatible parametreleriyle video regresyonu: **3,047 saniye**, H264/AAC, 19,021 saniye. İki dosya da Bearer ile başarıyla indirildi. Geçici üyelik, anahtar ve işler silindi.
- Fotoğraf modülünde 5, kestirme API testlerinde 9 test başarılı. Genel paket ilk çalıştırmada 97 testten 96'sını geçti; kalan testte eksik fixture alanları ve global no-store başlığı beklentisi düzeltildi, ilgili 9 test yeniden geçti. Fiziksel iPhone emülasyonu olarak sunulmaz.
- Derlenmiş kestirmede 127 eylem / 15 benzersiz kontrol grubu / 24 mock senaryo geçti: video yolu, JPEG yolunda encode adımının atlanması, çoklu görsel kaydı, boş liste, kayıt hatası, hata/iptal/zaman aşımı ve Bearer doğrulaması.
- İmzalı dosyanın açılmış AEA eylemleri boş anahtarlı kaynakla aynı; dosya HTTPS üzerinden indirildi ve SHA-256 doğrulandı. iPhone'da v6 yükleme/Fotoğraflar'a kayıt ve gerçek albüm bağlantısı bu turda doğrulanmadı.
- Yedek: `/home/opc/akis-instagram-photos/backup`. Dağıtım app hash'ini ve etkin iş bulunmadığını denetledi; yalnızca video-downloader yeniden başlatıldı. Sonrasında fotoğraf geçici yol düzeltmesi modül yedeğiyle uygulandı. Backend ve public HTTPS çalışıyor. CPU iyileştirmesi %200 kota ile korunuyor.

Dosya: https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v6.shortcut

SHA-256: `37020347817e1d818ea8602e89cfd5a48aea8d425a21dc3262f9efa018145452`.
