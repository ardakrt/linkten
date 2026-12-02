# Akış kurulumu

Aşağıdaki komutlar Linux/macOS üzerinde yerel geliştirme içindir. Python **3.11+**, **FFmpeg** (`ffmpeg` ve `ffprobe`) ve **Deno** komutlarının kurulu olması gerekir. Windows'ta ortam değişkenlerini PowerShell sözdizimiyle ayarlamalısın; üretimde Gunicorn Linux üzerinde çalışır.

### 1. Kaynak kodu ve bağımlılıklar

```bash
git clone https://github.com/ardakrt/akis.git
cd akis

python3 -m venv .venv
source .venv/bin/activate

python -m pip install -r requirements.txt -r requirements-extractor.txt
```

Fotoğraf çıkarma (`photo_extract.py`) `gallery-dl` kullanır ve isteğe bağlıdır. Yalnızca Instagram/X fotoğraf galerisi özelliğini kullanacaksan ayrı bir sanal ortama kur:

```bash
python3 -m venv photo-runtime
photo-runtime/bin/pip install -r requirements-photo.txt
```

Yorumlayıcı `PHOTO_EXTRACT_PYTHON` ile geçersiz kılınabilir; varsayılan `photo-runtime/bin/python`. Kurulmazsa fotoğraf galerisi özelliği devre dışı kalır, video indirme etkilenmez.

Depo özelse klonlama için GitHub hesabının erişim yetkisi bulunmalıdır.

### 2. Ortam değişkenleri

Aynı terminal oturumunda:

```bash
export SESSION_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export DATA_DIR="$PWD/data"
export YTDLP="$VIRTUAL_ENV/bin/yt-dlp"
export FFMPEG_DIR="$(dirname "$(command -v ffmpeg)")"
export DENO="$(command -v deno)"
```

- `SESSION_SECRET`: Güçlü ve gizli bir oturum anahtarı. Kalıcı kurulumda her başlatmada aynı değeri kullan.
- `DATA_DIR`: Üyelikler, iş kayıtları ve geçici dosyaların tutulacağı yazılabilir dizin.
- `YTDLP`: yt-dlp çalıştırılabilir dosyasının yolu.
- `FFMPEG_DIR`: `ffmpeg` ve `ffprobe` dosyalarını içeren dizin.
- `DENO`: Deno çalıştırılabilir dosyasının yolu.

Uygulama bu değerleri işlem ortamından okur. Bir `.env` dosyası oluşturmak tek başına yeterli değildir; değişkenler başlatan süreç tarafından yüklenmelidir. Oturum anahtarlarını ve çerezleri Git'e ekleme.

### 3. Geliştirme sunucusu

```bash
flask --app app run --host 127.0.0.1 --port 8188
```

Panel yolu: **`http://127.0.0.1:8188/indir/`**.

Uygulama güvenli oturum çerezleri kullanır. Tam giriş akışını HTTPS üzerinden doğrula; geliştirme sunucusunu doğrudan internete açma.

### 4. İlk hesabı onaylama

Panelden kayıt oluşturduktan sonra aşağıdaki örnekte `sen@example.com` değerini değiştir. Uygulamayla aynı `DATA_DIR` ayarını kullanan terminalden ilk hesabı onaylayabilirsin:

```bash
python - <<'PY'
import os
import sqlite3
from pathlib import Path
from accounts import Accounts

path = Path(os.environ['DATA_DIR']) / 'members.sqlite3'
# Buraya panelde kayıt olduğun e-posta adresini yaz.
email = 'sen@example.com'.strip().lower()
with sqlite3.connect(path) as db:
    row = db.execute('SELECT id FROM members WHERE email = ?', (email,)).fetchone()
if row is None:
    raise SystemExit('Hesap bulunamadı. Önce panelden kayıt ol.')
Accounts(path).manage(row[0], 'approve')
print('Hesap onaylandı.')
PY
```

Bu işlem yalnızca kendi kurulumuna yönetici erişimin varsa kullanılmalıdır. Sonraki üyelikler mevcut yönetim entegrasyonuyla yönetilebilir.

### Üretim ortamı

HTTPS sonlandıran bir Nginx ters proxy arkasında Gunicorn kullanılır. İşlem kuyruğu uygulama sürecinde tutulduğu için **tek worker** ile çalıştırılmalıdır:

```bash
gunicorn --workers 1 --threads 4 --bind 127.0.0.1:8188 app:app
```

Ortam değişkenlerini servis yapılandırmasına taşı; veritabanları ve medya için kalıcı, yazılabilir bir veri dizini kullan. Bu depo, her ortam için hazır bir tek komutluk kurulum paketi değildir; mevcut sunucu yolları kendi kurulumuna göre uyarlanmalıdır.


[← README’ye dön](../README.md)
