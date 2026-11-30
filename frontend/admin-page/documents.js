/* ==========================================================
   Rushd - Admin console: the chatbot's source documents
   ========================================================== */

/* ==========================================================
   Documents: index status bar and background job
   ========================================================== */
const jobTitle = (job) => (job.kind === 'ocr'
  ? t('admin.jobOcr', { target: iso(job.target || t('admin.jobOcrFallback')) })
  : t('admin.jobRebuild'));
const isRunning = () => state.index?.job?.status === 'running';

function setIndex(index) {
  if (!index) return;
  const prev = state.index?.job?.status;
  state.index = index;
  const status = index.job?.status;

  if (status === 'running') {
    state.sawRunning = true;
  } else if (state.sawRunning && (status === 'done' || status === 'error')) {
    state.sawRunning = false;
    showJobResult(index.job);
    loadFiles({ quiet: true });
  } else if (prev === 'running' && status === 'idle') {
    state.sawRunning = false;
    loadFiles({ quiet: true });
  }

  renderIndexBar();
  syncPolling();
}

function renderJobResult() {
  const job = state.jobResult;
  const box = $('#job-result');
  if (!job) { box.hidden = true; return; }
  const failed = job.status === 'error';
  const fallback = failed ? t('admin.jobFailed') : t('admin.jobFinished');
  box.className = 'job-result' + (failed ? ' job-result--error' : '');
  box.innerHTML = `
    <div><strong>${esc(jobTitle(job))}:</strong> <span dir="auto">${esc(job.message || fallback)}</span></div>
    <button type="button" class="act" id="job-dismiss">${esc(t('admin.dismiss'))}</button>`;
  box.hidden = false;
  $('#job-dismiss').addEventListener('click', () => { state.jobResult = null; box.hidden = true; });
}

function showJobResult(job) {
  state.jobResult = job;
  renderJobResult();
  if (job.status !== 'error') toast(job.message || t('admin.jobFinishedToast', { title: jobTitle(job) }));
}

function renderIndexBar() {
  const bar = $('#index-bar');
  const index = state.index;
  if (!index) {
    bar.className = 'index-bar';
    bar.textContent = t('admin.checkingIndex');
    return;
  }
  const job = index.job || {};

  if (job.status === 'running') {
    bar.className = 'index-bar index-bar--running';
    bar.innerHTML = `
      <div class="index-bar__text">
        <div class="index-bar__title" dir="auto">${esc(jobTitle(job))}</div>
        <div class="index-bar__sub">${esc(t('admin.runningFor'))} <span id="job-elapsed">${esc(formatElapsed(job.started_at))}</span>${job.message ? ' &middot; <span dir="auto">' + esc(job.message) + '</span>' : ''}</div>
      </div>
      <button type="button" class="btn btn--outline" disabled>${esc(t('admin.rebuildIndex'))}</button>
      <div class="progress" role="progressbar" aria-label="${esc(t('admin.jobInProgress'))}"></div>`;
    return;
  }

  if (index.stale) {
    bar.className = 'index-bar index-bar--stale';
    bar.innerHTML = `
      <div class="index-bar__text">
        <div class="index-bar__title">${esc(t('admin.indexStale'))}</div>
        <div class="index-bar__sub">${esc(t('admin.indexStaleSub'))}</div>
      </div>
      <button type="button" class="btn btn--primary" id="rebuild-btn">${esc(t('admin.rebuildIndex'))}</button>`;
  } else {
    const built = formatDateTime(index.built_at);
    bar.className = 'index-bar';
    bar.innerHTML = `
      <div class="index-bar__text">
        <span class="index-bar__title">${esc(t('admin.indexUpToDate'))}</span>
        ${built ? `<span class="index-bar__sub"> &middot; ${esc(t('admin.lastBuilt', { date: built }))}</span>` : ''}
      </div>
      <button type="button" class="btn btn--outline" id="rebuild-btn">${esc(t('admin.rebuildIndex'))}</button>`;
  }
  $('#rebuild-btn').addEventListener('click', confirmRebuild);
}

