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
    play: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M7 5.2v13.6c0 .7.78 1.13 1.38.76l11-6.8a.9.9 0 0 0 0-1.52l-11-6.8A.9.9 0 0 0 7 5.2Z" fill="currentColor" stroke="none"/></svg>',
    pause: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><rect x="6.5" y="5" width="4" height="14" rx="1.3" fill="currentColor" stroke="none"/><rect x="13.5" y="5" width="4" height="14" rx="1.3" fill="currentColor" stroke="none"/></svg>',
    replay: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7M3 4v5h5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    volHigh: '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M11 5 6 9H3v6h3l5 4V5Z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12"/></svg>',
    volLow: '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M11 5 6 9H3v6h3l5 4V5Z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/></svg>',
    volMute: '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M11 5 6 9H3v6h3l5 4V5Z"/><path d="m22 9-6 6m0-6 6 6"/></svg>',
    loop: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/></svg>',
    pip: '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><rect x="2" y="4" width="20" height="15" rx="2.5"/><rect x="12" y="11" width="8" height="6" rx="1.2" fill="currentColor" stroke="none"/></svg>',
    fsEnter: '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/></svg>',
    fsExit: '<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"/></svg>',
  };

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
          bCtx.getImageData(0, 0, 1, 1);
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
    const fill = document.createElement('span');
    fill.className = 'share-scrub-fill';
    const thumb = document.createElement('span');
    thumb.className = 'share-scrub-thumb';
    const tip = document.createElement('span');
    tip.className = 'share-scrub-tip';
    tip.hidden = true;

    track.append(buf, fill);
    wrap.append(track, thumb, tip);

    let dragging = false;
    const getDur = () =>
      Number.isFinite(media.duration) && media.duration > 0
        ? media.duration
        : Number(fallbackDuration) || 0;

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
      if (dur <= 0) {
        tip.hidden = true;
        return;
      }
      const r = ratioFromEvent(e);
      tip.textContent = formatClock(r * dur);
      tip.style.left = Math.max(4, Math.min(96, r * 100)) + '%';
      tip.hidden = false;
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
      if (!dragging) tip.hidden = true;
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
      tip.hidden = true;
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

    const spinner = document.createElement('div');
    spinner.className = 'share-spinner';
    spinner.setAttribute('aria-hidden', 'true');

    const bigPlay = document.createElement('button');
    bigPlay.type = 'button';
    bigPlay.className = 'share-big-play';
    const playVideoLbl = lt('js.play_video', 'Videoyu oynat');
    bigPlay.setAttribute('aria-label', playVideoLbl);
    bigPlay.innerHTML = PLAYER_ICONS.play;

    const errorBox = document.createElement('div');
    errorBox.className = 'share-stage-error';
    errorBox.hidden = true;
    const errorMsg = document.createElement('p');
    errorMsg.textContent = lt(
      'share.preview_unavailable',
      'Tarayıcı bu medya biçimini doğrudan oynatamadı. Dosyayı indirerek açabilirsin.'
    );
    errorBox.append(errorMsg);

    const controls = document.createElement('div');
    controls.className = 'share-controls';
    const scrubber = createScrubber(video, fallbackDuration);

    const row = document.createElement('div');
    row.className = 'share-bar-row';
    const left = document.createElement('div');
    left.className = 'share-bar-left';
    const right = document.createElement('div');
    right.className = 'share-bar-right';

    const playBtn = document.createElement('button');
    playBtn.type = 'button';
    playBtn.className = 'share-ctrl-btn';
    playBtn.setAttribute('aria-label', lt('js.player_play', 'Oynat'));
    playBtn.innerHTML = PLAYER_ICONS.play;

    const volGroup = document.createElement('div');
    volGroup.className = 'share-vol-group';
    const muteBtn = document.createElement('button');
    muteBtn.type = 'button';
    muteBtn.className = 'share-ctrl-btn';
    muteBtn.setAttribute('aria-label', lt('js.mute', 'Sesi kapat'));
    muteBtn.innerHTML = PLAYER_ICONS.volHigh;

    const volSlider = document.createElement('input');
    volSlider.type = 'range';
    volSlider.className = 'share-vol-slider';
    volSlider.min = '0';
    volSlider.max = '1';
    volSlider.step = '0.02';
    volSlider.value = '1';
    volSlider.setAttribute('aria-label', lt('js.volume', 'Ses düzeyi'));
    volGroup.append(muteBtn, volSlider);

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

    const loopBtn = document.createElement('button');
    loopBtn.type = 'button';
    loopBtn.className = 'share-ctrl-btn';
    const loopLbl = lt('share.loop', 'Döngüde oynat');
    loopBtn.setAttribute('aria-label', loopLbl);
    loopBtn.title = loopLbl;
    loopBtn.setAttribute('aria-pressed', 'false');
    loopBtn.innerHTML = PLAYER_ICONS.loop;
    loopBtn.addEventListener('click', () => {
      video.loop = !video.loop;
      loopBtn.setAttribute('aria-pressed', String(video.loop));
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
      video.playbackRate = rate;
      speedBtn.textContent = rate + 'x';
      speedBtn.classList.toggle('is-active', rate !== 1);
      const lbl = lt('js.playback_speed_2', 'Oynatma hızı: ') + rate + 'x';
      speedBtn.setAttribute('aria-label', lbl);
      speedBtn.title = lbl;
    });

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

    left.append(playBtn, volGroup, timeEl);
    right.append(loopBtn, speedBtn, pipBtn, fsBtn);
    row.append(left, right);
    controls.append(scrubber.el, row);

    stage.append(spinner, bigPlay, errorBox, controls);

    let idleTimer = null;
    function clearIdle() {
      clearTimeout(idleTimer);
      root.classList.remove('is-idle');
    }
    function scheduleIdle() {
      clearIdle();
      if (video.paused || video.ended || scrubber.isDragging()) return;
      idleTimer = setTimeout(() => {
        if (!video.paused && !video.ended && !scrubber.isDragging()) {
          root.classList.add('is-idle');
        }
      }, 2300);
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

      playBtn.innerHTML = video.ended
        ? PLAYER_ICONS.replay
        : playing
          ? PLAYER_ICONS.pause
          : PLAYER_ICONS.play;
      playBtn.setAttribute(
        'aria-label',
        playing
          ? lt('js.player_pause', 'Duraklat')
          : video.ended
            ? lt('js.player_replay', 'Yeniden oynat')
            : lt('js.player_play', 'Oynat')
      );

      bigPlay.innerHTML = video.ended ? PLAYER_ICONS.replay : PLAYER_ICONS.play;
      bigPlay.setAttribute(
        'aria-label',
        video.ended ? lt('js.player_replay', 'Yeniden oynat') : playVideoLbl
      );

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
    video.addEventListener('click', togglePlay);
    video.addEventListener('dblclick', toggleFullscreen);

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

    stage.addEventListener('pointermove', scheduleIdle);
    stage.addEventListener('pointerdown', scheduleIdle);
    controls.addEventListener('pointerenter', clearIdle);

    video.addEventListener('play', syncPlayState);
    video.addEventListener('pause', syncPlayState);
    video.addEventListener('ended', syncPlayState);
    video.addEventListener('waiting', () => root.classList.add('is-buffering'));
    video.addEventListener('playing', () => {
      root.classList.remove('is-buffering');
      syncPlayState();
    });
    video.addEventListener('canplay', () => root.classList.remove('is-buffering'));
    video.addEventListener('timeupdate', () => {
      syncTime();
      if (video.paused) ambientSync.sampleVideo(video, 0.45);
    });
    video.addEventListener('seeked', () => ambientSync.sampleVideo(video, 0.55));
    video.addEventListener('volumechange', syncVolume);
    video.addEventListener('loadedmetadata', () => {
      syncTime();
      syncDimensions();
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
      } else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
        const d = Number.isFinite(video.duration) ? video.duration : 0;
        if (d > 0) {
          e.preventDefault();
          video.currentTime = Math.max(
            0,
            Math.min(d, (video.currentTime || 0) + (e.key === 'ArrowRight' ? 5 : -5))
          );
        }
      }
    });

    document.addEventListener('fullscreenchange', syncFs);
    syncVolume();
    syncTime();
    syncPlayState();
    syncDimensions();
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
