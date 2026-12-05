const $ = id => document.getElementById(id);
AkisCommon.bindAccountMenu();

const PLATFORM_SVG = {
  YouTube: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="plat-svg fill"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.3 3.6Z"/></svg>',
  X: '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" class="plat-svg fill"><path fill-rule="evenodd" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>',
  TikTok: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="plat-svg fill"><path d="M16.6 1c.4 3.2 2.2 5.1 5.4 5.3v4.1a10 10 0 0 1-5.3-1.6v7.7a7.5 7.5 0 1 1-6.4-7.4v4.2a3.4 3.4 0 1 0 2.3 3.2V1Z"/></svg>',
  Instagram: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="plat-svg"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none"/></svg>',
  Facebook: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="plat-svg fill"><path d="M22 12a10 10 0 1 0-11.6 9.9v-7h-2.5V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.4H15c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12Z"/></svg>',
  Spotify: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="plat-svg fill"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.59 14.42a.62.62 0 0 1-.86.21c-2.35-1.44-5.31-1.76-8.8-.96a.62.62 0 1 1-.28-1.22c3.81-.87 7.09-.5 9.73 1.11a.62.62 0 0 1 .21.86Zm1.22-2.72a.78.78 0 0 1-1.07.26c-2.69-1.65-6.79-2.13-9.97-1.17a.78.78 0 1 1-.45-1.49c3.64-1.1 8.15-.57 11.24 1.33a.78.78 0 0 1 .25 1.07Zm.11-2.84c-3.22-1.91-8.54-2.09-11.62-1.15a.94.94 0 1 1-.54-1.8c3.53-1.07 9.41-.86 13.12 1.34a.94.94 0 0 1-.96 1.61Z"/></svg>',
};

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
    const error = new Error(result.error || (window.__t ? window.__t('js.could_not_load_profile_details', 'Profil bilgisi yüklenemedi.'):'Profil bilgisi yüklenemedi.'));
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
  return new Intl.DateTimeFormat((window.LinktenI18n?.getLocale?.()||'tr-TR'), options).format(new Date(Number(ts) * 1000));
}

function qualityBadgeText(item) {
  if (item.media_type === 'image') return 'IMG';
  if (item.mode === 'audio') {
    const fmt = String(item.audio_format || item.ext || 'mp3').toUpperCase();
    const q = item.quality === 'lossless' ? (window.__t ? window.__t('js.lossless', 'Kayıpsız') : 'Kayıpsız') : item.quality;
    return q ? fmt + ' · ' + q : fmt;
  }
  if (item.quality === 'best') return 'MP4 · ' + (window.__t ? window.__t('js.source', 'Kaynak') : 'Kaynak');
  return item.quality ? 'MP4 · ' + item.quality + (String(item.quality).endsWith('p') ? '' : 'p') : 'MP4';
}

let copyTimer = null;
let currentPublicUrl = '';
let currentDisplayName = '';

