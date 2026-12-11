/* Music search mode ("Şarkı bul") with persistent selected-tracks tray and single-MP3 / multi-ZIP download. */
(() => {
  const STORAGE_KEY = 'linkten_music_selected_v1';
  const MODE_KEY = 'linkten_intake_mode_v1';
  const MAX_SELECTED = 40;
  const NOTE_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/></svg>';
  const DL_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11m0 0-4-4m4 4 4-4M4 18v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-2"/></svg>';

  const modeSwitch = document.getElementById('intakeModeSwitch');
  const linkTab = document.getElementById('modeLinkTab');
  const searchTab = document.getElementById('modeSearchTab');
  const heroTitle = document.querySelector('#panel .opening h1');
  const modeBadge = document.getElementById('modeSearchBadge');
  const linkForm = document.getElementById('linkForm');
  const searchForm = document.getElementById('musicSearchForm');
  const queryInput = document.getElementById('musicQuery');
  const clearQueryBtn = document.getElementById('clearMusicQuery');
  const searchBtn = document.getElementById('musicSearchButton');
  const finder = document.getElementById('musicFinder');
  const grid = document.getElementById('musicGrid');
  const sourceTabs = document.getElementById('musicSourceTabs');
  const paneTabs = document.getElementById('musicPaneTabs');
  const paneBadge = document.getElementById('musicPaneBadge');
  const ratePills = document.getElementById('musicRatePills');
  const resultsTitle = document.getElementById('musicResultsTitle');
  const resultsMeta = document.getElementById('musicResultsMeta');
  const resultsList = document.getElementById('musicResultsList');
  const emptyState = document.getElementById('musicEmptyState');
  const selectedCard = document.getElementById('musicSelectedCard');
  const selectedCount = document.getElementById('musicSelectedCount');
  const selectedList = document.getElementById('musicSelectedList');
  const selectedHint = document.getElementById('musicSelectedHint');
  const clearSelectedBtn = document.getElementById('clearSelectedMusic');
  const downloadSelectedBtn = document.getElementById('downloadSelectedMusic');

  if (!modeSwitch || !searchForm || !finder) return;

  let activeMode = 'link';
  let activeSource = 'all';
  let activePane = 'results';
  let chosenRate = 320;
  let searchTimer = null;
  let searchSeq = 0;
  let abortCtrl = null;
  let lastResults = [];
  let lastQuery = '';
  let spotifyConfigured = true;
  let busyDownloading = false;
  const MAX_SEARCH_CACHE = 60;
  const SEARCH_CACHE_TTL_MS = 60000;
  const searchCache = new Map();

  function syncResultsAddedState() {
    if (!resultsList) return;
    for (const row of resultsList.querySelectorAll('.music-row')) {
      const url = row.dataset?.url;
      if (!url) continue;
      const added = isSelected(url);
      row.classList.toggle('is-added', added);
      const addBtn = row.querySelector('.music-add-btn');
      if (addBtn) {
        addBtn.classList.toggle('is-added', added);
        addBtn.textContent = added
          ? (window.__t ? window.__t('js.added', 'Eklendi ✓') : 'Eklendi ✓')
          : (window.__t ? window.__t('js.plus_add', '+ Ekle') : '+ Ekle');
        addBtn.setAttribute('aria-pressed', String(added));
      }
    }
  }

  let selectedTracks = loadStoredSelection();

  function loadStoredSelection() {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed)
        ? parsed.filter((t) => t && typeof t.url === 'string' && typeof t.title === 'string').slice(0, MAX_SELECTED)
        : [];
    } catch {
      return [];
    }
  }

  function saveSelection() {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(selectedTracks));
    } catch {}
  }

  function isSelected(url) {
    return selectedTracks.some((t) => t.url === url);
  }

  function formatDuration(sec) {
    if (!sec || !Number.isFinite(Number(sec))) return '';
    const total = Math.round(Number(sec));
    const m = Math.floor(total / 60);
    const s = total % 60;
    return `${m}:${String(s).padStart(2, '0')}`;
  }

  function formatTrackLabel(t) {
    if (!t) return '';
    const artist = (t.artist || '').trim();
    const title = (t.title || (window.__t ? window.__t('js.track', 'Parça'):'Parça')).trim();
    return artist && !title.toLowerCase().includes(artist.toLowerCase()) ? `${artist} - ${title}` : title;
  }

  function setMode(nextMode, { focus = false, clearMessage = true } = {}) {
    activeMode = nextMode === 'search' ? 'search' : 'link';
    modeSwitch.dataset.mode = activeMode;
    linkTab?.setAttribute('aria-selected', String(activeMode === 'link'));
    searchTab?.setAttribute('aria-selected', String(activeMode === 'search'));
    if (heroTitle) {
      const lead = activeMode === 'search' ? (window.__t ? window.__t('js.search_your_song', 'Şarkını arat. '):'Şarkını arat. ') : (window.__t ? window.__t('js.drop_the_link', 'Linki bırak. '):'Linki bırak. ');
      const tail = window.__t ? window.__t('js.get_your_file', 'Dosyanı al.') : 'Dosyanı al.';
      const tailSpan = heroTitle.querySelector('span');
      if (heroTitle.firstChild?.nodeType === Node.TEXT_NODE && tailSpan) {
        heroTitle.firstChild.nodeValue = lead;
        tailSpan.textContent = tail;
      } else {
        heroTitle.innerHTML = `${lead}<span>${tail}</span>`;
      }
    }
    if (linkForm) linkForm.hidden = activeMode !== 'link';
    const bulkEl = document.getElementById('bulkComposer');
    if (bulkEl && activeMode !== 'link') bulkEl.hidden = true;
    searchForm.hidden = activeMode !== 'search';
    finder.hidden = activeMode !== 'search';
    try {
      sessionStorage.setItem(MODE_KEY, activeMode);
    } catch {}
    if (clearMessage && typeof message === 'function') message();
    if (focus) {
      (activeMode === 'search' ? queryInput : document.getElementById('url'))?.focus();
    }
  }

  function setActivePane(pane) {
    activePane = pane === 'selected' ? 'selected' : 'results';
    grid.dataset.activePane = activePane;
    for (const btn of paneTabs?.querySelectorAll('[data-music-pane]') || []) {
      const match = btn.dataset.musicPane === activePane;
      btn.classList.toggle('is-active', match);
      btn.setAttribute('aria-selected', String(match));
    }
  }

  function toggleTrack(item) {
    if (!item?.url) return;
    const idx = selectedTracks.findIndex((t) => t.url === item.url);
    if (idx >= 0) {
      selectedTracks.splice(idx, 1);
    } else {
      if (selectedTracks.length >= MAX_SELECTED) {
        if (typeof message === 'function') message(window.__t ? window.__t('js.you_can_select_at_most_n_2', 'Bir defada en fazla {n} şarkı seçebilirsin.', { n: MAX_SELECTED }) : `Bir defada en fazla ${MAX_SELECTED} şarkı seçebilirsin.`);
        return;
      }
      selectedTracks.push({
        url: item.url,
        id: item.id || '',
        source: item.source || 'ytm',
        title: item.title || (window.__t ? window.__t('js.track_2', 'Şarkı'):'Şarkı'),
        artist: item.artist || '',
        artists: Array.isArray(item.artists) ? item.artists : [],
        album: item.album || '',
        duration: item.duration || null,
        thumbnail: item.thumbnail || null,
        sig: typeof item.sig === 'string' ? item.sig : '',
        sig_exp: Number.isFinite(Number(item.sig_exp)) ? Number(item.sig_exp) : null,
      });
      if (typeof announce === 'function') announce(window.__t ? window.__t('js.name_added_to_selection', '{name} seçilenlere eklendi.', { name: formatTrackLabel(item) }) : `${formatTrackLabel(item)} seçilenlere eklendi.`);
    }
    saveSelection();
    renderSelected();
    syncResultsAddedState();
  }

  function buildTrackRow(item, { inSelected = false } = {}) {
    const added = isSelected(item.url);
    const row = document.createElement('div');
    row.className = 'music-row' + (!inSelected && added ? ' is-added' : '');
    if (item.url) row.dataset.url = item.url;

    const art = document.createElement('div');
    art.className = 'music-art';
    art.innerHTML = NOTE_ICON;
    if (item.thumbnail && /^https:\/\//.test(item.thumbnail)) {
      const img = document.createElement('img');
      img.src = item.thumbnail;
      img.alt = '';
      img.loading = 'lazy';
      img.referrerPolicy = 'no-referrer';
      img.addEventListener('error', () => img.remove());
      art.append(img);
    }

    const copy = document.createElement('div');
    copy.className = 'music-copy';
    const title = document.createElement('div');
    title.className = 'music-title';
    title.textContent = item.title || (window.__t ? window.__t('js.track_2', 'Şarkı'):'Şarkı');
    title.title = formatTrackLabel(item);

    const sub = document.createElement('div');
    sub.className = 'music-sub';
    if (typeof createPlatformSvg === 'function') {
      const plat = item.source === 'spotify' ? 'Spotify' : 'YouTube';
      const svg = createPlatformSvg(plat, item.url, 12);
      if (svg) sub.append(svg);
    }
    const subText = document.createElement('span');
    subText.className = 'music-sub-text';
    subText.textContent = [item.artist, item.album].filter(Boolean).join(' · ') || (item.source === 'spotify' ? 'Spotify' : 'YouTube Music');
    sub.append(subText);
    copy.append(title, sub);

    const dur = document.createElement('span');
    dur.className = 'music-dur';
    dur.textContent = formatDuration(item.duration);

    const actions = document.createElement('div');
    actions.className = 'music-row-actions';

    if (inSelected) {
      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'quiet music-dl-btn';
      removeBtn.setAttribute('aria-label', window.__t ? window.__t('js.remove_title_from_list', '{title} listesinden çıkar', { title: item.title }) : `${item.title} listesinden çıkar`);
      removeBtn.title = (window.__t ? window.__t('js.remove_from_list', 'Listeden çıkar'):'Listeden çıkar');
      removeBtn.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>';
      removeBtn.addEventListener('click', () => toggleTrack(item));
      actions.append(removeBtn);
    } else {
      const addBtn = document.createElement('button');
      addBtn.type = 'button';
      addBtn.className = 'music-add-btn' + (added ? ' is-added' : '');
      addBtn.textContent = added ? (window.__t ? window.__t('js.added', 'Eklendi ✓') : 'Eklendi ✓') : (window.__t ? window.__t('js.plus_add', '+ Ekle') : '+ Ekle');
      addBtn.setAttribute('aria-pressed', String(added));
      addBtn.addEventListener('click', () => toggleTrack(item));

      const dlBtn = document.createElement('button');
      dlBtn.type = 'button';
      dlBtn.className = 'quiet music-dl-btn';
      dlBtn.innerHTML = DL_ICON;
      dlBtn.title = window.__t ? window.__t('js.download_rate_kbps_mp3_now', 'Hemen {rate} kbps MP3 indir', { rate: chosenRate }) : `Hemen ${chosenRate} kbps MP3 indir`;
      dlBtn.setAttribute('aria-label', window.__t ? window.__t('js.download_name_mp3', '{name} MP3 indir', { name: formatTrackLabel(item) }) : `${formatTrackLabel(item)} MP3 indir`);
      dlBtn.addEventListener('click', () => downloadTracks([item], dlBtn, { clearTray: false }));
      actions.append(addBtn, dlBtn);
    }

    row.append(art, copy);
    if (dur.textContent) row.append(dur);
    row.append(actions);
    return row;
  }

  function renderSelected() {
    const count = selectedTracks.length;
    if (modeBadge) {
      modeBadge.textContent = String(count);
      modeBadge.hidden = count === 0;
    }
    if (paneBadge) paneBadge.textContent = String(count);
    if (paneTabs) paneTabs.hidden = count === 0;
    if (selectedCount) selectedCount.textContent = String(count);
    grid.classList.toggle('has-selected', count > 0);
    selectedCard.hidden = count === 0;
    if (count === 0 && activePane === 'selected') setActivePane('results');

    selectedList.replaceChildren(...selectedTracks.map((t) => buildTrackRow(t, { inSelected: true })));
    if (downloadSelectedBtn) {
      downloadSelectedBtn.disabled = busyDownloading || count === 0;
      downloadSelectedBtn.textContent = count === 1
        ? (window.__t ? window.__t('js.download_mp3_rate_kbps', 'MP3 indir ({rate} kbps)', { rate: chosenRate }) : `MP3 indir (${chosenRate} kbps)`)
        : (window.__t ? window.__t('js.batch_download_zip_count', 'Toplu indir · ZIP ({count})', { count }) : `Toplu indir · ZIP (${count})`);
    }
    if (selectedHint) {
      selectedHint.textContent = count === 1
        ? (window.__t ? window.__t('js.single_tracks_download_directly_as_mp3', 'Tek şarkı doğrudan MP3 olarak indirilir.'):'Tek şarkı doğrudan MP3 olarak indirilir.')
        : (window.__t ? window.__t('js.count_tracks_prepare_in_parallel_and', '{count} şarkı paralel hazırlanır ve tek ZIP olarak iner.', { count }) : `${count} şarkı paralel hazırlanır ve tek ZIP olarak iner.`);
    }
  }

  function renderResults() {
    const normalized = value => String(value || '').normalize('NFC').toLowerCase().trim().replace(/\s+/g, ' ');
    const byRecording = new Map();
    const groups = [];
    for (const item of lastResults) {
      const artist = normalized(item.artist);
      const duration = Number(item.duration);
      const key = artist && Number.isFinite(duration) && duration > 0
        ? JSON.stringify([artist, normalized(item.title)]) : '';
      const matches = key ? byRecording.get(key) || [] : [];
      const group = matches.find(items => Math.abs(Number(items[0].duration) - duration) <= 2
        && items.every(entry => entry.source !== item.source));
      if (group) group.push(item);
      else {
        const next = [item];
        groups.push(next);
        if (key) byRecording.set(key, [...matches, next]);
      }
    }
    resultsList.replaceChildren(...groups.flatMap(([item, ...alternates]) => {
      const primary = buildTrackRow(item);
      if (!alternates.length) return [primary];
      const options = document.createElement('details');
      options.className = 'music-source-options';
      const summary = document.createElement('summary');
      summary.textContent = window.__t?.('js.music_other_sources','Diğer kaynaklar') || 'Diğer kaynaklar';
      const sources = alternates.map(track => track.source === 'spotify' ? 'Spotify' : 'YouTube Music');
      summary.textContent += ' · ' + sources.join(', ');
      options.append(summary, ...alternates.map(track => buildTrackRow(track)));
      return [primary, options];
    }));
    finder.classList.toggle('has-music-results', lastResults.length > 0);
    finder.classList.toggle('has-music-query', Boolean(lastQuery));
    if (!lastQuery) {
      resultsTitle.textContent = (window.__t ? window.__t('js.find_song_2', 'Şarkı bul'):'Şarkı bul');
      resultsMeta.textContent = '';
      emptyState.textContent = (window.__t ? window.__t('js.type_a_song_or_artist_above', 'Arama sonuçlarından şarkı eklediğinde burada bir seçim listesi açılır.'):'Arama sonuçlarından şarkı eklediğinde burada bir seçim listesi açılır.');
      emptyState.hidden = false;
      return;
    }
    resultsTitle.textContent = `“${lastQuery}”`;
    if (lastResults.length) {
      emptyState.hidden = true;
      resultsMeta.textContent = activeSource === 'spotify' && !spotifyConfigured
        ? (window.__t ? window.__t('js.spotify_key_not_configured', 'Spotify anahtarı tanımlı değil'):'Spotify anahtarı tanımlı değil')
        : (window.__t ? window.__t('js.count_tracks_found', '{count} şarkı bulundu', { count: lastResults.length }) : `${lastResults.length} şarkı bulundu`);
    } else {
      emptyState.hidden = false;
      resultsMeta.textContent = (window.__t ? window.__t('js.0_results', '0 sonuç'):'0 sonuç');
      emptyState.textContent = activeSource === 'spotify' && !spotifyConfigured
        ? (window.__t ? window.__t('js.spotify_search_key_is_not_configured', 'Spotify arama anahtarı henüz tanımlı değil; Tümü veya YouTube Music sekmesinden aratabilirsin.'):'Spotify arama anahtarı henüz tanımlı değil; Tümü veya YouTube Music sekmesinden aratabilirsin.')
        : (window.__t ? window.__t('js.no_matching_tracks_found_try_a', 'Eşleşen şarkı bulunamadı. Farklı bir ifade dene.'):'Eşleşen şarkı bulunamadı. Farklı bir ifade dene.');
    }
  }

  async function runSearch(rawQuery) {
    const q = String(rawQuery || '').trim();
    if (clearQueryBtn) clearQueryBtn.hidden = !q;
    if (q.length < 2) {
      if (!q) {
        lastQuery = '';
        lastResults = [];
        renderResults();
      }
      return;
    }
    if (typeof supportedLink === 'function' && supportedLink(q)) {
      const urlInput = document.getElementById('url');
      if (urlInput) {
        urlInput.value = q;
        setMode('link', { focus: false });
        if (typeof start === 'function') start();
        return;
      }
    }
    const cacheKey = `${activeSource}|${q.toLowerCase()}`;
    const cached = searchCache.get(cacheKey);
    if (cached && performance.now() - cached.at < SEARCH_CACHE_TTL_MS) {
      lastQuery = q;
      lastResults = cached.items;
      spotifyConfigured = cached.spotifyConfigured;
      setActivePane('results');
      renderResults();
      return;
    }
    const seq = ++searchSeq;
    abortCtrl?.abort();
    abortCtrl = typeof AbortController === 'function' ? new AbortController() : null;
    if (typeof message === 'function') message();
    finder.classList.add('has-music-query');
    resultsTitle.textContent = `“${q}”`;
    resultsMeta.textContent = (window.__t ? window.__t('js.searching', 'Aranıyor…'):'Aranıyor…');
    if (searchBtn) searchBtn.disabled = true;
    try {
      const res = await fetch('api/music/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        signal: abortCtrl?.signal,
        body: JSON.stringify({ query: q, source: activeSource }),
      });
      const data = await res.json().catch(() => ({}));
      if (seq !== searchSeq) return;
      if (!res.ok) throw new Error(data.error || (window.__t ? window.__t('js.could_not_search_right_now', 'Arama şu an yapılamadı.'):'Arama şu an yapılamadı.'));
      lastQuery = q;
      lastResults = Array.isArray(data.items) ? data.items : [];
      spotifyConfigured = Boolean(data.spotify_configured);
      const nowMs = performance.now();
      for (const [k, entry] of searchCache) {
        if (nowMs - entry.at >= SEARCH_CACHE_TTL_MS) searchCache.delete(k);
      }
      if (searchCache.has(cacheKey)) searchCache.delete(cacheKey);
      while (searchCache.size >= MAX_SEARCH_CACHE) {
        const oldestKey = searchCache.keys().next().value;
        if (oldestKey === undefined) break;
        searchCache.delete(oldestKey);
      }
      searchCache.set(cacheKey, { at: nowMs, items: lastResults, spotifyConfigured });
      setActivePane('results');
      renderResults();
    } catch (err) {
      if (err?.name === 'AbortError' || seq !== searchSeq) return;
      resultsMeta.textContent = '';
      if (typeof message === 'function') message(err.message || (window.__t ? window.__t('js.search_failed', 'Arama başarısız oldu.'):'Arama başarısız oldu.'));
    } finally {
      if (seq === searchSeq && searchBtn) searchBtn.disabled = false;
    }
  }

  async function downloadTracks(items, triggerBtn, { clearTray = true } = {}) {
    if (busyDownloading || !Array.isArray(items) || !items.length) return;
    busyDownloading = true;
    if (triggerBtn) triggerBtn.disabled = true;
    if (downloadSelectedBtn) downloadSelectedBtn.disabled = true;
    if (typeof message === 'function') message();
    try {
      if (items.length === 1) {
        const item = items[0];
        if (typeof window.LinktenSingleTrack === 'function') {
          await window.LinktenSingleTrack(item.url, item, chosenRate, { chosenMode: 'audio' });
        }
        if (clearTray) {
          selectedTracks = [];
          saveSelection();
          renderSelected();
          renderResults();
        }
        return;
      }
      const batchPayload = {
        urls: items.slice(0, MAX_SELECTED).map((t) => ({ url: t.url, track: t })),
        mode: 'audio',
        quality: chosenRate,
        audio_format: 'mp3',
      };
      const result = await api('batch', batchPayload);
      if (result.items.length >= 2 && typeof registerAutoZipBatch === 'function') {
        registerAutoZipBatch(result.items.map((i) => i.id), 'Muzik-Secilenler');
      }
      const labelMap = Object.fromEntries(items.map((t) => [t.url, formatTrackLabel(t)]));
      if (typeof appendBatchItems === 'function') {
        appendBatchItems(
          result.items,
          window.__t ? window.__t('js.count_tracks_queued_as_mp3_rate', '{count} şarkı MP3 ({rate} kbps) olarak sıraya eklendi. Hazırlama bitince ZIP otomatik indirilecek.', { count: result.items.length, rate: chosenRate }) : `${result.items.length} şarkı MP3 (${chosenRate} kbps) olarak sıraya eklendi. Hazırlama bitince ZIP otomatik indirilecek.`,
          'audio',
          labelMap,
        );
      }
      if (clearTray) {
        selectedTracks = [];
        saveSelection();
        renderSelected();
        renderResults();
      }
      const listEl = document.getElementById('downloadList');
      if (listEl) listEl.open = true;
      const batchQ = document.getElementById('batchQueue');
      if (batchQ && !batchQ.hidden) {
        const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
        batchQ.scrollIntoView({ block: 'nearest', behavior: reduced ? 'instant' : 'smooth' });
      }
    } catch (err) {
      if (typeof message === 'function') message(err.message || (window.__t ? window.__t('js.could_not_prepare_tracks', 'Şarkılar hazırlanamadı.') : 'Şarkılar hazırlanamadı.'));
    } finally {
      busyDownloading = false;
      if (triggerBtn) triggerBtn.disabled = false;
      renderSelected();
    }
  }

  linkTab?.addEventListener('click', () => setMode('link', { focus: true }));
  searchTab?.addEventListener('click', () => setMode('search', { focus: true }));

  searchForm.addEventListener('submit', (e) => {
    e.preventDefault();
    clearTimeout(searchTimer);
    runSearch(queryInput.value);
  });

  queryInput?.addEventListener('input', () => {
    clearTimeout(searchTimer);
    const val = queryInput.value.trim();
    if (clearQueryBtn) clearQueryBtn.hidden = !queryInput.value;
    if (!val) {
      lastQuery = '';
      lastResults = [];
      renderResults();
      return;
    }
    if (typeof supportedLink === 'function' && supportedLink(val)) {
      runSearch(val);
      return;
    }
    if (val.length >= 2) {
      searchTimer = setTimeout(() => runSearch(val), 360);
    }
  });

  clearQueryBtn?.addEventListener('click', () => {
    clearTimeout(searchTimer);
    queryInput.value = '';
    clearQueryBtn.hidden = true;
    lastQuery = '';
    lastResults = [];
    renderResults();
    queryInput.focus();
  });

  sourceTabs?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-music-source]');
    if (!btn) return;
    activeSource = btn.dataset.musicSource || 'all';
    for (const pill of sourceTabs.querySelectorAll('[data-music-source]')) {
      const on = pill === btn;
      pill.classList.toggle('is-active', on);
      pill.setAttribute('aria-pressed', String(on));
    }
    if (queryInput.value.trim().length >= 2) runSearch(queryInput.value);
    else renderResults();
  });

  paneTabs?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-music-pane]');
    if (btn) setActivePane(btn.dataset.musicPane);
  });

  ratePills?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-music-rate]');
    if (!btn) return;
    const rate = Number(btn.dataset.musicRate);
    if (![320, 192, 128].includes(rate)) return;
    chosenRate = rate;
    for (const pill of ratePills.querySelectorAll('[data-music-rate]')) {
      const on = pill === btn;
      pill.classList.toggle('is-active', on);
      pill.setAttribute('aria-pressed', String(on));
    }
    renderSelected();
  });

  clearSelectedBtn?.addEventListener('click', () => {
    selectedTracks = [];
    saveSelection();
    renderSelected();
    renderResults();
  });

  downloadSelectedBtn?.addEventListener('click', () => {
    downloadTracks(selectedTracks, downloadSelectedBtn, { clearTray: true });
  });

  window.LinktenOpenMusicSearch = (initialQuery = '') => {
    setMode('search', { focus: true });
    if (initialQuery && queryInput) {
      queryInput.value = initialQuery;
      if (clearQueryBtn) clearQueryBtn.hidden = false;
      runSearch(initialQuery);
    }
  };

  try {
    if (sessionStorage.getItem(MODE_KEY) === 'search') setMode('search', { focus: false, clearMessage: false });
  } catch {}
  renderSelected();
  renderResults();

  window.addEventListener('linkten:lang-change', () => {
    if (activeMode === 'search') {
      setMode('search', { focus: false, clearMessage: false });
    }
    renderSelected();
    renderResults();
  });
})();
