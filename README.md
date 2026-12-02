<p align="center"><strong>Türkçe</strong> · <a href="README.en.md" lang="en">English</a></p>

<p align="center">
  <a href="docs/images/linkten-desktop.jpg"><img src="docs/images/linkten-cover.jpg" alt="Linkten’in masaüstü ana ekranı ve Dynamic Island’lı iPhone’da açık desteklenen platformlar listesi" width="100%"></a>
</p>

# Linkten

Bağlantıları **video, ses, fotoğraf veya çalma listesi** olarak hazırlayan ve kendi sunucunda çalıştırabileceğin bir medya indirme uygulaması. İçeriği bağlantıyla açabilir veya şarkıyı adıyla arayabilirsin.

[Linkten’i aç](https://linkten.app/) · [Kendi sunucunda kur](docs/SETUP.md) · [Masaüstü sürümleri](https://github.com/ardakrt/linkten/releases)

## Bağlantıdan dosyaya

1. **Bağlantıyı yapıştır** ve **Seçenekleri gör** düğmesine bas. Şarkı aramak için **Şarkı bul** sekmesini kullan.
2. **Biçimi ve kaliteyi seç.** Kaynağa göre MP4, ses, fotoğraf galerisi veya liste seçenekleri açılır. Uygun içeriklerde kırpma ve altyazı da seçilebilir.
3. **Dosyayı indir.** Hazırlama durumunu kuyruktan izle. Önceki kayıtlarını geçmişten bulabilir veya yeniden hazırlayabilirsin.

YouTube, YouTube Music, Spotify, X, TikTok ve Instagram desteklenen kaynaklardan bazılarıdır. Tam listeyi ve güncel seçenekleri uygulamada görebilirsin. Bulunabilen biçim ve kaliteler kaynağa, içeriğe ve sunucunun platforma erişimine bağlıdır.

## Telefonda kullanım

<p>
  <a href="docs/images/linkten-mobile.jpg"><img src="docs/images/linkten-mobile.jpg" alt="Linkten mobil ana ekranı ve iki sütunlu platform listesi" width="260"></a>
  <a href="docs/images/linkten-settings.jpg"><img src="docs/images/linkten-settings.jpg" alt="Mobil ayarlar ekranında bölüm seçici ve favori indirme kalitesi" width="260"></a>
</p>

Telefonda bağlantı formu, şarkı arama, kuyruk, profil, ayarlar ve geçmiş dokunmaya uygun bir yerleşim kullanır. Favori biçim ve kalite, tema ve hesap tercihlerini ayarlardan yönetebilirsin.

<sub>Ana ekran görüntüleri canlı siteden, ayarlar görüntüsü örnek hesapla alındı.</sub>

## İstemciler

- **Web ve PWA.** Tarayıcıdan kullan veya Linkten’i ana ekranına ekle. [Web uygulaması](https://linkten.app/)
- **Tarayıcı eklentisi.** Açık sekmedeki bağlantıyı Linkten’e gönder. [Chromium eklentisi](eklenti/)
- **iPhone kestirmesi.** iOS paylaşım menüsünden bağlantıyı gönder ve indirme seçeneklerini aç. [Kurulum](ios-shortcut/KURULUM.md)
- **Masaüstü.** Electron istemcisiyle sistem tepsisinden ve panodan bağlantı gönder, dosyayı yerel klasöre kaydet. [Masaüstü istemcisi](electron/README.md)

## Kendi sunucunda çalıştır

Linkten’in web uygulaması **Flask ve SQLite** kullanır. Medya bilgisi ve dosya hazırlama **yt-dlp ve FFmpeg** ile sunucuda çalışır. Kurulum için Python 3.11+, FFmpeg ve Deno gerekir.

GitHub erişimin varsa kaynak kodunu klonla ve bağımlılıkları kur.

```bash
gh repo clone ardakrt/linkten
cd linkten
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-extractor.txt
```

Ardından ortam değişkenlerini ayarla ve paneli yerelde başlat. Rehberde HTTPS, ilk hesap, fotoğraf çıkarma ve üretim dağıtımı da yer alır. [Kurulum rehberi](docs/SETUP.md)

## Geliştirme

- [Web arayüzü ve PWA](static/)
- [Python ve tarayıcı testleri](tests/)
- [Dağıtım ve servis tanımları](deploy/)
- [Operasyon rehberi](ops/README.md)

```bash
python -m unittest discover -s tests -v
```

Linkten’i kendi içeriklerin veya indirme iznin olan içerikler için kullan.
