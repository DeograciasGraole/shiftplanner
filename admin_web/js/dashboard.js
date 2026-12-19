// Accueil : qui travaille, ce qui manque, ce qui attend le manager.
import { addDays, day, get, isoDay, time, today } from './api.js';
import {
  $, avEl, cameAt, dur, elapsed, empty, esc, hrs, isMine, leftAt, mondayOf, on, plural, shiftBadge, shiftHours, shiftType,
  shortLabel, siteName, state, userName, weekOf,
} from './common.js';
import { waiting } from './approvals.js';
import { countTo, expand, growBars, lightUp } from './motion.js';

let d = null; // tout ce que la page montre
let period = 'week';
let news = { text: '', until: 0 }; // qui vient de pointer

/** Individus de toutes les maisons. */
export async function allResidents() {
  return (await Promise.all(state.sites.map((s) => get(`sites/${s.id}/residents`)))).flat();
}

const ms = (v) => new Date(v).getTime();
const planHours = (s) => (ms(s.end_at) - ms(s.start_at)) / 36e5;
const sum = (list, f) => list.reduce((n, x) => n + f(x), 0);
const round = (n) => Math.round(n).toLocaleString('en-US');
const staffOf = (s) => (s.user_id ? userName(s.user_id) : s.staff_name || 'Unknown');

async function load(known, reports) {
  const start = addDays(today(), -29);
  const [wait, planned, incidents, pay] = await Promise.all([
    known ?? waiting(), get('schedules', { start, end: addDays(mondayOf(today()), 7) }), reports ?? get('incidents'), get('pay/me'),
  ]);
  const now = Date.now();
  const active = wait.shifts.filter((s) => s.status === 'active');
  const here = new Set(active.map((s) => s.user_id));
  const onNow = planned.filter((s) => ms(s.start_at) <= now && ms(s.end_at) > now);
  // Une personne prévue deux fois au même moment ne manque qu'une fois ; un shift ouvert compte toujours
  const missing = [...new Map(onNow.filter((s) => s.is_open || !here.has(s.user_id)).map((s) => [s.is_open ? s.id : staffOf(s), s])).values()];
  // Le jour de paie de la période d'avant peut encore être à venir
  const before = addDays(pay.start, 4);
  d = {
    wait, active, missing, planned,
    open: planned.filter((s) => s.is_open && ms(s.end_at) > now && ms(s.start_at) < now + 864e5).sort((a, b) => ms(a.start_at) - ms(b.start_at)),
    payday: before >= today() ? { date: before, start: addDays(pay.start, -14), end: addDays(pay.start, -1) } : { date: pay.pay_date, ...pay },
    over: overtime(wait.shifts, planned),
    fresh: incidents.filter((i) => i.status === 'submitted').sort((a, b) => ms(b.created_at) - ms(a.created_at)),
  };
}
/** Qui dépassera 40 h cette semaine : heures faites et shifts encore prévus. */
function overtime(shifts, planned) {
  const week = weekOf(mondayOf(today()));
  const staff = new Map();
  const add = (id, key, h) => {
    const row = staff.get(id) ?? { id, done: 0, left: 0 };
    row[key] += h;
    staff.set(id, row);
  };
  for (const s of shifts) if (s.clock_out_at && s.approval_status !== 'rejected' && week.includes(isoDay(cameAt(s)))) add(s.user_id, 'done', shiftHours(s));
  for (const s of planned) if (s.user_id && !s.is_open && ms(s.start_at) > Date.now() && week.includes(s.date)) add(s.user_id, 'left', planHours(s));
  return [...staff.values()].map((r) => ({ ...r, total: r.done + r.left })).filter((r) => r.total > 40).sort((a, b) => b.total - a.total);
}

