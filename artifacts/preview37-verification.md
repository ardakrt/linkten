# Mini oynatıcı doğrulaması — 15 Ekim 2026

Canlı uygulama kabuğu v39. Mevcut tercih denetimi değişiklikleri korundu.

- Canlı YouTube önizlemesi: H264 MP4, 744.412 bayt, 19,063583 saniye.
- Oturumlu Range isteği: HTTP 206, 1.024 bayt. Önizleme indirme geçmişine kayıt eklemedi.
- Aynı işte önizlemeden sonra 02–06 kesiti normal MP4 olarak indirildi; ffprobe 4 saniyeyi doğruladı.
- Geçici test üyeliği ve işi kaldırıldı.
- Gerçek MP4 dosyasıyla Chrome oynatma testi: başlangıç/bitiş değişiminde kareye atlama, kesit sonunda durma, döngü ve sıfırlama geçti. Bu tarayıcı testinin API yanıtları mock; medya çözme/oynatma gerçektir. Sunucu akışı ayrıca canlı API ile doğrulandı.
- 320/390 px taşma kontrolü, klavye kaydırıcı testi, tercih saklama ve geçmişten hazırlama tarayıcı testi geçti; JS hatası yok.
- 77 Python testi geçti. JS sözdizimi ve git diff --check geçti.
- Canlı HTML, trim-player.js, download-options.js, extras.js, style.css ve servis çalışanı: HTTP 200 ve yerel SHA256 eşleşmesi.

Önizleme ilk kez kullanıcı isteğiyle hazırlanır; sonraki kesit değişimleri istemcide yapılır. Son dosyanın kodlama/kalite sonucu değil, düşük çözünürlüklü kaynak aralığı gösterilir. Önizleme alınamazsa normal indirme korunur.

Yayın yedeği: /home/opc/akis-preview37-GP97uh4S/backup. Yalnızca video-downloader servisi yeniden başlatıldı.
