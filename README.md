# Akış

Flask ve `yt-dlp` tabanlı, koyu temalı kişisel video ve ses indirme arayüzü. YouTube, X, TikTok ve Instagram bağlantılarını tek bir web paneli üzerinden MP4 veya MP3 olarak hazırlayıp indirmeyi sağlar.

## Özellikler

- **Çoklu Platform Desteği**: YouTube, X, TikTok ve Instagram bağlantılarından video ve ses çıkarma.
- **Format ve Kalite Seçimi**: Çözünürlük bazlı MP4 video veya 128 / 192 / 320 kbps MP3 ses dönüştürme.
- **Toplu İşlem Kuyruğu**: Birden fazla bağlantıyı sıraya ekleme, canlı ilerleme takibi ve işlem iptali.
- **İndirme Geçmişi**: Hesaba özel geçmiş listesi, platform/tarih/tür filtreleme ve tek tıkla yeniden hazırlama.
- **Kişiselleştirilebilir Tercihler**: Varsayılan dosya türü, kalite tercihi ve özel dosya adı tanımlama.
- **Mobil ve PWA Desteği**: Ana ekrana eklenebilir web uygulaması kabuğu ve iOS Kestirmeler (Shortcuts) entegrasyonu.
- **Tarayıcı Eklentisi**: `eklenti/` dizinindeki Chromium (Chrome, Brave, Edge) eklentisi ile aktif sekmeden veya sayfa içi hızlı butonla tek tıkla indirme.
- **Masaüstü Uygulaması (Electron)**: `electron/` dizinindeki Windows/Linux masaüstü istemcisi ile doğrudan yerel klasöre kaydetme, pano izleme ve sistem tepsisi desteği.

## Gereksinimler

- Python 3.11+
- FFmpeg (`ffmpeg` ve `ffprobe`)
- `yt-dlp`

## Kurulum

Bağımlılıkları sanal ortam içine yükleyin:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Geliştirme

Uygulamayı yerel geliştirme modunda başlatmak için:

```bash
python app.py
```

Varsayılan olarak uygulama `http://127.0.0.1:8188/indir/` adresinde çalışır.

## Testler

Birim ve iş akışı testlerini çalıştırmak için:

```bash
python -m unittest discover -s tests -v
```

## Yerel Veri

Çalışma zamanı verileri (SQLite veritabanları, geçici medya dosyaları, yerel `.env` yapılandırmaları ve oturum çerezleri) Git sürüm kontrolüne dahil edilmez.
