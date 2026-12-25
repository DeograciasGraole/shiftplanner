// Documentation : les rapports envoyés depuis l'app (incident et formulaires CSNI du DSP),
// une carte de couleur par type ; un clic ouvre le panneau avec la liste puis le rapport.
import { addDays, api, day, get, isoDay, shortDay, time, today } from './api.js';
import { $, chip, empty, esc, on, ROLES, run, setBadge, state, toast } from './common.js';
import { bump, countTo, expand, rise, slideIn, still } from './motion.js';

const TYPES = [
  { k: 'incident', label: 'Incident reports', one: 'Incident report', cls: 't-coral', w: 'w4' },
  { k: 'medication', label: 'Medication occurrences', one: 'Medication occurrence', cls: 't-lime', w: 'w3' },
  { k: 'seizure', label: 'Seizure reports', one: 'Seizure report', cls: 't-sky', w: 'w3' },
  { k: 'restraint', label: 'Emergency restraints', one: 'Emergency restraint', cls: 't-night', w: 'w3' },
  { k: 'fire_drill', label: 'Fire drills', one: 'Fire drill', cls: 't-day', w: 'w3' },
  { k: 'nursing', label: 'Nursing interventions', one: 'Nursing intervention', cls: 't-peach', w: 'w3' },
];
const TYPE = Object.fromEntries(TYPES.map((t) => [t.k, t]));
const STATUS = { submitted: ['New', 'new'], in_review: ['In review', 'wait'], closed: ['Closed', 'done'] };
const NEXT = { submitted: ['in_review', 'Mark in review →'], in_review: ['closed', 'Close ✓'], closed: ['in_review', 'Reopen'] };
const DRILL_DAYS = 30; // un exercice d'incendie par mois et par maison
// Formulaires remplis seulement au bureau : les modèles vierges sont sur le site de CSNI
const OFFICE = [
  'Complaint investigation response', 'HRC cover sheet', '5 and 30 day nursing transition evaluation',
  'Service coordination 5 day transition evaluation', 'Service coordination agency transfer referral',
  'Universal status and information change', 'Global visitation consent',
];
const CSNI = 'https://csni.org/statewide-forms';

let items = []; // incidents et rapports ensemble, chacun avec son type dans `kind`
let drawer = null; // { kind, filter, id }
let fromTile = null; // la carte d'où vient le panneau
const shown = {}; // derniers nombres affichés, pour compter depuis eux

const isOpen = (i) => i.status !== 'closed';
const ms = (v) => new Date(v).getTime();
const days = (v) => Math.floor((Date.now() - ms(v)) / 864e5);
const clip = (s, n = 46) => (s && s.length > n ? `${s.slice(0, n - 1)}…` : s ?? '');
const dateOnly = (v) => shortDay(`${v}T12:00:00`);
function when(v) {
  const d = isoDay(v);
  return d === today() ? `Today ${time(v)}` : d === addDays(today(), -1) ? `Yesterday ${time(v)}` : shortDay(v);
}
const mmss = (sec) => `${Math.floor(sec / 60)} min ${String(sec % 60).padStart(2, '0')} s`;
const shortCat = (c) => {
  const s = c.split(' – ')[0];
  return s.length > 34 ? `${s.slice(0, 32)}…` : s;
};
const seizureSec = (r) => r.data.duration_minutes * 60 + (r.data.duration_seconds ?? 0);
const needsNurse = (r) => r.kind === 'medication' && isOpen(r) && !r.review?.cause && !r.review?.type;
const needsPm = (r) => r.kind === 'restraint' && isOpen(r) && !r.review?.pm_review;

function summary(i) {
  const d = i.data;
  switch (i.kind) {
    case 'incident': return shortCat(i.categories[0]);
    case 'medication': return d.types.join(', ');
    case 'seizure': return mmss(seizureSec(i));
    case 'restraint': return `${d.duration_minutes} min hold`;
    case 'fire_drill': return `${mmss(d.evacuation_seconds)}, ${d.exit_used}`;
    default: return clip(d.injury, 40);
  }
}
const who = (i) => (i.kind === 'fire_drill' ? i.site_name : `${i.individual ?? '—'} · ${i.site_name}`);

