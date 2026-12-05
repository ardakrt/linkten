/* Linkten Share Preview — Open Full-Screen Cinema Viewing Player */
(() => {
  'use strict';

  const lt = (key, fallback, params) => {
    let text = window.__t ? window.__t(key, fallback, params) : fallback;
    if (params && typeof text === 'string') {
      for (const [k, v] of Object.entries(params)) {
        text = text.replaceAll(`{${k}}`, String(v));
      }
    }
    return text;
  };

  const PLAYER_ICONS = {
    play: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M7 5.2v13.6c0 .7.78 1.13 1.38.76l11-6.8a.9.9 0 0 0 0-1.52l-11-6.8A.9.9 0 0 0 7 5.2Z" fill="currentColor" stroke="none"/></svg>',
    pause: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><rect x="6.5" y="5" width="4" height="14" rx="1.3" fill="currentColor" stroke="none"/><rect x="13.5" y="5" width="4" height="14" rx="1.3" fill="currentColor" stroke="none"/></svg>',
    replay: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7M3 4v5h5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    volHigh: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M11 5.4 6.2 9H3.5a1 1 0 0 0-1 1v4a1 1 0 0 0 1 1h2.7L11 18.6a.6.6 0 0 0 1-.48V5.88a.6.6 0 0 0-1-.48Z" fill="currentColor" stroke="none"/><path d="M15.4 8.6a4.8 4.8 0 0 1 0 6.8M18.3 6.2a8.2 8.2 0 0 1 0 11.6"/></svg>',
    volLow: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M11 5.4 6.2 9H3.5a1 1 0 0 0-1 1v4a1 1 0 0 0 1 1h2.7L11 18.6a.6.6 0 0 0 1-.48V5.88a.6.6 0 0 0-1-.48Z" fill="currentColor" stroke="none"/><path d="M15.4 8.6a4.8 4.8 0 0 1 0 6.8"/></svg>',
    volMute: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M11 5.4 6.2 9H3.5a1 1 0 0 0-1 1v4a1 1 0 0 0 1 1h2.7L11 18.6a.6.6 0 0 0 1-.48V5.88a.6.6 0 0 0-1-.48Z" fill="currentColor" stroke="none"/><path d="m21.5 9.2-5.6 5.6m0-5.6 5.6 5.6"/></svg>',
    loop: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/></svg>',
    settings: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><circle cx="12" cy="12" r="3.2"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09c-.66 0-1.25.4-1.51 1Z"/></svg>',
    fitFill: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M8 10V8.5h1.5M16 14v1.5h-1.5"/></svg>',
    fitContain: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2.5"/><rect x="7.5" y="8.5" width="9" height="7" rx="1"/></svg>',
    pip: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><rect x="2" y="4" width="20" height="15" rx="2.5"/><rect x="12" y="11" width="8" height="6" rx="1.2" fill="currentColor" stroke="none"/></svg>',
    fsEnter: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/></svg>',
    fsExit: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"/></svg>',
  };

  function renderSkipIcon(direction, secs) {
    const isBack = direction === 'back';
    const arc = isBack
      ? '<path d="M13.8 10A10.6 10.6 0 1 1 8.4 15.2" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/><path d="M16.6 5.6 12.6 9.8l4.4 3.4" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>'
      : '<path d="M22.2 10A10.6 10.6 0 1 0 27.6 15.2" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/><path d="M19.4 5.6 23.4 9.8l-4.4 3.4" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>';
    return `<svg viewBox="0 0 36 36" width="38" height="38" aria-hidden="true">${arc}<text x="18" y="23.4" text-anchor="middle" font-size="11.2" font-weight="700" fill="currentColor" stroke="none" style="font-family:inherit;font-variant-numeric:tabular-nums">${secs}</text></svg>`;
  }

  function formatClock(sec) {
    if (!Number.isFinite(sec) || sec < 0) return '0:00';
    const total = Math.floor(sec);
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    return h > 0
      ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
      : `${m}:${String(s).padStart(2, '0')}`;
  }

  function showToast(title, description = '') {
    if (window.AkisCommon?.toast) {
      window.AkisCommon.toast(title, description);
      return;
    }
    let region = document.getElementById('sonnerToaster');
    if (!region) {
      region = document.createElement('ol');
      region.id = 'sonnerToaster';
      region.className = 'sonner-toaster';
      region.setAttribute('aria-live', 'polite');
      document.body.append(region);
    }
    const item = document.createElement('li');
    item.className = 'sonner-toast';
    item.setAttribute('role', 'status');
    const copy = document.createElement('div');
    copy.className = 'sonner-toast-copy';
    const strong = document.createElement('strong');
    strong.textContent = title;
    copy.append(strong);
    if (description) {
      const span = document.createElement('span');
      span.textContent = description;
      copy.append(span);
    }
    item.append(copy);
    while (region.children.length >= 3) region.firstElementChild?.remove();
    region.append(item);
    setTimeout(() => {
      item.classList.add('is-closing');
      setTimeout(() => item.remove(), 220);
    }, 3200);
  }

  /* Homepage-Style Room Spotlight + Stage Cover Ambience Driven by Video */
  function createCinemaAmbientSync(shell, stageEl) {
    const pageImg = document.getElementById('pageAmbientImg');
    const pageCanvas = document.getElementById('pageAmbientCanvas');
    const stageImg = stageEl?.querySelector('img.share-stage-backdrop') || null;
    const stageCanvas = stageEl?.querySelector('canvas.share-stage-canvas') || null;

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const reducedTrans = window.matchMedia('(prefers-reduced-transparency: reduce)');

    for (const img of [pageImg, stageImg]) {
      if (!img) continue;
      img.addEventListener('error', () => {
        img.hidden = true;
        img.removeAttribute('src');
        if (img === pageImg) pageImg.classList.remove('is-ready');
      });
    }

    const SIZE = 48;
    const buf = document.createElement('canvas');
    buf.width = SIZE;
    buf.height = SIZE;
    const bCtx = buf.getContext('2d', { alpha: false });
    const pCtx = pageCanvas?.getContext('2d', { alpha: false }) || null;
    const sCtx = stageCanvas?.getContext('2d', { alpha: false }) || null;

    let canvasActivated = false;
    let tainted = false;
    let rvfcId = 0;
    let timerId = 0;
    let activeVideo = null;
    let lastSample = 0;

    function activateCanvasLayers() {
      if (canvasActivated) return;
      canvasActivated = true;
      if (pageCanvas) {
        pageCanvas.hidden = false;
        requestAnimationFrame(() => pageCanvas.classList.add('is-ready'));
        if (pageImg) {
          pageImg.classList.remove('is-ready');
          pageImg.hidden = true;
        }
      }
      if (stageCanvas) {
        stageCanvas.hidden = false;
        if (stageImg) stageImg.hidden = true;
      }
      document.body.classList.add('has-scene-ambient');
      shell.classList.add('has-ambient');
    }

    function sampleVideo(video, alpha = 0.14) {
      if (tainted || !bCtx || !video || reducedTrans.matches) return false;
      if (video.readyState < 2 || !video.videoWidth || !video.videoHeight) return false;
      try {
        bCtx.globalAlpha = canvasActivated ? alpha : 1;
        bCtx.drawImage(video, 0, 0, SIZE, SIZE);
        if (!canvasActivated) {
          const px = bCtx.getImageData(0, 0, SIZE, SIZE).data;
          let sum = 0;
          const step = 16 * 4;
          let count = 0;
          for (let i = 0; i < px.length; i += step) {
            sum += px[i] + px[i + 1] + px[i + 2];
            count += 3;
          }
          const avgLum = count ? sum / count : 0;
          const hasPosterBackdrop = Boolean(stageImg && !stageImg.hidden && stageImg.naturalWidth > 0);
          if (video.paused && hasPosterBackdrop && avgLum < 12) {
            return false;
          }
        }
        if (pCtx) pCtx.drawImage(buf, 0, 0);
        if (sCtx) sCtx.drawImage(buf, 0, 0);
        activateCanvasLayers();
        return true;
      } catch {
        tainted = true;
        return false;
      }
    }

    function stopLoop() {
      if (rvfcId && activeVideo?.cancelVideoFrameCallback) {
        try {
          activeVideo.cancelVideoFrameCallback(rvfcId);
        } catch {}
        rvfcId = 0;
      }
      if (timerId) {
        clearInterval(timerId);
        timerId = 0;
      }
    }

    function startLoop(video) {
      stopLoop();
      activeVideo = video;
      if (tainted || reducedTrans.matches || reducedMotion.matches) return;
      const intervalMs = 90;
      const stepAlpha = 0.12;
      if (typeof video.requestVideoFrameCallback === 'function') {
        const step = (now) => {
          if (video.paused || video.ended || tainted) {
            rvfcId = 0;
            return;
          }
          if (now - lastSample >= intervalMs) {
            lastSample = now;
            sampleVideo(video, stepAlpha);
          }
          rvfcId = video.requestVideoFrameCallback(step);
        };
        rvfcId = video.requestVideoFrameCallback(step);
      } else {
        timerId = setInterval(() => {
          if (video.paused || video.ended || tainted) {
            stopLoop();
            return;
          }
          sampleVideo(video, stepAlpha);
        }, intervalMs);
      }
    }

    return { sampleVideo, startLoop, stopLoop };
  }

  function createScrubber(media, fallbackDuration = 0) {
    const isVideo = media?.tagName === 'VIDEO';
    const wrap = document.createElement('div');
    wrap.className = 'share-scrubber';
    wrap.tabIndex = 0;
    wrap.setAttribute('role', 'slider');
    wrap.setAttribute('aria-label', lt('share.playback_position', 'Oynatma konumu'));
    wrap.setAttribute('aria-valuemin', '0');
    wrap.setAttribute('aria-valuemax', '100');
    wrap.setAttribute('aria-valuenow', '0');

    const track = document.createElement('div');
    track.className = 'share-scrub-track';
    const buf = document.createElement('span');
    buf.className = 'share-scrub-buf';
    const hoverFill = document.createElement('span');
    hoverFill.className = 'share-scrub-hover';
    const fill = document.createElement('span');
    fill.className = 'share-scrub-fill';
    const thumb = document.createElement('span');
    thumb.className = 'share-scrub-thumb';
    const tip = document.createElement('span');
    tip.className = 'share-scrub-tip';

    let previewWrap = null;
    let previewFrame = null;
    let previewCanvas = null;
    let previewCtx = null;
    let previewW = 160;
    let previewH = 90;
    let previewVideo = null;
    let previewFailed = false;
    let previewReady = false;
    let previewSeeking = false;
    let pendingTime = null;
    let activeBucket = null;
    let lastHoverRatio = null;
    const frameCache = new Map();
    const MAX_CACHED_FRAMES = 40;

    if (isVideo) {
      previewWrap = document.createElement('div');
      previewWrap.className = 'share-scrub-preview is-time-only';
      previewWrap.hidden = true;
      previewFrame = document.createElement('div');
      previewFrame.className = 'share-scrub-frame';
      previewCanvas = document.createElement('canvas');
      previewCanvas.className = 'share-scrub-canvas';
      previewCtx = previewCanvas.getContext('2d', { alpha: false });
      previewFrame.append(previewCanvas);
      previewWrap.append(previewFrame, tip);
      track.append(buf, hoverFill, fill);
      wrap.append(track, thumb, previewWrap);
    } else {
      tip.hidden = true;
      track.append(buf, hoverFill, fill);
      wrap.append(track, thumb, tip);
    }

    let dragging = false;
    const getDur = () =>
      Number.isFinite(media.duration) && media.duration > 0
        ? media.duration
        : Number(fallbackDuration) || 0;

    function syncPreviewDimensions(vw, vh) {
      if (!previewFrame || !previewCanvas || !vw || !vh) return;
      const ratio = vw / vh;
      if (ratio < 0.85) {
        previewH = 144;
        previewW = Math.max(76, Math.round(previewH * ratio));
      } else if (ratio <= 1.15) {
        previewW = 114;
        previewH = 114;
      } else {
        previewW = 176;
        previewH = Math.max(78, Math.round(previewW / ratio));
      }
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      previewFrame.style.width = `${previewW}px`;
      previewFrame.style.height = `${previewH}px`;
      const targetCw = Math.round(previewW * dpr);
      const targetCh = Math.round(previewH * dpr);
      if (previewCanvas.width !== targetCw || previewCanvas.height !== targetCh) {
        previewCanvas.width = targetCw;
        previewCanvas.height = targetCh;
      }
    }

    function bucketStep(dur) {
      if (dur <= 20) return 0.25;
      if (dur <= 90) return 0.5;
      return Math.max(1, dur / 120);
    }

    function positionPreview(ratio) {
      if (!previewWrap || ratio === null) return;
      const rect = wrap.getBoundingClientRect();
      if (!rect.width) return;
      const cardW = previewWrap.offsetWidth || (previewReady ? previewW + 10 : 54);
      const halfW = cardW / 2;
      const px = Math.max(halfW + 2, Math.min(Math.max(halfW + 2, rect.width - halfW - 2), ratio * rect.width));
      previewWrap.style.left = `${px}px`;
    }

    function paintFrame(source) {
      if (!previewCtx || !previewCanvas || !previewWrap) return false;
      try {
        previewCtx.drawImage(source, 0, 0, previewCanvas.width, previewCanvas.height);
        previewReady = true;
        previewWrap.classList.remove('is-time-only');
        positionPreview(lastHoverRatio);
        return true;
      } catch {
        previewFailed = true;
        previewWrap.classList.add('is-time-only');
        return false;
      }
    }

    function cacheCurrentFrame(bucketKey) {
      if (!previewCanvas || previewFailed) return;
      try {
        const snap = document.createElement('canvas');
        snap.width = previewCanvas.width;
        snap.height = previewCanvas.height;
        const sCtx = snap.getContext('2d', { alpha: false });
        if (!sCtx) return;
        sCtx.drawImage(previewCanvas, 0, 0);
        if (frameCache.size >= MAX_CACHED_FRAMES) {
          const oldestKey = frameCache.keys().next().value;
          frameCache.delete(oldestKey);
        }
        frameCache.set(bucketKey, snap);
      } catch {}
    }

    function flushPreviewSeek() {
      if (!previewVideo || previewFailed || previewSeeking || pendingTime === null) return;
      if (previewVideo.readyState < 1) return;
      const target = pendingTime;
      pendingTime = null;
      previewSeeking = true;
      try {
        previewVideo.currentTime = target;
      } catch {
        previewSeeking = false;
      }
    }

    function ensurePreviewVideo() {
      if (!isVideo || previewVideo || previewFailed) return;
      const src = media.currentSrc || media.getAttribute('src') || '';
      if (!src) return;
      const pv = document.createElement('video');
      pv.muted = true;
      pv.playsInline = true;
      pv.preload = 'auto';
      pv.crossOrigin = media.crossOrigin || null;
      pv.src = src.split('#')[0];
      previewVideo = pv;

      pv.addEventListener('loadedmetadata', () => {
        syncPreviewDimensions(pv.videoWidth || media.videoWidth, pv.videoHeight || media.videoHeight);
        flushPreviewSeek();
      });
      pv.addEventListener('loadeddata', () => {
        syncPreviewDimensions(pv.videoWidth || media.videoWidth, pv.videoHeight || media.videoHeight);
        if (pendingTime !== null) {
          flushPreviewSeek();
        } else if (!previewReady && pv.readyState >= 2) {
          paintFrame(pv);
        }
      });
      pv.addEventListener('seeked', () => {
        previewSeeking = false;
        if (pv.readyState >= 2) {
          syncPreviewDimensions(pv.videoWidth || media.videoWidth, pv.videoHeight || media.videoHeight);
          if (paintFrame(pv) && activeBucket !== null) {
            cacheCurrentFrame(activeBucket);
          }
        }
        if (pendingTime !== null) {
          flushPreviewSeek();
        }
      });
      pv.addEventListener('error', () => {
        previewFailed = true;
        previewSeeking = false;
        previewWrap?.classList.add('is-time-only');
      });
      window.addEventListener(
        'pagehide',
        () => {
          try {
            pv.removeAttribute('src');
            pv.load();
          } catch {}
        },
        { once: true }
      );
    }

    function requestPreviewFrame(targetTime, dur) {
      if (!isVideo || previewFailed || dur <= 0) return;
      const step = bucketStep(dur);
      const bucket = Math.round(targetTime / step);
      const clampedTime = Math.max(0.05, Math.min(Math.max(0.05, dur - 0.05), bucket * step));
      activeBucket = bucket;
      if (media.videoWidth && media.videoHeight) {
        syncPreviewDimensions(media.videoWidth, media.videoHeight);
      }
      const cached = frameCache.get(bucket);
      if (cached) {
        paintFrame(cached);
        return;
      }
      ensurePreviewVideo();
      pendingTime = clampedTime;
      flushPreviewSeek();
    }

    function hideTip() {
      if (previewWrap) {
        previewWrap.classList.remove('is-visible');
        previewWrap.hidden = true;
        wrap.closest('.share-player-root')?.classList.remove('is-scrub-hover');
      } else {
        tip.hidden = true;
      }
    }

    function sync() {
      const dur = getDur();
      const cur = Number.isFinite(media.currentTime) ? media.currentTime : 0;
      const pct = dur > 0 ? Math.max(0, Math.min(100, (cur / dur) * 100)) : 0;
      fill.style.width = pct + '%';
      thumb.style.left = pct + '%';
      wrap.setAttribute('aria-valuenow', String(Math.round(pct)));
      wrap.setAttribute('aria-valuetext', `${formatClock(cur)} / ${formatClock(dur)}`);
      if (dur > 0 && media.buffered?.length) {
        try {
          const end = media.buffered.end(media.buffered.length - 1);
          buf.style.width = Math.max(0, Math.min(100, (end / dur) * 100)) + '%';
        } catch {}
      } else {
        buf.style.width = '0%';
      }
    }

    function ratioFromEvent(e) {
      const rect = wrap.getBoundingClientRect();
      if (!rect.width) return 0;
      return Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    }

    function updateTip(e) {
      const dur = getDur();
      const r = ratioFromEvent(e);
      track.style.setProperty('--hover-pct', (r * 100) + '%');
      if (dur <= 0) {
        hideTip();
        return;
      }
      const targetTime = r * dur;
      tip.textContent = formatClock(targetTime);
      if (previewWrap) {
        lastHoverRatio = r;
        previewWrap.hidden = false;
        previewWrap.classList.add('is-visible');
        wrap.closest('.share-player-root')?.classList.add('is-scrub-hover');
        if (!e.pointerType || e.pointerType === 'mouse') {
          requestPreviewFrame(targetTime, dur);
        }
        positionPreview(r);
      } else {
        tip.style.left = Math.max(4, Math.min(96, r * 100)) + '%';
        tip.hidden = false;
      }
    }

    function seekToEvent(e) {
      const dur = getDur();
      if (dur <= 0) return;
      const r = ratioFromEvent(e);
      try {
        media.currentTime = r * dur;
      } catch {}
      sync();
    }

    wrap.addEventListener('pointermove', (e) => {
      updateTip(e);
      if (dragging) seekToEvent(e);
    });
    wrap.addEventListener('pointerleave', () => {
      if (!dragging) hideTip();
    });
    wrap.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 && e.pointerType === 'mouse') return;
      dragging = true;
      wrap.classList.add('is-dragging');
      try {
        wrap.setPointerCapture(e.pointerId);
      } catch {}
      seekToEvent(e);
      updateTip(e);
    });
    const endDrag = (e) => {
      if (!dragging) return;
      dragging = false;
      wrap.classList.remove('is-dragging');
      try {
        wrap.releasePointerCapture(e.pointerId);
      } catch {}
      hideTip();
    };
    wrap.addEventListener('pointerup', endDrag);
    wrap.addEventListener('pointercancel', endDrag);
    wrap.addEventListener('keydown', (e) => {
      const dur = getDur();
      if (dur <= 0) return;
      if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
        e.preventDefault();
        e.stopPropagation();
        media.currentTime = Math.max(
          0,
          Math.min(dur, (media.currentTime || 0) + (e.key === 'ArrowRight' ? 5 : -5))
        );
        sync();
      }
    });

    media.addEventListener('timeupdate', sync);
    media.addEventListener('loadedmetadata', sync);
    media.addEventListener('durationchange', sync);
    media.addEventListener('progress', sync);
    sync();

    return { el: wrap, sync, isDragging: () => dragging };
  }

  function appendResolutionSpec(shell, width, height) {
    if (!width || !height) return;
    const specs = shell.querySelector('[data-share-specs]');
    if (!specs || specs.querySelector('[data-spec-res]')) return;
    const span = document.createElement('span');
    span.className = 'share-spec-item';
    span.setAttribute('data-spec-res', 'true');
    span.textContent = `${width}×${height}`;
    const first = specs.firstElementChild;
    if (first && first.nextSibling) {
      specs.insertBefore(span, first.nextSibling);
    } else {
      specs.append(span);
    }
  }

  function buildHudSubtitle(shell) {
    const parts = [];
    const platform = shell.querySelector('.share-platform-pill span')?.textContent?.trim();
    if (platform) parts.push(platform);
    const specs = shell.querySelectorAll('[data-share-specs] .share-spec-item');
    for (const item of specs) {
      const txt = item.textContent?.trim();
      if (txt) parts.push(txt);
    }
    return parts.slice(0, 4).join(' · ');
  }

  function mountVideoPlayer(shell) {
    const stage = shell.querySelector('.share-video-stage');
    const video = stage?.querySelector('video.share-video-player');
    if (!stage || !video) return;

    const fallbackDuration = Number(shell.dataset.duration || 0);
    const titleText = shell.querySelector('#shareTitle')?.textContent?.trim() || 'Video';

    video.controls = false;
    video.removeAttribute('controls');

    const root = document.createElement('div');
    root.className = 'share-player-root';
    root.tabIndex = 0;
    root.setAttribute('aria-label', `${titleText}${lt('js.player', ' oynatıcısı')}`);

    stage.before(root);
    root.append(stage);

    const ambientSync = createCinemaAmbientSync(shell, stage);

    const stageBackdropImg = stage.querySelector('img.share-stage-backdrop');
    if (stageBackdropImg) {
      stageBackdropImg.addEventListener('error', () => {
        if (video.hasAttribute('poster')) video.removeAttribute('poster');
        if (video.preload === 'metadata') video.preload = 'auto';
      });
    }

    // Top In-Player Header Overlay
    const hudTop = document.createElement('div');
    hudTop.className = 'share-hud-top';
    const hudHeading = document.createElement('div');
    hudHeading.className = 'share-hud-heading';
    const hudTitle = document.createElement('p');
    hudTitle.className = 'share-hud-title';
    hudTitle.textContent = titleText;
    const hudSub = document.createElement('p');
    hudSub.className = 'share-hud-sub';
    hudSub.textContent = buildHudSubtitle(shell);
    hudHeading.append(hudTitle, hudSub);
    hudTop.append(hudHeading);

    const spinner = document.createElement('div');
    spinner.className = 'share-spinner';
    spinner.setAttribute('aria-hidden', 'true');

    // Center Cinema Transport Triad (-10s · Play/Pause · +10s)
    const centerHud = document.createElement('div');
    centerHud.className = 'share-center-hud';

    let currentSkipStep = fallbackDuration > 0 && fallbackDuration < 25 ? 5 : 10;

    const backBtn = document.createElement('button');
    backBtn.type = 'button';
    backBtn.className = 'share-skip-btn is-back';

    const bigPlay = document.createElement('button');
    bigPlay.type = 'button';
    bigPlay.className = 'share-big-play';
    const playVideoLbl = lt('js.play_video', 'Videoyu oynat');
    bigPlay.setAttribute('aria-label', playVideoLbl);
    bigPlay.innerHTML = PLAYER_ICONS.play;

    const fwdBtn = document.createElement('button');
    fwdBtn.type = 'button';
    fwdBtn.className = 'share-skip-btn is-fwd';

    centerHud.append(backBtn, bigPlay, fwdBtn);

    const seekBadgeLeft = document.createElement('span');
    seekBadgeLeft.className = 'share-seek-badge is-left';
    seekBadgeLeft.setAttribute('aria-hidden', 'true');
    const seekBadgeRight = document.createElement('span');
    seekBadgeRight.className = 'share-seek-badge is-right';
    seekBadgeRight.setAttribute('aria-hidden', 'true');

    const errorBox = document.createElement('div');
    errorBox.className = 'share-stage-error';
    errorBox.hidden = true;
    const errorMsg = document.createElement('p');
    errorMsg.textContent = lt(
      'share.preview_unavailable',
      'Tarayıcı bu medya biçimini doğrudan oynatamadı. Dosyayı indirerek açabilirsin.'
    );
    errorBox.append(errorMsg);

    // Bottom Scrim + Scrubber + Floating Liquid-Glass Capsules
    const controls = document.createElement('div');
    controls.className = 'share-controls';
    const scrubber = createScrubber(video, fallbackDuration);

    const row = document.createElement('div');
    row.className = 'share-bar-row';
    const left = document.createElement('div');
    left.className = 'share-bar-left';
    const right = document.createElement('div');
    right.className = 'share-bar-right';

    // Capsule 1: Transport & Time
    const transportPill = document.createElement('div');
    transportPill.className = 'share-glass-pill is-transport';

    const playBtn = document.createElement('button');
    playBtn.type = 'button';
    playBtn.className = 'share-ctrl-btn';
    playBtn.setAttribute('aria-label', lt('js.player_play', 'Oynat'));
    playBtn.innerHTML = PLAYER_ICONS.play;

    const timeEl = document.createElement('span');
    timeEl.className = 'share-time';
    const curSpan = document.createElement('strong');
    curSpan.className = 'share-time-cur';
    curSpan.textContent = '0:00';
    const sepSpan = document.createElement('span');
    sepSpan.textContent = ' / ';
    const durSpan = document.createElement('span');
    durSpan.className = 'share-time-dur';
    durSpan.textContent = fallbackDuration > 0 ? formatClock(fallbackDuration) : '0:00';
    timeEl.append(curSpan, sepSpan, durSpan);

    transportPill.append(playBtn, timeEl);

    // Capsule 2: Volume (Hover-Expandable Animated Reveal)
    const volPill = document.createElement('div');
    volPill.className = 'share-glass-pill is-volume';
    const muteBtn = document.createElement('button');
    muteBtn.type = 'button';
    muteBtn.className = 'share-ctrl-btn';
    muteBtn.setAttribute('aria-label', lt('js.mute', 'Sesi kapat'));
    muteBtn.innerHTML = PLAYER_ICONS.volHigh;

    const volReveal = document.createElement('div');
    volReveal.className = 'share-vol-reveal';
    const volInner = document.createElement('div');
    volInner.className = 'share-vol-inner';

    const volSlider = document.createElement('input');
    volSlider.type = 'range';
    volSlider.className = 'share-vol-slider';
    volSlider.min = '0';
    volSlider.max = '1';
    volSlider.step = '0.02';
    volSlider.value = '1';
    volSlider.setAttribute('aria-label', lt('js.volume', 'Ses düzeyi'));
    volSlider.addEventListener('pointerdown', () => {
      volPill.classList.add('is-vol-dragging');
      const finishVolDrag = () => {
        volPill.classList.remove('is-vol-dragging');
        window.removeEventListener('pointerup', finishVolDrag);
        window.removeEventListener('pointercancel', finishVolDrag);
      };
      window.addEventListener('pointerup', finishVolDrag);
      window.addEventListener('pointercancel', finishVolDrag);
    });
    volInner.append(volSlider);
    volReveal.append(volInner);
    volPill.append(muteBtn, volReveal);

    // Capsule 3: Utility Dock + Akis Settings Popover
    const toolsPill = document.createElement('div');
    toolsPill.className = 'share-glass-pill is-tools';

    const loopLbl = lt('share.loop', 'Döngüde oynat');
    const loopBtn = document.createElement('button');
    loopBtn.type = 'button';
    loopBtn.className = 'share-ctrl-btn';
    loopBtn.setAttribute('aria-label', loopLbl);
    loopBtn.title = loopLbl;
    loopBtn.setAttribute('aria-pressed', 'false');
    loopBtn.innerHTML = PLAYER_ICONS.loop;

    const settingsLbl = lt('share.settings', 'Oynatıcı ayarları');
    const settingsBtn = document.createElement('button');
    settingsBtn.type = 'button';
    settingsBtn.className = 'share-ctrl-btn';
    settingsBtn.setAttribute('aria-label', settingsLbl);
    settingsBtn.title = settingsLbl;
    settingsBtn.setAttribute('aria-haspopup', 'true');
    settingsBtn.setAttribute('aria-expanded', 'false');
    const speedTag = document.createElement('span');
    speedTag.className = 'share-speed-tag';
    speedTag.hidden = true;
    settingsBtn.innerHTML = PLAYER_ICONS.settings;
    settingsBtn.append(speedTag);

    const fitFillLbl = lt('share.fit_fill', 'Ekranı doldur');
    const fitContainLbl = lt('share.fit_contain', 'Ekrana sığdır');
    const fitBtn = document.createElement('button');
    fitBtn.type = 'button';
    fitBtn.className = 'share-ctrl-btn';
    fitBtn.setAttribute('aria-label', fitFillLbl);
    fitBtn.title = fitFillLbl;
    fitBtn.setAttribute('aria-pressed', 'false');
    fitBtn.innerHTML = PLAYER_ICONS.fitFill;

    const pipBtn = document.createElement('button');
    pipBtn.type = 'button';
    pipBtn.className = 'share-ctrl-btn';
    const pipLbl = lt('js.picture_in_picture', 'Pencere içinde pencere');
    pipBtn.setAttribute('aria-label', pipLbl);
    pipBtn.title = pipLbl;
    pipBtn.innerHTML = PLAYER_ICONS.pip;
    pipBtn.hidden = !(document.pictureInPictureEnabled && !video.disablePictureInPicture);
    pipBtn.addEventListener('click', async () => {
      try {
        if (document.pictureInPictureElement) await document.exitPictureInPicture();
        else await video.requestPictureInPicture();
      } catch {}
    });

    const fsLbl = lt('js.fullscreen', 'Tam ekran');
    const fsBtn = document.createElement('button');
    fsBtn.type = 'button';
    fsBtn.className = 'share-ctrl-btn';
    fsBtn.setAttribute('aria-label', fsLbl);
    fsBtn.title = fsLbl;
    fsBtn.innerHTML = PLAYER_ICONS.fsEnter;

    toolsPill.append(loopBtn, settingsBtn, fitBtn, pipBtn, fsBtn);

    // Floating Settings Popover
    const settingsMenu = document.createElement('div');
    settingsMenu.className = 'share-settings-menu';
    settingsMenu.setAttribute('role', 'dialog');
    settingsMenu.setAttribute('aria-label', settingsLbl);
    settingsMenu.hidden = true;

    const speedSec = document.createElement('div');
    speedSec.className = 'share-menu-section';
    const speedHeading = document.createElement('span');
    speedHeading.className = 'share-menu-label';
    speedHeading.textContent = lt('js.playback_speed', 'Oynatma hızı');
    const speedGrid = document.createElement('div');
    speedGrid.className = 'share-speed-grid';
    const speeds = [0.5, 0.75, 1, 1.25, 1.5, 2];
    const speedButtons = new Map();

    function setSpeed(rate) {
      video.playbackRate = rate;
      for (const [r, btn] of speedButtons.entries()) {
        btn.classList.toggle('is-active', r === rate);
        btn.setAttribute('aria-pressed', String(r === rate));
      }
      const isCustom = rate !== 1;
      speedTag.textContent = `${rate}×`;
      speedTag.hidden = !isCustom;
      settingsBtn.classList.toggle('is-labeled', isCustom);
      const lbl = isCustom
        ? `${settingsLbl} (${rate}×)`
        : settingsLbl;
      settingsBtn.setAttribute('aria-label', lbl);
      settingsBtn.title = lbl;
    }

    for (const rate of speeds) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'share-speed-opt' + (rate === 1 ? ' is-active' : '');
      btn.textContent = `${rate}×`;
      btn.setAttribute('aria-pressed', String(rate === 1));
      btn.addEventListener('click', () => setSpeed(rate));
      speedButtons.set(rate, btn);
      speedGrid.append(btn);
    }
    speedSec.append(speedHeading, speedGrid);

    const menuDivider = document.createElement('div');
    menuDivider.className = 'share-menu-divider';

    function makeMenuSwitch(labelText, initialChecked, onToggle) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'share-menu-toggle';
      btn.setAttribute('role', 'switch');
      btn.setAttribute('aria-checked', String(Boolean(initialChecked)));
      const span = document.createElement('span');
      span.textContent = labelText;
      const trackSw = document.createElement('span');
      trackSw.className = 'share-switch';
      trackSw.setAttribute('aria-hidden', 'true');
      btn.append(span, trackSw);
      btn.addEventListener('click', onToggle);
      return btn;
    }

    let ambientEnabled = true;
    try {
      ambientEnabled = localStorage.getItem('linkten_share_ambient') !== 'off';
    } catch {}

    function applyAmbientState() {
      root.classList.toggle('is-ambient-off', !ambientEnabled);
      document.body.classList.toggle('share-ambient-off', !ambientEnabled);
      ambientMenuBtn.setAttribute('aria-checked', String(ambientEnabled));
    }

    let isCoverMode = false;
    function applyCoverState() {
      root.classList.toggle('is-cover', isCoverMode);
      fitBtn.setAttribute('aria-pressed', String(isCoverMode));
      fitBtn.innerHTML = isCoverMode ? PLAYER_ICONS.fitContain : PLAYER_ICONS.fitFill;
      const lbl = isCoverMode ? fitContainLbl : fitFillLbl;
      fitBtn.setAttribute('aria-label', lbl);
      fitBtn.title = lbl;
      coverMenuBtn.setAttribute('aria-checked', String(isCoverMode));
    }

    function applyLoopState() {
      loopBtn.setAttribute('aria-pressed', String(video.loop));
      loopMenuBtn.setAttribute('aria-checked', String(video.loop));
    }

    const loopMenuBtn = makeMenuSwitch(loopLbl, false, () => {
      video.loop = !video.loop;
      applyLoopState();
    });
    const coverMenuBtn = makeMenuSwitch(fitFillLbl, false, () => {
      isCoverMode = !isCoverMode;
      applyCoverState();
    });
    const ambientMenuBtn = makeMenuSwitch(lt('share.ambilight', 'Ambiyans ışığı'), ambientEnabled, () => {
      ambientEnabled = !ambientEnabled;
      try {
        localStorage.setItem('linkten_share_ambient', ambientEnabled ? 'on' : 'off');
      } catch {}
      applyAmbientState();
    });

    const toggleSec = document.createElement('div');
    toggleSec.className = 'share-menu-section';
    toggleSec.append(loopMenuBtn, coverMenuBtn, ambientMenuBtn);

    settingsMenu.append(speedSec, menuDivider, toggleSec);

    loopBtn.addEventListener('click', () => {
      video.loop = !video.loop;
      applyLoopState();
    });
    fitBtn.addEventListener('click', () => {
      isCoverMode = !isCoverMode;
      applyCoverState();
    });

    function setSettingsOpen(open) {
      settingsMenu.hidden = !open;
      settingsBtn.setAttribute('aria-expanded', String(open));
      if (open) clearIdle();
      else scheduleIdle();
    }

    settingsBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      setSettingsOpen(settingsMenu.hidden);
    });
    settingsMenu.addEventListener('click', (e) => e.stopPropagation());
    document.addEventListener('click', (e) => {
      if (!settingsMenu.hidden && !right.contains(e.target)) {
        setSettingsOpen(false);
      }
    });

    left.append(transportPill, volPill);
    right.append(settingsMenu, toolsPill);
    row.append(left, right);
    controls.append(scrubber.el, row);

    stage.append(hudTop, spinner, centerHud, seekBadgeLeft, seekBadgeRight, errorBox, controls);

    function syncSkipStep() {
      const dur =
        Number.isFinite(video.duration) && video.duration > 0
          ? video.duration
          : fallbackDuration;
      const nextStep = dur > 0 && dur < 25 ? 5 : 10;
      currentSkipStep = nextStep;
      const backLbl = lt('share.skip_back_s', '{secs} saniye geri', { secs: nextStep });
      const fwdLbl = lt('share.skip_forward_s', '{secs} saniye ileri', { secs: nextStep });
      backBtn.innerHTML = renderSkipIcon('back', nextStep);
      backBtn.setAttribute('aria-label', backLbl);
      backBtn.title = backLbl;
      fwdBtn.innerHTML = renderSkipIcon('fwd', nextStep);
      fwdBtn.setAttribute('aria-label', fwdLbl);
      fwdBtn.title = fwdLbl;
    }

    let badgeTimers = { left: 0, right: 0 };
    function flashSeekBadge(side, deltaSecs) {
      const el = side === 'left' ? seekBadgeLeft : seekBadgeRight;
      const abs = Math.abs(deltaSecs);
      const unit = lt('share.secs_unit', 'sn');
      el.textContent = `${deltaSecs < 0 ? '−' : '+'}${abs} ${unit}`;
      el.classList.add('is-visible');
      clearTimeout(badgeTimers[side]);
      badgeTimers[side] = setTimeout(() => el.classList.remove('is-visible'), 620);
    }

    function kickSkipButton(btn) {
      btn.classList.remove('is-kicking');
      void btn.offsetWidth;
      btn.classList.add('is-kicking');
      setTimeout(() => btn.classList.remove('is-kicking'), 240);
    }

    function skipBy(deltaSecs, showBadge = true) {
      const dur =
        Number.isFinite(video.duration) && video.duration > 0
          ? video.duration
          : fallbackDuration;
      const target = Math.max(0, Math.min(dur || Infinity, (video.currentTime || 0) + deltaSecs));
      try {
        video.currentTime = target;
      } catch {}
      scrubber.sync();
      syncTime();
      if (showBadge) {
        flashSeekBadge(deltaSecs < 0 ? 'left' : 'right', deltaSecs);
      }
      kickSkipButton(deltaSecs < 0 ? backBtn : fwdBtn);
      scheduleIdle();
    }

    backBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      skipBy(-currentSkipStep, true);
    });
    fwdBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      skipBy(currentSkipStep, true);
    });

    let idleTimer = null;
    function clearIdle() {
      clearTimeout(idleTimer);
      root.classList.remove('is-idle');
    }
    function scheduleIdle() {
      clearIdle();
      if (video.paused || video.ended || scrubber.isDragging() || !settingsMenu.hidden) return;
      idleTimer = setTimeout(() => {
        if (!video.paused && !video.ended && !scrubber.isDragging() && settingsMenu.hidden) {
          root.classList.add('is-idle');
        }
      }, 2400);
    }

    function togglePlay() {
      if (root.classList.contains('has-error')) return;
      if (video.paused || video.ended) {
        video.play().catch(() => {});
      } else {
        video.pause();
      }
    }

    function toggleFullscreen() {
      if (document.fullscreenElement) {
        document.exitFullscreen?.().catch(() => {});
        return;
      }
      if (stage.requestFullscreen) {
        stage.requestFullscreen().catch(() => {});
      } else if (video.webkitEnterFullscreen) {
        try {
          video.webkitEnterFullscreen();
        } catch {}
      }
    }

    function syncPlayState() {
      const playing = !video.paused && !video.ended;
      root.classList.toggle('is-playing', playing);
      root.classList.toggle('is-ended', video.ended);

      const icon = video.ended
        ? PLAYER_ICONS.replay
        : playing
          ? PLAYER_ICONS.pause
          : PLAYER_ICONS.play;
      const label = playing
        ? lt('js.player_pause', 'Duraklat')
        : video.ended
          ? lt('js.player_replay', 'Yeniden oynat')
          : lt('js.player_play', 'Oynat');

      playBtn.innerHTML = icon;
      playBtn.setAttribute('aria-label', label);

      bigPlay.innerHTML = icon;
      bigPlay.setAttribute('aria-label', playing ? label : video.ended ? label : playVideoLbl);

      if (playing) {
        scheduleIdle();
        ambientSync.sampleVideo(video, 0.35);
        ambientSync.startLoop(video);
      } else {
        clearIdle();
        ambientSync.stopLoop();
      }
    }

    function syncVolume() {
      const v = video.muted ? 0 : video.volume;
      volSlider.value = String(v);
      volSlider.style.setProperty('--vol-pct', Math.round(v * 100) + '%');
      muteBtn.innerHTML =
        v === 0 ? PLAYER_ICONS.volMute : v < 0.5 ? PLAYER_ICONS.volLow : PLAYER_ICONS.volHigh;
      muteBtn.setAttribute(
        'aria-label',
        v === 0 ? lt('js.unmute', 'Sesi aç') : lt('js.mute', 'Sesi kapat')
      );
    }

    function syncTime() {
      curSpan.textContent = formatClock(video.currentTime || 0);
      const d =
        Number.isFinite(video.duration) && video.duration > 0
          ? video.duration
          : fallbackDuration;
      durSpan.textContent = formatClock(d);
    }

    function syncDimensions() {
      const w = video.videoWidth;
      const h = video.videoHeight;
      if (!w || !h) return;
      appendResolutionSpec(shell, w, h);
      hudSub.textContent = buildHudSubtitle(shell);
    }

    function syncFs() {
      const isFs = Boolean(document.fullscreenElement);
      root.classList.toggle('is-fullscreen', isFs);
      fsBtn.innerHTML = isFs ? PLAYER_ICONS.fsExit : PLAYER_ICONS.fsEnter;
      const lbl = isFs
        ? lt('js.exit_fullscreen', 'Tam ekrandan çık')
        : lt('js.fullscreen', 'Tam ekran');
      fsBtn.setAttribute('aria-label', lbl);
      fsBtn.title = lbl;
    }

    playBtn.addEventListener('click', togglePlay);
    bigPlay.addEventListener('click', (e) => {
      e.stopPropagation();
      togglePlay();
    });

    // Touch double-tap skip + crisp mouse click / dblclick handling
    let lastTapTime = 0;
    let lastTouchUpAt = 0;
    let lastTapZone = '';
    let tapTimer = 0;
    video.addEventListener('pointerup', (e) => {
      if (e.pointerType === 'mouse') return;
      lastTouchUpAt = Date.now();
      const rect = stage.getBoundingClientRect();
      const relX = rect.width ? (e.clientX - rect.left) / rect.width : 0.5;
      const zone = relX < 0.34 ? 'left' : relX > 0.66 ? 'right' : 'center';
      const now = Date.now();
      if (zone !== 'center' && now - lastTapTime < 300 && lastTapZone === zone) {
        clearTimeout(tapTimer);
        lastTapTime = 0;
        skipBy(zone === 'left' ? -currentSkipStep : currentSkipStep, true);
        return;
      }
      lastTapTime = now;
      lastTapZone = zone;
      clearTimeout(tapTimer);
      tapTimer = setTimeout(() => {
        if (!settingsMenu.hidden) {
          setSettingsOpen(false);
          return;
        }
        if (root.classList.contains('is-idle')) {
          scheduleIdle();
        } else if (!video.paused && !video.ended) {
          root.classList.add('is-idle');
        } else {
          togglePlay();
        }
      }, 220);
    });
    video.addEventListener('click', (e) => {
      if ((e.pointerType && e.pointerType !== 'mouse') || Date.now() - lastTouchUpAt < 450) return;
      if (!settingsMenu.hidden) {
        setSettingsOpen(false);
        return;
      }
      togglePlay();
    });
    video.addEventListener('dblclick', (e) => {
      if ((e.pointerType && e.pointerType !== 'mouse') || Date.now() - lastTouchUpAt < 450) return;
      toggleFullscreen();
    });

    muteBtn.addEventListener('click', () => {
      if (video.muted || video.volume === 0) {
        video.muted = false;
        if (video.volume === 0) video.volume = 0.85;
      } else {
        video.muted = true;
      }
      syncVolume();
    });
    volSlider.addEventListener('input', () => {
      const val = Number(volSlider.value);
      video.volume = val;
      video.muted = val === 0;
      syncVolume();
    });
    fsBtn.addEventListener('click', toggleFullscreen);

    stage.addEventListener('pointermove', (e) => {
      if (e.pointerType === 'mouse') scheduleIdle();
    });
    stage.addEventListener('pointerdown', scheduleIdle);
    controls.addEventListener('pointerenter', clearIdle);
    controls.addEventListener('pointerleave', scheduleIdle);

    video.addEventListener('play', syncPlayState);
    video.addEventListener('pause', syncPlayState);
    video.addEventListener('ended', syncPlayState);
    video.addEventListener('waiting', () => root.classList.add('is-buffering'));
    video.addEventListener('playing', () => {
      root.classList.remove('is-buffering');
      syncPlayState();
    });
    video.addEventListener('canplay', () => {
      root.classList.remove('is-buffering');
      ambientSync.sampleVideo(video, 1);
    });
    video.addEventListener('timeupdate', () => {
      syncTime();
      if (video.paused) ambientSync.sampleVideo(video, 0.45);
    });
    video.addEventListener('seeked', () => ambientSync.sampleVideo(video, 0.55));
    video.addEventListener('volumechange', syncVolume);
    video.addEventListener('loadedmetadata', () => {
      syncTime();
      syncSkipStep();
      syncDimensions();
    });
    video.addEventListener('durationchange', () => {
      syncTime();
      syncSkipStep();
    });
    video.addEventListener('loadeddata', () => {
      syncDimensions();
      ambientSync.sampleVideo(video, 1);
    });
    video.addEventListener('resize', syncDimensions);
    video.addEventListener('error', () => {
      root.classList.remove('is-buffering', 'is-playing');
      root.classList.add('has-error');
      errorBox.hidden = false;
      clearIdle();
    });

    document.addEventListener('keydown', (e) => {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
      if (e.key === 'Escape' && !settingsMenu.hidden) {
        e.preventDefault();
        setSettingsOpen(false);
        settingsBtn.focus();
        return;
      }
      const tag = e.target?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if ((e.key === ' ' || e.key === 'k' || e.key === 'K') && !e.target?.closest('button,a')) {
        e.preventDefault();
        togglePlay();
      } else if (e.key === 'k' || e.key === 'K') {
        e.preventDefault();
        togglePlay();
      } else if (e.key === 'm' || e.key === 'M') {
        e.preventDefault();
        muteBtn.click();
      } else if (e.key === 'f' || e.key === 'F') {
        e.preventDefault();
        toggleFullscreen();
      } else if (e.key === 'j' || e.key === 'J' || e.key === 'ArrowLeft') {
        e.preventDefault();
        skipBy(-currentSkipStep, true);
      } else if (e.key === 'l' || e.key === 'L' || e.key === 'ArrowRight') {
        e.preventDefault();
        skipBy(currentSkipStep, true);
      } else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
        e.preventDefault();
        const delta = e.key === 'ArrowUp' ? 0.1 : -0.1;
        video.muted = false;
        video.volume = Math.max(0, Math.min(1, Number((video.volume + delta).toFixed(2))));
        syncVolume();
        scheduleIdle();
      } else if (e.key >= '0' && e.key <= '9' && !e.target?.closest('button,a')) {
        const d = Number.isFinite(video.duration) ? video.duration : 0;
        if (d > 0) {
          e.preventDefault();
          video.currentTime = (Number(e.key) / 10) * d;
          scrubber.sync();
          syncTime();
        }
      }
    });

    document.addEventListener('fullscreenchange', syncFs);
    applyAmbientState();
    applyCoverState();
    applyLoopState();
    syncSkipStep();
    syncVolume();
    syncTime();
    syncPlayState();
    syncDimensions();
    if (video.readyState >= 2) {
      ambientSync.sampleVideo(video, 1);
    }
  }

  function mountAudioPlayer(shell) {
    const deck = shell.querySelector('.share-audio-deck');
    const audio = deck?.querySelector('audio.share-audio-player');
    if (!deck || !audio) return;

    const fallbackDuration = Number(shell.dataset.duration || 0);
    audio.controls = false;
    audio.removeAttribute('controls');
    audio.classList.add('is-upgraded');

    const top = deck.querySelector('.share-audio-top');
    if (!top) return;

    const transport = document.createElement('div');
    transport.className = 'share-audio-transport';

    const playBtn = document.createElement('button');
    playBtn.type = 'button';
    playBtn.className = 'share-audio-play-btn';
    playBtn.setAttribute('aria-label', lt('js.play_audio', 'Sesi oynat'));
    playBtn.innerHTML = PLAYER_ICONS.play;

    const timeline = document.createElement('div');
    timeline.className = 'share-audio-timeline';

    const scrubber = createScrubber(audio, fallbackDuration);
    const barRow = document.createElement('div');
    barRow.className = 'share-bar-row';

    const timeEl = document.createElement('span');
    timeEl.className = 'share-time';
    const curSpan = document.createElement('strong');
    curSpan.className = 'share-time-cur';
    curSpan.textContent = '0:00';
    const sepSpan = document.createElement('span');
    sepSpan.textContent = ' / ';
    const durSpan = document.createElement('span');
    durSpan.className = 'share-time-dur';
    durSpan.textContent = fallbackDuration > 0 ? formatClock(fallbackDuration) : '0:00';
    timeEl.append(curSpan, sepSpan, durSpan);

    const right = document.createElement('div');
    right.className = 'share-bar-right';

    const muteBtn = document.createElement('button');
    muteBtn.type = 'button';
    muteBtn.className = 'share-ctrl-btn';
    muteBtn.setAttribute('aria-label', lt('js.mute', 'Sesi kapat'));
    muteBtn.innerHTML = PLAYER_ICONS.volHigh;

    const loopBtn = document.createElement('button');
    loopBtn.type = 'button';
    loopBtn.className = 'share-ctrl-btn';
    const loopLbl = lt('share.loop', 'Döngüde oynat');
    loopBtn.setAttribute('aria-label', loopLbl);
    loopBtn.title = loopLbl;
    loopBtn.setAttribute('aria-pressed', 'false');
    loopBtn.innerHTML = PLAYER_ICONS.loop;
    loopBtn.addEventListener('click', () => {
      audio.loop = !audio.loop;
      loopBtn.setAttribute('aria-pressed', String(audio.loop));
    });

    const speeds = [1, 1.25, 1.5, 2, 0.75];
    let speedIdx = 0;
    const speedBtn = document.createElement('button');
    speedBtn.type = 'button';
    speedBtn.className = 'share-pill-btn';
    speedBtn.textContent = '1x';
    speedBtn.setAttribute('aria-label', lt('js.playback_speed_1x', 'Oynatma hızı: 1x'));
    speedBtn.title = lt('js.playback_speed', 'Oynatma hızı');
    speedBtn.addEventListener('click', () => {
      speedIdx = (speedIdx + 1) % speeds.length;
      const rate = speeds[speedIdx];
      audio.playbackRate = rate;
      speedBtn.textContent = rate + 'x';
      speedBtn.classList.toggle('is-active', rate !== 1);
    });

    right.append(muteBtn, loopBtn, speedBtn);
    barRow.append(timeEl, right);
    timeline.append(scrubber.el, barRow);
    transport.append(playBtn, timeline);
    top.append(transport);

    function syncPlay() {
      const playing = !audio.paused && !audio.ended;
      deck.classList.toggle('is-playing', playing);
      deck.classList.toggle('is-ended', audio.ended);
      playBtn.innerHTML = audio.ended
        ? PLAYER_ICONS.replay
        : playing
          ? PLAYER_ICONS.pause
          : PLAYER_ICONS.play;
      playBtn.setAttribute(
        'aria-label',
        playing
          ? lt('js.player_pause', 'Duraklat')
          : audio.ended
            ? lt('js.player_replay', 'Yeniden oynat')
            : lt('js.play_audio', 'Sesi oynat')
      );
    }

    function syncTime() {
      curSpan.textContent = formatClock(audio.currentTime || 0);
      const d =
        Number.isFinite(audio.duration) && audio.duration > 0
          ? audio.duration
          : fallbackDuration;
      durSpan.textContent = formatClock(d);
    }

    function syncVol() {
      const muted = audio.muted || audio.volume === 0;
      muteBtn.innerHTML = muted ? PLAYER_ICONS.volMute : PLAYER_ICONS.volHigh;
      muteBtn.setAttribute(
        'aria-label',
        muted ? lt('js.unmute', 'Sesi aç') : lt('js.mute', 'Sesi kapat')
      );
    }

    playBtn.addEventListener('click', () => {
      if (audio.paused || audio.ended) audio.play().catch(() => {});
      else audio.pause();
    });
    muteBtn.addEventListener('click', () => {
      audio.muted = !audio.muted;
      syncVol();
    });

    audio.addEventListener('play', syncPlay);
    audio.addEventListener('pause', syncPlay);
    audio.addEventListener('ended', syncPlay);
    audio.addEventListener('timeupdate', syncTime);
    audio.addEventListener('loadedmetadata', syncTime);
    audio.addEventListener('durationchange', syncTime);
    audio.addEventListener('volumechange', syncVol);

    document.addEventListener('keydown', (e) => {
      if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
      const tag = e.target?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if ((e.key === ' ' || e.key === 'k' || e.key === 'K') && !e.target?.closest('button,a')) {
        e.preventDefault();
        playBtn.click();
      } else if (e.key === 'm' || e.key === 'M') {
        e.preventDefault();
        muteBtn.click();
      }
    });

    syncPlay();
    syncTime();
    syncVol();
  }

  function mountExpiryTicker(shell) {
    const expiresAt = Number(shell.dataset.expiresAt || 0);
    const pill = shell.querySelector('[data-share-expiry]');
    const textEl = shell.querySelector('[data-share-expiry-text]');
    if (!expiresAt || !pill || !textEl) return;

    function tick() {
      const rem = Math.max(0, Math.floor(expiresAt - Date.now() / 1000));
      pill.classList.toggle('is-urgent', rem <= 600);
      if (rem <= 0) {
        textEl.textContent = lt('share.expired', 'Süre doldu');
        return;
      }
      if (rem >= 7200) {
        textEl.textContent = lt('share.hours_left', '{hours} sa kaldı', {
          hours: Math.floor(rem / 3600),
        });
      } else if (rem >= 3600) {
        const mins = Math.floor((rem % 3600) / 60);
        textEl.textContent = mins
          ? lt('share.one_hour_mins_left', '1 sa {mins} dk kaldı', { mins })
          : lt('share.one_hour_left', '1 sa kaldı');
      } else if (rem >= 60) {
        textEl.textContent = lt('share.mins_left', '{mins} dk kaldı', {
          mins: Math.floor(rem / 60),
        });
      } else {
        textEl.textContent = lt('share.secs_left', '{secs} sn kaldı', { secs: rem });
      }
    }

    tick();
    setInterval(tick, 1000);
  }

  function mountCopyButton(shell) {
    const btn = shell.querySelector('[data-share-copy]');
    const labelEl = shell.querySelector('[data-share-copy-label]');
    if (!btn || !labelEl) return;

    let resetTimer = null;
    btn.addEventListener('click', async () => {
      const shareUrl = window.location.href;
      let copied = false;
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(shareUrl);
          copied = true;
        }
      } catch {}
      if (!copied) {
        try {
          const ta = document.createElement('textarea');
          ta.value = shareUrl;
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.append(ta);
          ta.select();
          copied = document.execCommand('copy');
          ta.remove();
        } catch {}
      }
      if (!copied) return;
      clearTimeout(resetTimer);
      btn.classList.add('is-copied');
      labelEl.textContent = lt('share.copied_link', 'Kopyalandı');
      showToast(lt('share.copied_toast', 'Paylaşım bağlantısı panoya kopyalandı'));
      resetTimer = setTimeout(() => {
        btn.classList.remove('is-copied');
        labelEl.textContent = lt('share.copy_link', 'Bağlantıyı kopyala');
      }, 2200);
    });
  }

  function init() {
    const shell = document.querySelector('[data-share-shell]');
    if (!shell) return;
    if (shell.dataset.mode === 'audio') {
      mountAudioPlayer(shell);
    } else {
      mountVideoPlayer(shell);
    }
    mountExpiryTicker(shell);
    mountCopyButton(shell);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
