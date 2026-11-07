/* First-paint appearance: no inline script (the localhost server uses strict CSP). */
(() => {
  let settings = {};
  try { settings = JSON.parse(localStorage.getItem('colab-control-settings') || '{}') || {}; } catch { /* bad cache */ }
  const theme = settings.theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = theme;
  document.documentElement.lang = settings.language === 'en' ? 'en' : 'zh-CN';
  document.querySelector('meta[name="color-scheme"]')?.setAttribute('content', theme);
})();
