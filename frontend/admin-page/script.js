/* ==========================================================
   Rushd - Admin console: tabs and start-up (loaded last)
   ========================================================== */

/* ==========================================================
   Tabs
   ========================================================== */
function selectTab(name) {
  const tabs = { docs: $('#tab-docs'), accounts: $('#tab-accounts'), courses: $('#tab-courses') };
  Object.entries(tabs).forEach(([key, tab]) => {
    const on = key === name;
    tab.classList.toggle('is-active', on);
    tab.setAttribute('aria-selected', String(on));
    tab.tabIndex = on ? 0 : -1;
    $(`#panel-${key}`).hidden = !on;
  });
  if (name === 'accounts' && !state.usersLoaded) loadUsers();
  if (name === 'courses' && !courses.loaded) loadCourses();
}

function initTabs() {
  const order = ['docs', 'accounts', 'courses'];
  order.forEach((name, i) => {
    const tab = $(`#tab-${name}`);
    tab.addEventListener('click', () => selectTab(name));
    tab.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      const next = order[(i + (e.key === 'ArrowRight' ? 1 : order.length - 1)) % order.length];
      selectTab(next);
      $(`#tab-${next}`).focus();
    });
  });
}

/* ==========================================================
   Init
   ========================================================== */
function init() {
  initTabs();
  initDialogs();

  $('#sign-out-btn').addEventListener('click', () => Auth.signOut());

  // Documents
  $('#file-search').addEventListener('input', renderFiles);
  $('#folder-filter').addEventListener('change', renderFiles);
  $('#file-list').addEventListener('click', onFileListClick);
  initPreview();
  $('#add-doc-btn').addEventListener('click', openAdd);
  wireDropZone({ drop: '#replace-drop', input: '#replace-file', onPick: onReplacePick });
  wireDropZone({ drop: '#add-drop', input: '#add-file', onPick: onAddPick });
  $('#replace-form').addEventListener('submit', submitReplace);
  $('#add-form').addEventListener('submit', submitAdd);

  // Accounts
  $('#user-search').addEventListener('input', renderUsers);
  $('#role-filter').addEventListener('change', renderUsers);
  $('#user-list').addEventListener('click', onUserListClick);
  $('#user-list').addEventListener('change', onUserListChange);
  $('#add-account-btn').addEventListener('click', openAddAccount);
  $('#account-form').addEventListener('submit', submitAccount);
  $('#secret-copy').addEventListener('click', copySecret);

  // Course schedule (Excel)
  $('#course-search').addEventListener('input', renderCourses);
  $('#seat-filter').addEventListener('change', renderCourses);
  $('#courses-upload-btn').addEventListener('click', () => $('#courses-file').click());
  $('#courses-file').addEventListener('change', (e) => {
    const file = e.target.files[0];
    e.target.value = '';
    if (file) uploadCourses(file);
  });
  $('#courses-reset').addEventListener('click', confirmResetCourses);

  // Redraw everything the script wrote when the language switches
  I18n.onChange(() => {
    redrawCourses();
    redrawDocuments();
    redrawAccounts();
    if ($('#confirm-dialog').open) renderConfirmText();
    if ($('#secret-dialog').open) renderSecret();
  });

  renderConfirmText();
  renderIndexBar();
  loadFiles();
}

Auth.requireRole('admin').then((user) => {
  Auth.fillUser(user);
  init();
});
