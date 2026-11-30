/* ==========================================================
   Rushd - small helpers shared by the pages.
   Loaded right after auth.js; the scripts after it use $, esc and UI.
   ========================================================== */

const $ = (selector) => document.querySelector(selector);

/* Text made safe to put inside HTML; null and undefined become ''. */
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => (
  { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
));

const UI = (() => {
  let toastTimer;

  /* A short message in the page's #toast element. */
  function toast(message, { error = false, ms = 2600 } = {}) {
    const el = $('#toast');
    el.textContent = message;
    el.classList.toggle('is-error', error);
    el.classList.add('is-visible');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove('is-visible'), ms);
  }

  /* Copies `text`, then shows `copied` (or `failed`) as a toast. */
  function copyText(text, copied, failed) {
    const fallback = () => {
      const area = document.createElement('textarea');
      area.value = text;
      area.style.position = 'fixed';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand('copy');
      area.remove();
      toast(ok ? copied : failed);
    };

    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(() => toast(copied), fallback);
    } else {
      fallback();
    }
  }

  /* Minutes since midnight as "HH:MM" (the end of the day is 24:00). */
  function formatMinutes(minutes, missing = '') {
    if (typeof minutes !== 'number') return missing;
    return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`;
  }

  /* { course code: { name, credits } }. Empty when it can't be loaded:
     the names are optional, and the codes alone still show. */
  async function loadCourseInfo() {
    try {
      const data = await Auth.api('/api/schedule/courses');
      return Object.fromEntries((data.courses || []).map(
        (c) => [c.code, { name: c.name || '', credits: c.credits }]
      ));
    } catch {
      return {};
    }
  }

  /* Click handler for a [data-toggle-rest] button: shows or hides the
     rest of the list right before it. */
  function toggleRest(event) {
    const btn = event.target.closest('[data-toggle-rest]');
    if (!btn) return;
    const rest = btn.previousElementSibling;
    const open = rest.hidden;
    rest.hidden = !open;
    btn.setAttribute('aria-expanded', String(open));
    btn.textContent = open ? I18n.t('common.showFewer') : I18n.t('common.showAll', { n: btn.dataset.n });
  }

  return { toast, copyText, formatMinutes, loadCourseInfo, toggleRest };
})();