// Maisons sans exercice d'incendie depuis plus d'un mois
function lateDrills() {
  const last = {};
  for (const r of items.filter((x) => x.kind === 'fire_drill')) {
    if (!last[r.site_id] || ms(r.occurred_at) > ms(last[r.site_id])) last[r.site_id] = r.occurred_at;
  }
  return state.sites.filter((s) => s.is_active !== false)
    .map((s) => ({ site: s, last: last[s.id] ?? null }))
    .filter((x) => !x.last || days(x.last) > DRILL_DAYS)
    .sort((a, b) => (a.last ? ms(a.last) : 0) - (b.last ? ms(b.last) : 0));
}

export async function loadIncidents() {
  const [incidents, reports] = await Promise.all([get('incidents'), get('reports')]);
  items = [...incidents.map((i) => ({ ...i, kind: 'incident' })), ...reports].sort((a, b) => ms(b.created_at) - ms(a.created_at));
  render(true);
}

function render(enter = false) {
  setBadge('incBadge', items.filter((i) => i.status === 'submitted').length);
  const late = lateDrills();
  const open = items.filter(isOpen);
  // Alertes : ce qui demande une action du bureau, le plus pressant d'abord
  const alerts = [
    ...open.filter(needsPm).map((r) => ['r', r, `Emergency restraint, ${r.site_name}`, `Program Manager review needed · ${when(r.created_at)}`]),
    ...open.filter((r) => r.kind === 'seizure' && r.status === 'submitted' && seizureSec(r) >= 300)
      .map((r) => ['r', r, `Seizure over 5 minutes, ${r.site_name}`, `${mmss(seizureSec(r))} · ${when(r.created_at)}`]),
    ...open.filter(needsNurse).map((r) => ['r', r, `Medication occurrence, ${r.site_name}`, `Nurse trainer review needed · ${when(r.created_at)}`]),
    ...open.filter((i) => i.kind === 'incident' && i.status === 'submitted').map((i) => ['r', i, `Incident, ${i.site_name}`, `${shortCat(i.categories[0])} · ${when(i.created_at)}`]),
    ...late.map((x) => ['d', x, `Fire drill due at ${x.site.name}`, x.last ? `Last drill ${days(x.last)} days ago` : 'No drill in Shifty yet']),
  ];
  const waiting = open.length + late.length;
  const alertRow = ([t, x, title, sub]) => `<button class="doc-alert" data-click="${t === 'r' ? `openReport('${x.kind}','${x.id}')` : "openKind('fire_drill')"}">
    <i class="dot ${t === 'd' ? 'y' : ''}"></i><span>${esc(title)}<small>${esc(sub)}</small></span></button>`;
  const tiles = TYPES.map((t) => {
    const mine = items.filter((i) => i.kind === t.k);
    const o = mine.filter(isOpen);
    const fresh = o.filter((i) => i.status === 'submitted').length;
    let num = o.length;
    let em = '';
    let foot;
    if (t.k === 'incident') {
      const week = mine.filter((i) => days(i.created_at) < 7).length;
      foot = (o[0] ? `<span class="b-line"><span>${esc(clip(`${o[0].site_name}, ${summary(o[0])}`, 34))}</span><b>${esc(time(o[0].occurred_at))}</b></span>` : '<span class="b-line"><span>Nothing open</span></span>')
        + `<span class="b-line"><span>Sent this week</span><b>${week}</b></span>`;
    } else if (t.k === 'medication') {
      const n = mine.filter(needsNurse).length;
      foot = n ? `${n} waiting for nurse trainer` : o.length ? 'Reviewed, not closed yet' : 'All reviewed';
    } else if (t.k === 'seizure') {
      const long = o.filter((r) => seizureSec(r) >= 300).length;
      foot = long ? `${long} longer than 5 min` : mine[0] ? `Last one ${shortDay(mine[0].occurred_at)}` : 'None sent yet';
    } else if (t.k === 'restraint') {
      const n = mine.filter(needsPm).length;
      foot = n ? 'Program Manager review needed' : o.length ? 'Reviewed, not closed yet' : 'None open';
    } else if (t.k === 'fire_drill') {
      num = late.length;
      em = 'late';
      foot = late[0] ? `${esc(late[0].site.name)}, ${late[0].last ? `last on ${shortDay(late[0].last)}` : 'none yet'}` : 'Every house is up to date';
    } else {
      foot = o[0] ? `Latest: ${esc(o[0].site_name)}` : 'All read';
    }
    return `<button class="tile ${t.cls} ${t.w}" data-click="openKind('${t.k}',this)">
      <span class="t-hd">${t.label}${fresh ? `<span class="t-chip">${fresh} new</span>` : ''}</span>
      <span class="t-num"><b data-n="${num}" data-k="${t.k}">${num}</b>${em ? `<em>${em}</em>` : ''}</span>
      <span class="t-foot">${foot}</span></button>`;
  });
  $('docBento').innerHTML = `
    <div class="tile t-dark w5">
      <span class="t-hd">Waiting for you<span class="t-chip">${waiting ? 'To do' : 'All clear'}</span></span>
      <span class="t-num"><b data-n="${waiting}" data-k="waiting">${waiting}</b><em>${waiting === 1 ? 'thing to review' : 'things to review'}</em></span>
      <div class="doc-alerts">${alerts.slice(0, 3).map(alertRow).join('') || '<span class="t-foot">Nothing waiting. Every report is closed.</span>'}</div>
    </div>
    ${tiles.join('')}
    <div class="tile w12">
      <span class="t-hd"><div>Office forms<em>Filled at the office, not in the app. Blank forms from CSNI.</em></div>
        <a class="btn btn-ghost" href="${CSNI}" target="_blank" rel="noopener noreferrer">CSNI forms ↗</a></span>
      <div class="doc-forms">${OFFICE.map((f) => `<a class="doc-form" href="${CSNI}" target="_blank" rel="noopener noreferrer"><b>${f}</b><small>Blank form on csni.org</small></a>`).join('')}</div>
    </div>`;
  // Les nombres comptent depuis la dernière valeur vue ; à l'arrivée, les cartes montent une à une
  for (const b of $('docBento').querySelectorAll('[data-n]')) {
    countTo(b, Number(b.dataset.n), enter ? 0 : shown[b.dataset.k] ?? 0);
    shown[b.dataset.k] = Number(b.dataset.n);
  }
  if (enter) {
    rise($('docBento').children, 55, 18);
    rise($('docBento').querySelectorAll('.doc-alert'), 70, 8);
  }
  if (drawer) drawPanel();
}

