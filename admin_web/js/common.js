// Ce que toutes les pages partagent : maisons, équipe, petits éléments, boutons.
import { addDays, api, day, get, isoDay, isoTime, time, today } from './api.js';
import { bump } from './motion.js';
import { staffColor, staffKey } from './staff_colors.js';

export const $ = (id) => document.getElementById(id);
export const state = { me: null, page: 'dashboard', sites: [], team: [] };

export async function loadGlobals() {
  [state.sites, state.team] = await Promise.all([get('sites'), get('team')]);
}
export const siteName = (id) => state.sites.find((s) => s.id === id)?.name ?? '—';
export const person = (id) => state.team.find((t) => t.id === id);
export const userName = (id) => person(id)?.full_name ?? 'Unknown';
export const ROLES = { employee: 'DSP', nurse: 'Nurse', hr: 'HR', coordinator: 'Coordinator', manager: 'Manager', super_admin: 'Admin' };

// ── Boutons ──────────────────────────────────────────────────────────
// data-click="fonction('a',this)" : la page n'exécute aucun code écrit dans le HTML,
// elle appelle seulement une fonction inscrite ici.
export const on = {};
const ARG = /'([^']*)'|this\.value|this|true|false|null|-?\d+/g;
async function call(el, type) {
  const [, name, list] = /^(\w+)\((.*)\)$/.exec(el.dataset[type]) ?? [];
  if (!Object.hasOwn(on, name)) return console.error('Unknown action', el.dataset[type]);
  const args = [...list.matchAll(ARG)].map(([raw, text]) => (text !== undefined ? text
    : raw === 'this' ? el : raw === 'this.value' ? el.value : JSON.parse(raw)));
  try {
    await on[name](...args);
  } catch (e) {
    console.error(e);
    toast(e.message, 'error');
  }
}
for (const type of ['click', 'change', 'input']) {
  document.addEventListener(type, (e) => {
    const el = e.target.closest?.(`[data-${type}]`);
    if (el && !el.disabled) call(el, type);
  });
}

/** Bloque les boutons voisins pendant l'envoi ; montre l'erreur du serveur. Rend vrai si tout s'est bien passé. */
export async function run(btn, action) {
  const all = [...btn.parentElement.querySelectorAll('button')].filter((b) => !b.disabled);
  all.forEach((b) => (b.disabled = true));
  try {
    await action();
    return true;
  } catch (e) {
    toast(e.message, 'error');
    return false;
  } finally {
    all.forEach((b) => (b.disabled = false));
  }
}

// ── Texte et petits éléments ─────────────────────────────────────────
// Tout ce qui vient de quelqu'un (noms, notes, rapports) passe par esc() avant innerHTML
export const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
export const chip = (text, col) => `<span class="chip" style="color:${col};background:color-mix(in srgb, ${col} 16%, transparent)">${esc(text)}</span>`;
export const empty = (text, icon = '') => `<div class="empty">${icon ? `<div class="empty-icon">${icon}</div>` : ''}<div class="empty-text">${text}</div></div>`;
export const loading = '<div class="loading"><div class="spinner"></div>Loading…</div>';
export const initials = (n = '') => n.split(' ').map((p) => p[0] || '').join('').slice(0, 2).toUpperCase() || '?';
export function avEl(name, sz = 32) {
  const vars = ['--green', '--blue', '--orange', '--lilac', '--orange', '--rose'];
  const c = `var(${vars[[...name].reduce((s, x) => s + x.charCodeAt(0), 0) % vars.length]})`;
  return `<div class="av" style="width:${sz}px;height:${sz}px;font-size:${sz * .33}px;background:color-mix(in srgb,${c} 13%,transparent);border:1.5px solid color-mix(in srgb,${c} 33%,transparent);color:${c}">${esc(initials(name))}</div>`;
}
export function shiftBadge(t) {
  const [cls, label] = {
    day: ['badge-yellow', 'Day'], evening: ['badge-purple', 'Evening'], overnight: ['badge-blue', 'Overnight'],
  }[t] ?? ['badge-blue', t === 'float' ? 'Float' : 'Shadow'];
  return `<span class="badge ${cls}">${label}</span>`;
}
export function setBadge(id, n) {
  const before = Number($(id).textContent);
  $(id).textContent = n;
  $(id).style.display = n ? '' : 'none';
  if (n > before) bump($(id));
}

