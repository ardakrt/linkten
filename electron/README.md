# Akış Desktop (Electron)

Akış video ve ses indirme servisinin Windows ve Linux masaüstü istemcisi.

## Özellikler

- **Özel Monochrome Glass Pencere Çerçevesi**: Çerçevesiz (frameless) masaüstü başlık çubuğu ve tek pencerede **Video indir**, **İndirme geçmişi** ve **Ayarlar** sekmeleri.
- **Doğrudan Yerel Klasöre Kaydetme**: Hazırlanan MP4/MP3 dosyalarını tarayıcı penceresi açmadan doğrudan seçilen yerel klasöre (`İndirilenler/Akış`) aktarır; tamamlandığında **Klasörde göster** ve **Oynat / Aç** kısayolları sunar.
- **Akıllı Pano İzleyici**: Panoya kopyalanan YouTube, X, TikTok ve Instagram bağlantılarını otomatik algılar (`Ctrl+Shift+A` global kısayolu ile her yerden çağrılabilir).
- **Sistem Tepsisi (Tray) ve Görev Çubuğu İlerlemesi**: Arka planda sistem tepsisinde çalışır ve indirme ilerlemesini Windows görev çubuğu simgesinde gösterir.
- **Güvenli Oturum Saklama**: Oturum anahtarını işletim sistemi anahtar kasası (`safeStorage` / Windows DPAPI) ile şifreli olarak saklar.

## Çalıştırma

```bash
cd electron
npm install
npm start
```

## Paketleme (Windows / Linux)

```bash
npm run dist:win
npm run dist:linux
```
