// Paints the chosen theme before the bundle loads (same rule as src/lib/preferences.ts). A file of
// its own because the Content-Security-Policy (nginx.conf) does not allow inline scripts.
(function () {
  var saved = null;
  try {
    saved = localStorage.getItem('cerebro.themePreference');
  } catch (e) {}
  var dark = saved === 'dark' || (saved !== 'light' && !!window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.classList.toggle('dark', dark);
})();