export async function loadDashboard() {
  const hour = Number(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hour: 'numeric', hourCycle: 'h23' }).format(new Date()));
  $('dashHello').textContent = `Good ${hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening'}, ${state.me.full_name.split(' ')[0]}`;
  $('dashDate').textContent = new Date().toLocaleDateString('en-US', { timeZone: 'America/New_York', weekday: 'long', month: 'long', day: 'numeric' });
  // Pas d'anciens chiffres pendant le chargement
  for (const id of ['b-duty', 'b-open', 'b-wait', 'b-hours']) $(id).textContent = '–';
  $('b-bars').classList.add('wait');
  await load();
  draw(true);
}
/** Toutes les 30 secondes, sans rien faire bouger sauf ce qui a changé. */
export async function refreshDashboard(wait, incidents) {
  if (!d) return;
  const before = new Set(d.active.map((s) => s.id));
  await load(wait, incidents);
  if (state.page !== 'dashboard') return;
  const came = d.active.filter((s) => !before.has(s.id));
  if (came.length) {
    const names = came.map((s) => userName(s.user_id).split(' ')[0]);
    news = { text: names.length > 2 ? `${names.length} people just clocked in` : `${names.join(' and ')} just clocked in`, until: Date.now() + 60_000 };
  }
  draw(false);
  for (const s of came) lightUp(document.querySelector(`#b-posts [data-id="${s.id}"]`));
}
function draw(fresh) {
  // À l'ouverture les nombres partent de zéro ; ensuite, de la valeur affichée
  const count = (id, n) => countTo($(id), n, fresh ? 0 : Number($(id).textContent.replace(/\D/g, '')));
  drawDuty(count);
  drawOpen(count);
  drawWaiting(count);
  drawHours(count, fresh);
  drawSide();
  drawLists();
}

// ── Tuiles ───────────────────────────────────────────────────────────
function drawDuty(count) {
  const { active, missing } = d;
  const all = active.length + missing.length;
  const houses = new Set(active.map((s) => s.site_id)).size;
  $('activeBadge').textContent = active.length;
  $('b-houses').textContent = plural(houses, 'house');
  count('b-duty', active.length);
  $('b-duty-of').textContent = missing.length ? `of ${all} people` : active.length === 1 ? 'person' : 'people';
  const post = (tip, cls = '', id = '') => `<i class="${cls}" data-id="${id}" data-tip="${esc(tip)}"></i>`;
  $('b-posts').innerHTML = active.map((s) => post(`${userName(s.user_id)}, ${siteName(s.site_id)}`, '', s.id)).join('')
    + missing.map((s) => post(`${s.is_open ? 'Open shift' : `${staffOf(s)}, not clocked in`}, ${siteName(s.site_id)}`, 'miss')).join('');
  const long = active.filter((s) => elapsed(cameAt(s)) > 16).length;
  $('b-duty-note').textContent = Date.now() < news.until ? news.text : [missing.length && `${missing.length} not clocked in`, long && `${long} on for over 16 hours`].filter(Boolean).join(', ')
    || (active.length ? 'Everyone planned is here' : 'Nobody is planned right now');
}
function drawOpen(count) {
  const { open } = d;
  count('b-open', open.length);
  // Une ligne par maison et par heure
  const lines = new Map();
  for (const s of open) {
    const key = s.site_id + s.start_at;
    lines.set(key, { s, n: (lines.get(key)?.n ?? 0) + 1 });
  }
  const rows = [...lines.values()];
  const left = open.length - sum(rows.slice(0, 3), (r) => r.n);
  $('b-open-list').innerHTML = open.length
    ? rows.slice(0, 3).map(({ s, n }) => `<div class="b-line"><span>${esc(siteName(s.site_id))}${n > 1 ? `, ${n} shifts` : ''}</span><b>${ms(s.start_at) < Date.now() ? 'Now' : time(s.start_at)}</b></div>`).join('')
      + (left ? `<div class="b-line"><span>and ${left} more</span></div>` : '')
    : 'Every shift has someone.';
}
function drawWaiting(countUp) {
  const { pending, fixes, claims, swaps, callOuts, count } = d.wait;
  const onlyFix = fixes.filter((s) => !(s.status === 'completed' && s.approval_status === 'pending')).length;
  const parts = [
    [pending.filter((s) => !isMine(s)).length, 'timesheet'], [onlyFix, 'time correction'], [claims.length, 'open-shift claim'],
    [swaps.length, 'switch'], [callOuts.length, 'call out'],
  ].filter(([n]) => n).map(([n, w]) => (w === 'switch' && n > 1 ? `${n} switches` : plural(n, w)));
  countUp('b-wait', count);
  $('b-wait-list').textContent = parts.join(', ') || 'You are all caught up.';
}
function drawSide() {
  const { payday, over, fresh } = d;
  const long = (iso, o) => new Intl.DateTimeFormat('en-US', { timeZone: 'UTC', ...o }).format(new Date(`${iso}T12:00:00Z`));
  $('b-pay').innerHTML = `${payday.date === today() ? 'Today' : long(payday.date, { weekday: 'long' })}<br>${long(payday.date, { month: 'long', day: 'numeric' })}`;
  $('b-pay-for').textContent = `For ${shortLabel(payday.start)} to ${shortLabel(payday.end)}`;
  $('b-over').innerHTML = over.length ? `${over.length === 1 ? '1 person' : `${over.length} people`}<br>over 40 h` : 'Nobody<br>over 40 h';
  $('b-over-who').textContent = over.length
    ? over.slice(0, 3).map((r) => userName(r.id).split(' ')[0]).join(', ') + (over.length > 3 ? ` and ${over.length - 3} more` : '')
    : 'This week, planned shifts included';
  const i = fresh[0];
  $('b-inc').textContent = !i ? 'No new incident' : fresh.length > 1 ? `${fresh.length} new incidents` : `Incident at ${i.site_name}`;
  $('b-inc-sub').textContent = i
    ? `${fresh.length > 1 ? `Latest at ${i.site_name}, ` : ''}${i.categories[0]?.split(' – ')[0] ?? 'Report'}, ${day(i.occurred_at)} at ${time(i.occurred_at)}`
    : 'Reports from the houses show here';
  $('b-inc-go').textContent = i ? 'Read' : 'See all';
}

