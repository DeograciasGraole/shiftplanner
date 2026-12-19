import { addDays, api, day, get, isoDay, time, today } from './api.js';
import {
  $, ask, avEl, cameAt, chip, confirmed, decideFix, empty, esc, fixPending, fixText, hoursOf, hrs, isMine, isPending, leftAt, mondayOf, on,
  overtimeByShift, plural, recentShifts, run, saveSchedule, setBadge, shiftBadge, shiftHours, shiftType, shortLabel, siteName, slotOf,
  state, toast, userName, weekOf,
} from './common.js';
import { leave } from './motion.js';

let data = null;

/** Tout ce qui attend la réponse d'un manager, et de quoi prévenir quand une demande arrive. */
export async function waiting() {
  const [shifts, claims, swaps, callOuts] = await Promise.all([
    recentShifts(60), get('schedules', { start: today(), end: addDays(today(), 60), pending_claims: true }), get('swaps/pending'), get('call-outs/pending'),
  ]);
  const pending = shifts.filter(isPending).sort((a, b) => (cameAt(a) < cameAt(b) ? -1 : 1));
  const fixes = shifts.filter((s) => fixPending(s) && !isMine(s));
  return {
    shifts, swaps, callOuts, claims, pending, fixes,
    // Une correction d'heure et ses heures à approuver comptent pour une seule demande
    count: pending.filter((s) => !isMine(s)).length + fixes.filter((s) => !isPending(s)).length + claims.length + swaps.length + callOuts.length,
    alerts: [
      ...claims.map((c) => [`claim-${c.id}`, `${userName(c.claimed_by)} asks for an open shift — see Approvals`]),
      ...swaps.map((s) => [s.id, `${s.coworker.full_name} agreed to swap with ${s.requester.full_name} — see Approvals`]),
      ...callOuts.map((c) => [c.id, `${c.requester.full_name} called out — see Approvals`]),
      ...fixes.map((s) => [`fix-${s.id}`, `${userName(s.user_id)} asks for a time correction — see Approvals`]),
    ],
  };
}

export async function loadApprovals() {
  const next = await waiting();
  const { shifts, pending, claims } = next;
  // Le planning des semaines demandées, pour prévenir d'un overtime
  const weeks = [...new Set(claims.map((c) => mondayOf(c.date)))];
  next.planned = (await Promise.all(weeks.map((w) => get('schedules', { start: w, end: addDays(w, 6) })))).flat();
  const ot = next.ot = overtimeByShift(shifts);
  data = next;
  const monday = mondayOf(today());
  const week = shifts.filter((s) => isoDay(cameAt(s)) >= monday && s.clock_out_at && s.approval_status !== 'rejected');
  const late = new Set(week.filter((s) => ot[s.id] > 0).map((s) => s.user_id)).size;
  $('apprSub').textContent = `Week of ${shortLabel(monday)} – ${shortLabel(addDays(monday, 6))} · hours and open-shift claims waiting for you`;
  $('ap-hours').textContent = hrs(pending.reduce((n, s) => n + shiftHours(s), 0));
  $('ap-hours-n').textContent = plural(pending.length, 'timesheet');
  $('ap-ot').textContent = hrs(week.reduce((n, s) => n + ot[s.id], 0));
  $('ap-ot-n').textContent = late ? `${late} staff over 40h` : 'nobody over 40h';
  $('ap-claims').textContent = $('ap-claims-badge').textContent = claims.length;
  $('ap-today').textContent = week.filter((s) => s.approval_status === 'approved').length;
  $('ap-pending-badge').textContent = `${pending.length} pending`;
  const ready = pending.filter(canApprove).length;
  $('approveAllBtn').disabled = !ready;
  $('approveAllBtn').textContent = ready ? `✓ Approve all (${ready})` : '✓ Approve all';
  setBadge('apprBadge', data.count);
  drawHours();
  drawClaims();
  drawRequests();
}
const canApprove = (s) => !fixPending(s) && !isMine(s);