// ── Le panneau ──────────────────────────────────────────────────────
on.openKind = (kind, tile) => {
  drawer = { kind, filter: 'open', id: null };
  drawPanel();
  fromTile = tile ?? null;
  showPanel(true, fromTile);
};
on.openReport = (kind, id) => {
  const inside = drawer?.kind === kind && $('docPanel').classList.contains('on');
  drawer = { kind, filter: inside ? drawer.filter : 'all', id };
  drawPanel(inside ? 1 : 0);
  if (!inside) showPanel(true);
};
on.closeDocPanel = async () => {
  const tile = fromTile?.isConnected ? fromTile : null;
  fromTile = null;
  drawer = null;
  if (tile && !still()) {
    // La carte reprend sa place : le panneau rentre dans la carte d'où il venait
    const panel = $('docPanel');
    panel.style.transition = 'none';
    $('docShade').classList.remove('on');
    const back = expand(tile, panel, false);
    panel.style.visibility = 'hidden';
    await back;
    panel.classList.remove('on', 'wide');
    panel.style.visibility = '';
    requestAnimationFrame(() => (panel.style.transition = ''));
    return;
  }
  showPanel(false);
};
on.docFilter = (f) => {
  drawer.filter = f;
  drawPanel();
};
on.docBack = () => {
  drawer.id = null;
  drawPanel(-1);
};
function showPanel(open, tile = null) {
  const panel = $('docPanel');
  $('docShade').classList.toggle('on', open);
  if (open && tile && !still()) {
    // La carte grandit jusqu'au panneau, qui se pose sans glisser
    panel.style.transition = 'none';
    panel.classList.add('on');
    expand(tile, panel);
    requestAnimationFrame(() => requestAnimationFrame(() => (panel.style.transition = '')));
    return;
  }
  panel.classList.toggle('on', open);
  if (!open) panel.classList.remove('wide');
}
document.addEventListener('keydown', (e) => e.key === 'Escape' && drawer && on.closeDocPanel());