// ── Heures faites, avec le planning en fond ──────────────────────────
on.hoursPeriod = (p) => {
  period = p;
  if (d) drawHours((id, n) => countTo($(id), n, Number($(id).textContent.replace(/\D/g, ''))), true);
};
function drawHours(count, grow) {
  const week = period === 'week';
  document.querySelectorAll('#b-period button').forEach((b) => b.classList.toggle('on', b.dataset.click.includes(`'${period}'`)));
  const days = week ? weekOf(mondayOf(today())) : [...Array(30)].map((_, i) => addDays(today(), i - 29));
  const rows = days.map((iso) => ({
    iso,
    done: sum(d.wait.shifts.filter((s) => s.clock_out_at && s.approval_status !== 'rejected' && isoDay(cameAt(s)) === iso), shiftHours),
    plan: sum(d.planned.filter((s) => s.date === iso), planHours),
  }));
  count('b-hours', sum(rows, (r) => r.done));
  $('b-hours-sub').textContent = week ? 'Finished shifts, Monday to Sunday' : 'Finished shifts, last 30 days';
  const max = Math.max(8, ...rows.map((r) => Math.max(r.done, r.plan)));
  const label = (r, i) => (week ? day(r.iso).slice(0, 3) : (29 - i) % 7 === 0 ? shortLabel(r.iso) : '');
  $('b-bars').className = `b-bars${week ? '' : ' many'}`;
  $('b-bars').innerHTML = rows.map((r, i) => `<div class="b-col${r.iso === today() ? ' now' : ''}" data-tip="${day(r.iso)}: ${hrs(r.done)} worked, ${hrs(r.plan)} planned">
    <div class="b-plot"><i class="plan" style="height:${r.plan / max * 100}%"></i><i class="done" style="height:${r.done / max * 100}%"></i>${week && r.done ? `<span style="bottom:${Math.max(r.done, r.plan) / max * 100}%">${round(r.done)}</span>` : ''}</div>
    <small>${label(r, i)}</small></div>`).join('');
  $('b-bars').classList.remove('wait');
  if (grow) growBars($('b-bars'));
}

