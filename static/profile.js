const $ = id => document.getElementById(id);
AkisCommon.bindAccountMenu();

const PLATFORM_SVG = {
  YouTube: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg fill"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.3 3.6Z"/></svg>',
  'YouTube Music': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="M10.5 9.5 15 12l-4.5 2.5Z" fill="currentColor" stroke="none"/></svg>',
  X: '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" class="pf-plat-svg fill"><path fill-rule="evenodd" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>',
  TikTok: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg fill"><path d="M16.6 1c.4 3.2 2.2 5.1 5.4 5.3v4.1a10 10 0 0 1-5.3-1.6v7.7a7.5 7.5 0 1 1-6.4-7.4v4.2a3.4 3.4 0 1 0 2.3 3.2V1Z"/></svg>',
  Instagram: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none"/></svg>',
  Facebook: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg fill"><path d="M22 12a10 10 0 1 0-11.6 9.9v-7h-2.5V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.4H15c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12Z"/></svg>',
  Spotify: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg fill"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.59 14.42a.62.62 0 0 1-.86.21c-2.35-1.44-5.31-1.76-8.8-.96a.62.62 0 1 1-.28-1.22c3.81-.87 7.09-.5 9.73 1.11a.62.62 0 0 1 .21.86Zm1.22-2.72a.78.78 0 0 1-1.07.26c-2.69-1.65-6.79-2.13-9.97-1.17a.78.78 0 1 1-.45-1.49c3.64-1.1 8.15-.57 11.24 1.33a.78.78 0 0 1 .25 1.07Zm.11-2.84c-3.22-1.91-8.54-2.09-11.62-1.15a.94.94 0 1 1-.54-1.8c3.53-1.07 9.41-.86 13.12 1.34a.94.94 0 0 1-.96 1.61Z"/></svg>',
  SoundCloud: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><path d="M5 17a3 3 0 0 1 0-6 4 4 0 0 1 7.6-1.5A4.5 4.5 0 0 1 19 17Z"/></svg>',
  Reddit: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><circle cx="12" cy="13" r="6"/><circle cx="9.8" cy="12.5" r=".8" fill="currentColor" stroke="none"/><circle cx="14.2" cy="12.5" r=".8" fill="currentColor" stroke="none"/><path d="M12 7 14 4l3 .8"/></svg>',
  Twitch: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><path d="M4 3h16v11l-4 4h-4l-3 3v-3H4Z"/><path d="M10 8v4m4-4v4"/></svg>',
  GitHub: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg fill"><path d="M12 2a10 10 0 0 0-3.16 19.49c.5.09.68-.22.68-.48v-1.7c-2.78.6-3.37-1.34-3.37-1.34-.45-1.16-1.11-1.47-1.11-1.47-.91-.62.07-.61.07-.61 1 .07 1.53 1.03 1.53 1.03.9 1.53 2.35 1.09 2.92.83.09-.65.35-1.09.63-1.34-2.22-.25-4.55-1.11-4.55-4.95 0-1.09.39-1.99 1.03-2.69-.1-.25-.45-1.27.1-2.65 0 0 .84-.27 2.75 1.02a9.56 9.56 0 0 1 5 0c1.91-1.29 2.75-1.02 2.75-1.02.55 1.38.2 2.4.1 2.65.64.7 1.03 1.6 1.03 2.69 0 3.85-2.34 4.7-4.57 4.95.36.31.68.92.68 1.85v2.75c0 .27.18.58.69.48A10 10 0 0 0 12 2Z"/></svg>',
  Website: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>',
};

const SOCIAL_META = [
  ['instagram', 'Instagram', PLATFORM_SVG.Instagram],
  ['x', 'X', PLATFORM_SVG.X],
  ['youtube', 'YouTube', PLATFORM_SVG.YouTube],
  ['spotify', 'Spotify', PLATFORM_SVG.Spotify],
  ['github', 'GitHub', PLATFORM_SVG.GitHub],
  ['website', 'Web', PLATFORM_SVG.Website],
];

const EXTERNAL_ARROW = '<svg viewBox="0 0 24 24" width="11" height="11" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8"/></svg>';
const PLUS_SPARKLE = '<svg class="plus-mark" viewBox="0 0 24 24" width="11" height="11" aria-hidden="true"><path d="M12 2.5 14.3 9.7 21.5 12 14.3 14.3 12 21.5 9.7 14.3 2.5 12 9.7 9.7Z"/></svg>';

function t(key, fallback, vars) {
  if (window.__t) return window.__t(key, fallback, vars);
  if (!vars) return fallback;
  return String(fallback).replace(/\{(\w+)\}/g, (_, k) => (k in vars ? String(vars[k]) : '{' + k + '}'));
}

