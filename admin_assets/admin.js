/* Protected Admin Control Center controller for Linkten. Strict CSP ('self'), zero inline styles, DOM-safe rendering. */
(() => {
  const $ = (id) => document.getElementById(id);
  const t = (k, d, p) => (window.__t ? window.__t(k, d, p) : (p ? d.replace(/\{([a-zA-Z0-9_]+)\}/g, (m, key) => (p[key] ?? m)) : d));
  const getLocale = () => window.LinktenI18n?.getLocale?.() || 'tr-TR';
  const SVG_NS = 'http://www.w3.org/2000/svg';

  const VALID_TABS = ['overview', 'infra', 'jobs', 'members', 'audit'];
  const TAB_TITLE_KEYS = {
    overview: ['admin.tab_overview', 'Genel Bakış'],
    infra: ['admin.tab_infra', 'Altyapı & Sağlık'],
    jobs: ['admin.tab_jobs_v2', 'İşler & Hatalar'],
    members: ['admin.tab_members_v2', 'Üyeler & Güvenlik'],
    audit: ['admin.tab_audit', 'Denetim & Bakım'],
  };

  const state = {
    tab: 'overview',
    overview: null,
    members: [],
    jobs: [],
    shares: [],
    lastSyncAt: null,
    autoRefresh: true,
    kpiPeriod: 'all',
    dailyMetric: 'jobs',
    breakdownView: 'plans',
    platformSort: { col: 'jobs', dir: -1 },
    jobsView: 'live',
    jobStatusFilter: 'all',
    jobClientFilter: 'all',
    errorRadarMode: 'grouped',
    membersView: 'list',
    memberFilter: 'all',
    memberSort: 'default',
    auditFilter: 'all',
    confirmingDeleteId: null,
    verdictTarget: 'infra',
    pwMember: null,
    banMember: null,
    activeDetailMemberId: null,
    activeDetailData: null,
    memberDrawerTab: 'summary',
    activeJobDetail: null,
    paletteItems: [],
    paletteIndex: -1,
    paletteSeq: 0,
    paletteAbort: null,
  };

  /* ======================= DOM & SVG HELPERS (ZERO INLINE STYLES) ======================= */

  function svgEl(tag, attrs = {}) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v !== undefined && v !== null) node.setAttribute(k, String(v));
    }
    return node;
  }

  function makeSvgMeter(pct, cls = '') {
    const svg = svgEl('svg', {
      class: 'meter-svg',
      viewBox: '0 0 200 5',
      preserveAspectRatio: 'none',
      'aria-hidden': 'true',
    });
    svg.append(svgEl('rect', { class: 'meter-bg', x: '0', y: '0', width: '200', height: '5' }));
    const clamped = Math.max(0, Math.min(100, Number(pct) || 0));
    if (clamped > 0) {
      const width = Math.max(4, (clamped / 100) * 200);
      svg.append(svgEl('rect', {
        class: `meter-fg ${cls}`.trim(),
        x: '0',
        y: '0',
        width: width.toFixed(1),
        height: '5',
      }));
    }
    return svg;
  }

  function makeTag(text, cls = '') {
    const span = document.createElement('span');
    span.className = `tag ${cls}`.trim();
    span.textContent = String(text ?? '');
    return span;
  }

  function makeStatusDot(tone = 'muted') {
    const dot = document.createElement('span');
    dot.className = 'status-dot';
    dot.dataset.tone = tone;
    dot.setAttribute('aria-hidden', 'true');
    return dot;
  }

  function makeBtn(label, cls, onClick) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `btn btn-subtle btn-xs ${cls}`.trim();
    btn.textContent = label;
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      onClick(e);
    });
    return btn;
  }

  function makeEmptyRow(colSpan, text) {
    const tr = document.createElement('tr');
    const td = document.createElement('td');
    td.colSpan = colSpan;
    td.className = 'empty-cell';
    td.textContent = text;
    tr.append(td);
    return tr;
  }

  function makeKV(label, value, { mono = false, full = false } = {}) {
    const div = document.createElement('div');
    div.className = 'kv-item' + (full ? ' kv-full' : '');
    const sp = document.createElement('span');
    sp.textContent = label;
    const st = document.createElement('strong');
    if (mono) st.className = 'mono';
    st.textContent = value ?? '–';
    div.append(sp, st);
    return div;
  }

  function makeMiniCell(label, value, warn = false) {
    const cell = document.createElement('div');
    cell.className = 'mini-cell' + (warn ? ' is-warn' : '');
    const sp = document.createElement('span');
    sp.textContent = label;
    const st = document.createElement('strong');
    st.textContent = String(value ?? '–');
    cell.append(sp, st);
    return cell;
  }

  function renderMeterList(containerOrId, items, totalBase) {
    const el = typeof containerOrId === 'string' ? $(containerOrId) : containerOrId;
    if (!el) return;
    const denom = Math.max(1, Number(totalBase) || items.reduce((a, b) => a + (Number(b.value) || 0), 0));
    const loc = getLocale();
    el.replaceChildren(...items.map((item) => {
      const row = document.createElement('div');
      row.className = 'meter-row';
      const top = document.createElement('div');
      top.className = 'meter-row-top';
      const lbl = document.createElement('span');
      lbl.textContent = item.label;
      const val = document.createElement('strong');
      const v = Number(item.value) || 0;
      const pct = item.pct !== undefined
        ? Math.min(100, Math.round(item.pct))
        : Math.min(100, Math.round((v / denom) * 100));
      val.textContent = item.displayValue !== undefined
        ? item.displayValue
        : `${v.toLocaleString(loc)} (${pct}%)`;
      top.append(lbl, val);
      row.append(top, makeSvgMeter(pct, item.cls || ''));
      return row;
    }));
  }

  let noticeAutoTimer = null;
  function showNotice(text, type = '', toastTitle = '') {
    clearTimeout(noticeAutoTimer);
    const el = $('adminNotice');
    if (type === 'ok' && text && window.AkisCommon?.toast) {
      if (el) {
        el.textContent = '';
        el.dataset.state = '';
        el.hidden = true;
      }
      window.AkisCommon.toast(toastTitle || t('admin.js_act_done', 'İşlem tamamlandı.'), text);
      return;
    }
    if (!el) return;
    el.textContent = text || '';
    el.dataset.state = type;
    el.hidden = !text;
    if (type === 'ok' && text) {
      noticeAutoTimer = setTimeout(() => {
        if (el.dataset.state === 'ok') {
          el.textContent = '';
          el.dataset.state = '';
          el.hidden = true;
        }
      }, 4500);
    }
  }

  /* ======================= FORMATTERS ======================= */

  function parseTimestampMs(val) {
    if (val === null || val === undefined || val === '') return null;
    if (typeof val === 'number' && Number.isFinite(val)) {
      if (val <= 0) return null;
      return val > 1e12 ? val : val * 1000;
    }
    const str = String(val).trim();
    if (!str) return null;
    const num = Number(str);
    if (Number.isFinite(num) && num > 0) return num > 1e12 ? num : num * 1000;
    const ms = Date.parse(str);
    return Number.isFinite(ms) ? ms : null;
  }

  function formatDate(val) {
    const ms = parseTimestampMs(val);
    if (!ms) return '–';
    return new Date(ms).toLocaleString(getLocale(), { dateStyle: 'short', timeStyle: 'short' });
  }

  function formatRelativeAge(valOrSec, isSeconds = false) {
    let sec = null;
    if (isSeconds) {
      if (typeof valOrSec === 'number' && Number.isFinite(valOrSec) && valOrSec >= 0) sec = valOrSec;
    } else {
      const ms = parseTimestampMs(valOrSec);
      if (ms) sec = Math.max(0, (Date.now() - ms) / 1000);
    }
    if (sec === null) return '–';
    if (sec < 60) return t('admin.js_age_just_now', 'az önce');
    if (sec < 3600) return t('admin.js_age_min', '{n} dk önce', { n: Math.round(sec / 60) });
    if (sec < 86400) return t('admin.js_age_hour', '{n} sa önce', { n: (sec / 3600).toFixed(1) });
    return t('admin.js_age_day', '{n} g önce', { n: (sec / 86400).toFixed(1) });
  }

  function formatDur(sec) {
    if (sec === null || sec === undefined || !Number.isFinite(Number(sec))) return t('admin.js_none_yet', 'Henüz yok');
    const n = Number(sec);
    if (n < 0) return '–';
    if (n > 0 && n < 1) return `${Math.round(n * 1000)} ms`;
    if (n < 10) return t('admin.js_dur_sec', '{sec} sn', { sec: n.toFixed(1) });
    const s = Math.round(n);
    if (s < 60) return t('admin.js_dur_sec', '{sec} sn', { sec: s });
    return t('admin.js_dur_min_sec', '{min} dk {sec} sn', { min: Math.floor(s / 60), sec: s % 60 });
  }

  function formatMs(ms) {
    if (ms === null || ms === undefined || !Number.isFinite(Number(ms))) return '–';
    const n = Number(ms);
    if (n < 1000) return `${Math.round(n)} ms`;
    return formatDur(n / 1000);
  }

  function formatUptime(sec) {
    if (sec === null || sec === undefined || !Number.isFinite(Number(sec))) return '–';
    const total = Math.max(0, Math.floor(Number(sec)));
    const days = Math.floor(total / 86400);
    const hrs = Math.floor((total % 86400) / 3600);
    const mins = Math.floor((total % 3600) / 60);
    if (days > 0) return `${days}g ${hrs}s`;
    if (hrs > 0) return `${hrs}s ${mins}d`;
    return `${mins}d`;
  }

  function formatBytes(val) {
    const num = Number(val);
    if (!Number.isFinite(num) || num <= 0) return '0 B';
    if (num < 1024) return `${Math.round(num)} B`;
    return window.AkisCommon?.formatBytes(num, { fallback: '0 B' }) || `${(num / 1048576).toFixed(1)} MB`;
  }

  function clientLabel(client, version) {
    const key = String(client || '').toLowerCase();
    let base = '';
    if (key === 'web') base = t('admin.client_web', 'Web');
    else if (key === 'shortcut' || key === 'ios_shortcut') base = t('admin.client_shortcut', 'Kestirme');
    else if (key === 'extension' || key === 'chrome_extension') base = t('admin.client_extension', 'Eklenti');
    else if (key === 'guest') base = t('admin.client_guest', 'Misafir');
    else if (key === 'desktop') base = t('admin.client_desktop', 'Masaüstü');
    else if (client) base = String(client);
    if (!base) return '';
    if (version) {
      const vStr = String(version).trim();
      return `${base} ${vStr.startsWith('v') ? vStr : 'v' + vStr}`;
    }
    return base;
  }

  function cleanAuditNote(row) {
    if (row.note) return String(row.note);
    const raw = String(row.detail || '').trim();
    if (!raw) return '';
    return raw.replace(/^actor:[a-f0-9]{16,64}\s*\|\s*/i, '').replace(/^actor:[a-f0-9]{16,64}$/i, '').trim();
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, {
      credentials: 'same-origin',
      signal: opts.signal,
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

  /* ======================= SIDEBAR DRAWER & NAVIGATION ======================= */

  function setSidebarOpen(open) {
    const sidebar = $('adminSidebar');
    const backdrop = $('sidebarBackdrop');
    const menuBtn = $('sidebarMenuBtn');
    if (!sidebar) return;
    sidebar.classList.toggle('is-open', open);
    if (backdrop) backdrop.hidden = !open;
    if (menuBtn) menuBtn.setAttribute('aria-expanded', String(open));
  }

  function updateTopbarTitle() {
    const titleEl = $('topbarTitle');
    if (!titleEl) return;
    const pair = TAB_TITLE_KEYS[state.tab] || TAB_TITLE_KEYS.overview;
    titleEl.dataset.i18n = pair[0];
    titleEl.textContent = t(pair[0], pair[1]);
  }

  function switchTab(next, { focusTab = false, updateHash = true } = {}) {
    const target = VALID_TABS.includes(next) ? next : 'overview';
    state.tab = target;
    for (const btn of document.querySelectorAll('.admin-tab')) {
      const selected = btn.dataset.tab === target;
      btn.setAttribute('aria-selected', String(selected));
      btn.tabIndex = selected ? 0 : -1;
      if (selected && focusTab) btn.focus();
    }
    const panels = {
      overview: $('panelOverview'),
      infra: $('panelInfra'),
      jobs: $('panelJobs'),
      members: $('panelMembers'),
      audit: $('panelAudit'),
    };
    for (const [k, el] of Object.entries(panels)) {
      if (el) el.hidden = k !== target;
    }
    updateTopbarTitle();
    setSidebarOpen(false);
    showNotice('');
    if (updateHash && location.hash !== `#${target}`) {
      try {
        history.replaceState(null, '', `#${target}`);
      } catch {}
    }
    if (target !== 'overview') loadTabData(target).catch(() => {});
  }

  function switchJobsView(view) {
    const valid = ['live', 'errors', 'downloads', 'shares'];
    const target = valid.includes(view) ? view : 'live';
    state.jobsView = target;
    for (const btn of document.querySelectorAll('#jobsViewSwitch .subnav-tab')) {
      const active = btn.dataset.jview === target;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-selected', String(active));
    }
    const map = {
      live: $('jobsViewLive'),
      errors: $('jobsViewErrors'),
      downloads: $('jobsViewDownloads'),
      shares: $('jobsViewShares'),
    };
    for (const [k, el] of Object.entries(map)) {
      if (el) el.hidden = k !== target;
    }
  }

  function switchMembersView(view) {
    const target = view === 'guests' ? 'guests' : 'list';
    state.membersView = target;
    for (const btn of document.querySelectorAll('#membersViewSwitch .subnav-tab')) {
      const active = btn.dataset.mview === target;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-selected', String(active));
    }
    if ($('membersViewList')) $('membersViewList').hidden = target !== 'list';
    if ($('membersViewGuests')) $('membersViewGuests').hidden = target !== 'guests';
  }

  /* ======================= OVERVIEW ======================= */

  function analyzeHealthSignals(d) {
    const h = d.health || {};
    const warp = d.warp || {};
    const oci = d.oci || {};
    const ops = d.ops || {};
    const win24 = (d.windows || {})['24h'] || {};

    let criticals = 0;
    let warnings = 0;
    const reasons = [];

    const healthOk = Boolean(h.worker_alive) && h.status === 'ok' && (!h.remote_enabled || h.remote_ok);
    if (!healthOk) {
      criticals += 1;
      reasons.push(t('admin.js_health_check', 'Kontrol Gerekli'));
    }

    if (warp.installed !== false && warp.connected === false) {
      warnings += 1;
      reasons.push(t('admin.infra_warp_disconnected', 'WARP: Bağlı Değil'));
    } else if (warp.installed !== false && warp.proxy_ok === false) {
      warnings += 1;
      reasons.push('WARP Proxy ERR');
    }

    if (Number(oci.pending_par_deletes || 0) > 0) {
      warnings += 1;
      reasons.push(`${oci.pending_par_deletes} PAR`);
    }

    const hs = ops.health_state;
    const hsFailed = Array.isArray(hs?.failed_checks) ? hs.failed_checks : (Array.isArray(hs?.failed) ? hs.failed : []);
    const hsOk = hs ? (hs.failing === false || hs.last_status === 'ok' || hs.status === 'ok' || hs.ok === true) && hsFailed.length === 0 : null;
    if (hsOk === false) {
      criticals += 1;
      reasons.push(t('admin.js_ops_failing', 'Sorun Var ({n})', { n: hsFailed.length || 1 }));
    }

    const al = ops.alerts;
    let activeAlertCount = 0;
    if (Array.isArray(al)) {
      activeAlertCount = al.filter((a) => {
        const s = String(a?.level || a?.state || a?.status || a?.severity || '').toLowerCase();
        return s && s !== 'ok' && s !== 'resolved';
      }).length;
    } else if (al && typeof al === 'object') {
      if (Array.isArray(al.active_incidents)) activeAlertCount = al.active_incidents.length;
      else if (Array.isArray(al.active)) activeAlertCount = al.active.length;
      else if (al.checks && typeof al.checks === 'object') {
        activeAlertCount = Object.values(al.checks).filter((info) => {
          const s = String(info?.level || info?.state || info?.status || '').toLowerCase();
          return s && s !== 'ok' && s !== 'resolved';
        }).length;
      }
    }
    if (activeAlertCount > 0) {
      warnings += activeAlertCount;
      reasons.push(t('admin.ops_active_alerts', '{n} aktif', { n: activeAlertCount }));
    }

    const bk = ops.backup_status;
    if (bk) {
      const st = String(bk.state || bk.status || (bk.ok ? 'complete' : 'unknown')).toLowerCase();
      const bkOk = st === 'complete' || st === 'ok' || bk.ok === true;
      const bkRunning = ['preparing', 'uploading', 'checking', 'running'].includes(st);
      if (!bkOk && !bkRunning) {
        warnings += 1;
        reasons.push(t('admin.ops_backup_failed', 'Başarısız'));
      }
    }

    const totalIssues = criticals + warnings;
    const tone = criticals > 0 ? 'err' : warnings > 0 ? 'warn' : 'ok';
    const err24 = Number(win24.errors || 0);
    const jobs24 = Number(win24.jobs || 0);
    const errRate24 = jobs24 > 0 ? (100 * err24) / jobs24 : 0;
    const target = totalIssues > 0 ? 'infra' : (errRate24 >= 20 && err24 >= 3 ? 'jobs' : 'infra');

    return { criticals, warnings, totalIssues, tone, reasons, target, err24 };
  }

  function renderVerdictAndSidebarPulse(d) {
    const sig = analyzeHealthSignals(d);
    const h = d.health || {};
    const sys = d.system || {};
    const rt = sys.runtime || {};
    const warp = d.warp || {};
    const oci = d.oci || {};
    const isRemote = rt.mode === 'remote_worker' || rt.mode === 'remote' || rt.mode === 'aws' || Boolean(h.remote_enabled);

    const maintOn = Boolean((d.maintenance || {}).enabled);
    const tone = (maintOn && sig.tone === 'ok') ? 'warn' : sig.tone;
    const verdictTarget = (maintOn && sig.totalIssues === 0) ? 'audit' : sig.target;

    const strip = $('systemVerdictStrip');
    if (strip) {
      strip.dataset.tone = tone;
      state.verdictTarget = verdictTarget;
    }
    if ($('verdictDot')) $('verdictDot').dataset.tone = tone;
    if ($('verdictTitle')) {
      $('verdictTitle').textContent = maintOn && sig.tone !== 'err'
        ? t('admin.maint_mode_verdict', 'Site bakım modunda — ziyaretçilere HTTP 503 dönüyor')
        : sig.tone === 'err'
          ? t('admin.verdict_degraded', 'Altyapıda kritik sorun tespit edildi')
          : sig.tone === 'warn'
            ? t('admin.verdict_attention', 'Dikkat gerektiren durumlar var')
            : t('admin.verdict_healthy', 'Tüm sistemler normal çalışıyor');
    }
    if ($('verdictSummary')) {
      const modeStr = isRemote ? t('admin.infra_mode_aws', 'AWS İşçi') : t('admin.infra_mode_oracle', 'Yerel Oracle');
      const warpStr = warp.connected === true ? 'WARP OK' : (warp.installed === false ? 'WARP –' : 'WARP ERR');
      const ociStr = oci.enabled ? `OCI ${formatBytes(oci.used_bytes || 0)}` : 'OCI –';
      const parts = sig.reasons.length
        ? [...sig.reasons.slice(0, 3), modeStr, warpStr]
        : [modeStr, warpStr, ociStr, `${h.active || 0} ${t('admin.job_filter_active', 'Aktif').toLowerCase()}`];
      $('verdictSummary').textContent = parts.join(' · ');
    }
    if ($('verdictAction')) {
      $('verdictAction').textContent = (maintOn && sig.totalIssues === 0)
        ? `${t('admin.maint_mode_jump', 'Bakım ayarlarına git')} →`
        : sig.totalIssues > 0
          ? `${t('admin.verdict_jump_infra', 'Altyapıya git')} →`
          : sig.target === 'jobs'
            ? `${t('admin.verdict_jump_jobs', 'İşlere git')} →`
            : '';
    }

    // Sidebar status dot & live pulse origin
    if ($('sidebarInfraDot')) $('sidebarInfraDot').dataset.tone = sig.tone;
    if ($('sidebarPulseDot')) $('sidebarPulseDot').dataset.tone = sig.tone;
    if ($('sidebarPulseText')) {
      const origin = isRemote ? 'AWS' : 'Oracle';
      const wState = warp.connected === true ? 'WARP' : (warp.installed === false ? 'Local' : 'WARP!');
      $('sidebarPulseText').textContent = `${origin} · ${wState}`;
    }
  }

  function renderKpiStrip() {
    const d = state.overview;
    if (!d) return;
    const period = state.kpiPeriod;
    const trT = d.totals || {};
    const c = d.counts || {};
    const h = d.health || {};
    const sys = d.system || {};
    const warp = d.warp || {};
    const win = (d.windows || {})[period] || {};
    const loc = getLocale();

    if (period === 'all') {
      $('kpiDownloadsLabel').textContent = t('admin.kpi_downloads', 'Toplam İndirme');
      $('kpiDownloads').textContent = Number(trT.downloads || 0).toLocaleString(loc);
      $('kpiPrepared').textContent = t('admin.js_prepared', '{size} hazırlandı', { size: formatBytes(trT.prepared_bytes) });

      $('kpiTraffic').textContent = formatBytes(trT.traffic_bytes);
      $('kpiJobs').textContent = t('admin.js_total_jobs', '{count} toplam işlem', { count: Number(trT.jobs || 0).toLocaleString(loc) });

      $('kpiMembersLabel').textContent = t('admin.kpi_members', 'Üyeler');
      $('kpiMembers').textContent = Number(c.total_members || 0).toLocaleString(loc);
      $('kpiMembersSub').textContent = t('admin.js_members_sub', '{vip} Linkten+ · {pending} onay · {banned} yasaklı', {
        vip: c.vip_members || trT.vip_members || 0,
        pending: c.pending_members || 0,
        banned: c.banned_members || 0,
      });

      const finishedTotal = Number(trT.completed || 0) + Number(trT.errors || 0);
      const successRate = finishedTotal
        ? t('admin.js_success_rate', '%{pct} başarı', { pct: ((100 * Number(trT.completed || 0)) / finishedTotal).toFixed(1) })
        : t('admin.js_none_yet', 'Henüz yok');
      $('kpiErrors').textContent = Number(trT.errors || 0).toLocaleString(loc);
      $('kpiSharesSub').textContent = `${successRate} · ${t('admin.js_shares_sub', '{count} aktif 24s paylaşım', { count: h.active_shares || 0 })}`;
    } else {
      const periodLbl = period === '24h'
        ? t('admin.window_24h', '24 Saat')
        : period === '7d'
          ? t('admin.window_7d', '7 Gün')
          : t('admin.window_30d', '30 Gün');
      $('kpiDownloadsLabel').textContent = `${t('admin.col_downloads', 'İndirilen')} (${periodLbl})`;
      $('kpiDownloads').textContent = Number(win.downloads || 0).toLocaleString(loc);
      $('kpiPrepared').textContent = t('admin.js_total_jobs', '{count} toplam işlem', { count: Number(win.jobs || 0).toLocaleString(loc) });

      $('kpiTraffic').textContent = formatBytes(win.traffic_bytes || 0);
      $('kpiJobs').textContent = periodLbl;

      $('kpiMembersLabel').textContent = `${t('admin.kpi_new_members', 'Yeni Üyeler')} (${periodLbl})`;
      $('kpiMembers').textContent = `+${Number(win.new_members || 0).toLocaleString(loc)}`;
      $('kpiMembersSub').textContent = t('admin.kpi_total_members_sub', 'Toplam {total} üye', { total: Number(c.total_members || 0).toLocaleString(loc) });

      const wJobs = Number(win.jobs || 0);
      const wErr = Number(win.errors || 0);
      const wRate = wJobs > 0
        ? t('admin.js_success_rate', '%{pct} başarı', { pct: ((100 * Math.max(0, wJobs - wErr)) / wJobs).toFixed(1) })
        : t('admin.js_none_yet', 'Henüz yok');
      $('kpiErrors').textContent = wErr.toLocaleString(loc);
      $('kpiSharesSub').textContent = `${wRate} · ${t('admin.js_shares_sub', '{count} aktif 24s paylaşım', { count: h.active_shares || 0 })}`;
    }

    const diskPct = h.disk_total ? Math.round((100 * h.disk_used) / h.disk_total) : 0;
    $('kpiSystem').textContent = sys.mem_used_pct != null ? `RAM %${sys.mem_used_pct}` : `Disk %${diskPct}`;
    const loadTxt = sys.load_1m != null ? `Load ${sys.load_1m}` : `${sys.cpu_count || 1} vCPU`;
    const warpTxt = warp.connected === true ? 'WARP\u00A0OK' : (warp.installed === false ? 'WARP\u00A0–' : 'WARP\u00A0ERR');
    $('kpiSystemSub').textContent = `${loadTxt} · Disk %${diskPct} (${formatBytes(h.disk_free)}) · ${warpTxt}`;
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

    if ($('dailyPeakBadge')) {
      $('dailyPeakBadge').textContent = t('admin.js_daily_peak_metric', '{metric} · Zirve: {max}/gün', { metric: metricName, max: maxCount });
    }
    if ($('dailyTickMax')) $('dailyTickMax').textContent = String(maxCount);
    if ($('dailyTickMid')) $('dailyTickMid').textContent = String(Math.round(maxCount / 2));
    if (days.length && $('dailyStartLabel')) $('dailyStartLabel').textContent = days[0].date.slice(5);

    const barsEl = $('adminDailyBars');
    if (!barsEl) return;
    barsEl.classList.toggle('is-error-metric', metric === 'errors');
    let selectedCol = null;

    barsEl.replaceChildren(...days.map((day, idx) => {
      const val = valOf(day);
      const col = document.createElement('button');
      col.type = 'button';
      col.className = 'day-col'
        + (idx === days.length - 1 ? ' is-today' : '')
        + (day.errors > 0 && metric !== 'errors' ? ' has-errors' : '');

      const ratio = val > 0 ? Math.max(0.08, Math.sqrt(val / maxCount)) : 0.03;
      const barHeight = Math.max(3, Math.min(100, ratio * 100));
      const barY = 100 - barHeight;

      const svg = svgEl('svg', {
        class: 'day-bar-svg',
        viewBox: '0 0 24 100',
        preserveAspectRatio: 'none',
        'aria-hidden': 'true',
      });
      svg.append(svgEl('rect', {
        class: 'day-bar-rect',
        x: '3',
        y: barY.toFixed(1),
        width: '18',
        height: barHeight.toFixed(1),
        rx: '1.5',
      }));

      const errDot = document.createElement('span');
      errDot.className = 'day-err-dot';
      errDot.setAttribute('aria-hidden', 'true');

      const tip = t('admin.js_day_tip_full', '{date}: {jobs} işlem · {downloads} indirme · {errors} hata ({size})', {
        date: day.date,
        jobs: day.jobs || 0,
        downloads: day.downloads || 0,
        errors: day.errors || 0,
        size: formatBytes(day.prepared_bytes || 0),
      });
      col.title = tip;
      col.setAttribute('aria-label', tip);

      const showDay = (pin = false) => {
        if ($('dailyHoverLabel')) $('dailyHoverLabel').textContent = tip;
        if (pin) {
          if (selectedCol && selectedCol !== col) selectedCol.classList.remove('is-selected');
          selectedCol = col;
          col.classList.add('is-selected');
        }
      };
      col.addEventListener('pointerenter', () => showDay(false));
      col.addEventListener('focus', () => showDay(false));
      col.addEventListener('click', () => showDay(true));

      col.append(svg, errDot);
      return col;
    }));
  }

  function renderBreakdownView() {
    const d = state.overview;
    if (!d) return;
    const c = d.counts || {};
    const brk = d.breakdowns || {};
    const totalMembers = Math.max(1, c.total_members || 0);
    const view = state.breakdownView;

    if (view === 'plans') {
      const plans = brk.plans || {};
      renderMeterList('breakdownActiveList', [
        { label: 'Linkten Free', value: plans.free || 0 },
        { label: 'Linkten+ (Self)', value: plans.plus_self || 0, cls: 'is-plus' },
        { label: t('admin.plan_plus_admin', 'Linkten+ (Yönetici)'), value: plans.plus_admin || 0, cls: 'is-plus' },
        { label: t('admin.plan_canceling', 'İptal Bekleyen'), value: plans.plus_canceling || 0, cls: 'is-warn' },
      ], totalMembers);
    } else if (view === 'modes') {
      const modes = brk.modes || {};
      renderMeterList('breakdownActiveList', [
        { label: 'Video (MP4)', value: modes.video || 0, cls: 'is-accent' },
        { label: t('admin.mode_audio_label', 'Ses (MP3 / FLAC)'), value: modes.audio || 0, cls: 'is-info' },
        { label: t('admin.mode_photo_label', 'Fotoğraf'), value: modes.photo || 0, cls: 'is-ok' },
      ]);
    } else if (view === 'clients') {
      const clients = brk.clients || {};
      renderMeterList('breakdownActiveList', [
        { label: t('admin.client_web', 'Web'), value: clients.web || 0, cls: 'is-info' },
        { label: t('admin.client_shortcut', 'Kestirme'), value: clients.shortcut || 0, cls: 'is-plus' },
        { label: t('admin.client_extension', 'Eklenti'), value: clients.extension || 0, cls: 'is-ok' },
        { label: t('admin.client_guest', 'Misafir'), value: clients.guest || 0, cls: 'is-warn' },
      ]);
    } else {
      renderMeterList('breakdownActiveList', [
        { label: t('admin.sec_verified_email', 'E-posta Doğrulanmış'), value: c.verified_emails || 0, cls: 'is-ok' },
        { label: t('admin.sec_oauth', 'Google OAuth Bağlı'), value: c.oauth_members || 0, cls: 'is-info' },
        { label: t('admin.sec_2fa', '2FA (TOTP) Aktif'), value: c.two_factor_members || 0, cls: 'is-plus' },
        { label: t('admin.sec_shortcut', 'iOS Kestirme Bağlı'), value: c.shortcut_members || 0 },
      ], totalMembers);
    }
  }

  function renderPlatformTable() {
    const d = state.overview;
    if (!d) return;
    const tbody = $('platformStatsBody');
    if (!tbody) return;
    const plats = [...(d.platforms || [])].map((p) => {
      const finished = (p.completed || 0) + (p.errors || 0);
      const errRateNum = (p.error_rate_pct !== null && p.error_rate_pct !== undefined)
        ? Number(p.error_rate_pct)
        : (finished ? (100 * (p.errors || 0)) / finished : -1);
      const successRateNum = errRateNum >= 0 ? Math.max(0, Math.min(100, 100 - errRateNum)) : -1;
      const speedVal = p.p50_seconds ?? p.average_seconds;
      return {
        ...p,
        errRateNum,
        successRateNum,
        completedNum: Number(p.completed ?? p.downloads ?? 0),
        speedNum: speedVal != null ? Number(speedVal) : -1,
      };
    });

    const { col, dir } = state.platformSort;
    plats.sort((a, b) => {
      if (col === 'platform') return dir * String(a.platform || '').localeCompare(String(b.platform || ''));
      const map = { jobs: 'jobs', completed: 'completedNum', successRate: 'successRateNum', speed: 'speedNum' };
      const k = map[col] || 'jobs';
      return dir * ((Number(a[k]) || 0) - (Number(b[k]) || 0));
    });

    for (const th of document.querySelectorAll('#panelOverview .ledger-table th.is-sortable')) {
      const sorted = th.dataset.sort === col;
      th.classList.toggle('is-sorted', sorted);
      th.setAttribute('aria-sort', sorted ? (dir === 1 ? 'ascending' : 'descending') : 'none');
    }

    if (!plats.length) {
      tbody.replaceChildren(makeEmptyRow(5, t('admin.js_no_platform_stats', 'Henüz platform istatistiği yok.')));
      return;
    }

    const loc = getLocale();
    const isTr = loc.toLowerCase().startsWith('tr');
    tbody.replaceChildren(...plats.map((p) => {
      const tr = document.createElement('tr');

      const tdPlat = document.createElement('td');
      const platWrap = document.createElement('span');
      platWrap.className = 'cell-inline';
      const tone = p.successRateNum < 0 ? '' : (p.successRateNum >= 90 ? 'ok' : (p.successRateNum >= 75 ? 'warn' : 'err'));
      const dot = document.createElement('span');
      dot.className = 'status-dot';
      if (tone) dot.dataset.tone = tone;
      dot.setAttribute('aria-hidden', 'true');
      const nameEl = document.createElement('span');
      nameEl.className = 'cell-primary';
      nameEl.textContent = p.platform || '–';
      platWrap.append(dot, nameEl);
      tdPlat.append(platWrap);

      const tdJobs = document.createElement('td');
      tdJobs.className = 'col-num';
      tdJobs.textContent = Number(p.jobs ?? 0).toLocaleString(loc);

      const tdDone = document.createElement('td');
      tdDone.className = 'col-num';
      tdDone.textContent = p.completedNum.toLocaleString(loc);

      const tdSuccess = document.createElement('td');
      const successCls = p.successRateNum < 0 ? '' : (p.successRateNum >= 90 ? 'cell-ok' : (p.successRateNum < 75 ? 'cell-err' : 'cell-warn'));
      tdSuccess.className = ['col-num', successCls].filter(Boolean).join(' ');
      tdSuccess.textContent = p.successRateNum >= 0
        ? (isTr ? `%${p.successRateNum.toFixed(1)}` : `${p.successRateNum.toFixed(1)}%`)
        : '–';
      if (p.jobs) {
        tdSuccess.title = t('admin.js_platform_success_tip', '{errors} hata · {jobs} toplam işlem', {
          errors: Number(p.errors || 0).toLocaleString(loc),
          jobs: Number(p.jobs || 0).toLocaleString(loc),
        });
      }

      const tdSpeed = document.createElement('td');
      tdSpeed.className = 'col-num';
      tdSpeed.textContent = p.speedNum >= 0 ? formatDur(p.speedNum) : '–';
      if (p.speedNum >= 0 && p.p95_seconds != null) {
        tdSpeed.title = t('admin.js_platform_speed_tip', 'Normal: {typical} · En yavaş: {slow}', {
          typical: formatDur(p.speedNum),
          slow: formatDur(p.p95_seconds),
        });
      }

      tr.append(tdPlat, tdJobs, tdDone, tdSuccess, tdSpeed);
      return tr;
    }));
  }

  /* ======================= INFRASTRUCTURE & HEALTH ======================= */

  function buildProbeDotStrip(samples, labelPrefix) {
    const strip = document.createElement('div');
    strip.className = 'probe-strip';
    strip.setAttribute('aria-label', t('admin.ops_probe_strip_aria', 'Son 12 prob çalıştırması'));
    const list = Array.isArray(samples) ? samples.slice(-12) : [];
    const padCount = Math.max(0, 12 - list.length);
    for (let i = 0; i < padCount; i += 1) {
      const dot = document.createElement('span');
      dot.className = 'probe-dot';
      strip.append(dot);
    }
    for (const s of list) {
      const dot = document.createElement('span');
      const ok = Boolean(s?.ok ?? s?.success ?? (s?.status === 'ok'));
      dot.className = 'probe-dot ' + (ok ? 'is-ok' : 'is-fail');
      const ms = s?.prepare_ms ?? s?.duration_ms ?? s?.elapsed_ms;
      const when = s?.at || s?.ts || s?.timestamp;
      const tipParts = [
        labelPrefix || s?.platform || null,
        ok ? 'OK' : (s?.error || t('admin.job_filter_error', 'Hata')),
        ms != null ? formatMs(ms) : null,
        when ? formatDate(when) : null,
      ].filter(Boolean);
      dot.title = tipParts.join(' · ');
      strip.append(dot);
    }
    return strip;
  }

  function renderOpsSection(ops) {
    const body = $('infraOpsBody');
    const badge = $('infraOpsHealthBadge');
    const railDot = $('railBackupDot');
    const railVal = $('railBackupVal');
    const railSub = $('railBackupSub');
    if (!body) return 0;

    if (!ops || (!ops.health_state && !ops.backup_status && !ops.download_probe && !ops.alerts)) {
      if (badge) { badge.textContent = t('admin.js_ops_unavailable', 'Veri Yok'); badge.className = 'tag'; }
      if (railDot) railDot.dataset.tone = 'muted';
      if (railVal) railVal.textContent = t('admin.js_ops_unavailable', 'Veri Yok');
      if (railSub) railSub.textContent = t('admin.js_ops_not_recorded', 'Henüz kayıt yok.');
      const p = document.createElement('p');
      p.className = 'ops-meta';
      p.textContent = t('admin.js_ops_empty_desc', 'Ops sağlık, yedek ve indirme probu dosyaları yalnızca üretim Oracle sunucusunda bulunur.');
      body.replaceChildren(p);
      return 0;
    }

    let issues = 0;
    const groups = [];

    // 1. Ops Health Checks
    const hs = ops.health_state;
    const hsFailed = Array.isArray(hs?.failed_checks) ? hs.failed_checks : (Array.isArray(hs?.failed) ? hs.failed : []);
    const hsOk = hs ? (hs.failing === false || hs.last_status === 'ok' || hs.status === 'ok' || hs.ok === true) && hsFailed.length === 0 : null;
    if (hsOk === false) issues += 1;

    const hsGroup = document.createElement('div');
    hsGroup.className = 'ops-group';
    const hsRow = document.createElement('div');
    hsRow.className = 'ops-row';
    const hsTitle = document.createElement('span');
    hsTitle.className = 'ops-title';
    hsTitle.append(makeStatusDot(hsOk === true ? 'ok' : hsOk === false ? 'err' : 'muted'), document.createTextNode(t('admin.ops_health_checks', 'Sağlık Kontrolleri')));
    hsRow.append(hsTitle, makeTag(
      hsOk === true ? t('admin.js_health_running', 'Çalışıyor') : hsOk === false ? t('admin.js_ops_failing', 'Sorun Var ({n})', { n: hsFailed.length || 1 }) : t('admin.js_ops_unavailable', 'Veri Yok'),
      hsOk === true ? 'is-ok' : hsOk === false ? 'is-err' : '',
    ));
    const hsMeta = document.createElement('div');
    hsMeta.className = 'ops-meta';
    const lastRun = hs?.last_run_utc || hs?.checked_utc || hs?.checked_at || hs?.last_run || hs?.ts;
    hsMeta.textContent = hs
      ? (hsFailed.length
        ? `${t('admin.ops_failed_checks', 'Başarısız')}: ${hsFailed.join(', ')} · ${formatDate(lastRun)}`
        : `${t('admin.ops_all_passed', 'Tüm kontroller geçti')} · ${formatDate(lastRun)} (${formatRelativeAge(lastRun)})`)
      : t('admin.js_ops_not_recorded', 'Henüz kayıt yok.');
    hsGroup.append(hsRow, hsMeta);
    groups.push(hsGroup);

    if (badge) {
      badge.textContent = hsOk === true ? t('admin.js_health_running', 'Çalışıyor') : hsOk === false ? t('admin.js_health_check', 'Kontrol Gerekli') : t('admin.js_ops_partial', 'Kısmi');
      badge.className = 'tag ' + (hsOk === true ? 'is-ok' : hsOk === false ? 'is-err' : 'is-warn');
    }

    // 2. Active Alerts
    const al = ops.alerts;
    let alertItems = [];
    let activeAlerts = [];
    if (Array.isArray(al)) {
      alertItems = al;
      activeAlerts = al.filter((a) => {
        const s = String(a?.level || a?.state || a?.status || a?.severity || '').toLowerCase();
        return s && s !== 'ok' && s !== 'resolved';
      });
    } else if (al && typeof al === 'object') {
      if (Array.isArray(al.active_incidents) || Array.isArray(al.recent_sent)) {
        activeAlerts = Array.isArray(al.active_incidents) ? al.active_incidents : [];
        const sentList = Array.isArray(al.recent_sent) ? al.recent_sent : [];
        const activeKeys = new Set(activeAlerts.map((a) => a.check || a.name));
        alertItems = [...activeAlerts, ...sentList.filter((a) => !activeKeys.has(a.check || a.name))];
      } else if (Array.isArray(al.active) || Array.isArray(al.recent)) {
        activeAlerts = Array.isArray(al.active) ? al.active : [];
        alertItems = [...activeAlerts, ...(al.recent || [])];
      } else if (al.checks && typeof al.checks === 'object') {
        alertItems = Object.entries(al.checks)
          .filter(([, info]) => info && ((info.level || info.state) !== 'ok' || info.last_sent))
          .map(([name, info]) => ({
            check: name,
            state: info.level || info.state || info.status || 'info',
            detail: info.detail || info.message || '',
            ts: info.last_sent || info.started || info.updated_at || info.ts,
          }));
        activeAlerts = alertItems.filter((a) => {
          const s = String(a?.level || a?.state || a?.status || a?.severity || '').toLowerCase();
          return s && s !== 'ok' && s !== 'resolved';
        });
      }
    }
    if (activeAlerts.length) issues += activeAlerts.length;

    const alGroup = document.createElement('div');
    alGroup.className = 'ops-group';
    const alRow = document.createElement('div');
    alRow.className = 'ops-row';
    const alTitle = document.createElement('span');
    alTitle.className = 'ops-title';
    alTitle.append(makeStatusDot(activeAlerts.length ? 'err' : 'ok'), document.createTextNode(t('admin.ops_alerts', 'Uyarılar & Telegram Olayları')));
    alRow.append(alTitle, makeTag(
      activeAlerts.length ? t('admin.ops_active_alerts', '{n} aktif', { n: activeAlerts.length }) : t('admin.ops_no_active_alerts', 'Sorun Yok'),
      activeAlerts.length ? 'is-err' : 'is-ok',
    ));
    alGroup.append(alRow);
    if (!alertItems.length) {
      const m = document.createElement('div');
      m.className = 'ops-meta';
      m.textContent = t('admin.ops_alerts_clear', 'Son Telegram uyarısı veya aktif olay yok.');
      alGroup.append(m);
    } else {
      for (const a of alertItems.slice(0, 6)) {
        const row = document.createElement('div');
        row.className = 'alert-row';
        const st = String(a.level || a.state || a.status || a.severity || 'info').toLowerCase();
        const tone = (st === 'critical' || st === 'error' || st === 'fail') ? 'err' : (st === 'warn' || st === 'warning') ? 'warn' : (st === 'ok' || st === 'resolved') ? 'ok' : 'info';
        const copy = document.createElement('div');
        copy.className = 'alert-copy';
        const nm = a.check || a.name || a.title || 'alert';
        const det = a.detail || a.message || '';
        copy.append(makeStatusDot(tone), document.createTextNode(det ? `${nm}: ${det}` : nm));
        const when = a.sent_at || a.last_sent || a.since || a.started || a.ts || a.timestamp;
        row.append(copy, makeTag(when ? formatRelativeAge(when) : st, tone === 'err' ? 'is-err' : tone === 'warn' ? 'is-warn' : tone === 'ok' ? 'is-ok' : ''));
        alGroup.append(row);
      }
    }
    groups.push(alGroup);

    // 3. Download Probe (12-run dot timeline)
    const pr = ops.download_probe;
    let probeSummary = '';
    const prGroup = document.createElement('div');
    prGroup.className = 'ops-group';
    const prRow = document.createElement('div');
    prRow.className = 'ops-row';
    const prTitle = document.createElement('span');
    prTitle.className = 'ops-title';
    prTitle.append(makeStatusDot(pr ? 'ok' : 'muted'), document.createTextNode(t('admin.ops_probe', 'İndirme Probu (24s)')));
    prRow.append(prTitle);
    if (pr?.at || pr?.last_run) prRow.append(makeTag(formatRelativeAge(pr.at || pr.last_run)));
    prGroup.append(prRow);

    if (pr && pr.platforms && typeof pr.platforms === 'object' && Object.keys(pr.platforms).length) {
      const pctList = [];
      for (const [pname, pinfo] of Object.entries(pr.platforms)) {
        const row = document.createElement('div');
        row.className = 'probe-row';
        const left = document.createElement('div');
        left.className = 'ops-meta';
        const pct = pinfo?.success_pct ?? pinfo?.success_rate;
        const med = pinfo?.median_prepare_ms ?? pinfo?.p50_ms;
        if (pct != null) pctList.push(Number(pct));
        if (pct != null && Number(pct) < 80) issues += 1;
        left.textContent = `${pname}: ${pct != null ? Number(pct).toFixed(0) + '%' : '–'} · ${t('admin.ops_median', 'Ortanca')} ${formatMs(med)}`;
        row.append(left, buildProbeDotStrip(pinfo?.recent_samples || pinfo?.samples || pinfo?.runs || [], pname));
        prGroup.append(row);
      }
      if (pctList.length) {
        const avg = pctList.reduce((a, b) => a + b, 0) / pctList.length;
        probeSummary = `Probe ${avg.toFixed(0)}%`;
      }
    } else if (pr && (pr.success_pct != null || pr.success_rate_24h != null || pr.success_pct_24h != null || Array.isArray(pr.runs) || Array.isArray(pr.samples))) {
      const row = document.createElement('div');
      row.className = 'probe-row';
      const pct = pr.success_pct_24h ?? pr.success_rate_24h ?? pr.success_pct ?? pr.success_rate;
      const med = pr.median_prepare_ms ?? pr.p50_ms ?? pr.median_ms;
      const left = document.createElement('div');
      left.className = 'ops-meta';
      left.textContent = `${t('admin.ops_success_24h', '24s Başarı')}: ${pct != null ? Number(pct).toFixed(0) + '%' : '–'} · ${t('admin.ops_median', 'Ortanca')} ${formatMs(med)}`;
      if (pct != null) probeSummary = `Probe ${Number(pct).toFixed(0)}%`;
      if (pct != null && Number(pct) < 80) issues += 1;
      row.append(left, buildProbeDotStrip(pr.runs || pr.recent_runs || pr.samples || [], 'Probe'));
      prGroup.append(row);
    } else {
      const m = document.createElement('div');
      m.className = 'ops-meta';
      m.textContent = t('admin.js_ops_not_recorded', 'Henüz kayıt yok.');
      prGroup.append(m);
    }
    groups.push(prGroup);

    // 4. Backup Status (in ops stack + status rail cell 4)
    const bk = ops.backup_status;
    let bkAgeTxt = '–';
    let bkOkState = null;
    const bkGroup = document.createElement('div');
    bkGroup.className = 'ops-group';
    const bkRow = document.createElement('div');
    bkRow.className = 'ops-row';
    const bkTitle = document.createElement('span');
    bkTitle.className = 'ops-title';
    const bkTagWrap = document.createElement('div');
    bkTagWrap.className = 'cell-inline';
    if (bk) {
      const st = String(bk.state || bk.status || (bk.ok ? 'complete' : 'unknown')).toLowerCase();
      const bkOk = st === 'complete' || st === 'ok' || bk.ok === true;
      const bkRunning = ['preparing', 'uploading', 'checking', 'running'].includes(st);
      bkOkState = bkOk ? 'ok' : bkRunning ? 'warn' : 'err';
      if (!bkOk && !bkRunning) issues += 1;
      bkTitle.append(makeStatusDot(bkOkState), document.createTextNode(t('admin.ops_backup', 'Yedekleme (Restic)')));
      bkTagWrap.append(makeTag(
        bkOk ? t('admin.ops_backup_ok', 'Tamamlandı') : bkRunning ? t('admin.ops_backup_running', 'Sürüyor') : t('admin.ops_backup_failed', 'Başarısız'),
        bkOk ? 'is-ok' : bkRunning ? 'is-warn' : 'is-err',
      ));
      if (bk.sample_restore_verified || bk.restore_verified) {
        bkTagWrap.append(makeTag(t('admin.ops_restore_verified', 'Geri Yükleme Doğrulandı'), 'is-ok'));
      }
      const bkTime = bk.completed_utc || bk.updated_utc || bk.last_backup_at || bk.timestamp;
      bkAgeTxt = bk.age_seconds != null
        ? formatRelativeAge(bk.age_seconds, true)
        : bk.age_hours != null
          ? t('admin.js_age_hour', '{n} sa önce', { n: Number(bk.age_hours).toFixed(1) })
          : formatRelativeAge(bkTime);
      const dur = bk.duration_seconds ?? bk.duration_sec ?? bk.duration;
      const bkMeta = document.createElement('div');
      bkMeta.className = 'ops-meta';
      bkMeta.textContent = [
        `${t('admin.ops_last_backup', 'Son yedek')}: ${bkAgeTxt}`,
        dur != null ? `${t('admin.ops_duration', 'Süre')}: ${formatDur(dur)}` : null,
        bk.bytes ? formatBytes(bk.bytes) : null,
        bk.error ? `${t('admin.job_filter_error', 'Hata')}: ${bk.error}` : null,
      ].filter(Boolean).join(' · ');
      bkRow.append(bkTitle, bkTagWrap);
      bkGroup.append(bkRow, bkMeta);
    } else {
      bkTitle.append(makeStatusDot('muted'), document.createTextNode(t('admin.ops_backup', 'Yedekleme (Restic)')));
      bkTagWrap.append(makeTag(t('admin.js_ops_unavailable', 'Veri Yok')));
      bkRow.append(bkTitle, bkTagWrap);
      const bkMeta = document.createElement('div');
      bkMeta.className = 'ops-meta';
      bkMeta.textContent = t('admin.js_ops_not_recorded', 'Henüz kayıt yok.');
      bkGroup.append(bkRow, bkMeta);
    }
    groups.push(bkGroup);

    // Populate Status Rail Cell 4 (Backup & Probe)
    if (railDot) railDot.dataset.tone = issues > 0 ? (hsOk === false || bkOkState === 'err' ? 'err' : 'warn') : 'ok';
    if (railVal) railVal.textContent = bk ? bkAgeTxt : t('admin.js_ops_unavailable', 'Veri Yok');
    if (railSub) {
      railSub.textContent = [
        probeSummary || null,
        bk?.sample_restore_verified || bk?.restore_verified ? t('admin.ops_restore_verified', 'Geri Yükleme Doğrulandı') : null,
        activeAlerts.length ? t('admin.ops_active_alerts', '{n} aktif', { n: activeAlerts.length }) : t('admin.ops_no_active_alerts', 'Sorun Yok'),
      ].filter(Boolean).join(' · ');
    }

    body.replaceChildren(...groups);
    return issues;
  }

  function renderInfra() {
    const d = state.overview;
    if (!d) return;
    const h = d.health || {};
    const c = d.counts || {};
    const sys = d.system || {};
    const tools = sys.tools || {};
    const proc = sys.process || {};
    const rt = sys.runtime || {};
    const warp = d.warp || {};
    const oci = d.oci || {};
    const dbs = d.databases || {};
    const st = d.storage || {};
    const brk = d.breakdowns || {};
    let infraIssues = 0;

    // Rail Cell 1: Oracle Server
    const isRemote = rt.mode === 'remote_worker' || rt.mode === 'remote' || rt.mode === 'aws' || Boolean(h.remote_enabled);
    const healthOk = Boolean(h.worker_alive) && h.status === 'ok' && (!h.remote_enabled || h.remote_ok);
    if (!healthOk) infraIssues += 1;

    if ($('railOracleDot')) $('railOracleDot').dataset.tone = healthOk ? 'ok' : 'err';
    if ($('infraModeBadge')) {
      $('infraModeBadge').textContent = isRemote ? t('admin.infra_mode_aws', 'AWS İşçi') : t('admin.infra_mode_oracle', 'Yerel Oracle');
      $('infraModeBadge').className = 'tag ' + (isRemote ? 'is-info' : 'is-ok');
    }
    const diskPct = h.disk_total ? Math.round((100 * h.disk_used) / h.disk_total) : 0;
    if ($('railOracleVal')) {
      $('railOracleVal').textContent = sys.mem_used_pct != null ? `RAM %${sys.mem_used_pct}` : `Disk %${diskPct}`;
    }
    if ($('railOracleSub')) {
      $('railOracleSub').textContent = [
        `${sys.cpu_count || 1} vCPU`,
        sys.load_1m != null ? `Load ${sys.load_1m}` : null,
        `Disk %${diskPct} (${formatBytes(h.disk_free)})`,
      ].filter(Boolean).join(' · ');
    }
    if ($('healthBadge')) {
      $('healthBadge').textContent = healthOk ? t('admin.js_health_running', 'Çalışıyor') : t('admin.js_health_check', 'Kontrol Gerekli');
      $('healthBadge').className = 'tag ' + (healthOk ? 'is-ok' : 'is-err');
    }

    // Rail Cell 2: Cloudflare WARP
    let warpTone = 'muted';
    let warpValTxt = t('admin.infra_warp_unknown', 'WARP: Bilinmiyor');
    if (warp.installed === false) {
      warpTone = 'muted';
      warpValTxt = t('admin.infra_warp_not_installed', 'WARP: Kurulu Değil');
    } else if (warp.connected === true) {
      warpTone = 'ok';
      warpValTxt = t('admin.infra_warp_connected', 'WARP: Bağlı');
    } else if (warp.connected === false) {
      warpTone = 'err';
      infraIssues += 1;
      warpValTxt = t('admin.infra_warp_disconnected', 'WARP: Bağlı Değil');
    }
    if ($('railWarpDot')) $('railWarpDot').dataset.tone = warpTone;
    if ($('railWarpVal')) $('railWarpVal').textContent = warpValTxt;
    if ($('railWarpProxyBadge')) {
      if (warp.proxy_ok === true) {
        $('railWarpProxyBadge').textContent = '40000 OK';
        $('railWarpProxyBadge').className = 'tag is-ok';
      } else if (warp.proxy_ok === false) {
        if (warp.installed !== false) infraIssues += 1;
        $('railWarpProxyBadge').textContent = '40000 ERR';
        $('railWarpProxyBadge').className = 'tag is-err';
      } else {
        $('railWarpProxyBadge').textContent = '';
        $('railWarpProxyBadge').className = 'tag';
      }
    }
    if ($('railWarpSub')) {
      $('railWarpSub').textContent = [
        warp.last_rotation ? `${t('admin.infra_warp_rotated', 'Son Yenileme')}: ${formatRelativeAge(warp.last_rotation)}` : null,
        rt.youtube_proxy_configured ? t('admin.infra_yt_proxy_on', 'YT Proxy Aktif') : t('admin.infra_yt_proxy_off', 'YT Proxy Kapalı'),
      ].filter(Boolean).join(' · ');
    }

    // Rail Cell 3: OCI Storage & CDN
    const ociEnabled = Boolean(oci.enabled ?? st.oci_enabled);
    const ociUsed = Number(oci.used_bytes || 0);
    const ociMax = Number(oci.max_bytes || 0);
    const ociPct = oci.used_pct != null ? Number(oci.used_pct) : (ociMax > 0 ? (100 * ociUsed) / ociMax : 0);
    const pendingPar = Number(oci.pending_par_deletes || 0);
    if (pendingPar > 0) infraIssues += 1;

    if ($('railOciDot')) $('railOciDot').dataset.tone = !ociEnabled ? 'muted' : (ociPct >= 90 ? 'err' : pendingPar > 0 || ociPct >= 75 ? 'warn' : 'ok');
    if ($('infraOciBucket')) {
      $('infraOciBucket').textContent = oci.bucket || '';
      $('infraOciBucket').title = oci.bucket || '';
      $('infraOciBucket').hidden = !oci.bucket;
    }
    if ($('infraOciBadge')) {
      $('infraOciBadge').textContent = ociEnabled ? t('admin.js_active', 'Aktif') : t('admin.js_disabled', 'Kapalı');
      $('infraOciBadge').className = 'tag ' + (ociEnabled ? 'is-ok' : '');
    }
    if ($('infraOciUsageVal')) {
      $('infraOciUsageVal').textContent = ociMax > 0
        ? `${formatBytes(ociUsed)} / ${formatBytes(ociMax)} (${ociPct.toFixed(1)}%)`
        : (ociEnabled ? formatBytes(ociUsed) : t('admin.js_disabled', 'Kapalı'));
    }
    if ($('infraOciUsageBarWrap')) {
      const ociBarCls = ociPct >= 90 ? 'is-err' : ociPct >= 75 ? 'is-warn' : 'is-accent';
      $('infraOciUsageBarWrap').replaceChildren(makeSvgMeter(ociPct, ociBarCls));
    }
    if ($('railOciSub')) {
      $('railOciSub').textContent = `${oci.object_count ?? 0} ${t('admin.oci_objects', 'Nesne')} · ${oci.active_refs ?? 0} ${t('admin.oci_active_refs', 'Aktif Ref')} · ${pendingPar} PAR`;
    }

    // Process RAM SVG meter
    const rss = proc.rss_bytes;
    const peakRss = proc.peak_rss_bytes;
    const memLimit = proc.memory_limit_bytes;
    let ramPct = 0;
    if (rss != null && memLimit) {
      ramPct = Math.min(100, (100 * Number(rss)) / Number(memLimit));
      $('infraProcessRamVal').textContent = `${formatBytes(rss)} / ${formatBytes(memLimit)} (${ramPct.toFixed(0)}%)`;
    } else if (rss != null) {
      ramPct = sys.mem_total ? Math.min(100, (100 * Number(rss)) / Number(sys.mem_total)) : 0;
      $('infraProcessRamVal').textContent = peakRss ? `RSS ${formatBytes(rss)} · ${t('admin.infra_peak', 'Zirve')} ${formatBytes(peakRss)}` : `RSS ${formatBytes(rss)}`;
    } else if (sys.mem_used_pct != null) {
      ramPct = Number(sys.mem_used_pct);
      $('infraProcessRamVal').textContent = `${ramPct.toFixed(1)}%`;
    } else {
      $('infraProcessRamVal').textContent = '–';
    }
    if ($('infraProcessRamBarWrap')) {
      const ramCls = ramPct >= 88 ? 'is-err' : ramPct >= 72 ? 'is-warn' : 'is-ok';
      $('infraProcessRamBarWrap').replaceChildren(makeSvgMeter(ramPct, ramCls));
    }
    $('infraSysRamVal').textContent = [
      sys.mem_total ? `${t('admin.infra_sys_ram', 'Sistem RAM')}: ${formatBytes(sys.mem_total - (sys.mem_available || 0))} / ${formatBytes(sys.mem_total)} (${sys.mem_used_pct ?? '–'}%)` : null,
      sys.uptime_seconds != null ? `${t('admin.infra_uptime', 'Çalışma')}: ${formatUptime(sys.uptime_seconds)}` : null,
    ].filter(Boolean).join(' · ') || '–';
    $('infraProcMetaVal').textContent = [
      peakRss != null ? `${t('admin.infra_peak', 'Zirve')} ${formatBytes(peakRss)}` : null,
      proc.threads != null ? `${proc.threads} ${t('admin.infra_threads', 'iş parçacığı')}` : null,
      proc.open_fds != null ? `${proc.open_fds} FD` : null,
    ].filter(Boolean).join(' · ');

    // Runtime Spec List
    $('infraCpuLoad').textContent = [
      `${sys.cpu_count || 1} vCPU`,
      sys.load_1m != null ? `Load ${sys.load_1m} / ${sys.load_5m ?? '–'} / ${sys.load_15m ?? '–'}` : null,
    ].filter(Boolean).join(' · ');
    $('healthOracleDisk').textContent = t('admin.js_disk_usage', '%{pct} dolu · {free} boş', { pct: diskPct, free: formatBytes(h.disk_free) });
    const workerTxt = rt.worker_count != null
      ? `${rt.worker_count} ${t('admin.infra_workers_unit', 'işçi')} (${h.worker_alive ? t('admin.js_worker_up', 'Açık') : t('admin.js_worker_down', 'Kapalı')})`
      : (h.worker_alive ? t('admin.js_worker_up', 'Açık') : t('admin.js_worker_down', 'Kapalı'));
    $('healthOracleQueue').textContent = `${workerTxt} · ${t('admin.infra_queue_short', 'Kuyruk')} ${h.queue ?? 0}/${h.capacity ?? 0}`;
    $('infraExtractorPool').textContent = rt.extractor_pool_max != null
      ? `${rt.extractor_pool_warm ?? 0} / ${rt.extractor_pool_max} ${t('admin.infra_warm', 'sıcak')}`
      : '–';
    $('infraFfmpegSse').textContent = [
      rt.ffmpeg_slots_total != null ? `FFmpeg ${rt.ffmpeg_slots_in_use ?? 0}/${rt.ffmpeg_slots_total}` : null,
      rt.sse_max != null ? `SSE ${rt.sse_active ?? 0}/${rt.sse_max}` : (rt.sse_active != null ? `SSE ${rt.sse_active}` : null),
    ].filter(Boolean).join(' · ') || '–';
    $('infraRateProxy').textContent = [
      rt.download_rate ? `Rate ${rt.download_rate}` : null,
      rt.youtube_proxy_configured !== undefined
        ? (rt.youtube_proxy_configured ? t('admin.infra_yt_proxy_on', 'YT Proxy Aktif') : t('admin.infra_yt_proxy_off', 'YT Proxy Kapalı'))
        : null,
    ].filter(Boolean).join(' · ') || '–';
    $('healthAwsStatus').textContent = !h.remote_enabled
      ? t('admin.js_remote_disabled', 'Devre dışı (Yerel)')
      : h.remote_ok
        ? t('admin.js_remote_online', 'Çevrimiçi · {active} aktif, {queue} sırada', { active: h.remote_active || 0, queue: h.remote_queue || 0 })
        : t('admin.js_remote_unreachable', 'Erişilemiyor');
    $('healthMemoryJobs').textContent = t('admin.js_mem_jobs', '{total} kayıt ({active} aktif, {ready} hazır)', {
      total: h.jobs_in_memory || 0,
      active: h.active || 0,
      ready: h.ready || 0,
    });

    // OCI Counters & Delivery/Cache Meters
    if ($('infraOciCounters')) {
      $('infraOciCounters').replaceChildren(
        makeMiniCell(t('admin.oci_objects', 'Nesne'), oci.object_count ?? 0),
        makeMiniCell(t('admin.oci_inflight', 'Yükleniyor'), oci.inflight_count ?? 0),
        makeMiniCell(t('admin.oci_active_refs', 'Aktif Ref'), oci.active_refs ?? 0),
        makeMiniCell(t('admin.oci_pending_par', 'Bekleyen PAR'), pendingPar, pendingPar > 0),
      );
    }
    const delLive = oci.delivery_live || {};
    const ociDel = Number(delLive.oci ?? delLive.oci_24h ?? delLive.remote ?? 0);
    const locDel = Number(delLive.local ?? delLive.local_24h ?? delLive.oracle ?? 0);
    renderMeterList('infraDeliveryMeters', [
      { label: t('admin.delivery_oci', 'OCI Object Storage'), value: ociDel, cls: 'is-accent' },
      { label: t('admin.delivery_local', 'Yerel Oracle Akışı'), value: locDel, cls: 'is-info' },
    ], Math.max(1, ociDel + locDel));

    const cacheHits = brk.cache_hits || {};
    const cachedCount = Number(cacheHits.cached || 0);
    const coldCount = Number(cacheHits.cold || 0);
    renderMeterList('infraCacheMeters', [
      { label: t('admin.cache_hit', 'Önbellek / Tekrar Kullanım'), value: cachedCount, cls: 'is-ok' },
      { label: t('admin.cache_cold', 'Yeni İndirme'), value: coldCount },
    ], Math.max(1, cachedCount + coldCount));

    // Tool Versions 2-col Monospace Table
    const toolsBody = $('infraToolsBody');
    if (toolsBody) {
      const specs = [
        ['yt-dlp', tools.ytdlp || null],
        ['gallery-dl', tools.gallery_dl || null],
        ['curl_cffi', tools.curl_cffi || null],
        ['deno', tools.deno_version || (tools.deno ? 'OK' : null)],
        ['ffmpeg', tools.ffmpeg_version || (tools.ffmpeg ? 'OK' : null)],
        ['Python', tools.python || null],
      ];
      toolsBody.replaceChildren(...specs.map(([name, ver]) => {
        const tr = document.createElement('tr');
        const tdName = document.createElement('td');
        tdName.className = 'mono';
        const wrap = document.createElement('span');
        wrap.className = 'cell-inline';
        wrap.append(makeStatusDot(ver ? 'ok' : 'warn'), document.createTextNode(name));
        tdName.append(wrap);
        const tdVer = document.createElement('td');
        tdVer.className = 'col-num mono' + (ver ? '' : ' cell-warn');
        tdVer.textContent = ver ? String(ver) : t('admin.js_missing', 'Yok');
        tr.append(tdName, tdVer);
        return tr;
      }));
    }

    // Ops Health, Alerts, Probe, Backup
    infraIssues += renderOpsSection(d.ops);

    // 3-Row SQLite Database Table + Storage Spec List
    const dbBody = $('infraDbTableBody');
    const spCount = dbs.spotify_cache?.count ?? dbs.spotify_cache?.rows ?? h.spotify_cache_count ?? 0;
    const totalDbBytes = ['members', 'jobs', 'spotify_cache'].reduce((acc, k) => {
      const entry = dbs[k] || {};
      return acc + Number(entry.size_bytes ?? entry.bytes ?? entry.size ?? 0) + Number(entry.wal_bytes ?? entry.wal ?? 0);
    }, 0);
    const totalStore = totalDbBytes + Number(st.job_bytes || 0) + Number(st.avatars_bytes || 0);
    if ($('infraDbTotal')) $('infraDbTotal').textContent = totalStore > 0 ? `${t('admin.infra_total', 'Toplam')}: ${formatBytes(totalStore)}` : '';

    if (dbBody) {
      const dbEntries = [
        { name: 'members.sqlite3', info: dbs.members || {}, detail: `${c.total_members || 0} ${t('admin.kpi_members', 'Üyeler').toLowerCase()}` },
        { name: 'jobs.sqlite3', info: dbs.jobs || {}, detail: `${h.jobs_in_memory || 0} ${t('admin.daily_metric_jobs', 'İşlemler').toLowerCase()}` },
        { name: 'spotify_cache.sqlite3', info: dbs.spotify_cache || {}, detail: t('admin.js_spotify_count', '{count} şarkı', { count: spCount }) },
      ];
      dbBody.replaceChildren(...dbEntries.map(({ name, info, detail }) => {
        const tr = document.createElement('tr');
        const sz = info.size_bytes ?? info.bytes ?? info.size ?? 0;
        const wal = info.wal_bytes ?? info.wal ?? 0;
        const tdN = document.createElement('td');
        tdN.className = 'mono';
        tdN.textContent = name;
        const tdS = document.createElement('td');
        tdS.className = 'col-num';
        tdS.textContent = formatBytes(sz);
        const tdW = document.createElement('td');
        tdW.className = 'col-num cell-muted';
        tdW.textContent = wal > 0 ? formatBytes(wal) : '0 B';
        const tdD = document.createElement('td');
        tdD.className = 'col-num cell-muted';
        tdD.textContent = detail;
        tr.append(tdN, tdS, tdW, tdD);
        return tr;
      }));
    }

    const storageList = $('infraStorageList');
    if (storageList) {
      const makeSpec = (label, value) => {
        const div = document.createElement('div');
        const dt = document.createElement('dt');
        dt.textContent = label;
        const dd = document.createElement('dd');
        dd.textContent = value;
        div.append(dt, dd);
        return div;
      };
      storageList.replaceChildren(
        makeSpec(
          t('admin.health_storage', 'Geçici İş Depolama'),
          `${st.job_dirs || 0} ${t('admin.infra_dirs', 'klasör')} (${formatBytes(st.job_bytes || 0)}) · ${st.expired_dirs || 0} ${t('admin.infra_cleanable', 'temizlenebilir')} (${formatBytes(st.expired_bytes || 0)})`,
        ),
        makeSpec(t('admin.infra_avatars', 'Profil Fotoğrafları'), formatBytes(st.avatars_bytes || 0)),
        makeSpec(
          t('admin.health_sessions', 'Aktif Tarayıcı Oturumu'),
          `${c.active_sessions || 0} ${t('admin.infra_sessions_unit', 'oturum')} · ${c.trusted_ip_count || 0} ${t('admin.infra_trusted_ips', 'güvenilir IP')}`,
        ),
      );
    }

    const infraBadge = $('tabBadgeInfra');
    if (infraBadge) {
      infraBadge.textContent = infraIssues > 0 ? String(infraIssues) : '';
      infraBadge.classList.toggle('is-warn', infraIssues > 0);
    }
  }

  /* ======================= GUESTS & RATE LIMITS ======================= */

  function renderGuestsAndLimits() {
    const d = state.overview;
    if (!d) return;
    const gl = d.guests_and_limits || {};
    const guest24 = Number(gl.guest_jobs_24h || 0);
    const member24 = Number(gl.member_jobs_24h || 0);
    const activeGuests = Number(gl.active_guest_jobs || 0);
    const active2fa = Number(gl.active_2fa_challenges || 0);
    const limits = Array.isArray(gl.rate_limits) ? gl.rate_limits : [];

    if ($('membersTabCountGuests')) $('membersTabCountGuests').textContent = limits.length ? String(limits.length) : '';
    if ($('guestsLimitsStats')) {
      $('guestsLimitsStats').replaceChildren(
        makeMiniCell(t('admin.guests_24h', 'Misafir İşi (24s)'), guest24),
        makeMiniCell(t('admin.members_24h', 'Üye İşi (24s)'), member24),
        makeMiniCell(t('admin.guests_active', 'Aktif Misafir İşi'), activeGuests),
        makeMiniCell(t('admin.active_2fa', 'Aktif 2FA Bekleyen'), active2fa, active2fa > 0),
      );
    }
    renderMeterList('guestsLimitsRatio', [
      { label: t('admin.client_guest', 'Misafir'), value: guest24, cls: 'is-warn' },
      { label: t('admin.kpi_members', 'Üyeler'), value: member24, cls: 'is-ok' },
    ], Math.max(1, guest24 + member24));

    const tbody = $('rateLimitsBody');
    if (!tbody) return;
    if (!limits.length) {
      tbody.replaceChildren(makeEmptyRow(4, t('admin.js_no_rate_limits', 'Aktif hız limiti kaydı yok.')));
      return;
    }
    tbody.replaceChildren(...limits.map((row) => {
      const tr = document.createElement('tr');
      const cells = [
        { v: row.scope || '–', cls: 'mono' },
        { v: row.subject || '–', cls: 'mono' },
        { v: String(row.count ?? 0), cls: 'col-num' },
        { v: formatDate(row.started), cls: 'col-num cell-muted' },
      ];
      for (const c of cells) {
        const td = document.createElement('td');
        td.className = c.cls;
        td.textContent = c.v;
        tr.append(td);
      }
      return tr;
    }));
  }

  function renderOverview() {
    const d = state.overview;
    if (!d) return;
    const mainEl = $('main');
    if (mainEl) mainEl.dataset.loading = 'false';

    const c = d.counts || {};
    const h = d.health || {};
    const st = d.storage || {};
    const oci = d.oci || {};
    const dbs = d.databases || {};

    renderVerdictAndSidebarPulse(d);
    renderKpiStrip();
    renderDailyBars();
    renderBreakdownView();
    renderPlatformTable();
    renderInfra();
    renderGuestsAndLimits();
    renderRecentDownloads(d.recent_downloads || []);
    renderErrors();
    renderAuditList(d.recent_audit || []);
    renderMaintenanceMode(d.maintenance || {});

    // Dynamic maintenance hints
    if ($('purgeJobsDesc')) {
      $('purgeJobsDesc').textContent = `${t('admin.purge_jobs_desc', 'Oracle diskindeki süresi dolmuş geçici medya klasörlerini siler.')} (${st.expired_dirs || 0} · ${formatBytes(st.expired_bytes || 0)})`;
    }
    if ($('purgeAuthDesc')) {
      $('purgeAuthDesc').textContent = `${t('admin.purge_auth_desc', 'Süresi dolmuş tek kullanımlık e-posta kodlarını ve eski hız limiti kayıtlarını temizler.')} (${c.expired_auth_artifacts || 0})`;
    }
    if ($('purgeOciDesc') && (oci.object_count != null || oci.pending_par_deletes != null)) {
      $('purgeOciDesc').textContent = `${t('admin.purge_oci_desc', 'OCI Object Storage üzerindeki süresi dolmuş indirme nesnelerini ve bekleyen PAR silmelerini temizler.')} (${oci.object_count || 0} ${t('admin.oci_objects', 'Nesne')} · ${oci.pending_par_deletes || 0} PAR)`;
    }
    if ($('walCheckpointDesc')) {
      const walSum = ['members', 'jobs', 'spotify_cache'].reduce((a, k) => a + Number((dbs[k] || {}).wal_bytes || (dbs[k] || {}).wal || 0), 0);
      if (walSum > 0) {
        $('walCheckpointDesc').textContent = `${t('admin.wal_checkpoint_desc', 'Üyelik, işlem ve önbellek veritabanlarının WAL günlüklerini ana dosyalara işler.')} (WAL: ${formatBytes(walSum)})`;
      }
    }

    // Sidebar badges
    const memberBadge = $('tabBadgeMembers');
    if (memberBadge) {
      const totalM = c.total_members || state.members.length || 0;
      memberBadge.textContent = c.pending_members ? String(c.pending_members) : (totalM > 0 ? String(totalM) : '');
      memberBadge.classList.toggle('is-warn', Boolean(c.pending_members));
    }
    const activeJobTotal = (h.active || 0) + (h.queue || 0);
    const err24 = Number(((d.windows || {})['24h'] || {}).errors || 0);
    const jobsBadge = $('tabBadgeJobs');
    if (jobsBadge) {
      const val = activeJobTotal > 0 ? activeJobTotal : err24;
      jobsBadge.textContent = val > 0 ? String(val) : '';
      jobsBadge.classList.toggle('is-warn', activeJobTotal === 0 && err24 > 0);
    }
  }

  /* ======================= MEMBERS LEDGER & 360 DRAWER ======================= */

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
      showNotice(messages[action] || t('admin.js_act_done', 'İşlem tamamlandı.'), 'ok', t('admin.js_member_updated', 'Üyelik güncellendi'));
      await loadAll();
      if (state.activeDetailMemberId === member.id && $('memberDetailDialog')?.open) {
        if (action === 'delete') $('memberDetailDialog').close();
        else await openMemberDetail(member.id, { preserveTab: true });
      }
    } catch (err) {
      showNotice(err.message, 'error');
      throw err;
    }
  }

  function renderMembers() {
    if ($('membersTabCountList')) $('membersTabCountList').textContent = state.members.length ? String(state.members.length) : '';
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

    if ($('memberListSummary')) {
      $('memberListSummary').textContent = t('admin.js_members_shown', '{shown} / {total} üye gösteriliyor.', { shown: filtered.length, total: state.members.length });
    }
    const tbody = $('memberTableBody');
    if (!tbody) return;
    if (!filtered.length) {
      tbody.replaceChildren(makeEmptyRow(5, t('admin.js_members_empty', 'Filtreye uygun üye bulunamadı.')));
      return;
    }

    const loc = getLocale();
    tbody.replaceChildren(...filtered.map((m) => {
      const tr = document.createElement('tr');
      tr.className = 'is-clickable';
      tr.addEventListener('click', (e) => {
        if (e.target.closest('button, a')) return;
        openMemberDetail(m.id);
      });

      // Col 1: Member identity & badges
      const tdId = document.createElement('td');
      const nameWrap = document.createElement('div');
      nameWrap.className = 'cell-inline';
      const nameSpan = document.createElement('span');
      nameSpan.className = 'cell-primary';
      nameSpan.textContent = m.display_name || m.email;
      nameWrap.append(nameSpan);
      if (m.is_admin) nameWrap.append(makeTag('Admin', 'is-admin'));
      if (m.is_vip) nameWrap.append(makeTag('Linkten+', 'is-plus'));
      if (m.two_factor_enabled) nameWrap.append(makeTag('2FA', 'is-info'));
      if (m.oauth_google) nameWrap.append(makeTag('Google', 'is-info'));
      if (m.shortcut_linked) nameWrap.append(makeTag(t('admin.client_shortcut', 'Kestirme')));

      const sub = document.createElement('span');
      sub.className = 'cell-sub';
      sub.textContent = [
        m.display_name ? m.email : null,
        m.username ? '@' + m.username : null,
        m.created_ip || null,
      ].filter(Boolean).join(' · ');
      tdId.append(nameWrap, sub);

      // Col 2: Status
      const tdSt = document.createElement('td');
      const stWrap = document.createElement('span');
      stWrap.className = 'cell-inline';
      const exp = Number(m.ban_expires || 0);
      if (m.is_banned) {
        stWrap.append(makeStatusDot('err'), makeTag(exp > 0 ? t('admin.js_badge_temp_ban', 'Süreli Yasaklı · {date}', { date: formatDate(exp) }) : t('admin.js_badge_perm_ban', 'Kalıcı Yasaklı'), 'is-banned'));
      } else if (!m.approved) {
        stWrap.append(makeStatusDot('warn'), makeTag(t('admin.js_badge_pending', 'Onay Bekliyor'), 'is-pending'));
      } else if (!m.video_access) {
        stWrap.append(makeStatusDot('err'), makeTag(t('admin.js_badge_blocked', 'Erişim Kapalı'), 'is-blocked'));
      } else {
        stWrap.append(makeStatusDot('ok'), document.createTextNode(t('admin.status_active', 'Aktif')));
      }
      tdSt.append(stWrap);

      // Col 3: Usage (downloads, traffic, errors)
      const tdUse = document.createElement('td');
      tdUse.className = 'col-num';
      const uMain = document.createElement('span');
      uMain.className = 'cell-primary';
      uMain.textContent = `${Number(m.downloads || 0).toLocaleString(loc)} · ${formatBytes(m.traffic_bytes)}`;
      const uSub = document.createElement('span');
      uSub.className = 'cell-sub';
      uSub.append(document.createTextNode(`${m.sessions || 0} ${t('admin.infra_sessions_unit', 'oturum')} · `));
      const errPart = document.createElement('span');
      if ((m.errors || 0) > 0) errPart.className = 'cell-warn';
      errPart.textContent = `${m.errors || 0} ${t('admin.job_filter_error', 'Hata').toLowerCase()}`;
      uSub.append(errPart);
      tdUse.append(uMain, uSub);

      // Col 4: Last login / joined
      const tdTime = document.createElement('td');
      tdTime.className = 'col-num';
      const tMain = document.createElement('span');
      tMain.className = 'cell-primary';
      tMain.textContent = formatDate(m.last_login);
      const tSub = document.createElement('span');
      tSub.className = 'cell-sub';
      tSub.textContent = `${t('admin.meta_joined', 'Kayıt')}: ${formatDate(m.created)}`;
      tdTime.append(tMain, tSub);

      // Col 5: Quick action + inspect
      const tdAct = document.createElement('td');
      tdAct.className = 'col-num';
      const actWrap = document.createElement('div');
      actWrap.className = 'cell-actions';
      if (!m.approved && !m.is_banned) {
        actWrap.append(makeBtn(t('admin.js_btn_approve', 'Onayla'), 'btn-primary', () => runMemberAction(m, 'approve').catch(() => {})));
      } else if (m.is_banned) {
        actWrap.append(makeBtn(t('admin.js_btn_unban', 'Yasağı Kaldır'), '', () => runMemberAction(m, 'unban').catch(() => {})));
      }
      actWrap.append(makeBtn(t('admin.btn_inspect', 'İncele'), '', () => openMemberDetail(m.id)));
      tdAct.append(actWrap);

      tr.append(tdId, tdSt, tdUse, tdTime, tdAct);
      return tr;
    }));
  }

  async function runMemberSecurity(memberId, body, okMsg) {
    try {
      await api(`api/admin/members/${encodeURIComponent(memberId)}/security`, { method: 'POST', body });
      showNotice(okMsg, 'ok');
      await Promise.all([loadAll(false), openMemberDetail(memberId, { preserveTab: true })]);
    } catch (err) {
      showNotice(err.message, 'error');
    }
  }

  function makeDrawerRow(titleText, badges, metaText, actionBtns = [], onClick = null) {
    const row = document.createElement('div');
    row.className = 'drawer-row' + (onClick ? ' is-clickable' : '');
    if (onClick) {
      row.addEventListener('click', (e) => {
        if (e.target.closest('button, a')) return;
        onClick();
      });
    }
    const main = document.createElement('div');
    main.className = 'drawer-row-main';
    const title = document.createElement('div');
    title.className = 'drawer-row-title';
    const st = document.createElement('strong');
    st.textContent = titleText;
    title.append(st, ...badges);
    main.append(title);
    if (metaText) {
      const meta = document.createElement('div');
      meta.className = 'drawer-row-meta';
      meta.textContent = metaText;
      main.append(meta);
    }
    row.append(main);
    if (actionBtns.length) {
      const act = document.createElement('div');
      act.className = 'drawer-row-actions';
      act.append(...actionBtns);
      row.append(act);
    }
    return row;
  }

  function renderMemberDrawerContent() {
    const data = state.activeDetailData;
    const body = $('memberDetailBody');
    if (!data || !body) return;
    const m = data.member;
    const u = data.usage || {};
    const q = data.quotas || null;
    const tab = state.memberDrawerTab;

    for (const btn of document.querySelectorAll('#memberDrawerTabs .drawer-tab')) {
      btn.setAttribute('aria-selected', String(btn.dataset.mtab === tab));
    }

    const sections = [];

    if (tab === 'summary') {
      if (q) {
        const qSec = document.createElement('section');
        qSec.className = 'drawer-section';
        const qHead = document.createElement('div');
        qHead.className = 'drawer-section-head';
        const qH = document.createElement('h3');
        qH.textContent = t('admin.member_quotas_title', 'Canlı Kota Kullanımı');
        qHead.append(qH);
        if (q.unlimited) qHead.append(makeTag(t('admin.quota_unlimited', 'Sınırsız'), 'is-plus'));
        else if (q.plan) qHead.append(makeTag(String(q.plan)));
        qSec.append(qHead);

        const meters = document.createElement('div');
        meters.className = 'meter-list';
        const hUsed = Number(q.hourly_used || 0);
        const hLim = Number(q.hourly_limit || 0);
        const dUsed = Number(q.disk_used_bytes || 0);
        const dLim = Number(q.disk_limit_bytes || 0);
        const pUsed = Number(q.pending_jobs || 0);
        const pLim = Number(q.pending_limit || 0);
        const pctOf = (a, b) => (q.unlimited || !b ? 0 : Math.min(100, (100 * a) / b));
        const clsOf = (pct) => (pct >= 90 ? 'is-err' : pct >= 70 ? 'is-warn' : 'is-ok');
        const hPct = pctOf(hUsed, hLim);
        const dPct = pctOf(dUsed, dLim);
        const pPct = pctOf(pUsed, pLim);
        renderMeterList(meters, [
          {
            label: t('admin.quota_hourly', 'Saatlik İşlem'),
            pct: hPct,
            cls: clsOf(hPct),
            displayValue: q.unlimited ? `${hUsed} / ∞` : `${hUsed} / ${hLim}`,
          },
          {
            label: t('admin.quota_disk', 'Geçici Disk'),
            pct: dPct,
            cls: clsOf(dPct),
            displayValue: q.unlimited ? `${formatBytes(dUsed)} / ∞` : `${formatBytes(dUsed)} / ${formatBytes(dLim)}`,
          },
          {
            label: t('admin.quota_pending', 'Eşzamanlı İş'),
            pct: pPct,
            cls: clsOf(pPct),
            displayValue: q.unlimited ? `${pUsed} / ∞` : `${pUsed} / ${pLim}`,
          },
        ]);
        qSec.append(meters);
        sections.push(qSec);
      }

      const summarySec = document.createElement('section');
      summarySec.className = 'drawer-section';
      const summaryH = document.createElement('h3');
      summaryH.textContent = t('admin.member_profile_summary', 'Profil & Kullanım Özeti');
      const grid = document.createElement('div');
      grid.className = 'kv-grid';
      grid.append(
        makeKV(t('admin.member_kv_plan', 'Plan / Abonelik'), `${m.subscription_plan} (${m.subscription_status})`),
        makeKV(t('admin.member_kv_traffic', 'Trafik & İndirme'), `${formatBytes(u.traffic_bytes)} · ${u.downloads || 0} (${u.jobs_total || 0})`),
        makeKV(t('admin.member_kv_disk', 'Anlık Disk / Hazırlanan'), `${formatBytes(u.disk_used_bytes || 0)} · ${formatBytes(u.prepared_bytes || 0)}`),
        makeKV(t('admin.member_kv_ip_sc', 'Kayıt IP / Kestirme Modu'), `${m.created_ip || '–'} · ${m.shortcut_mode || 'ask'}`, { mono: true }),
      );
      if (m.bio) grid.append(makeKV(t('admin.member_kv_bio', 'Hakkımda'), m.bio, { full: true }));
      if (m.is_banned && m.ban_reason) grid.append(makeKV(t('admin.member_kv_ban_reason', 'Yasaklama Sebebi'), m.ban_reason, { full: true }));
      summarySec.append(summaryH, grid);
      sections.push(summarySec);
    } else if (tab === 'security') {
      const scSec = document.createElement('section');
      scSec.className = 'drawer-section';
      const scHead = document.createElement('div');
      scHead.className = 'drawer-section-head';
      const scH = document.createElement('h3');
      scH.textContent = t('admin.member_shortcut_title', 'iOS Kestirme Bağlantısı');
      scHead.append(scH);
      if (data.shortcut?.linked) {
        scHead.append(makeBtn(
          t('admin.btn_revoke_shortcut', 'Anahtarı Sıfırla'),
          'btn-danger',
          () => runMemberSecurity(m.id, { action: 'revoke_shortcut' }, t('admin.js_shortcut_revoked', 'Kestirme anahtarı sıfırlandı.')),
        ));
      }
      scSec.append(scHead);
      const scList = document.createElement('div');
      scList.className = 'drawer-list';
      const scBadges = [];
      if (data.shortcut?.last_client_version) {
        const ver = String(data.shortcut.last_client_version);
        scBadges.push(makeTag(ver.startsWith('v') ? ver : `v${ver}`, 'is-plus'));
      }
      const scMeta = data.shortcut?.linked
        ? `${t('admin.meta_created', 'Oluşturma')}: ${formatDate(data.shortcut.created)} · ${t('admin.meta_last_seen', 'Son görülme')}: ${formatDate(data.shortcut.last_seen)}`
        : '';
      scList.append(makeDrawerRow(
        data.shortcut?.linked ? t('admin.shortcut_linked', 'Bağlı') : t('admin.shortcut_not_linked', 'Bağlı Değil'),
        scBadges,
        scMeta,
      ));
      scSec.append(scList);
      sections.push(scSec);

      const sessSec = document.createElement('section');
      sessSec.className = 'drawer-section';
      const sessH = document.createElement('h3');
      sessH.textContent = `${t('admin.health_sessions', 'Aktif Tarayıcı Oturumu')} (${(data.sessions || []).length})`;
      sessSec.append(sessH);
      if (!(data.sessions || []).length) {
        const p = document.createElement('p');
        p.className = 'drawer-empty';
        p.textContent = t('admin.js_no_sessions', 'Aktif oturum yok.');
        sessSec.append(p);
      } else {
        const list = document.createElement('div');
        list.className = 'drawer-list';
        for (const s of data.sessions) {
          list.append(makeDrawerRow(
            `${s.client_type || 'web'} · ${s.ip || '–'}`,
            [makeTag(s.remember ? t('admin.session_remember', 'Kalıcı') : '12s')],
            `${s.device || t('admin.unknown_device', 'Bilinmeyen cihaz')} · ${t('admin.meta_last_seen', 'Son görülme')}: ${formatDate(s.last_seen)}`,
            [makeBtn(t('admin.btn_revoke_session', 'Oturumu Kapat'), 'btn-danger', () => runMemberSecurity(m.id, { action: 'revoke_session', session_id: s.session_id }, t('admin.js_session_revoked', 'Seçili oturum kapatıldı.')))],
          ));
        }
        sessSec.append(list);
      }
      sections.push(sessSec);

      const ipSec = document.createElement('section');
      ipSec.className = 'drawer-section';
      const ipH = document.createElement('h3');
      ipH.textContent = `${t('admin.member_trusted_ips', 'Güvenilir IP Adresleri')} (${(data.trusted_ips || []).length})`;
      ipSec.append(ipH);
      if (!(data.trusted_ips || []).length) {
        const p = document.createElement('p');
        p.className = 'drawer-empty';
        p.textContent = t('admin.js_no_trusted_ips', 'Kayıtlı güvenilir IP yok.');
        ipSec.append(p);
      } else {
        const list = document.createElement('div');
        list.className = 'drawer-list';
        for (const tip of data.trusted_ips) {
          list.append(makeDrawerRow(
            tip.ip,
            [],
            `${t('admin.meta_first', 'İlk')}: ${formatDate(tip.first_seen)} · ${t('admin.meta_last', 'Son')}: ${formatDate(tip.last_seen)}`,
            [makeBtn(t('admin.btn_untrust_ip', 'Güveni Kaldır'), 'btn-danger', () => runMemberSecurity(m.id, { action: 'untrust_ip', ip: tip.ip }, t('admin.js_ip_untrusted', '{ip} güvenilir listeden kaldırıldı.', { ip: tip.ip })))],
          ));
        }
        ipSec.append(list);
      }
      sections.push(ipSec);
    } else if (tab === 'history') {
      if ((data.live_jobs || []).length) {
        const ljSec = document.createElement('section');
        ljSec.className = 'drawer-section';
        const ljH = document.createElement('h3');
        ljH.textContent = `${t('admin.live_jobs_title', 'Bellekteki & Canlı İşler')} (${data.live_jobs.length})`;
        ljSec.append(ljH);
        const list = document.createElement('div');
        list.className = 'drawer-list';
        for (const lj of data.live_jobs) {
          list.append(makeDrawerRow(
            lj.title || t('admin.js_waiting_title', '(Başlık bekleniyor)'),
            [makeTag(lj.platform || '–'), makeTag(lj.status || '–', lj.status === 'error' ? 'is-err' : '')],
            `${lj.quality || lj.mode || 'video'} · ${formatBytes(lj.size)} · ${formatDate(lj.updated)}`,
            [],
            () => {
              const full = state.jobs.find((x) => x.id === lj.id) || { ...lj, owner: m.email, owner_id: m.id };
              openJobDetail(full);
            },
          ));
        }
        ljSec.append(list);
        sections.push(ljSec);
      }

      const dlSec = document.createElement('section');
      dlSec.className = 'drawer-section';
      const dlH = document.createElement('h3');
      dlH.textContent = `${t('admin.member_recent_downloads', 'Son İndirmeler')} (${(data.recent_downloads || []).length})`;
      dlSec.append(dlH);
      if (!(data.recent_downloads || []).length) {
        const p = document.createElement('p');
        p.className = 'drawer-empty';
        p.textContent = t('admin.js_no_member_downloads', 'Kayıtlı indirme geçmişi yok.');
        dlSec.append(p);
      } else {
        const list = document.createElement('div');
        list.className = 'drawer-list';
        for (const dl of data.recent_downloads.slice(0, 15)) {
          list.append(makeDrawerRow(
            dl.title || t('admin.js_media', 'Medya'),
            [makeTag(dl.platform || '–'), makeTag(dl.quality || dl.mode || 'video')],
            `${formatBytes(dl.size)} · ${formatDate(dl.downloaded)}`,
          ));
        }
        dlSec.append(list);
      }
      sections.push(dlSec);

      if ((data.recent_jobs || []).length) {
        const rjSec = document.createElement('section');
        rjSec.className = 'drawer-section';
        const rjH = document.createElement('h3');
        rjH.textContent = `${t('admin.member_recent_jobs', 'Son İşlem Kayıtları')} (${data.recent_jobs.length})`;
        rjSec.append(rjH);
        const list = document.createElement('div');
        list.className = 'drawer-list';
        for (const rj of data.recent_jobs.slice(0, 15)) {
          list.append(makeDrawerRow(
            `${rj.platform || '–'} · ${rj.mode || 'video'}`,
            [makeTag(rj.status || '–', rj.status === 'error' ? 'is-err' : rj.status === 'complete' ? 'is-ok' : '')],
            [formatBytes(rj.size), rj.elapsed != null ? formatDur(rj.elapsed) : null, formatDate(rj.created), rj.error || null].filter(Boolean).join(' · '),
          ));
        }
        rjSec.append(list);
        sections.push(rjSec);
      }
    } else if (tab === 'actions') {
      // Access & Plan Actions
      const accSec = document.createElement('section');
      accSec.className = 'drawer-section';
      const accH = document.createElement('h3');
      accH.textContent = t('admin.member_actions_access', 'Erişim & Plan');
      accSec.append(accH);
      const accList = document.createElement('div');
      accList.className = 'drawer-list';

      if (m.is_banned) {
        accList.append(makeDrawerRow(
          t('admin.js_btn_unban', 'Yasağı Kaldır'),
          [makeTag(t('admin.filter_banned', 'Yasaklı'), 'is-banned')],
          m.ban_reason || '',
          [makeBtn(t('admin.js_btn_unban', 'Yasağı Kaldır'), 'btn-primary', () => runMemberAction(m, 'unban').catch(() => {}))],
        ));
      } else if (!m.approved) {
        accList.append(makeDrawerRow(
          t('admin.js_badge_pending', 'Onay Bekliyor'),
          [makeTag(t('admin.filter_pending', 'Onay Bekleyen'), 'is-pending')],
          m.email,
          [makeBtn(t('admin.js_btn_approve', 'Onayla'), 'btn-primary', () => runMemberAction(m, 'approve').catch(() => {}))],
        ));
      } else {
        accList.append(makeDrawerRow(
          m.video_access ? t('admin.js_btn_revoke_access', 'Erişimi Kapat') : t('admin.js_btn_grant_access', 'Erişimi Aç'),
          [makeTag(m.video_access ? t('admin.status_active', 'Aktif') : t('admin.js_badge_blocked', 'Erişim Kapalı'), m.video_access ? 'is-ok' : 'is-blocked')],
          m.email,
          [makeBtn(m.video_access ? t('admin.js_btn_revoke_access', 'Erişimi Kapat') : t('admin.js_btn_grant_access', 'Erişimi Aç'), '', () => runMemberAction(m, m.video_access ? 'revoke' : 'grant').catch(() => {}))],
        ));
        accList.append(makeDrawerRow(
          m.is_vip ? t('admin.js_btn_revoke_vip', 'Linkten+ Al') : t('admin.js_btn_grant_vip', 'Linkten+ Ver'),
          [makeTag(m.is_vip ? 'Linkten+' : 'Linkten Free', m.is_vip ? 'is-plus' : '')],
          `${m.subscription_plan} (${m.subscription_status})`,
          [makeBtn(m.is_vip ? t('admin.js_btn_revoke_vip', 'Linkten+ Al') : t('admin.js_btn_grant_vip', 'Linkten+ Ver'), '', () => runMemberAction(m, m.is_vip ? 'revoke_vip' : 'grant_vip').catch(() => {}))],
        ));
      }
      accSec.append(accList);
      sections.push(accSec);

      // Security Actions
      const secSec = document.createElement('section');
      secSec.className = 'drawer-section';
      const secH = document.createElement('h3');
      secH.textContent = t('admin.member_actions_security', 'Güvenlik İşlemleri');
      secSec.append(secH);
      const secList = document.createElement('div');
      secList.className = 'drawer-list';
      secList.append(
        makeDrawerRow(
          t('admin.js_btn_revoke_sessions', 'Oturumları Kapat'),
          [],
          `${(data.sessions || []).length} ${t('admin.infra_sessions_unit', 'oturum')}`,
          [makeBtn(t('admin.js_btn_revoke_sessions', 'Oturumları Kapat'), '', () => runMemberAction(m, 'revoke_sessions').catch(() => {}))],
        ),
        makeDrawerRow(
          t('admin.js_btn_reset_pw', 'Şifre Sıfırla'),
          [],
          m.email,
          [makeBtn(t('admin.js_btn_reset_pw', 'Şifre Sıfırla'), '', () => openPwResetDialog(m))],
        ),
      );
      if (!m.is_banned) {
        secList.append(makeDrawerRow(
          t('admin.ban_title', 'Kullanıcıyı Yasakla'),
          [],
          m.email,
          [makeBtn(t('admin.js_btn_ban', 'Yasakla'), 'btn-danger', () => openBanDialog(m))],
        ));
      }
      secSec.append(secList);
      sections.push(secSec);

      // Danger Zone (Delete with two-click confirm)
      const dzSec = document.createElement('section');
      dzSec.className = 'drawer-section';
      const dzH = document.createElement('h3');
      dzH.textContent = t('admin.member_actions_danger', 'Tehlikeli Bölge');
      dzSec.append(dzH);
      const dzList = document.createElement('div');
      dzList.className = 'drawer-list';
      const delBtns = state.confirmingDeleteId === m.id
        ? [
          makeBtn(t('admin.js_btn_confirm_delete', 'Evet, Kalıcı Sil'), 'btn-danger', () => runMemberAction(m, 'delete').catch(() => {})),
          makeBtn(t('admin.js_btn_cancel', 'Vazgeç'), '', () => { state.confirmingDeleteId = null; renderMemberDrawerContent(); }),
        ]
        : [makeBtn(t('admin.js_btn_delete', 'Sil'), 'btn-danger', () => { state.confirmingDeleteId = m.id; renderMemberDrawerContent(); })];
      dzList.append(makeDrawerRow(
        t('admin.js_btn_delete', 'Sil'),
        [],
        t('admin.member_delete_desc', 'Üyeyi, tüm oturumlarını ve kayıtlarını kalıcı olarak siler.'),
        delBtns,
      ));
      dzSec.append(dzList);
      sections.push(dzSec);

      // Member Audit & Subscription Trail
      const audSec = document.createElement('section');
      audSec.className = 'drawer-section';
      const audH = document.createElement('h3');
      audH.textContent = t('admin.member_tab_audit', 'Denetim & Abonelik');
      audSec.append(audH);
      const events = [
        ...(data.recent_audit || []).map((a) => {
          const note = cleanAuditNote(a);
          const who = a.actor_email ? `${a.actor_email} → ${m.email}` : '';
          return {
            label: a.action,
            meta: [who, note].filter(Boolean).join(' · '),
            ts: a.created,
            badge: t('admin.badge_audit', 'Denetim'),
          };
        }),
        ...(data.subscription_events || []).map((s) => ({
          label: `${s.event_type} (${s.from_plan || '–'} → ${s.to_plan || '–'})`,
          meta: s.note || s.provider || '',
          ts: s.created,
          badge: t('admin.badge_plan', 'Plan'),
        })),
      ].sort((a, b) => (b.ts || 0) - (a.ts || 0)).slice(0, 20);
      if (!events.length) {
        const p = document.createElement('p');
        p.className = 'drawer-empty';
        p.textContent = t('admin.js_no_audit', 'Henüz denetim kaydı yok.');
        audSec.append(p);
      } else {
        const list = document.createElement('div');
        list.className = 'drawer-list';
        for (const ev of events) {
          list.append(makeDrawerRow(ev.label, [makeTag(ev.badge), makeTag(formatDate(ev.ts))], ev.meta));
        }
        audSec.append(list);
      }
      sections.push(audSec);
    }

    body.replaceChildren(...sections);
  }

  async function openMemberDetail(memberId, { preserveTab = false } = {}) {
    state.activeDetailMemberId = memberId;
    state.activeDetailData = null;
    state.confirmingDeleteId = null;
    if (!preserveTab) state.memberDrawerTab = 'summary';
    const dlg = $('memberDetailDialog');
    const body = $('memberDetailBody');
    $('memberDetailTitle').textContent = t('admin.loading_data', 'Veriler yükleniyor…');
    $('memberDetailSub').textContent = memberId;
    $('memberDetailBadges').replaceChildren();
    body.replaceChildren();
    for (const btn of document.querySelectorAll('#memberDrawerTabs .drawer-tab')) {
      btn.setAttribute('aria-selected', String(btn.dataset.mtab === state.memberDrawerTab));
    }
    if (!dlg.open) dlg.showModal();
    try {
      const data = await api(`api/admin/members/${encodeURIComponent(memberId)}`);
      state.activeDetailData = data;
      const m = data.member;
      $('memberDetailTitle').textContent = m.display_name ? `${m.display_name} (${m.email})` : m.email;
      $('memberDetailSub').textContent = `ID: ${m.id} · ${t('admin.meta_joined', 'Kayıt')}: ${formatDate(m.created)} · ${t('admin.meta_last_login', 'Son giriş')}: ${formatDate(m.last_login)}`;

      const badges = [];
      if (m.username) badges.push(makeTag('@' + m.username));
      if (m.is_admin) badges.push(makeTag('Admin', 'is-admin'));
      if (m.is_vip) badges.push(makeTag(`Linkten+ (${m.subscription_provider})`, 'is-plus'));
      if (m.two_factor_enabled) badges.push(makeTag('2FA', 'is-info'));
      if (data.oauth_providers?.length) badges.push(makeTag(`OAuth: ${data.oauth_providers.join(', ')}`, 'is-info'));
      if (m.email_verified) badges.push(makeTag(t('admin.sec_verified_email', 'E-posta Doğrulanmış'), 'is-ok'));
      if (m.is_banned) {
        badges.push(makeTag(
          m.ban_expires > 0 ? t('admin.js_badge_temp_ban', 'Süreli Yasaklı · {date}', { date: formatDate(m.ban_expires) }) : t('admin.js_badge_perm_ban', 'Kalıcı Yasaklı'),
          'is-banned',
        ));
      }
      $('memberDetailBadges').replaceChildren(...badges);
      renderMemberDrawerContent();
    } catch (err) {
      const p = document.createElement('p');
      p.className = 'form-err';
      p.textContent = err.message;
      body.replaceChildren(p);
    }
  }

  /* ======================= JOBS, SVG WATERFALL & LOG VIEWER ======================= */

  function buildWaterfallSection(timings) {
    const tm = timings || {};
    const stageDefs = [
      { keys: ['queue', 'queue_wait'], label: t('admin.wf_queue', 'Kuyruk'), cls: 'is-queue' },
      { keys: ['inspect'], label: t('admin.wf_inspect', 'İnceleme'), cls: 'is-inspect' },
      { keys: ['download', 'transfer_merge'], label: t('admin.wf_download', 'İndirme'), cls: 'is-download' },
      { keys: ['transcode', 'iphone_prepare', 'ffmpeg', 'convert'], label: t('admin.wf_transcode', 'Dönüştürme'), cls: 'is-transcode' },
      { keys: ['oci', 'oci_upload'], label: t('admin.wf_oci', 'OCI Yükleme'), cls: 'is-oci' },
    ];
    const usedKeys = new Set(['total', 'warp_rotations', 'output_cache_hit', 'metadata_cache_hit', 'prewarm_hit', 'remote_worker', 'refreshed_source']);
    const stages = [];
    for (const def of stageDefs) {
      let val = 0;
      let found = false;
      for (const k of def.keys) {
        usedKeys.add(k);
        if (typeof tm[k] === 'number' && Number.isFinite(tm[k]) && tm[k] > 0) {
          val += tm[k];
          found = true;
        }
      }
      if (found) stages.push({ label: def.label, dur: val, cls: def.cls });
    }
    for (const [k, v] of Object.entries(tm)) {
      if (usedKeys.has(k)) continue;
      if (typeof v === 'number' && Number.isFinite(v) && v > 0) {
        stages.push({ label: k, dur: v, cls: '' });
      }
    }

    const totalVal = (typeof tm.total === 'number' && tm.total > 0)
      ? tm.total
      : stages.reduce((a, b) => a + b.dur, 0);

    const flags = [];
    if (tm.output_cache_hit) flags.push(makeTag(t('admin.badge_cached', 'Önbellek'), 'is-ok'));
    if (tm.metadata_cache_hit) flags.push(makeTag(t('admin.badge_meta_cache', 'Meta Önbellek'), 'is-info'));
    if (tm.prewarm_hit) flags.push(makeTag(t('admin.badge_prewarm', 'Ön-Isıtma'), 'is-ok'));
    if (tm.remote_worker) flags.push(makeTag('AWS', 'is-info'));
    if (tm.warp_rotations > 0) flags.push(makeTag(`WARP ×${tm.warp_rotations}`, 'is-warn'));

    if (!stages.length && !totalVal && !flags.length) return null;

    const sec = document.createElement('section');
    sec.className = 'drawer-section';
    const head = document.createElement('div');
    head.className = 'drawer-section-head';
    const h3 = document.createElement('h3');
    h3.textContent = t('admin.job_waterfall_title', 'Aşama Zaman Çizelgesi');
    head.append(h3);
    if (flags.length) {
      const fWrap = document.createElement('div');
      fWrap.className = 'cell-inline';
      fWrap.append(...flags);
      head.append(fWrap);
    }
    sec.append(head);

    if (stages.length || totalVal > 0) {
      const wf = document.createElement('div');
      wf.className = 'waterfall';
      const denom = Math.max(0.001, totalVal, stages.reduce((a, b) => a + b.dur, 0));
      let cursor = 0;

      const appendWfRow = (label, startPct, widthPct, cls, durVal, isTotal = false) => {
        const row = document.createElement('div');
        row.className = 'wf-row' + (isTotal ? ' is-total' : '');
        const lbl = document.createElement('span');
        lbl.className = 'wf-label';
        lbl.textContent = label;
        const svg = svgEl('svg', {
          class: 'wf-svg',
          viewBox: '0 0 1000 10',
          preserveAspectRatio: 'none',
          'aria-hidden': 'true',
        });
        svg.append(svgEl('rect', { class: 'wf-bg', x: '0', y: '0', width: '1000', height: '10' }));
        svg.append(svgEl('rect', {
          class: `wf-bar ${cls}`.trim(),
          x: (startPct * 10).toFixed(1),
          y: '0',
          width: (widthPct * 10).toFixed(1),
          height: '10',
        }));
        const durEl = document.createElement('span');
        durEl.className = 'wf-dur';
        durEl.textContent = formatDur(durVal);
        row.append(lbl, svg, durEl);
        wf.append(row);
      };

      for (const s of stages) {
        const startPct = Math.min(96, (cursor / denom) * 100);
        const widthPct = Math.max(3, Math.min(100 - startPct, (s.dur / denom) * 100));
        cursor += s.dur;
        appendWfRow(s.label, startPct, widthPct, s.cls, s.dur);
      }
      if (totalVal > 0) {
        appendWfRow(t('admin.wf_total', 'Toplam'), 0, 100, 'is-total', totalVal, true);
      }
      sec.append(wf);
    }
    return sec;
  }

  function openJobDetail(j) {
    state.activeJobDetail = j;
    const dlg = $('jobDetailDialog');
    $('jobDetailTitle').textContent = j.title || t('admin.js_no_title', '(Başlık yok)');
    $('jobDetailSub').textContent = `ID: ${j.id || '–'} · ${t('admin.job_owner', 'Sahip')}: ${j.owner || '–'}`;

    const badges = [];
    if (j.platform) badges.push(makeTag(j.platform));
    if (j.worker) badges.push(makeTag(String(j.worker).toUpperCase(), j.worker === 'aws' ? 'is-info' : ''));
    if (j.status) badges.push(makeTag(j.status, j.status === 'error' ? 'is-err' : j.status === 'complete' || j.status === 'ready' ? 'is-ok' : ''));
    const cLbl = clientLabel(j.client, j.client_version);
    if (cLbl) badges.push(makeTag(cLbl, 'is-info'));
    if (j.cached) badges.push(makeTag(t('admin.badge_cached', 'Önbellek'), 'is-ok'));
    if (j.delivery === 'oci') badges.push(makeTag('OCI', 'is-plus'));
    else if (j.delivery === 'local') badges.push(makeTag(t('admin.delivery_local_short', 'Yerel')));
    if (j.error_code) badges.push(makeTag(j.error_code, 'is-err'));
    $('jobDetailBadges').replaceChildren(...badges);

    const body = $('jobDetailBody');
    const sections = [];

    const metaSec = document.createElement('section');
    metaSec.className = 'drawer-section';
    const grid = document.createElement('div');
    grid.className = 'kv-grid';
    const opts = j.options || {};
    const optsStr = Object.entries(opts).map(([k, v]) => `${k}=${v}`).join(', ') || t('admin.sort_default', 'Varsayılan');
    grid.append(
      makeKV(t('admin.job_kv_status', 'Durum / Faz'), `${j.status || '–'} (${j.phase || '–'}) · ${Math.round(j.progress || 0)}%`),
      makeKV(t('admin.job_kv_worker', 'İşçi / Platform'), `${String(j.worker || 'oracle').toUpperCase()} · ${j.platform || '–'}`),
      makeKV(t('admin.job_kv_client', 'İstemci / Teslimat'), `${cLbl || '–'} · ${j.delivery || '–'}${j.cached ? ' (' + t('admin.badge_cached', 'Önbellek') + ')' : ''}`),
      makeKV(t('admin.job_kv_media', 'Tür / Kalite / Boyut'), `${j.media_type || j.mode || 'video'} · ${j.quality || '–'} · ${formatBytes(j.size)}`),
      makeKV(t('admin.job_kv_times', 'Oluşturma / Güncelleme'), `${formatDate(j.created)} / ${formatDate(j.updated)}`),
      makeKV(t('admin.job_kv_options', 'Seçenekler'), optsStr),
    );
    if (j.url) grid.append(makeKV(t('admin.job_kv_url', 'Kaynak URL'), j.url, { mono: true, full: true }));
    if (j.error || j.error_kind || j.error_code) {
      const errLabel = [j.error_kind, j.error_code].filter(Boolean).join(' · ');
      grid.append(makeKV(
        errLabel ? `${t('admin.job_kv_error', 'Hata')} (${errLabel})` : t('admin.job_kv_error', 'Hata'),
        j.error || '–',
        { full: true },
      ));
    }
    metaSec.append(grid);
    sections.push(metaSec);

    const wfSec = buildWaterfallSection(j.timings);
    if (wfSec) sections.push(wfSec);

    if (j.id) {
      const logSec = document.createElement('section');
      logSec.className = 'drawer-section';
      const logHead = document.createElement('div');
      logHead.className = 'drawer-section-head';
      const logTitle = document.createElement('h3');
      logTitle.textContent = t('admin.job_log_title', 'İşlem Logu');
      const logActions = document.createElement('div');
      logActions.className = 'cell-actions';
      const logOut = document.createElement('div');

      if (j.has_log === false) {
        const hint = document.createElement('p');
        hint.className = 'drawer-empty';
        hint.textContent = t('admin.job_log_unavailable', 'Bu işlem için kayıtlı log dosyası yok.');
        logHead.append(logTitle);
        logSec.append(logHead, hint);
      } else {
        const loadBtn = makeBtn(t('admin.btn_show_job_log', 'İşlem Logunu Göster'), '', async () => {
          loadBtn.disabled = true;
          loadBtn.textContent = t('admin.loading_data', 'Veriler yükleniyor…');
          try {
            const res = await api(`api/admin/jobs/${encodeURIComponent(j.id)}/log`);
            const lines = Array.isArray(res.lines) ? res.lines : (typeof res.lines === 'string' ? res.lines.split('\n') : []);
            const text = lines.join('\n');
            if (!text.trim()) {
              const empty = document.createElement('p');
              empty.className = 'drawer-empty';
              empty.textContent = t('admin.job_log_empty', 'Log dosyası boş.');
              logOut.replaceChildren(empty);
            } else {
              const pre = document.createElement('pre');
              pre.className = 'log-pre';
              pre.textContent = text;
              const meta = document.createElement('p');
              meta.className = 'drawer-empty';
              meta.textContent = t('admin.job_log_meta', '{count} satır{trunc}', {
                count: lines.length,
                trunc: res.truncated ? ` · ${t('admin.job_log_truncated', 'kırpıldı')}` : '',
              });
              const copyBtn = makeBtn(t('common.copy', 'Kopyala'), '', async () => {
                try {
                  await navigator.clipboard.writeText(text);
                  copyBtn.textContent = t('js.copied', 'Kopyalandı');
                  setTimeout(() => { copyBtn.textContent = t('common.copy', 'Kopyala'); }, 1500);
                } catch {}
              });
              logActions.replaceChildren(loadBtn, copyBtn);
              logOut.replaceChildren(meta, pre);
            }
            loadBtn.textContent = t('common.refresh', 'Yenile');
          } catch (err) {
            const errP = document.createElement('p');
            errP.className = 'form-err';
            errP.textContent = err.message;
            logOut.replaceChildren(errP);
            loadBtn.textContent = t('admin.btn_show_job_log', 'İşlem Logunu Göster');
          } finally {
            loadBtn.disabled = false;
          }
        });
        logActions.append(loadBtn);
        logHead.append(logTitle, logActions);
        logSec.append(logHead, logOut);
      }
      sections.push(logSec);
    }

    body.replaceChildren(...sections);
    if (!dlg.open) dlg.showModal();
  }

  function renderJobs() {
    if ($('jobsTabCountLive')) $('jobsTabCountLive').textContent = state.jobs.length ? String(state.jobs.length) : '';
    const q = ($('jobSearchInput')?.value || '').trim().toLowerCase();
    const stFilter = state.jobStatusFilter;
    const clFilter = state.jobClientFilter;
    const filtered = state.jobs.filter((j) => {
      const hay = `${j.title || ''} ${j.owner || ''} ${j.platform || ''} ${j.error || ''} ${j.error_code || ''} ${j.id || ''} ${j.client || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
      if (stFilter === 'active') {
        if (!['queued', 'inspecting', 'downloading', 'cancelling'].includes(j.status)) return false;
      } else if (stFilter !== 'all' && j.status !== stFilter) {
        return false;
      }
      if (clFilter !== 'all') {
        const c = String(j.client || '').toLowerCase();
        const isGuest = c === 'guest' || String(j.owner || '').toLowerCase().startsWith('misafir') || String(j.owner || '').toLowerCase().startsWith('guest');
        if (clFilter === 'guest') { if (!isGuest) return false; }
        else if (clFilter === 'shortcut') { if (c !== 'shortcut' && c !== 'ios_shortcut') return false; }
        else if (clFilter === 'extension') { if (c !== 'extension' && c !== 'chrome_extension') return false; }
        else if (clFilter === 'web') { if (c !== 'web' && !(c === '' && !isGuest)) return false; }
      }
      return true;
    });

    if ($('liveJobsCount')) $('liveJobsCount').textContent = `${filtered.length} / ${state.jobs.length}`;
    const tbody = $('liveJobsBody');
    if (!tbody) return;
    if (!filtered.length) {
      tbody.replaceChildren(makeEmptyRow(6, t('admin.js_no_live_jobs', 'Bellekte aktif veya yakın tarihli işlem yok.')));
      return;
    }

    tbody.replaceChildren(...filtered.map((j) => {
      const tr = document.createElement('tr');
      tr.className = 'is-clickable';
      tr.addEventListener('click', (e) => {
        if (e.target.closest('button, a')) return;
        openJobDetail(j);
      });

      // Col 1: Title + platform / delivery tags
      const tdTitle = document.createElement('td');
      const tMain = document.createElement('span');
      tMain.className = 'cell-primary';
      tMain.textContent = j.title || t('admin.js_waiting_title', '(Başlık bekleniyor)');
      const tags = document.createElement('div');
      tags.className = 'cell-inline cell-sub';
      tags.append(
        makeTag(j.platform || '–'),
        makeTag(`${j.mode === 'audio' ? t('admin.js_mode_audio', 'Ses') : 'Video'}${j.quality ? ' ' + j.quality : ''}`),
      );
      if (j.worker === 'aws') tags.append(makeTag('AWS', 'is-info'));
      if (j.cached) tags.append(makeTag(t('admin.badge_cached', 'Önbellek'), 'is-ok'));
      if (j.delivery === 'oci') tags.append(makeTag('OCI', 'is-plus'));
      tdTitle.append(tMain, tags);
      if (j.error) {
        const errSpan = document.createElement('span');
        errSpan.className = 'cell-sub cell-err';
        errSpan.textContent = j.error;
        tdTitle.append(errSpan);
      }

      // Col 2: Owner / Client
      const tdOwn = document.createElement('td');
      const oMain = document.createElement('span');
      oMain.className = 'cell-primary';
      oMain.textContent = j.owner || '–';
      tdOwn.append(oMain);
      const cLbl = clientLabel(j.client, j.client_version);
      if (cLbl) {
        const oSub = document.createElement('span');
        oSub.className = 'cell-sub';
        oSub.textContent = cLbl;
        tdOwn.append(oSub);
      }

      // Col 3: Status
      const tdSt = document.createElement('td');
      const stWrap = document.createElement('span');
      stWrap.className = 'cell-inline';
      const stTone = j.status === 'error' ? 'err' : (j.status === 'complete' || j.status === 'ready') ? 'ok' : ['downloading', 'inspecting', 'queued'].includes(j.status) ? 'info' : 'muted';
      const pct = ['downloading', 'inspecting'].includes(j.status) ? ` ${Math.round(j.progress || 0)}%` : '';
      stWrap.append(
        makeStatusDot(stTone),
        makeTag(`${j.status || '–'}${pct}`, stTone === 'err' ? 'is-err' : stTone === 'ok' ? 'is-ok' : stTone === 'info' ? 'is-info' : ''),
      );
      tdSt.append(stWrap);

      // Col 4: Size
      const tdSz = document.createElement('td');
      tdSz.className = 'col-num';
      tdSz.textContent = formatBytes(j.size);

      // Col 5: Updated
      const tdUp = document.createElement('td');
      tdUp.className = 'col-num cell-muted';
      tdUp.textContent = formatDate(j.updated);

      // Col 6: Actions
      const tdAct = document.createElement('td');
      tdAct.className = 'col-num';
      const actWrap = document.createElement('div');
      actWrap.className = 'cell-actions';
      actWrap.append(makeBtn(t('admin.btn_detail', 'Detay'), '', () => openJobDetail(j)));
      if (['queued', 'inspecting', 'downloading', 'ready'].includes(j.status)) {
        actWrap.append(makeBtn(t('admin.js_btn_cancel_job', 'İptal Et'), 'btn-danger', async () => {
          try {
            await api(`api/admin/jobs/${encodeURIComponent(j.id)}/cancel`, { method: 'POST', body: {} });
            showNotice(t('admin.js_job_cancel_sent', 'İşlem iptal isteği gönderildi ({id}).', { id: j.id.slice(0, 8) }), 'ok');
            await loadAll();
          } catch (e) { showNotice(e.message, 'error'); }
        }));
      }
      tdAct.append(actWrap);

      tr.append(tdTitle, tdOwn, tdSt, tdSz, tdUp, tdAct);
      return tr;
    }));
  }

  function renderShares() {
    if ($('jobsTabCountShares')) $('jobsTabCountShares').textContent = state.shares.length ? String(state.shares.length) : '';
    if ($('activeSharesCount')) $('activeSharesCount').textContent = t('admin.js_active_links_count', '{count} aktif link', { count: state.shares.length });
    const tbody = $('activeSharesBody');
    if (!tbody) return;
    if (!state.shares.length) {
      tbody.replaceChildren(makeEmptyRow(5, t('admin.js_no_active_shares', 'Şu anda aktif 24 saatlik paylaşım bağlantısı yok.')));
      return;
    }

    tbody.replaceChildren(...state.shares.map((s) => {
      const tr = document.createElement('tr');
      const tdT = document.createElement('td');
      const titleEl = document.createElement('span');
      titleEl.className = 'cell-primary';
      titleEl.textContent = s.title || t('admin.js_shared_file', 'Paylaşılan dosya');
      const subEl = document.createElement('div');
      subEl.className = 'cell-inline cell-sub';
      subEl.append(makeTag(`${s.platform || t('admin.js_media', 'Medya')} · ${String(s.ext || 'mp4').toUpperCase()}`));
      tdT.append(titleEl, subEl);

      const tdO = document.createElement('td');
      tdO.textContent = s.owner_label || '–';

      const tdS = document.createElement('td');
      tdS.className = 'col-num';
      tdS.textContent = formatBytes(s.size);

      const tdE = document.createElement('td');
      tdE.className = 'col-num cell-muted';
      tdE.textContent = formatDate(s.expires_at);

      const tdA = document.createElement('td');
      tdA.className = 'col-num';
      const act = document.createElement('div');
      act.className = 'cell-actions';
      const shareRel = `s/${encodeURIComponent(s.token)}`;
      const copyBtn = makeBtn(t('admin.btn_copy_link', 'Linki Kopyala'), '', async () => {
        try {
          const fullUrl = new URL(shareRel, location.href).href;
          await navigator.clipboard.writeText(fullUrl);
          copyBtn.textContent = t('js.copied', 'Kopyalandı');
          showNotice(t('admin.js_share_copied', 'Paylaşım bağlantısı kopyalandı.'), 'ok');
          setTimeout(() => { copyBtn.textContent = t('admin.btn_copy_link', 'Linki Kopyala'); }, 1500);
        } catch {}
      });
      const openLink = document.createElement('a');
      openLink.className = 'btn btn-subtle btn-xs';
      openLink.href = shareRel;
      openLink.target = '_blank';
      openLink.rel = 'noopener';
      openLink.textContent = t('admin.js_btn_open', 'Aç');
      const revBtn = makeBtn(t('admin.js_btn_cancel_job', 'İptal Et'), 'btn-danger', async () => {
        try {
          await api(`api/admin/shares/${encodeURIComponent(s.token)}`, { method: 'DELETE' });
          showNotice(t('admin.js_share_revoked', 'Paylaşım bağlantısı iptal edildi.'), 'ok');
          await loadAll();
        } catch (e) { showNotice(e.message, 'error'); }
      });
      act.append(copyBtn, openLink, revBtn);
      tdA.append(act);

      tr.append(tdT, tdO, tdS, tdE, tdA);
      return tr;
    }));
  }

  function renderRecentDownloads(rows) {
    if ($('jobsTabCountRecent')) $('jobsTabCountRecent').textContent = rows.length ? String(rows.length) : '';
    const tbody = $('recentDownloadsBody');
    if (!tbody) return;
    if (!rows.length) {
      tbody.replaceChildren(makeEmptyRow(6, t('admin.js_no_recent_downloads', 'Henüz kayıtlı tamamlanan indirme yok.')));
      return;
    }
    tbody.replaceChildren(...rows.map((r) => {
      const tr = document.createElement('tr');
      const tdT = document.createElement('td');
      const titleEl = document.createElement('span');
      titleEl.className = 'cell-primary';
      titleEl.textContent = r.title || t('admin.js_media', 'Medya');
      tdT.append(titleEl);

      const tdP = document.createElement('td');
      const pWrap = document.createElement('span');
      pWrap.className = 'cell-inline';
      pWrap.append(makeTag(r.platform || '–'), makeTag(r.quality || r.mode || 'video'));
      tdP.append(pWrap);

      const tdM = document.createElement('td');
      tdM.textContent = r.email || t('admin.js_member_deleted', '(Üye silinmiş)');

      const tdS = document.createElement('td');
      tdS.className = 'col-num';
      tdS.textContent = formatBytes(r.size);

      const tdD = document.createElement('td');
      tdD.className = 'col-num cell-muted';
      tdD.textContent = formatDate(r.downloaded);

      const tdA = document.createElement('td');
      tdA.className = 'col-num';
      if (r.member_id) {
        const act = document.createElement('div');
        act.className = 'cell-actions';
        act.append(makeBtn(t('admin.btn_member', 'Üye'), '', () => openMemberDetail(r.member_id)));
        tdA.append(act);
      }

      tr.append(tdT, tdP, tdM, tdS, tdD, tdA);
      return tr;
    }));
  }

  function openSampleJobFromError(jobId, fallbackObj) {
    const existing = state.jobs.find((x) => x.id === jobId);
    openJobDetail(existing || fallbackObj);
  }

  function renderErrors() {
    const d = state.overview;
    const thead = $('errorsTableHead');
    const tbody = $('recentErrorsBody');
    if (!d || !thead || !tbody) return;
    const mode = state.errorRadarMode;
    const groups = d.error_groups || [];
    const errors = d.recent_errors || [];

    if ($('jobsTabCountErrors')) {
      const count = groups.length || errors.length;
      $('jobsTabCountErrors').textContent = count ? String(count) : '';
    }
    if ($('errorRadarSub')) {
      $('errorRadarSub').textContent = mode === 'grouped'
        ? t('admin.error_radar_grouped_sub', 'Platform ve hata koduna göre gruplanmış')
        : t('admin.recent_errors_subtitle', 'Son 30 başarısız işlem');
    }

    const headTr = document.createElement('tr');
    if (mode === 'grouped') {
      const cols = [
        { label: t('admin.col_platform', 'Platform') },
        { label: t('admin.col_error', 'Hata') },
        { label: t('admin.period_24h', '24s'), num: true },
        { label: t('admin.period_7d', '7g'), num: true },
        { label: t('admin.col_updated', 'Zaman'), num: true },
        { label: t('admin.col_actions', 'İşlem'), num: true },
      ];
      for (const c of cols) {
        const th = document.createElement('th');
        if (c.num) th.className = 'col-num';
        th.textContent = c.label;
        headTr.append(th);
      }
      thead.replaceChildren(headTr);

      if (!groups.length) {
        tbody.replaceChildren(makeEmptyRow(6, t('admin.js_no_error_groups', 'Son 7 günde gruplanmış hata kaydı yok.')));
        return;
      }

      tbody.replaceChildren(...groups.map((g) => {
        const tr = document.createElement('tr');
        const inspectSample = () => openSampleJobFromError(g.sample_job_id, {
          id: g.sample_job_id,
          title: g.error_key || t('admin.job_filter_error', 'Hata'),
          platform: g.platform || '–',
          status: 'error',
          error: g.sample_error || '',
          error_code: g.error_key || '',
          owner: '–',
          updated: g.last_seen,
          created: g.last_seen,
        });
        if (g.sample_job_id) {
          tr.className = 'is-clickable';
          tr.addEventListener('click', (e) => {
            if (e.target.closest('button, a')) return;
            inspectSample();
          });
        }
        const tdP = document.createElement('td');
        tdP.append(makeTag(g.platform || '–'));

        const tdE = document.createElement('td');
        const eKey = document.createElement('span');
        eKey.className = 'cell-primary mono';
        eKey.textContent = g.error_key || t('admin.js_unknown_error', 'Bilinmeyen hata');
        tdE.append(eKey);
        if (g.sample_error) {
          const eSub = document.createElement('span');
          eSub.className = 'cell-sub';
          eSub.textContent = g.sample_error;
          tdE.append(eSub);
        }

        const td24 = document.createElement('td');
        td24.className = 'col-num' + ((g.count_24h || 0) > 0 ? ' cell-err' : ' cell-muted');
        td24.textContent = String(g.count_24h || 0);

        const td7 = document.createElement('td');
        td7.className = 'col-num cell-warn';
        td7.textContent = String(g.count_7d || 0);

        const tdT = document.createElement('td');
        tdT.className = 'col-num cell-muted';
        tdT.textContent = formatDate(g.last_seen);

        const tdA = document.createElement('td');
        tdA.className = 'col-num';
        if (g.sample_job_id) {
          const act = document.createElement('div');
          act.className = 'cell-actions';
          act.append(makeBtn(t('admin.btn_inspect_sample', 'Örnek İş'), '', inspectSample));
          tdA.append(act);
        }

        tr.append(tdP, tdE, td24, td7, tdT, tdA);
        return tr;
      }));
      return;
    }

    // Stream mode
    const streamCols = [
      { label: t('admin.col_platform', 'Platform') },
      { label: t('admin.col_member', 'Üye') },
      { label: t('admin.col_error', 'Hata') },
      { label: t('admin.col_updated', 'Zaman'), num: true },
      { label: t('admin.col_actions', 'İşlem'), num: true },
    ];
    for (const c of streamCols) {
      const th = document.createElement('th');
      if (c.num) th.className = 'col-num';
      th.textContent = c.label;
      headTr.append(th);
    }
    thead.replaceChildren(headTr);

    if (!errors.length) {
      tbody.replaceChildren(makeEmptyRow(5, t('admin.js_no_recent_errors', 'Kayıtlı son hata yok.')));
      return;
    }

    tbody.replaceChildren(...errors.map((e) => {
      const tr = document.createElement('tr');
      const tdP = document.createElement('td');
      tdP.append(makeTag(e.platform || '–'));

      const tdM = document.createElement('td');
      tdM.textContent = e.email || t('admin.js_member_deleted', '(Üye silinmiş)');

      const tdE = document.createElement('td');
      tdE.className = 'cell-err';
      tdE.textContent = e.error || t('admin.js_unknown_error', 'Bilinmeyen hata');

      const tdT = document.createElement('td');
      tdT.className = 'col-num cell-muted';
      tdT.textContent = formatDate(e.created);

      const tdA = document.createElement('td');
      tdA.className = 'col-num';
      const act = document.createElement('div');
      act.className = 'cell-actions';
      if (e.job_id) {
        act.append(makeBtn(t('admin.btn_detail', 'Detay'), '', () => openSampleJobFromError(e.job_id, {
          id: e.job_id,
          title: `${e.platform || '–'} (${t('admin.job_filter_error', 'Hata')})`,
          platform: e.platform || '–',
          mode: e.mode || 'video',
          status: 'error',
          error: e.error || '',
          owner: e.email || '–',
          owner_id: e.member_id || null,
          created: e.created,
          updated: e.created,
        })));
      }
      if (e.member_id) {
        act.append(makeBtn(t('admin.btn_member', 'Üye'), '', () => openMemberDetail(e.member_id)));
      }
      if (act.childNodes.length) tdA.append(act);

      tr.append(tdP, tdM, tdE, tdT, tdA);
      return tr;
    }));
  }

  /* ======================= AUDIT TIMELINE LEDGER ======================= */

  function renderAuditList(rows) {
    const tbody = $('auditTableBody');
    if (!tbody) return;
    const q = ($('auditSearchInput')?.value || '').trim().toLowerCase();
    const af = state.auditFilter;
    const filtered = (rows || []).filter((r) => {
      const act = String(r.action || '').toLowerCase();
      const hay = `${act} ${r.actor_email || ''} ${r.email || ''} ${r.note || ''} ${r.detail || ''} ${r.member_id || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
      if (af === 'admin') return act.startsWith('admin-') || act.includes('grant') || act.includes('revoke') || act.includes('ban') || act.includes('approve');
      if (af === 'security') return act.includes('2fa') || act.includes('totp') || act.includes('security') || act.includes('password') || act.includes('session') || act.includes('ip');
      if (af === 'subscription') return act.includes('subscription') || act.includes('vip') || act.includes('plus');
      if (af === 'oauth') return act.includes('oauth') || act.includes('create') || act.includes('register');
      return true;
    });

    if ($('tabBadgeAudit')) $('tabBadgeAudit').textContent = rows?.length ? String(rows.length) : '';
    if (!filtered.length) {
      tbody.replaceChildren(makeEmptyRow(4, t('admin.js_no_audit', 'Henüz denetim kaydı yok.')));
      return;
    }

    tbody.replaceChildren(...filtered.map((r) => {
      const tr = document.createElement('tr');
      const tdEv = document.createElement('td');
      const evSpan = document.createElement('span');
      evSpan.className = 'cell-primary mono';
      evSpan.textContent = r.action;
      tdEv.append(evSpan);

      const tdWho = document.createElement('td');
      const target = r.email || r.member_id || '–';
      const who = r.actor_email ? `${r.actor_email} → ${target}` : target;
      const whoEl = document.createElement('span');
      whoEl.className = 'cell-primary';
      whoEl.textContent = who;
      tdWho.append(whoEl);
      const note = cleanAuditNote(r);
      if (note) {
        const noteEl = document.createElement('span');
        noteEl.className = 'cell-sub';
        noteEl.textContent = note;
        tdWho.append(noteEl);
      }

      const tdT = document.createElement('td');
      tdT.className = 'col-num cell-muted';
      tdT.textContent = formatDate(r.created);

      const tdA = document.createElement('td');
      tdA.className = 'col-num';
      if (r.member_id) {
        const act = document.createElement('div');
        act.className = 'cell-actions';
        act.append(makeBtn(t('admin.btn_member', 'Üye'), '', () => openMemberDetail(r.member_id)));
        tdA.append(act);
      }

      tr.append(tdEv, tdWho, tdT, tdA);
      return tr;
    }));
  }

  /* ======================= GLOBAL QUICK SEARCH PALETTE (Ctrl+K / /) ======================= */

  function closeSearchPalette() {
    const dlg = $('adminSearchDialog');
    if (dlg?.open) dlg.close();
  }

  function updatePaletteSelection() {
    const items = $('globalSearchResults')?.querySelectorAll('.palette-item') || [];
    items.forEach((btn, idx) => {
      const focused = idx === state.paletteIndex;
      btn.classList.toggle('is-focused', focused);
      btn.setAttribute('aria-selected', String(focused));
      if (focused) btn.scrollIntoView({ block: 'nearest' });
    });
  }

  function renderPaletteGroups(groups, metaText) {
    const box = $('globalSearchResults');
    const meta = $('globalSearchMeta');
    if (!box) return;
    if (meta) meta.textContent = metaText || '';
    state.paletteItems = [];
    state.paletteIndex = -1;

    const nodes = [];
    for (const grp of groups) {
      if (!grp.items.length) continue;
      const sec = document.createElement('div');
      sec.className = 'palette-group';
      const h = document.createElement('div');
      h.className = 'palette-group-title';
      h.textContent = grp.title;
      sec.append(h);
      for (const item of grp.items) {
        const idx = state.paletteItems.length;
        state.paletteItems.push(item);
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'palette-item';
        btn.setAttribute('role', 'option');
        btn.setAttribute('aria-selected', 'false');
        const main = document.createElement('div');
        main.className = 'palette-item-main';
        const st = document.createElement('strong');
        st.textContent = item.title;
        main.append(st);
        if (item.sub) {
          const sp = document.createElement('span');
          sp.textContent = item.sub;
          main.append(sp);
        }
        btn.append(main);
        if (item.badge) btn.append(makeTag(item.badge, item.badgeCls || ''));
        btn.addEventListener('pointerenter', () => {
          state.paletteIndex = idx;
          updatePaletteSelection();
        });
        btn.addEventListener('click', () => {
          closeSearchPalette();
          item.onSelect();
        });
        sec.append(btn);
      }
      nodes.push(sec);
    }

    if (!nodes.length) {
      const p = document.createElement('p');
      p.className = 'palette-empty';
      p.textContent = t('admin.search_empty', 'Eşleşen sonuç bulunamadı.');
      box.replaceChildren(p);
      return;
    }

    box.replaceChildren(...nodes);
    state.paletteIndex = 0;
    updatePaletteSelection();
  }

  function renderPaletteQuickJump() {
    renderPaletteGroups([
      {
        title: t('admin.search_quick_jump', 'Hızlı Geçiş'),
        items: [
          { title: t('admin.tab_overview', 'Genel Bakış'), sub: '#overview', badge: 'Tab', onSelect: () => switchTab('overview') },
          { title: t('admin.tab_infra', 'Altyapı & Sağlık'), sub: '#infra', badge: 'Tab', onSelect: () => switchTab('infra') },
          { title: t('admin.tab_jobs_v2', 'İşler & Hatalar'), sub: '#jobs', badge: 'Tab', onSelect: () => switchTab('jobs') },
          { title: t('admin.tab_members_v2', 'Üyeler & Güvenlik'), sub: '#members', badge: 'Tab', onSelect: () => switchTab('members') },
          { title: t('admin.tab_audit', 'Denetim & Bakım'), sub: '#audit', badge: 'Tab', onSelect: () => switchTab('audit') },
          { title: t('admin.maint_mode_cmd', 'Site Bakım Modu (Aç / Kapat)'), sub: '#audit', badge: '503', onSelect: () => { switchTab('audit'); $('btnMaintModeToggle')?.focus(); } },
        ],
      },
    ], '');
  }

  let paletteTimer = null;
  async function runGlobalSearch(rawQuery) {
    const q = (rawQuery || '').trim();
    if (!q) {
      if (state.paletteAbort) state.paletteAbort.abort();
      renderPaletteQuickJump();
      return;
    }
    if (state.paletteAbort) state.paletteAbort.abort();
    const ctrl = new AbortController();
    state.paletteAbort = ctrl;
    const seq = ++state.paletteSeq;
    $('globalSearchMeta').textContent = t('admin.search_searching', 'Aranıyor…');

    try {
      const res = await api(`api/admin/search?q=${encodeURIComponent(q)}`, { signal: ctrl.signal });
      if (seq !== state.paletteSeq) return;
      const members = Array.isArray(res.members) ? res.members : [];
      const jobs = Array.isArray(res.jobs) ? res.jobs : [];
      const audit = Array.isArray(res.audit) ? res.audit : [];
      const shares = Array.isArray(res.shares) ? res.shares : [];
      const total = members.length + jobs.length + audit.length + shares.length;

      renderPaletteGroups([
        {
          title: t('admin.kpi_members', 'Üyeler'),
          items: members.slice(0, 8).map((m) => ({
            title: m.display_name ? `${m.display_name} (${m.email})` : (m.email || m.id),
            sub: [m.username ? '@' + m.username : null, m.is_vip ? 'Linkten+' : null, m.is_banned ? t('admin.filter_banned', 'Yasaklı') : null].filter(Boolean).join(' · ') || m.id,
            badge: m.is_admin ? 'Admin' : m.is_vip ? 'Linkten+' : t('admin.btn_member', 'Üye'),
            badgeCls: m.is_admin ? 'is-admin' : m.is_vip ? 'is-plus' : '',
            onSelect: () => {
              switchTab('members');
              switchMembersView('list');
              openMemberDetail(m.id);
            },
          })),
        },
        {
          title: t('admin.daily_metric_jobs', 'İşlemler'),
          items: jobs.slice(0, 8).map((j) => ({
            title: j.title || j.id,
            sub: [j.platform, j.owner, formatDate(j.updated || j.created)].filter(Boolean).join(' · '),
            badge: j.status || '–',
            badgeCls: j.status === 'error' ? 'is-err' : j.status === 'complete' || j.status === 'ready' ? 'is-ok' : '',
            onSelect: () => {
              switchTab('jobs');
              switchJobsView('live');
              const live = state.jobs.find((x) => x.id === j.id);
              openJobDetail(live || j);
            },
          })),
        },
        {
          title: t('admin.audit_title', 'Son Denetim Kayıtları'),
          items: audit.slice(0, 6).map((a) => ({
            title: a.action || 'audit',
            sub: [a.actor_email ? `${a.actor_email} → ${a.email || a.member_id || '–'}` : (a.email || a.member_id), cleanAuditNote(a)].filter(Boolean).join(' · '),
            badge: formatDate(a.created),
            onSelect: () => {
              switchTab('audit');
              if ($('auditSearchInput')) {
                $('auditSearchInput').value = a.email || a.action || q;
                renderAuditList(state.overview?.recent_audit || []);
              }
            },
          })),
        },
        {
          title: t('admin.active_shares_title', 'Aktif 24s Paylaşımlar'),
          items: shares.slice(0, 6).map((s) => ({
            title: s.title || s.token,
            sub: [s.platform, s.owner_label || s.owner, s.expires || s.expires_at ? formatDate(s.expires || s.expires_at) : (s.size ? formatBytes(s.size) : null)].filter(Boolean).join(' · '),
            badge: s.ext ? String(s.ext).toUpperCase() : '24s',
            onSelect: () => {
              switchTab('jobs');
              switchJobsView('shares');
            },
          })),
        },
      ], t('admin.search_count', '{count} sonuç', { count: total }));
    } catch (err) {
      if (err.name === 'AbortError') return;
      $('globalSearchMeta').textContent = err.message;
    }
  }

  function openSearchPalette() {
    const dlg = $('adminSearchDialog');
    if (!dlg) return;
    if (!dlg.open) dlg.showModal();
    const input = $('globalSearchInput');
    if (input) {
      input.value = '';
      input.focus();
    }
    renderPaletteQuickJump();
  }

  /* ======================= MODALS ======================= */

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

  /* ======================= DATA LOADING ======================= */

  let inFlightLoad = false;
  let pendingLoad = null;

  async function loadTabData(tab) {
    const tz = new Date().getTimezoneOffset();
    if (tab === 'members') {
      const [overviewRes, membersRes] = await Promise.all([
        api(`api/admin/overview?tz=${encodeURIComponent(tz)}`),
        api('api/admin/members'),
      ]);
      state.overview = overviewRes;
      state.members = membersRes.members || [];
      renderOverview();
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
    if (!state.lastSyncAt || !$('adminSyncMeta')) return;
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
        const reqs = [api(`api/admin/overview?tz=${encodeURIComponent(tz)}`)];
        if (state.tab === 'members') reqs.push(api('api/admin/members'));
        else if (state.tab === 'jobs') {
          reqs.push(api('api/admin/jobs'));
          reqs.push(api('api/admin/shares'));
        } else if (state.tab === 'audit') {
          reqs.push(api('api/admin/shares'));
        }
        const results = await Promise.all(reqs);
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

  /* ======================= EVENT BINDINGS ======================= */

  const isMac = /mac|iphone|ipad/i.test(navigator.platform || navigator.userAgent || '');
  if ($('adminSearchKbd')) $('adminSearchKbd').textContent = isMac ? '⌘K' : 'Ctrl K';

  // Mobile sidebar drawer toggles
  $('sidebarMenuBtn')?.addEventListener('click', () => {
    const isOpen = $('adminSidebar')?.classList.contains('is-open');
    setSidebarOpen(!isOpen);
  });
  $('sidebarCloseBtn')?.addEventListener('click', () => setSidebarOpen(false));
  $('sidebarBackdrop')?.addEventListener('click', () => setSidebarOpen(false));
  $('sidebarBrandLink')?.addEventListener('click', (e) => {
    e.preventDefault();
    switchTab('overview');
  });

  // Sidebar tab navigation + keyboard arrows
  const adminTabs = Array.from(document.querySelectorAll('.admin-tab'));
  adminTabs.forEach((btn) => {
    btn.addEventListener('click', () => switchTab(btn.dataset.tab));
  });
  document.querySelector('.sidebar-nav')?.addEventListener('keydown', (event) => {
    const idx = adminTabs.indexOf(document.activeElement);
    if (idx === -1) return;
    let nextIdx = -1;
    if (event.key === 'ArrowDown' || event.key === 'ArrowRight') nextIdx = (idx + 1) % adminTabs.length;
    else if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') nextIdx = (idx - 1 + adminTabs.length) % adminTabs.length;
    else if (event.key === 'Home') nextIdx = 0;
    else if (event.key === 'End') nextIdx = adminTabs.length - 1;
    if (nextIdx !== -1) {
      event.preventDefault();
      switchTab(adminTabs[nextIdx].dataset.tab, { focusTab: true });
    }
  });

  window.addEventListener('hashchange', () => {
    const h = location.hash.replace(/^#/, '');
    if (VALID_TABS.includes(h) && h !== state.tab) {
      switchTab(h, { updateHash: false });
    }
  });

  // Verdict strip jump
  $('systemVerdictStrip')?.addEventListener('click', () => {
    switchTab(state.verdictTarget || 'infra');
  });

  // KPI period switcher
  $('kpiPeriodSwitch')?.addEventListener('click', (event) => {
    const btn = event.target.closest('.seg-btn');
    if (!btn) return;
    state.kpiPeriod = btn.dataset.period || 'all';
    for (const b of $('kpiPeriodSwitch').querySelectorAll('.seg-btn')) {
      b.classList.toggle('is-active', b === btn);
    }
    renderKpiStrip();
  });

  // Daily chart metric switcher
  $('dailyMetricSwitch')?.addEventListener('click', (event) => {
    const btn = event.target.closest('.seg-btn');
    if (!btn) return;
    state.dailyMetric = btn.dataset.metric || 'jobs';
    for (const b of $('dailyMetricSwitch').querySelectorAll('.seg-btn')) {
      b.classList.toggle('is-active', b === btn);
    }
    renderDailyBars();
  });

  // Breakdown single-view tabs
  $('breakdownSwitch')?.addEventListener('click', (event) => {
    const btn = event.target.closest('.seg-btn');
    if (!btn) return;
    state.breakdownView = btn.dataset.bview || 'plans';
    for (const b of $('breakdownSwitch').querySelectorAll('.seg-btn')) {
      const active = b === btn;
      b.classList.toggle('is-active', active);
      b.setAttribute('aria-selected', String(active));
    }
    renderBreakdownView();
  });

  // Platform table sorting
  document.querySelectorAll('#panelOverview .ledger-table .sort-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const col = btn.dataset.sort;
      if (state.platformSort.col === col) state.platformSort.dir *= -1;
      else state.platformSort = { col, dir: col === 'platform' ? 1 : -1 };
      renderPlatformTable();
    });
  });

  // Jobs unified view switcher + filters
  $('jobsViewSwitch')?.addEventListener('click', (event) => {
    const btn = event.target.closest('.subnav-tab');
    if (!btn) return;
    switchJobsView(btn.dataset.jview);
  });
  $('jobSearchInput')?.addEventListener('input', renderJobs);
  $('jobStatusFilterGroup')?.addEventListener('click', (event) => {
    const pill = event.target.closest('.filter-pill');
    if (!pill) return;
    state.jobStatusFilter = pill.dataset.status || 'all';
    for (const p of $('jobStatusFilterGroup').querySelectorAll('.filter-pill')) {
      p.classList.toggle('is-active', p === pill);
    }
    renderJobs();
  });
  $('jobClientFilterGroup')?.addEventListener('click', (event) => {
    const pill = event.target.closest('.filter-pill');
    if (!pill) return;
    state.jobClientFilter = pill.dataset.client || 'all';
    for (const p of $('jobClientFilterGroup').querySelectorAll('.filter-pill')) {
      p.classList.toggle('is-active', p === pill);
    }
    renderJobs();
  });
  $('errorRadarSwitch')?.addEventListener('click', (event) => {
    const btn = event.target.closest('.seg-btn');
    if (!btn) return;
    state.errorRadarMode = btn.dataset.mode || 'grouped';
    for (const b of $('errorRadarSwitch').querySelectorAll('.seg-btn')) {
      b.classList.toggle('is-active', b === btn);
    }
    renderErrors();
  });

  // Members view switcher + filters
  $('membersViewSwitch')?.addEventListener('click', (event) => {
    const btn = event.target.closest('.subnav-tab');
    if (!btn) return;
    switchMembersView(btn.dataset.mview);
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
    const pill = event.target.closest('.filter-pill');
    if (!pill) return;
    state.memberFilter = pill.dataset.filter || 'all';
    for (const p of $('memberFilterGroup').querySelectorAll('.filter-pill')) {
      p.classList.toggle('is-active', p === pill);
    }
    renderMembers();
  });

  // Audit filters
  $('auditSearchInput')?.addEventListener('input', () => renderAuditList(state.overview?.recent_audit || []));
  $('auditFilterGroup')?.addEventListener('click', (event) => {
    const pill = event.target.closest('.filter-pill');
    if (!pill) return;
    state.auditFilter = pill.dataset.audit || 'all';
    for (const p of $('auditFilterGroup').querySelectorAll('.filter-pill')) {
      p.classList.toggle('is-active', p === pill);
    }
    renderAuditList(state.overview?.recent_audit || []);
  });

  // Global keyboard shortcuts: Ctrl/Cmd+K, /, and Escape for mobile sidebar
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && $('adminSidebar')?.classList.contains('is-open')) {
      setSidebarOpen(false);
      return;
    }
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      const dlg = $('adminSearchDialog');
      if (dlg?.open) closeSearchPalette();
      else openSearchPalette();
      return;
    }
    if (event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey) {
      const tag = (document.activeElement?.tagName || '').toLowerCase();
      const editable = tag === 'input' || tag === 'textarea' || tag === 'select' || document.activeElement?.isContentEditable;
      const anyModalOpen = Boolean(document.querySelector('dialog[open]'));
      if (!editable && !anyModalOpen) {
        event.preventDefault();
        openSearchPalette();
      }
    }
  });

  // Search Palette bindings
  $('adminSearchBtn')?.addEventListener('click', openSearchPalette);
  $('globalSearchClose')?.addEventListener('click', closeSearchPalette);
  $('adminSearchDialog')?.addEventListener('click', (e) => {
    if (e.target === $('adminSearchDialog')) closeSearchPalette();
  });
  $('globalSearchInput')?.addEventListener('input', (e) => {
    clearTimeout(paletteTimer);
    const val = e.target.value;
    paletteTimer = setTimeout(() => runGlobalSearch(val), 180);
  });
  $('globalSearchInput')?.addEventListener('keydown', (e) => {
    const count = state.paletteItems.length;
    if (e.key === 'ArrowDown' && count) {
      e.preventDefault();
      state.paletteIndex = (state.paletteIndex + 1) % count;
      updatePaletteSelection();
    } else if (e.key === 'ArrowUp' && count) {
      e.preventDefault();
      state.paletteIndex = (state.paletteIndex - 1 + count) % count;
      updatePaletteSelection();
    } else if (e.key === 'Enter' && state.paletteIndex >= 0 && state.paletteItems[state.paletteIndex]) {
      e.preventDefault();
      const chosen = state.paletteItems[state.paletteIndex];
      closeSearchPalette();
      chosen.onSelect();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      closeSearchPalette();
    }
  });

  // Slide-over drawers
  $('memberDetailDialog')?.addEventListener('click', (e) => {
    if (e.target === $('memberDetailDialog')) $('memberDetailDialog').close();
  });
  $('jobDetailDialog')?.addEventListener('click', (e) => {
    if (e.target === $('jobDetailDialog')) $('jobDetailDialog').close();
  });
  $('memberDrawerTabs')?.addEventListener('click', (e) => {
    const btn = e.target.closest('.drawer-tab');
    if (!btn) return;
    state.memberDrawerTab = btn.dataset.mtab || 'summary';
    renderMemberDrawerContent();
  });
  $('memberDetailClose')?.addEventListener('click', () => $('memberDetailDialog').close());
  $('jobDetailClose')?.addEventListener('click', () => $('jobDetailDialog').close());

  // Auto-refresh & manual refresh
  $('adminAutoToggle')?.addEventListener('click', () => {
    state.autoRefresh = !state.autoRefresh;
    $('adminAutoToggle').classList.toggle('is-live', state.autoRefresh);
    $('adminAutoToggle').setAttribute('aria-pressed', String(state.autoRefresh));
    $('adminAutoLabel').textContent = state.autoRefresh
      ? t('admin.live_auto', 'Canlı: 15s')
      : t('admin.live_paused', 'Duraklatıldı');
  });

  $('adminRefreshBtn')?.addEventListener('click', async () => {
    const btn = $('adminRefreshBtn');
    btn.disabled = true;
    btn.classList.add('is-busy');
    try {
      await loadAll();
      showNotice('');
    } catch (e) {
      showNotice(e.message, 'error');
    } finally {
      btn.disabled = false;
      btn.classList.remove('is-busy');
    }
  });

  // Site Maintenance Mode control
  function renderMaintenanceMode(m) {
    const enabled = Boolean(m && m.enabled);
    const banner = $('adminMaintBanner');
    if (banner) banner.hidden = !enabled;
    const box = $('maintModeBox');
    if (box) box.classList.toggle('is-active', enabled);
    const pill = $('maintModePill');
    if (pill) {
      pill.dataset.active = enabled ? 'true' : 'false';
      pill.textContent = enabled
        ? t('admin.maint_mode_on', 'Bakım Aktif')
        : t('admin.maint_mode_off', 'Kapalı');
    }
    const msgInput = $('maintModeMsg');
    if (msgInput && document.activeElement !== msgInput) {
      msgInput.value = m.message || '';
    }
    const etaInput = $('maintModeEta');
    if (etaInput && document.activeElement !== etaInput) {
      etaInput.value = m.eta || '';
    }
    const toggleBtn = $('btnMaintModeToggle');
    if (toggleBtn && toggleBtn.dataset.confirm !== 'yes') {
      toggleBtn.textContent = enabled
        ? t('admin.maint_mode_disable', 'Bakım Modunu Kapat')
        : t('admin.maint_mode_enable', 'Bakım Modunu Aç');
      toggleBtn.classList.toggle('btn-danger', false);
      toggleBtn.classList.toggle('btn-primary', !enabled);
      toggleBtn.classList.toggle('btn-subtle', enabled);
    }
    const saveBtn = $('btnMaintModeSave');
    if (saveBtn) saveBtn.hidden = !enabled;
  }

  let maintModeConfirmTimer = null;
  async function saveMaintenanceMode(nextEnabled, btn, { requireConfirm = false } = {}) {
    if (btn && btn.disabled) return;
    if (requireConfirm && btn && btn.dataset.confirm !== 'yes') {
      btn.dataset.confirm = 'yes';
      btn.textContent = t('settings.confirm', 'Onayla');
      btn.classList.remove('btn-primary');
      btn.classList.add('btn-danger');
      clearTimeout(maintModeConfirmTimer);
      maintModeConfirmTimer = setTimeout(() => {
        btn.dataset.confirm = '';
        btn.classList.remove('btn-danger');
        renderMaintenanceMode((state.overview || {}).maintenance || {});
      }, 4500);
      return;
    }
    clearTimeout(maintModeConfirmTimer);
    if (btn) {
      btn.dataset.confirm = '';
      btn.classList.remove('btn-danger');
      btn.disabled = true;
    }
    try {
      const res = await api('api/admin/maintenance', {
        method: 'POST',
        body: {
          action: 'set_maintenance_mode',
          enabled: Boolean(nextEnabled),
          message: ($('maintModeMsg')?.value || '').trim(),
          eta: ($('maintModeEta')?.value || '').trim(),
        },
      });
      showNotice(res.message || t('admin.js_act_done', 'İşlem tamamlandı.'), 'ok', t('admin.maint_mode_title', 'Site Bakım Modu'));
      await loadAll();
    } catch (e) {
      showNotice(e.message, 'error');
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  $('adminMaintBanner')?.addEventListener('click', () => {
    switchTab('audit');
    $('btnMaintModeToggle')?.focus();
  });
  $('btnMaintModeToggle')?.addEventListener('click', (e) => {
    const currentlyOn = Boolean(((state.overview || {}).maintenance || {}).enabled);
    saveMaintenanceMode(!currentlyOn, e.currentTarget, { requireConfirm: !currentlyOn });
  });
  $('btnMaintModeSave')?.addEventListener('click', (e) => {
    saveMaintenanceMode(true, e.currentTarget, { requireConfirm: false });
  });

  // 7 Maintenance actions (two-click confirm + in-flight busy disable + status toast)
  const maintResetTimers = new WeakMap();
  async function runMaintenance(action, btn) {
    if (btn) {
      if (btn.disabled) return;
      if (btn.dataset.confirm !== 'yes') {
        btn.dataset.confirm = 'yes';
        if (!btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent;
        btn.textContent = t('settings.confirm', 'Onayla');
        btn.classList.add('btn-danger');
        clearTimeout(maintResetTimers.get(btn));
        maintResetTimers.set(btn, setTimeout(() => {
          btn.dataset.confirm = '';
          btn.classList.remove('btn-danger');
          if (btn.dataset.origLabel) btn.textContent = btn.dataset.origLabel;
        }, 4500));
        return;
      }
      clearTimeout(maintResetTimers.get(btn));
      btn.dataset.confirm = '';
      btn.classList.remove('btn-danger');
      if (btn.dataset.origLabel) btn.textContent = btn.dataset.origLabel;
      btn.disabled = true;
    }
    try {
      const res = await api('api/admin/maintenance', { method: 'POST', body: { action } });
      const msg = res.message || t('admin.js_act_done', 'İşlem tamamlandı.');
      showNotice(msg, 'ok', t('admin.maint_title', 'Bakım Araçları'));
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
  $('btnPurgeOci')?.addEventListener('click', (e) => runMaintenance('purge_oci', e.currentTarget));
  $('btnRotateWarp')?.addEventListener('click', (e) => runMaintenance('rotate_warp', e.currentTarget));
  $('btnWalCheckpoint')?.addEventListener('click', (e) => runMaintenance('wal_checkpoint', e.currentTarget));

  // Password Reset & Ban Modals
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
    updateTopbarTitle();
    renderOverview();
    renderMembers();
    renderJobs();
    renderShares();
    if ($('memberDetailDialog')?.open && state.activeDetailData) renderMemberDrawerContent();
    if ($('jobDetailDialog')?.open && state.activeJobDetail) openJobDetail(state.activeJobDetail);
    updateSyncMeta();
  });

  // Hydrate account menu + avatar
  window.AkisCommon?.bindAccountMenu?.();
  fetch('api/session', { credentials: 'same-origin' })
    .then((r) => r.json())
    .then((sess) => { if (sess?.authenticated) window.AkisCommon?.hydrateAccount?.(sess); })
    .catch(() => {});

  // Sync initial URL hash tab
  const initHash = location.hash.replace(/^#/, '');
  if (VALID_TABS.includes(initHash)) {
    switchTab(initHash, { updateHash: false });
  } else {
    updateTopbarTitle();
  }

  loadAll(true).catch((e) => {
    if ($('main')) $('main').dataset.loading = 'false';
    showNotice(e.message, 'error');
  });
  setInterval(() => {
    if (state.autoRefresh && !document.hidden) loadAll(false).catch(() => {});
  }, 15000);
})();