// way : 1 = on entre dans un rapport, -1 = retour à la liste, 0 = simple mise à jour
function drawPanel(way = 0) {
  const t = TYPE[drawer.kind];
  const mine = items.filter((i) => i.kind === t.k);
  const item = drawer.id && items.find((i) => i.id === drawer.id);
  $('docPanel').classList.toggle('wide', Boolean(item));
  const late = t.k === 'fire_drill' ? lateDrills() : [];
  const openN = mine.filter(isOpen).length + late.length;
  $('docHead').className = `dr-top ${t.cls}`;
  $('docHead').innerHTML = `<div class="row">
      ${item ? '<button class="dr-btn" data-click="docBack()" title="Back to the list">←</button>' : `<span class="t-chip">${openN} to review</span>`}
      <button class="dr-btn" data-click="closeDocPanel()" title="Close">✕</button></div>
    <h2>${item ? esc(`${t.one} — ${who(item)}`) : t.label}</h2>
    <p>${item ? `${esc(day(item.occurred_at))}, ${esc(time(item.occurred_at))}` : t.k === 'incident' ? 'Sent by staff from the app' : t.k === 'fire_drill' ? 'One drill a month in each house' : 'Sent by staff from the app, reviewed here'}</p>`;
  if (item) {
    $('docBody').innerHTML = item.kind === 'incident' ? incidentHtml(item) : reportHtml(item);
    if (way) slideIn($('docBody'), way);
    keep = false;
    return;
  }
  const rows = mine.filter((i) => (drawer.filter === 'all' ? true : drawer.filter === 'open' ? isOpen(i) : !isOpen(i)));
  const seg = [['open', 'To review'], ['closed', 'Closed'], ['all', 'All']]
    .map(([k, l]) => `<button class="${drawer.filter === k ? 'on' : ''}" data-click="docFilter('${k}')">${l}</button>`).join('');
  const lateRows = drawer.filter === 'closed' ? '' : late.map((x) => `<div class="rep"><span class="av ${t.cls}">!</span>
    <span><b>${esc(x.site.name)}</b><small>${x.last ? `Last drill ${shortDay(x.last)}, ${days(x.last)} days ago` : 'No drill recorded in Shifty yet'}</small></span>
    <span class="r"><span class="st new">Due</span></span></div>`).join('');
  const list = rows.map((i) => `<button class="rep" data-click="openReport('${i.kind}','${i.id}')">
    <span class="av ${t.cls}">${esc((i.kind === 'fire_drill' ? i.site_name : i.individual ?? '?').slice(0, 2).toUpperCase())}</span>
    <span><b>${esc(`${who(i)} · ${summary(i)}`)}</b><small>${esc(when(i.occurred_at))} · by ${esc(i.reporter_name)}</small></span>
    <span class="r"><span class="st ${STATUS[i.status][1]}">${STATUS[i.status][0]}</span></span></button>`).join('');
  $('docBody').innerHTML = `<div class="seg2">${seg}</div><div class="dr-list">${lateRows}${list || (lateRows ? '' : empty(drawer.filter === 'open' ? 'Nothing to review' : 'No reports here', '✓'))}</div>`;
  if (way < 0) slideIn($('docBody'), -1);
  if (way >= 0 && !keep) rise($('docBody').querySelectorAll('.rep'), 40, 10);
  keep = false;
}
let keep = false; // après une action, la liste se redessine sans rejouer l'entrée

// ── Un rapport ──────────────────────────────────────────────────────
const yes = (v) => (v === true ? 'Yes' : v === false ? 'No' : '—');
const kv = (a, b) => (b == null || b === '' ? '' : `<div class="kv"><span>${esc(a)}</span><span>${esc(b)}</span></div>`);
const para = (t, v) => (v ? `<div class="lbl">${t}</div><div class="para">${esc(v)}</div>` : '');
const notesHtml = (i) => `<div class="lbl" style="margin-top:12px">Office notes</div>
  ${i.notes.map((n) => `<div class="note">${esc(n.text)}<div class="note-meta">${esc(n.author_name)} · ${shortDay(n.created_at)}, ${time(n.created_at)}</div></div>`).join('')}
  <div class="note-form"><textarea class="form-textarea" id="docNote" maxlength="2000" placeholder="Follow-up, who was called, next steps…" style="min-height:64px"></textarea>
  <button class="btn btn-ghost" style="margin-top:8px;width:100%;justify-content:center" data-click="addDocNote('${i.kind}','${i.id}',this)">Add note</button></div>`;