async function api(path, body) {
  const response = await fetch('api/' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const result = await AkisCommon.parseJsonSafe(response);
  if (!response.ok) {
    if (response.status === 401) {
      location.href = './?auth=1';
      return new Promise(() => {});
    }
    const error = new Error(result.error || t('js.could_not_load_profile_details', 'Profil bilgisi yüklenemedi.'));
    error.status = response.status;
    throw error;
  }
  return result;
}

$('logout')?.addEventListener('click', async () => {
  try {
    await api('logout', {});
    location.href = './';
  } catch (error) {
    if ($('profilePageNotice')) {
      $('profilePageNotice').textContent = error.message;
      $('profilePageNotice').dataset.state = 'error';
    }
  }
});

if (typeof AkisCommon.bindPwaShell === 'function') AkisCommon.bindPwaShell();

function formatBytes(bytes) {
  if (typeof AkisCommon.formatBytes === 'function') return AkisCommon.formatBytes(bytes, { fallback: '0 B' });
  if (!bytes || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let value = Number(bytes), idx = 0;
  while (value >= 1024 && idx < units.length - 1) { value /= 1024; idx++; }
  return (idx >= 2 ? value.toFixed(1) : Math.round(value)) + ' ' + units[idx];
}

function formatDate(ts, options = { dateStyle: 'long' }) {
  if (!ts) return '';
  return new Intl.DateTimeFormat((window.LinktenI18n?.getLocale?.() || 'tr-TR'), options).format(new Date(Number(ts) * 1000));
}

function formatIsoDay(isoDay, fallback) {
  if (!isoDay || isoDay.length < 10) return fallback || '';
  const parts = isoDay.split('-').map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return fallback || '';
  const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  try {
    return new Intl.DateTimeFormat((window.LinktenI18n?.getLocale?.() || 'tr-TR'), { day: 'numeric', month: 'short', timeZone: 'UTC' }).format(dt);
  } catch {
    return fallback || isoDay;
  }
}

function formatQualityLabel(raw) {
  const q = String(raw || '').trim();
  if (!q) return '';
  if (q === 'best') return t('js.source', 'Kaynak');
  if (q === 'lossless') return t('js.lossless', 'Kayıpsız');
  if (/^\d+$/.test(q)) {
    const n = Number(q);
    return [128, 192, 256, 320].includes(n) ? `${n} kbps` : `${n}p`;
  }
  return q;
}

function qualityBadgeText(item) {
  if (item.media_type === 'image') return 'IMG';
  if (item.mode === 'audio') {
    const fmt = String(item.audio_format || item.ext || 'mp3').toUpperCase();
    const q = item.quality === 'lossless' ? t('js.lossless', 'Kayıpsız') : item.quality;
    return q ? fmt + ' · ' + q : fmt;
  }
  if (item.quality === 'best') return 'MP4 · ' + t('js.source', 'Kaynak');
  return item.quality ? 'MP4 · ' + item.quality + (String(item.quality).endsWith('p') ? '' : 'p') : 'MP4';
}

let copyTimer = null;
let currentPublicUrl = '';
let currentDisplayName = '';
let currentHandle = '';
let currentQrMatrix = null;
let ownerActiveRange = '90';
let ownerPinnedEl = null;
let summaryText90 = '';
let summaryText14 = '';

function setActivitySubtitle(el) {
  const subtitle = $('activitySubtitle');
  if (!subtitle) return;
  document.querySelectorAll('#ownerHeatmapGrid .pf-hm-cell.is-active, #ownerDailyChart .pf-bar-col.is-active').forEach((n) => {
    if (n !== el) n.classList.remove('is-active');
  });
  if (el) {
    el.classList.add('is-active');
    const lbl = el.dataset.dayLabel || '';
    const cnt = Number(el.dataset.dayCount || 0);
    subtitle.textContent = cnt > 0
      ? t('js.label_count_downloads', '{label} · {count} indirme', { label: lbl, count: cnt })
      : t('js.label_no_downloads', '{label} · İndirme yok', { label: lbl });
  } else {
    subtitle.textContent = ownerActiveRange === '90' ? summaryText90 : summaryText14;
  }
}

function renderSocialLinks(links) {
  const host = $('ownerSocialLinks');
  if (!host) return;
  host.replaceChildren();
  const obj = links && typeof links === 'object' ? links : {};
  let count = 0;
  for (const [key, label, svg] of SOCIAL_META) {
    const url = obj[key];
    if (typeof url !== 'string' || !/^https?:\/\//i.test(url)) continue;
    let display = label;
    if (key === 'website') {
      try {
        display = new URL(url).hostname.replace(/^www\./, '') || label;
      } catch {
        display = label;
      }
    }
    const a = document.createElement('a');
    a.className = 'pf-social-chip';
    a.href = url;
    a.target = '_blank';
    a.rel = 'noopener noreferrer nofollow';
    a.title = url;
    const icon = document.createElement('span');
    icon.className = 'pf-social-chip-icon';
    icon.innerHTML = svg;
    const lbl = document.createElement('span');
    lbl.className = 'pf-social-chip-label';
    lbl.textContent = display;
    const ext = document.createElement('span');
    ext.className = 'pf-social-chip-ext';
    ext.innerHTML = EXTERNAL_ARROW;
    a.append(icon, lbl, ext);
    host.append(a);
    count++;
  }
  host.hidden = count === 0;
}

function renderMilestones(stats, isVip) {
  const host = $('ownerMilestones');
  if (!host) return;
  host.replaceChildren();
  const items = [];
  if (isVip) items.push({ plus: true, text: 'Linkten+' });
  if (stats) {
    const total = Number(stats.total_downloads || 0);
    const bytes = Number(stats.total_bytes || 0);
    const pcount = Number(stats.platform_count || (stats.platforms ? stats.platforms.length : 0));
    const streak = Number(stats.streak_days || 0);
    const longest = Number(stats.longest_streak || 0);
    const active30 = Number(stats.active_days_30d || 0);
    const audioC = Number(stats.audio_count || 0);
    const videoC = Number(stats.video_count || 0);
    for (const th of [1000, 500, 100, 25]) {
      if (total >= th) {
        items.push({ text: t('profile_view.badge_archive', '{n}+ Arşiv', { n: th }) });
        break;
      }
    }
    const gb = bytes / (1024 ** 3);
    for (const th of [25, 10, 5, 1]) {
      if (gb >= th) {
        items.push({ text: t('profile_view.badge_volume', '{size}+ Koleksiyon', { size: th + ' GB' }) });
        break;
      }
    }
    if (pcount >= 4 && items.length < 4) items.push({ text: t('profile_view.badge_multi_platform', 'Çoklu Platform') });
    if ((Math.max(streak, longest) >= 7 || active30 >= 20) && items.length < 4) {
      items.push({ text: t('profile_view.badge_steady', 'Sürekli Ritim') });
    }
    if (total >= 20 && items.length < 4) {
      if (audioC / Math.max(1, total) >= 0.6) items.push({ text: t('profile_view.badge_audio', 'Ses Koleksiyoneri') });
      else if (videoC / Math.max(1, total) >= 0.7) items.push({ text: t('profile_view.badge_video', 'Video Arşivcisi') });
    }
  }
  for (const it of items.slice(0, 4)) {
    const span = document.createElement('span');
    span.className = 'pf-milestone' + (it.plus ? ' is-plus' : '');
    if (it.plus) {
      span.innerHTML = PLUS_SPARKLE;
      const txt = document.createElement('span');
      txt.textContent = it.text;
      span.append(txt);
    } else {
      span.textContent = it.text;
    }
    host.append(span);
  }
  host.hidden = items.length === 0;
}

function renderActivity(stats) {
  const hmGrid = $('ownerHeatmapGrid');
  const hmWeekdays = $('ownerHmWeekdays');
  const hmSpan = $('ownerHmSpan');
  const barsHost = $('ownerDailyChart');
  const startLabel = $('activityStartLabel');
  const endLabel = $('activityEndLabel');
  const rhythmStrip = $('ownerRhythmStrip');

  const d90 = Array.isArray(stats.daily_90d) ? stats.daily_90d : [];
  const d14 = Array.isArray(stats.daily_14d) ? stats.daily_14d : [];
  const total90 = Number(stats.total_90d || d90.reduce((s, x) => s + Number(x.count || 0), 0));
  const active90 = Number(stats.active_days_90d || d90.filter(x => Number(x.count || 0) > 0).length);
  const total14 = d14.reduce((s, x) => s + Number(x.count || 0), 0);
  const max14 = Math.max(0, ...d14.map(x => Number(x.count || 0)));

  summaryText90 = total90 > 0
    ? t('profile_view.summary_90d', 'Son 90 günde {total} indirme · {days} aktif gün', { total: total90, days: active90 })
    : t('profile_view.no_activity_90d', 'Son 90 günde kayıtlı aktivite yok');
  summaryText14 = total14 > 0
    ? t('profile_view.summary_14d', 'Son 14 günde {total} indirme · Zirve {peak}/gün', { total: total14, peak: max14 })
    : t('profile_view.no_activity_90d', 'Son 90 günde kayıtlı aktivite yok');

  const wdShort = t('profile_view.weekdays_short', 'Pzt,Sal,Çar,Per,Cum,Cmt,Paz').split(',').map(s => s.trim());
  if (hmWeekdays) {
    hmWeekdays.replaceChildren();
    for (let i = 0; i < 7; i++) {
      const s = document.createElement('span');
      s.textContent = (i === 0 || i === 2 || i === 4 || i === 6) ? (wdShort[i] || '') : '';
      hmWeekdays.append(s);
    }
  }

  if (hmGrid) {
    hmGrid.replaceChildren();
    for (const d of d90) {
      const cnt = Number(d.count || 0);
      const lbl = formatIsoDay(d.day, d.label);
      const cell = document.createElement('button');
      cell.type = 'button';
      cell.className = 'pf-hm-cell';
      cell.dataset.level = String(Number(d.level || 0));
      cell.dataset.dayLabel = lbl;
      cell.dataset.dayCount = String(cnt);
      const aria = cnt > 0
        ? t('js.label_count_downloads', '{label} · {count} indirme', { label: lbl, count: cnt })
        : t('js.label_no_downloads', '{label} · İndirme yok', { label: lbl });
      cell.title = aria;
      cell.setAttribute('aria-label', aria);
      hmGrid.append(cell);
    }
    if (hmSpan && d90.length) {
      hmSpan.textContent = formatIsoDay(d90[0].day, d90[0].label) + ' – ' + formatIsoDay(d90[d90.length - 1].day, d90[d90.length - 1].label);
    }
  }

  if (barsHost) {
    barsHost.replaceChildren();
    for (const d of d14) {
      const cnt = Number(d.count || 0);
      const lbl = formatIsoDay(d.day, d.label);
      const col = document.createElement('button');
      col.type = 'button';
      col.className = 'pf-bar-col' + (max14 > 0 && cnt === max14 ? ' is-peak' : '');
      col.dataset.dayLabel = lbl;
      col.dataset.dayCount = String(cnt);
      const val = document.createElement('span');
      val.className = 'pf-bar-val';
      val.textContent = String(cnt);
      const bar = document.createElement('span');
      bar.className = 'pf-bar-fill';
      if (cnt > 0 && max14 > 0) {
        const pct = cnt === max14 ? 100 : Math.max(16, Math.round(16 + 84 * Math.sqrt(cnt / max14)));
        bar.style.height = pct + '%';
      } else {
        bar.classList.add('is-zero');
        bar.style.height = '4px';
      }
      const aria = cnt > 0
        ? t('js.label_count_downloads', '{label} · {count} indirme', { label: lbl, count: cnt })
        : t('js.label_no_downloads', '{label} · İndirme yok', { label: lbl });
      col.title = aria;
      col.setAttribute('aria-label', aria);
      col.append(val, bar);
      barsHost.append(col);
    }
    if (startLabel && d14.length) startLabel.textContent = formatIsoDay(d14[0].day, d14[0].label);
    if (endLabel && d14.length) endLabel.textContent = formatIsoDay(d14[d14.length - 1].day, d14[d14.length - 1].label) + t('js.today', ' · Bugün');
  }

  if (rhythmStrip) {
    rhythmStrip.replaceChildren();
    const wdFull = t('profile_view.weekdays_full', 'Pazartesi,Salı,Çarşamba,Perşembe,Cuma,Cumartesi,Pazar').split(',').map(s => s.trim());
    const rhythm = stats.rhythm || {};
    const items = [];
    if (typeof rhythm.top_weekday === 'number' && rhythm.top_weekday >= 0 && rhythm.top_weekday < 7 && rhythm.top_period) {
      const pMap = { morning: 'Sabah aktif', afternoon: 'Öğleden sonra aktif', evening: 'Akşam aktif', night: 'Gece kuşu' };
      const periodLbl = t('profile_view.period_' + rhythm.top_period, pMap[rhythm.top_period] || '');
      items.push([t('profile_view.rhythm_label', 'Zaman ritmi'), (wdFull[rhythm.top_weekday] || '') + ' · ' + periodLbl]);
    }
    if (stats.peak_day && Number(stats.peak_day.count || 0) > 0) {
      const pLbl = formatIsoDay(stats.peak_day.day, stats.peak_day.label);
      items.push([
        t('profile_view.peak_day_label', 'En yoğun gün'),
        t('js.label_count_downloads', '{label} · {count} indirme', { label: pLbl, count: Number(stats.peak_day.count) }),
      ]);
    }
    const ls = Number(stats.longest_streak || 0);
    if (ls > 0) {
      items.push([t('profile_view.longest_streak_label', 'En uzun seri'), t('profile_view.days_unit', '{n} gün', { n: ls })]);
    }
    for (const [k, v] of items) {
      const box = document.createElement('div');
      box.className = 'pf-rhythm-item';
      const ks = document.createElement('span');
      ks.className = 'pf-rhythm-k';
      ks.textContent = k;
      const vs = document.createElement('strong');
      vs.className = 'pf-rhythm-v';
      vs.textContent = v;
      box.append(ks, vs);
      rhythmStrip.append(box);
    }
    rhythmStrip.hidden = items.length === 0;
  }

  ownerPinnedEl = null;
  setActivitySubtitle(null);
}

function bindOwnerActivityEvents() {
  const hmView = $('ownerHeatmapView');
  const barsView = $('ownerBarsView');
  const bind = (container, selector) => {
    if (!container) return;
    container.addEventListener('pointerover', (e) => {
      const cell = e.target.closest(selector);
      if (cell) setActivitySubtitle(cell);
    });
    container.addEventListener('focusin', (e) => {
      const cell = e.target.closest(selector);
      if (cell) setActivitySubtitle(cell);
    });
    container.addEventListener('click', (e) => {
      const cell = e.target.closest(selector);
      if (!cell) return;
      ownerPinnedEl = ownerPinnedEl === cell ? null : cell;
      setActivitySubtitle(ownerPinnedEl);
    });
    container.addEventListener('pointerleave', () => setActivitySubtitle(ownerPinnedEl));
    container.addEventListener('focusout', (e) => {
      if (!container.contains(e.relatedTarget)) setActivitySubtitle(ownerPinnedEl);
    });
  };
  bind(hmView, '.pf-hm-cell');
  bind(barsView, '.pf-bar-col');

  const rangeBtns = Array.from(document.querySelectorAll('[data-owner-range]'));
  rangeBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = btn.dataset.ownerRange === '14' ? '14' : '90';
      if (next === ownerActiveRange) return;
      ownerActiveRange = next;
      ownerPinnedEl = null;
      rangeBtns.forEach((b) => {
        const on = b.dataset.ownerRange === ownerActiveRange;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-pressed', String(on));
      });
      if (hmView) hmView.hidden = ownerActiveRange !== '90';
      if (barsView) barsView.hidden = ownerActiveRange !== '14';
      setActivitySubtitle(null);
    });
  });
}
bindOwnerActivityEvents();

