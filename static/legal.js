(() => {
  const nav = document.querySelector('.legal-toc-links');
  if (!nav) return;

  const items = Array.from(nav.querySelectorAll('a[href^="#"]'))
    .map((link) => {
      const id = decodeURIComponent(link.getAttribute('href').slice(1));
      const section = id ? document.getElementById(id) : null;
      return section ? { id, link, section } : null;
    })
    .filter(Boolean);

  if (!items.length) return;

  let activeId = '';
  let rafId = 0;
  let manualHold = null;

  function setActive(id) {
    if (!id || id === activeId) return;
    activeId = id;
    for (const item of items) {
      const match = item.id === id;
      item.link.classList.toggle('is-active', match);
      if (match) item.link.setAttribute('aria-current', 'location');
      else item.link.removeAttribute('aria-current');
    }
  }

  function docTop(el) {
    return el.getBoundingClientRect().top + window.scrollY;
  }

  function updateActive() {
    rafId = 0;
    const scrollY = window.scrollY;
    if (manualHold) {
      if (Date.now() < manualHold.until) return;
      if (manualHold.anchorY === null) {
        manualHold.anchorY = scrollY;
        return;
      }
      if (Math.abs(scrollY - manualHold.anchorY) < 24) return;
      manualHold = null;
    }

    const vh = window.innerHeight || 800;
    const doc = document.documentElement;
    const maxScroll = Math.max(0, doc.scrollHeight - vh);
    const baseOffset = Math.min(vh * 0.28, 220);

    // Smoothly shift the reading focal point across the last ~65% viewport of scrolling so every
    // bottom section activates sequentially even on tall monitors where maxScroll < lastTop.
    const lastSec = items[items.length - 1].section;
    const lastTop = docTop(lastSec);
    const lastEnd = lastTop + Math.min(lastSec.offsetHeight || 0, 120) * 0.5;
    const normalEndFocus = maxScroll + baseOffset;
    const endFocus = Math.max(normalEndFocus, lastEnd + 8);
    const tailSpan = Math.min(maxScroll, Math.max(240, Math.round(vh * 0.68)));
    const tailStart = Math.max(0, maxScroll - tailSpan);

    let focusY = scrollY + baseOffset;
    if (maxScroll > 0 && endFocus > normalEndFocus && scrollY > tailStart) {
      const progress = Math.min(1, (scrollY - tailStart) / Math.max(1, maxScroll - tailStart));
      const startFocus = tailStart + baseOffset;
      focusY = startFocus + progress * (endFocus - startFocus);
    }

    let current = items[0].id;
    for (const item of items) {
      if (docTop(item.section) <= focusY) {
        current = item.id;
      } else {
        break;
      }
    }
    setActive(current);
  }

  function scheduleUpdate() {
    if (!rafId) rafId = window.requestAnimationFrame(updateActive);
  }

  function holdClickTarget(id) {
    setActive(id);
    manualHold = { id, until: Date.now() + 180, anchorY: null };
  }

  for (const item of items) {
    item.link.addEventListener('click', () => holdClickTarget(item.id));
  }

  window.addEventListener('scroll', scheduleUpdate, { passive: true });
  window.addEventListener('resize', () => {
    manualHold = null;
    scheduleUpdate();
  }, { passive: true });
  window.addEventListener('hashchange', () => {
    const hashId = decodeURIComponent((window.location.hash || '').slice(1));
    if (items.some((item) => item.id === hashId)) holdClickTarget(hashId);
    else {
      manualHold = null;
      scheduleUpdate();
    }
  });

  const initialHash = decodeURIComponent((window.location.hash || '').slice(1));
  if (items.some((item) => item.id === initialHash)) holdClickTarget(initialHash);
  else updateActive();
})();