function syncPolling() {
  if (isRunning()) {
    if (!state.pollTimer) state.pollTimer = setInterval(pollIndex, POLL_MS);
    if (!state.tickTimer) state.tickTimer = setInterval(tickElapsed, 1000);
  } else {
    clearInterval(state.pollTimer);
    clearInterval(state.tickTimer);
    state.pollTimer = null;
    state.tickTimer = null;
  }
  // OCR buttons follow the job state
  document.querySelectorAll('[data-act="ocr"]').forEach((btn) => { btn.disabled = isRunning(); });
}

function tickElapsed() {
  const el = $('#job-elapsed');
  if (el) el.textContent = formatElapsed(state.index?.job?.started_at);
}

async function pollIndex() {
  try {
    setIndex(await Auth.api('/api/admin/index'));
  } catch {
    /* Keep polling; a blip shouldn't stop the status bar */
  }
}

function confirmRebuild() {
  confirmDialog({
    text: () => ({
      title: t('admin.rebuildTitle'),
      body: [
        { text: t('admin.rebuildBody1') },
        { text: t('admin.rebuildBody2'), warn: true },
      ],
      label: t('admin.rebuildIndex'),
    }),
    action: async () => {
      const res = await Auth.api('/api/admin/index/rebuild', { method: 'POST' });
      setIndex(res.index);
      toast(t('admin.rebuildStarted'));
    },
  });
}

/* ==========================================================
   Documents: list
   ========================================================== */
async function loadFiles({ quiet = false } = {}) {
  if (!quiet && !state.filesLoaded) {
    $('#file-list').innerHTML = `<div class="state">${esc(t('admin.loadingDocs'))}</div>`;
  }
  try {
    const data = await Auth.api('/api/admin/files');
    state.files = data.files || [];
    state.folders = data.folders || [''];
    state.filesLoaded = true;
    setIndex(data.index);
    renderFolderFilter();
    renderFiles();
  } catch (err) {
    if (!state.filesLoaded) {
      $('#file-list').innerHTML = `<div class="state state--error"><strong>${esc(t('admin.loadDocsFail'))}</strong>${esc(err.message)}</div>`;
    } else {
      toast(err.message, 'error');
    }
  }
}

function renderFolderFilter() {
  const select = $('#folder-filter');
  // Empty on the first load: "" would otherwise match the top-level folder
  const current = select.options.length ? select.value : '__all';
  select.innerHTML = `<option value="__all">${esc(t('admin.allFolders'))}</option>` +
    state.folders.map((f) => `<option value="${esc(f)}">${esc(folderLabel(f))}</option>`).join('');
  select.value = [...select.options].some((o) => o.value === current) ? current : '__all';
}

function visibleFiles() {
  const q = $('#file-search').value.trim().toLowerCase();
  const folder = $('#folder-filter').value;
  return state.files.filter((f) => {
    if (folder !== '__all' && !(f.folder === folder || (folder && f.folder.startsWith(folder + '/')))) return false;
    return !q || f.path.toLowerCase().includes(q);
  });
}

