const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { spawn, spawnSync } = require('child_process');

const YTDLP_RELEASE_BASE = 'https://github.com/yt-dlp/yt-dlp/releases/latest/download';

function normalizeVideoUrl(raw) {
  if (!raw || typeof raw !== 'string') return null;
  try {
    const u = new URL(raw.trim());
    if (u.protocol !== 'https:') return null;
    const host = u.hostname.toLowerCase();
    const cleanPath = u.pathname.replace(/\/+$/, '');

    if (host === 'youtu.be') {
      const m = cleanPath.match(/^\/([A-Za-z0-9_-]{11})$/);
      return m ? `https://youtu.be/${m[1]}` : null;
    }
    if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
      const v = u.searchParams.get('v') || '';
      if (cleanPath === '/watch' && /^[A-Za-z0-9_-]{11}$/.test(v)) {
        return `https://www.youtube.com/watch?v=${v}`;
      }
      const sm = cleanPath.match(/^\/(shorts|embed)\/([A-Za-z0-9_-]{11})$/);
      return sm ? `https://www.youtube.com/${sm[1]}/${sm[2]}` : null;
    }
    if (['open.spotify.com', 'play.spotify.com'].includes(host)) {
      const sp = cleanPath.match(/^(?:\/intl-[a-z]{2}(?:-[a-z]{2})?)?\/(track|playlist|album)\/([A-Za-z0-9]{10,32})$/);
      return sp ? `https://open.spotify.com/${sp[1]}/${sp[2]}` : null;
    }
    if (['x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host)) {
      const xm = cleanPath.match(/^\/((?:[^/]+\/status|i\/(?:web\/)?status)\/\d+(?:\/video\/\d+)?)/);
      return xm ? `https://x.com/${xm[1]}` : null;
    }
    if (['instagram.com', 'www.instagram.com'].includes(host)) {
      const im = cleanPath.match(/^\/(p|reel|reels|tv)\/([A-Za-z0-9_-]+)/);
      return im ? `https://www.instagram.com/${im[1]}/${im[2]}/` : null;
    }
    if (['tiktok.com', 'www.tiktok.com', 'm.tiktok.com'].includes(host)) {
      const tm = cleanPath.match(/^(\/@[\w.-]+\/(?:video|photo)\/\d+|\/t\/[A-Za-z0-9_-]+)/);
      return tm ? `https://www.tiktok.com${tm[1]}` : null;
    }
    if (['vm.tiktok.com', 'vt.tiktok.com'].includes(host)) {
      const vm = cleanPath.match(/^\/([A-Za-z0-9_-]+)$/);
      return vm ? `https://${host}/${vm[1]}` : null;
    }
    if (['facebook.com', 'www.facebook.com', 'm.facebook.com', 'mbasic.facebook.com', 'web.facebook.com'].includes(host)) {
      if (cleanPath === '/watch' || cleanPath === '/watch/') {
        const v = (u.searchParams.get('v') || '').trim();
        if (/^\d+$/.test(v)) return `https://www.facebook.com/watch/?v=${v}`;
      }
      if (cleanPath === '/permalink.php') {
        const storyId = (u.searchParams.get('story_fbid') || '').trim();
        const fbId = (u.searchParams.get('id') || '').trim();
        if (storyId && fbId) {
          return `https://www.facebook.com/permalink.php?story_fbid=${encodeURIComponent(storyId)}&id=${encodeURIComponent(fbId)}`;
        }
      }
      const fm = cleanPath.match(/^\/(?:share\/(?:[rvp]\/)?[A-Za-z0-9_.-]+|reel\/\d+|reels\/\d+|[^/]+\/(?:videos|posts)\/(?:[^/]+\/)?\d+|video\.php)/);
      return fm ? `https://www.facebook.com${cleanPath}${u.search}` : null;
    }
    if (host === 'fb.watch' || host === 'www.fb.watch') {
      const fwm = cleanPath.match(/^\/([A-Za-z0-9_-]+)/);
      return fwm ? `https://fb.watch/${fwm[1]}/` : null;
    }
    if (host === 'v.redd.it' && /^\/[A-Za-z0-9]+$/.test(cleanPath)) return raw.trim();
    if (['reddit.com', 'www.reddit.com', 'old.reddit.com', 'new.reddit.com', 'np.reddit.com'].includes(host)
      && /^\/(?:r\/[^/]+\/(?:comments|s)|user\/[^/]+\/comments|comments)\/[A-Za-z0-9]+(?:\/[^/]+)*$/.test(cleanPath)) {
      return raw.trim();
    }
    if ((host === 'on.soundcloud.com' && /^\/[A-Za-z0-9_-]+$/.test(cleanPath))
      || (['soundcloud.com', 'www.soundcloud.com', 'm.soundcloud.com'].includes(host)
        && /^\/[A-Za-z0-9_.-]+\/(?:sets\/)?[A-Za-z0-9_.-]+$/.test(cleanPath))) {
      return raw.trim();
    }
    if ((host === 'clips.twitch.tv' && /^\/[A-Za-z0-9_-]+$/.test(cleanPath))
      || (['twitch.tv', 'www.twitch.tv', 'm.twitch.tv'].includes(host)
        && /^\/(?:[A-Za-z0-9_]+\/clip\/[A-Za-z0-9_-]+|videos\/\d+)$/.test(cleanPath))) {
      return raw.trim();
    }
    if ((host === 'pin.it' && /^\/[A-Za-z0-9_-]+$/.test(cleanPath))
      || (['pinterest.com', 'www.pinterest.com', 'tr.pinterest.com'].includes(host)
        && /^\/pin\/[A-Za-z0-9_-]+$/.test(cleanPath))) {
      return raw.trim();
    }
    if (['threads.net', 'www.threads.net', 'threads.com', 'www.threads.com'].includes(host)
      && /^\/(?:@[^/]+\/post\/[A-Za-z0-9_-]+(?:\/media)?|t\/[A-Za-z0-9_-]+)$/.test(cleanPath)) {
      return raw.trim();
    }
    if (['bsky.app', 'www.bsky.app'].includes(host)
      && /^\/profile\/[^/]+\/post\/[A-Za-z0-9_-]+$/.test(cleanPath)) {
      return raw.trim();
    }
    if ((host === 'player.vimeo.com' && /^\/video\/\d+$/.test(cleanPath))
      || (['vimeo.com', 'www.vimeo.com'].includes(host)
        && /^\/(?:\d+(?:\/[A-Za-z0-9]+)?|channels\/[^/]+\/\d+)$/.test(cleanPath))) {
      return raw.trim();
    }
    return null;
  } catch {
    return null;
  }
}

