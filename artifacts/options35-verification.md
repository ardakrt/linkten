# İndirme seçenekleri doğrulaması — 15 Ekim 2026

Canlı adres: https://video.ardakaratas.com.tr/indir/

- Kaynak sürümü: uygulama kabuğu v35.1.
- Canlı MP4: 227.006 bayt, ffprobe süresi 4,000 saniye (02–06 aralığı).
- Canlı MP3: 97.388 bayt, ffprobe süresi 4,032 saniye, 192 kbps isteği.
- Content-Disposition özel dosya adını taşıdı; MP4/MP3 MIME türleri doğru.
- Video süresini aşan aralık HTTP 400 ile reddedildi.
- Geçmişe kaydedilen dosya kaldırılıp aynı kalite/tür/ad/aralıkla yeniden üretildi; ikinci MP4 4,000 saniye.
- Geçici test üyeliği ve test işleri temizlendi.
- Canlı HTML, CSS, uygulama JS, seçenek JS, kuyruk JS ve servis çalışanı HTTP 200 verdi; SHA256 yerel dosyalarla eşleşti.
- Masaüstü 1280 px ve mobil 390 px tarayıcı testleri mock API ile yapıldı: tercih saklama, favori işareti, seçenek gönderimi, geçmişten kuyruğa ekleme ve taşma kontrolü geçti; JS hatası yok. Gerçek medya indirmeleri ayrıca canlı API üzerinden yapıldı.
- Python regresyon koşusunda 74 testten 73 tanesi geçti; kalan eski iptal testindeki sabit indirici yolu güncellendi. Bu test, yeni yerel FFmpeg iptal testi ve kırpma dosyası temizleme testi daha sonra birlikte geçti (3/3). Süre/dosya adı yardımcı testleri 4/4 geçti.
- Python derleme, JS sözdizimi ve git diff --check kontrolleri geçti.

Yedek: /home/opc/akis-features35-mbFlSBQT/backup (önceki kod ve üyelik veritabanı). Yayın yalnızca video-downloader uygulamasını değiştirdi. Diğer servisler değiştirilmedi. Veritabanı değişikliği geçmişe üç ek sütun ekler; eski kod bu sütunları yok sayabilir.