(() => {
  const copyBtn = document.querySelector('[data-copy-email]');
  if (copyBtn) {
    let resetTimer = 0;
    const textEl = copyBtn.querySelector('[data-copy-text]');
    const resolveEmail = () => {
      const u = copyBtn.getAttribute('data-copy-user');
      const d = copyBtn.getAttribute('data-copy-domain');
      if (u && d) return `${u}@${d}`;
      return copyBtn.getAttribute('data-copy-email') || '';
    };
    const showCopied = () => {
      const copiedLbl = copyBtn.getAttribute('data-copied-label') || 'Copied';
      const defaultLbl = copyBtn.getAttribute('data-copy-label') || 'Copy';
      copyBtn.classList.add('is-copied');
      if (textEl) textEl.textContent = copiedLbl;
      if (resetTimer) window.clearTimeout(resetTimer);
      resetTimer = window.setTimeout(() => {
        copyBtn.classList.remove('is-copied');
        if (textEl) textEl.textContent = defaultLbl;
      }, 2200);
    };
    copyBtn.addEventListener('click', async () => {
      const email = resolveEmail();
      if (!email) return;
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(email);
          showCopied();
          return;
        }
      } catch {}
      const ta = document.createElement('textarea');
      ta.value = email;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try {
        if (document.execCommand('copy')) showCopied();
      } catch {}
      ta.remove();
    });
  }

  const form = document.getElementById('supportContactForm');
  if (!form) return;
  const emailInput = document.getElementById('supportEmail');
  const topicInput = document.getElementById('supportTopic');
  const topicControl = document.getElementById('supportTopicControl');
  const topicTrigger = document.getElementById('supportTopicTrigger');
  const topicText = document.getElementById('supportTopicText');
  const topicMenu = document.getElementById('supportTopicMenu');
  if (topicControl && topicTrigger && topicMenu && topicInput) {
    const topicOptions = Array.from(topicMenu.querySelectorAll('[role="option"][data-topic-value]'));
    const closeTopicMenu = (restoreFocus = false) => {
      if (!topicControl.classList.contains('is-open')) return;
      topicControl.classList.remove('is-open');
      topicTrigger.setAttribute('aria-expanded', 'false');
      topicMenu.hidden = true;
      if (restoreFocus) topicTrigger.focus();
    };
    const openTopicMenu = (focusIdx = -1) => {
      topicControl.classList.add('is-open');
      topicTrigger.setAttribute('aria-expanded', 'true');
      topicMenu.hidden = false;
      const target = focusIdx >= 0
        ? topicOptions[focusIdx]
        : (topicOptions.find((o) => o.classList.contains('is-selected')) || topicOptions[0]);
      if (target) target.focus();
    };
    const selectTopicOption = (opt, restoreFocus = true) => {
      if (!opt) return;
      const val = opt.getAttribute('data-topic-value') || 'other';
      const label = opt.querySelector('.filter-option-text')?.textContent || opt.textContent || '';
      topicInput.value = val;
      if (topicText) topicText.textContent = label.trim();
      for (const item of topicOptions) {
        const selected = item === opt;
        item.classList.toggle('is-selected', selected);
        item.setAttribute('aria-selected', selected ? 'true' : 'false');
      }
      closeTopicMenu(restoreFocus);
    };
    topicTrigger.addEventListener('click', () => {
      if (topicControl.classList.contains('is-open')) closeTopicMenu();
      else openTopicMenu();
    });
    topicTrigger.addEventListener('keydown', (ev) => {
      if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp' || ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        openTopicMenu(ev.key === 'ArrowUp' ? topicOptions.length - 1 : -1);
      }
    });
    for (const [idx, opt] of topicOptions.entries()) {
      opt.addEventListener('click', () => selectTopicOption(opt, true));
      opt.addEventListener('keydown', (ev) => {
        if (ev.key === 'ArrowDown') {
          ev.preventDefault();
          topicOptions[(idx + 1) % topicOptions.length]?.focus();
        } else if (ev.key === 'ArrowUp') {
          ev.preventDefault();
          topicOptions[(idx - 1 + topicOptions.length) % topicOptions.length]?.focus();
        } else if (ev.key === 'Home') {
          ev.preventDefault();
          topicOptions[0]?.focus();
        } else if (ev.key === 'End') {
          ev.preventDefault();
          topicOptions[topicOptions.length - 1]?.focus();
        } else if (ev.key === 'Escape') {
          ev.preventDefault();
          closeTopicMenu(true);
        } else if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          selectTopicOption(opt, true);
        }
      });
    }
    document.addEventListener('click', (ev) => {
      if (!topicControl.contains(ev.target)) closeTopicMenu(false);
    });
    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && topicControl.classList.contains('is-open')) closeTopicMenu(true);
    });
  }
  const msgInput = document.getElementById('supportMessage');
  const webInput = document.getElementById('supportWebsite');
  const submitBtn = document.getElementById('supportSubmitBtn');
  const statusEl = document.getElementById('supportFormStatus');

  function setStatus(kind, text) {
    if (!statusEl) return;
    statusEl.hidden = !text;
    statusEl.textContent = text || '';
    statusEl.classList.toggle('is-error', kind === 'error');
    statusEl.classList.toggle('is-ok', kind === 'ok');
  }

  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const email = (emailInput?.value || '').trim();
    const msg = (msgInput?.value || '').trim();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) {
      setStatus('error', form.dataset.errEmail || 'Invalid email');
      emailInput?.focus();
      return;
    }
    if (msg.length < 10) {
      setStatus('error', form.dataset.errMsg || 'Message too short');
      msgInput?.focus();
      return;
    }

    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = form.dataset.sending || 'Sending...';
    }
    setStatus('', '');

    try {
      const res = await fetch('api/support', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          email,
          topic: topicInput?.value || 'other',
          message: msg,
          website: webInput?.value || '',
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setStatus('error', data.error || form.dataset.errGeneric || 'Error');
        return;
      }
      setStatus('ok', data.message || form.dataset.sent || 'Sent');
      if (msgInput) msgInput.value = '';
    } catch {
      setStatus('error', form.dataset.errGeneric || 'Error');
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = form.dataset.submitLabel || 'Send';
      }
    }
  });
})();