function renderFiles() {
  const list = $('#file-list');
  const files = visibleFiles();
  const searching = $('#file-search').value.trim() !== '';
  $('#file-count').textContent = state.filesLoaded
    ? t('admin.docCount', { shown: files.length, total: state.files.length })
    : '';

  if (!files.length) {
    list.innerHTML = state.files.length
      ? `<div class="state"><strong>${esc(t('admin.noFilesMatch'))}</strong>${esc(t('admin.noFilesMatchHint'))}</div>`
      : `<div class="state"><strong>${esc(t('admin.noDocs'))}</strong>${esc(t('admin.noDocsHint'))}</div>`;
    return;
  }

  const groups = new Map();
  files.forEach((f) => {
    if (!groups.has(f.folder)) groups.set(f.folder, []);
    groups.get(f.folder).push(f);
  });

  const busy = isRunning();
  const html = [...groups.keys()].sort((a, b) => a.localeCompare(b)).map((folder) => {
    const items = groups.get(folder).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
    const open = searching || state.expanded.has(folder);
    return `
      <div class="group${open ? ' is-open' : ''}" data-folder="${esc(folder)}">
        <button type="button" class="group__head" aria-expanded="${open}" data-toggle>
          <svg class="group__chev" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M9 5l7 7-7 7"></path></svg>
          <span class="group__path" dir="auto">${esc(folderLabel(folder))}</span>
          <span class="count">${items.length}</span>
        </button>
        <ul class="rows"${open ? '' : ' hidden'}>${items.map((f) => fileRow(f, busy)).join('')}</ul>
      </div>`;
  }).join('');
  list.innerHTML = html;

  if (state.highlight) {
    const row = [...list.querySelectorAll('.row')].find((r) => r.dataset.path === state.highlight);
    if (row) {
      row.classList.add('is-new');
      row.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
      setTimeout(() => row.classList.remove('is-new'), 2500);
    }
    state.highlight = '';
  }
}

function fileRow(f, busy) {
  const ext = extOf(f.name);
  const isPdf = ext === 'pdf';
  return `
    <li class="row" data-path="${esc(f.path)}">
      <div class="row__name" dir="auto">${esc(f.name)}</div>
      <div class="row__meta">
        <span class="row__cell"><span class="badge badge--${esc(ext)}">${esc(ext.toUpperCase() || t('admin.fileLabel'))}</span></span>
        <span class="row__cell">${esc(formatSize(f.size))}</span>
        <span class="row__cell">${esc(formatDate(f.modified))}</span>
      </div>
      <div class="row__actions">
        <button type="button" class="act" data-act="view" aria-label="${esc(t('admin.viewFile', { name: iso(f.name) }))}">${esc(t('admin.view'))}</button>
        <button type="button" class="act" data-act="replace" aria-label="${esc(t('admin.replaceFileAria', { name: iso(f.name) }))}">${esc(t('admin.replace'))}</button>
        ${isPdf ? `<button type="button" class="act" data-act="ocr" aria-label="${esc(t('admin.ocrFile', { name: iso(f.name) }))}"${busy ? ' disabled' : ''}>${esc(t('admin.ocr'))}</button>` : ''}
        <button type="button" class="act act--danger" data-act="remove" aria-label="${esc(t('admin.removeFile', { name: iso(f.name) }))}">${esc(t('admin.remove'))}</button>
      </div>
    </li>`;
}

function onFileListClick(e) {
  const toggle = e.target.closest('[data-toggle]');
  if (toggle) {
    const group = toggle.closest('.group');
    const folder = group.dataset.folder;
    const open = !group.classList.contains('is-open');
    group.classList.toggle('is-open', open);
    group.querySelector('.rows').hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    if (open) state.expanded.add(folder); else state.expanded.delete(folder);
    return;
  }
  const btn = e.target.closest('[data-act]');
  if (!btn) return;
  const path = btn.closest('.row').dataset.path;
  const file = state.files.find((f) => f.path === path);
  if (!file) return;
  if (btn.dataset.act === 'view') openPreview(file);
  if (btn.dataset.act === 'replace') openReplace(file);
  if (btn.dataset.act === 'remove') confirmRemove(file);
  if (btn.dataset.act === 'ocr') confirmOcr(file);
}

/* ==========================================================
   Documents: viewer
   Shows the file in the page (PDF in the browser's own viewer, Word and
   text files as text). Previous / Next step through the files the list
   shows now, so a folder can be reviewed one file after another.
   ========================================================== */
let previewFile = null;
let previewSeq = 0;

