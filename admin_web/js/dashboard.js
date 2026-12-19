import { addDays, day, get, isoDay, time, today } from './api.js';
import {
  $, avEl, cameAt, chip, cv, dur, elapsed, empty, esc, hrs, isMine, isPending, leftAt, loading, mondayOf, on, plural,
  recentShifts, shiftBadge, shiftHours, shiftType, shortLabel, siteName, state, userName, weekOf,
} from './common.js';
import { decideHours } from './approvals.js';

let shifts = [];
let residents = [];
let chartLength = 7;

/** Individus de toutes les maisons. */
export async function allResidents() {
  return (await Promise.all(state.sites.map((s) => get(`sites/${s.id}/residents`)))).flat();
}
async function load() {
  [shifts, residents] = await Promise.all([recentShifts(), allResidents()]);
}
const isToday = (s) => isoDay(cameAt(s)) === today();
const doneToday = () => shifts.filter((s) => s.clock_out_at && isToday(s));
const active = () => shifts.filter((s) => s.status === 'active');
const total = (list) => list.reduce((n, s) => n + shiftHours(s), 0);

export async function loadDashboard() {
  $('dashDate').textContent = new Date().toLocaleDateString('en-US', {
    timeZone: 'America/New_York', weekday: 'long', month: 'long', day: 'numeric', year: 'numeric',
  });
  await load();
  const now = active();
  $('s-active').textContent = $('activeBadge').textContent = now.length;
  $('activeCount').textContent = `${now.length} active`;
  $('s-done').textContent = doneToday().length;
  $('s-hours').textContent = `${total(doneToday()).toFixed(1)} hrs total`;
  $('s-pend').textContent = shifts.filter(isPending).length;
  $('s-res').textContent = residents.length;

  $('activeList').innerHTML = now.slice(0, 6).map((s) => {
    const name = userName(s.user_id);
    const h = elapsed(cameAt(s));
    return `<div style="display:flex;align-items:center;gap:11px;padding:10px 0;border-bottom:1px solid var(--border)">
      ${avEl(name)}
      <div style="flex:1;min-width:0">
        <div style="font-weight:600;font-size:13px">${esc(name)}</div>
        <div style="font-size:11.5px;color:var(--text3);margin:2px 0">${esc(siteName(s.site_id))}</div>
        <div class="progress-bar"><div class="progress-fill" style="width:${Math.min(100, h / 8 * 100)}%;background:var(--accent)"></div></div>
      </div>
      <div style="text-align:right;flex-shrink:0">
        <div style="font-weight:700;color:var(--accent);font-size:13px">${dur(h)}</div>
        <div style="font-size:10.5px;color:var(--text3)">since ${isToday(s) ? '' : `${day(cameAt(s))}, `}${time(cameAt(s))}</div>
        ${shiftBadge(shiftType(s))}
      </div>
    </div>`;
  }).join('') || empty('No active shifts right now', '😴');

  const events = shifts.flatMap((s) => [[cameAt(s), 'in', s], ...(s.clock_out_at ? [[leftAt(s), 'out', s]] : [])])
    .sort((a, b) => (a[0] < b[0] ? 1 : -1));
  $('activityList').innerHTML = events.slice(0, 10).map(([at, way, s]) => `<div class="activity-item">
      <div class="act-dot" style="background:${way === 'in' ? 'var(--accent)' : 'var(--text3)'}"></div>
      <div>
        <div class="act-text"><strong>${esc(userName(s.user_id))}</strong> clocked ${way} at ${time(at)}</div>
        <div class="act-meta">${day(at)} · ${esc(siteName(s.site_id))} · ${shiftBadge(shiftType(s))}</div>
      </div>
    </div>`).join('') || empty('No recent activity');

  drawHours();
  drawDonut();
}

// ── Graphiques ───────────────────────────────────────────────────────
let hoursChart;
let donutChart;
const tooltip = () => ({
  backgroundColor: cv('--tip-bg'), borderColor: `rgba(${cv('--ink-rgb')},.08)`, borderWidth: 1, titleColor: cv('--text2'), bodyColor: cv('--text'),
});