function renderDailyChart(daily) {
  const host = $('ownerDailyChart');
  const peakPill = $('activityPeakPill');
  const startLabel = $('activityStartLabel');
  const endLabel = $('activityEndLabel');
  const subtitle = $('activitySubtitle');
  if (!host) return;
  host.replaceChildren();
  const items = Array.isArray(daily) ? daily : [];
  const maxCount = Math.max(0, ...items.map(d => Number(d.count || 0)));
  const total14 = items.reduce((sum, d) => sum + Number(d.count || 0), 0);
  const todayItem = items.length ? items[items.length - 1] : null;
  const defaultSubtitle = total14
    ? (window.__t ? window.__t('js.total_downloads_in_14d_today_today', '14 günde {total} indirme · Bugün {today}', { total: total14, today: Number(todayItem?.count || 0) }) : `14 günde ${total14} indirme · Bugün ${Number(todayItem?.count || 0)}`)
    : (window.__t ? window.__t('js.daily_download_breakdown', 'Günlük indirme dağılımı'):'Günlük indirme dağılımı');
  if (subtitle) subtitle.textContent = defaultSubtitle;
  if (peakPill) peakPill.textContent = maxCount ? (window.__t ? window.__t('js.peak_count_day', 'Zirve: {count} / gün', { count: maxCount }) : `Zirve: ${maxCount} / gün`) : (window.__t ? window.__t('js.last_14_days_empty', 'Son 14 gün boş'):'Son 14 gün boş');
  if (startLabel && items.length) startLabel.textContent = items[0].label;
  if (endLabel && todayItem) endLabel.textContent = todayItem.label + (window.__t ? window.__t('js.today', ' · Bugün'):' · Bugün');

  host.removeAttribute('role');
  host.setAttribute(
    'aria-label',
    maxCount
      ? (window.__t ? window.__t('js.last_14_day_download_activity_peak', 'Son 14 günlük indirme aktivitesi, en yüksek gün {max} indirme', { max: maxCount }) : `Son 14 günlük indirme aktivitesi, en yüksek gün ${maxCount} indirme`)
      : (window.__t ? window.__t('js.no_download_activity_in_the_last', 'Son 14 günde indirme aktivitesi yok'):'Son 14 günde indirme aktivitesi yok')
  );

  let pinnedCol = null;
  const setPreview = (item, col) => {
    for (const child of host.children) child.classList.toggle('is-active', child === col);
    if (!subtitle) return;
    if (!item) {
      subtitle.textContent = defaultSubtitle;
      return;
    }
    const c = Number(item.count || 0);
    subtitle.textContent = c > 0
      ? (window.__t ? window.__t('js.label_count_downloads', '{label} · {count} indirme', { label: item.label, count: c }) : `${item.label} · ${c} indirme`)
      : (window.__t ? window.__t('js.label_no_downloads', '{label} · İndirme yok', { label: item.label }) : `${item.label} · İndirme yok`);
  };

  for (const d of items) {
    const count = Number(d.count || 0);
    const col = document.createElement('button');
    col.type = 'button';
    col.className = 'activity-bar-col' + (maxCount > 0 && count === maxCount ? ' is-peak' : '');
    const val = document.createElement('span');
    val.className = 'activity-bar-val';
    val.textContent = String(count);
    const bar = document.createElement('span');
    bar.className = 'activity-bar-fill';
    if (count > 0 && maxCount > 0) {
      // Square-root scale preserves small-day differences even alongside large playlist spikes.
      const pct = count === maxCount ? 100 : Math.max(18, Math.round(18 + 82 * Math.sqrt(count / maxCount)));
      bar.style.height = pct + '%';
    } else {
      bar.classList.add('is-zero');
      bar.style.height = '4px';
    }
    const labelText = count > 0
      ? (window.__t ? window.__t('js.label_count_downloads_2', '{label}: {count} indirme', { label: d.label, count }) : `${d.label}: ${count} indirme`)
      : (window.__t ? window.__t('js.label_no_downloads_2', '{label}: İndirme yok', { label: d.label }) : `${d.label}: İndirme yok`);
    col.title = labelText;
    col.setAttribute('aria-label', labelText);
    col.addEventListener('pointerenter', () => setPreview(d, col));
    col.addEventListener('focus', () => setPreview(d, col));
    col.addEventListener('click', () => {
      pinnedCol = pinnedCol === col ? null : col;
      setPreview(pinnedCol ? d : null, pinnedCol);
    });
    col.append(val, bar);
    host.append(col);
  }
  host.onpointerleave = () => {
    if (!pinnedCol) setPreview(null, null);
    else {
      const idx = Array.prototype.indexOf.call(host.children, pinnedCol);
      setPreview(items[idx] || null, pinnedCol);
    }
  };
  host.onfocusout = (e) => {
    if (!host.contains(e.relatedTarget) && !pinnedCol) setPreview(null, null);
  };
}

