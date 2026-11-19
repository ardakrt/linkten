<p align="center"><strong>Türkçe</strong> · <a href="README.en.md" lang="en">English</a></p>

<p align="center">
  <img src="docs/images/cover.png" alt="Akış — siyah-beyaz web panelinin masaüstü ve mobil görünümü" width="100%">
</p>

<div align="center">
  <h1>Akış</h1>
  <p><strong>Bağlantıdan dosyaya, tek bir panel.</strong></p>
  <p>Kendi sunucunda barındırabileceğin, video ve ses indirmeyi bir araya getiren kişisel medya aracı.</p>
  <p><code>YouTube</code> &nbsp; <code>X</code> &nbsp; <code>TikTok</code> &nbsp; <code>Instagram</code></p>
  <p>
    <a href="#deneyim">Ekran görüntüleri</a> ·
    <a href="#üç-adımda">Kullanım</a> ·
    <a href="docs/SETUP.md">Kurulum</a> ·
    <a href="#her-ekranda-akış">İstemciler</a>
  </p>
</div>

---

## Üç adımda

1. **Linki bırak.** Bağlantıyı yapıştır; platform, video bilgileri ve mevcut kaliteler otomatik bulunsun.
2. **Kaliteyi seç.** İstediğin çözünürlüğe veya ses kalitesine dokun; dosyan hazırlanmaya başlasın.
3. **Videonu al.** Hazır olduğunda **Dosyayı indir** düğmesine bas. İndirme sen başlatmadan başlamaz.

Bir dosya hazırlanırken başka bir bağlantı ekleyebilirsin. Diğer işler, ana ekranı doldurmayan indirme listesinde kalır.

## Deneyim

### Aynı sadelik, iki görünüm

Siyah-beyaz cam yüzeyler, açık ve koyu tema, okunabilir kalite seçenekleri. Sistem görünümü ve azaltılmış hareket tercihleri de desteklenir.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/quality-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/quality-light.png">
  <img src="docs/images/quality-dark.png" alt="Akış kalite seçimi: MP4 ve MP3 türleri, çözünürlükler ve tahmini dosya boyutları" width="100%">
</picture>

<p align="center"><sub><a href="docs/images/quality-dark.png">Koyu görünüm</a> · <a href="docs/images/quality-light.png">Açık görünüm</a></sub></p>

### Telefonda da, sana göre

Mobil yerleşim ve ayrı bir ayarlar alanı. Dosya türünü, favori kaliteni, görünümü ve hesabını aynı yerden yönet.

<p align="center">
  <a href="docs/images/settings-dark.png"><img src="docs/images/settings-dark.png" alt="Akış ayarları: indirme tercihleri ve görünüm seçenekleri" width="68%"></a>
  &nbsp;
  <a href="docs/images/mobile-dark.png"><img src="docs/images/mobile-dark.png" alt="Akış mobil görünümü: hazırlanan dosya ve indirme düğmesi" width="27%"></a>
</p>

<sub>Ekran görüntüleri mevcut uygulamadan, örnek hesap ve medya verileriyle alınmıştır. Gerçek kullanıcı verisi içermez; platformlardan canlı indirme başarısını göstermez.</sub>

## İçeride neler var?

- **Video ve ses.** Kaynağın sunduğu video kaliteleri, MP4 çıktı ve 128 / 192 / 320 kbps MP3 seçenekleri.
- **Görünür hazırlama süreci.** İlerleme, mevcut olduğunda hız ve kalan süre, işlem iptali ve yeniden deneme.
- **İndirmeden önce önizleme.** Hazırlanan dosyayı, tarayıcının desteklediği biçimlerde oynatma.
- **Geçmiş ve tercihler.** Hesaba özel kayıtlar, filtreleme, yeniden hazırlama, favori kalite ve özel dosya adı.
- **Kişisel erişim.** E-posta/şifre girişi, yönetici onayı, profil düzenleme ve açık oturumları kapatma.
- **Mobil ve PWA.** Telefon yerleşimi, ana ekrana ekleme ve iOS paylaşım akışı.

## Her ekranda Akış

**[Web paneli](static/)** — HTML, CSS ve JavaScript ile hazırlanan ana arayüz. Ek bir istemci yüklemeden tarayıcıdan erişim.

**[Masaüstü](electron/README.md)** — Windows/Linux için Electron istemcisi. Yerel klasöre kaydetme, pano izleme ve sistem tepsisi özellikleri.

