// Employees, Individuals et Schedules.
import { addDays, api, day, get, today } from './api.js';
import {
  $, ask, avEl, closeModal, confirmed, empty, esc, hoursOf, loadGlobals, on, openModal, person, ROLES, run, shiftBadge, siteName, state, toast,
} from './common.js';
import { allResidents } from './dashboard.js';

const siteOptions = () => `<option value="">Select…</option>${state.sites.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join('')}`;

// ── Employees ────────────────────────────────────────────────────────
const url = (t) => `employees/${encodeURIComponent(t.employee_id)}`;

export async function loadEmployees() {
  await loadGlobals();
  const order = { invited: 0, inactive: 2 };
  const list = [...state.team].sort((a, b) => (order[a.status] ?? 1) - (order[b.status] ?? 1) || a.full_name.localeCompare(b.full_name));
  $('empBody').innerHTML = `<div class="table-wrap"><table>
    <thead><tr><th>Name</th><th>Email</th><th>Account</th><th>Title</th><th>Houses</th><th>Hourly rate</th><th></th></tr></thead>
    <tbody>${list.map(employeeRow).join('')}</tbody></table></div>`;
}
function employeeRow(t) {
  const [cls, label] = { invited: ['badge-orange', 'Invited'], inactive: ['badge-rose', 'Blocked'] }[t.status] ?? ['badge-green', 'Active'];
  const can = t.can_edit && t.employee_id;
  const gray = (text) => `<span style="color:var(--text3)">${text}</span>`;
  const button = (text, action) => `<button class="btn btn-ghost btn-sm" data-click="${action}">${text}</button>`;
  const house = (id, extra) => `<span class="badge badge-purple">${esc(siteName(id))}${extra ? ` <span style="cursor:pointer;opacity:.7" title="Remove this house" data-click="removeHouse('${t.id}','${id}')">✕</span>` : ''}</span>`;
  const houses = `<div style="display:flex;flex-wrap:wrap;gap:4px;align-items:center">${t.site_id ? house(t.site_id) : ''}${t.extra_site_ids.map((id) => house(id, true)).join('')}${button('+', `addHouse('${t.id}')`)}</div>`;
  const act = {
    invited: button('New code', `newCode('${t.id}',this)`), inactive: button('Restore access', `setStatus('${t.id}','active',this)`),
  }[t.status] ?? button('Block', `setStatus('${t.id}','inactive',this)`);
  return `<tr${t.status === 'invited' ? ' style="background:color-mix(in srgb,var(--orange) 5%,transparent)"' : ''}>
    <td><div style="display:flex;align-items:center;gap:10px">${avEl(t.full_name)}<div><span class="primary">${esc(t.full_name)}</span><div class="who-sub">${esc(t.employee_id ?? 'No ID')}</div></div></div></td>
    <td>${esc(t.email ?? '—')}</td>
    <td><span class="badge ${cls}">${label}</span></td>
    <td>${esc(ROLES[t.role] ?? t.role)}</td>
    <td>${can ? houses : gray('All houses')}</td>
    <td>${can ? button(t.hourly_rate != null ? `$${Number(t.hourly_rate).toFixed(2)}/h` : 'Set rate', `setRate('${t.id}')`) : gray('Private')}</td>
    <td style="text-align:right;white-space:nowrap">${can ? act : ''}</td>
  </tr>`;
}
on.setStatus = async (id, status, btn) => {
  const t = person(id);
  const block = status === 'inactive';
  if (block && !await confirmed(`Block ${t.full_name}?`, 'They lose access to the app right away. Their hours and reports are kept.', 'Block')) return;
  if (!await run(btn, () => api('PATCH', `${url(t)}/status`, { status }))) return;
  toast(block ? 'Account blocked' : 'Access restored', block ? 'error' : 'success');
  await loadEmployees();
};
on.setRate = async (id) => {
  const t = person(id);
  const v = await ask(`Hourly rate for ${t.full_name}`, { text: 'In dollars. Leave empty to remove it.', type: 'number', value: t.hourly_rate ?? '', button: 'Save' });
  if (v === null) return;
  await api('PATCH', url(t), { hourly_rate: v || null });
  toast(v ? `Rate set to $${Number(v).toFixed(2)}/h` : 'Rate removed');
  await loadEmployees();
};
on.addHouse = async (id) => {
  const t = person(id);
  const left = state.sites.filter((s) => s.id !== t.site_id && !t.extra_site_ids.includes(s.id));
  if (!left.length) return toast('This person already has every house');
  const site = await ask(`Add a house for ${t.full_name}`, {
    text: 'They will see its schedule, open shifts and messages.', options: left.map((s) => [s.id, s.name]), button: 'Add',
  });
  if (!site) return;
  await api('POST', `sites/${site}/staff`, { employee_id: t.employee_id });
  toast(`${siteName(site)} added`);
  await loadEmployees();
};
on.removeHouse = async (id, site) => {
  const t = person(id);
  if (!await confirmed(`Remove ${siteName(site)}?`, `${t.full_name} will no longer see this house in the app.`, 'Remove')) return;
  await api('DELETE', `sites/${site}/staff/${encodeURIComponent(t.employee_id)}`);
  toast(`${siteName(site)} removed`, 'error');
  await loadEmployees();
};
const showCode = (name, code) => confirmed(`Code for ${name}: ${code}`,
  'They open Shifty, choose “Join your team”, then enter their employee ID and this code. It works for 48 hours and is shown only once.', 'Done');
