// Planning de la semaine, maison par maison : cliquer un shift pour le modifier,
// le glisser pour le déplacer, ou importer le fichier Excel des plannings.
import { addDays, api, day, get, shortDay, today } from './api.js';
import {
  $, closeModal, colorFor, confirmed, empty, esc, hoursOf, loading, matchPerson, mondayOf, on, openModal, plural, run, saveColor, saveSchedule,
  shortLabel, state, toast, TYPES, userName, weekLabel, weekOf,
} from './common.js';
import { loadSchedules, scheduleById } from './people.js';
import { staffKey } from './staff_colors.js';

let monday = null;
let shifts = [];
let edit = null;
let dragged = null;
let request = 0;

export async function loadCalendar() {
  monday ??= mondayOf(today());
  const sel = $('calSite');
  if (sel.options.length <= 1) sel.innerHTML += state.sites.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join('');
  $('calLabel').textContent = weekLabel(monday);
  $('calBody').innerHTML = loading;
  const mine = ++request; // une réponse en retard ne remplace pas une semaine plus récente
  const list = await get('schedules', { start: monday, end: addDays(monday, 6) });
  if (mine !== request) return;
  shifts = list;
  on.renderCalendar();
}
on.calMove = (n) => {
  monday = n ? addDays(monday, n) : mondayOf(today());
  return loadCalendar();
};

function chipHtml(s, find) {
  const asked = s.is_open && s.claim_status === 'pending';
  const name = s.is_open ? (asked ? `${userName(s.claimed_by)} (asked)` : 'Open') : s.staff_name || '—';
  const cls = asked ? 'sc claim' : s.is_open ? 'sc open' : 'sc';
  const mark = !find ? '' : staffKey(name).includes(find) ? ' hit' : ' dim';
  const title = [name, hoursOf(s), s.individual, s.note].filter(Boolean).map(esc).join(' · ');
  const side = s.note ? '<b class="bdg" style="--b:var(--accent)">✎</b>' : s.individual ? `<i>${esc(s.individual)}</i>` : '';
  return `<div class="${cls}${mark}"${s.is_open ? '' : ` style="--c:${colorFor(name)}"`} draggable="true" data-drag="${s.id}" data-click="openShift('${s.id}')" title="${title}"><span>${esc(name)}</span>${side}</div>`;
}

on.renderCalendar = () => {
  const site = $('calSite').value;
  const find = staffKey($('calFind').value);
  const days = weekOf(monday);
  $('calBody').innerHTML = state.sites.filter((x) => !site || x.id === site).map((house) => {
    const list = shifts.filter((s) => s.site_id === house.id);
    if (!site && !list.length) return '';
    const types = TYPES.filter(([t]) => ['day', 'evening', 'overnight'].includes(t) || list.some((s) => s.shift_type === t));
    const staff = [...new Map(list.filter((s) => s.staff_name).map((s) => [staffKey(s.staff_name), s.staff_name.trim()])).values()]
      .sort((a, b) => a.localeCompare(b));
    const cell = (type, d) => {
      const here = list.filter((s) => s.shift_type === type && s.date === d).sort((a, b) => (a.individual ?? '').localeCompare(b.individual ?? ''));
      return `<td data-site="${house.id}" data-date="${d}" data-type="${type}">${here.map((s) => chipHtml(s, find)).join('')}<button class="cell-add" title="Add a shift" data-click="openShift(null,'${house.id}','${d}','${type}')">+</button></td>`;
    };
    return `<div class="cal-house">
      <div class="cal-house-hd"><div class="cal-house-name">${esc(house.name)}</div><div class="who-sub">${list.length} shifts · ${list.filter((s) => s.is_open).length} open</div></div>
      <div class="table-wrap"><table class="cal-grid"><thead><tr><th class="shift-col"></th>${days.map((d) => `<th class="${d === today() ? 'today' : ''}">${day(d).slice(0, 3)}<small>${shortLabel(d)}</small></th>`).join('')}</tr></thead>
      <tbody>${types.map(([t, label, hours]) => `<tr><td class="shift-h">${label}<small>${hours}</small></td>${days.map((d) => cell(t, d)).join('')}</tr>`).join('')}</tbody></table></div>
      ${staff.length ? `<div class="legend">${staff.map((n) => `<button style="--c:${colorFor(n)}" data-click="pickColor(this)" data-name="${esc(n)}" title="Change this color"><b></b>${esc(n)}</button>`).join('')}</div>` : ''}
    </div>`;
  }).join('') || empty('No shifts this week. Import the Excel schedule or add a shift.', '📅');
};

