# Kalite seçimi — canlı doğrulama

15 Ekim 2026. Sadece statik arayüz güncellendi; mevcut iki aşamalı API kullanıldı. Yedek /opt/backups/video-quality-choice-20261015/static.

- Link girişi 400 ms sonra kalite sorgusu başlatır. inspect isteği quality içermez.
- Canlı YouTube testi: Me at the zoo bilgileri alındığında kalite seçimi görünür, busy gizli, tamamlandı alanı gizliydi. Kullanıcı seçimi olmadan indirme başlamadı.
- 240p seçimine tek tıklama hazırlamayı başlattı ve gerçek dosya bağlantısı oluştu; sonuç 240p, 0.5 MB.
- İkinci bağlantıda eski sonuç/seçim sıfırlandı. 4K videoda 2160,1440,1080,720,480,360p düğmeleri açıldı; seçim bekleme durumu doğrulandı.
- Mobil 390×844: belge/genişlik 382/382, yatay taşma yok. Masaüstü ekranı kaydedildi.
- Tarayıcı hata günlüğü boş; node --check geçti.
- Geçici test hesabından çıkış yapıldı ve sadece bu hesap silindi.