// ── Heures ───────────────────────────────────────────────────────────
function drawHours() {
  const { pending, ot } = data;
  const line = (s) => {
    if (isMine(s)) return '<div class="who-sub">Another manager must approve your hours</div>';
    if (fixPending(s)) return '<div class="who-sub warn">⏱ Asks for a time correction — answer it below first</div>';
    if (s.note) return `<div class="who-sub warn" title="${esc(s.note)}">📝 ${esc(s.note.length > 42 ? `${s.note.slice(0, 42)}…` : s.note)}</div>`;
    return `<div class="who-sub">${esc(siteName(s.site_id))}</div>`;
  };
  const buttons = (s) => (isMine(s) ? '' : `<button class="icon-act no" title="Reject" data-click="decideShift('${s.id}',false,this)">✕</button><button class="icon-act yes" title="${fixPending(s) ? 'Answer the time correction first' : 'Approve'}"${fixPending(s) ? ' disabled style="cursor:not-allowed"' : ''} data-click="decideShift('${s.id}',true,this)">✓</button>`);
  $('apprBody').innerHTML = pending.length ? `<div class="table-wrap"><table>
    <thead><tr><th>Staff</th><th>Date</th><th>Shift</th><th>Clock in – out</th><th>Hours</th><th></th></tr></thead>
    <tbody>${pending.map((s) => {
      const name = userName(s.user_id);
      const o = ot[s.id];
      return `<tr class="${o > 0 ? 'ot' : ''}">
        <td><div class="who">${avEl(name)}<div><div class="primary" style="color:var(--text);font-weight:600">${esc(name)}</div>${line(s)}</div></div></td>
        <td style="white-space:nowrap">${day(cameAt(s))}</td>
        <td>${shiftBadge(shiftType(s))}</td>
        <td style="white-space:nowrap">${time(cameAt(s))} – ${time(leftAt(s))}</td>
        <td style="font-weight:700;color:${o > 0 ? 'var(--orange)' : 'var(--text)'}">${hrs(shiftHours(s))}${o > 0 ? `<span class="ot-tag">+${hrs(o)} OT</span>` : ''}</td>
        <td style="text-align:right;white-space:nowrap">${buttons(s)}</td>
      </tr>`;
    }).join('')}</tbody></table></div>` : empty('All caught up — no timesheets to review', '✓');
}

/** Approuve ou refuse des heures ; rend vrai si c'est fait. */
export async function decideHours(ids, approve, btn) {
  if (!approve && !await confirmed('Reject these hours?', 'They will not count in the paycheck.', 'Reject')) return false;
  return run(btn, async () => {
    const r = await api('POST', 'shifts/approvals', { shift_ids: ids, approve });
    if (!r.updated) throw new Error('These hours can’t be approved yet. Answer the time correction first.');
    toast(`${plural(r.updated, 'timesheet')} ${approve ? 'approved' : 'rejected'}${r.skipped ? ` — ${r.skipped} still waiting` : ''}`, approve ? 'success' : 'error');
  });
}
on.decideShift = async (id, approve, btn) => {
  if (!await decideHours([id], approve, btn)) return;
  await leave(btn.closest('tr'), approve);
  await loadApprovals();
};
on.approveAll = async () => {
  const list = data.pending.filter(canApprove);
  const left = data.pending.length - list.length;
  const text = left ? `${left} will wait (time correction to answer, or your own hours).` : 'They go to the Paylocity export.';
  if (!await confirmed(`Approve ${plural(list.length, 'timesheet')}?`, text, 'Approve all')) return;
  if (!await decideHours(list.map((s) => s.id), true, $('approveAllBtn'))) return;
  const rows = [...$('apprBody').querySelectorAll('tbody tr')];
  await Promise.all(list.map((s) => leave(rows[data.pending.indexOf(s)], true)));
  await loadApprovals();
};

// ── Demandes d'open shift ────────────────────────────────────────────
function drawClaims() {
  const length = (s) => (new Date(s.end_at) - new Date(s.start_at)) / 36e5;
  $('claimsBody').innerHTML = data.claims.map((c) => {
    const who = userName(c.claimed_by);
    const week = weekOf(mondayOf(c.date));
    const before = data.planned.filter((s) => s.user_id === c.claimed_by && week.includes(s.date)).reduce((n, s) => n + length(s), 0);
    const after = before + length(c);
    const warn = after > 40;
    return `<div class="claim">
      <div class="claim-top">
        <div><div style="font-weight:600;font-size:13px">${day(c.date)}</div><div class="who-sub">${hoursOf(c)} · ${esc(siteName(c.site_id))}</div></div>
        ${shiftBadge(c.shift_type)}
      </div>
      <div class="claim-who">${avEl(who, 28)}<div><div style="font-weight:600;font-size:12px">${esc(who)}</div><div class="who-sub ${warn ? 'warn' : ''}">${hrs(before)} this week → ${hrs(after)}</div></div></div>
      ${warn ? `<div class="claim-warn">⚠ Would put ${esc(who.split(' ')[0])} into overtime</div>` : ''}
      <div class="claim-acts"><button class="btn btn-ghost" data-click="decideClaim('${c.id}',false,this)">Decline</button><button class="btn btn-primary" data-click="decideClaim('${c.id}',true,this)">Approve claim</button></div>
    </div>`;
  }).join('') || '<div class="claim"><div class="empty" style="padding:16px"><div class="empty-text">No open-shift claims</div></div></div>';
}
async function reply(btn, path, body, done) {
  const ok = await run(btn, async () => {
    await api('POST', path, body);
    toast(done, body.approve ? 'success' : 'error');
  });
  if (!ok) return;
  await leave(btn.closest('.claim'), body.approve);
  await loadApprovals();
}
on.decideClaim = (id, approve, btn) => reply(btn, `schedules/${id}/claim/decision`, { approve }, approve ? 'Claim approved — shift assigned' : 'Claim declined');