function renderPlatformAndFormat(stats) {
  const total = Number(stats.total_downloads || 0);
  const videoC = Number(stats.video_count || 0);
  const audioC = Number(stats.audio_count || 0);
  const imageC = Number(stats.image_count || 0);
  const mixTotal = Math.max(1, videoC + audioC + imageC);
  const vPct = total ? Math.round((videoC * 100) / mixTotal) : 0;
  const aPct = total ? Math.round((audioC * 100) / mixTotal) : 0;
  const iPct = total ? Math.max(0, 100 - vPct - aPct) : 0;

  if ($('formatMixSubtitle')) {
    $('formatMixSubtitle').textContent = total
      ? (window.__t ? window.__t('js.video_2', 'Video %'):'Video %') + vPct + (window.__t ? window.__t('js.audio', ' · Ses %'):' · Ses %') + aPct + (window.__t ? window.__t('js.photo_2', ' · Görsel %'):' · Görsel %') + iPct
      : (window.__t ? window.__t('js.no_saved_media_yet', 'Henüz kayıtlı medya yok'):'Henüz kayıtlı medya yok');
  }
  const qualPill = $('topQualityPill');
  if (qualPill) {
    if (stats.top_quality) {
      qualPill.textContent = (window.__t ? window.__t('js.most_frequent', 'En sık: '):'En sık: ') + (stats.top_quality === 'best' ? 'Kaynak' : stats.top_quality);
      qualPill.hidden = false;
    } else {
      qualPill.hidden = true;
    }
  }

  const mixHost = $('ownerMixBar');
  if (mixHost) {
    mixHost.replaceChildren();
    mixHost.className = total ? 'mix-bar' : 'mix-bar is-empty';
    mixHost.setAttribute('role', 'img');
    mixHost.setAttribute('aria-label', total ? `Format dağılımı: Video %${vPct}, Ses %${aPct}, Görsel %${iPct}` : (window.__t ? window.__t('js.format_breakdown_is_empty', 'Format dağılımı boş'):'Format dağılımı boş'));
    for (const [cls, pct] of [['mix-video', vPct], ['mix-audio', aPct], ['mix-image', iPct]]) {
      if (!pct) continue;
      const seg = document.createElement('span');
      seg.className = 'mix-seg ' + cls;
      seg.style.width = pct + '%';
      mixHost.append(seg);
    }
  }

  const list = $('ownerPlatformBars');
  if (!list) return;
  list.replaceChildren();
  const platforms = Array.isArray(stats.platforms) ? stats.platforms : [];
  if (!platforms.length) {
    const empty = document.createElement('p');
    empty.className = 'hint';
    empty.textContent = (window.__t ? window.__t('js.your_platform_breakdown_will_appear_here', 'İlk indirmenden sonra platform dağılımın burada görünecek.'):'İlk indirmenden sonra platform dağılımın burada görünecek.');
    list.append(empty);
    return;
  }
  for (const p of platforms) {
    const row = document.createElement('div');
    row.className = 'social-plat-row';
    const labelWrap = document.createElement('span');
    labelWrap.className = 'social-plat-label';
    if (PLATFORM_SVG[p.platform]) {
      const iconBox = document.createElement('span');
      iconBox.className = 'social-plat-icon';
      iconBox.innerHTML = PLATFORM_SVG[p.platform];
      labelWrap.append(iconBox);
    }
    const nameSpan = document.createElement('span');
    nameSpan.className = 'social-plat-name';
    nameSpan.textContent = p.platform;
    labelWrap.append(nameSpan);

    const track = document.createElement('span');
    track.className = 'social-plat-track';
    const fill = document.createElement('span');
    fill.className = 'social-plat-fill';
    fill.style.width = Math.max(6, Number(p.share || 0)) + '%';
    track.append(fill);

    const meta = document.createElement('span');
    meta.className = 'social-plat-pct';
    meta.textContent = p.count + ' (%' + p.share + ')';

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
    title.textContent = item.title || (window.__t ? window.__t('js.untitled_media', 'Adsız medya'):'Adsız medya');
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

let lastSummaryData = null;

function renderSummary(data) {
  lastSummaryData = data;
  const { profile, stats, recent } = data;
  AkisCommon.hydrateAccount(profile);

  const cover = $('ownerSocialCover');
  const coverImg = $('ownerCoverAmbientImg');
  if (cover && coverImg) {
    const rawAvatarUrl = String(profile.avatar_url || '').trim();
    const safeAvatarUrl = (/^https:\/\//i.test(rawAvatarUrl)
      || /^data:image\/webp;base64,[A-Za-z0-9+/]+={0,2}$/.test(rawAvatarUrl)
      || /^(?:\/?(?:indir\/)?)?(?:api\/profile\/avatar\b|@[a-z0-9._-]+\/avatar\b)/i.test(rawAvatarUrl))
      ? rawAvatarUrl
      : '';
    if (safeAvatarUrl) {
      if (coverImg.getAttribute('src') !== safeAvatarUrl) coverImg.setAttribute('src', safeAvatarUrl);
      coverImg.hidden = false;
      cover.classList.add('has-ambient');
    } else {
      coverImg.hidden = true;
      coverImg.removeAttribute('src');
      cover.classList.remove('has-ambient');
    }
  }

  const name = (profile.display_name || '').trim() || (profile.username ? '@' + profile.username : (window.__t ? window.__t('js.your_account', 'Hesabın'):'Hesabın'));
  currentDisplayName = name;
  $('ownerDisplayName').textContent = name;
  $('ownerJoinedLine').textContent = window.__t ? window.__t('js.joined_date', '{date} tarihinde katıldın', { date: formatDate(profile.created) }) : `${formatDate(profile.created)} tarihinde katıldın`;
  $('ownerEmailLine').textContent = window.__t ? window.__t('js.email_private', '{email} (gizli)', { email: profile.email }) : `${profile.email} (gizli)`;

  const badge = $('ownerVisibilityBadge');
  badge.dataset.public = String(Boolean(profile.profile_public));
  badge.textContent = profile.profile_public ? (window.__t ? window.__t('js.public', 'Herkese açık'):'Herkese açık') : (window.__t ? window.__t('js.private', 'Gizli'):'Gizli');
  $('ownerHeroCard')?.classList.toggle('is-plus', Boolean(profile.is_vip));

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

  const publicLink = $('ownerPublicLink');
  const copyBtn = $('ownerCopyPublicUrl');
  const setUsernameCta = $('ownerSetUsernameCta');
  const publicHint = $('ownerPublicHint');

  if (profile.username) {
    const relPath = '@' + encodeURIComponent(profile.username);
    currentPublicUrl = new URL(relPath, location.href).href;
    publicLink.href = relPath;
    publicLink.textContent = profile.profile_public ? (window.__t ? window.__t('js.view_public_profile', 'Herkese açık profili gör'):'Herkese açık profili gör') : (window.__t ? window.__t('js.preview_page', 'Sayfayı önizle'):'Sayfayı önizle');
    publicLink.hidden = false;
    copyBtn.hidden = false;
    setUsernameCta.hidden = true;
    publicHint.textContent = profile.profile_public
      ? (profile.public_stats
          ? (window.__t ? window.__t('js.public_at_user_with_stats', '@{user} adresin herkese açık (istatistiklerle)', { user: profile.username }) : '@' + profile.username + ' adresin herkese açık (istatistiklerle)')
          : (window.__t ? window.__t('js.public_at_user', '@{user} adresin herkese açık', { user: profile.username }) : '@' + profile.username + ' adresin herkese açık'))
      : (window.__t ? window.__t('js.currently_private_only_you_can_view', 'Şu an gizli · önizlemeyi yalnızca sen görebilirsin'):'Şu an gizli · önizlemeyi yalnızca sen görebilirsin');
  } else {
    currentPublicUrl = '';
    publicLink.hidden = true;
    copyBtn.hidden = true;
    setUsernameCta.hidden = false;
    publicHint.textContent = (window.__t ? window.__t('js.set_a_username_for_a_shareable', 'Paylaşılabilir profil için kullanıcı adı belirle'):'Paylaşılabilir profil için kullanıcı adı belirle');
  }

  const totalDl = Number(stats.total_downloads || 0);
  $('statTotalDownloads').textContent = String(totalDl);
  $('statMomentum').textContent = totalDl
    ? (window.__t ? window.__t('js.last_7d_d7_30d_d30', 'Son 7g: {d7} · 30g: {d30}', { d7: stats.downloads_7d || 0, d30: stats.downloads_30d || 0 }) : ('Son 7g: ' + (stats.downloads_7d || 0) + ' · 30g: ' + (stats.downloads_30d || 0)))
    : (window.__t ? window.__t('js.waiting_for_first_download', 'İlk indirme bekleniyor'):'İlk indirme bekleniyor');

  $('statTotalSize').textContent = formatBytes(stats.total_bytes || 0);
  $('statAvgSize').textContent = totalDl
    ? (window.__t ? window.__t('js.average_size_file', 'Ortalama {size} / dosya', { size: formatBytes(stats.avg_bytes || 0) }) : ('Ortalama ' + formatBytes(stats.avg_bytes || 0) + ' / dosya'))
    : (window.__t ? window.__t('js.no_records_yet', 'Henüz kayıt yok'):'Henüz kayıt yok');

  const topP = stats.platforms?.[0];
  $('statTopPlatform').textContent = topP ? topP.platform : '—';
  $('statTopPlatformSub').textContent = topP
    ? (window.__t ? window.__t('js.share_count_items', '%{share} · {count} kayıt', { share: topP.share, count: topP.count }) : ('%' + topP.share + ' · ' + topP.count + ' kayıt'))
    : (window.__t ? window.__t('js.no_sources_yet', 'Henüz kaynak yok') : 'Henüz kaynak yok');

  const streak = Number(stats.streak_days || 0);
  $('statStreak').textContent = streak > 0 ? (window.__t ? window.__t('js.countd_streak', '{count} gün seri', { count: streak }) : `${streak} gün seri`) : (window.__t ? window.__t('js.count_active_days', '{count} gün aktif', { count: stats.active_days_30d || 0 }) : `${stats.active_days_30d || 0} gün aktif`);
  $('statActiveDays').textContent = window.__t ? window.__t('js.count_days_in_last_30d', 'Son 30 günde {count} gün', { count: stats.active_days_30d || 0 }) : `Son 30 günde ${stats.active_days_30d || 0} gün`;

  renderDailyChart(stats.daily_14d);
  renderPlatformAndFormat(stats);
  renderRecentGrid(recent);

  if ($('statAccountSecurity')) {
    const sess = stats.active_sessions || 1;
    const sc = stats.shortcut_configured ? (window.__t ? window.__t('js.shortcut_ready', 'Kestirme hazır'):'Kestirme hazır') : (window.__t ? window.__t('js.shortcut_disabled', 'Kestirme kapalı'):'Kestirme kapalı');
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
    button.textContent = (window.__t ? window.__t('js.copied', 'Kopyalandı'):'Kopyalandı');
  } catch {
    button.textContent = (window.__t ? window.__t('js.copy_failed', 'Kopyalanamadı'):'Kopyalanamadı');
  }
  clearTimeout(copyTimer);
  copyTimer = setTimeout(() => {
    button.textContent = (window.__t ? window.__t('js.share_link', 'Bağlantıyı paylaş'):'Bağlantıyı paylaş');
  }, 1800);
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
  if (coverImg) {
    coverImg.hidden = true;
    coverImg.removeAttribute('src');
  }
  $('ownerSocialCover')?.classList.remove('has-ambient');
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