on.chartDays = (n, btn) => {
  chartLength = n;
  document.querySelectorAll('.chart-tab').forEach((b) => b.classList.toggle('active', b === btn));
  drawHours();
};
function drawHours() {
  $('hoursSub').textContent = `Last ${chartLength} days — all staff`;
  hoursChart?.destroy();
  if (!window.Chart) return; // sans internet, le reste de la page marche quand même
  const days = [...Array(chartLength)].map((_, i) => addDays(today(), i - chartLength + 1));
  const data = days.map((d) => Number(total(shifts.filter((s) => isoDay(cameAt(s)) === d)).toFixed(1)));
  const axis = { grid: { color: `rgba(${cv('--ink-rgb')},.06)` }, ticks: { color: cv('--text3'), font: { size: 11 } } };
  hoursChart = new window.Chart($('hoursChart'), {
    type: 'bar',
    data: {
      labels: days.map((d) => (chartLength === 7 ? day(d).slice(0, 3) : shortLabel(d))),
      datasets: [
        { type: 'bar', data, backgroundColor: 'rgba(0,230,118,.2)', borderColor: cv('--green'), borderWidth: 2, borderRadius: 6, hoverBackgroundColor: 'rgba(0,230,118,.4)', label: 'Hours' },
        { type: 'line', data, borderColor: cv('--lilac'), backgroundColor: 'transparent', borderWidth: 2, pointBackgroundColor: cv('--lilac'), pointRadius: chartLength === 7 ? 4 : 2, tension: .4, label: 'Trend' },
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false, interaction: { mode: 'index' },
      plugins: { legend: { display: false }, tooltip: { ...tooltip(), filter: (c) => c.datasetIndex === 0, callbacks: { label: (c) => `${c.raw} hrs` } } },
      scales: { x: axis, y: { ...axis, beginAtZero: true } },
    },
  });
}
function drawDonut() {
  const week = weekOf(mondayOf(today()));
  const count = { day: 0, evening: 0, overnight: 0 };
  for (const s of shifts) if (week.includes(isoDay(cameAt(s)))) count[shiftType(s)]++;
  const rows = [['Day', '--orange', count.day], ['Evening', '--lilac', count.evening], ['Night', '--blue', count.overnight]];
  const sum = rows.reduce((n, r) => n + r[2], 0);
  donutChart?.destroy();
  if (window.Chart) {
    donutChart = new window.Chart($('donutChart'), {
      type: 'doughnut',
      data: {
        labels: rows.map((r) => r[0]),
        datasets: [{
          data: rows.map((r) => r[2]), backgroundColor: ['rgba(255,181,71,.8)', 'rgba(112,48,239,.8)', 'rgba(79,195,247,.8)'],
          borderColor: ['#FFB547', '#B57BFF', '#4FC3F7'], borderWidth: 2, hoverOffset: 6,
        }],
      },
      options: { responsive: true, maintainAspectRatio: false, cutout: '68%', plugins: { legend: { display: false }, tooltip: tooltip() } },
    });
  }
  $('donutLegend').innerHTML = rows.map(([label, color, n]) => `<div class="donut-legend-row">
    <div class="donut-dot" style="background:var(${color})"></div>
    <span style="font-size:12px;color:var(--text2);flex:1">${label}</span>
    <span style="font-size:12px;font-weight:700">${n}</span>
    <div style="width:60px"><div class="progress-bar" style="margin-top:0"><div class="progress-fill" style="width:${sum ? n / sum * 100 : 0}%;background:var(${color})"></div></div></div>
  </div>`).join('');
}

// ── Détail d'une tuile ───────────────────────────────────────────────
const shiftRow = (s, right, meta = '', extra = '') => `<div class="shift-row">
  ${avEl(userName(s.user_id), 38)}
  <div class="shift-row-info">
    <div class="shift-row-name">${esc(userName(s.user_id))}</div>
    <div class="shift-row-meta">${esc(siteName(s.site_id))} · ${day(cameAt(s))} · ${time(cameAt(s))}${s.clock_out_at ? ` → ${time(leftAt(s))}` : ''}</div>
    <div class="shift-row-meta">${shiftBadge(shiftType(s))} ${meta}</div>${extra}
  </div>
  <div class="shift-row-right">${right}</div>
</div>`;
const section = (title, html) => `<div class="detail-section"><div class="detail-section-title">${title}</div>${html}</div>`;
const none = (text) => `<div class="detail-empty">${text}</div>`;
const hoursRight = (s) => `<div class="shift-row-time" style="color:${shiftHours(s) > 8 ? 'var(--orange)' : 'var(--blue)'}">${hrs(shiftHours(s))}</div>`;

const DETAILS = {
  active: ['🟢 Currently Clocked In', drawActive],
  completed: ['✅ Completed Shifts Today', drawDone],
  individuals: ['🏠 Active Individuals by Site', drawIndividuals],
  pending: ['⚠️ Pending Approvals & Long Shifts', () => on.pendingTab('approvals')],
};
on.openDetailModal = async (type) => {
  const [title, draw] = DETAILS[type];
  $('detailTitle').textContent = title;
  $('detailBody').innerHTML = loading;
  $('detailOverlay').classList.add('open');
  await load();
  draw();
};
on.closeDetailModal = () => $('detailOverlay').classList.remove('open');
$('detailOverlay').addEventListener('click', (e) => e.target.id === 'detailOverlay' && on.closeDetailModal());

function drawActive() {
  const list = active();
  $('detailBody').innerHTML = list.length
    ? section(`${plural(list.length, 'employee')} on shift right now`,
      list.map((s) => shiftRow(s, `<div class="shift-row-time">${dur(elapsed(cameAt(s)))}</div><div class="shift-row-dur">elapsed</div>`)).join(''))
    : none('No employees currently clocked in.');
}
function drawDone() {
  const list = doneToday();
  const line = (k, v) => `<div class="summary-row"><span class="summary-key">${k}</span><span class="summary-val">${v}</span></div>`;
  const label = (s) => (s.approval_status === 'approved' ? chip('Approved', 'var(--blue)') : chip(isPending(s) ? 'Pending' : 'Rejected', 'var(--orange)'));
  $('detailBody').innerHTML = list.length
    ? `<div class="detail-section">${line('Total shifts', list.length)}${line('Total hours', hrs(total(list)))}${line('Avg duration', hrs(total(list) / list.length))}</div>
      ${section('Shift details', list.map((s) => shiftRow(s, hoursRight(s), label(s))).join(''))}`
    : none('No completed shifts yet today.');
}
function drawIndividuals() {
  const card = (r) => `<div class="ind-card">
    <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px">${avEl(r.full_name, 30)}<div class="ind-card-name">${esc(r.full_name)}</div></div>
    ${r.allergies.length ? `<div class="ind-card-tags">${r.allergies.map((a) => `<span class="badge badge-rose" style="font-size:10px">${esc(a)}</span>`).join('')}</div>` : ''}
    ${r.behaviors[0] ? `<div style="font-size:11px;color:var(--text3);margin-top:5px">⚡ ${esc(r.behaviors[0])}</div>` : ''}
  </div>`;
  $('detailBody').innerHTML = state.sites.map((site) => {
    const list = residents.filter((r) => r.site_id === site.id);
    return list.length ? section(`${esc(site.name)} — ${plural(list.length, 'individual')}`, `<div class="ind-grid">${list.map(card).join('')}</div>`) : '';
  }).join('') || none('No individuals yet. Add them in Individuals.');
}
on.pendingTab = (tab) => {
  const lists = { approvals: shifts.filter(isPending), long: shifts.filter((s) => shiftHours(s) > 8.25) };
  const button = (k, label) => `<button class="detail-tab${k === tab ? ' active' : ''}" data-click="pendingTab('${k}')">${label} (${lists[k].length})</button>`;
  const actions = (s) => (tab === 'long' || isMine(s) ? '' : `<div class="approval-actions">
    <button class="btn-approve-sm green" data-click="quickDecide('${s.id}',true,this)">✓ Approve</button>
    <button class="btn-approve-sm red" data-click="quickDecide('${s.id}',false,this)">✕ Reject</button></div>`);
  $('detailBody').innerHTML = `<div class="detail-tab-row">${button('approvals', 'Pending Approval')}${button('long', 'Over 8 hours')}</div>
    ${lists[tab].map((s) => shiftRow(s, hoursRight(s), '', actions(s))).join('') || none('None found.')}`;
};
on.quickDecide = async (id, approve, btn) => {
  if (!await decideHours([id], approve, btn)) return;
  await loadDashboard();
  on.pendingTab('approvals');
};
