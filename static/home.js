(() => {
  const mobile = window.matchMedia('(max-width: 740px)');
  const platforms = document.querySelector('header .platforms-picker');
  const connections = document.querySelector('.home-connections');
  const mobilePlatforms = document.getElementById('mobilePlatforms');
  const setup = document.getElementById('mobileSetup');
  const movable = [
    [platforms, mobilePlatforms],
    [connections, setup],
  ].filter(([element, destination]) => element && destination).map(([element, destination]) => {
    const anchor = document.createComment('Desktop position');
    element.before(anchor);
    return { element, destination, anchor };
  });

  function updateMobileLayout() {
    for (const { element, destination, anchor } of movable) {
      if (mobile.matches) destination.append(element);
      else anchor.after(element);
    }
    if (setup) setup.hidden = !mobile.matches;
  }

  updateMobileLayout();
  mobile.addEventListener('change', updateMobileLayout);
  const section = document.getElementById('homeRecent');
  const list = document.getElementById('homeRecentList');
  let requestVersion = 0;
  let controller;
  let inFlight = false;
  let lastCompletedAt = 0;
  let lastSignature = '';
  const icon = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3Z"/></svg>';

  function empty(title, description, retry = false) {
    const box = document.createElement('div');
    box.className = 'home-empty';
    box.innerHTML = icon;
    const copy = document.createElement('div');
    const heading = document.createElement('strong');
    heading.textContent = title;
    const text = document.createElement('p');
    text.textContent = description;
    copy.append(heading, text);
    if (retry) {
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'quiet'; button.textContent = (window.__t ? window.__t('js.retry_action', 'Yeniden dene') : 'Yeniden dene');
      button.addEventListener('click', refresh);
      copy.append(button);
    }
    box.append(copy);
    list.replaceChildren(box);
  }

  function row(item) {
    const article = document.createElement('article');
    article.className = 'home-recent-row';
    article.dataset.fileState = item.available ? 'ready' : 'expired';
    const art = document.createElement('div');
    art.className = 'home-recent-art'; art.innerHTML = icon;
    if (item.thumbnail && /^https:\/\//.test(item.thumbnail)) {
      const image = document.createElement('img');
      image.src = item.thumbnail; image.alt = ''; image.loading = 'lazy'; image.referrerPolicy = 'no-referrer';
      image.addEventListener('error', () => image.remove());
      art.append(image);
    }
    const copy = document.createElement('div'); copy.className = 'home-recent-copy';
    const title = document.createElement('h3'); title.textContent = item.title; title.title = item.title;
    const meta = document.createElement('p');
    const isImage = item.media_type === 'image';
    const audioFmt = String(item.audio_format || item.ext || 'mp3').toUpperCase();
    const audioQuality = item.quality === 'lossless' ? (window.__t ? window.__t('js.lossless', 'Kayıpsız') : 'Kayıpsız') : `${item.quality} kbps`;
    const quality = isImage ? (window.__t ? window.__t('js.photo', 'Fotoğraf'):'Fotoğraf') : item.mode === 'audio' ? (item.quality ? `${audioFmt} · ${audioQuality}` : audioFmt) : item.quality === 'best' ? (window.__t ? window.__t('js.source_quality', 'Kaynak kalitesi'):'Kaynak kalitesi') : `${item.quality}p`;
    const date = new Date(item.downloaded * 1000);
    const fileState = item.available ? (window.__t?.('js.ready_2','Hazır')||'Hazır') : (window.__t?.('js.file_expired','Süresi doldu')||'Süresi doldu');
    const metaText = [fileState, item.platform, quality, Number.isFinite(date.getTime()) ? new Intl.DateTimeFormat((window.LinktenI18n?.getLocale?.()||'tr-TR'), { day: 'numeric', month: 'short' }).format(date) : ''].filter(Boolean).join(' · ');
    const platSvg = typeof createPlatformSvg === 'function' ? createPlatformSvg(item.platform, item.url || '', 12) : null;
    if (platSvg) meta.append(platSvg, document.createTextNode(metaText));
    else meta.textContent = metaText;
    copy.append(title, meta);
    const action = document.createElement(item.available ? 'a' : 'button');
    action.className = 'quiet home-recent-action';
    const label = document.createElement('span');
    label.textContent = item.available ? ((window.__t?.('js.download','İndir'))||'İndir') : (window.__t ? window.__t('js.prepare_again', 'Yeniden hazırla'):'Yeniden hazırla');
    const path = item.available ? 'M12 4v11m-4-4 4 4 4-4M5 16v4h14v-4' : 'M4 11a8 8 0 1 1 2 6m-2-6V5m0 6h6';
    action.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
    action.append(label);
    action.title = label.textContent;
    action.setAttribute('aria-label', `${item.title}: ${label.textContent}`);
    if (item.available) action.href = isImage ? `api/jobs/${encodeURIComponent(item.job_id)}/archive` : `api/jobs/${encodeURIComponent(item.job_id)}/file`;
    else {
      action.type = 'button';
      action.addEventListener('click', async () => {
        if (action.disabled) return;
        action.disabled = true;
        const notice = document.getElementById('homeRecentNotice');
        if (notice) notice.textContent = '';
        try {
          await api(`history/${encodeURIComponent(item.job_id)}/prepare`, {});
          const downloadList = document.getElementById('downloadList');
          if (downloadList) downloadList.open = true;
          if (typeof restoreQueue === 'function') await restoreQueue(true);
          if (typeof announce === 'function') announce((window.__t ? window.__t('js.re_preparing_with_saved_quality_and', 'Kayıtlı kalite ve seçeneklerle yeniden hazırlanıyor.'):'Kayıtlı kalite ve seçeneklerle yeniden hazırlanıyor.'));
          const batchQueue = document.getElementById('batchQueue');
          if (batchQueue && !batchQueue.hidden) {
            const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
            batchQueue.scrollIntoView({ block: 'nearest', behavior: reduced ? 'instant' : 'smooth' });
          }
        } catch (error) {
          if (notice) notice.textContent = error.message;
        } finally {
          action.disabled = false;
        }
      });
    }
    article.append(art, copy, action);
    return article;
  }

  function hasRenderedItems() {
    return lastSignature.startsWith('items:') && list.children.length > 0;
  }

  function syncItems(items) {
    const existing = new Map();
    for (const child of list.children) {
      const key = child.dataset?.renderKey;
      if (key && !existing.has(key)) existing.set(key, child);
    }
    const nextNodes = items.map((item) => {
      const key = JSON.stringify(item);
      const reused = existing.get(key);
      if (reused) {
        existing.delete(key);
        return reused;
      }
      const article = row(item);
      article.dataset.renderKey = key;
      return article;
    });
    const keep = new Set(nextNodes);
    for (const child of Array.from(list.children)) {
      if (!keep.has(child)) child.remove();
    }
    nextNodes.forEach((node, index) => {
      const current = list.children[index];
      if (current !== node) list.insertBefore(node, current || null);
    });
  }

  let lastRenderedItems = null;
  function renderItems(items) {
    lastRenderedItems = items;
    const nextSignature = items.length ? `items:${JSON.stringify(items)}` : 'empty';
    const matchingState = items.length
      ? list.children.length === items.length && Boolean(list.children[0]?.dataset?.renderKey)
      : lastSignature === 'empty' && list.children.length === 1;
    if (nextSignature === lastSignature && matchingState) return;
    lastSignature = nextSignature;
    if (items.length) syncItems(items);
    else empty((window.__t ? window.__t('js.start_with_your_first_video', 'İlk videonla başla.'):'İlk videonla başla.'), (window.__t ? window.__t('js.paste_a_link_above_your_last', 'Bağlantıyı yukarıya yapıştır. İndirdiğin son üç dosya burada görünecek.'):'Bağlantıyı yukarıya yapıştır. İndirdiğin son üç dosya burada görünecek.'));
  }

  async function waitForInitialHome(queue) {
    if (document.body.getAttribute('data-home-pending') === null) return;
    const avatar = document.querySelector?.('#accountMenuToggle img.avatar-img');
    const tasks = [];
    if (typeof avatar?.decode === 'function') tasks.push(avatar.decode());
    if (queue) tasks.push(queue);
    if (!tasks.length) return;
    let deadline;
    try {
      await Promise.race([
        Promise.allSettled(tasks),
        new Promise(resolve => { deadline = setTimeout(resolve, 650); }),
      ]);
    } finally {
      clearTimeout(deadline);
    }
  }

  function revealRecent() {
    section.hidden = false;
    document.body.removeAttribute('data-home-pending');
  }

  async function refresh(trigger) {
    const force = Boolean(
      trigger && (trigger === true || trigger.force || trigger.type === 'akis:session' || trigger.type === 'click')
    );
    const authenticated = document.body.classList.contains('authenticated');
    const allLink = section.querySelector('a');
    const notice = document.getElementById('homeRecentNotice');
    if (!authenticated) {
      section.hidden = true;
      ++requestVersion;
      controller?.abort();
      controller = null;
      inFlight = false;
      if (allLink) allLink.hidden = true;
      notice.textContent = '';
      list.removeAttribute('aria-busy');
      lastSignature = '';
      if (list.children.length) list.replaceChildren();
      return;
    }
    const minInterval = trigger?.type === 'focus' ? 60000 : 500;
    if (!force && (document.hidden || inFlight || (Date.now() - lastCompletedAt < minInterval))) {
      return;
    }
    const version = ++requestVersion;
    controller?.abort();
    const requestController = new AbortController();
    controller = requestController;
    inFlight = true;
    let timedOut = false;
    const timeout = setTimeout(() => {
      timedOut = true;
      requestController.abort();
    }, 8000);
    if (allLink) allLink.hidden = false;
    if (!hasRenderedItems()) list.setAttribute('aria-busy', 'true');
    try {
      const response = await fetch('api/history?offset=0', { credentials: 'same-origin', cache: 'no-store', signal: requestController.signal });
      const data = window.AkisCommon ? await window.AkisCommon.parseJsonSafe(response) : await response.json();
      if (!response.ok) throw new Error(data.error || (window.__t ? window.__t('js.could_not_load_history', 'Geçmiş yüklenemedi.'):'Geçmiş yüklenemedi.'));
      if (version !== requestVersion || !document.body.classList.contains('authenticated')) return;
      lastCompletedAt = Date.now();
      notice.textContent = '';
      renderItems((data.items || []).slice(0, 3));
    } catch (error) {
      if (version !== requestVersion || (error?.name === 'AbortError' && !timedOut) || !document.body.classList.contains('authenticated')) return;
      if (hasRenderedItems()) {
        notice.textContent = (window.__t ? window.__t('js.could_not_refresh_recent_downloads', 'Son indirmeler güncellenemedi.'):'Son indirmeler güncellenemedi.');
        return;
      }
      lastSignature = 'error';
      empty((window.__t ? window.__t('js.could_not_reach_history', 'Geçmişe ulaşılamadı.'):'Geçmişe ulaşılamadı.'), (window.__t ? window.__t('js.check_the_link_and_try_again', 'Bağlantını kontrol edip yeniden deneyebilirsin.'):'Bağlantını kontrol edip yeniden deneyebilirsin.'), true);
    } finally {
      clearTimeout(timeout);
      if (version === requestVersion && document.body.classList.contains('authenticated')) {
        await waitForInitialHome();
      }
      if (version === requestVersion) {
        inFlight = false;
        controller = null;
        list.removeAttribute('aria-busy');
        if (document.body.classList.contains('authenticated')) revealRecent();
      }
    }
  }

  window.addEventListener('akis:session', async (event) => {
    const items = Array.isArray(event.detail?.recentItems) ? event.detail.recentItems : event.detail?.items;
    if (!Array.isArray(items)) return refresh(event);
    const version = ++requestVersion;
    lastCompletedAt = Date.now();
    const allLink = section.querySelector('a');
    if (allLink) allLink.hidden = false;
    renderItems(items);
    if (version === requestVersion && document.body.classList.contains('authenticated')) revealRecent();
  });
  document.querySelector?.('.home-connections')?.addEventListener('click', (event) => {
    const link = event.target.closest('a');
    if (!link) return;
    if (document.getElementById('homeConnectionAccess')?.hidden === false && typeof openLoginPanel === 'function') {
      event.preventDefault();
      openLoginPanel(false, (window.__t ? window.__t('js.sign_in_or_sign_up_for_2', 'iPhone kestirmesi ve Chrome eklentisi kurulumuna erişmek için hesabına giriş yap veya ücretsiz kayıt ol.'):'iPhone kestirmesi ve Chrome eklentisi kurulumuna erişmek için hesabına giriş yap veya ücretsiz kayıt ol.'));
    }
  });
  window.addEventListener('focus', refresh);
  window.addEventListener('linkten:lang-change', () => {
    if (!document.body.classList.contains('authenticated') || !Array.isArray(lastRenderedItems)) return;
    lastSignature = '';
    for (const child of Array.from(list.children)) delete child.dataset.renderKey;
    renderItems(lastRenderedItems);
  });
  document.getElementById('file')?.addEventListener('click', () => setTimeout(() => refresh({ force: true }), 1500));
  refresh();

  // Gate cover-art ambient fade-in until image pixels are decoded so it never snaps in abruptly.
  const pageAmbientImg = document.getElementById('pageAmbientImg');
  if (pageAmbientImg && typeof MutationObserver === 'function' && typeof requestAnimationFrame === 'function') {
    let revealToken = 0;
    const revealCover = () => {
      const token = ++revealToken;
      if (!pageAmbientImg.getAttribute('src') || pageAmbientImg.hidden) {
        pageAmbientImg.classList.remove('is-ready');
        return;
      }
      requestAnimationFrame(() => requestAnimationFrame(() => {
        if (token === revealToken && !pageAmbientImg.hidden && pageAmbientImg.getAttribute('src')) {
          pageAmbientImg.classList.add('is-ready');
        }
      }));
    };
    const syncCoverState = () => {
      ++revealToken;
      pageAmbientImg.classList.remove('is-ready');
      if (!pageAmbientImg.getAttribute('src') || pageAmbientImg.hidden) return;
      if (pageAmbientImg.complete && pageAmbientImg.naturalWidth > 0) revealCover();
    };
    pageAmbientImg.addEventListener('load', revealCover);
    pageAmbientImg.addEventListener('error', () => { ++revealToken; pageAmbientImg.classList.remove('is-ready'); });
    new MutationObserver(syncCoverState).observe(pageAmbientImg, { attributes: true, attributeFilter: ['src', 'hidden'] });
    syncCoverState();
  }
})();
