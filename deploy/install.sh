#!/bin/bash
set -euo pipefail
test ! -e /opt/video-downloader/app.py
id videodl >/dev/null 2>&1 || sudo useradd --system --home-dir /var/lib/video-downloader --shell /sbin/nologin videodl
sudo install -d -o opc -g opc /opt/video-downloader /opt/video-downloader/bin
sudo install -d -o videodl -g videodl -m 700 /var/lib/video-downloader
tar -xf /home/opc/video-downloader-source.tar -C /opt/video-downloader
sudo dnf -y install python3.11
python3.11 -m venv /opt/video-downloader/.venv
/opt/video-downloader/.venv/bin/pip install --disable-pip-version-check -r /opt/video-downloader/requirements.txt
python3.11 -m venv /opt/video-downloader/yt-runtime
/opt/video-downloader/yt-runtime/bin/pip install --disable-pip-version-check -r /opt/video-downloader/requirements-extractor.txt
curl -fL --retry 2 https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_linux_aarch64 -o /opt/video-downloader/bin/yt-dlp
curl -fL --retry 2 https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS -o /opt/video-downloader/bin/SHA2-256SUMS
cd /opt/video-downloader/bin
grep ' yt-dlp_linux_aarch64$' SHA2-256SUMS | sed 's/yt-dlp_linux_aarch64/yt-dlp/' | sha256sum -c -
curl -fL --retry 2 https://github.com/denoland/deno/releases/latest/download/deno-aarch64-unknown-linux-gnu.zip -o deno.zip
unzip -o deno.zip
rm deno.zip
sudo install -m 755 /home/opc/.local/bin/ffmpeg /opt/video-downloader/bin/ffmpeg
if test -f /home/opc/.local/bin/ffprobe; then sudo install -m 755 /home/opc/.local/bin/ffprobe /opt/video-downloader/bin/ffprobe; fi
chmod 755 yt-dlp deno
sudo install -o root -g root -m 600 /home/opc/video-downloader.env /etc/video-downloader.env
sudo sed -i '/^YTDLP_WORKER_PYTHON=/d' /etc/video-downloader.env
printf '\nYTDLP_WORKER_PYTHON=/opt/video-downloader/yt-runtime/bin/python\n' | sudo tee -a /etc/video-downloader.env > /dev/null
sudo chown -R root:root /opt/video-downloader
sudo install -m 644 /opt/video-downloader/deploy/video-downloader.service /etc/systemd/system/video-downloader.service
sudo systemctl daemon-reload
sudo systemctl enable --now video-downloader.service
sleep 2
curl -fsS http://127.0.0.1:8188/indir/api/session
sudo install -m 644 /opt/video-downloader/deploy/video-downloader.conf /etc/nginx/conf.d/video-downloader.conf
if ! sudo nginx -t; then
    sudo rm /etc/nginx/conf.d/video-downloader.conf
    exit 1
fi
sudo systemctl reload nginx
rm /home/opc/video-downloader.env
echo INSTALLED
