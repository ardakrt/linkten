# Kalıcı kuyruk doğrulaması — 15 Ekim 2026

- Sunucu Python 3.9 ortamında 44 regresyon testi geçti. Kuyruk sahipliği, diğer üyelerin sıra konumlarının korunması, toplu iptalin çalışan işi etkilememesi, yeniden denemede MP3 bit hızının korunması ve başlangıçta ready/complete/yarım işlerin geri yüklenmesi kapsandı.
- Canlı sayfa yenilemede test hesabının dört işlem satırı geri geldi. Servis yalnızca global kuyruk ve aktif işlem sayısı sıfırken yeniden başlatıldı; aynı dört ID ve durum API üzerinden korundu.
- Gerçek yt-dlp, geçici yerel HTTP sunucusundan oluşturulmuş 635460 baytlık klibi indirdi. 16 makine okunabilir ilerleme kaydı alındı; hız ve ETA ölçümleri doğrulandı. Geçici HTTP sunucusu ve dosyalar kapatılıp temizlendi.
- Canlı YouTube denemesi platform erişim engeli döndürdü. Bu hatada otomatik deneme yapılmadı; manuel yeniden deneme ve kalıcı hata satırları görüldü. Bu doğrulama YouTube erişiminin düzeldiğini göstermez.
- Yönetim panelinde oturumla erişilen gerçek disk/kuyruk/platform ölçümleri görüldü. Mobil içerik genişliği Akış için 382/382, yönetim için 380/380; yatay sayfa taşması yok.
- Test hesabı, dosyaları, snapshot ve ölçüm kayıtları kaldırıldı. Son anonim kontroller: site HTTP 200, özel işlem listesi HTTP 401.
- Yedek: `/opt/backups/akis-reliability-20261014-233522`. Sadece video servisi yeniden başlatıldı; yönetim HTML/JS/CSS dosyaları yerinde güncellendi.