function renderPlatformAndFormat(stats) {
  const total = Number(stats.total_downloads || 0);
  const videoC = Number(stats.video_count || 0);
  const audioC = Number(stats.audio_count || 0);
  const imageC = Number(stats.image_count || 0);
  const mixTotal = Math.max(1, videoC + audioC + imageC);
  const vPct = total ? Math.round((videoC * 100) / mixTotal) : 0;
  const aPct = total ? Math.round((audioC * 100) / mixTotal) : 0;
  const iPct = total ? Math.max(0, 100 - vPct - aPct) : 0;

  const qualPill = $('topQualityPill');
  if (qualPill) {
    const qFmt = formatQualityLabel(stats.top_quality);
    if (qFmt) {
      qualPill.textContent = t('profile_view.most_frequent_q', 'En sık: {q}', { q: qFmt });
      qualPill.hidden = false;
    } else {
      qualPill.hidden = true;
    }
  }

  const pCountPill = $('ownerPlatformCountPill');
  const pCount = Number(stats.platform_count || (stats.platforms ? stats.platforms.length : 0));
  if (pCountPill) {
    if (pCount > 0) {
      pCountPill.textContent = t('profile_view.platform_count', '{n} platform', { n: pCount });
      pCountPill.hidden = false;
    } else {
      pCountPill.hidden = true;
    }
  }

  const mixHost = $('ownerMixBar');
  if (mixHost) {
    mixHost.replaceChildren();
    mixHost.className = total ? 'pf-mix-bar' : 'pf-mix-bar is-empty';
    mixHost.setAttribute('role', 'img');
    mixHost.setAttribute('aria-label', total ? `Video %${vPct}, Ses %${aPct}, Görsel %${iPct}` : t('js.format_breakdown_is_empty', 'Format dağılımı boş'));
    for (const [cls, pct] of [['is-video', vPct], ['is-audio', aPct], ['is-image', iPct]]) {
      if (!pct) continue;
      const seg = document.createElement('span');
      seg.className = 'pf-mix-seg ' + cls;
      seg.style.width = pct + '%';
      mixHost.append(seg);
    }
  }

  const ledger = $('ownerMixLedger');
  if (ledger) {
    ledger.replaceChildren();
    const rows = [
      ['is-video', t('profile_view.video_label', 'Video'), videoC, vPct],
      ['is-audio', t('profile_view.audio_label', 'Ses'), audioC, aPct],
      ['is-image', t('profile_view.image_label', 'Görsel'), imageC, iPct],
    ];
    for (const [cls, label, count, pct] of rows) {
      const row = document.createElement('div');
      row.className = 'pf-mix-row';
      const key = document.createElement('span');
      key.className = 'pf-mix-key';
      const dot = document.createElement('i');
      dot.className = 'pf-mix-dot ' + cls;
      key.append(dot, document.createTextNode(label));
      const cnt = document.createElement('span');
      cnt.className = 'pf-mix-count';
      cnt.textContent = t('profile_view.items_count', '{n} kayıt', { n: count });
      const pctEl = document.createElement('strong');
      pctEl.className = 'pf-mix-pct';
      pctEl.textContent = '%' + pct;
      row.append(key, cnt, pctEl);
      ledger.append(row);
    }
  }

  const list = $('ownerPlatformBars');
  if (!list) return;
  list.replaceChildren();
  const platforms = Array.isArray(stats.platforms) ? stats.platforms : [];
  if (!platforms.length) {
    const empty = document.createElement('p');
    empty.className = 'hint';
    empty.textContent = t('js.your_platform_breakdown_will_appear_here', 'İlk indirmenden sonra platform dağılımın burada görünecek.');
    list.append(empty);
    return;
  }
  for (const p of platforms) {
    const row = document.createElement('div');
    row.className = 'pf-plat-row';
    const labelWrap = document.createElement('span');
    labelWrap.className = 'pf-plat-label';
    const iconBox = document.createElement('span');
    iconBox.className = 'pf-plat-icon';
    iconBox.innerHTML = PLATFORM_SVG[p.platform] || PLATFORM_SVG.Website;
    const nameSpan = document.createElement('span');
    nameSpan.className = 'pf-plat-name';
    nameSpan.textContent = p.platform;
    labelWrap.append(iconBox, nameSpan);

    const track = document.createElement('span');
    track.className = 'pf-plat-track';
    const fill = document.createElement('span');
    fill.className = 'pf-plat-fill';
    fill.style.width = Math.max(5, Number(p.share || 0)) + '%';
    track.append(fill);

    const meta = document.createElement('span');
    meta.className = 'pf-plat-meta';
    meta.textContent = Number(p.bytes || 0) > 0
      ? '%' + p.share + ' · ' + formatBytes(p.bytes)
      : '%' + p.share;

    row.append(labelWrap, track, meta);
    list.append(row);
  }
}

