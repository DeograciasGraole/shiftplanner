// Entrée du panel : connexion, menu, thème, recherche et alertes.
// C'est le panel de la première version de Shifty (shifty/web_admin), relié au serveur de la nouvelle app.
import { get, resume, session, signIn, signOut } from './api.js';
import { $, initials, loadGlobals, on, setBadge, state, toast } from './common.js';
import { loadApprovals, waiting } from './approvals.js';
import { loadCalendar } from './calendar.js';
import { loadDashboard, refreshDashboard } from './dashboard.js';
import { loadBenefits } from './benefits.js';
import { loadIncidents } from './docs.js';
import { circleFrom, movePill, ringBell } from './motion.js';
import { loadMessages, resetMessages, watchMessages } from './messages.js';
import { loadEmployees, loadIndividuals, loadSchedules } from './people.js';
import { loadSites } from './sites.js';
import { loadTimesheets } from './timesheets.js';

const PAGES = {
  dashboard: loadDashboard, calendar: loadCalendar, approvals: loadApprovals, incidents: loadIncidents, messages: loadMessages,
  employees: loadEmployees, individuals: loadIndividuals, shifts: loadTimesheets, schedules: loadSchedules, sites: loadSites,
  benefits: loadBenefits,
};
let seen = null; // demandes déjà annoncées
const REPORT_NAMES = {
  incident: 'incident report', medication: 'medication occurrence', seizure: 'seizure report',
  restraint: 'emergency restraint', fire_drill: 'fire drill', nursing: 'nursing intervention',
};

// ── Connexion ────────────────────────────────────────────────────────
function showLogin(message = '') {
  state.me = null;
  $('lErr').textContent = message;
  $('lErr').style.display = message ? 'block' : 'none';
  $('lPass').value = '';
  $('loginWrap').style.display = 'flex';
  $('appWrap').style.display = 'none';
  document.querySelectorAll('.modal-overlay.open, .detail-modal-overlay.open').forEach((m) => m.classList.remove('open'));
}
async function enter(me) {
  state.me = me;
  seen = null;
  resetMessages();
  const name = me.full_name;
  $('sideName').textContent = name;
  $('sideAv').textContent = $('topAv').textContent = initials(name);
  $('topName').textContent = name.split(' ')[0];
  await loadGlobals();
  $('loginWrap').style.display = 'none';
  $('appWrap').style.display = 'flex';
  on.refreshCurrent().catch((e) => toast(e.message, 'error'));
  watch();
}
let entering = false;
on.doLogin = async () => {
  if (entering) return;
  entering = true;
  $('lErr').style.display = 'none';
  try {
    await enter(await signIn($('lEmail').value.trim(), $('lPass').value));
  } catch (e) {
    showLogin(e.message);
  } finally {
    entering = false;
  }
};
for (const id of ['lEmail', 'lPass']) $(id).addEventListener('keydown', (e) => e.key === 'Enter' && on.doLogin());
on.doLogout = async () => {
  await signOut();
  showLogin();
};
session.onEnd = () => state.me && showLogin('Your session has ended. Sign in again.');

// ── Menu ─────────────────────────────────────────────────────────────
on.nav = async (page, btn) => {
  document.querySelectorAll('.page').forEach((p) => p.classList.toggle('active', p.id === `page-${page}`));
  document.querySelectorAll('.nav-item').forEach((n) => n.classList.toggle('active', n === btn));
  movePill();
  state.page = page;
  $('globalSearch').value = '';
  await PAGES[page]();
};
on.refreshCurrent = () => on.nav(state.page, document.querySelector('.nav-item.active'));

// La recherche du haut filtre la page ouverte
on.onSearch = (text) => {
  const find = { calendar: 'calFind', shifts: 'tsFind', sites: 'siteFind' }[state.page];
  if (find) {
    $(find).value = text;
    $(find).dispatchEvent(new Event('input', { bubbles: true }));
    return;
  }
  const q = text.trim().toLowerCase();
  for (const row of document.querySelectorAll('.page.active :is(tbody tr, .claim, .inc-row, .msg-space)')) {
    row.hidden = !!q && !row.textContent.toLowerCase().includes(q);
  }
};

// ── Thème ────────────────────────────────────────────────────────────
const isDark = () => document.documentElement.dataset.theme === 'dark';
const themeIcon = () => ($('themeBtn').textContent = isDark() ? '☀' : '☾');
on.toggleTheme = () => circleFrom($('themeBtn'), () => {
  const dark = !isDark();
  if (dark) document.documentElement.dataset.theme = 'dark';
  else delete document.documentElement.dataset.theme;
  try { localStorage.setItem('shiftyTheme', dark ? 'dark' : 'light'); } catch { /* stockage bloqué */ }
  themeIcon();
});
themeIcon();

// ── Alertes : ce qui attend une réponse, vérifié toutes les 30 secondes ───────
async function watch() {
  if (!state.me) return;
  try {
    const [w, incidents, reports] = await Promise.all([waiting(), get('incidents'), get('reports')]);
    const fresh = [...incidents.map((i) => ({ ...i, kind: 'incident' })), ...reports].filter((i) => i.status === 'submitted');
    setBadge('apprBadge', w.count);
    setBadge('incBadge', fresh.length);
    const alerts = new Map([...w.alerts, ...fresh.map((i) => [i.id, `New ${REPORT_NAMES[i.kind]} at ${i.site_name} — see Documentation`])]);
    $('notifDot').style.display = alerts.size ? 'block' : 'none';
    if (seen && [...alerts.keys()].some((id) => !seen.has(id))) ringBell();
    for (const [id, text] of alerts) {
      if (!seen || seen.has(id)) continue;
      toast(text);
      // L'alerte sort du panel : aucun nom dessus
      if (window.Notification?.permission === 'granted') new Notification('Shifty', { body: 'Something new is waiting for you.', tag: id });
    }
    const first = !seen; // à l'ouverture, la page vient d'être chargée
    seen = new Set(alerts.keys());
    if (!first && state.page === 'dashboard') await refreshDashboard(w, incidents);
    await watchMessages();
  } catch { /* la page ouverte montre déjà l'erreur */ }
}
setInterval(watch, 30_000);
on.enableAlerts = async () => {
  if (!window.Notification) return toast('This browser cannot show notifications', 'error');
  const ok = await Notification.requestPermission() === 'granted';
  toast(ok ? 'Alerts on — you will be notified of new requests' : 'Alerts are blocked in this browser', ok ? 'success' : 'error');
};

resume().then((me) => (me ? enter(me) : showLogin())).catch((e) => showLogin(e.status === 401 ? '' : e.message));
