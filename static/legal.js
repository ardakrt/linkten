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