function renderRecentGrid(items) {
  const grid = $('ownerRecentGrid');
  const empty = $('ownerRecentEmpty');
  if (!grid || !empty) return;
  grid.replaceChildren();
  if (!items || !items.length) {
    grid.hidden = true;
    empty.hidden = false;
    return;
  }
  grid.hidden = false;
  empty.hidden = true;
  for (const item of items) {
    const card = document.createElement('a');
    card.className = 'profile-media-card';
    card.href = 'gecmis';

    const thumbBox = document.createElement('div');
    thumbBox.className = 'profile-media-thumb';
    const fallback = document.createElement('span');
    fallback.className = 'profile-media-fallback';
    fallback.innerHTML = item.mode === 'audio'
      ? '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M9 17V6l10-2v11"/><circle cx="6" cy="17" r="2.5"/><circle cx="16" cy="15" r="2.5"/></svg>'
      : item.media_type === 'image'
        ? '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m21 16-5-5-6 6-2-2-5 5"/></svg>'
        : '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3Z"/></svg>';
    thumbBox.append(fallback);

    if (item.thumbnail && /^https:\/\//.test(item.thumbnail)) {
      const img = document.createElement('img');
      img.src = item.thumbnail;
      img.alt = '';
      img.loading = 'lazy';
      img.referrerPolicy = 'no-referrer';
      img.addEventListener('error', () => img.remove());
      thumbBox.append(img);
    }

    const badge = document.createElement('span');
    badge.className = 'profile-media-badge';
    badge.textContent = qualityBadgeText(item);
    thumbBox.append(badge);

    const body = document.createElement('div');
    body.className = 'profile-media-body';
    const title = document.createElement('strong');
    title.textContent = item.title || t('js.untitled_media', 'Adsız medya');
    const sub = document.createElement('span');
    sub.className = 'hint';
    const parts = [item.platform || 'Medya'];
    if (item.size) parts.push(formatBytes(item.size));
    if (item.downloaded) parts.push(formatDate(item.downloaded, { dateStyle: 'medium' }));
    sub.textContent = parts.join(' · ');
    body.append(title, sub);

    card.append(thumbBox, body);
    grid.append(card);
  }
}

