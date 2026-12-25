// Pointages de la semaine : corriger une heure, terminer un shift oublié, exporter.
import { addDays, api, day, get, isoDay, isoTime, time, today } from './api.js';
import {
  $, avEl, cameAt, chip, closeModal, decideFix, elapsed, empty, esc, fixPending, fixText, hrs, isMine, leftAt, loading, mondayOf, on, openModal,
  person, plural, recentShifts, run, shiftHours, siteName, state, toast, userName, weekLabel,
} from './common.js';
import { staffKey } from './staff_colors.js';

const MAX_HOURS = 24;
let monday = null;
let shifts = [];
let edit = null;
let request = 0;
const inWeek = (s) => isoDay(s.clock_in_at) >= monday && isoDay(s.clock_in_at) <= addDays(monday, 6);

export async function loadTimesheets() {
  monday ??= mondayOf(today());
  $('tsLabel').textContent = weekLabel(monday);
  const sel = $('tsSite');
  if (sel.options.length <= 1) sel.innerHTML += state.sites.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join('');
  $('tsBody').innerHTML = loading;
  const mine = ++request;
  // La semaine affichée, plus ce qui reste à régler dans les autres semaines
  const [week, recent] = await Promise.all([get('shifts', { start: monday, end: addDays(monday, 6) }), recentShifts(60)]);
  if (mine !== request) return;
  const all = new Map([...recent.filter((s) => s.status === 'active' || fixPending(s)), ...week].map((s) => [s.id, s]));
  shifts = [...all.values()].sort((a, b) => (a.clock_in_at < b.clock_in_at ? -1 : 1));
  on.renderTimesheets2();
}
on.tsMove = (n) => {
  monday = n ? addDays(monday, n) : mondayOf(today());
  return loadTimesheets();
};

function issue(s) {
  if (s.status === 'active' && elapsed(s.clock_in_at) > MAX_HOURS) return ['Over 24h — set the clock-out', 'var(--rose)'];
  if (s.adjust_status === 'pending') return [`Asked to start at ${time(s.requested_clock_in_at)}`, 'var(--orange)'];
  if (s.out_adjust_status === 'pending') return [`Asked to end at ${time(s.requested_clock_out_at)}`, 'var(--orange)'];
  if (s.auto_stopped) return [s.note ? 'Stopped automatically' : 'Stopped automatically — note missing', 'var(--rose)'];
  return null;
}
function status(s) {
  if (s.status === 'active') return chip('On duty', 'var(--green)');
  return { approved: chip('Approved', 'var(--blue)'), rejected: chip('Rejected', 'var(--rose)') }[s.approval_status] ?? chip('Pending', 'var(--orange)');
}
const edited = (s) => s.adjust_status === 'approved' || s.out_adjust_status === 'approved';
function filtered() {
  const site = $('tsSite').value;
  const q = staffKey($('tsFind').value);
  const only = $('tsOnly').value;
  return shifts.filter((s) => (!site || s.site_id === site) && (!q || staffKey(userName(s.user_id)).includes(q))
    && (only !== 'issues' || issue(s)) && (only !== 'notes' || s.note));
}