// Couleur d'un employé, gardée dans ce navigateur
on.pickColor = (btn) => {
  const { name } = btn.dataset;
  const rgb = getComputedStyle(btn.querySelector('b')).backgroundColor.match(/\d+/g).slice(0, 3);
  const input = Object.assign(document.createElement('input'), {
    type: 'color', value: `#${rgb.map((n) => Number(n).toString(16).padStart(2, '0')).join('')}`,
  });
  input.addEventListener('change', () => {
    saveColor(name, input.value);
    toast('Color saved in this browser');
    on.renderCalendar();
  });
  input.click();
};

// ── Glisser un shift vers un autre jour, horaire ou maison ───────────
const cellOf = (e) => e.target.closest?.('td[data-site]');
$('calBody').addEventListener('dragstart', (e) => {
  dragged = e.target.dataset?.drag;
  e.dataTransfer.effectAllowed = 'move';
  e.dataTransfer.setData('text/plain', 'shift');
});
$('calBody').addEventListener('dragover', (e) => {
  const td = cellOf(e);
  if (!td || !dragged) return;
  e.preventDefault();
  td.classList.add('drop');
});
$('calBody').addEventListener('dragleave', (e) => cellOf(e)?.classList.remove('drop'));
$('calBody').addEventListener('drop', async (e) => {
  const td = cellOf(e);
  const s = shifts.find((x) => x.id === dragged);
  dragged = null;
  if (!td || !s) return;
  e.preventDefault();
  td.classList.remove('drop');
  const { site, date, type } = td.dataset;
  const change = { ...(s.site_id !== site && { site_id: site }), ...(s.date !== date && { date }), ...(s.shift_type !== type && { shift_type: type }) };
  if (!Object.keys(change).length) return;
  try {
    if (await saveSchedule('PATCH', `schedules/${s.id}`, change)) toast('Shift moved');
    await loadCalendar();
  } catch (err) {
    toast(err.message, 'error');
  }
});

// ── Ajouter ou modifier un shift ─────────────────────────────────────
on.openShift = async (id = null, site = null, date = null, type = null) => {
  const s = edit = id ? (state.page === 'schedules' ? scheduleById(id) : shifts.find((x) => x.id === id)) : null;
  $('shiftTitle').textContent = s ? 'Edit shift' : 'Add shift';
  $('sh-site').innerHTML = state.sites.map((x) => `<option value="${x.id}">${esc(x.name)}</option>`).join('');
  $('sh-site').value = s?.site_id ?? site ?? ($('calSite').value || state.sites[0]?.id);
  $('sh-date').value = s?.date ?? date ?? today();
  $('sh-type').value = s?.shift_type ?? type ?? 'day';
  $('sh-ind').value = s?.individual ?? '';
  $('sh-note').value = s?.note ?? '';
  $('sh-open').checked = $('sh-staff').disabled = !!s?.is_open;
  $('sh-staff').value = s?.staff_name ?? '';
  const names = new Set([
    ...state.team.filter((t) => t.employee_id && t.status !== 'inactive').map((t) => t.full_name), ...shifts.map((x) => x.staff_name?.trim()),
  ].filter(Boolean));
  $('staffNames').innerHTML = [...names].sort().map((n) => `<option value="${esc(n)}">`).join('');
  $('sh-claim').textContent = s?.claim_status === 'pending' ? `⚑ ${userName(s.claimed_by)} asked for this shift — approve it in Approvals.` : '';
  $('sh-del').style.display = s ? '' : 'none';
  $('sh-history').innerHTML = '';
  openModal('shift');
  if (!s) return;
  const history = await get(`schedules/${s.id}/history`);
  if (edit !== s || !history.length) return;
  const text = (h) => [h.action.replaceAll('_', ' '), h.detail && `: ${h.detail}`, h.actor_id && ` — by ${userName(h.actor_id)}`].filter(Boolean).join('');
  $('sh-history').innerHTML = `<div class="hist"><div class="lbl">History</div>${history.map((h) => `<div class="hist-row">${esc(text(h))}<i>${shortDay(h.created_at)}</i></div>`).join('')}</div>`;
};
on.toggleOpen = (box) => ($('sh-staff').disabled = box.checked);
const reload = () => (state.page === 'schedules' ? loadSchedules() : loadCalendar());

