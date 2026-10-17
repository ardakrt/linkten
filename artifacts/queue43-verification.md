# Güncel video ve diğer işlemler — 17 Ekim 2026

- Güncel video kartı bağlantı alanının altına taşındı; kalite alanı kartın içine alındı. Kuyruk karttan sonra gelir.
- Oturumda eklenen tamamlanmış işlerin aktif sayılması kaldırıldı; diğer işler güncel durumlarına göre ayrılır.
- Yerel HTTP senaryosu gerçek statik kaynakları ve örnek API yanıtlarını kullandı; gerçek medya indirilmedi veya hesap verisi değiştirilmedi.
- İlk video %36 hazırlanırken ikinci bağlantı eklendi; ikinci video kalite seçimi sonrası ana kartta tamamlandı. İlk video diğer işlerde kaldı, eski tamamlanan iş önceki işlerde kaldı. İkinci videonun kuyrukta görünür kopyası sıfırdı.
- Diğer işlemler açılıp ilk videonun durumu/iptal eylemi görüldü. İki bölüm varsayılan kapalı kaldı.
- Masaüstü ve 390 × 844 mobil yerleşim incelendi. Mobil belge genişliği 382 px, viewport 390 px, kalite alanı 300 px. Yatay taşma yok. Mobil full-page yakalamanın viewport altındaki bölümü tarayıcı yakalama sınırlaması nedeniyle siyah olabilir.
- node tests/test_queue_layout.cjs geçti: durum sınıflandırma, ana işin hariç tutulması, eski ana işin geri görünmesi, tamamlananın önceki işlere taşınması ve boş liste gizlenmesi.
- app.js ve extras.js sözdizimi kontrolleri ile git diff --check geçti (önceden mevcut CRLF uyarıları dışında).
- Üretimde yalnızca app.js, extras.js, index.html, style.css ve sw.js dağıtıldı; beş dosya HTTP 200 ve yerel SHA256 eşleşmesiyle doğrulandı. Sürüm v43. Servis yeniden başlatılmadı, sunucu ağ ayarı değişmedi.
- Yedek: /opt/backups/akis-queue43-20261016-215115 (sunucu saatine göre adlandırılmıştır).

Görsel: queue43-desktop.png (örnek içerik ile yerel tarayıcı kontrolü).
