(() => {
  const coverAmbientImg = document.querySelector('.pf-cover-ambient img');
  if (coverAmbientImg) {
    coverAmbientImg.addEventListener('error', () => {
      coverAmbientImg.remove();
      document.querySelector('.pf-cover')?.classList.remove('has-ambient');
    });
  }
  const coverCustomImg = document.querySelector('.pf-cover-custom img');
  if (coverCustomImg) {
    coverCustomImg.addEventListener('error', () => {
      coverCustomImg.remove();
      document.querySelector('.pf-cover')?.classList.remove('has-custom-cover');
    });
  }

  // Hide guest CTA if the user already has an active session (handles cross-site SameSite=Strict opens)
  const visitorCta = document.querySelector('.pf-visitor-cta');
  if (visitorCta) {
    fetch('api/session', { credentials: 'same-origin' })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data && data.authenticated) visitorCta.remove();
      })
      .catch(() => {});
  }

  function t(key, fallback, vars) {
    if (window.__t) return window.__t(key, fallback, vars);
    if (!vars) return fallback;
    return String(fallback).replace(/\{(\w+)\}/g, (_, k) => (k in vars ? String(vars[k]) : '{' + k + '}'));
  }

  // Share button (native share or copy)
  const shareBtn = document.getElementById('publicShareBtn');
  if (shareBtn) {
    let timer = null;
    const originalLabel = shareBtn.dataset.label || t('js.share_link', 'Bağlantıyı paylaş');
    shareBtn.addEventListener('click', async () => {
      const shareUrl = location.href;
      if (typeof navigator.share === 'function') {
        try {
          await navigator.share({ title: document.title, url: shareUrl });
          return;
        } catch (err) {
          if (err && err.name === 'AbortError') return;
        }
      }
      try {
        await navigator.clipboard.writeText(shareUrl);
        shareBtn.textContent = t('js.link_copied', 'Bağlantı kopyalandı');
      } catch {
        shareBtn.textContent = t('js.copy_failed', 'Kopyalanamadı');
      }
      clearTimeout(timer);
      timer = setTimeout(() => {
        shareBtn.textContent = originalLabel;
      }, 1800);
    });
  }

  // Interactive 90d / 14d activity map & readout
  const readout = document.getElementById('pfActivityReadout');
  const hmView = document.getElementById('pfHeatmapView');
  const barsView = document.getElementById('pfBarsView');
  const rangeBtns = Array.from(document.querySelectorAll('[data-pf-range]'));
  let activeRange = hmView && !hmView.hidden ? '90' : '14';
  let pinnedEl = null;

  function defaultSummary() {
    if (!readout) return '';
    const s90 = readout.getAttribute('data-summary-90') || '';
    const s14 = readout.getAttribute('data-summary-14') || '';
    return activeRange === '90' ? (s90 || s14) : (s14 || s90);
  }

  function formatDayLine(el) {
    if (!el) return defaultSummary();
    const label = el.dataset.dayLabel || '';
    const count = Number(el.dataset.dayCount || 0);
    return count > 0
      ? t('js.label_count_downloads', '{label} · {count} indirme', { label, count })
      : t('js.label_no_downloads', '{label} · İndirme yok', { label });
  }

  function setHoverPreview(el) {
    if (!readout) return;
    document.querySelectorAll('.pf-hm-cell.is-active, .pf-bar-col.is-active').forEach((n) => {
      if (n !== el) n.classList.remove('is-active');
    });
    if (el) el.classList.add('is-active');
    readout.textContent = el ? formatDayLine(el) : defaultSummary();
  }

  function bindInteractiveContainer(container, selector) {
    if (!container) return;
    container.addEventListener('pointerover', (e) => {
      const cell = e.target.closest(selector);
      if (cell) setHoverPreview(cell);
    });
    container.addEventListener('focusin', (e) => {
      const cell = e.target.closest(selector);
      if (cell) setHoverPreview(cell);
    });
    container.addEventListener('click', (e) => {
      const cell = e.target.closest(selector);
      if (!cell) return;
      pinnedEl = pinnedEl === cell ? null : cell;
      setHoverPreview(pinnedEl);
    });
    container.addEventListener('pointerleave', () => {
      setHoverPreview(pinnedEl);
    });
    container.addEventListener('focusout', (e) => {
      if (!container.contains(e.relatedTarget)) setHoverPreview(pinnedEl);
    });
  }

  bindInteractiveContainer(hmView, '.pf-hm-cell');
  bindInteractiveContainer(barsView, '.pf-bar-col');

  rangeBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.dataset.pfRange === '14' ? '14' : '90';
      if (next === activeRange) return;
      activeRange = next;
      pinnedEl = null;
      rangeBtns.forEach((b) => {
        const on = b.dataset.pfRange === activeRange;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', String(on));
      });
      if (hmView) hmView.hidden = activeRange !== '90';
      if (barsView) barsView.hidden = activeRange !== '14';
      setHoverPreview(null);
    });
  });

  // QR modal & PNG export (CSP-safe canvas -> Blob)
  const qrBtn = document.getElementById('publicQrBtn');
  const qrDialog = document.getElementById('pfQrDialog');
  const qrClose = document.getElementById('pfQrClose');
  const qrCopy = document.getElementById('pfQrCopy');
  const qrDownload = document.getElementById('pfQrDownload');

  if (qrBtn && qrDialog && typeof qrDialog.showModal === 'function') {
    qrBtn.addEventListener('click', () => {
      qrDialog.showModal();
    });
    qrClose?.addEventListener('click', () => qrDialog.close());
    qrDialog.addEventListener('click', (e) => {
      if (e.target === qrDialog) qrDialog.close();
    });
  }

  if (qrCopy && qrDialog) {
    let cTimer = null;
    const orig = qrCopy.dataset.label || qrCopy.textContent;
    qrCopy.addEventListener('click', async () => {
      const url = qrDialog.dataset.shareUrl || location.href;
      try {
        await navigator.clipboard.writeText(url);
        qrCopy.textContent = t('js.link_copied', 'Bağlantı kopyalandı');
      } catch {
        qrCopy.textContent = t('js.copy_failed', 'Kopyalanamadı');
      }
      clearTimeout(cTimer);
      cTimer = setTimeout(() => { qrCopy.textContent = orig; }, 1800);
    });
  }

  if (qrDownload && qrDialog) {
    qrDownload.addEventListener('click', () => {
      let matrix = [];
      try {
        matrix = JSON.parse(qrDialog.dataset.qrMatrix || '[]');
      } catch {
        matrix = [];
      }
      if (!Array.isArray(matrix) || !matrix.length) return;
      const n = matrix.length;
      const scale = Math.max(8, Math.floor(440 / n));
      const qrPx = n * scale;
      const pad = 44;
      const footerH = 74;
      const width = qrPx + pad * 2;
      const height = qrPx + pad * 2 + footerH;
      const canvas = document.createElement('canvas');
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      ctx.fillStyle = '#0c0d11';
      ctx.fillRect(0, 0, width, height);

      const cardPad = 18;
      const cx = pad - cardPad;
      const cy = pad - cardPad;
      const cw = qrPx + cardPad * 2;
      const ch = qrPx + cardPad * 2;
      ctx.fillStyle = '#ffffff';
      ctx.beginPath();
      const r = 24;
      ctx.moveTo(cx + r, cy);
      ctx.arcTo(cx + cw, cy, cx + cw, cy + ch, r);
      ctx.arcTo(cx + cw, cy + ch, cx, cy + ch, r);
      ctx.arcTo(cx, cy + ch, cx, cy, r);
      ctx.arcTo(cx, cy, cx + cw, cy, r);
      ctx.closePath();
      ctx.fill();

      ctx.fillStyle = '#08090b';
      for (let y = 0; y < n; y++) {
        const row = matrix[y];
        for (let x = 0; x < n; x++) {
          if (row[x] === '1') {
            ctx.fillRect(pad + x * scale, pad + y * scale, scale, scale);
          }
        }
      }

      const handle = qrDialog.dataset.handle || 'Linkten';
      const displayUrl = (qrDialog.dataset.shareUrl || location.href).replace(/^https?:\/\//i, '');
      ctx.textAlign = 'center';
      ctx.fillStyle = '#f6f6f7';
      ctx.font = '600 22px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
      ctx.fillText(handle, width / 2, qrPx + pad + 44);
      ctx.fillStyle = '#a9abb3';
      ctx.font = '500 14px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
      ctx.fillText(displayUrl, width / 2, qrPx + pad + 68);

      const slug = handle.replace(/^@/, '').replace(/[^a-z0-9._-]/gi, '') || 'profil';
      canvas.toBlob((blob) => {
        if (!blob) return;
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = `linkten-${slug}-qr.png`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(blobUrl), 2000);
      }, 'image/png');
    });
  }
})();
