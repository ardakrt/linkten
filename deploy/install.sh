#!/bin/bash
set -euo pipefail
trap 'rm -f ${DEPLOY_STAGE_DIR:-/tmp/linkten-deploy}/video-downloader.env' EXIT
test ! -e /opt/video-downloader/app.py
id videodl >/dev/null 2>&1 || sudo useradd --system --home-dir /var/lib/video-downloader --shell /sbin/nologin videodl
sudo install -d -o opc -g opc /opt/video-downloader /opt/video-downloader/bin
sudo install -d -o videodl -g videodl -m 700 /var/lib/video-downloader
tar -xf ${DEPLOY_STAGE_DIR:-/tmp/linkten-deploy}/video-downloader-source.tar -C /opt/video-downloader
python3 -m venv /opt/video-downloader/.venv
/opt/video-downloader/.venv/bin/pip install --disable-pip-version-check -r /opt/video-downloader/requirements.txt
curl -fL --retry 2 https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp_linux_aarch64 -o /opt/video-downloader/bin/yt-dlp
curl -fL --retry 2 https://github.com/yt-dlp/yt-dlp/releases/latest/download/SHA2-256SUMS -o /opt/video-downloader/bin/SHA2-256SUMS
cd /opt/video-downloader/bin
grep ' yt-dlp_linux_aarch64$' SHA2-256SUMS | sed 's/yt-dlp_linux_aarch64/yt-dlp/' | sha256sum -c -
curl -fL --retry 2 https://github.com/denoland/deno/releases/latest/download/deno-aarch64-unknown-linux-gnu.zip -o deno.zip
unzip -o deno.zip
rm deno.zip
sudo install -m 755 ${DEPLOY_STAGE_DIR:-/tmp/linkten-deploy}/.local/bin/ffmpeg /opt/video-downloader/bin/ffmpeg
if test -f ${DEPLOY_STAGE_DIR:-/tmp/linkten-deploy}/.local/bin/ffprobe; then sudo install -m 755 ${DEPLOY_STAGE_DIR:-/tmp/linkten-deploy}/.local/bin/ffprobe /opt/video-downloader/bin/ffprobe; fi
chmod 755 yt-dlp deno
sudo install -o root -g root -m 600 ${DEPLOY_STAGE_DIR:-/tmp/linkten-deploy}/video-downloader.env /etc/video-downloader.env
sudo chown -R root:root /opt/video-downloader
sudo install -m 644 /opt/video-downloader/deploy/video-downloader.service /etc/systemd/system/video-downloader.service
sudo systemctl daemon-reload
sudo systemctl enable --now video-downloader.service
sleep 2
curl -fsS http://127.0.0.1:8188/indir/api/session
sudo install -d -m 755 /etc/nginx/snippets
sudo install -m 644 /opt/video-downloader/deploy/00-linkten-limits.conf /etc/nginx/conf.d/00-linkten-limits.conf
sudo install -m 644 /opt/video-downloader/deploy/cloudflare-ips.conf /etc/nginx/conf.d/cloudflare-ips.conf
sudo install -m 644 /opt/video-downloader/deploy/linkten-api-locations.conf /etc/nginx/snippets/linkten-api-locations.conf
sudo install -m 644 /opt/video-downloader/deploy/video-downloader.conf /etc/nginx/conf.d/video-downloader.conf
installed_domain_conf=0
if test -f /etc/letsencrypt/live/linkten.app/fullchain.pem && test -f /etc/letsencrypt/live/legacy.example.com/fullchain.pem; then
    sudo install -m 644 /opt/video-downloader/deploy/video-domain.conf /etc/nginx/conf.d/video-domain.conf
    installed_domain_conf=1
fi
if ! sudo nginx -t; then
    sudo rm -f /etc/nginx/conf.d/video-downloader.conf /etc/nginx/conf.d/00-linkten-limits.conf /etc/nginx/conf.d/cloudflare-ips.conf /etc/nginx/snippets/linkten-api-locations.conf
    if test "$installed_domain_conf" -eq 1; then
        sudo rm -f /etc/nginx/conf.d/video-domain.conf
    fi
    exit 1
fi
sudo systemctl reload nginx
rm -f ${DEPLOY_STAGE_DIR:-/tmp/linkten-deploy}/video-downloader.env
echo INSTALLED