**[Tarayıcı eklentisi](eklenti/)** — Chromium tabanlı tarayıcılarda açık sekmenin bağlantısını Akış'a gönderme.

**[iOS Kestirmesi](ios-shortcut/KURULUM.md)** — iPhone paylaşım menüsünden kalite seçip indir; sunucunun hazırladığı uyumlu MP4, telefonda tekrar kodlanmadan Fotoğraflar'a gönderilir.

İstemciler çalışan bir Akış sunucusuna ve yetkili bir hesaba bağlanır.

## Kendi sunucunda çalıştır

**Python 3.11+ · Flask · SQLite · yt-dlp · FFmpeg · Deno**

```bash
git clone https://github.com/ardakrt/akis.git
cd akis
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-extractor.txt
```

Başlatmadan önce oturum anahtarını ve medya araçlarının yollarını ayarlamak gerekir (`.env.example` şablonuna bakabilirsin). **[Tam kurulum rehberi →](docs/SETUP.md)** ortam değişkenlerini, ilk hesabın onayını ve HTTPS/Gunicorn dağıtımını içerir.

> **Platform erişimi:** YouTube ve diğer platformların IP, oturum veya bot kontrolleri indirmeyi engelleyebilir. İçerik alma ve dosya hazırlama sunucuda çalışır; yalnızca tarayıcıda çalışan bir indirme motoru değildir. Her bağlantı için indirme garantisi verilmez.

## Geliştirme

<details>
<summary><strong>Proje yapısı ve testler</strong></summary>

```text
app.py                     Gunicorn/Flask WSGI giriş noktası
manage.py                  Üyelik yönetimi CLI giriş noktası
extractor_worker.py        Medya bilgisi çıkarma alt süreci girişi
photo_extract.py           Fotoğraf çıkarma alt süreci girişi
traffic_meter.py           İndirme trafiği sayaç girişi
akis/                      Akış çekirdek Python paketi (routes/, pipeline, accounts, vb.)
static/                    Web paneli, PWA ve paketlenmiş eklenti dosyaları
electron/                  Masaüstü istemcisi (Windows/Linux)
eklenti/                   Chromium tarayıcı eklentisi kaynağı
ios-shortcut/              iPhone kestirmesi kaynağı ve doğrulama araçları
scripts/                   Yardımcı derleme ve birleşik test çalıştırıcısı
dashboard/                 JellyPanel sunucu kontrol merkezi uzantısı
ops/                       Sunucu operasyonları (akis/, jellyfin/, infra/)
tests/                     Birim, tarayıcı ve alt sistem testleri (akis/, dashboard/, ops/, js/, browser/)
docs/                      Kurulum rehberi, mimari notlar ve ürün görselleri
```

```bash
# Tüm Python birim testleri + JS sözdizimi ve Node birim testleri
python scripts/run_tests.py

# Yalnızca Akış Python testleri
python scripts/run_tests.py --suite akis

# Playwright ve Chrome gerektiren tarayıcı senaryoları dahil tüm testler
python scripts/run_tests.py --browser

# Eklenti arşivini kaynaktan (eklenti/) yeniden üretme
python scripts/build_extension_zip.py
```

Tarayıcı testlerindeki `PLAYWRIGHT_MODULE`, Playwright modülünün kurulu olduğu konuma göre ayarlanabilir. Sahte API yanıtlarıyla çalışan arayüz testleri, gerçek platform indirmesini doğrulamaz.

README görsellerini güncellemek için Playwright ve Chrome kurulu ortamda `node docs/capture-readme.cjs` komutunu kullan. Çekim yalnızca yerel uygulama dosyalarını ve örnek API yanıtlarını kullanır.

</details>

<details>
<summary><strong>Veri, saklama ve çalışma sınırları</strong></summary>

- Dosya başına üst sınır **2 GB**, video süresi en fazla **30 dakika**dır.
- Hazırlanmış dosyalar geçicidir; sunucudaki temizleme süresi **1 saat**tir.
- Üyelikler ve geçmiş SQLite içinde tutulur. Veri dizinini yedekleme planına dahil et.
- Oturum sırları, çerezler, özel anahtarlar ve çalışma zamanı dosyaları depoya eklenmemelidir.

</details>

---

<p align="center">
  <img src="static/akis.svg" alt="" width="28" height="28"><br>
  <sub><strong>Akış</strong> · Linki bırak. Videonu al.<br>Kendi içeriklerin veya indirme iznin olan içerikler için.</sub>
</p>
