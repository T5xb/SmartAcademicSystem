/* ==========================================================
   Rushd - Admin console: accounts
   ========================================================== */

/* ==========================================================
   Accounts
   ========================================================== */
const ROLES = ['student', 'advisor', 'admin'];
const roleLabel = (role) => (ROLES.includes(role) ? t(`role.${role}`) : role);

/* Your own role is shown, not editable (the server refuses it too). */
function roleCell(u, me) {
  if (u.id === me) return `<span class="badge">${esc(roleLabel(u.role))}</span>`;
  return `
    <select class="input input--role" data-urole aria-label="${esc(t('admin.roleFor', { name: iso(u.name) }))}">
      ${ROLES.map((r) => `<option value="${r}"${r === u.role ? ' selected' : ''}>${esc(roleLabel(r))}</option>`).join('')}
    </select>`;
}

/* Students: pick their academic advisor. Advisors: how many students they have. */
function studentCountLabel(n) {
  if (!n) return t('admin.studentCountNone');
  return n === 1 ? t('admin.studentCountOne') : t('admin.studentCount', { n });
}

function advisorCell(u) {
  if (u.role === 'advisor') return `<span class="cell-muted">${esc(studentCountLabel(u.student_count || 0))}</span>`;
  if (u.role !== 'student') return '<span class="cell-muted">—</span>';
  // Girls are advised by women and boys by men (anyone when a gender isn't set).
  const advisors = state.users.filter((a) => (
    a.role === 'advisor' && a.active && (!u.gender || !a.gender || a.gender === u.gender)
  ));
  return `
    <select class="input input--role input--advisor" data-uadvisor aria-label="${esc(t('admin.advisorFor', { name: iso(u.name) }))}">
      <option value=""${u.advisor_id ? '' : ' selected'}>${esc(t(advisors.length ? 'admin.noAdvisor' : 'admin.noMatchingAdvisor'))}</option>
      ${advisors.map((a) => `<option value="${esc(a.id)}"${a.id === u.advisor_id ? ' selected' : ''}>${esc(a.name)}</option>`).join('')}
    </select>`;
}

function genderCell(u) {
  if (u.role === 'admin') return '<span class="cell-muted">—</span>';
  const options = [['', 'admin.genderUnset'], ['male', 'admin.male'], ['female', 'admin.female']];
  return `
    <select class="input input--role" data-ugender aria-label="${esc(t('admin.genderFor', { name: iso(u.name) }))}">
      ${options.map(([v, key]) => `<option value="${v}"${v === (u.gender || '') ? ' selected' : ''}>${esc(t(key))}</option>`).join('')}
    </select>`;
}

async function changeGender(user, select) {
  select.disabled = true;
  try {
    await Auth.api(`/api/admin/users/${encodeURIComponent(user.id)}`, { method: 'PATCH', body: { gender: select.value } });
    toast(t('admin.genderChanged', { name: iso(user.name) }));
    await loadUsers();
  } catch (err) {
    toast(err.message, 'error');
    renderUsers();
  }
}

async function changeAdvisor(user, select) {
  const advisorId = select.value || null;
  select.disabled = true;
  try {
    await Auth.api(`/api/admin/users/${encodeURIComponent(user.id)}`, { method: 'PATCH', body: { advisor_id: advisorId } });
    const advisor = state.users.find((a) => a.id === advisorId);
    toast(advisor
      ? t('admin.advisorSet', { name: iso(user.name), advisor: iso(advisor.name) })
      : t('admin.advisorCleared', { name: iso(user.name) }));
    await loadUsers();
  } catch (err) {
    toast(err.message, 'error');
    renderUsers();
  }
}

async function loadUsers() {
  if (!state.usersLoaded) $('#user-list').innerHTML = `<div class="state">${esc(t('admin.loadingAccounts'))}</div>`;
  try {
    state.users = (await Auth.api('/api/admin/users')).users || [];
    state.usersLoaded = true;
    renderUsers();
  } catch (err) {
    if (!state.usersLoaded) {
      $('#user-list').innerHTML = `<div class="state state--error"><strong>${esc(t('admin.loadAccountsFail'))}</strong>${esc(err.message)}</div>`;
    } else {
      toast(err.message, 'error');
    }
  }
}