// ── Échanges, corrections d'heure, absences ──────────────────────────
function drawRequests() {
  const line = (icon, col, main, sub) => `<div class="claim-who"><div class="av" style="width:26px;height:26px;border-radius:8px;font-size:12px;background:color-mix(in srgb,${col} 18%,transparent);color:${col}">${icon}</div><div><div style="font-weight:600;font-size:12px">${main}</div><div class="who-sub">${sub}</div></div></div>`;
  const quote = (text) => (text ? `<div class="who-sub" style="margin-top:8px;color:var(--text2)">“${esc(text)}”</div>` : '');
  const first = (p) => esc(p.full_name.split(' ')[0]);
  const shift = (s) => `${day(s.date)} · ${slotOf(s)}${s.individual ? ` · ${esc(s.individual)}` : ''}`;
  const head = (title, sub, tag) => `<div class="claim-top"><div><div style="font-weight:700;font-size:13px">${title}</div><div class="who-sub">${sub}</div></div>${tag}</div>`;
  const fill = (key, box, list, card, none) => {
    $(`cnt-${key}`).textContent = list.length;
    $(box).innerHTML = list.map((r) => `<div class="claim">${card(r)}</div>`).join('') || `<div class="claim"><div class="empty" style="padding:14px"><div class="empty-text">${none}</div></div></div>`;
  };
  fill('swap', 'reqSwaps', data.swaps, (r) => `
    ${head(`${esc(r.requester.full_name)} ⇄ ${esc(r.coworker.full_name)}`, esc(siteName(r.give.site_id)), chip(`✓ ${r.coworker.full_name.split(' ')[0]} agreed`, 'var(--green)'))}
    ${line('→', 'var(--blue)', shift(r.give), `${first(r.requester)}’s shift → ${first(r.coworker)} works it`)}
    ${r.take ? line('←', 'var(--blue)', shift(r.take), `${first(r.coworker)}’s shift → ${first(r.requester)} works it`) : ''}
    ${quote(r.message)}
    <div class="claim-acts"><button class="btn btn-ghost" data-click="decline('swaps','${r.id}',this)">Decline</button><button class="btn btn-primary" data-click="approveSwap('${r.id}',this)">Approve swap</button></div>`, 'No swap request');
  fill('fix', 'reqFix', data.fixes, (s) => `
    ${head(esc(userName(s.user_id)), `${day(s.clock_in_at)} · ${esc(siteName(s.site_id))}`, chip('⏱ Time', 'var(--green)'))}
    ${fixText(s).map((t) => `<div class="who-sub" style="margin-top:8px;color:var(--text2)">${esc(t)}</div>`).join('')}
    <div class="claim-acts"><button class="btn btn-ghost" data-click="answerFix('${s.id}',false,this)">Decline</button><button class="btn btn-green" data-click="answerFix('${s.id}',true,this)">Correct the time</button></div>`, 'No time correction');
  fill('callout', 'reqCallouts', data.callOuts, (r) => `
    ${head(`${esc(r.requester.full_name)} called out`, `${shift(r.schedule)} · ${esc(siteName(r.schedule.site_id))}`, chip(`✆ ${r.reason}`, 'var(--rose)'))}
    ${quote(r.note)}
    <div class="claim-acts"><button class="btn btn-ghost" data-click="coverCallout('${r.id}',this)">Give it to…</button><button class="btn btn-primary" data-click="openCallout('${r.id}',this)">Open the shift</button></div>
    <div class="claim-acts" style="grid-template-columns:1fr"><button class="btn btn-ghost" data-click="decline('call-outs','${r.id}',this)">Decline</button></div>`, 'No call out');
}
on.approveSwap = (id, btn) => reply(btn, `swaps/${id}/decision`, { approve: true }, 'Swap approved — calendar updated');
on.openCallout = (id, btn) => reply(btn, `call-outs/${id}/decision`, { approve: true }, 'Shift opened — staff can ask for it in the app');
on.decline = async (kind, id, btn) => {
  const note = await ask('Decline this request?', { text: 'You can add a short reason for the employee (optional).', button: 'Decline' });
  if (note !== null) await reply(btn, `${kind}/${id}/decision`, { approve: false, note: note || null }, 'Request declined');
};
on.answerFix = async (id, approve, btn) => {
  let done = false;
  await run(btn, async () => { done = await decideFix(id, approve); });
  if (!done) return;
  await leave(btn.closest('.claim'), approve);
  await loadApprovals();
};
on.coverCallout = async (id, btn) => {
  const { requester, schedule } = data.callOuts.find((x) => x.id === id);
  const people = state.team.filter((t) => t.employee_id && t.status === 'active' && t.id !== requester.id);
  const who = await ask(`Who covers ${requester.full_name}'s shift?`, {
    text: `${day(schedule.date)} · ${slotOf(schedule)}`, button: 'Give the shift', options: people.map((t) => [t.employee_id, t.full_name]),
  });
  if (!who) return;
  await run(btn, async () => {
    await api('POST', `call-outs/${id}/decision`, { approve: true });
    const given = await saveSchedule('PATCH', `schedules/${schedule.id}`, { employee_id: who, is_open: false });
    toast(given ? 'Shift covered — calendar updated' : 'Call out confirmed — the shift is open');
  });
  await loadApprovals();
};
