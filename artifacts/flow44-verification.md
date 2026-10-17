# Ana ekran sadeleştirmesi — 17 Ekim 2026

- Canlı kaynak sürümü v45. Beş statik dosya dağıtıldı; HTTP 200 ve yerel SHA256 eşleşmesi doğrulandı.
- Başlık ve boşluklar küçültüldü; tekrarlanan platform satırı gizlendi. Seçili videonun kalite ve isteğe bağlı dosya adı alanı tek kartta kaldı.
- Diğer işler tek kapalı İndirme listesinde; satırlarda kalite, tür veya dosya adı formları üretilmiyor. Aç/Kalite seç mevcut işi ana karta taşır; yeni indirme işi oluşturmaz.
- Yerel örnek API ile ilk video hazırlanırken ikinci video eklendi; listeden ilk videoya ve yeniden ikinci videoya geçildi, kalite seçildi ve hazır dosya eylemi göründü. Gerçek medya indirme testi yapılmadı.
- İsteğe bağlı dosya adı açma/girme ve Enter ile liste açma doğrulandı. Açılan videoda odak ana karta taşındı.
- Masaüstü ve 390 × 844 mobil görünüm incelendi. Mobil belge 382 px / viewport 390 px, kalite gridi 146 + 146 px; yatay taşma yok. Mobil görsel viewport yakalamasıdır.
- Tarayıcı konsolunda hata yok. Node sözdizimi kontrolleri, güncellenen tests/test_queue_layout.cjs ve git diff --check geçti; mevcut CRLF uyarıları kaldı.
- Sunucu servisi yeniden başlatılmadı. Arka uç, hesaplar ve diğer servisler değiştirilmedi.
- Yedek: /opt/backups/akis-flow44-20261016-215926 (sunucu saatiyle).

Görseller: flow44-desktop.png, flow44-mobile.png. Bunlar örnek verilerle yerel tarayıcı doğrulamasıdır.
