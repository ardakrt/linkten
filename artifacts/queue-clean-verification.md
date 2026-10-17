# İşlem listesini sadeleştirme — v28

Eski tamamlanmış, iptal edilmiş, hatalı ve kalite bekleyen işlemler kapalı bir Önceki işlemler bölümüne taşındı. Yeni eklenen ve çalışmakta olan işlemler görünür kalır. İşler veya dosyalar silinmez.

Canlı test hesabındaki tamamlanmış YouTube işi kapalı bölümde doğrulandı; açıldığında indirme bağlantısı görünür. 390px mobil görünümde yatay taşma yok. JS sözdizimi kontrolü geçti. Test hesabı silindi.

Yedek: /opt/backups/akis-clutter-20261015-165349. Servis yeniden başlatılmadı.

Yerel static dosyalarında yayındaki sürümden farklı, önceden var olan işlem listesi kaldırma değişiklikleri bulunduğu için bunlar korunmuştur. Yayındaki sürüme uygulanan değişikliğin tam kaynak yaması deploy/queue-clean-v28.patch dosyasındadır. Sonraki dağıtımda bu iki sürüm uzlaştırılmalıdır.
