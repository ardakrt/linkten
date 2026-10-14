# Akış ve indirme geçmişi — doğrulama

15 Ekim 2026. Canlı https://video.ardakaratas.com.tr/indir/.
Yedek: /opt/backups/akis-history-20261014-224645 (sunucu UTC saati).

- Logo: özgün kodla çizilmiş siyah-beyaz A/akış SVG, aynı dosya başlıkta ve favicon olarak kullanılıyor. HTML title Akış; favicon 200, image/svg+xml.
- Hesaba özel kalıcı SQLite geçmişi. GET dosya indirme başlattığında kayıt ekleniyor; HEAD eklemiyor; Range/yeniden deneme aynı işi çoğaltmıyor.
- 21 test geçti. Yeni testler: kullanıcı izolasyonu, anonim engeli, kalıcılık, sayfalama, tekrarların engellenmesi, silinen üyelikle geçmişin silinmesi, eksik dosya ve HEAD davranışı.
- Canlı test: geçici hesapla boş geçmiş, Me at the zoo 240p hazırlanması, gerçek dosya indirme tıklaması, geçmişte başlık/kalite/boyut/tarih ve Tekrar indir bağlantısı doğrulandı.
- Sayfa yenilenince kayıt kaldı. Masaüstü ve 390×844 mobilde kontrol edildi; mobil belge/alan 390/390, yatay taşma yok.
- Yalnızca test dosyası geçici yeniden adlandırılarak mevcut olmayan dosya durumu denendi: Yeniden hazırla eylemi görüntülendi ve video bilgilerini tekrar almaya başladı. Test dosyası geri taşındı.
- Diğer servisler değiştirilmedi; yalnızca video-downloader yeniden başlatıldı. Ana sayfa ve favicon HTTP 200 doğrulandı.
- Bu özellikten önce indirme olayları kaydedilmediğinden geçmiş bundan sonraki indirmeleri içerir.