function viewerState(title, detail, withDownload) {
  const box = document.createElement('div');
  box.className = 'viewer__state';
  const strong = document.createElement('strong');
  strong.textContent = title;
  box.append(strong);
  if (detail) {
    const p = document.createElement('p');
    p.textContent = detail;
    box.append(p);
  }
  if (withDownload) {
    const a = document.createElement('a');
    a.className = 'btn btn--outline';
    a.href = contentUrl(previewFile.path, true);
    a.textContent = t('admin.downloadInstead');
    box.append(a);
  }
  return box;
}

function viewerNotice(text) {
  const p = document.createElement('p');
  p.className = 'viewer__notice';
  p.textContent = text;
  return p;
}

function updatePreviewNav() {
  const list = visibleFiles();
  const i = list.findIndex((f) => f.path === previewFile.path);
  $('#preview-prev').disabled = i <= 0;
  $('#preview-next').disabled = i < 0 || i >= list.length - 1;
  $('#preview-pos').textContent = i >= 0 ? t('admin.position', { n: i + 1, total: list.length }) : '';
}

async function showPreview(file) {
  previewFile = file;
  const seq = ++previewSeq;
  const ext = extOf(file.name);

  $('#preview-title').textContent = file.name;
  const badge = $('#preview-badge');
  badge.className = `badge badge--${ext}`;
  badge.textContent = ext.toUpperCase();
  $('#preview-folder').textContent = folderLabel(file.folder);
  $('#preview-size').textContent = formatSize(file.size);
  $('#preview-date').textContent = t('admin.modified', { date: formatDate(file.modified) });
  const download = $('#preview-download');
  download.href = contentUrl(file.path, true);
  download.setAttribute('download', file.name);
  download.setAttribute('aria-label', t('admin.downloadAria', { name: iso(file.name) }));
  updatePreviewNav();

  const body = $('#preview-body');
  body.classList.remove('has-notice');
  if (ext === 'pdf') {
    const frame = document.createElement('iframe');
    frame.className = 'viewer__frame';
    frame.title = file.name;
    frame.src = contentUrl(file.path);
    body.replaceChildren(frame);
    return;
  }

  body.replaceChildren(viewerState(t('admin.opening')));
  let data;
  try {
    data = await Auth.api(`/api/admin/files/preview?path=${encodeURIComponent(file.path)}`);
  } catch (err) {
    if (seq === previewSeq) body.replaceChildren(viewerState(t('admin.cantShow'), err.message, true));
    return;
  }
  if (seq !== previewSeq) return;   // another file was opened meanwhile

  if (!data.text) {
    body.replaceChildren(viewerState(t('admin.noText'), t('admin.noTextHint'), true));
    return;
  }
  const nodes = [];
  if (ext === 'docx') nodes.push(viewerNotice(t('admin.docxNotice')));
  if (data.truncated) nodes.push(viewerNotice(t('admin.truncatedNotice')));
  const pre = document.createElement('pre');
  pre.className = 'viewer__text';
  pre.dir = 'auto';
  pre.tabIndex = 0;
  pre.textContent = data.text;
  nodes.push(pre);
  body.classList.toggle('has-notice', nodes.length > 1);
  body.replaceChildren(...nodes);
}

function openPreview(file) {
  const dialog = $('#preview-dialog');
  if (!dialog.open) openDialog(dialog);
  showPreview(file);
}

function stepPreview(delta) {
  const list = visibleFiles();
  const next = list[list.findIndex((f) => f.path === previewFile.path) + delta];
  if (next) showPreview(next);
}

function initPreview() {
  const dialog = $('#preview-dialog');
  $('#preview-prev').addEventListener('click', () => stepPreview(-1));
  $('#preview-next').addEventListener('click', () => stepPreview(1));
  $('#preview-replace').addEventListener('click', () => {
    const file = previewFile;
    dialog.close();
    openReplace(file);
  });
  $('#preview-remove').addEventListener('click', () => {
    const file = previewFile;
    dialog.close();
    confirmRemove(file);
  });
  // Alt + Down / Up move between files; plain arrows keep scrolling the text
  dialog.addEventListener('keydown', (e) => {
    if (!e.altKey) return;
    if (e.key === 'ArrowDown') { e.preventDefault(); stepPreview(1); }
    if (e.key === 'ArrowUp') { e.preventDefault(); stepPreview(-1); }
  });
  // Unload the file when the viewer closes, so a big PDF stops using memory
  dialog.addEventListener('close', () => {
    previewSeq += 1;
    $('#preview-body').replaceChildren();
  });
}