function buildQrSvg(matrix) {
  if (!Array.isArray(matrix) || !matrix.length) return '';
  const n = matrix.length;
  const pad = 2;
  const size = n + pad * 2;
  let rects = '';
  for (let y = 0; y < n; y++) {
    const row = matrix[y];
    let x = 0;
    while (x < n) {
      if (row[x] === '1') {
        const start = x;
        while (x < n && row[x] === '1') x++;
        rects += `<rect x="${start + pad}" y="${y + pad}" width="${x - start}" height="1"/>`;
      } else {
        x++;
      }
    }
  }
  return `<svg class="pf-qr-svg" viewBox="0 0 ${size} ${size}" width="216" height="216" shape-rendering="crispEdges" role="img" aria-hidden="true"><rect width="${size}" height="${size}" fill="#ffffff"/><g fill="#08090b">${rects}</g></svg>`;
}

let lastSummaryData = null;

function renderSummary(data) {
  lastSummaryData = data;
  const { profile, stats, recent } = data;
  AkisCommon.hydrateAccount(profile);

  const heroCard = $('ownerHeroCard');
  const accent = String(profile.profile_accent || 'auto').toLowerCase();
  if (heroCard) {
    heroCard.classList.toggle('is-plus', Boolean(profile.is_vip));
    heroCard.dataset.accent = accent;
  }

  const cover = $('ownerSocialCover');
  const customWrap = $('ownerCoverCustomWrap');
  const customImg = $('ownerCoverCustomImg');
  const coverImg = $('ownerCoverAmbientImg');
  const rawCoverUrl = String(profile.cover_url || '').trim();
  const safeCoverUrl = /^(?:\/?(?:indir\/)?)?(?:api\/profile\/cover\b|@[a-z0-9._-]+\/cover\b)/i.test(rawCoverUrl) ? rawCoverUrl : '';
  const rawAvatarUrl = String(profile.avatar_url || '').trim();
  const safeAvatarUrl = (/^https:\/\//i.test(rawAvatarUrl)
    || /^(?:\/?(?:indir\/)?)?(?:api\/profile\/avatar\b|@[a-z0-9._-]+\/avatar\b)/i.test(rawAvatarUrl))
    ? rawAvatarUrl : '';

  if (cover) {
    if (safeCoverUrl && customWrap && customImg) {
      if (customImg.getAttribute('src') !== safeCoverUrl) customImg.setAttribute('src', safeCoverUrl);
      customWrap.hidden = false;
      cover.classList.add('has-custom-cover');
      cover.classList.remove('has-ambient');
      if (coverImg) { coverImg.hidden = true; coverImg.removeAttribute('src'); }
    } else {
      if (customWrap) customWrap.hidden = true;
      if (customImg) customImg.removeAttribute('src');
      cover.classList.remove('has-custom-cover');
      if (safeAvatarUrl && accent === 'auto' && coverImg) {
        if (coverImg.getAttribute('src') !== safeAvatarUrl) coverImg.setAttribute('src', safeAvatarUrl);
        coverImg.hidden = false;
        cover.classList.add('has-ambient');
      } else {
        if (coverImg) { coverImg.hidden = true; coverImg.removeAttribute('src'); }
        cover.classList.remove('has-ambient');
      }
    }
  }

  const name = (profile.display_name || '').trim() || (profile.username ? '@' + profile.username : t('js.your_account', 'Hesabın'));
  currentDisplayName = name;
  currentHandle = profile.username ? '@' + profile.username : '';
  currentQrMatrix = Array.isArray(profile.public_qr) ? profile.public_qr : null;

  $('ownerDisplayName').textContent = name;
  $('ownerJoinedLine').textContent = t('js.joined_date', '{date} tarihinde katıldın', { date: formatDate(profile.created) });
  $('ownerEmailLine').textContent = t('js.email_private', '{email} (gizli)', { email: profile.email });

  const badge = $('ownerVisibilityBadge');
  badge.dataset.public = String(Boolean(profile.profile_public));
  badge.textContent = profile.profile_public ? t('js.public', 'Herkese açık') : t('js.private', 'Gizli');

  const watermarkText = $('ownerWatermarkText') || $('ownerCoverWatermark');
  if (watermarkText) watermarkText.textContent = profile.is_vip ? 'linkten+' : (profile.username ? '@' + profile.username : 'linkten');

  const handleEl = $('ownerHandle');
  if (profile.username) {
    handleEl.textContent = '@' + profile.username;
    handleEl.hidden = false;
  } else {
    handleEl.hidden = true;
  }

  const bioEl = $('ownerBio');
  const bioPlaceholder = $('ownerBioPlaceholder');
  if (profile.bio) {
    bioEl.textContent = profile.bio;
    bioEl.hidden = false;
    bioPlaceholder.hidden = true;
  } else {
    bioEl.hidden = true;
    bioPlaceholder.hidden = false;
  }

  renderSocialLinks(profile.profile_links);
  renderMilestones(stats, Boolean(profile.is_vip));

  const shareRow = $('ownerShareRow');
  const publicLink = $('ownerPublicLink');
  const qrBtn = $('ownerQrBtn');
  const setUsernameCta = $('ownerSetUsernameCta');
  const publicHint = $('ownerPublicHint');

  if (profile.username) {
    const relPath = '@' + encodeURIComponent(profile.username);
    currentPublicUrl = new URL(relPath, location.href).href;
    publicLink.href = relPath;
    publicLink.textContent = profile.profile_public ? t('js.view_public_profile', 'Herkese açık profili gör') : t('js.preview_page', 'Sayfayı önizle');
    publicLink.hidden = false;
    if (shareRow) shareRow.hidden = false;
    if (qrBtn) qrBtn.hidden = !currentQrMatrix;
    setUsernameCta.hidden = true;
    publicHint.textContent = profile.profile_public
      ? (profile.public_stats
          ? t('js.public_at_user_with_stats', '@{user} adresin herkese açık (istatistiklerle)', { user: profile.username })
          : t('js.public_at_user', '@{user} adresin herkese açık', { user: profile.username }))
      : t('js.currently_private_only_you_can_view', 'Şu an gizli · önizlemeyi yalnızca sen görebilirsin');
  } else {
    currentPublicUrl = '';
    publicLink.hidden = true;
    if (shareRow) shareRow.hidden = true;
    setUsernameCta.hidden = false;
    publicHint.textContent = t('js.set_a_username_for_a_shareable', 'Paylaşılabilir profil için kullanıcı adı belirle');
  }

  const totalDl = Number(stats.total_downloads || 0);
  $('statTotalDownloads').textContent = String(totalDl);
  $('statMomentum').textContent = totalDl
    ? t('js.last_7d_d7_30d_d30', 'Son 7g: {d7} · 30g: {d30}', { d7: stats.downloads_7d || 0, d30: stats.downloads_30d || 0 })
    : t('js.waiting_for_first_download', 'İlk indirme bekleniyor');

  $('statTotalSize').textContent = formatBytes(stats.total_bytes || 0);
  $('statAvgSize').textContent = totalDl
    ? t('js.average_size_file', 'Ortalama {size} / dosya', { size: formatBytes(stats.avg_bytes || 0) })
    : t('js.no_records_yet', 'Henüz kayıt yok');

  const topP = stats.platforms?.[0];
  const topEl = $('statTopPlatform');
  if (topEl) {
    topEl.replaceChildren();
    if (topP) {
      const ico = document.createElement('span');
      ico.className = 'pf-summary-icon';
      ico.innerHTML = PLATFORM_SVG[topP.platform] || PLATFORM_SVG.Website;
      const lbl = document.createElement('span');
      lbl.textContent = topP.platform;
      topEl.append(ico, lbl);
    } else {
      topEl.textContent = '—';
    }
  }
  $('statTopPlatformSub').textContent = topP
    ? t('js.share_count_items', '%{share} · {count} kayıt', { share: topP.share, count: topP.count })
    : t('js.no_sources_yet', 'Henüz kaynak yok');

  const streak = Number(stats.streak_days || 0);
  $('statStreak').textContent = streak > 0
    ? t('js.countd_streak', '{count} gün seri', { count: streak })
    : t('js.count_active_days', '{count} gün aktif', { count: stats.active_days_30d || 0 });
  $('statActiveDays').textContent = t('js.count_days_in_last_30d', 'Son 30 günde {count} gün', { count: stats.active_days_30d || 0 });

  renderActivity(stats);
  renderPlatformAndFormat(stats);
  renderRecentGrid(recent);

  if ($('statAccountSecurity')) {
    const sess = stats.active_sessions || 1;
    const sc = stats.shortcut_configured ? t('js.shortcut_ready', 'iPhone için Linkten hazır') : t('js.shortcut_disabled', 'iPhone için Linkten kapalı');
    $('statAccountSecurity').textContent = sess + ' aktif cihaz · ' + sc;
  }

  $('profileContent').removeAttribute('aria-busy');
  $('profilePageNotice').textContent = '';
  $('profilePageNotice').dataset.state = '';
}

