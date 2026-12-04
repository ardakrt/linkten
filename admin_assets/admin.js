/* Protected Admin Console controller for Linkten. */
(() => {
  const $ = (id) => document.getElementById(id);
  const t = (k, d, p) => (window.__t ? window.__t(k, d, p) : (p ? d.replace(/\{([a-zA-Z0-9_]+)\}/g, (m, key) => (p[key] ?? m)) : d));
  const getLocale = () => window.LinktenI18n?.getLocale?.() || 'tr-TR';

  const state = {
    tab: 'overview',
    overview: null,
    members: [],
    jobs: [],
    shares: [],
    lastSyncAt: null,
    autoRefresh: true,
    dailyMetric: 'jobs',
    platformSort: { col: 'jobs', dir: -1 },
    memberFilter: 'all',
    memberSort: 'default',
    jobStatusFilter: 'all',
    auditFilter: 'all',
    confirmingDeleteId: null,
    pwMember: null,
    banMember: null,
    activeDetailMemberId: null,
  };

  function showNotice(text, type = '') {
    const el = $('adminNotice');
    if (!el) return;
    el.textContent = text || '';
    el.dataset.state = type;
    el.hidden = !text;
  }

  function formatDate(ts) {
    if (!ts) return '—';
    return new Date(Number(ts) * 1000).toLocaleString(getLocale(), { dateStyle: 'short', timeStyle: 'short' });
  }

  function formatDur(sec) {
    if (sec === null || sec === undefined) return t('admin.js_none_yet', 'Henüz yok');
    const s = Math.round(Number(sec));
    if (s < 60) return t('admin.js_dur_sec', '{sec} sn', { sec: s });
    return t('admin.js_dur_min_sec', '{min} dk {sec} sn', { min: Math.floor(s / 60), sec: s % 60 });
  }

  function formatUptime(sec) {
    if (sec === null || sec === undefined) return '—';
    const total = Math.max(0, Math.floor(Number(sec)));
    const days = Math.floor(total / 86400);
    const hrs = Math.floor((total % 86400) / 3600);
    const mins = Math.floor((total % 3600) / 60);
    if (days > 0) return `${days}g ${hrs}s`;
    if (hrs > 0) return `${hrs}s ${mins}d`;
    return `${mins}d`;
  }

  function formatBytes(val) {
    return window.AkisCommon?.formatBytes(val, { fallback: '0 MB' }) || `${Math.round((Number(val) || 0) / 1048576)} MB`;
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      credentials: 'same-origin',
      headers: opts.body ? { 'Content-Type': 'application/json' } : {},
      ...opts,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    if (res.status === 404) {
      location.replace('./');
      throw new Error(t('admin.js_session_expired', 'Yönetici oturumu sona erdi.'));
    }
    const data = await window.AkisCommon.parseJsonSafe(res);
    if (!res.ok) throw new Error(data.error || t('admin.js_action_failed', 'İşlem tamamlanamadı.'));
    return data;
  }

  function switchTab(next, { focusTab = false } = {}) {
    state.tab = next;
    for (const btn of document.querySelectorAll('.admin-tab')) {
      const selected = btn.dataset.tab === next;
      btn.setAttribute('aria-selected', String(selected));
      btn.tabIndex = selected ? 0 : -1;
      if (selected && focusTab) btn.focus();
    }
    const panels = {
      overview: $('panelOverview'),
      members: $('panelMembers'),
      jobs: $('panelJobs'),
      audit: $('panelAudit'),
    };
    for (const [k, el] of Object.entries(panels)) {
      if (el) el.hidden = k !== next;
    }
    if (next !== 'overview') loadTabData(next).catch(() => {});
  }

  function makeBadge(text, cls = '') {
    const span = document.createElement('span');
    span.className = `admin-badge ${cls}`.trim();
    span.textContent = text;
    return span;
  }

  function makeActionBtn(label, cls, onClick) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `quiet admin-btn-sm ${cls}`.trim();
    btn.textContent = label;
    btn.addEventListener('click', onClick);
    return btn;
  }

  function renderMeterList(containerId, items, totalBase) {
    const el = $(containerId);
    if (!el) return;
    const denom = Math.max(1, Number(totalBase) || items.reduce((a, b) => a + (b.value || 0), 0));
    el.replaceChildren(...items.map((item) => {
      const row = document.createElement('div');
      row.className = 'admin-meter-row';
      const top = document.createElement('div');
      top.className = 'admin-meter-top';
      const lbl = document.createElement('span');
      lbl.textContent = item.label;
      const val = document.createElement('strong');
      const pct = Math.min(100, Math.round(((item.value || 0) / denom) * 100));
      val.textContent = `${Number(item.value || 0).toLocaleString(getLocale())} (%${pct})`;
      top.append(lbl, val);
      const track = document.createElement('div');
      track.className = 'admin-meter-track';
      const fill = document.createElement('div');
      fill.className = `admin-meter-fill ${item.cls || ''}`.trim();
      fill.style.width = `${item.value > 0 ? Math.max(4, pct) : 0}%`;
      track.append(fill);
      row.append(top, track);
      return row;
    }));
  }

  function renderDailyBars() {
    const d = state.overview;
    if (!d) return;
    const days = d.daily_14d || [];
    const metric = state.dailyMetric;
    const valOf = (day) => (metric === 'downloads' ? (day.downloads || 0) : metric === 'errors' ? (day.errors || 0) : (day.jobs || 0));
    const maxCount = Math.max(1, ...days.map(valOf));
    const metricName = metric === 'downloads'
      ? t('admin.daily_metric_downloads', 'İndirmeler')
      : metric === 'errors'
        ? t('admin.daily_metric_errors', 'Hatalar')
        : t('admin.daily_metric_jobs', 'İşlemler');
    $('dailyPeakBadge').textContent = `${metricName} · Zirve: ${maxCount}/gün`;
    if (days.length) $('dailyStartLabel').textContent = days[0].date.slice(5);
    const barsEl = $('adminDailyBars');
    let selectedCol = null;
    barsEl.replaceChildren(...days.map((day, idx) => {
      const val = valOf(day);
      const col = document.createElement('button');
      col.type = 'button';
      col.className = 'admin-day-col' + (idx === days.length - 1 ? ' is-today' : '') + (day.errors > 0 ? ' has-errors' : '');
      const bar = document.createElement('span');
      bar.className = 'admin-day-bar';
      bar.setAttribute('aria-hidden', 'true');
      const hPct = val > 0 ? Math.max(10, Math.round(Math.sqrt(val / maxCount) * 100)) : 4;
      bar.style.height = `${hPct}%`;
      const tip = `${day.date}: ${day.jobs || 0} işlem · ${day.downloads || 0} indirme · ${day.errors || 0} hata (${formatBytes(day.prepared_bytes || 0)})`;
      col.title = tip;
      col.setAttribute('aria-label', tip);
      const showDay = (pin = false) => {
        $('dailyHoverLabel').textContent = tip;
        if (pin) {
          if (selectedCol && selectedCol !== col) selectedCol.classList.remove('is-selected');
          selectedCol = col;
          col.classList.add('is-selected');
        }
      };
      col.addEventListener('pointerenter', () => showDay(false));
      col.addEventListener('focus', () => showDay(false));
      col.addEventListener('click', () => showDay(true));
      col.append(bar);
      return col;
    }));
  }

  function renderPlatformTable() {
    const d = state.overview;
    if (!d) return;
    const tbody = $('platformStatsBody');
    const plats = [...(d.platforms || [])].map((p) => {
      const finished = (p.completed || 0) + (p.errors || 0);
      return {
        ...p,
        errRateNum: finished ? (100 * (p.errors || 0)) / finished : -1,
        avgNum: p.average_seconds ?? -1,
      };
    });
    const { col, dir } = state.platformSort;
    plats.sort((a, b) => {
      if (col === 'platform') return dir * String(a.platform || '').localeCompare(String(b.platform || ''));
      const map = { jobs: 'jobs', completed: 'completed', downloads: 'downloads', errRate: 'errRateNum', avg: 'avgNum' };
      const k = map[col] || 'jobs';
      return dir * ((Number(a[k]) || 0) - (Number(b[k]) || 0));
    });

    for (const th of document.querySelectorAll('#panelOverview .admin-table th.is-sortable')) {
      const sorted = th.dataset.sort === col;
      th.classList.toggle('is-sorted', sorted);
      th.setAttribute('aria-sort', sorted ? (dir === 1 ? 'ascending' : 'descending') : 'none');
    }

    if (!plats.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 6;
      td.className = 'hint';
      td.textContent = t('admin.js_no_platform_stats', 'Henüz platform istatistiği yok.');
      tr.append(td);
      tbody.replaceChildren(tr);
      return;
    }
    tbody.replaceChildren(...plats.map((p) => {
      const tr = document.createElement('tr');
      const errRate = p.errRateNum >= 0 ? `${p.errRateNum.toFixed(1)}%` : '—';
      for (const val of [p.platform, p.jobs ?? 0, p.completed ?? 0, p.downloads ?? 0, errRate, formatDur(p.average_seconds)]) {
        const td = document.createElement('td');
        td.textContent = String(val ?? '—');
        tr.append(td);
      }
      return tr;
    }));
  }

  function renderOverview() {
    const d = state.overview;
    if (!d) return;
    const tr_t = d.totals || {};
    const c = d.counts || {};
    const h = d.health || {};
    const sys = d.system || {};
    const tools = sys.tools || {};
    const st = d.storage || {};
    const win = d.windows || {};
    const brk = d.breakdowns || {};
    const loc = getLocale();

    $('kpiDownloads').textContent = Number(tr_t.downloads || 0).toLocaleString(loc);
    $('kpiPrepared').textContent = t('admin.js_prepared', '{size} hazırlandı', { size: formatBytes(tr_t.prepared_bytes) });
    $('kpiTraffic').textContent = formatBytes(tr_t.traffic_bytes);
    $('kpiJobs').textContent = t('admin.js_total_jobs', '{count} toplam işlem', { count: Number(tr_t.jobs || 0).toLocaleString(loc) });
    $('kpiMembers').textContent = t('admin.js_members_count', '{count} üye', { count: c.total_members || 0 });
    $('kpiMembersSub').textContent = `${c.vip_members || tr_t.vip_members || 0} Linkten+ · ${c.pending_members || 0} onay · ${c.banned_members || 0} yasaklı`;

    const finishedTotal = Number(tr_t.completed || 0) + Number(tr_t.errors || 0);
    const successRate = finishedTotal ? `${((100 * Number(tr_t.completed || 0)) / finishedTotal).toFixed(1)}% başarı` : 'Henüz yok';
    $('kpiErrors').textContent = `${Number(tr_t.errors || 0).toLocaleString(loc)} hata`;
    $('kpiSharesSub').textContent = `${successRate} · ${h.active_shares || 0} aktif paylaşım`;

    const diskPct = h.disk_total ? Math.round((100 * h.disk_used) / h.disk_total) : 0;
    $('kpiSystem').textContent = sys.mem_used_pct !== null && sys.mem_used_pct !== undefined
      ? `RAM %${sys.mem_used_pct}`
      : `Disk %${diskPct}`;
    const loadTxt = sys.load_1m !== null && sys.load_1m !== undefined ? `Yük ${sys.load_1m}` : `${sys.cpu_count || 1} vCPU`;
    $('kpiSystemSub').textContent = `${loadTxt} · Disk %${diskPct} (${formatBytes(h.disk_free)} boş)`;

    $('kpiWorkers').textContent = tools.ytdlp ? `yt-dlp ${tools.ytdlp}` : (h.worker_alive ? 'Yerel İşçi Açık' : 'İşçi Kapalı');
    $('kpiWorkersSub').textContent = !h.remote_enabled
      ? `AWS kapalı · FFmpeg ${tools.ffmpeg ? 'OK' : 'Yok'}`
      : h.remote_ok
        ? `AWS Çevrimiçi (${h.remote_active || 0} aktif) · FFmpeg ${tools.ffmpeg ? 'OK' : 'Yok'}`
        : 'AWS Erişilemiyor';

    const fillWin = (key, mainId, subId) => {
      const w = win[key] || {};
      $(mainId).textContent = `${Number(w.downloads || 0).toLocaleString(loc)} indirme · ${formatBytes(w.traffic_bytes || 0)}`;
      $(subId).textContent = `${w.jobs || 0} işlem · ${w.errors || 0} hata · ${w.new_members || 0} yeni üye`;
    };
    fillWin('24h', 'win24hMain', 'win24hSub');
    fillWin('7d', 'win7dMain', 'win7dSub');
    fillWin('30d', 'win30dMain', 'win30dSub');

    const healthOk = h.worker_alive && h.status === 'ok' && (!h.remote_enabled || h.remote_ok);
    const badge = $('healthBadge');
    badge.textContent = healthOk ? t('admin.js_health_running', 'Çalışıyor') : t('admin.js_health_check', 'Kontrol Gerekli');
    badge.dataset.state = healthOk ? 'active' : 'error';

    $('healthOracleDisk').textContent = t('admin.js_disk_usage', '%{pct} dolu · {free} boş', { pct: diskPct, free: formatBytes(h.disk_free) });
    $('healthCpuRam').textContent = [
      sys.load_1m !== null && sys.load_1m !== undefined ? `Load ${sys.load_1m}/${sys.load_5m}` : `${sys.cpu_count || 1} CPU`,
      sys.mem_total ? `RAM ${formatBytes(sys.mem_total - sys.mem_available)}/${formatBytes(sys.mem_total)}` : null,
      sys.uptime_seconds ? `Uptime ${formatUptime(sys.uptime_seconds)}` : null,
    ].filter(Boolean).join(' · ') || '—';
    $('healthTools').textContent = `${tools.ytdlp || '?'} · FFmpeg ${tools.ffmpeg ? 'OK' : 'Yok'} · Deno ${tools.deno ? 'OK' : 'Yok'} · Py ${tools.python || '?'}`;
    $('healthOracleQueue').textContent = t('admin.js_queue_state', '{state} · Kuyruk {queue}/{cap}', {
      state: h.worker_alive ? t('admin.js_worker_up', 'Açık') : t('admin.js_worker_down', 'Kapalı'),
      queue: h.queue,
      cap: h.capacity,
    });
    $('healthAwsStatus').textContent = !h.remote_enabled
      ? t('admin.js_remote_disabled', 'Devre dışı (Yerel)')
      : h.remote_ok
        ? t('admin.js_remote_online', 'Çevrimiçi · {active} aktif, {queue} sırada', { active: h.remote_active || 0, queue: h.remote_queue || 0 })
        : t('admin.js_remote_unreachable', 'Erişilemiyor');
    $('healthMemoryJobs').textContent = t('admin.js_mem_jobs', '{total} kayıt ({active} aktif, {ready} hazır)', { total: h.jobs_in_memory || 0, active: h.active || 0, ready: h.ready || 0 });
    $('healthStorage').textContent = `${st.job_dirs || 0} klasör (${formatBytes(st.job_bytes || 0)}) · ${st.expired_dirs || 0} temizlenebilir`;
    $('healthSessions').textContent = `${c.active_sessions || 0} oturum · ${c.trusted_ip_count || 0} güvenilir IP`;
    $('healthSecurity').textContent = `${c.two_factor_members || 0} 2FA · ${c.oauth_members || 0} Google · ${c.active_rate_limits || 0} limit`;
    $('healthSpotifyCache').textContent = `${h.spotify_cache_count || 0} şarkı · OCI ${st.oci_enabled ? 'Aktif' : 'Kapalı'}`;

    const totalMembers = Math.max(1, c.total_members || 0);
    const plans = brk.plans || {};
    renderMeterList('breakdownPlans', [
      { label: 'Linkten Free', value: plans.free || 0 },
      { label: 'Linkten+ (Self)', value: plans.plus_self || 0, cls: 'is-plus' },
      { label: 'Linkten+ (Yönetici)', value: plans.plus_admin || 0, cls: 'is-plus' },
      { label: 'İptal Bekleyen', value: plans.plus_canceling || 0, cls: 'is-warn' },
    ], totalMembers);

    const modes = brk.modes || {};
    renderMeterList('breakdownModes', [
      { label: 'Video (MP4)', value: modes.video || 0 },
      { label: 'Ses (MP3 / FLAC)', value: modes.audio || 0, cls: 'is-plus' },
      { label: 'Fotoğraf', value: modes.photo || 0, cls: 'is-ok' },
    ]);

    renderMeterList('breakdownSecurity', [
      { label: 'E-posta Doğrulanmış', value: c.verified_emails || 0, cls: 'is-ok' },
      { label: 'Google OAuth Bağlı', value: c.oauth_members || 0 },
      { label: '2FA (TOTP) Aktif', value: c.two_factor_members || 0, cls: 'is-plus' },
      { label: 'iOS Kestirme Bağlı', value: c.shortcut_members || 0 },
    ], totalMembers);

    if ($('purgeJobsDesc')) {
      $('purgeJobsDesc').textContent = `Oracle diskindeki süresi dolmuş geçici medya klasörlerini siler (${st.expired_dirs || 0} klasör · ${formatBytes(st.expired_bytes || 0)}).`;
    }
    if ($('purgeAuthDesc')) {
      $('purgeAuthDesc').textContent = `Süresi dolmuş tek kullanımlık e-posta kodlarını ve eski hız limiti kayıtlarını temizler (${c.expired_auth_artifacts || 0} eski kayıt).`;
    }

    $('tabBadgeMembers').textContent = c.pending_members ? String(c.pending_members) : '';
    $('tabBadgeJobs').textContent = (h.active || 0) + (h.queue || 0) > 0 ? String((h.active || 0) + (h.queue || 0)) : '';

    renderDailyBars();
    renderPlatformTable();
    renderRecentDownloads(d.recent_downloads || []);
    renderErrorsList(d.recent_errors || []);
    renderAuditList(d.recent_audit || []);
  }

  async function runMemberAction(member, action, extra = {}) {
    try {
      const res = await api('api/admin/members/action', {
        method: 'POST',
        body: { id: member.id, action, ...extra },
      });
      state.confirmingDeleteId = null;
      const messages = {
        approve: t('admin.js_act_approve', '{email} onaylandı.', { email: member.email }),
        grant: t('admin.js_act_grant', '{email} erişimi açıldı.', { email: member.email }),
        revoke: t('admin.js_act_revoke', '{email} erişimi kapatıldı.', { email: member.email }),
        grant_vip: t('admin.js_act_grant_vip', '{email} hesabına Linkten+ tanımlandı.', { email: member.email }),
        revoke_vip: t('admin.js_act_revoke_vip', '{email} Linkten+ kaldırıldı.', { email: member.email }),
        ban: res.email_sent
          ? t('admin.js_act_ban_emailed', '{email} yasaklandı ve bildirim e-postası gönderildi.', { email: member.email })
          : t('admin.js_act_ban_no_email', '{email} yasaklandı (ancak bildirim e-postası gönderilemedi).', { email: member.email }),
        unban: res.email_sent
          ? t('admin.js_act_unban_emailed', '{email} yasağı kaldırıldı ve bilgilendirme e-postası gönderildi.', { email: member.email })
          : t('admin.js_act_unban', '{email} yasağı kaldırıldı.', { email: member.email }),
        revoke_sessions: t('admin.js_act_revoke_sessions', '{count} oturum kapatıldı.', { count: res.closed || 0 }),
        reset_password: t('admin.js_act_reset_pw', '{email} şifresi sıfırlandı.', { email: member.email }),
        delete: t('admin.js_act_delete', '{email} hesabı kalıcı olarak silindi.', { email: member.email }),
      };
      showNotice(messages[action] || t('admin.js_act_done', 'İşlem tamamlandı.'), 'ok');
      window.AkisCommon?.toast?.(t('admin.js_member_updated', 'Üyelik güncellendi'), messages[action] || '');
      await loadAll();
      if (state.activeDetailMemberId === member.id && $('memberDetailDialog')?.open) {
        if (action === 'delete') $('memberDetailDialog').close();
        else await openMemberDetail(member.id);
      }
    } catch (err) {
      showNotice(err.message, 'error');
      throw err;
    }
  }

  function renderMembers() {
    const query = ($('memberSearchInput')?.value || '').trim().toLowerCase();
    const filtered = state.members.filter((m) => {
      const hay = `${m.email || ''} ${m.display_name || ''} ${m.username || ''} ${m.id || ''} ${m.created_ip || ''}`.toLowerCase();
      if (!hay.includes(query)) return false;
      if (state.memberFilter === 'pending') return !m.approved;
      if (state.memberFilter === 'vip') return Boolean(m.is_vip);
      if (state.memberFilter === 'admin') return Boolean(m.is_admin);
      if (state.memberFilter === '2fa') return Boolean(m.two_factor_enabled);
      if (state.memberFilter === 'oauth') return Boolean(m.oauth_google);
      if (state.memberFilter === 'banned') return Boolean(m.is_banned);
      if (state.memberFilter === 'blocked') return Boolean(m.approved && !m.video_access && !m.is_banned);
      return true;
    });

    if (state.memberSort === 'traffic') filtered.sort((a, b) => (b.traffic_bytes || 0) - (a.traffic_bytes || 0));
    else if (state.memberSort === 'downloads') filtered.sort((a, b) => (b.downloads || 0) - (a.downloads || 0));
    else if (state.memberSort === 'errors') filtered.sort((a, b) => (b.errors || 0) - (a.errors || 0));
    else if (state.memberSort === 'last_login') filtered.sort((a, b) => (b.last_login || 0) - (a.last_login || 0));
    else if (state.memberSort === 'newest') filtered.sort((a, b) => (b.created || 0) - (a.created || 0));

    $('memberListSummary').textContent = t('admin.js_members_shown', '{shown} / {total} üye gösteriliyor.', { shown: filtered.length, total: state.members.length });
    const container = $('memberListContainer');
    if (!filtered.length) {
      const p = document.createElement('p');
      p.className = 'hint';
      p.textContent = t('admin.js_members_empty', 'Filtreye uygun üye bulunamadı.');
      container.replaceChildren(p);
      return;
    }

    container.replaceChildren(...filtered.map((m) => {
      const row = document.createElement('article');
      row.className = 'admin-row-card';
      const main = document.createElement('div');
      main.className = 'admin-row-main';
      const title = document.createElement('div');
      title.className = 'admin-row-title';
      const nameEl = document.createElement('strong');
      nameEl.textContent = m.display_name ? `${m.display_name} (${m.email})` : m.email;
      title.append(nameEl);
      if (m.username) title.append(makeBadge('@' + m.username));
      if (m.is_admin) title.append(makeBadge('Admin', 'is-admin'));
      if (m.is_vip) title.append(makeBadge('Linkten+', 'is-plus'));
      if (m.two_factor_enabled) title.append(makeBadge('2FA', 'is-info'));
      if (m.oauth_google) title.append(makeBadge('Google', 'is-info'));
      if (m.shortcut_linked) title.append(makeBadge('Kestirme'));
      const exp = Number(m.ban_expires || 0);
      if (m.is_banned) title.append(makeBadge(exp > 0 ? t('admin.js_badge_temp_ban', 'Süreli Yasaklı · {date}', { date: formatDate(exp) }) : t('admin.js_badge_perm_ban', 'Kalıcı Yasaklı'), 'is-banned'));
      else if (!m.approved) title.append(makeBadge(t('admin.js_badge_pending', 'Onay Bekliyor'), 'is-pending'));
      else if (!m.video_access) title.append(makeBadge(t('admin.js_badge_blocked', 'Erişim Kapalı'), 'is-blocked'));

      const meta = document.createElement('div');
      meta.className = 'admin-row-meta';
      const banCopy = m.is_banned
        ? (exp > 0
            ? t('admin.js_meta_ban_until', ' · Yasak Bitiş: {date}', { date: formatDate(exp) })
            : t('admin.js_meta_ban_perm', ' · Yasak (Kalıcı)'))
          + (m.ban_reason ? t('admin.js_meta_ban_reason', ' · Sebep: {reason}', { reason: m.ban_reason }) : '')
        : '';
      meta.textContent = `${m.sessions || 0} oturum · ${m.downloads || 0} indirme (${m.history_count || 0} arşiv) · ${formatBytes(m.traffic_bytes)} · ${m.errors || 0} hata · Kayıt: ${formatDate(m.created)} · Son giriş: ${formatDate(m.last_login)}${m.created_ip ? ' · IP: ' + m.created_ip : ''}${banCopy}`;
      main.append(title, meta);

      const actions = document.createElement('div');
      actions.className = 'admin-row-actions';
      if (state.confirmingDeleteId === m.id) {
        actions.append(
          makeActionBtn(t('admin.js_btn_confirm_delete', 'Evet, Kalıcı Sil'), 'admin-btn-danger', () => runMemberAction(m, 'delete').catch(() => {})),
          makeActionBtn(t('admin.js_btn_cancel', 'Vazgeç'), '', () => { state.confirmingDeleteId = null; renderMembers(); }),
        );
      } else {
        actions.append(makeActionBtn(t('admin.btn_inspect', 'İncele'), '', () => openMemberDetail(m.id)));
        if (m.is_banned) {
          actions.append(makeActionBtn(t('admin.js_btn_unban', 'Yasağı Kaldır'), '', () => runMemberAction(m, 'unban').catch(() => {})));
        } else if (!m.approved) {
          actions.append(makeActionBtn(t('admin.js_btn_approve', 'Onayla'), '', () => runMemberAction(m, 'approve').catch(() => {})));
          actions.append(makeActionBtn(t('admin.js_btn_ban', 'Yasakla'), 'admin-btn-danger', () => openBanDialog(m)));
        } else {
          actions.append(makeActionBtn(m.video_access ? t('admin.js_btn_revoke_access', 'Erişimi Kapat') : t('admin.js_btn_grant_access', 'Erişimi Aç'), '', () => runMemberAction(m, m.video_access ? 'revoke' : 'grant').catch(() => {})));
          actions.append(makeActionBtn(m.is_vip ? t('admin.js_btn_revoke_vip', 'Linkten+ Al') : t('admin.js_btn_grant_vip', 'Linkten+ Ver'), '', () => runMemberAction(m, m.is_vip ? 'revoke_vip' : 'grant_vip').catch(() => {})));
          actions.append(makeActionBtn(t('admin.js_btn_ban', 'Yasakla'), 'admin-btn-danger', () => openBanDialog(m)));
        }
        actions.append(makeActionBtn(t('admin.js_btn_revoke_sessions', 'Oturumları Kapat'), '', () => runMemberAction(m, 'revoke_sessions').catch(() => {})));
        actions.append(makeActionBtn(t('admin.js_btn_reset_pw', 'Şifre Sıfırla'), '', () => openPwResetDialog(m)));
        actions.append(makeActionBtn(t('admin.js_btn_delete', 'Sil'), 'admin-btn-danger', () => { state.confirmingDeleteId = m.id; renderMembers(); }));
      }
      row.append(main, actions);
      return row;
    }));
  }

  function makeKV(label, value) {
    const div = document.createElement('div');
    div.className = 'admin-detail-kv';
    const sp = document.createElement('span');
    sp.textContent = label;
    const st = document.createElement('strong');
    st.textContent = value ?? '—';
    div.append(sp, st);
    return div;
  }

  async function runMemberSecurity(memberId, body, okMsg) {
    try {
      await api(`api/admin/members/${encodeURIComponent(memberId)}/security`, { method: 'POST', body });
      showNotice(okMsg, 'ok');
      await Promise.all([loadAll(false), openMemberDetail(memberId)]);
    } catch (err) {
      showNotice(err.message, 'error');
    }
  }

  async function openMemberDetail(memberId) {
    state.activeDetailMemberId = memberId;
    const dlg = $('memberDetailDialog');
    const body = $('memberDetailBody');
    $('memberDetailTitle').textContent = 'Yükleniyor…';
    $('memberDetailSub').textContent = memberId;
    $('memberDetailBadges').replaceChildren();
    body.replaceChildren();
    if (!dlg.open) dlg.showModal();
    try {
      const data = await api(`api/admin/members/${encodeURIComponent(memberId)}`);
      const m = data.member;
      const u = data.usage || {};
      $('memberDetailTitle').textContent = m.display_name ? `${m.display_name} (${m.email})` : m.email;
      $('memberDetailSub').textContent = `ID: ${m.id} · Kayıt: ${formatDate(m.created)} · Son giriş: ${formatDate(m.last_login)}`;

      const badges = [];
      if (m.username) badges.push(makeBadge('@' + m.username));
      if (m.is_admin) badges.push(makeBadge('Admin', 'is-admin'));
      if (m.is_vip) badges.push(makeBadge(`Linkten+ (${m.subscription_provider})`, 'is-plus'));
      if (m.two_factor_enabled) badges.push(makeBadge('2FA Aktif', 'is-info'));
      if (data.oauth_providers?.length) badges.push(makeBadge(`OAuth: ${data.oauth_providers.join(', ')}`, 'is-info'));
      if (m.email_verified) badges.push(makeBadge('Doğrulanmış E-posta'));
      if (m.is_banned) badges.push(makeBadge(m.ban_expires > 0 ? `Süreli Yasak · ${formatDate(m.ban_expires)}` : 'Kalıcı Yasak', 'is-banned'));
      $('memberDetailBadges').replaceChildren(...badges);

      const sections = [];

      const summarySec = document.createElement('section');
      summarySec.className = 'admin-detail-section';
      const summaryH = document.createElement('h3');
      summaryH.textContent = 'Profil & Kullanım Özeti';
      const grid = document.createElement('div');
      grid.className = 'admin-detail-grid';
      grid.append(
        makeKV('Plan / Abonelik', `${m.subscription_plan} (${m.subscription_status})`),
        makeKV('Trafik & İndirme', `${formatBytes(u.traffic_bytes)} · ${u.downloads || 0} indirme (${u.jobs_total || 0} işlem)`),
        makeKV('Anlık Disk / Hazırlanan', `${formatBytes(u.disk_used_bytes || 0)} aktif · ${formatBytes(u.prepared_bytes || 0)} toplam`),
        makeKV('Kayıt IP / Kestirme Modu', `${m.created_ip || '—'} · ${m.shortcut_mode || 'ask'}`),
      );
      if (m.bio) grid.append(makeKV('Hakkımda / Bio', m.bio));
      if (m.is_banned && m.ban_reason) grid.append(makeKV('Yasaklama Sebebi', m.ban_reason));
      summarySec.append(summaryH, grid);
      sections.push(summarySec);

      const sessSec = document.createElement('section');
      sessSec.className = 'admin-detail-section';
      const sessHead = document.createElement('div');
      sessHead.className = 'admin-card-head';
      const sessH = document.createElement('h3');
      sessH.textContent = `Aktif Tarayıcı Oturumları (${(data.sessions || []).length})`;
      sessHead.append(sessH);
      if (data.shortcut?.linked) {
        sessHead.append(makeActionBtn('iOS Kestirme Anahtarını Sıfırla', 'admin-btn-danger', () => runMemberSecurity(m.id, { action: 'revoke_shortcut' }, 'Kestirme anahtarı sıfırlandı.')));
      }
      sessSec.append(sessHead);
      if (!(data.sessions || []).length) {
        const p = document.createElement('p');
        p.className = 'hint';
        p.textContent = 'Aktif oturum yok.';
        sessSec.append(p);
      } else {
        for (const s of data.sessions) {
          const card = document.createElement('div');
          card.className = 'admin-row-card';
          const rm = document.createElement('div');
          rm.className = 'admin-row-main';
          const rt = document.createElement('div');
          rt.className = 'admin-row-title';
          const stStrong = document.createElement('strong');
          stStrong.textContent = `${s.client_type || 'web'} · ${s.ip || 'IP yok'}`;
          rt.append(stStrong, makeBadge(s.remember ? 'Kalıcı' : '12s'));
          const rmeta = document.createElement('div');
          rmeta.className = 'admin-row-meta';
          rmeta.textContent = `${s.device || 'Bilinmeyen cihaz'} · Son görülme: ${formatDate(s.last_seen)}`;
          rm.append(rt, rmeta);
          const ra = document.createElement('div');
          ra.className = 'admin-row-actions';
          ra.append(makeActionBtn('Oturumu Kapat', 'admin-btn-danger', () => runMemberSecurity(m.id, { action: 'revoke_session', session_id: s.session_id }, 'Seçili oturum kapatıldı.')));
          card.append(rm, ra);
          sessSec.append(card);
        }
      }
      sections.push(sessSec);

      const ipSec = document.createElement('section');
      ipSec.className = 'admin-detail-section';
      const ipH = document.createElement('h3');
      ipH.textContent = `Güvenilir IP Adresleri (${(data.trusted_ips || []).length})`;
      ipSec.append(ipH);
      if (!(data.trusted_ips || []).length) {
        const p = document.createElement('p');
        p.className = 'hint';
        p.textContent = 'Kayıtlı güvenilir IP yok.';
        ipSec.append(p);
      } else {
        for (const tip of data.trusted_ips) {
          const card = document.createElement('div');
          card.className = 'admin-row-card';
          const rm = document.createElement('div');
          rm.className = 'admin-row-main';
          const stStrong = document.createElement('strong');
          stStrong.textContent = tip.ip;
          const rmeta = document.createElement('div');
          rmeta.className = 'admin-row-meta';
          rmeta.textContent = `İlk: ${formatDate(tip.first_seen)} · Son: ${formatDate(tip.last_seen)}`;
          rm.append(stStrong, rmeta);
          const ra = document.createElement('div');
          ra.className = 'admin-row-actions';
          ra.append(makeActionBtn('Güveni Kaldır', 'admin-btn-danger', () => runMemberSecurity(m.id, { action: 'untrust_ip', ip: tip.ip }, `${tip.ip} güvenilir listeden kaldırıldı.`)));
          card.append(rm, ra);
          ipSec.append(card);
        }
      }
      sections.push(ipSec);

      const dlSec = document.createElement('section');
      dlSec.className = 'admin-detail-section';
      const dlH = document.createElement('h3');
      dlH.textContent = `Son İndirmeler (${(data.recent_downloads || []).length})`;
      dlSec.append(dlH);
      if (!(data.recent_downloads || []).length) {
        const p = document.createElement('p');
        p.className = 'hint';
        p.textContent = 'Kayıtlı indirme geçmişi yok.';
        dlSec.append(p);
      } else {
        for (const dl of data.recent_downloads.slice(0, 12)) {
          const card = document.createElement('div');
          card.className = 'admin-row-card';
          const rm = document.createElement('div');
          rm.className = 'admin-row-main';
          const rt = document.createElement('div');
          rt.className = 'admin-row-title';
          const stStrong = document.createElement('strong');
          stStrong.textContent = dl.title || 'Medya';
          rt.append(stStrong, makeBadge(dl.platform || '-'), makeBadge(dl.quality || dl.mode || 'video'));
          const rmeta = document.createElement('div');
          rmeta.className = 'admin-row-meta';
          rmeta.textContent = `${formatBytes(dl.size)} · ${formatDate(dl.downloaded)}`;
          rm.append(rt, rmeta);
          card.append(rm);
          dlSec.append(card);
        }
      }
      sections.push(dlSec);

      const audSec = document.createElement('section');
      audSec.className = 'admin-detail-section';
      const audH = document.createElement('h3');
      audH.textContent = 'Denetim & Abonelik Olayları';
      audSec.append(audH);
      const events = [
        ...(data.recent_audit || []).map((a) => ({ label: a.action, meta: a.detail || '', ts: a.created, badge: 'Denetim' })),
        ...(data.subscription_events || []).map((s) => ({ label: `${s.event_type} (${s.from_plan || '-'} → ${s.to_plan || '-'})`, meta: s.note || s.provider || '', ts: s.created, badge: 'Plan' })),
      ].sort((a, b) => (b.ts || 0) - (a.ts || 0)).slice(0, 20);
      if (!events.length) {
        const p = document.createElement('p');
        p.className = 'hint';
        p.textContent = 'Kayıt bulunamadı.';
        audSec.append(p);
      } else {
        for (const ev of events) {
          const card = document.createElement('div');
          card.className = 'admin-row-card';
          const rm = document.createElement('div');
          rm.className = 'admin-row-main';
          const rt = document.createElement('div');
          rt.className = 'admin-row-title';
          const stStrong = document.createElement('strong');
          stStrong.textContent = ev.label;
          rt.append(stStrong, makeBadge(ev.badge), makeBadge(formatDate(ev.ts)));
          rm.append(rt);
          if (ev.meta) {
            const rmeta = document.createElement('div');
            rmeta.className = 'admin-row-meta';
            rmeta.textContent = ev.meta;
            rm.append(rmeta);
          }
          card.append(rm);
          audSec.append(card);
        }
      }
      sections.push(audSec);

      body.replaceChildren(...sections);
    } catch (err) {
      const p = document.createElement('p');
      p.className = 'admin-dialog-err';
      p.textContent = err.message;
      body.replaceChildren(p);
    }
  }

  function openJobDetail(j) {
    const dlg = $('jobDetailDialog');
    $('jobDetailTitle').textContent = j.title || '(Başlık yok)';
    $('jobDetailSub').textContent = `İşlem ID: ${j.id} · Sahip: ${j.owner}`;
    const body = $('jobDetailBody');
    const grid = document.createElement('div');
    grid.className = 'admin-detail-grid';
    const tm = j.timings || {};
    const opts = j.options || {};
    const optsStr = Object.entries(opts).map(([k, v]) => `${k}=${v}`).join(', ') || 'Varsayılan';
    grid.append(
      makeKV('Durum / Faz', `${j.status || '-'} (${j.phase || '-'}) · %${Math.round(j.progress || 0)}`),
      makeKV('İşçi / Platform', `${String(j.worker || 'oracle').toUpperCase()} · ${j.platform || '-'}`),
      makeKV('Tür / Kalite / Boyut', `${j.media_type || j.mode || 'video'} · ${j.quality || '-'} · ${formatBytes(j.size)}`),
      makeKV('Süreler', `İnceleme: ${formatDur(tm.inspect)} · İndirme: ${formatDur(tm.download)} · Toplam: ${formatDur(tm.total)}`),
      makeKV('Oluşturma / Güncelleme', `${formatDate(j.created)} / ${formatDate(j.updated)}`),
      makeKV('Seçenekler', optsStr),
    );
    const items = [grid];
    if (j.url) items.push(makeKV('Kaynak URL', j.url));
    if (j.error) items.push(makeKV('Hata Mesajı', j.error));
    body.replaceChildren(...items);
    dlg.showModal();
  }

  function renderJobs() {
    const q = ($('jobSearchInput')?.value || '').trim().toLowerCase();
    const stFilter = state.jobStatusFilter;
    const filtered = state.jobs.filter((j) => {
      const hay = `${j.title || ''} ${j.owner || ''} ${j.platform || ''} ${j.error || ''} ${j.id || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
      if (stFilter === 'active') return ['queued', 'inspecting', 'downloading', 'cancelling'].includes(j.status);
      if (stFilter !== 'all') return j.status === stFilter;
      return true;
    });
    $('liveJobsCount').textContent = `${filtered.length} / ${state.jobs.length} kayıt`;
    const box = $('liveJobsList');
    if (!filtered.length) {
      const p = document.createElement('p');
      p.className = 'hint';
      p.textContent = t('admin.js_no_live_jobs', 'Bellekte aktif veya yakın tarihli işlem yok.');
      box.replaceChildren(p);
      return;
    }
    box.replaceChildren(...filtered.map((j) => {
      const card = document.createElement('div');
      card.className = 'admin-row-card';
      const main = document.createElement('div');
      main.className = 'admin-row-main';
      const title = document.createElement('div');
      title.className = 'admin-row-title';
      const strong = document.createElement('strong');
      strong.textContent = j.title || t('admin.js_waiting_title', '(Başlık bekleniyor)');
      title.append(
        strong,
        makeBadge(j.platform || '-'),
        makeBadge(String(j.worker || 'oracle').toUpperCase(), j.worker === 'aws' ? 'is-info' : ''),
        makeBadge(j.status || '-', j.status === 'error' ? 'is-banned' : ''),
      );
      const meta = document.createElement('div');
      meta.className = 'admin-row-meta';
      const pct = ['downloading', 'inspecting'].includes(j.status) ? ` · %${Math.round(j.progress || 0)}` : '';
      const err = j.error ? t('admin.js_error_suffix', ' · Hata: {err}', { err: j.error }) : '';
      meta.textContent = `${j.owner} · ${j.mode === 'audio' ? t('admin.js_mode_audio', 'Ses') : 'Video'}${j.quality ? ' ' + j.quality : ''}${pct} · ${formatBytes(j.size)} · ${formatDate(j.updated)}${err}`;
      main.append(title, meta);
      card.append(main);
      const act = document.createElement('div');
      act.className = 'admin-row-actions';
      act.append(makeActionBtn('Detay', '', () => openJobDetail(j)));
      if (['queued', 'inspecting', 'downloading', 'ready'].includes(j.status)) {
        act.append(makeActionBtn(t('admin.js_btn_cancel_job', 'İptal Et'), 'admin-btn-danger', async () => {
          try {
            await api(`api/admin/jobs/${encodeURIComponent(j.id)}/cancel`, { method: 'POST', body: {} });
            showNotice(t('admin.js_job_cancel_sent', 'İşlem iptal isteği gönderildi ({id}).', { id: j.id.slice(0, 8) }), 'ok');
            await loadAll();
          } catch (e) { showNotice(e.message, 'error'); }
        }));
      }
      card.append(act);
      return card;
    }));
  }

  function renderShares() {
    $('activeSharesCount').textContent = t('admin.js_active_links_count', '{count} aktif link', { count: state.shares.length });
    const box = $('activeSharesList');
    if (!state.shares.length) {
      const p = document.createElement('p');
      p.className = 'hint';
      p.textContent = t('admin.js_no_active_shares', 'Şu anda aktif 24 saatlik paylaşım bağlantısı yok.');
      box.replaceChildren(p);
      return;
    }
    box.replaceChildren(...state.shares.map((s) => {
      const card = document.createElement('div');
      card.className = 'admin-row-card';
      const main = document.createElement('div');
      main.className = 'admin-row-main';
      const title = document.createElement('div');
      title.className = 'admin-row-title';
      const strong = document.createElement('strong');
      strong.textContent = s.title || t('admin.js_shared_file', 'Paylaşılan dosya');
      title.append(strong, makeBadge(`${s.platform || t('admin.js_media', 'Medya')} · ${String(s.ext || 'mp4').toUpperCase()}`));
      const meta = document.createElement('div');
      meta.className = 'admin-row-meta';
      meta.textContent = t('admin.js_share_meta', '{owner} · {size} · Bitiş: {exp}', { owner: s.owner_label || '-', size: formatBytes(s.size), exp: formatDate(s.expires_at) });
      main.append(title, meta);
      const act = document.createElement('div');
      act.className = 'admin-row-actions';
      const openLink = document.createElement('a');
      openLink.className = 'quiet admin-btn-sm';
      openLink.href = `s/${encodeURIComponent(s.token)}`;
      openLink.target = '_blank';
      openLink.rel = 'noopener';
      openLink.textContent = t('admin.js_btn_open', 'Aç');
      act.append(openLink, makeActionBtn(t('admin.js_btn_cancel_job', 'İptal Et'), 'admin-btn-danger', async () => {
        try {
          await api(`api/admin/shares/${encodeURIComponent(s.token)}`, { method: 'DELETE' });
          showNotice(t('admin.js_share_revoked', 'Paylaşım bağlantısı iptal edildi.'), 'ok');
          await loadAll();
        } catch (e) { showNotice(e.message, 'error'); }
      }));
      card.append(main, act);
      return card;
    }));
  }

  function renderRecentDownloads(rows) {
    const box = $('recentDownloadsList');
    if (!box) return;
    if (!rows.length) {
      const p = document.createElement('p');
      p.className = 'hint';
      p.textContent = 'Henüz kayıtlı tamamlanan indirme yok.';
      box.replaceChildren(p);
      return;
    }
    box.replaceChildren(...rows.map((r) => {
      const card = document.createElement('div');
      card.className = 'admin-row-card';
      const main = document.createElement('div');
      main.className = 'admin-row-main';
      const title = document.createElement('div');
      title.className = 'admin-row-title';
      const strong = document.createElement('strong');
      strong.textContent = r.title || 'Medya';
      title.append(strong, makeBadge(r.platform || '-'), makeBadge(r.quality || r.mode || 'video'));
      const meta = document.createElement('div');
      meta.className = 'admin-row-meta';
      meta.textContent = `${r.email || '(silinmiş)'} · ${formatBytes(r.size)} · ${formatDate(r.downloaded)}`;
      main.append(title, meta);
      card.append(main);
      if (r.member_id) {
        const act = document.createElement('div');
        act.className = 'admin-row-actions';
        act.append(makeActionBtn('Üye', '', () => openMemberDetail(r.member_id)));
        card.append(act);
      }
      return card;
    }));
  }

  function renderErrorsList(errors) {
    const box = $('recentErrorsList');
    if (!errors.length) {
      const p = document.createElement('p');
      p.className = 'hint';
      p.textContent = t('admin.js_no_recent_errors', 'Kayıtlı son hata yok.');
      box.replaceChildren(p);
      return;
    }
    box.replaceChildren(...errors.map((e) => {
      const card = document.createElement('div');
      card.className = 'admin-row-card';
      const main = document.createElement('div');
      main.className = 'admin-row-main';
      const title = document.createElement('div');
      title.className = 'admin-row-title';
      const strong = document.createElement('strong');
      strong.textContent = `${e.platform || '-'} · ${e.email || t('admin.js_member_deleted', '(Üye silinmiş)')}`;
      title.append(strong, makeBadge(formatDate(e.created)));
      const meta = document.createElement('div');
      meta.className = 'admin-row-meta';
      meta.textContent = e.error || t('admin.js_unknown_error', 'Bilinmeyen hata');
      main.append(title, meta);
      card.append(main);
      if (e.member_id) {
        const act = document.createElement('div');
        act.className = 'admin-row-actions';
        act.append(makeActionBtn('Üye', '', () => openMemberDetail(e.member_id)));
        card.append(act);
      }
      return card;
    }));
  }

  function renderAuditList(rows) {
    const box = $('auditLogList');
    const q = ($('auditSearchInput')?.value || '').trim().toLowerCase();
    const af = state.auditFilter;
    const filtered = (rows || []).filter((r) => {
      const act = String(r.action || '').toLowerCase();
      const hay = `${act} ${r.email || ''} ${r.detail || ''} ${r.member_id || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
      if (af === 'admin') return act.startsWith('admin-') || act.includes('grant') || act.includes('revoke') || act.includes('ban') || act.includes('approve');
      if (af === 'security') return act.includes('2fa') || act.includes('totp') || act.includes('security') || act.includes('password') || act.includes('session') || act.includes('ip');
      if (af === 'subscription') return act.includes('subscription') || act.includes('vip') || act.includes('plus');
      if (af === 'oauth') return act.includes('oauth') || act.includes('create') || act.includes('register');
      return true;
    });
    if ($('tabBadgeAudit')) $('tabBadgeAudit').textContent = rows?.length ? String(rows.length) : '';
    if (!filtered.length) {
      const p = document.createElement('p');
      p.className = 'hint';
      p.textContent = t('admin.js_no_audit', 'Henüz denetim kaydı yok.');
      box.replaceChildren(p);
      return;
    }
    box.replaceChildren(...filtered.map((r) => {
      const card = document.createElement('div');
      card.className = 'admin-row-card';
      const main = document.createElement('div');
      main.className = 'admin-row-main';
      const title = document.createElement('div');
      title.className = 'admin-row-title';
      const strong = document.createElement('strong');
      strong.textContent = r.action;
      title.append(strong, makeBadge(formatDate(r.created)));
      const meta = document.createElement('div');
      meta.className = 'admin-row-meta';
      meta.textContent = `${r.email || r.member_id || '-'}${r.detail ? ' · ' + r.detail : ''}`;
      main.append(title, meta);
      card.append(main);
      if (r.member_id) {
        const act = document.createElement('div');
        act.className = 'admin-row-actions';
        act.append(makeActionBtn('Üye', '', () => openMemberDetail(r.member_id)));
        card.append(act);
      }
      return card;
    }));
  }

  function openPwResetDialog(member) {
    state.pwMember = member;
    $('pwResetTarget').textContent = t('admin.js_pw_reset_target', '{email} için yeni geçici şifre belirle. Mevcut tüm oturumları kapatılır.', { email: member.email });
    $('pwResetInput').value = '';
    $('pwResetError').hidden = true;
    $('pwResetDialog').showModal();
    $('pwResetInput').focus();
  }

  function openBanDialog(member) {
    state.banMember = member;
    $('banTargetCopy').textContent = t('admin.js_ban_target', '{email} hesabını yasaklamak üzeresin. Aktif tüm oturumları kapatılır ve kullanıcıya e-posta bildirimi gider.', { email: member.email });
    $('banDurationSelect').value = '86400';
    $('banCustomField').hidden = true;
    $('banCustomHours').value = '';
    $('banReasonInput').value = '';
    $('banDialogError').hidden = true;
    $('banDialog').showModal();
    $('banDurationSelect').focus();
  }

  let inFlightLoad = false;
  let pendingLoad = null;

  async function loadTabData(tab) {
    const tz = new Date().getTimezoneOffset();
    if (tab === 'members') {
      const membersRes = await api('api/admin/members');
      state.members = membersRes.members || [];
      renderMembers();
      return;
    }
    if (tab === 'jobs') {
      const [overviewRes, jobsRes, sharesRes] = await Promise.all([
        api(`api/admin/overview?tz=${encodeURIComponent(tz)}`),
        api('api/admin/jobs'),
        api('api/admin/shares'),
      ]);
      state.overview = overviewRes;
      state.jobs = jobsRes.jobs || [];
      state.shares = sharesRes.shares || [];
      renderOverview();
      renderJobs();
      renderShares();
      return;
    }
    if (tab === 'audit') {
      const [overviewRes, sharesRes] = await Promise.all([
        api(`api/admin/overview?tz=${encodeURIComponent(tz)}`),
        api('api/admin/shares'),
      ]);
      state.overview = overviewRes;
      state.shares = sharesRes.shares || [];
      renderOverview();
      renderShares();
      return;
    }
    const overviewRes = await api(`api/admin/overview?tz=${encodeURIComponent(tz)}`);
    state.overview = overviewRes;
    renderOverview();
  }

  function updateSyncMeta() {
    if (!state.lastSyncAt) return;
    $('adminSyncMeta').textContent = t('admin.js_last_updated', 'Son güncelleme: {time}', {
      time: state.lastSyncAt.toLocaleTimeString(getLocale()),
    });
  }

  async function loadAll(full = true) {
    if (inFlightLoad) {
      if (!pendingLoad) pendingLoad = { full: Boolean(full), waiters: [] };
      else pendingLoad.full = pendingLoad.full || Boolean(full);
      return new Promise((resolve, reject) => {
        pendingLoad.waiters.push({ resolve, reject });
      });
    }
    inFlightLoad = true;
    try {
      const tz = new Date().getTimezoneOffset();
      if (!full) {
        const jobs = [api(`api/admin/overview?tz=${encodeURIComponent(tz)}`)];
        if (state.tab === 'members') jobs.push(api('api/admin/members'));
        else if (state.tab === 'jobs') {
          jobs.push(api('api/admin/jobs'));
          jobs.push(api('api/admin/shares'));
        } else if (state.tab === 'audit') {
          jobs.push(api('api/admin/shares'));
        }
        const results = await Promise.all(jobs);
        state.overview = results[0];
        renderOverview();
        if (state.tab === 'members' && results[1]) {
          state.members = results[1].members || [];
          renderMembers();
        } else if (state.tab === 'jobs') {
          if (results[1]) { state.jobs = results[1].jobs || []; renderJobs(); }
          if (results[2]) { state.shares = results[2].shares || []; renderShares(); }
        } else if (state.tab === 'audit' && results[1]) {
          state.shares = results[1].shares || [];
          renderShares();
        }
        state.lastSyncAt = new Date();
        updateSyncMeta();
        return;
      }
      const [overviewRes, membersRes, jobsRes, sharesRes] = await Promise.all([
        api(`api/admin/overview?tz=${encodeURIComponent(tz)}`),
        api('api/admin/members'),
        api('api/admin/jobs'),
        api('api/admin/shares'),
      ]);
      state.overview = overviewRes;
      state.members = membersRes.members || [];
      state.jobs = jobsRes.jobs || [];
      state.shares = sharesRes.shares || [];
      renderOverview();
      renderMembers();
      renderJobs();
      renderShares();
      state.lastSyncAt = new Date();
      updateSyncMeta();
    } finally {
      inFlightLoad = false;
      if (pendingLoad) {
        const next = pendingLoad;
        pendingLoad = null;
        loadAll(next.full).then(
          (val) => next.waiters.forEach((w) => w.resolve(val)),
          (err) => next.waiters.forEach((w) => w.reject(err)),
        );
      }
    }
  }

  const adminTabs = Array.from(document.querySelectorAll('.admin-tab'));
  adminTabs.forEach((btn) => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });
  document.querySelector('.admin-tabs')?.addEventListener('keydown', (event) => {
    const idx = adminTabs.indexOf(document.activeElement);
    if (idx === -1) return;
    let nextIdx = -1;
    if (event.key === 'ArrowRight') nextIdx = (idx + 1) % adminTabs.length;
    else if (event.key === 'ArrowLeft') nextIdx = (idx - 1 + adminTabs.length) % adminTabs.length;
    else if (event.key === 'Home') nextIdx = 0;
    else if (event.key === 'End') nextIdx = adminTabs.length - 1;
    if (nextIdx !== -1) {
      event.preventDefault();
      switchTab(adminTabs[nextIdx].dataset.tab, { focusTab: true });
    }
  });

  $('dailyMetricSwitch')?.addEventListener('click', (event) => {
    const pill = event.target.closest('.admin-pill');
    if (!pill) return;
    state.dailyMetric = pill.dataset.metric || 'jobs';
    for (const p of $('dailyMetricSwitch').querySelectorAll('.admin-pill')) {
      p.classList.toggle('is-active', p === pill);
    }
    renderDailyBars();
  });

  document.querySelectorAll('#panelOverview .admin-table .admin-sort-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const col = btn.dataset.sort;
      if (state.platformSort.col === col) state.platformSort.dir *= -1;
      else state.platformSort = { col, dir: col === 'platform' ? 1 : -1 };
      renderPlatformTable();
    });
  });

  let memberSearchTimer = null;
  $('memberSearchInput')?.addEventListener('input', () => {
    clearTimeout(memberSearchTimer);
    memberSearchTimer = setTimeout(renderMembers, 180);
  });
  $('memberSortSelect')?.addEventListener('change', () => {
    state.memberSort = $('memberSortSelect').value || 'default';
    renderMembers();
  });
  $('memberFilterGroup')?.addEventListener('click', (event) => {
    const pill = event.target.closest('.admin-pill');
    if (!pill) return;
    state.memberFilter = pill.dataset.filter || 'all';
    for (const p of $('memberFilterGroup').querySelectorAll('.admin-pill')) {
      p.classList.toggle('is-active', p === pill);
    }
    renderMembers();
  });

  $('jobSearchInput')?.addEventListener('input', renderJobs);
  $('jobStatusFilterGroup')?.addEventListener('click', (event) => {
    const pill = event.target.closest('.admin-pill');
    if (!pill) return;
    state.jobStatusFilter = pill.dataset.status || 'all';
    for (const p of $('jobStatusFilterGroup').querySelectorAll('.admin-pill')) {
      p.classList.toggle('is-active', p === pill);
    }
    renderJobs();
  });

  $('auditSearchInput')?.addEventListener('input', () => renderAuditList(state.overview?.recent_audit || []));
  $('auditFilterGroup')?.addEventListener('click', (event) => {
    const pill = event.target.closest('.admin-pill');
    if (!pill) return;
    state.auditFilter = pill.dataset.audit || 'all';
    for (const p of $('auditFilterGroup').querySelectorAll('.admin-pill')) {
      p.classList.toggle('is-active', p === pill);
    }
    renderAuditList(state.overview?.recent_audit || []);
  });

  $('adminAutoToggle')?.addEventListener('click', () => {
    state.autoRefresh = !state.autoRefresh;
    $('adminAutoToggle').classList.toggle('is-live', state.autoRefresh);
    $('adminAutoToggle').setAttribute('aria-pressed', String(state.autoRefresh));
    $('adminAutoLabel').textContent = state.autoRefresh
      ? t('admin.live_auto', 'Canlı: 15s')
      : t('admin.live_paused', 'Duraklatıldı');
  });

  $('adminRefreshBtn')?.addEventListener('click', async () => {
    $('adminRefreshBtn').disabled = true;
    try { await loadAll(); showNotice(''); } catch (e) { showNotice(e.message, 'error'); } finally { $('adminRefreshBtn').disabled = false; }
  });

  const maintResetTimers = new WeakMap();
  async function runMaintenance(action, btn) {
    if (btn) {
      if (btn.disabled) return;
      if (btn.dataset.confirm !== 'yes') {
        btn.dataset.confirm = 'yes';
        if (!btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent;
        btn.textContent = t('settings.confirm', 'Onayla');
        btn.classList.add('admin-btn-danger');
        clearTimeout(maintResetTimers.get(btn));
        maintResetTimers.set(btn, setTimeout(() => {
          btn.dataset.confirm = '';
          btn.classList.remove('admin-btn-danger');
          if (btn.dataset.origLabel) btn.textContent = btn.dataset.origLabel;
        }, 4500));
        return;
      }
      clearTimeout(maintResetTimers.get(btn));
      btn.dataset.confirm = '';
      btn.classList.remove('admin-btn-danger');
      if (btn.dataset.origLabel) btn.textContent = btn.dataset.origLabel;
      btn.disabled = true;
    }
    try {
      const res = await api('api/admin/maintenance', { method: 'POST', body: { action } });
      showNotice(res.message, 'ok');
      await loadAll();
    } catch (e) {
      showNotice(e.message, 'error');
    } finally {
      if (btn) btn.disabled = false;
    }
  }
  $('btnPurgeShares')?.addEventListener('click', (e) => runMaintenance('purge_shares', e.currentTarget));
  $('btnClearSpotifyCache')?.addEventListener('click', (e) => runMaintenance('clear_spotify_cache', e.currentTarget));
  $('btnPurgeJobs')?.addEventListener('click', (e) => runMaintenance('purge_expired_jobs', e.currentTarget));
  $('btnPurgeAuth')?.addEventListener('click', (e) => runMaintenance('purge_expired_auth', e.currentTarget));

  $('memberDetailClose')?.addEventListener('click', () => $('memberDetailDialog').close());
  $('jobDetailClose')?.addEventListener('click', () => $('jobDetailDialog').close());
  $('pwResetCancel')?.addEventListener('click', () => $('pwResetDialog').close());
  $('pwResetForm')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const member = state.pwMember;
    const password = $('pwResetInput').value;
    if (!member || password.length < 10) {
      $('pwResetError').textContent = t('admin.js_pw_too_short', 'Şifre en az 10 karakter olmalıdır.');
      $('pwResetError').hidden = false;
      return;
    }
    $('pwResetSubmit').disabled = true;
    try {
      await runMemberAction(member, 'reset_password', { password });
      $('pwResetDialog').close();
    } catch (e) {
      $('pwResetError').textContent = e.message;
      $('pwResetError').hidden = false;
    } finally {
      $('pwResetSubmit').disabled = false;
    }
  });

  $('banDurationSelect')?.addEventListener('change', () => {
    $('banCustomField').hidden = $('banDurationSelect').value !== 'custom';
    if (!$('banCustomField').hidden) $('banCustomHours').focus();
  });
  $('banCancelBtn')?.addEventListener('click', () => $('banDialog').close());
  $('banForm')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const member = state.banMember;
    if (!member) return;
    let duration_seconds = 0;
    const rawSel = $('banDurationSelect').value;
    if (rawSel === 'custom') {
      const hrs = Number($('banCustomHours').value);
      if (!Number.isFinite(hrs) || hrs <= 0 || hrs > 87600) {
        $('banDialogError').textContent = t('admin.js_invalid_hours', 'Geçerli bir saat değeri gir (1–87600).');
        $('banDialogError').hidden = false;
        return;
      }
      duration_seconds = Math.round(hrs * 3600);
    } else {
      duration_seconds = Math.max(0, Number(rawSel) || 0);
    }
    const reason = $('banReasonInput').value.trim();
    $('banSubmitBtn').disabled = true;
    $('banDialogError').hidden = true;
    try {
      await runMemberAction(member, 'ban', { reason, duration_seconds });
      $('banDialog').close();
    } catch (e) {
      $('banDialogError').textContent = e.message;
      $('banDialogError').hidden = false;
    } finally {
      $('banSubmitBtn').disabled = false;
    }
  });

  $('logout')?.addEventListener('click', async () => {
    try { await fetch('api/logout', { method: 'POST', credentials: 'same-origin' }); } catch {}
    location.replace('./');
  });

  window.addEventListener('linkten:lang-change', () => {
    renderOverview();
    renderMembers();
    renderJobs();
    renderShares();
    updateSyncMeta();
  });

  window.AkisCommon?.bindAccountMenu?.();
  fetch('api/session', { credentials: 'same-origin' })
    .then((r) => r.json())
    .then((sess) => { if (sess?.authenticated) window.AkisCommon?.hydrateAccount?.(sess); })
    .catch(() => {});

  loadAll(true).catch((e) => showNotice(e.message, 'error'));
  setInterval(() => {
    if (state.autoRefresh && !document.hidden) loadAll(false).catch(() => {});
  }, 15000);
})();
