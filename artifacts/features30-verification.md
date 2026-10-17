# Boyut, platform, geçmiş ve ses önizlemesi — v30

## Teslim edilenler

- Kalite düğmelerinde yerelleştirilmiş yaklaşık MB/KB. Kaynak veri sağlamıyorsa açıkça “Boyut bilinmiyor”. Mevcut tahmin motoru korunur.
- Geçerli bağlantıya göre YouTube, X, TikTok veya Instagram SVG simgesi ve adı. Ek ağ isteği oluşturmaz.
- Geçmişte mevcut ad ve platform aramasına bugün, son 7/30 gün ve video/ses filtreleri eklendi. Filtreler SQL sorgusunda, sayfalama öncesinde ve kullanıcı kapsamında birlikte uygulanır. Bugün filtresi tarayıcının saat dilimini kullanır.
- MP3 seçeneklerinin altında isteğe bağlı ses örneği. Kaynaktan en fazla ilk 15 saniye, yerel FFmpeg ile üretilir. Kendiliğinden oynatılmaz. Başka sese geçme, menüye geçme ve çıkışta oynatma durur.

## Sunucu davranışı

Önizleme normal işler ile aynı sınırlı ve adil sırayı, ağ korumasını, izin kontrollerini ve saatlik kotayı kullanır. Ana işin ready/complete durumunu değiştirmez ve indirme geçmişine kayıt eklemez. Ses önizlemesi sürerken aynı işin indirmesi başlatılmaz.

FFmpeg'in uzaktan kesit indirmesi canlı denemede hata verdi. Bunun yerine yt-dlp'nin mevcut korumalı istemcisi düşük boyutlu ses kaynağını alır; FFmpeg sadece yerel kaynaktan örnek çıkarır. Kaynak boyutu 8 MiB indirme bildirimi / 10 MiB çalışma sınırı, indirme süresi 75 saniye, dönüştürme süresi 20 saniye ile sınırlıdır. Sonuç en fazla 1 MiB ve 17 saniye olarak ayrıca kontrol edilir. Büyük veya platformun engellediği kaynaklarda önizleme yerine açıklayıcı hata gösterilir; normal indirme akışı korunur.

Yeni uçlar yalnızca tarayıcı üyelik oturumuyla ve işlem sahibi için açıktır:

- POST/GET `/indir/api/jobs/<id>/preview`: hazırlama ve durum.
- GET `/indir/api/jobs/<id>/preview/file`: özel, önbelleğe alınmayan MP3; Range desteklenir.

## Kanıt

- Tam otomatik test grubu: 66 test geçti. Son ses-kesme değişikliğinden sonra ilgili 2 test yeniden geçti; kota değişikliğinde ilgili 4 test ayrıca geçti.
- JavaScript sözdizimi ve git diff boşluk kontrolleri geçti.
- TikTok gerçek kaynakla hazırlama, tahmini boyut, yetkili örnek dosyası, asıl işin hazır kalması ve geçmişin değişmemesi doğrulandı.
- Mobil tarayıcıda örnek oynatıldı: duration 10.840816 saniye (kaynak yaklaşık 10 saniye), paused=false, audioError=null.
- Gerçek MP3 indirildikten sonra ad + TikTok + bugün + MP3 birleşik filtresinde 1 kayıt, video filtresinde 0 kayıt doğrulandı.
- Masaüstü ve 390px mobil arayüz kontrol edildi; mobil yatay taşma yok. Uygulama konsolunda hata yok.
- Geçmiş ekranının DOM kontrolü geçti. Bu ekranda tarayıcı ekran görüntüsü aracı hata verdi; ses önizlemesi ekran görüntüleri kaydedilebildi.
- YouTube test videosu mevcut sunucu çıkışında bot doğrulaması istedi; YouTube canlı başarısı bu çalışma için iddia edilmiyor. TikTok akışı başarılı.
- Test hesabı ve işleri silindi; servis uç noktası tekrar HTTP 200 döndürdü.

## Dağıtım

Yalnızca video-downloader yeniden başlatıldı. Diğer servisler ve ağ yapılandırması değiştirilmedi.

- İlk yedek: `/opt/backups/akis-features30-20261015-175831`
- Son önizleme düzeltmesi yedeği: `/opt/backups/akis-features30-20261015-180137`
- Yerel static dosyaları yayındaki v29 tabanıyla uzlaştırıldı; eski yerel kopyalar `.private/pre-features30/` altında korundu. Önceki v28/v29 yama dosyaları artık güncel static kaynaklarına dahildir.