// ── En service et activité ───────────────────────────────────────────
function drawLists() {
  $('activeList').innerHTML = d.active.slice(0, 6).map((s) => {
    const name = userName(s.user_id);
    const old = isoDay(cameAt(s)) !== today();
    return `<div class="b-person">${avEl(name, 36)}
      <div><b>${esc(name)}</b><small>${esc(siteName(s.site_id))}, since ${old ? `${day(cameAt(s))}, ` : ''}${time(cameAt(s))}</small></div>
      <div class="b-right"><b${elapsed(cameAt(s)) > 16 ? ' class="warn"' : ''}>${dur(elapsed(cameAt(s)))}</b>${shiftBadge(shiftType(s))}</div></div>`;
  }).join('') || empty('Nobody is clocked in right now');
  const events = d.wait.shifts.flatMap((s) => [[cameAt(s), 'in', s], ...(s.clock_out_at ? [[leftAt(s), 'out', s]] : [])])
    .sort((a, b) => ms(b[0]) - ms(a[0]));
  $('activityList').innerHTML = events.slice(0, 6).map(([at, way, s]) => `<div class="b-person">
      <div><b>${esc(userName(s.user_id))}</b> clocked ${way}<small>${esc(siteName(s.site_id))}</small></div>
      <div class="b-right"><small>${day(at)}, ${time(at)}</small></div></div>`).join('') || empty('No recent activity');
}

// ── Aller à une page ; détail d'une tuile ────────────────────────────
on.goTo = (page) => {
  $('detailOverlay').classList.remove('open');
  document.querySelector(`.nav-item[data-click="nav('${page}',this)"]`).click();
};

const row = (name, text, right, under) => `<div class="shift-row">${avEl(name, 38)}
  <div class="shift-row-info"><div class="shift-row-name">${esc(name)}</div><div class="shift-row-meta">${text}</div></div>
  <div class="shift-row-right"><div class="shift-row-time">${right}</div><div class="shift-row-dur">${under}</div></div></div>`;
const section = (title, rows) => (rows.length ? `<div class="detail-section"><div class="detail-section-title">${title}</div>${rows.join('')}</div>` : '');
const DETAILS = {
  duty: ['On duty now', () => section('Clocked in', d.active.map((s) => row(userName(s.user_id),
    `${esc(siteName(s.site_id))}, since ${day(cameAt(s))}, ${time(cameAt(s))}`, dur(elapsed(cameAt(s))), shiftType(s))))
    + section('Planned now, not clocked in', d.missing.map((s) => row(s.is_open ? 'Open shift' : staffOf(s),
      esc(siteName(s.site_id)), `${time(s.start_at)} – ${time(s.end_at)}`, s.is_open ? 'nobody yet' : 'planned')))],
  open: ['Open in the next 24 hours', () => d.open.length && section('Nobody yet', d.open.map((s) => `<div class="shift-row">
    <div class="shift-row-info"><div class="shift-row-name">${esc(siteName(s.site_id))}</div><div class="shift-row-meta">${day(s.date)}${s.claim_status === 'pending' ? `, asked by ${esc(userName(s.claimed_by))}` : ''}</div></div>
    <div class="shift-row-right"><div class="shift-row-time">${time(s.start_at)} – ${time(s.end_at)}</div></div></div>`))
    + '<button class="btn btn-primary" data-click="goTo(\'calendar\')">Go to the calendar</button>'],
  over: ['Over 40 hours this week', () => section('Worked and still planned', d.over.map((r) => row(userName(r.id),
    `${hrs(r.done)} worked, ${hrs(r.left)} still planned`, hrs(r.total), `${hrs(r.total - 40)} over`)))],
};
let opened = null; // la tuile d'où vient la fenêtre
on.openDetailModal = (type, tile) => {
  if (!d) return;
  const [title, body] = DETAILS[type];
  $('detailTitle').textContent = title;
  $('detailBody').innerHTML = body() || `<div class="detail-empty">${{ over: 'Nobody passes 40 hours this week.', open: 'No open shifts. Everything is covered.', duty: 'Nobody is planned or clocked in right now.' }[type]}</div>`;
  $('detailOverlay').classList.add('open');
  opened = tile;
  expand(tile, document.querySelector('.detail-modal'));
};
on.closeDetailModal = () => {
  expand(opened, document.querySelector('.detail-modal'), false); // mesure la fenêtre avant de la cacher
  $('detailOverlay').classList.remove('open');
  opened = null;
};
$('detailOverlay').addEventListener('click', (e) => e.target.id === 'detailOverlay' && on.closeDetailModal());