function head(i) {
  const [next, label] = NEXT[i.status];
  const boxes = [
    ['Date', `${day(i.occurred_at)}, ${isoDay(i.occurred_at).slice(0, 4)}`], ['Time', time(i.occurred_at)],
    ['House', i.site_name], ['Sent by', `${i.reporter_name} · ${ROLES[i.reporter_role] ?? i.reporter_role}`],
  ];
  return `<div class="inc-hd"><div style="flex:1" class="chips">${chip(STATUS[i.status][0], { submitted: 'var(--rose)', in_review: 'var(--orange)', closed: 'var(--green)' }[i.status])}
      ${i.status_by_name ? `<span class="inc-meta">by ${esc(i.status_by_name)}</span>` : ''}</div>
    <div class="inc-acts"><button class="btn btn-ghost" data-click="printPage()">⤓ Export PDF</button>
      <button class="btn btn-primary" data-click="setDocStatus('${i.kind}','${i.id}','${next}',this)">${label}</button></div></div>
    <div class="meta-grid">${boxes.map(([k, v]) => `<div class="meta-box"><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join('')}</div>`;
}

const SIGN_GROUPS = { mental: 'Mental state', color: 'Color', eyes: 'Eyes', mouth: 'Mouth', movement: 'Movement / jerking', tone: 'Muscle tone', incontinent: 'Incontinent', voice: 'Voice', breathing: 'Breathing' };
function fields(r) {
  const d = r.data;
  switch (r.kind) {
    case 'medication': return `
      <div class="lbl">Type of occurrence</div><div class="chips">${d.types.map((x) => chip(x, 'var(--green)')).join('')}</div>${kv('Other', d.other)}
      <div class="lbl" style="margin-top:10px">Medications involved</div>
      ${d.medications.map((m) => kv(m.name, [m.dose, m.frequency, m.route, m.purpose].filter(Boolean).join(' · ') || '—')).join('')}
      <div style="height:8px"></div>${para('What happened', d.what_happened)}
      ${kv('Nurse trainer notified', d.nurse_notified_at && `${shortDay(d.nurse_notified_at)}, ${time(d.nurse_notified_at)}`)}${kv('Notified by', d.nurse_notified_by)}
      ${para('Instructions from the nurse trainer', d.nurse_instructions)}
      ${kv('Person responsible', d.responsible_name)}${para('How and why it happened', d.how_why)}${para('Suggestions to prevent it', d.prevention)}`;
    case 'seizure': return `
      ${kv('Duration', mmss(seizureSec(r)))}${kv('Where', d.location)}${kv('Typical for this person', { yes: 'Yes', no: 'No', unknown: 'Unknown' }[d.typical])}
      <div style="height:8px"></div>${para('Doing before the seizure', d.doing_before)}
      ${Object.entries(d.signs ?? {}).filter(([, v]) => v.length).map(([g, v]) => kv(SIGN_GROUPS[g] ?? g, v.join(', '))).join('')}
      ${kv('Other signs', d.other_signs)}${kv('Stopped breathing for', d.stopped_breathing_for)}
      ${kv('After the seizure', [...(d.after ?? []), d.after_other].filter(Boolean).join(', '))}
      <div style="height:8px"></div>${para('Comments, PRN given', d.comments)}`;
    case 'restraint': return `
      ${para('Least restrictive method tried first', d.least_restrictive)}
      <div class="lbl">Reason</div>${d.reasons.map((x) => `<div class="mark">${esc(x)}</div>`).join('')}<div style="height:8px"></div>
      ${para('Restraint used', d.intervention)}${kv('Duration', `${d.duration_minutes} min`)}
      ${kv('Behavior plan for emergencies', yes(d.behavior_plan))}${kv('Restraint part of an approved plan', yes(d.part_of_plan))}
      <div style="height:8px"></div>${para('Response during the restraint', d.response_during)}${para('Response after', d.response_after)}
      ${kv('Checked for injury after', yes(d.injury_checked))}${para('Injury check', d.injury_note)}${kv('Staff who did the restraint', d.staff)}`;
    case 'fire_drill': return `
      ${kv('Person was', d.awake ? 'Awake' : 'Asleep')}${kv('Evacuation time', mmss(d.evacuation_seconds))}${kv('Exit used', d.exit_used)}
      ${kv('Assistance', d.assistance)}${kv('Alarm tested', yes(d.alarm_tested))}${kv('People in the drill', d.participants)}
      <div style="height:8px"></div>${para('Comments', d.comments)}
      ${kv('Smoke alarm batteries replaced', d.smoke_batteries_replaced && dateOnly(d.smoke_batteries_replaced))}
      ${kv('CO detector batteries replaced', d.co_batteries_replaced && dateOnly(d.co_batteries_replaced))}
      ${kv('Furnace last serviced', d.furnace_serviced && dateOnly(d.furnace_serviced))}`;
    default: return `
      ${para('Nature of the injury', d.injury)}${para('Follow-up care', d.follow_up)}
      ${kv('Follow-up by', { phone: 'Phone conversation', in_person: 'In-person evaluation' }[d.contact])}
      ${para('Summary of treatment', d.treatment)}${kv('Clinician', d.clinician)}${kv('Facility', d.facility)}
      ${kv('Seen', d.seen_at && `${shortDay(d.seen_at)}, ${time(d.seen_at)}`)}${kv("Physician's order attached", d.physician_order == null ? null : yes(d.physician_order))}`;
  }
}

// Partie du formulaire papier remplie par le bureau
const REVIEW = {
  medication: ['Nurse trainer review', [['type', 'Type of occurrence', 'area'], ['cause', 'Cause of occurrence', 'area'], ['recommendations', 'Recommendations', 'area']]],
  restraint: ['Program Manager review', [['pm_review', 'Review of the intervention, debriefing with staff', 'area'], ['program', 'Restraint program used by the agency (MANDT, MOAB…)', 'line'], ['staff_certified', 'All staff trained and certified', 'yesno'], ['agency_review', 'Vendor agency manager review', 'area']]],
};
function reviewHtml(r) {
  const spec = REVIEW[r.kind];
  if (!spec) return '';
  const [title, list] = spec;
  const v = r.review ?? {};
  const input = ([k, label, type]) => {
    const id = `rv-${k}`;
    if (type === 'yesno') {
      return `<label class="lbl" for="${id}">${label}</label><select class="form-select" id="${id}">
        ${[['', '—'], ['true', 'Yes'], ['false', 'No']].map(([val, l]) => `<option value="${val}" ${String(v[k] ?? '') === val ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
    }
    return `<label class="lbl" for="${id}">${label}</label>${type === 'area'
      ? `<textarea class="form-textarea" id="${id}" maxlength="5000" style="min-height:60px">${esc(v[k])}</textarea>`
      : `<input class="form-input" id="${id}" maxlength="100" value="${esc(v[k])}">`}`;
  };
  return `<div class="doc-review"><div class="lbl" style="font-size:14px;font-weight:600">${title}</div>
    ${list.map((f) => `<div style="margin-top:10px">${input(f)}</div>`).join('')}
    <div class="doc-review-ft"><span class="inc-meta">${r.review_by_name ? `Saved by ${esc(r.review_by_name)}` : 'Not filled yet'}</span>
    <button class="btn btn-primary" data-click="saveDocReview('${r.id}',this)">Save review</button></div></div>`;
}
function reportHtml(r) {
  return `${head(r)}<div class="inc-body"><div>${fields(r)}${reviewHtml(r)}</div><div>${notesHtml(r)}</div></div>`;
}

// L'incident garde sa présentation : détails par catégorie et contrôle du corps
const GROUPS = { seizure: 'Seizure', behavior: 'Behavior', fall: 'Fall', medication_refusal: 'Medication refusal' };
const KEYS = { duration_minutes: 'Duration (min)', ems_called: 'EMS called', types: 'Behaviors', prn_given: 'PRN given', prn: 'PRN', restraint_minutes: 'Restraint (min)', location: 'Where' };
const keyLabel = (k) => KEYS[k] ?? (k[0].toUpperCase() + k.slice(1)).replaceAll('_', ' ');
const value = (v) => (v === true ? 'Yes' : v === false ? 'No' : Array.isArray(v) ? v.join(', ') : v);
function incidentHtml(i) {
  const details = Object.entries(GROUPS).map(([k, title]) => {
    const rows = Object.entries(i.details[k] ?? {}).filter(([, v]) => v != null && v !== '').map(([a, b]) => kv(keyLabel(a), value(b))).join('');
    return rows && `<div class="lbl" style="margin-top:4px">${title} details</div>${rows}<div style="height:8px"></div>`;
  }).join('');
  const check = i.body_check;
  const marks = (p) => check.marks.filter((m) => m.person === p).map((m) => `<div class="mark"><b>●</b> ${esc(m.label)} <span style="color:var(--text3)">(${m.view})</span><br><span style="color:var(--text2)">${esc(m.types.join(', '))}${m.note ? ` — ${esc(m.note)}` : ''}</span></div>`).join('');
  const clear = (ok) => `<div class="mark" style="color:var(${ok ? '--green' : '--text3'})">${ok ? 'No injury' : 'No marks recorded'}</div>`;
  const told = (n) => kv(`${n.relationship} — ${n.name}`, [n.contacted_at && `${shortDay(n.contacted_at)}, ${time(n.contacted_at)}`, n.method, n.by_whom && `by ${n.by_whom}`].filter(Boolean).join(' · '));
  return `${head(i)}
    <div class="chips">${i.categories.map((c) => chip(shortCat(c), 'var(--accent)')).join('')}</div>
    <div class="inc-body"><div>
      ${kv('Location', i.location)}${para('What happened before', i.before)}${para('What occurred', i.occurred)}${para('Actions taken', i.actions)}${details}
      ${para('Other', [i.details.other_medical, i.details.other_social].filter(Boolean).join(' · '))}${para('Staff involved', i.staff_names)}
      ${i.notified.length ? `<div class="lbl">Notified</div>${i.notified.map(told).join('')}` : ''}
    </div><div>
      <div class="lbl">Body check — individual</div>${marks('individual') || clear(check.individual_no_injury)}
      <div class="lbl" style="margin-top:12px">Body check — staff${check.injured_staff_name ? ` (${esc(check.injured_staff_name)})` : ''}</div>${marks('staff') || clear(true)}
      ${notesHtml(i)}
    </div></div>`;
}

// ── Actions ─────────────────────────────────────────────────────────
const base = (kind, id) => `${kind === 'incident' ? 'incidents' : 'reports'}/${id}`;
async function save(btn, kind, id, method, path, body, done) {
  let saved;
  if (!await run(btn, async () => { saved = await api(method, `${base(kind, id)}/${path}`, body); })) return;
  if (kind === 'incident') saved = { ...saved, kind: 'incident' };
  items = items.map((i) => (i.id === id ? saved : i));
  toast(done);
  keep = true;
  render();
  const badge = document.querySelector('#docBody .inc-hd .chip');
  if (badge && path === 'status') bump(badge);
}
on.printPage = () => window.print();
on.setDocStatus = (kind, id, status, btn) => save(btn, kind, id, 'POST', 'status', { status }, `${TYPE[kind].one} ${STATUS[status][0].toLowerCase()}`);
on.addDocNote = (kind, id, btn) => {
  const text = $('docNote').value.trim();
  if (text) return save(btn, kind, id, 'POST', 'notes', { text }, 'Note added');
  $('docNote').focus();
};
on.saveDocReview = (id, btn) => {
  const r = items.find((i) => i.id === id);
  const review = {};
  for (const [k, , type] of REVIEW[r.kind][1]) {
    const v = $(`rv-${k}`).value.trim();
    review[k] = type === 'yesno' ? (v === '' ? null : v === 'true') : v || null;
  }
  return save(btn, r.kind, id, 'PUT', 'review', { review }, 'Review saved');
};
