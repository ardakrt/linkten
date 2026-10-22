# Akış yedekten geri yükleme

Yedekler restic ile şifrelenir ve Google Drive'da `ServerBackups/akis-restic` altında tutulur.
Restic parolası yedekten ayrı saklanır: `/root/.config/restic/akis.password` (yerel kopya `.private/akis-backup-pass.txt`).

## Hızlı kontrol

```bash
export RESTIC_REPOSITORY=rclone:gdrive:ServerBackups/akis-restic
export RESTIC_PASSWORD_FILE=/root/.config/restic/akis.password
export RESTIC_CACHE_DIR=/opt/backups/akis/restic-cache
export RCLONE_CONFIG=/root/.config/rclone/rclone.conf
restic -o rclone.program=/usr/local/bin/rclone \
  -o "rclone.args=serve restic --stdio --config /root/.config/rclone/rclone.conf --tpslimit 3 --bwlimit 4M --transfers 1 --checkers 2" \
  snapshots --tag akis
```

## Tam geri yükleme

Önce servisi durdur ve deneme yap:

```bash
sudo systemctl stop video-downloader
sudo akis-restore --snapshot latest --target /var/tmp/akis-restore
```

Çıktı doğruysa gerçekten yükle:

```bash
sudo akis-restore --apply --snapshot latest --target /var/tmp/akis-restore
```

Restic yedeği çalışma kopyasındaki `/opt/backups/akis/staging/...` yollarını saklar. `akis-restore --apply`
önce snapshot'ı geçici hedefe açar, ardından staging içeriğini (`var`, `etc`, `opt`, `usr`, `root`)
özgün konumlarına kopyalar. `--target /` güvenlik için kabul edilmez.
Ardından sahiplik ve izinleri kontrol et:

```bash
sudo chown -R videodl:videodl /var/lib/video-downloader
sudo chown root:root /etc/video-downloader.env /etc/video-downloader-members.key
sudo chmod 600 /etc/video-downloader.env /etc/video-downloader-members.key
sudo systemctl daemon-reload
sudo systemctl start video-downloader
curl -fsS http://127.0.0.1:8188/indir/api/session
```

## Yalnızca üyelik veritabanı

```bash
sudo systemctl stop video-downloader
export RESTIC_REPOSITORY=rclone:gdrive:ServerBackups/akis-restic
export RESTIC_PASSWORD_FILE=/root/.config/restic/akis.password
export RESTIC_CACHE_DIR=/opt/backups/akis/restic-cache
export RCLONE_CONFIG=/root/.config/rclone/rclone.conf
restic -o rclone.program=/usr/local/bin/rclone \
  -o "rclone.args=serve restic --stdio --config /root/.config/rclone/rclone.conf --tpslimit 3 --bwlimit 4M --transfers 1 --checkers 2" \
  dump latest /opt/backups/akis/staging/var/lib/video-downloader/members.sqlite3 > /tmp/members.sqlite3
python3 -c "import sqlite3; c=sqlite3.connect('/tmp/members.sqlite3'); print(c.execute('PRAGMA integrity_check').fetchone()[0])"
sudo install -o videodl -g videodl -m 600 /tmp/members.sqlite3 /var/lib/video-downloader/members.sqlite3
sudo systemctl start video-downloader
```

`sqlite3` CLI sunucuda yoksa yukarıdaki Python doğrulaması yeterlidir.

## Notlar

- Yedekten dönen dosyalar arasında SSH anahtarları, kullanıcı parolaları ve işletim sistemi dosyaları yoktur.
- Yeni sunucuda `videodl` kullanıcısı, nginx, Python, rclone ve restic kurulu olmalıdır.
- TLS sertifikaları yedekten gelir; ardından `certbot renew --dry-run` çalıştır.
- Restic parolası kaybolursa yedekler açılamaz; parolayı password manager'da ayrıca sakla.
- Silinen hesap verileri, yasal metinde belirtildiği üzere en fazla 6 aylık yedek döneminde kalabilir.
