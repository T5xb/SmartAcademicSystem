/* ==========================================================
   Rushd - Admin console: state and helpers used by the other files
   ========================================================== */

const t = (key, vars) => I18n.t(key, vars);
// Wraps a name (file, folder, person) so it keeps its own direction inside a sentence
const iso = (value) => '\u2068' + value + '\u2069';

/* ==========================================================
   Constants & state
   ========================================================== */
const ALLOWED_EXT = ['pdf', 'docx', 'txt', 'md'];
const MAX_BYTES = 50 * 1024 * 1024;
const POLL_MS = 3000;

const state = {
  files: [],
  folders: [''],
  index: null,
  filesLoaded: false,
  // Folders start collapsed; this holds the ones the admin has opened.
  expanded: new Set(),
  highlight: '',
  users: [],
  usersLoaded: false,
  pollTimer: null,
  tickTimer: null,
  sawRunning: false,
  // What the open dialogs / panels were built from, so a language switch can redraw them
  jobResult: null,
  confirmText: null,
  secret: null,
  secretCopied: false,
};

/* ==========================================================
   Helpers
   ========================================================== */
const extOf = (name) => {
  const i = name.lastIndexOf('.');
  return i > 0 ? name.slice(i + 1).toLowerCase() : '';
};

const stemOf = (name) => {
  const i = name.lastIndexOf('.');
  return i > 0 ? name.slice(0, i) : name;
};

function formatSize(bytes) {
  if (!Number.isFinite(bytes)) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10240 ? 1 : 0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function toDate(value) {
  if (value === null || value === undefined || value === '') return null;
  const d = typeof value === 'number' ? new Date(value < 1e11 ? value * 1000 : value) : new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

function formatDate(value) {
  const d = toDate(value);
  return d ? I18n.date(d) : '';
}

function formatDateTime(value) {
  const d = toDate(value);
  return d ? I18n.dateTime(d) : '';
}

function formatElapsed(startedAt) {
  const d = toDate(startedAt);
  if (!d) return '';
  const s = Math.max(0, Math.floor((Date.now() - d.getTime()) / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
}

const folderLabel = (folder) => (folder ? folder.split('/').join(' / ') : t('admin.topLevel'));

const contentUrl = (path, download = false) =>
  `/api/admin/files/content?path=${encodeURIComponent(path)}${download ? '&download=true' : ''}`;

function fileError(file) {
  if (!ALLOWED_EXT.includes(extOf(file.name))) return t('admin.errType');
  if (file.size > MAX_BYTES) return t('admin.errSize');
  if (file.size === 0) return t('admin.errEmpty');
  return '';
}

/* ==========================================================
   Toasts
   ========================================================== */
function toast(message, kind = 'ok') {
  const el = document.createElement('div');
  el.className = 'toast' + (kind === 'error' ? ' toast--error' : '');
  el.textContent = message;
  $('#toasts').appendChild(el);
  setTimeout(() => el.remove(), kind === 'error' ? 7000 : 4000);
}

/* ==========================================================
   Dialog helpers
   ========================================================== */
function openDialog(dialog) {
  dialog.showModal();
}

function setError(id, message) {
  const el = $(id);
  el.textContent = message || '';
  el.hidden = !message;
}

function initDialogs() {
  document.querySelectorAll('dialog').forEach((dialog) => {
    dialog.querySelectorAll('[data-close]').forEach((btn) => btn.addEventListener('click', () => dialog.close()));
    // Clicking the dimmed area outside the box closes it
    dialog.addEventListener('mousedown', (e) => {
      if (e.target === dialog) dialog.close();
    });
  });
}

/* The confirmation's words come from `text()` so they can be rebuilt when
   the language changes while the dialog is open. */
function renderConfirmText() {
  if (!state.confirmText) return;
  const { title, body, label } = state.confirmText();
  $('#confirm-title').textContent = title;
  $('#confirm-body').replaceChildren(...body.map((item) => {
    const p = document.createElement('p');
    p.textContent = item.text;
    if (item.warn) p.className = 'warn';
    if (item.dir) p.dir = 'auto';
    return p;
  }));
  $('#confirm-submit').textContent = label;
}

/* Generic confirmation. `action` runs on confirm; if it throws, the message
   shows in the dialog and the dialog stays open. */
function confirmDialog({ text, danger = false, action }) {
  state.confirmText = text;
  renderConfirmText();
  const submit = $('#confirm-submit');
  submit.className = 'btn ' + (danger ? 'btn--danger' : 'btn--primary');
  submit.disabled = false;
  setError('#confirm-error', '');

  const form = $('#confirm-form');
  form.onsubmit = async (e) => {
    e.preventDefault();
    submit.disabled = true;
    try {
      await action();
      $('#confirm-dialog').close();
    } catch (err) {
      setError('#confirm-error', err.message);
      submit.disabled = false;
    }
  };
  openDialog($('#confirm-dialog'));
}

/* Temporary password shown once */
function renderSecret() {
  const secret = state.secret;
  if (!secret) return;
  $('#secret-title').textContent = t(secret.titleKey);
  $('#secret-sub').innerHTML = esc(t('admin.forWho', { name: '\u0000n', username: '\u0000u' }))
    .replace('\u0000n', `<bdi>${esc(secret.name)}</bdi>`)
    .replace('\u0000u', `<bdi>${esc(secret.username)}</bdi>`);
  $('#secret-copy').textContent = t(state.secretCopied ? 'admin.copied' : 'admin.copy');
}

function showSecret({ titleKey, name, username, password }) {
  state.secret = { titleKey, name, username };
  state.secretCopied = false;
  renderSecret();
  $('#secret-value').textContent = password;
  openDialog($('#secret-dialog'));
}

async function copySecret() {
  const text = $('#secret-value').textContent;
  try {
    await navigator.clipboard.writeText(text);
    state.secretCopied = true;
    renderSecret();
  } catch {
    const range = document.createRange();
    range.selectNodeContents($('#secret-value'));
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    toast(t('admin.copyHint'), 'error');
  }
}

/* File picker + drop zone wiring. Calls onPick(file or null). */
function wireDropZone({ drop, input, onPick }) {
  const zone = $(drop);
  const field = $(input);
  field.addEventListener('change', () => onPick(field.files[0] || null));
  ['dragenter', 'dragover'].forEach((type) => zone.addEventListener(type, (e) => {
    e.preventDefault();
    zone.classList.add('is-over');
  }));
  ['dragleave', 'drop'].forEach((type) => zone.addEventListener(type, (e) => {
    e.preventDefault();
    zone.classList.remove('is-over');
  }));
  zone.addEventListener('drop', (e) => {
    const file = e.dataTransfer.files[0];
    if (!file) return;
    const transfer = new DataTransfer();
    transfer.items.add(file);
    field.files = transfer.files;
    onPick(file);
  });
}