function detectPlatform(rawUrl) {
  try {
    const u = new URL(rawUrl);
    if (u.protocol !== 'https:') return '';
    const host = u.hostname.toLowerCase();
    if (host === 'music.youtube.com') return 'YouTube Music';
    if (host === 'youtu.be' || host === 'youtube.com' || host.endsWith('.youtube.com')) return 'YouTube';
    if (host === 'open.spotify.com' || host === 'play.spotify.com') return 'Spotify';
    if (host === 'x.com' || host.endsWith('.x.com') || host === 'twitter.com' || host.endsWith('.twitter.com')) return 'X';
    if (host === 'instagram.com' || host.endsWith('.instagram.com')) return 'Instagram';
    if (host === 'tiktok.com' || host.endsWith('.tiktok.com')) return 'TikTok';
    if (host === 'facebook.com' || host.endsWith('.facebook.com') || host === 'fb.watch' || host.endsWith('.fb.watch')) return 'Facebook';
    if (host === 'v.redd.it' || host === 'reddit.com' || host.endsWith('.reddit.com')) return 'Reddit';
    if (host === 'soundcloud.com' || host.endsWith('.soundcloud.com')) return 'SoundCloud';
    if (host === 'twitch.tv' || host.endsWith('.twitch.tv')) return 'Twitch';
    if (host === 'pin.it' || host === 'pinterest.com' || host.endsWith('.pinterest.com')) return 'Pinterest';
    if (host === 'threads.net' || host.endsWith('.threads.net') || host === 'threads.com' || host.endsWith('.threads.com')) return 'Threads';
    if (host === 'bsky.app' || host.endsWith('.bsky.app')) return 'Bluesky';
    if (host === 'vimeo.com' || host.endsWith('.vimeo.com')) return 'Vimeo';
    return '';
  } catch {
    return '';
  }
}

