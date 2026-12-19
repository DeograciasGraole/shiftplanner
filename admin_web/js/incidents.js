import { addDays, api, day, get, isoDay, shortDay, time, today } from './api.js';
import { $, chip, empty, esc, on, ROLES, run, setBadge, siteName, toast } from './common.js';

const STATUS = { submitted: ['New', 'var(--rose)'], in_review: ['In review', 'var(--orange)'], closed: ['Closed', 'var(--green)'] };
const NEXT = { submitted: ['in_review', 'Mark in review →'], in_review: ['closed', 'Close incident ✓'], closed: ['in_review', 'Reopen'] };
let list = [];
let filter = 'all';
let chosen = null;

function shortCat(c) {
  const s = c.split(' – ')[0];
  return s.length > 34 ? `${s.slice(0, 32)}…` : s;
}
function catColor(c) {
  const has = (...words) => words.some((w) => c.toLowerCase().includes(w));
  if (has('seizure')) return 'var(--magenta)';
  if (has('fall')) return 'var(--blue)';
  if (has('medication')) return 'var(--green)';
  if (has('behavior', 'restraint')) return 'var(--orange)';
  return 'var(--rose)';
}
const catChip = (c) => chip(shortCat(c), catColor(c));
function when(v) {
  const d = isoDay(v);
  return d === today() ? 'Today' : d === addDays(today(), -1) ? 'Yesterday' : shortDay(v);
}

export async function loadIncidents() {
  list = (await get('incidents')).sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
  const sel = $('incSite');
  const cur = sel.value;
  const ids = [...new Set(list.map((i) => i.site_id))];
  sel.innerHTML = `<option value="">All houses</option>${ids.map((id) => `<option value="${id}">${esc(siteName(id))}</option>`).join('')}`;
  sel.value = ids.includes(cur) ? cur : '';
  on.renderIncidents();
}
on.setIncFilter = (f) => {
  filter = f;
  on.renderIncidents();
};
on.selectIncident = (id) => {
  chosen = id;
  on.renderIncidents();
};

on.renderIncidents = () => {
  setBadge('incBadge', list.filter((i) => i.status === 'submitted').length);
  const here = list.filter((i) => !$('incSite').value || i.site_id === $('incSite').value);
  const only = (k) => (k === 'all' ? here : here.filter((i) => i.status === k));
  $('incFilters').innerHTML = [['all', 'All'], ...Object.entries(STATUS).map(([k, [label]]) => [k, label])]
    .map(([k, label]) => `<button class="pill ${filter === k ? 'active' : ''}" data-click="setIncFilter('${k}')">${label} ${only(k).length}</button>`).join('');
  const rows = only(filter);
  if (!rows.length) {
    $('incList').innerHTML = empty('No incidents here', '✓');
    $('incDetail').innerHTML = empty('Select an incident');
    return;
  }
  if (!rows.some((i) => i.id === chosen)) chosen = rows[0].id;
  $('incList').innerHTML = rows.map((i) => `<div class="inc-row ${i.id === chosen ? 'sel' : ''}" data-click="selectIncident('${i.id}')">
    <div class="inc-row-top"><div class="inc-name">${esc(i.individual)}</div>${chip(...STATUS[i.status])}</div>
    <div class="chips">${i.categories.slice(0, 3).map(catChip).join('')}${i.categories.length > 3 ? chip(`+${i.categories.length - 3}`, 'var(--text2)') : ''}</div>
    <div class="inc-meta">${esc(i.site_name)} · ${when(i.occurred_at)}, ${time(i.occurred_at)} · by ${esc(i.reporter_name)}</div>
  </div>`).join('');
  drawDetail(rows.find((i) => i.id === chosen));
};

// ── Le rapport choisi ────────────────────────────────────────────────
const GROUPS = { seizure: 'Seizure', behavior: 'Behavior', fall: 'Fall', medication_refusal: 'Medication refusal' };
const KEYS = {
  duration_minutes: 'Duration (min)', ems_called: 'EMS called', types: 'Behaviors', prn_given: 'PRN given', prn: 'PRN',
  restraint_minutes: 'Restraint (min)', location: 'Where',
};
const keyLabel = (k) => KEYS[k] ?? (k[0].toUpperCase() + k.slice(1)).replaceAll('_', ' ');
const value = (v) => (v === true ? 'Yes' : v === false ? 'No' : Array.isArray(v) ? v.join(', ') : v);
const kv = (a, b) => `<div class="kv"><span>${esc(a)}</span><span>${esc(b)}</span></div>`;

