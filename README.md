# Linkten

Flask ve `yt-dlp` tabanlı, çok dilli kişisel video, ses ve fotoğraf indirme uygulaması. 14 desteklenen platformdan bağlantıları tek bir web arayüzü, PWA, iOS Kestirmeler ve Chromium tarayıcı eklentisi üzerinden hazırlayıp indirir.

## Özellikler

- **14 Platform Desteği**: YouTube, YouTube Music, Spotify, X (Twitter), Instagram, TikTok, Facebook, Reddit, SoundCloud, Twitch, Pinterest, Threads, Bluesky ve Vimeo.
- **Video, Ses ve Fotoğraf Seçenekleri**: Çözünürlük bazlı MP4 video, MP3 / M4A / Opus / FLAC ses formatları, fotoğraf albümleri (JPG / ZIP), altyazı (SRT / VTT) ve SponsorBlock desteği.
- **Toplu İşlem Kuyruğu ve Canlı Takip**: Birden fazla bağlantıyı sıraya ekleme, SSE ile canlı ilerleme takibi, toplu ZIP arşivi ve işlem iptali.
- **İndirme Geçmişi ve Profil**: Hesaba özel geçmiş listesi, platform/tarih/tür filtreleme, tek tıkla yeniden hazırlama ve isteğe bağlı herkese açık profil sayfası.
- **Çok Dilli Arayüz**: Türkçe, İngilizce, Almanca, İspanyolca, Fransızca ve Portekizce (`static/locales/`).
- **Mobil, PWA ve iOS Kestirmeler**: Çevrimdışı destekli PWA kabuğu (`static/sw.js`, `static/manifest.webmanifest`) ve iOS Kestirmeler (`static/ios/LINKTEN-v16.shortcut`).
- **Tarayıcı Eklentisi**: `eklenti/` dizinindeki Chromium (Chrome, Brave, Edge) eklentisi (`static/linkten-chrome-extension.zip`) ile aktif sekmeden veya sayfa içi hızlı butonla tek tıkla indirme.

## Gereksinimler

- Python 3.11+
- FFmpeg (`ffmpeg` ve `ffprobe`)
- `yt-dlp`
- Node.js 18+ (isteğe bağlı — istemci/eklenti testleri için)

## Kurulum

Bağımlılıkları sanal ortam içine yükleyin:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Geliştirme

Uygulama mantığı `linkten/` paketinde yer alır; yerel geliştirme sunucusunu başlatmak için:

```bash
python app.py
```

Varsayılan olarak uygulama `http://127.0.0.1:8188/indir/` adresinde çalışır.

Statik varlıkların `?v=<hash>` sürümlerini, `.client.json` dil paketlerini ve ön-sıkıştırılmış `.gz` dosyalarını senkronize etmek için:

```bash
python scripts/optimize_static.py
```

## Testler

Çalışma dizinindeki `data/` klasörünü kirletmeden izole birim ve iş akışı testlerini çalıştırmak için:

```bash
# Linux / macOS
PYTHONDONTWRITEBYTECODE=1 DATA_DIR=$(mktemp -d) python -B -m unittest discover -s tests -v

# Windows (PowerShell)
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:DATA_DIR = Join-Path $env:TEMP ("linkten-test-" + [guid]::NewGuid().ToString("N"))
python -B -m unittest discover -s tests -v
```

İstemci ve Chrome eklentisi Node testleri:

```bash
node tests/test_queue_layout.cjs
node tests/test_m1_clients.cjs
```

## Yerel Veri

Çalışma zamanı verileri (SQLite veritabanları, geçici medya dosyaları, yerel `.env` yapılandırmaları ve oturum çerezleri) Git sürüm kontrolüne dahil edilmez.
