# iOS Kestirmeler doğrulaması

- Yayın: 2026-10-15, arayüz sürümü v26.
- Canlı yedek: `/opt/backups/akis-shortcuts-20261015-163107`.
- Yalnızca video-downloader servisi yeniden başlatıldı.
- 63 otomatik test geçti. JavaScript sözdizimi kontrolleri geçti.
- Canlı kısa YouTube videosunda inceleme, kalite seçimi, hazırlama, yetkili dosya baytları ve kullanıcı geçmişi doğrulandı.
- Kestirme anahtarının profil yönetimine erişemediği ve iptalden sonra yetkisiz kaldığı doğrulandı.
- 390 piksel mobil görünümde kurulum yönergesi açıldı; yatay taşma ve uygulama konsol hatası görülmedi.
- Test kullanıcısı silindi; test anahtarı iptal edildi. Ekran görüntülerinde anahtar bulunmuyor.

## Kullanım

Akış → Ayarlar → iOS Kestirmeler → Bağlantıyı etkinleştir. Authorization değerini kopyala ve aynı bölümdeki “Kestirmeyi iPhone’da oluştur” yönergesini uygula. Kestirme, Paylaş menüsünden bağlantı alır, kalite sorar, hazırlama durumunu izler ve dosyayı kaydeder.

## API

Kestirme uçları yalnızca `Authorization: Bearer <anahtar>` kabul eder. Anahtarı URL'ye eklemeyin.

- `POST /indir/api/shortcut/inspect`: JSON `url`; yanıtta işlem `id`.
- `GET /indir/api/shortcut/jobs/<id>`: durum, hata, kalite seçenekleri ve ilerleme.
- `POST /indir/api/shortcut/jobs/<id>/download`: JSON `quality`, örneğin `1080p`.
- `GET /indir/api/shortcut/jobs/<id>/file`: hazır dosya.

Anahtar yalnızca kendi kullanıcısının video işlemlerine erişir. Sunucuda özeti saklanır; oluşturulurken bir kez gösterilir. Yenileme, iptal, e-posta/şifre değişimi, tüm oturumları kapatma ve yönetici erişim iptali eski anahtarı geçersiz kılar.

## Sınırlar

Bu ortamda Apple imzalı `.shortcut` dosyası oluşturulmadı. İlk kurulum iPhone'da elle yapılır. Gerçek iPhone Kestirmeler uygulamasında uçtan uca çalıştırma henüz doğrulanmadı; canlı doğrulama HTTP API akışını kapsar. Uzun işlemlerde iOS arka plan çalışmasını durdurabilir; mevcut işlere siteden devam edilebilir.