function drawDetail(i) {
  const [next, label] = NEXT[i.status];
  const para = (t, v) => (v ? `<div class="lbl">${t}</div><div class="para">${esc(v)}</div>` : '');
  const details = Object.entries(GROUPS).map(([k, title]) => {
    const rows = Object.entries(i.details[k] ?? {}).filter(([, v]) => v != null && v !== '').map(([a, b]) => kv(keyLabel(a), value(b))).join('');
    return rows && `<div class="lbl" style="margin-top:4px">${title} details</div>${rows}<div style="height:8px"></div>`;
  }).join('');
  const check = i.body_check;
  const marks = (who) => check.marks.filter((m) => m.person === who).map((m) => `<div class="mark"><b>●</b> ${esc(m.label)} <span style="color:var(--text3)">(${m.view})</span><br><span style="color:var(--text2)">${esc(m.types.join(', '))}${m.note ? ` — ${esc(m.note)}` : ''}</span></div>`).join('');
  const clear = (ok) => `<div class="mark" style="color:var(${ok ? '--green' : '--text3'})">${ok ? 'No injury' : 'No marks recorded'}</div>`;
  const told = (n) => kv(`${n.relationship} — ${n.name}`, [n.contacted_at && `${shortDay(n.contacted_at)}, ${time(n.contacted_at)}`, n.method, n.by_whom && `by ${n.by_whom}`].filter(Boolean).join(' · '));
  const boxes = [
    ['Date', `${day(i.occurred_at)}, ${isoDay(i.occurred_at).slice(0, 4)}`], ['Time', time(i.occurred_at)],
    ['Location', [i.site_name, i.location].filter(Boolean).join(' · ')], ['Reported by', `${i.reporter_name} · ${ROLES[i.reporter_role] ?? i.reporter_role}`],
  ];
  $('incDetail').innerHTML = `
    <div class="inc-hd">
      <div style="flex:1"><div class="inc-title">${esc(i.individual)} — ${esc(shortCat(i.categories[0]))}</div>
        <div class="chips">${chip(...STATUS[i.status])}${i.categories.map(catChip).join('')}</div></div>
      <div class="inc-acts">
        <button class="btn btn-ghost" data-click="printPage()">⤓ Export PDF</button>
        <button class="btn btn-ghost" data-click="focusNote()">Add note</button>
        <button class="btn btn-primary" data-click="setIncidentStatus('${i.id}','${next}',this)">${label}</button>
      </div>
    </div>
    <div class="meta-grid">${boxes.map(([k, v]) => `<div class="meta-box"><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join('')}</div>
    <div class="inc-body">
      <div>
        ${para('What happened before', i.before)}${para('What occurred', i.occurred)}${para('Actions taken', i.actions)}${details}
        ${para('Other', [i.details.other_medical, i.details.other_social].filter(Boolean).join(' · '))}${para('Staff involved', i.staff_names)}
        ${i.notified.length ? `<div class="lbl">Notified</div>${i.notified.map(told).join('')}` : ''}
      </div>
      <div>
        <div class="lbl">Body check — individual</div>${marks('individual') || clear(check.individual_no_injury)}
        <div class="lbl" style="margin-top:12px">Body check — staff${check.injured_staff_name ? ` (${esc(check.injured_staff_name)})` : ''}</div>${marks('staff') || clear(true)}
        <div class="lbl" style="margin-top:12px">Manager notes</div>
        ${i.notes.map((n) => `<div class="note">${esc(n.text)}<div class="note-meta">${esc(n.author_name)} · ${shortDay(n.created_at)}, ${time(n.created_at)}</div></div>`).join('')}
        <div class="note-form">
          <textarea class="form-textarea" id="incNote" maxlength="2000" placeholder="Follow-up, who was called, next steps…" style="min-height:64px"></textarea>
          <button class="btn btn-ghost" style="margin-top:8px;width:100%;justify-content:center" data-click="addIncidentNote('${i.id}',this)">Add note</button>
        </div>
      </div>
    </div>`;
}
on.printPage = () => window.print();
on.focusNote = () => $('incNote').focus();

async function change(btn, id, path, body, done) {
  let saved;
  if (!await run(btn, async () => { saved = await api('POST', `incidents/${id}/${path}`, body); })) return;
  list = list.map((i) => (i.id === id ? saved : i));
  toast(done);
  on.renderIncidents();
}
on.setIncidentStatus = (id, status, btn) => change(btn, id, 'status', { status }, `Incident ${STATUS[status][0].toLowerCase()}`);
on.addIncidentNote = (id, btn) => {
  const text = $('incNote').value.trim();
  if (text) return change(btn, id, 'notes', { text }, 'Note added');
  $('incNote').focus();
};