on.saveShift = async (btn) => {
  const open = $('sh-open').checked;
  const staff = $('sh-staff').value.trim();
  if (!$('sh-date').value) return toast('Pick a date', 'error');
  if (!open && !staff) return toast('Enter a name or mark the shift open', 'error');
  const all = {
    site_id: $('sh-site').value, date: $('sh-date').value, shift_type: $('sh-type').value,
    individual: $('sh-ind').value.trim() || null, note: $('sh-note').value.trim() || null,
  };
  // En modification, seulement ce qui change : l'historique reste clair et les heures ne bougent pas
  const body = edit ? Object.fromEntries(Object.entries(all).filter(([k, v]) => v !== edit[k])) : all;
  if (open !== !!edit?.is_open) body.is_open = open;
  if (!open && staff !== edit?.staff_name) {
    const found = matchPerson(staff);
    if (found) body.employee_id = found.employee_id;
    else body.staff_name = staff;
  }
  if (!Object.keys(body).length) return closeModal('shift');
  let saved = false;
  await run(btn, async () => { saved = await saveSchedule(edit ? 'PATCH' : 'POST', edit ? `schedules/${edit.id}` : 'schedules', body); });
  if (!saved) return;
  closeModal('shift');
  toast(body.staff_name ? `Saved — no account is named “${staff}”, so they won't see it in the app` : edit ? 'Shift updated' : 'Shift added');
  await reload();
};
on.deleteShift = async (btn) => {
  if (!await confirmed('Delete this shift?', 'It disappears from the schedule and from the app.', 'Delete')) return;
  if (!await run(btn, () => api('DELETE', `schedules/${edit.id}`))) return;
  closeModal('shift');
  toast('Shift deleted', 'error');
  await reload();
};
/** Ouvre le calendrier sur une maison (depuis la carte). */
on.openHouseCalendar = async (id) => {
  await on.nav('calendar', document.querySelector('.nav-item[data-click*="calendar"]'));
  $('calSite').value = id;
  on.renderCalendar();
};

// ── Import Excel : le serveur lit le fichier, on montre, puis on remplace ──
let file = null;
let previews = 0;
on.pickFile = () => $('xlsxFile').click();
on.readScheduleFile = (input) => {
  [file] = input.files;
  if (!file) return;
  $('impBody').innerHTML = `<div class="who-sub" style="margin-bottom:12px">${esc(file.name)}</div>
    <div class="form-group"><label class="form-label">Import from</label><input class="form-input" type="date" id="impFrom" value="${today()}" data-change="previewImport()"/></div>
    <div id="impResult"></div>`;
  openModal('import');
  on.previewImport();
  input.value = ''; // pour pouvoir choisir encore le même fichier
};
function send(preview) {
  const form = new FormData();
  form.append('file', file);
  return api('POST', `schedules/import?from_date=${$('impFrom').value}&preview=${preview}`, form);
}
function previewHtml(r) {
  const houses = r.sheets.filter((x) => x.shifts);
  const sum = (key) => houses.reduce((n, x) => n + x[key], 0);
  const unknown = [...new Set(houses.flatMap((x) => x.names_without_account))].sort();
  return `${sum('changed_in_app') ? `<div class="claim-warn" style="margin:0 0 12px">⚠ ${plural(sum('changed_in_app'), 'shift')} changed in Shifty since the last import (swaps, open shifts taken, edits) will go back to what the Excel file says.</div>` : ''}
    ${r.imported ? `<div class="table-wrap"><table class="imp-table"><thead><tr><th>House</th><th>Weeks</th><th>Shifts</th><th>Open</th><th>Dates</th></tr></thead><tbody>${houses.map((x) => `<tr><td class="primary">${esc(x.site_name)}</td><td>${x.weeks}</td><td>${x.shifts}</td><td>${x.open_shifts}</td><td style="white-space:nowrap">${shortDay(x.date_from)} → ${shortDay(x.date_to)}</td></tr>`).join('')}</tbody></table></div>`
      : '<div class="claim-warn">No shift found from this day. Choose an earlier date, or check that the file is the NH Schedules workbook.</div>'}
    ${unknown.length ? `<div class="warn-list">Names without an account (imported, but they won't see their shifts in the app): ${esc(unknown.join(', '))}</div>` : ''}
    ${r.warnings.length ? `<div class="warn-list">${r.warnings.map((w) => `⚠ ${esc(w)}`).join('<br>')}</div>` : ''}
    ${sum('replaced') ? `<div class="card-foot" style="border:none;padding:12px 0 0">${plural(sum('replaced'), 'shift')} from the last import will be replaced. Shifts added by hand are kept.</div>` : ''}`;
}
on.previewImport = async () => {
  const mine = ++previews;
  $('impGo').disabled = true;
  if (!$('impFrom').value) return;
  $('impResult').innerHTML = loading.replace('Loading', 'Reading the Excel file');
  let html;
  let ready = false;
  try {
    const r = await send(true);
    html = previewHtml(r);
    ready = r.imported > 0;
  } catch (e) {
    html = `<div class="claim-warn">${esc(e.message)}</div>`;
  }
  if (mine !== previews) return;
  $('impResult').innerHTML = html;
  $('impGo').disabled = !ready;
};
on.runImport = async (btn) => {
  let r;
  if (!await run(btn, async () => { r = await send(false); })) return;
  closeModal('import');
  toast(`Schedule imported — ${plural(r.imported, 'shift')}`);
  monday = mondayOf(r.sheets.map((x) => x.date_from).filter(Boolean).sort()[0] ?? today());
  await loadCalendar();
};
