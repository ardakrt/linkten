# Linkten — Sürüm Notları

**15 Ekim 2026 → 5 Aralık 2026** (98 commit)

---

## v2.4.0 — 5 Aralık 2026 · Yeni Yönetim Paneli, Yerel Oracle 4/24 & Güvenlik Sertleştirmesi
- **Yönetim Paneli Yeniden Tasarımı:** Akış’ın monokrom cam temasıyla uyumlu, sol sabit kenar çubuklu, Koyu + Açık + Mobil destekli yepyeni kontrol merkezi (Genel Bakış, Altyapı & Sağlık, İşler & Hatalar, Üyeler & Güvenlik, Denetim & Bakım, `Ctrl+K` hızlı arama ve sadeleştirilmiş Platform Performansı).
- **Yerel Oracle 4/24 Geçişi:** Sunucu 4 OCPU / 24 GB RAM / 4 Gbps ile %100 yerel moda alındı; AWS işçisi yedekte park edildi, indirme hazırlama süreleri hızlandı.
- **Kapsamlı Güvenlik & Kötüye Kullanım Koruması:** 19 bulgunun tamamı kapatıldı (DoS/kota aşımı, Spotify önbellek zehirleme, OCI paylaşım/PAR koruma, çerez yalıtımı, IPv6 & 2FA sıkılaştırma, Nginx hız sınırları ve 66 yeni güvenlik testi).

## v2.3.0 — 4 Aralık 2026 · Chrome Eklentisi v2.0 & v2.1 Studio
- Chrome eklentisi sıfırdan **Studio** arayüzüyle yenilendi: 14 platform, 6 dil, kapak ambiyansı, kullanıcı adı rozeti, anında tema geçişi, otomatik bağlantı inceleme ve web uygulamasıyla hız eşliği.

## v2.2.0 — 4 Aralık 2026 · Paket Birleştirme & 6 Dilli SEO
- Kod tabanı tek tip `linkten/` yapısında birleştirilip kapsamlı sistem denetimi düzeltmeleri tamamlandı.
- 6 dilde (`tr`, `en`, `de`, `es`, `fr`, `pt`) 10 platform sayfası, `hreflang`, JSON-LD, sitemap, IndexNow, Google ve Bing doğrulamaları eklendi.

## v2.1.0 — 3 Aralık 2026 · Fotoğraf Motoru, CI Testleri & Masaüstü Emekliliği
- Fotoğraf işleme ortamı, canlı sunucu yapılandırmalarının versiyonlanması ve otomatik tarayıcı (Playwright) CI testleri eklendi.
- Web, PWA, eklenti ve iOS Kestirme odağıyla eski Electron masaüstü uygulaması kaldırıldı.

## v2.0.0 — 1–2 Aralık 2026 · Linkten’e Geçiş, 14 Platform & Linkten+
- Uygulama **Linkten** (`linkten.app`) olarak yeniden markalandı; yeni giriş/kayıt ekranı ve **Linkten+** planı açıldı.
- **14 platform**, 45 dk video desteği, canlı SSE takip, 24 saatlik paylaşım bağlantıları, video kırpma, ses çıkarma, altyazı, SponsorBlock ve PWA çevrimdışı mod eklendi.

## v1.2.0 — 12–19 Kasım 2026 · Modüler Mimari & iOS Hızlandırma
- Arka uç modülerleştirildi, Chrome eklentisi v1.1.2 güncellendi.
- iOS Kestirme video boyutları 5× küçültülüp hazırlama hızlandırıldı; Facebook, X çoklu video ve TikTok iyileştirmeleri eklendi.

## v1.1.0 — 23–25 Ekim 2026 · Sunucu İzleme & Telegram Uyarıları
- Telegram olay bildirimleri, sunucu durum/bakım kontrol merkezi, oturum ve çerez güvenliği sertleştirmeleri eklendi.

## v1.0.0 — 18–19 Ekim 2026 · Performans Motoru & 2 GiB Kotası
- SQLite WAL, sıcak çıkarıcı havuzu, yerel H.264 seçimi ve özel yeniden kullanım ile indirme boru hattı ciddi biçimde hızlandırıldı; dosya sınırı **2 GiB**’a çıkarıldı.
- İlk masaüstü istemci, iPhone Kestirme iyileştirmeleri ve Türkçe/İngilizce dokümantasyon yayınlandı.

## v0.2.0 — 17 Ekim 2026 · Geçmiş/Ayarlar, WARP & İlk Chrome Eklentisi
- Bağımsız İndirme Geçmişi ve Ayarlar sayfaları, Cloudflare WARP IP rotasyonu ve ilk Monochrome Glass Chrome eklentisi eklendi.

## v0.1.0 — 15 Ekim 2026 · İlk Sürüm (Akış)
- İlk video indirme çekirdeği, temel güvenlik başlıkları (CSP, HSTS), kuyruk yönetimi ve Service Worker önbelleğiyle proje başlatıldı.