let toastTimer;
export function toast(msg, type = 'success') {
  $('toast').textContent = (type === 'success' ? '✓ ' : '✕ ') + msg;
  $('toast').className = `toast show ${type}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($('toast').className = 'toast'), 4000);
}

// ── Fenêtres ─────────────────────────────────────────────────────────
let answer = null; // ce qui attend la réponse à la petite question
export const openModal = (id) => $(`m-${id}`).classList.add('open');
export const closeModal = (id) => {
  $(`m-${id}`).classList.remove('open');
  if (id === 'ask') answer?.(null);
};
on.closeModal = closeModal;

/** Demande un texte, un nombre, un choix (options) ou juste oui (plain). Rend la réponse, ou null si on annule. */
export function ask(title, { text = '', button = 'OK', value = '', options, type = 'text', max = 300, required = false, plain = false } = {}) {
  answer?.(null);
  $('askTitle').textContent = title;
  $('askText').textContent = text;
  $('askGo').textContent = button;
  $('askField').innerHTML = plain ? '' : options
    ? `<select class="form-select" id="askInput">${options.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('')}</select>`
    : `<input class="form-input" id="askInput" type="${type}"${type === 'number' ? ' min="0" max="500" step="0.01"' : ` maxlength="${max}"`}${required ? ' required' : ''} value="${esc(value)}"/>`;
  openModal('ask');
  $(plain ? 'askGo' : 'askInput').focus();
  return new Promise((resolve) => {
    answer = (v) => {
      answer = null;
      $('m-ask').classList.remove('open');
      resolve(v);
    };
  });
}
/** Question oui / non. */
export const confirmed = async (title, text, button) => (await ask(title, { text, button, plain: true })) !== null;
$('askForm').addEventListener('submit', (e) => {
  e.preventDefault();
  const input = $('askInput');
  if (input?.required && !input.value.trim()) return;
  answer?.(input ? input.value.trim() : '');
});

// ── Dates : des textes « 2026-12-14 », jamais le fuseau de l'ordinateur ──
export function mondayOf(iso) {
  return addDays(iso, -((new Date(`${iso}T12:00:00Z`).getUTCDay() + 6) % 7));
}
export const weekOf = (monday) => [...Array(7)].map((_, i) => addDays(monday, i));
/** « Dec 14 » */
export const shortLabel = (iso) => day(iso).split(', ')[1];
export const weekLabel = (monday) => `${shortLabel(monday)} – ${shortLabel(addDays(monday, 6))}, ${addDays(monday, 6).slice(0, 4)}`;

// ── Pointages ────────────────────────────────────────────────────────
// L'heure qui compte : celle corrigée si un manager l'a acceptée, sinon l'heure pointée
export const cameAt = (s) => (s.adjust_status === 'approved' && s.requested_clock_in_at) || s.clock_in_at;
export const leftAt = (s) => (s.clock_out_at && s.out_adjust_status === 'approved' && s.requested_clock_out_at) || s.clock_out_at;
export const shiftHours = (s) => Number(s.hours_worked ?? 0);
export const fixPending = (s) => s.adjust_status === 'pending' || s.out_adjust_status === 'pending';
export const isPending = (s) => s.status === 'completed' && s.approval_status === 'pending';
export const isMine = (s) => s.user_id === state.me.id;
export const elapsed = (from) => (Date.now() - new Date(from)) / 36e5;
export const hrs = (h) => `${(Math.round(h * 10) / 10).toFixed(1)}h`;
export const dur = (h) => `${Math.floor(h)}h ${Math.floor((h % 1) * 60)}m`;
export function shiftType(s) {
  const h = Number(isoTime(cameAt(s)).slice(0, 2));
  return h >= 5 && h < 13 ? 'day' : h >= 13 && h < 21 ? 'evening' : 'overnight';
}
/** Ce que l'employé demande, en clair. */
export function fixText(s) {
  return [
    s.adjust_status === 'pending' && `Arrived ${time(s.requested_clock_in_at)}, clocked in ${time(s.clock_in_at)} — “${s.adjust_reason}”${s.adjust_coworker ? ` (${s.adjust_coworker} was there)` : ''}`,
    s.out_adjust_status === 'pending' && `Left ${time(s.requested_clock_out_at)}, ${s.auto_stopped ? 'stopped automatically at' : 'clocked out'} ${time(s.clock_out_at)} — “${s.out_adjust_reason}”`,
  ].filter(Boolean);
}
/** Répond à une correction d'heure ; rend faux si le manager annule. */
export async function decideFix(id, approve) {
  let note = null;
  if (!approve) {
    note = await ask('Decline this correction?', { text: 'The employee sees your reason in the app.', button: 'Decline', required: true });
    if (!note) return false;
  }
  await api('POST', `shifts/${id}/correction`, { approve, note });
  toast(approve ? 'Hours corrected' : 'Correction declined', approve ? 'success' : 'error');
  return true;
}
/** Heures sup : au-delà de 40 h par semaine, dans l'ordre. Rend { id du shift: heures sup }. */
export function overtimeByShift(shifts) {
  const total = {};
  const ot = {};
  for (const s of shifts.filter((x) => x.clock_out_at && x.approval_status !== 'rejected').sort((a, b) => (cameAt(a) < cameAt(b) ? -1 : 1))) {
    const k = `${s.user_id}|${mondayOf(isoDay(cameAt(s)))}`;
    const before = total[k] ?? 0;
    total[k] = before + shiftHours(s);
    ot[s.id] = Math.max(0, total[k] - 40) - Math.max(0, before - 40);
  }
  return ot;
}
/** Pointages depuis [days] jours (62 au plus pour le serveur), les plus récents d'abord. */
export async function recentShifts(days = 45) {
  return (await get('shifts', { start: addDays(today(), -days), end: today() })).reverse();
}

// ── Planning ─────────────────────────────────────────────────────────
export const TYPES = [
  ['day', 'Day', '7:00 AM – 3:00 PM'], ['evening', 'Evening', '3:00 PM – 11:00 PM'], ['overnight', 'Overnight', '11:00 PM – 7:00 AM'],
  ['float', 'Float', ''], ['shadow', 'Shadow', ''],
];
export const hoursOf = (s) => `${time(s.start_at)} – ${time(s.end_at)}`;
export const slotOf = (s) => `${TYPES.find(([t]) => t === s.shift_type)?.[1] ?? s.shift_type} ${hoursOf(s)}`;
const COLORS = 'shiftyStaffColors';
let colors = {};
try { colors = JSON.parse(localStorage.getItem(COLORS)) ?? {}; } catch { /* stockage bloqué */ }
export const colorFor = (name) => colors[staffKey(name)] ?? staffColor(name);
export function saveColor(name, color) {
  colors[staffKey(name)] = color;
  localStorage.setItem(COLORS, JSON.stringify(colors));
}
/** Le compte qui correspond à un nom du planning, seulement s'il n'y a pas de doute. */
export function matchPerson(name) {
  const [first, last] = name.trim().toLowerCase().split(/\s+/);
  if (!first) return null;
  const people = state.team.filter((t) => t.employee_id && t.status !== 'inactive');
  const same = people.filter((t) => staffKey(t.full_name) === staffKey(name));
  if (same.length) return same.length === 1 ? same[0] : null;
  const hits = people.filter((t) => {
    const [f, ...rest] = t.full_name.toLowerCase().split(/\s+/);
    return staffKey(f) === staffKey(first) && (!last || (rest.at(-1) ?? '').startsWith(staffKey(last)));
  });
  return hits.length === 1 ? hits[0] : null;
}
/** Enregistre un shift ; si la personne travaille déjà à ces heures, demande avant de continuer. */
export async function saveSchedule(method, path, body) {
  try {
    await api(method, path, body);
  } catch (e) {
    if (e.status !== 409) throw e;
    if (!await confirmed('Two shifts at the same time', e.message, 'Save anyway')) return false;
    await api(method, path, { ...body, allow_overlap: true });
  }
  return true;
}