/* ==========================================================
   Documents: replace
   ========================================================== */
let replaceTarget = null;
let replaceFile = null;

function renderReplaceTexts() {
  if (!replaceTarget) return;
  $('#replace-title').textContent = t('admin.replaceTitle', { name: iso(replaceTarget.name) });
  $('#replace-sub').textContent = t('admin.inFolder', { folder: iso(folderLabel(replaceTarget.folder)) });
  $('#replace-drop-text').textContent = replaceFile
    ? `${replaceFile.name} (${formatSize(replaceFile.size)})`
    : t('admin.dropNew');
}

function openReplace(file) {
  replaceTarget = file;
  replaceFile = null;
  $('#replace-form').reset();
  $('#replace-drop').classList.remove('has-file');
  renderReplaceTexts();
  $('#replace-choice').disabled = true;
  $('#replace-submit').disabled = true;
  $('#replace-keep').textContent = '-';
  $('#replace-new').textContent = '-';
  setError('#replace-error', '');
  openDialog($('#replace-dialog'));
}

function onReplacePick(file) {
  setError('#replace-error', '');
  replaceFile = null;
  if (!file) return;
  const problem = fileError(file);
  if (problem) {
    setError('#replace-error', problem);
    $('#replace-file').value = '';
    $('#replace-drop').classList.remove('has-file');
    renderReplaceTexts();
    $('#replace-choice').disabled = true;
    $('#replace-submit').disabled = true;
    return;
  }
  replaceFile = file;
  $('#replace-drop').classList.add('has-file');
  renderReplaceTexts();
  $('#replace-drop-text').dir = 'auto';
  $('#replace-keep').textContent = `${stemOf(replaceTarget.name)}.${extOf(file.name)}`;
  $('#replace-new').textContent = file.name;
  $('#replace-choice').disabled = false;
  $('#replace-submit').disabled = false;
}

async function submitReplace(e) {
  e.preventDefault();
  if (!replaceFile || !replaceTarget) return;
  const keep = $('#replace-form').elements.keep_name.value;
  const body = new FormData();
  body.append('path', replaceTarget.path);
  body.append('keep_name', keep);
  body.append('file', replaceFile);
  const submit = $('#replace-submit');
  submit.disabled = true;
  submit.textContent = t('admin.replacing');
  try {
    const res = await Auth.api('/api/admin/files/replace', { method: 'POST', body });
    $('#replace-dialog').close();
    const newName = res.file?.name || replaceFile.name;
    state.highlight = res.file?.path || '';
    if (res.file) state.expanded.add(res.file.folder);  // so the highlighted row is visible
    toast(t('admin.replacedToast', { name: iso(newName) }));
    await loadFiles({ quiet: true });
    setIndex(res.index);
  } catch (err) {
    setError('#replace-error', err.message);
    submit.disabled = false;
  } finally {
    submit.textContent = t('admin.replaceFile');
  }
}

/* ==========================================================
   Documents: add
   ========================================================== */
let addFile = null;

function renderAddFolders(selected) {
  const select = $('#add-folder');
  select.innerHTML = state.folders
    .map((f) => `<option value="${esc(f)}">${esc(folderLabel(f))}</option>`).join('');
  select.value = selected;
}

function renderAddDropText() {
  $('#add-drop-text').textContent = addFile ? `${addFile.name} (${formatSize(addFile.size)})` : t('admin.dropFile');
}