on.renderTimesheets2 = () => {
  const list = filtered();
  const todo = shifts.filter(issue).length;
  $('tsIssues').textContent = todo ? `${todo} need${todo === 1 ? 's' : ''} your attention` : 'Nothing to fix';
  $('tsIssues').style.color = todo ? 'var(--orange)' : 'var(--text3)';
  $('tsBody').innerHTML = list.length ? `<div class="table-wrap"><table>
    <thead><tr><th>Staff</th><th>Date</th><th>In</th><th>Out</th><th>Hours</th><th>Status</th><th>Daily note</th><th></th></tr></thead>
    <tbody>${list.map((s) => {
      const name = userName(s.user_id);
      const i = issue(s);
      return `<tr${i ? ` style="background:color-mix(in srgb,${i[1]} 7%,transparent)"` : ''}>
        <td><div class="who">${avEl(name)}<div><div class="primary" style="color:var(--text);font-weight:600">${esc(name)}</div><div class="who-sub">${esc(siteName(s.site_id))}</div></div></div></td>
        <td style="white-space:nowrap">${day(cameAt(s))}</td>
        <td style="white-space:nowrap;font-weight:600">${time(cameAt(s))}${edited(s) ? ' <span title="Corrected by a manager" style="color:var(--accent)">✎</span>' : ''}</td>
        <td style="white-space:nowrap;font-weight:600">${s.clock_out_at ? time(leftAt(s)) : '—'}</td>
        <td style="font-weight:700">${s.clock_out_at ? hrs(shiftHours(s)) : '—'}</td>
        <td>${status(s)}${i ? `<div class="who-sub" style="color:${i[1]};margin-top:4px">${i[0]}</div>` : ''}</td>
        <td style="max-width:240px"><div style="font-size:12px;color:var(--text2);overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical">${esc(s.note ?? '—')}</div></td>
        <td style="text-align:right;white-space:nowrap"><button class="btn btn-ghost btn-sm" data-click="openTimesheet('${s.id}')">${isMine(s) ? 'View' : 'Edit'}</button></td>
      </tr>`;
    }).join('')}</tbody></table></div>` : empty('No clock-in this week for these filters', '🕐');
};

// ── Corriger un pointage ─────────────────────────────────────────────
const field = (v) => (v ? `${isoDay(v)}T${isoTime(v)}` : '');
function facts(s) {
  const done = (st) => st === 'approved' || st === 'rejected';
  const line = (what, st, asked, clocked, why) => (st === 'approved' ? `${what} set to ${time(asked)} (clocked ${time(clocked)})` : `${what} change to ${time(asked)} refused`) + (why ? `: ${why}` : '');
  return [
    done(s.adjust_status) && line('Arrival', s.adjust_status, s.requested_clock_in_at, s.clock_in_at, s.adjust_reason),
    done(s.out_adjust_status) && (s.requested_clock_out_at ? line('Departure', s.out_adjust_status, s.requested_clock_out_at, s.clock_out_at, s.out_adjust_reason)
      : `Departure set to ${time(s.clock_out_at)}: ${s.out_adjust_reason}`),
    s.adjust_manager_note,
  ].filter(Boolean);
}
on.openTimesheet = (id) => {
  const s = edit = shifts.find((x) => x.id === id);
  $('tsTitle').textContent = `${userName(s.user_id)} · ${day(cameAt(s))}`;
  $('ts-in').value = field(cameAt(s));
  $('ts-out').value = field(leftAt(s));
  $('ts-why').value = '';
  $('ts-note').textContent = s.note ?? 'No note written';
  for (const x of ['ts-in', 'ts-out', 'ts-why', 'ts-save']) $(x).disabled = isMine(s) || fixPending(s);
  $('ts-adjust').innerHTML = isMine(s) ? '<div class="claim-warn" style="margin:0 0 12px">Another manager must change your own hours.</div>'
    : fixPending(s) ? `<div class="claim-warn" style="margin:0 0 12px">${fixText(s).map((t) => `⏱ ${esc(t)}`).join('<br>')}
      <div style="display:flex;gap:8px;margin-top:8px"><button class="btn btn-ghost btn-sm" data-click="decideAdjust(false,this)">Keep the clocked time</button><button class="btn btn-primary btn-sm" data-click="decideAdjust(true,this)">Correct the time</button></div></div>` : '';
  const list = facts(s);
  $('ts-history').innerHTML = list.length ? `<div class="hist"><div class="lbl">History</div>${list.map((t) => `<div class="hist-row">${esc(t)}</div>`).join('')}</div>` : '';
  on.tsPreview();
  openModal('ts');
};
on.tsPreview = () => {
  const show = (text, color) => {
    $('ts-hours').textContent = text;
    $('ts-hours').style.color = color;
  };
  if (!$('ts-in').value || !$('ts-out').value) return show('Still on duty — no clock-out yet', 'var(--text3)');
  const h = (new Date($('ts-out').value) - new Date($('ts-in').value)) / 36e5;
  if (h <= 0) return show('Clock-out must be after clock-in', 'var(--rose)');
  if (h > MAX_HOURS) return show(`${hrs(h)} — a shift can’t be longer than 24h`, 'var(--rose)');
  show(`${hrs(h)} worked`, 'var(--green)');
};
on.saveTimesheet = async (btn) => {
  const came = $('ts-in').value;
  const left = $('ts-out').value;
  const reason = $('ts-why').value.trim();
  // Sans fuseau : le serveur lit l'heure du New Hampshire
  const body = {
    ...(came && came !== field(cameAt(edit)) && { clock_in_at: came }), ...(left && left !== field(leftAt(edit)) && { clock_out_at: left }),
  };
  if (!Object.keys(body).length) return closeModal('ts');
  if (reason.length < 3) {
    $('ts-why').focus();
    return toast('Write the reason for the change', 'error');
  }
  if (!await run(btn, () => api('POST', `shifts/${edit.id}/times`, { ...body, reason }))) return;
  closeModal('ts');
  toast('Timesheet saved');
  await loadTimesheets();
};
on.decideAdjust = async (accept, btn) => {
  let done = false;
  await run(btn, async () => { done = await decideFix(edit.id, accept); });
  if (!done) return;
  closeModal('ts');
  await loadTimesheets();
};