function visibleUsers() {
  const q = $('#user-search').value.trim().toLowerCase();
  const role = $('#role-filter').value;
  return state.users.filter((u) => (
    (!role || u.role === role) &&
    (!q || u.name.toLowerCase().includes(q) || u.username.toLowerCase().includes(q))
  ));
}

function statusBadge(u) {
  if (!u.active) return `<span class="badge badge--danger">${esc(t('admin.statusDisabled'))}</span>`;
  if (u.must_change_password) return `<span class="badge badge--warn">${esc(t('admin.statusTemp'))}</span>`;
  return `<span class="badge badge--primary">${esc(t('admin.statusActive'))}</span>`;
}

function renderUsers() {
  const users = visibleUsers();
  $('#user-count').textContent = t('admin.accountCount', { shown: users.length, total: state.users.length });
  if (!users.length) {
    $('#user-list').innerHTML = state.users.length
      ? `<div class="state"><strong>${esc(t('admin.noAccountsMatch'))}</strong>${esc(t('admin.noAccountsMatchHint'))}</div>`
      : `<div class="state"><strong>${esc(t('admin.noAccounts'))}</strong>${esc(t('admin.noAccountsHint'))}</div>`;
    return;
  }
  const me = Auth.user?.id;
  $('#user-list').innerHTML = `
    <div class="table-wrap">
      <table class="table">
        <thead>
          <tr><th>${esc(t('admin.name'))}</th><th>${esc(t('admin.id'))}</th><th>${esc(t('admin.role'))}</th><th>${esc(t('admin.gender'))}</th><th>${esc(t('admin.advisor'))}</th><th>${esc(t('admin.status'))}</th><th>${esc(t('admin.created'))}</th><th><span class="sr-only">${esc(t('admin.actions'))}</span></th></tr>
        </thead>
        <tbody>
          ${users.map((u) => `
            <tr data-id="${esc(u.id)}">
              <td class="cell-name" data-label="${esc(t('admin.name'))}"><span dir="auto">${esc(u.name)}</span>${u.id === me ? `<span class="you">${esc(t('admin.you'))}</span>` : ''}</td>
              <td class="cell-mono" data-label="${esc(t('admin.id'))}" dir="auto">${esc(u.username)}</td>
              <td data-label="${esc(t('admin.role'))}">${roleCell(u, me)}</td>
              <td data-label="${esc(t('admin.gender'))}">${genderCell(u)}</td>
              <td data-label="${esc(t('admin.advisor'))}">${advisorCell(u)}</td>
              <td data-label="${esc(t('admin.status'))}">${statusBadge(u)}</td>
              <td class="cell-muted" data-label="${esc(t('admin.created'))}">${esc(formatDate(u.created_at))}</td>
              <td class="cell-actions">${u.id === me ? '' : `
                <button type="button" class="act" data-uact="toggle">${esc(t(u.active ? 'admin.disable' : 'admin.enable'))}</button>
                <button type="button" class="act" data-uact="reset">${esc(t('admin.resetPassword'))}</button>`}
              </td>
            </tr>`).join('')}
        </tbody>
      </table>
    </div>`;
}

function onUserListClick(e) {
  const btn = e.target.closest('[data-uact]');
  if (!btn) return;
  const user = state.users.find((u) => u.id === btn.closest('tr').dataset.id);
  if (!user) return;
  if (btn.dataset.uact === 'toggle') toggleUser(user, btn);
  if (btn.dataset.uact === 'reset') confirmReset(user);
}