$('ownerCopyPublicUrl')?.addEventListener('click', async () => {
  if (!currentPublicUrl) return;
  const button = $('ownerCopyPublicUrl');
  if (typeof navigator.share === 'function') {
    try {
      await navigator.share({ title: currentDisplayName + ' · Linkten', url: currentPublicUrl });
      return;
    } catch (err) {
      if (err && err.name === 'AbortError') return;
    }
  }
  try {
    await navigator.clipboard.writeText(currentPublicUrl);
    button.textContent = t('js.copied', 'Kopyalandı');
  } catch {
    button.textContent = t('js.copy_failed', 'Kopyalanamadı');
  }
  clearTimeout(copyTimer);
  copyTimer = setTimeout(() => {
    button.textContent = t('js.share_link', 'Bağlantıyı paylaş');
  }, 1800);
});

// Owner QR modal
const ownerQrDialog = $('ownerQrDialog');
$('ownerQrBtn')?.addEventListener('click', () => {
  if (!ownerQrDialog || !currentQrMatrix || typeof ownerQrDialog.showModal !== 'function') return;
  const card = $('ownerQrCard');
  if (card) card.innerHTML = buildQrSvg(currentQrMatrix);
  if ($('ownerQrUrl')) $('ownerQrUrl').textContent = currentPublicUrl.replace(/^https?:\/\//i, '');
  ownerQrDialog.showModal();
});
$('ownerQrClose')?.addEventListener('click', () => ownerQrDialog?.close());
ownerQrDialog?.addEventListener('click', (e) => { if (e.target === ownerQrDialog) ownerQrDialog.close(); });

$('ownerQrCopy')?.addEventListener('click', async () => {
  if (!currentPublicUrl) return;
  const btn = $('ownerQrCopy');
  const orig = t('profile_view.copy_link', 'Bağlantıyı kopyala');
  try {
    await navigator.clipboard.writeText(currentPublicUrl);
    btn.textContent = t('js.link_copied', 'Bağlantı kopyalandı');
  } catch {
    btn.textContent = t('js.copy_failed', 'Kopyalanamadı');
  }
  setTimeout(() => { btn.textContent = orig; }, 1800);
});

$('ownerQrDownload')?.addEventListener('click', () => {
  if (!Array.isArray(currentQrMatrix) || !currentQrMatrix.length) return;
  const n = currentQrMatrix.length;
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
  const cx = pad - cardPad, cy = pad - cardPad, cw = qrPx + cardPad * 2, ch = qrPx + cardPad * 2, r = 24;
  ctx.fillStyle = '#ffffff';
  ctx.beginPath();
  ctx.moveTo(cx + r, cy);
  ctx.arcTo(cx + cw, cy, cx + cw, cy + ch, r);
  ctx.arcTo(cx + cw, cy + ch, cx, cy + ch, r);
  ctx.arcTo(cx, cy + ch, cx, cy, r);
  ctx.arcTo(cx, cy, cx + cw, cy, r);
  ctx.closePath();
  ctx.fill();
  ctx.fillStyle = '#08090b';
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      if (currentQrMatrix[y][x] === '1') ctx.fillRect(pad + x * scale, pad + y * scale, scale, scale);
    }
  }
  const handle = currentHandle || 'Linkten';
  ctx.textAlign = 'center';
  ctx.fillStyle = '#f6f6f7';
  ctx.font = '600 22px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
  ctx.fillText(handle, width / 2, qrPx + pad + 44);
  ctx.fillStyle = '#a9abb3';
  ctx.font = '500 14px -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
  ctx.fillText(currentPublicUrl.replace(/^https?:\/\//i, ''), width / 2, qrPx + pad + 68);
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

async function loadProfileSummary() {
  try {
    const data = await api('profile/summary?tz=' + encodeURIComponent(String(new Date().getTimezoneOffset())));
    renderSummary(data);
  } catch (error) {
    if (error.message && $('profilePageNotice')) {
      $('profilePageNotice').textContent = error.message;
      $('profilePageNotice').dataset.state = 'error';
    }
    $('profileContent')?.removeAttribute('aria-busy');
  }
}

$('ownerCoverAmbientImg')?.addEventListener('error', () => {
  const coverImg = $('ownerCoverAmbientImg');
  if (coverImg) { coverImg.hidden = true; coverImg.removeAttribute('src'); }
  $('ownerSocialCover')?.classList.remove('has-ambient');
});

$('ownerCoverCustomImg')?.addEventListener('error', () => {
  const img = $('ownerCoverCustomImg');
  if (img) img.removeAttribute('src');
  if ($('ownerCoverCustomWrap')) $('ownerCoverCustomWrap').hidden = true;
  $('ownerSocialCover')?.classList.remove('has-custom-cover');
});

loadProfileSummary();
window.addEventListener('pageshow', (event) => {
  if (event.persisted) loadProfileSummary();
});
window.addEventListener('linkten:lang-change', (event) => {
  if (!lastSummaryData) return;
  if (lastSummaryData.profile) {
    if (lastSummaryData.profile.preferences && event?.detail?.preference) {
      lastSummaryData.profile.preferences.lang = event.detail.preference;
    }
    if (event?.detail?.lang) lastSummaryData.profile.lang = event.detail.lang;
  }
  renderSummary(lastSummaryData);
});
