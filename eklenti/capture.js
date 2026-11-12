(() => {
  const ALLOWED_MEDIA_HOST_RE = /(?:^|\.)(?:video\.twimg\.com|twimg\.com|fbcdn\.net|cdninstagram\.com|tiktokcdn(?:-[a-z0-9]+)?\.com|tiktokcdn\.com|tiktokv\.com|musical\.ly)$/i;

  function isPlayableMediaUrl(raw) {
    if (!raw || typeof raw !== 'string') return false;
    try {
      const u = new URL(raw.replace(/\\u002F/gi, '/').replace(/\\\//g, '/').replace(/&amp;/g, '&').trim());
      if (u.protocol !== 'https:') return false;
      if (!ALLOWED_MEDIA_HOST_RE.test(u.hostname)) return false;
      const lower = u.href.toLowerCase();
      if (lower.includes('.m3u8') || lower.includes('.mpd')) return false;
      if (/[?&](?:bytestart|byteend|range)=/i.test(u.search)) return false;
      return /\.mp4(?:$|[?#])/i.test(u.href) || u.searchParams.get('mime_type') === 'video_mp4';
    } catch {
      return false;
    }
  }

  function cleanMediaUrl(raw) {
    const normalized = String(raw)
      .replace(/\\u0026/gi, '&')
      .replace(/\\u002F/gi, '/')
      .replace(/\\\//g, '/')
      .replace(/&amp;/g, '&')
      .trim();
    const u = new URL(normalized);
    u.hash = '';
    return u.href;
  }

  function extractTweetStatusId(rawUrl) {
    const match = String(rawUrl || '').match(/\/status\/(\d+)/);
    return match ? match[1] : '';
  }

  function collectReactVariants(expectedUrl) {
    const results = [];
    const targetId = extractTweetStatusId(expectedUrl);
    const roots = [...document.querySelectorAll('article, [data-testid="tweet"], [data-testid="videoPlayer"]')];
    const visited = new Set();

    function scanObject(obj, depth) {
      if (!obj || typeof obj !== 'object' || depth > 24 || visited.has(obj)) return;
      visited.add(obj);
      if (Array.isArray(obj)) {
        const mp4s = obj.filter(
          (item) => item && typeof item === 'object' && item.content_type === 'video/mp4' && isPlayableMediaUrl(item.url)
        );
        if (mp4s.length) {
          mp4s.sort((a, b) => (Number(b.bitrate) || 0) - (Number(a.bitrate) || 0));
          const best = mp4s[0];
          try {
            results.push({
              url: cleanMediaUrl(best.url),
              bitrate: Number(best.bitrate) || 0,
              score: 900 + Math.min(99, Math.floor((Number(best.bitrate) || 0) / 100000)),
              source: 'x-variants'
            });
          } catch {
            // Skip malformed variant URL
          }
          return;
        }
        for (let i = 0; i < Math.min(obj.length, 30); i++) scanObject(obj[i], depth + 1);
        return;
      }
      const keys = Object.keys(obj);
      for (const key of keys) {
        if (key.startsWith('_') || key === 'stateNode' || key === 'return' || key === 'alternate' || key === 'ownerDocument') continue;
        try {
          scanObject(obj[key], depth + 1);
        } catch {
          // Ignore locked/getter React internals
        }
      }
    }

    for (const el of roots) {
      if (targetId && el.tagName === 'ARTICLE') {
        const hasStatusLink = [...el.querySelectorAll('a[href*="/status/"]')].some((a) => a.href.includes(`/status/${targetId}`));
        if (!hasStatusLink) continue;
      }
      for (const prop of Object.keys(el)) {
        if (prop.startsWith('__reactProps$') || prop.startsWith('__reactFiber$')) {
          scanObject(el[prop], 0);
        }
      }
      if (results.length && targetId) break;
    }
    return results;
  }

  function collectDomVideos() {
    const out = [];
    for (const video of document.querySelectorAll('video')) {
      const urls = [video.currentSrc, video.src, ...[...video.querySelectorAll('source')].map((s) => s.src)];
      for (const candidate of urls) {
        if (!isPlayableMediaUrl(candidate)) continue;
        try {
          const rect = video.getBoundingClientRect();
          const visibleBonus = rect.width > 120 && rect.height > 120 ? 100 : 0;
          out.push({
            url: cleanMediaUrl(candidate),
            bitrate: 0,
            score: 700 + visibleBonus + Math.min(90, Math.floor((video.videoHeight || 0) / 24)),
            height: video.videoHeight || 0,
            source: 'dom-video'
          });
        } catch {
          // Ignore
        }
      }
    }
    return out;
  }

  function collectInlineJsonVideos() {
    const out = [];
    const patterns = [
      /"(browser_native_hd_url|playable_url_quality_hd|hd_src_no_ratelimit|hd_src)"\s*:\s*"(https?:[^"]+)"/g,
      /"(browser_native_sd_url|playable_url|sd_src_no_ratelimit|sd_src|video_url)"\s*:\s*"(https?:[^"]+)"/g
    ];
    for (const script of document.querySelectorAll('script')) {
      const text = script.textContent || '';
      if (text.length < 40 || text.length > 2_000_000) continue;
      if (!text.includes('fbcdn.net') && !text.includes('cdninstagram.com') && !text.includes('twimg.com')) continue;
      for (const [tierIndex, regex] of patterns.entries()) {
        regex.lastIndex = 0;
        let match;
        while ((match = regex.exec(text)) !== null) {
          if (!isPlayableMediaUrl(match[2])) continue;
          try {
            out.push({
              url: cleanMediaUrl(match[2]),
              bitrate: 0,
              score: tierIndex === 0 ? 850 : 650,
              label: tierIndex === 0 ? 'HD' : 'SD',
              source: match[1]
            });
          } catch {
            // Ignore
          }
          if (out.length >= 12) return out;
        }
      }
    }
    return out;
  }

  function collectPerformanceVideos() {
    const out = [];
    if (typeof performance?.getEntriesByType !== 'function') return out;
    for (const entry of performance.getEntriesByType('resource')) {
      if (!isPlayableMediaUrl(entry.name)) continue;
      try {
        out.push({
          url: cleanMediaUrl(entry.name),
          bitrate: 0,
          score: 500 + Math.min(80, Math.floor((entry.encodedBodySize || 0) / 131072)),
          source: 'resource'
        });
      } catch {
        // Ignore
      }
    }
    return out;
  }

  function collectPageMedia(expectedUrl = '') {
    const raw = [
      ...collectReactVariants(expectedUrl),
      ...collectInlineJsonVideos(),
      ...collectDomVideos(),
      ...collectPerformanceVideos()
    ];
    const deduped = new Map();
    for (const item of raw) {
      const existing = deduped.get(item.url);
      if (!existing || item.score > existing.score) {
        deduped.set(item.url, item);
      }
    }
    const streams = [...deduped.values()]
      .sort((a, b) => b.score - a.score)
      .slice(0, 8)
      .map((item, idx) => ({
        index: idx + 1,
        url: item.url,
        ext: 'mp4',
        mime: 'video/mp4',
        label: item.label || (item.height ? `${item.height}p` : item.bitrate ? `${Math.round(item.bitrate / 1000)} kbps` : 'MP4'),
        source: item.source
      }));
    return {
      ok: streams.length > 0,
      pageUrl: location.href,
      title: document.title || '',
      streams
    };
  }

  if (typeof globalThis !== 'undefined') {
    globalThis.__akisCollectPageMedia = collectPageMedia;
  }
  return collectPageMedia();
})();
