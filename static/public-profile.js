(() => {
  const coverImg = document.querySelector('.social-cover-ambient img');
  if (coverImg) {
    coverImg.addEventListener('error', () => {
      coverImg.remove();
      document.querySelector('.social-cover')?.classList.remove('has-ambient');
    });
  }
  const copyBtn = document.getElementById('publicShareBtn');
  if (!copyBtn) return;
  let timer = null;
  const originalLabel = copyBtn.dataset.label || 'Bağlantıyı paylaş';
  copyBtn.addEventListener('click', async () => {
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
      copyBtn.textContent = 'Bağlantı kopyalandı';
    } catch {
      copyBtn.textContent = 'Kopyalanamadı';
    }
    clearTimeout(timer);
    timer = setTimeout(() => {
      copyBtn.textContent = originalLabel;
    }, 1800);
  });
})();
