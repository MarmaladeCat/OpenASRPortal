const storageKey = 'openasrportal-color-mode';
const system = matchMedia('(prefers-color-scheme: dark)');
let mode = 'system';
try {
  mode = localStorage.getItem(storageKey) || mode;
} catch {
  // Appearance remains usable when storage is unavailable.
}
function apply(value, persist = false) {
  mode = ['system', 'light', 'dark'].includes(value) ? value : 'system';
  document.documentElement.dataset.mode =
    mode === 'system' ? (system.matches ? 'dark' : 'light') : mode;
  document.querySelectorAll('[data-color-mode]').forEach((control) => {
    control.value = mode;
  });
  if (persist) {
    try {
      localStorage.setItem(storageKey, mode);
    } catch {
      // Keep the selected appearance for this page.
    }
  }
}
document.querySelectorAll('[data-color-mode]').forEach((control) => {
  control.addEventListener('change', () => apply(control.value, true));
});
system.addEventListener('change', () => apply(mode));
window.addEventListener('storage', (event) => {
  if (event.key === storageKey) apply(event.newValue);
});
apply(mode);