function openAdd() {
  addFile = null;
  $('#add-form').reset();
  const current = $('#folder-filter').value;
  renderAddFolders(current !== '__all' && state.folders.includes(current) ? current : '');
  $('#add-drop').classList.remove('has-file');
  renderAddDropText();
  $('#add-submit').disabled = true;
  setError('#add-error', '');
  openDialog($('#add-dialog'));
}

function onAddPick(file) {
  setError('#add-error', '');
  addFile = null;
  if (!file) return;
  const problem = fileError(file);
  if (problem) {
    setError('#add-error', problem);
    $('#add-file').value = '';
    $('#add-drop').classList.remove('has-file');
    renderAddDropText();
    $('#add-submit').disabled = true;
    return;
  }
  addFile = file;
  $('#add-drop').classList.add('has-file');
  renderAddDropText();
  $('#add-drop-text').dir = 'auto';
  $('#add-submit').disabled = false;
}

async function submitAdd(e) {
  e.preventDefault();
  if (!addFile) return;
  const body = new FormData();
  body.append('folder', $('#add-folder').value);
  body.append('file', addFile);
  const submit = $('#add-submit');
  submit.disabled = true;
  submit.textContent = t('admin.adding');
  try {
    const res = await Auth.api('/api/admin/files', { method: 'POST', body });
    $('#add-dialog').close();
    state.highlight = res.file?.path || '';
    if (res.file) state.expanded.add(res.file.folder);  // so the highlighted row is visible
    toast(t('admin.addedToast', { name: iso(res.file?.name || addFile.name) }));
    await loadFiles({ quiet: true });
    setIndex(res.index);
  } catch (err) {
    setError('#add-error', err.message);
    submit.disabled = false;
  } finally {
    submit.textContent = t('admin.addDocument');
  }
}

/* ==========================================================
   Documents: remove and OCR
   ========================================================== */
function confirmRemove(file) {
  confirmDialog({
    text: () => ({
      title: t('admin.removeTitle', { name: iso(file.name) }),
      body: [
        { text: t('admin.removeBody') },
        { text: t('admin.folderLine', { folder: iso(folderLabel(file.folder)) }), dir: true },
      ],
      label: t('admin.removeFileBtn'),
    }),
    danger: true,
    action: async () => {
      const res = await Auth.api('/api/admin/files/remove', { method: 'POST', body: { path: file.path } });
      toast(t('admin.removedToast', { name: iso(file.name) }));
      await loadFiles({ quiet: true });
      setIndex(res.index);
    },
  });
}

function confirmOcr(file) {
  confirmDialog({
    text: () => ({
      title: t('admin.ocrTitle', { name: iso(file.name) }),
      body: [
        { text: t('admin.ocrBody1') },
        { text: t('admin.ocrBody2') },
      ],
      label: t('admin.startOcr'),
    }),
    action: async () => {
      const res = await Auth.api('/api/admin/files/ocr', { method: 'POST', body: { path: file.path } });
      setIndex(res.index);
      toast(t('admin.ocrStarted'));
    },
  });
}

/* ==========================================================
   Documents: language switch
   ========================================================== */
function redrawDocuments() {
  renderIndexBar();
  renderJobResult();
  if (state.filesLoaded) {
    renderFolderFilter();
    renderFiles();
  } else {
    $('#file-list').innerHTML = `<div class="state">${esc(t('admin.loadingDocs'))}</div>`;
  }
  if ($('#replace-dialog').open) renderReplaceTexts();
  if ($('#add-dialog').open) {
    renderAddFolders($('#add-folder').value);
    renderAddDropText();
  }
  if ($('#preview-dialog').open && previewFile) {
    $('#preview-date').textContent = t('admin.modified', { date: formatDate(previewFile.modified) });
    $('#preview-folder').textContent = folderLabel(previewFile.folder);
    $('#preview-download').setAttribute('aria-label', t('admin.downloadAria', { name: iso(previewFile.name) }));
    updatePreviewNav();
  }
}