on.newCode = async (id, btn) => {
  let r;
  if (await run(btn, async () => { r = await api('POST', `${url(person(id))}/activate-code`); })) await showCode(person(id).full_name, r.activation_code);
};
on.openEmployee = () => {
  for (const id of ['e-fn', 'e-ln', 'e-id', 'e-email']) $(id).value = '';
  $('e-role').value = 'employee';
  $('e-site').innerHTML = siteOptions();
  openModal('emp');
};
on.saveEmployee = async (btn) => {
  const [first, last, id, email, site] = ['e-fn', 'e-ln', 'e-id', 'e-email', 'e-site'].map((x) => $(x).value.trim());
  if (!first || !id || !site) return toast('First name, employee ID and primary site are required', 'error');
  const body = { full_name: `${first} ${last}`.trim(), employee_id: id, email: email || null, role: $('e-role').value, site_id: site };
  let r;
  if (!await run(btn, async () => { r = await api('POST', 'employees', body); })) return;
  closeModal('emp');
  await Promise.all([showCode(body.full_name, r.activation_code), loadEmployees()]); // le code n'est donné qu'une fois
};

// ── Individuals ──────────────────────────────────────────────────────
const TAGS = { 'r-al': 'allergies', 'r-di': 'dietary', 'r-bh': 'behaviors', 'r-lk': 'likes' };
const tags = {};
let residents = [];
let editing = null;

