"""Bounded route comparison. Never prints cookies, tokens, or signed media URLs."""
import json
import pathlib
import shlex
import subprocess
import urllib.parse

config = {}
for line in pathlib.Path('/etc/video-downloader.env').read_text().splitlines():
    if line.strip() and not line.lstrip().startswith('#') and '=' in line:
        key, value = line.split('=', 1)
        words = shlex.split(value)
        config[key] = words[0] if words else ''
proxy = config.get('YOUTUBE_PROXY', '')
parsed = urllib.parse.urlsplit(proxy)
print(json.dumps({'proxy_host': parsed.hostname, 'proxy_port': parsed.port,
                  'proxy_type': parsed.scheme,
                  'runtime': config.get('YTDLP_WORKER_PYTHON'),
                  'cookies_present': pathlib.Path(config.get('YOUTUBE_COOKIES_FILE',
                      '/var/lib/video-downloader/youtube-cookies.txt')).is_file()}), flush=True)
base = [config.get('YTDLP_WORKER_PYTHON') or '/opt/video-downloader/yt-runtime/bin/python',
        '-m', 'yt_dlp', '--ignore-config', '--no-playlist', '--socket-timeout', '12',
        '--retries', '0', '--js-runtimes', 'deno:/opt/video-downloader/bin/deno',
        '--skip-download', '--dump-single-json']
for label, options in [('configured', ['--proxy', proxy]), ('direct', [])]:
    try:
        result = subprocess.run(['/usr/sbin/runuser', '-u', 'videodl', '--'] + base +
            options + ['https://www.youtube.com/watch?v=Jl5QUftEcJk'],
            capture_output=True, text=True, timeout=45)
        report = {'route': label, 'returncode': result.returncode,
                  'bot_gate': 'not a bot' in result.stderr.lower()}
        if result.returncode == 0:
            report['formats'] = len(json.loads(result.stdout).get('formats', []))
        else:
            report['warnings'] = [line[:400] for line in result.stderr.splitlines()
                                  if line.startswith(('ERROR:', 'WARNING:'))][-5:]
        print(json.dumps(report), flush=True)
    except subprocess.TimeoutExpired:
        print(json.dumps({'route': label, 'timeout': True}), flush=True)
