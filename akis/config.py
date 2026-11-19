"""Shared constants, limits, platform allowlists, and runtime settings for Akış."""

from pathlib import Path
import os
import re

BASE = '/indir'

MAX_BYTES = 2 * 1024 ** 3
TTL = 3600
MEMBER_PENDING = 4
GUEST_PENDING = 1
GUEST_IP_PENDING = 2
GUEST_GLOBAL_PENDING = 4
MEMBER_DISK_BYTES = 4 * MAX_BYTES
GUEST_DISK_BYTES = 300 * 1024 * 1024
GUEST_MAX_DURATION = 900
MIN_FREE_BYTES = 4 * MAX_BYTES + 1024 ** 3  # Two transfers with merge space and a 1 GiB reserve.

MAX_EPHEMERAL_COOKIE_BYTES = 48 * 1024
PREWARM_MAX_SECONDS = 60
PREWARM_MAX_BYTES = 25 * 1024 * 1024

ACTIVE = ('queued', 'inspecting', 'downloading', 'cancelling')

DOMAINS = {
    'youtube.com': 'YouTube',
    'youtu.be': 'YouTube',
    'x.com': 'X',
    'twitter.com': 'X',
    'tiktok.com': 'TikTok',
    'instagram.com': 'Instagram',
    'facebook.com': 'Facebook',
    'fb.watch': 'Facebook',
}

HOSTS = {
    'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be',
    'x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com',
    'tiktok.com', 'www.tiktok.com', 'm.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com',
    'instagram.com', 'www.instagram.com',
    'facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'mbasic.facebook.com',
    'fb.watch', 'www.fb.watch',
}

PLATFORM_COOKIE_DOMAINS = {
    'YouTube': ('youtube.com',),
    'X': ('x.com', 'twitter.com'),
    'Instagram': ('instagram.com',),
    'Facebook': ('facebook.com', 'fb.com'),
    'TikTok': ('tiktok.com',),
}

BAD_WARP_PREFIXES = ('2a09:bac1:',)

DEFAULT_GOOGLE_CLIENT_ID = '455219079331-pb9upn4nqi3ucbltvecnrrjd9nv6970r.apps.googleusercontent.com'


def load_runtime_env(root: Path) -> dict:
    """Read runtime path and integration configuration from environment variables."""
    data_dir = Path(os.environ.get('DATA_DIR', root / 'data'))
    data_dir.mkdir(parents=True, exist_ok=True)
    return {
        'DATA': data_dir,
        'MEMBERS_ADMIN_KEY': os.environ.get('MEMBERS_ADMIN_KEY', ''),
        'YTDLP': os.environ.get('YTDLP', '/opt/video-downloader/bin/yt-dlp'),
        'FFMPEG': os.environ.get('FFMPEG_DIR', '/opt/video-downloader/bin'),
        'DENO': os.environ.get('DENO', '/opt/video-downloader/bin/deno'),
        'YOUTUBE_COOKIES': Path(os.environ.get('YOUTUBE_COOKIES_FILE', '/var/lib/video-downloader/youtube-cookies.txt')),
        'YOUTUBE_PROXY': os.environ.get('YOUTUBE_PROXY', '').strip(),
        'GOOGLE_CLIENT_ID': os.environ.get('GOOGLE_CLIENT_ID', DEFAULT_GOOGLE_CLIENT_ID).strip(),
        'NGINX_ACCEL': os.environ.get('NGINX_ACCEL', '0') == '1',
        'DOWNLOAD_RATE': os.environ.get('DOWNLOAD_RATE', '64M'),
        'EXTENSION_IDS': frozenset(
            item.strip() for item in os.environ.get('EXTENSION_IDS', '').split(',')
            if re.fullmatch(r'[a-p]{32}', item.strip())
        ),
        'YTDLP_WORKER_PYTHON': os.environ.get('YTDLP_WORKER_PYTHON', ''),
        'EXTRACTOR_POOL_SIZE': max(1, min(4, int(os.environ.get('EXTRACTOR_POOL_SIZE', '4')))),
        'WARP_CLI': os.environ.get('WARP_CLI', '/usr/bin/warp-cli'),
    }
