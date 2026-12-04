(function (root) {
  'use strict';

  function normalizePlatformUrl(raw) {
    if (!raw || typeof raw !== 'string') return null;
    const trimmed = raw.trim();
    if (!trimmed || trimmed.length > 2048) return null;
    try {
      const u = new URL(trimmed);
      if ((u.protocol !== 'https:' && u.protocol !== 'http:') || u.username || u.password) {
        return null;
      }
      if (u.port && !((u.protocol === 'https:' && u.port === '443') || (u.protocol === 'http:' && u.port === '80'))) {
        return null;
      }
      const httpsUrl = u.protocol === 'http:' ? 'https://' + trimmed.slice(7) : trimmed;
      const host = u.hostname.toLowerCase();
      const path = u.pathname.replace(/\/+$/, '');

      if (host === 'youtu.be') {
        const m = path.match(/^\/([A-Za-z0-9_-]{11})$/);
        return m ? { url: 'https://youtu.be/' + m[1], platform: 'YouTube' } : null;
      }

      if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
        const plat = host === 'music.youtube.com' ? 'YouTube Music' : 'YouTube';
        const v = u.searchParams.get('v') || '';
        if (path === '/watch' && /^[A-Za-z0-9_-]{11}$/.test(v)) {
          return { url: 'https://' + (host === 'music.youtube.com' ? 'music.youtube.com' : 'www.youtube.com') + '/watch?v=' + v, platform: plat };
        }
        const sm = path.match(/^\/(shorts|embed)\/([A-Za-z0-9_-]{11})$/);
        if (sm) {
          return { url: 'https://www.youtube.com/' + sm[1] + '/' + sm[2], platform: plat };
        }
        const list = u.searchParams.get('list') || '';
        if (path === '/playlist' && /^(?!WL$|LL$)[A-Za-z0-9_-]{10,120}$/.test(list)) {
          return { url: 'https://' + (host === 'music.youtube.com' ? 'music.youtube.com' : 'www.youtube.com') + '/playlist?list=' + list, platform: plat };
        }
        return null;
      }

      if (['x.com', 'www.x.com', 'mobile.x.com', 'm.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host)) {
        const xm = path.match(/^\/((?:[^/]+\/status|i\/(?:web\/)?status)\/\d+(?:\/(?:video|photo)\/\d+)?)$/);
        return xm ? { url: 'https://x.com/' + xm[1], platform: 'X' } : null;
      }

      if (['instagram.com', 'www.instagram.com'].includes(host)) {
        const im = path.match(/^\/(p|reel|reels|tv)\/([A-Za-z0-9_-]+)$/);
        if (im) {
          return { url: 'https://www.instagram.com/' + im[1] + '/' + im[2] + '/', platform: 'Instagram' };
        }
        const ism = path.match(/^\/share\/(?:(p|reel|reels|tv)\/)?([A-Za-z0-9_-]+)$/);
        if (ism) {
          const sharePath = ism[1] ? 'share/' + ism[1] + '/' + ism[2] + '/' : 'share/' + ism[2] + '/';
          return { url: 'https://www.instagram.com/' + sharePath, platform: 'Instagram' };
        }
        return null;
      }

      if (['open.spotify.com', 'play.spotify.com'].includes(host)) {
        const spm = path.match(/^(?:\/intl-[a-z]{2}(?:-[a-z]{2})?)?\/(track|playlist|album)\/([A-Za-z0-9]{10,32})$/);
        return spm ? { url: 'https://open.spotify.com/' + spm[1] + '/' + spm[2], platform: 'Spotify' } : null;
      }

      if (['fb.watch', 'www.fb.watch'].includes(host)) {
        const fbw = path.match(/^\/([A-Za-z0-9._-]+)$/);
        return fbw ? { url: 'https://' + host + '/' + fbw[1], platform: 'Facebook' } : null;
      }

      if (['facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'mbasic.facebook.com'].includes(host)) {
        if (['/watch', '/watch/live', '/video.php', '/video/video.php'].includes(path)) {
          const vid = u.searchParams.get('v') || u.searchParams.get('video_id') || '';
          if (/^[A-Za-z0-9._-]+$/.test(vid)) {
            const param = u.searchParams.get('v') ? 'v' : 'video_id';
            return { url: 'https://www.facebook.com' + path + '?' + param + '=' + encodeURIComponent(vid), platform: 'Facebook' };
          }
          return null;
        }
        if (path === '/video/embed') {
          const vid = u.searchParams.get('video_id') || '';
          return /^[A-Za-z0-9._-]+$/.test(vid)
            ? { url: 'https://www.facebook.com/video/embed?video_id=' + encodeURIComponent(vid), platform: 'Facebook' }
            : null;
        }
        if (['/permalink.php', '/story.php'].includes(path)) {
          const story = u.searchParams.get('story_fbid') || u.searchParams.get('v') || '';
          if (/^[A-Za-z0-9._-]+$/.test(story)) {
            const p = new URLSearchParams();
            if (u.searchParams.get('story_fbid')) p.set('story_fbid', story);
            else p.set('v', story);
            if (u.searchParams.get('id')) p.set('id', u.searchParams.get('id'));
            return { url: 'https://www.facebook.com' + path + '?' + p.toString(), platform: 'Facebook' };
          }
          return null;
        }
        const fm = path.match(/^\/((?:reel|reels)\/[A-Za-z0-9._-]+|share\/(?:[rvp]\/)?[A-Za-z0-9._-]+|[^/]+\/videos\/(?:[^/]+\/)?[A-Za-z0-9._-]+|[^/]+\/posts\/[A-Za-z0-9._-]+|groups\/[^/]+\/(?:permalink|posts)\/[A-Za-z0-9._-]+(?:\/[A-Za-z0-9._-]+)?|events\/[A-Za-z0-9._-]+(?:\/posts\/[A-Za-z0-9._-]+)?)$/);
        return fm ? { url: 'https://www.facebook.com/' + fm[1], platform: 'Facebook' } : null;
      }

      if (['tiktok.com', 'www.tiktok.com', 'm.tiktok.com'].includes(host)) {
        const tm = path.match(/^(\/@[\w.-]+\/(?:video|photo)\/\d+|\/t\/[\w-]+)$/);
        return tm ? { url: 'https://www.tiktok.com' + tm[1], platform: 'TikTok' } : null;
      }

      if (['vm.tiktok.com', 'vt.tiktok.com'].includes(host)) {
        const vm = path.match(/^\/([\w-]+)$/);
        return vm ? { url: 'https://' + host + '/' + vm[1], platform: 'TikTok' } : null;
      }

      if (host === 'v.redd.it') {
        return /^\/[A-Za-z0-9]+$/.test(path) ? { url: httpsUrl, platform: 'Reddit' } : null;
      }
      if (['reddit.com', 'www.reddit.com', 'old.reddit.com', 'new.reddit.com', 'np.reddit.com'].includes(host)) {
        return /^\/(?:r\/[^/]+\/(?:comments|s)|user\/[^/]+\/comments|comments)\/[A-Za-z0-9]+(?:\/[^/]+)*$/.test(path)
          ? { url: httpsUrl, platform: 'Reddit' }
          : null;
      }

      if (host === 'on.soundcloud.com') {
        return /^\/[A-Za-z0-9_-]+$/.test(path) ? { url: httpsUrl, platform: 'SoundCloud' } : null;
      }
      if (['soundcloud.com', 'www.soundcloud.com', 'm.soundcloud.com'].includes(host)) {
        return /^\/[A-Za-z0-9_.-]+\/(?:sets\/)?[A-Za-z0-9_.-]+$/.test(path) ? { url: httpsUrl, platform: 'SoundCloud' } : null;
      }

      if (host === 'clips.twitch.tv') {
        return /^\/[A-Za-z0-9_-]+$/.test(path) ? { url: httpsUrl, platform: 'Twitch' } : null;
      }
      if (['twitch.tv', 'www.twitch.tv', 'm.twitch.tv'].includes(host)) {
        return /^\/(?:[A-Za-z0-9_]+\/clip\/[A-Za-z0-9_-]+|videos\/\d+)$/.test(path)
          ? { url: httpsUrl, platform: 'Twitch' }
          : null;
      }

      if (host === 'pin.it') {
        return /^\/[A-Za-z0-9_-]+$/.test(path) ? { url: httpsUrl, platform: 'Pinterest' } : null;
      }
      if (/^(?:(?:www|[a-z]{2})\.)?pinterest\.(?:com|co\.uk|de|fr|es|ca|jp|it|pt|com\.au|com\.mx)$/.test(host)) {
        return /^\/pin\/[A-Za-z0-9_-]+$/.test(path) ? { url: httpsUrl, platform: 'Pinterest' } : null;
      }

      if (['threads.net', 'www.threads.net', 'threads.com', 'www.threads.com'].includes(host)) {
        return /^\/(?:@[^/]+\/post\/[A-Za-z0-9_-]+(?:\/media)?|t\/[A-Za-z0-9_-]+)$/.test(path)
          ? { url: httpsUrl, platform: 'Threads' }
          : null;
      }

      if (['bsky.app', 'www.bsky.app'].includes(host)) {
        return /^\/profile\/[^/]+\/post\/[A-Za-z0-9_-]+$/.test(path) ? { url: httpsUrl, platform: 'Bluesky' } : null;
      }

      if (host === 'player.vimeo.com') {
        return /^\/video\/\d+$/.test(path) ? { url: httpsUrl, platform: 'Vimeo' } : null;
      }
      if (['vimeo.com', 'www.vimeo.com'].includes(host)) {
        return /^\/(?:\d+(?:\/[A-Za-z0-9]+)?|channels\/[^/]+\/\d+)$/.test(path)
          ? { url: httpsUrl, platform: 'Vimeo' }
          : null;
      }

      return null;
    } catch {
      return null;
    }
  }

  function detectPlatform(raw) {
    const res = normalizePlatformUrl(raw);
    return res ? res.platform : '';
  }

  function supportedLink(raw) {
    return Boolean(normalizePlatformUrl(raw));
  }

  const api = {
    detectPlatform,
    normalizeVideoUrl: normalizePlatformUrl,
    supportedLink,
  };

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.LinktenPlatforms = api;
    root.AkisPlatforms = api;
    root.detectPlatform = detectPlatform;
  }
})(typeof window !== 'undefined' ? window : globalThis);