// ── Exports CSV ──────────────────────────────────────────────────────
function cell(v) {
  let s = String(v ?? '');
  // Un texte qui commence par = + - @ serait lu comme une formule par Excel
  if (typeof v === 'string' && /^[=+\-@\t\r]/.test(s)) s = `'${s}`;
  return /[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}
function download(name, rows) {
  const csv = `\uFEFF${rows.map((r) => r.map(cell).join(',')).join('\r\n')}`;
  const a = Object.assign(document.createElement('a'), { download: name, href: URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' })) });
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
on.exportTimesheets = () => {
  const list = filtered().filter(inWeek);
  download(`shifty-timesheets-${monday}.csv`, [
    ['Employee', 'Employee ID', 'House', 'Date', 'Clock in', 'Clock out', 'Hours', 'Status', 'Corrected by manager', 'Daily note'],
    ...list.map((s) => [
      userName(s.user_id), person(s.user_id)?.employee_id, siteName(s.site_id), isoDay(cameAt(s)), time(cameAt(s)), s.clock_out_at ? time(leftAt(s)) : '',
      s.clock_out_at ? shiftHours(s) : '', s.status === 'active' ? 'On duty' : s.approval_status, edited(s) ? 'yes' : '', s.note,
    ]),
  ]);
  toast(`${plural(list.length, 'timesheet')} exported`);
};
// Heures approuvées de la semaine par employé ; overtime au-delà de 40 h
on.exportPaylocity = () => {
  const by = new Map();
  for (const s of shifts) if (inWeek(s) && s.approval_status === 'approved') by.set(s.user_id, (by.get(s.user_id) ?? 0) + shiftHours(s));
  if (!by.size) return toast('No approved hours this week yet', 'error');
  const round = (n) => Math.round(n * 100) / 100;
  download(`paylocity-approved-hours-${monday}.csv`, [
    ['Employee', 'Employee ID', 'Email', 'Week of', 'Regular hours', 'Overtime hours', 'Total hours', 'Hourly rate'],
    ...[...by].sort((a, b) => userName(a[0]).localeCompare(userName(b[0]))).map(([id, h]) => {
      const t = person(id);
      return [userName(id), t?.employee_id, t?.email, monday, round(Math.min(40, h)), round(Math.max(0, h - 40)), round(h), t?.hourly_rate];
    }),
  ]);
  toast(`${plural(by.size, 'employee')} exported for Paylocity`);
};