export async function loadIndividuals() {
  residents = (await allResidents()).sort((a, b) => a.full_name.localeCompare(b.full_name));
  const clip = 'max-width:170px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text2)';
  $('resBody').innerHTML = residents.length ? `<div class="table-wrap"><table>
    <thead><tr><th>Name</th><th>Site</th><th>Allergies</th><th>Behaviors</th><th>Likes</th><th></th></tr></thead>
    <tbody>${residents.map((r) => `<tr>
      <td><div style="display:flex;align-items:center;gap:10px">${avEl(r.full_name)}<span class="primary">${esc(r.full_name)}</span></div></td>
      <td>${esc(siteName(r.site_id))}</td>
      <td>${r.allergies.map((a) => `<span class="badge badge-rose" style="margin:1px">${esc(a)}</span>`).join('') || '<span style="color:var(--text3)">None</span>'}</td>
      <td style="${clip}">${esc(r.behaviors.join(', ') || '—')}</td>
      <td style="${clip}">${esc(r.likes.join(', ') || '—')}</td>
      <td style="text-align:right"><button class="btn btn-ghost btn-sm" data-click="openResident('${r.id}')">Edit</button></td>
    </tr>`).join('')}</tbody></table></div>` : empty('No individuals yet', '👥');
}
function drawTags(box) {
  $(box).innerHTML = tags[box].map((t, i) => `<span class="tag">${esc(t)}<span class="tag-x" data-click="removeTag('${box}',${i})">✕</span></span>`).join('');
}
on.addTag = (box, input) => {
  const v = $(input).value.trim();
  if (!v) return;
  tags[box].push(v);
  $(input).value = '';
  drawTags(box);
};
on.removeTag = (box, i) => {
  tags[box].splice(i, 1);
  drawTags(box);
};
on.openResident = (id = null) => {
  const r = editing = residents.find((x) => x.id === id) ?? null;
  $('resTitle').textContent = r ? 'Edit Individual' : 'Add Individual';
  $('resSave').textContent = r ? 'Save' : 'Add Individual';
  $('r-name').value = r?.full_name ?? '';
  $('r-dob').value = r?.date_of_birth ?? '';
  $('r-site').innerHTML = siteOptions();
  $('r-site').value = r?.site_id ?? '';
  $('r-med').value = r?.medical_notes ?? '';
  $('r-imp').value = r?.important_notes ?? '';
  for (const [box, key] of Object.entries(TAGS)) {
    tags[box] = [...(r?.[key] ?? [])];
    $(`${box}-in`).value = '';
    drawTags(box);
  }
  openModal('res');
};
on.saveResident = async (btn) => {
  const name = $('r-name').value.trim();
  const site = $('r-site').value;
  if (!name || !site) return toast('Name and site are required', 'error');
  for (const box of Object.keys(TAGS)) on.addTag(box, `${box}-in`); // un mot écrit sans cliquer « Add » compte aussi
  const body = {
    full_name: name, date_of_birth: $('r-dob').value || null, medical_notes: $('r-med').value.trim() || null, important_notes: $('r-imp').value.trim() || null,
    ...Object.fromEntries(Object.entries(TAGS).map(([box, key]) => [key, tags[box]])),
  };
  const save = () => (editing ? api('PATCH', `residents/${editing.id}`, { ...body, site_id: site }) : api('POST', `sites/${site}/residents`, body));
  if (!await run(btn, save)) return;
  closeModal('res');
  toast(editing ? 'Individual saved' : 'Individual added');
  await loadIndividuals();
};

// ── Schedules ────────────────────────────────────────────────────────
let next = [];
export const scheduleById = (id) => next.find((s) => s.id === id);
export async function loadSchedules() {
  next = (await get('schedules', { start: today(), end: addDays(today(), 6) }))
    .filter((s) => new Date(s.end_at) > new Date()).sort((a, b) => (a.start_at < b.start_at ? -1 : 1)).slice(0, 60);
  $('schedBody').innerHTML = next.length ? `<div class="table-wrap"><table>
    <thead><tr><th>Employee</th><th>Site</th><th>Date</th><th>Shift</th></tr></thead>
    <tbody>${next.map((s) => `<tr style="cursor:pointer" data-click="openShift('${s.id}')">
      <td><div style="display:flex;align-items:center;gap:10px">${avEl(s.staff_name ?? 'Open')}<span class="primary">${esc(s.is_open ? 'Open shift' : s.staff_name ?? '—')}</span></div></td>
      <td>${esc(siteName(s.site_id))}</td><td>${day(s.date)}</td><td>${shiftBadge(s.shift_type)} <span class="who-sub">${hoursOf(s)}</span></td>
    </tr>`).join('')}</tbody></table></div>` : empty('No schedules yet', '📅');
}