function onUserListChange(e) {
  const genderSelect = e.target.closest('[data-ugender]');
  if (genderSelect) {
    const account = state.users.find((u) => u.id === genderSelect.closest('tr').dataset.id);
    if (account && genderSelect.value !== (account.gender || '')) changeGender(account, genderSelect);
    return;
  }
  const advisorSelect = e.target.closest('[data-uadvisor]');
  if (advisorSelect) {
    const student = state.users.find((u) => u.id === advisorSelect.closest('tr').dataset.id);
    if (student && (advisorSelect.value || null) !== (student.advisor_id || null)) changeAdvisor(student, advisorSelect);
    return;
  }
  const select = e.target.closest('[data-urole]');
  if (!select) return;
  const user = state.users.find((u) => u.id === select.closest('tr').dataset.id);
  if (!user || select.value === user.role) return;
  confirmRoleChange(user, select.value);
}

function confirmRoleChange(user, role) {
  // Cancel puts the dropdown back; after a change it shows the saved role.
  $('#confirm-dialog').addEventListener('close', renderUsers, { once: true });
  confirmDialog({
    text: () => ({
      title: t('admin.roleTitle', { name: iso(user.name), role: roleLabel(role) }),
      body: [
        { text: t('admin.roleBody', { from: roleLabel(user.role), to: roleLabel(role) }) },
        ...(role === 'admin'
          ? [{ text: t('admin.roleAdminWarn'), warn: true }]
          : []),
        ...(user.role === 'advisor' && user.student_count
          ? [{ text: t('admin.studentsReleased', { n: user.student_count }), warn: true }]
          : []),
      ],
      label: t('admin.changeRole'),
    }),
    action: async () => {
      await Auth.api(`/api/admin/users/${encodeURIComponent(user.id)}`, { method: 'PATCH', body: { role } });
      toast(t('admin.roleChanged', { name: iso(user.name), role: roleLabel(role) }));
      await loadUsers();
    },
  });
}

async function toggleUser(user, btn) {
  btn.disabled = true;
  try {
    await Auth.api(`/api/admin/users/${encodeURIComponent(user.id)}`, { method: 'PATCH', body: { active: !user.active } });
    toast(t(user.active ? 'admin.disabledToast' : 'admin.enabledToast', { name: iso(user.name) }));
    if (user.active && user.role === 'advisor' && user.student_count) {
      toast(t('admin.studentsReleased', { n: user.student_count }));
    }
    await loadUsers();
  } catch (err) {
    toast(err.message, 'error');
    btn.disabled = false;
  }
}

function confirmReset(user) {
  confirmDialog({
    text: () => ({
      title: t('admin.resetTitle', { name: iso(user.name) }),
      body: [{ text: t('admin.resetBody') }],
      label: t('admin.resetPassword'),
    }),
    action: async () => {
      const res = await Auth.api(`/api/admin/users/${encodeURIComponent(user.id)}/reset-password`, { method: 'POST' });
      $('#confirm-dialog').close();
      showSecret({ titleKey: 'admin.tempPassword', name: user.name, username: user.username, password: res.temporary_password });
      loadUsers();
    },
  });
}

function openAddAccount() {
  $('#account-form').reset();
  setError('#account-error', '');
  $('#account-submit').disabled = false;
  openDialog($('#account-dialog'));
}

async function submitAccount(e) {
  e.preventDefault();
  const name = $('#account-name').value.trim();
  const username = $('#account-username').value.trim();
  const role = $('#account-role').value;
  const gender = $('#account-gender').value;
  if (!name) return setError('#account-error', t('admin.errName'));
  if (!/^[A-Za-z0-9._@-]{3,60}$/.test(username)) {
    return setError('#account-error', t('admin.errId'));
  }
  setError('#account-error', '');
  const submit = $('#account-submit');
  submit.disabled = true;
  try {
    const res = await Auth.api('/api/admin/users', { method: 'POST', body: { username, name, role, gender } });
    $('#account-dialog').close();
    showSecret({ titleKey: 'admin.accountCreated', name: res.user.name, username: res.user.username, password: res.temporary_password });
    loadUsers();
  } catch (err) {
    setError('#account-error', err.message);
    submit.disabled = false;
  }
}

function redrawAccounts() {
  if (state.usersLoaded) renderUsers();
  else if (!$('#panel-accounts').hidden) $('#user-list').innerHTML = `<div class="state">${esc(t('admin.loadingAccounts'))}</div>`;
}