function sanitizeFilename(rawName, fallback = 'linkten-video') {
  const cleaned = String(rawName || '')
    .replace(/[\\/:*?"<>|\x00-\x1f]+/g, ' ')
    .replace(/\s+/g, ' ')
    .replace(/^[.\s]+|[.\s]+$/g, '')
    .slice(0, 96);
  return cleaned || fallback;
}

function getDownloadDir(downloadsRoot) {
  return path.join(path.resolve(downloadsRoot), 'Linkten');
}

function isPathInsideDir(targetPath, baseDir) {
  if (!targetPath || typeof targetPath !== 'string' || !baseDir) return false;
  try {
    const resolvedBase = path.resolve(baseDir);
    const resolvedTarget = path.resolve(targetPath);
    const rel = path.relative(resolvedBase, resolvedTarget);
    return Boolean(rel) && !rel.startsWith('..') && !path.isAbsolute(rel);
  } catch {
    return false;
  }
}

function ytDlpAssetName(platform = process.platform, arch = process.arch) {
  if (platform === 'win32') return arch === 'ia32' ? 'yt-dlp_x86.exe' : 'yt-dlp.exe';
  if (platform === 'darwin') return 'yt-dlp_macos';
  return arch === 'arm64' ? 'yt-dlp_linux_aarch64' : 'yt-dlp_linux';
}

function parseSha256Sums(sumsText, assetName) {
  const escaped = assetName.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const match = String(sumsText || '').match(new RegExp(`^([a-f0-9]{64})\\s+\\*?${escaped}$`, 'im'));
  return match ? match[1].toLowerCase() : null;
}

function commandWorks(cmd, versionArg = '--version') {
  try {
    const res = spawnSync(cmd, [versionArg], {
      stdio: 'ignore',
      windowsHide: true,
      timeout: 3000
    });
    return res.status === 0;
  } catch {
    return false;
  }
}

function findFfmpeg({ userDataDir = '', resourcesPath = '', platform = process.platform } = {}) {
  const exe = platform === 'win32' ? 'ffmpeg.exe' : 'ffmpeg';
  const candidates = [];
  if (userDataDir) candidates.push(path.join(userDataDir, 'bin', exe));
  if (resourcesPath) candidates.push(path.join(resourcesPath, 'bin', exe));
  if (platform === 'win32') {
    candidates.push('C:\\ffmpeg\\bin\\ffmpeg.exe');
    if (process.env.LOCALAPPDATA) {
      candidates.push(path.join(process.env.LOCALAPPDATA, 'Microsoft', 'WinGet', 'Links', 'ffmpeg.exe'));
    }
  }
  for (const cand of candidates) {
    if (cand && fs.existsSync(cand) && commandWorks(cand, '-version')) {
      return cand;
    }
  }
  if (commandWorks('ffmpeg', '-version')) return 'ffmpeg';
  return null;
}

async function ensureYtDlpBinary({
  userDataDir,
  resourcesPath = '',
  platform = process.platform,
  arch = process.arch,
  fetchImpl = globalThis.fetch,
  onStatus
} = {}) {
  const asset = ytDlpAssetName(platform, arch);
  const localBinDir = path.join(userDataDir, 'bin');
  const localTarget = path.join(localBinDir, asset);
  const bundled = resourcesPath ? path.join(resourcesPath, 'bin', asset) : '';

  if (bundled && fs.existsSync(bundled) && fs.statSync(bundled).size > 100 * 1024) {
    return bundled;
  }
  if (fs.existsSync(localTarget) && fs.statSync(localTarget).size > 100 * 1024) {
    return localTarget;
  }
  if (commandWorks('yt-dlp', '--version')) {
    return 'yt-dlp';
  }
  if (typeof fetchImpl !== 'function') {
    throw new Error('Yerel indirme motoru indirilemedi (fetch kullanılamıyor).');
  }

  onStatus?.({
    statusText: 'Yerel motor indiriliyor…',
    details: 'İlk kullanım için yt-dlp indiriliyor (tek seferlik)',
    progress: null
  });

  const sumsRes = await fetchImpl(`${YTDLP_RELEASE_BASE}/SHA2-256SUMS`);
  if (!sumsRes.ok) {
    throw new Error(`Motor doğrulama dosyası alınamadı (HTTP ${sumsRes.status}).`);
  }
  const expectedHash = parseSha256Sums(await sumsRes.text(), asset);
  if (!expectedHash) {
    throw new Error(`yt-dlp SHA-256 doğrulama kaydı bulunamadı (${asset}).`);
  }

  const binRes = await fetchImpl(`${YTDLP_RELEASE_BASE}/${asset}`);
  if (!binRes.ok) {
    throw new Error(`yt-dlp indirilemedi (HTTP ${binRes.status}).`);
  }
  const buf = Buffer.from(await binRes.arrayBuffer());
  if (buf.length < 100 * 1024) {
    throw new Error('İndirilen yt-dlp dosyası eksik görünüyor.');
  }
  const actualHash = crypto.createHash('sha256').update(buf).digest('hex').toLowerCase();
  if (actualHash !== expectedHash) {
    throw new Error('yt-dlp SHA-256 bütünlük doğrulaması başarısız oldu.');
  }

  fs.mkdirSync(localBinDir, { recursive: true });
  const tmpTarget = `${localTarget}.${process.pid}.tmp`;
  fs.writeFileSync(tmpTarget, buf);
  if (platform !== 'win32') {
    fs.chmodSync(tmpTarget, 0o755);
  }
  fs.renameSync(tmpTarget, localTarget);
  return localTarget;
}

function buildYtDlpArgs({
  url,
  outputTemplate,
  mode = 'video',
  quality = 'best',
  videoIndex = 1,
  ffmpegLocation = null
}) {
  const safeMode = mode === 'audio' ? 'audio' : 'video';
  if (safeMode === 'audio' && !ffmpegLocation) {
    throw new Error('MP3 dönüştürme için sistemde FFmpeg bulunamadı. MP4 olarak indirebilirsin.');
  }

  const safeIndex = Math.max(1, Math.min(20, Number.parseInt(videoIndex, 10) || 1));
  const args = [
    '--no-config',
    '--no-warnings',
    '--newline',
    '--no-mtime',
    '--playlist-items',
    String(safeIndex),
    '--progress',
    '--progress-template',
    'download:AKIS_PROG|%(progress._percent_str)s|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.speed)s'
  ];

  if (ffmpegLocation) {
    args.push('--ffmpeg-location', ffmpegLocation);
  }

  if (safeMode === 'audio') {
    const br = [128, 192, 256, 320].includes(Number(quality)) ? String(quality) : '192';
    args.push('-f', 'ba/b', '-x', '--audio-format', 'mp3', '--audio-quality', `${br}K`);
  } else {
    const height = Number(quality);
    if (Number.isInteger(height) && height >= 144 && height <= 4320) {
      if (ffmpegLocation) {
        args.push(
          '-f',
          `bv*[height<=${height}]+ba/b[height<=${height}]/bv*+ba/b`,
          '--merge-output-format',
          'mp4'
        );
      } else {
        args.push('-f', `b[height<=${height}][ext=mp4]/b[height<=${height}]/b[ext=mp4]/b`);
      }
    } else if (ffmpegLocation) {
      args.push('-f', 'bv*+ba/b', '--merge-output-format', 'mp4');
    } else {
      args.push('-f', 'b[ext=mp4]/b');
    }
  }

  args.push('--print', 'after_move:AKIS_FILE|%(filepath)s', '-o', outputTemplate, '--', url);
  return args;
}

function parseYtDlpLine(line) {
  const text = String(line || '').trim();
  if (!text) return null;
  if (text.startsWith('AKIS_FILE|')) {
    return { type: 'file', filePath: text.slice('AKIS_FILE|'.length).trim() };
  }
  if (text.startsWith('AKIS_PROG|')) {
    const [, pctRaw = '', dlRaw = '', totRaw = '', estRaw = '', speedRaw = ''] = text.split('|');
    const pctNum = Number.parseFloat(pctRaw.replace('%', '').trim());
    const dl = Number.parseInt(dlRaw, 10);
    const total = Number.parseInt(totRaw, 10) || Number.parseInt(estRaw, 10) || 0;
    const speed = Number.parseFloat(speedRaw);
    const parts = ['Bilgisayardan indiriliyor'];
    if (Number.isFinite(dl) && dl > 0) {
      parts.push(
        (dl / 1048576).toFixed(1) +
        (total > 0 ? ' / ' + (total / 1048576).toFixed(1) : '') +
        ' MB'
      );
    }
    if (Number.isFinite(speed) && speed > 0) {
      parts.push((speed / 1048576).toFixed(1) + ' MB/sn');
    }
    return {
      type: 'progress',
      statusText: 'Bilgisayardan indiriliyor…',
      details: parts.join(' · '),
      progress: Number.isFinite(pctNum) ? Math.max(0, Math.min(100, pctNum)) : null
    };
  }
  if (/^\[(?:Merger|Fixup|VideoRemuxer)/i.test(text)) {
    return { type: 'progress', statusText: 'Ses ve video birleştiriliyor…', details: 'FFmpeg', progress: 99 };
  }
  if (/^\[ExtractAudio\]/i.test(text)) {
    return { type: 'progress', statusText: 'MP3 dosyasına dönüştürülüyor…', details: 'FFmpeg', progress: 99 };
  }
  return null;
}

function killProcessTree(child) {
  if (!child || child.killed) return;
  try {
    if (process.platform === 'win32' && child.pid) {
      spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], {
        stdio: 'ignore',
        windowsHide: true
      });
    } else {
      child.kill('SIGTERM');
    }
  } catch {
    // Ignore kill errors
  }
}

module.exports = {
  normalizeVideoUrl,
  detectPlatform,
  sanitizeFilename,
  getDownloadDir,
  isPathInsideDir,
  ytDlpAssetName,
  parseSha256Sums,
  findFfmpeg,
  ensureYtDlpBinary,
  buildYtDlpArgs,
  parseYtDlpLine,
  killProcessTree
};
