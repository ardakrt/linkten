(() => {
  const section = document.getElementById('homeRecent');
  const list = document.getElementById('homeRecentList');
  let requestVersion = 0;
  let controller;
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
      button.type = 'button'; button.className = 'quiet'; button.textContent = 'Yeniden dene';
      button.addEventListener('click', refresh);
      copy.append(button);
    }
    box.append(copy);
    list.replaceChildren(box);
  }

  function row(item) {
    const article = document.createElement('article');
    article.className = 'home-recent-row';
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
    const quality = item.mode === 'audio' ? `MP3 · ${item.quality} kbps` : item.quality === 'best' ? 'Kaynak kalitesi' : `${item.quality}p`;
    const date = new Date(item.downloaded * 1000);
    meta.textContent = [item.platform, quality, Number.isFinite(date.getTime()) ? new Intl.DateTimeFormat('tr-TR', { day: 'numeric', month: 'short' }).format(date) : ''].filter(Boolean).join(' · ');
    copy.append(title, meta);
    const action = document.createElement(item.available ? 'a' : 'button');
    action.className = 'quiet';
    action.textContent = item.available ? 'Tekrar indir' : 'Yeniden hazırla';
    action.setAttribute('aria-label', `${item.title}: ${action.textContent}`);
    if (item.available) action.href = `api/jobs/${encodeURIComponent(item.job_id)}/file`;
    else {
      action.type = 'button';
      action.addEventListener('click', async () => {
        if (action.disabled) return;
        action.disabled = true;
        try {
          await api(`history/${encodeURIComponent(item.job_id)}/prepare`, {});
          location.href = './#queue';
          // Reload also restores the queue when the fragment was already selected.
          location.reload();
        } catch (error) {
          document.getElementById('homeRecentNotice').textContent = error.message;
          action.disabled = false;
        }
      });
    }
    article.append(art, copy, action);
    return article;
  }

  async function refresh() {
    const version = ++requestVersion;
    controller?.abort();
    controller = new AbortController();
    const authenticated = document.body.classList.contains('authenticated');
    section.querySelector('a').hidden = !authenticated;
    document.getElementById('homeRecentNotice').textContent = '';
    list.replaceChildren();
    list.removeAttribute('aria-busy');
    if (!authenticated) {
      empty('İndirdiklerin elinin altında.', 'Hesabına giriş yaptığında son indirmelerini burada bulabilirsin.');
      return;
    }
    list.setAttribute('aria-busy', 'true');
    try {
      const response = await fetch('api/history?offset=0', { credentials: 'same-origin', cache: 'no-store', signal: controller.signal });
      if (!response.ok) throw new Error('Geçmiş yüklenemedi.');
      const data = await response.json();
      if (version !== requestVersion) return;
      const items = (data.items || []).slice(0, 3);
      if (items.length) list.replaceChildren(...items.map(row));
      else empty('İlk videonla başla.', 'Bağlantıyı yukarıya yapıştır. İndirdiğin son üç dosya burada görünecek.');
    } catch (error) {
      if (version === requestVersion && error.name !== 'AbortError') empty('Geçmişe ulaşılamadı.', 'Bağlantını kontrol edip yeniden deneyebilirsin.', true);
    } finally {
      if (version === requestVersion) list.removeAttribute('aria-busy');
    }
  }
  window.addEventListener('akis:session', refresh);
  window.addEventListener('focus', refresh);
  document.getElementById('file').addEventListener('click', () => setTimeout(refresh, 1500));
  refresh();
})();
