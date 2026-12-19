// L'API de Shifty (session du manager) et les dates, toujours à l'heure du New Hampshire.

// ── API ──────────────────────────────────────────────────────────────
// Le jeton d'accès reste en mémoire ; celui de renouvellement est oublié à la fermeture de l'onglet.
const KEY = 'shifty-admin-refresh';
let access = null;
let refreshing = null;
export const session = { onEnd: () => {} };

class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status; // 0 : serveur injoignable
  }
}

async function send(method, path, body) {
  const headers = {};
  const file = body instanceof FormData; // le navigateur écrit lui-même l'en-tête d'un fichier
  if (body && !file) headers['Content-Type'] = 'application/json';
  if (access) headers.Authorization = `Bearer ${access}`;
  let res;
  try {
    res = await fetch(`/api/v1/${path}`, { method, headers, body: file ? body : body && JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection.");
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null);
  if (!res.ok) {
    const d = data?.detail;
    throw new ApiError(res.status, typeof d === 'string' ? d : d?.[0]?.msg ?? 'Something went wrong. Try again.');
  }
  return data;
}

function keep(tokens) {
  access = tokens.access_token;
  sessionStorage.setItem(KEY, tokens.refresh_token);
}
function forget() {
  access = null;
  sessionStorage.removeItem(KEY);
}

// Un seul renouvellement à la fois : le serveur annule l'ancien jeton à chaque fois
function refresh() {
  refreshing ??= (async () => {
    const token = sessionStorage.getItem(KEY);
    if (!token) throw new ApiError(401, 'Please sign in.');
    access = null;
    keep(await send('POST', 'refresh-token', { refresh_token: token }));
  })().finally(() => (refreshing = null));
  return refreshing;
}

export async function api(method, path, body) {
  try {
    return await send(method, path, body);
  } catch (e) {
    if (e.status !== 401) throw e;
  }
  try {
    await refresh();
  } catch (e) {
    if (e.status) {
      forget();
      session.onEnd();
    }
    throw e;
  }
  return send(method, path, body);
}
export function get(path, params = {}) {
  const query = new URLSearchParams(Object.entries(params).filter(([, v]) => v != null)).toString();
  return api('GET', query ? `${path}?${query}` : path);
}

async function manager() {
  const me = await api('GET', 'me');
  if (me.role !== 'manager' && me.role !== 'super_admin') {
    await signOut();
    throw new ApiError(403, 'This panel is for managers. Use the Shifty app instead.');
  }
  return me;
}
export async function signIn(identifier, password) {
  access = null;
  keep(await send('POST', 'login', { identifier, password }));
  return manager();
}
/** Le manager déjà connecté dans cet onglet, sinon null. */
export async function resume() {
  if (!sessionStorage.getItem(KEY)) return null;
  await refresh();
  return manager();
}
export async function signOut() {
  const token = sessionStorage.getItem(KEY);
  forget();
  if (token) await send('POST', 'logout', { refresh_token: token }).catch(() => {});
}

// ── Dates (heure du New Hampshire) ─────────────────
const TZ = 'America/New_York';
const fmt = (o) => new Intl.DateTimeFormat('en-US', { timeZone: TZ, ...o });
const dayFmt = fmt({ weekday: 'short', month: 'short', day: 'numeric' });
const shortFmt = fmt({ month: 'short', day: 'numeric' });
const timeFmt = fmt({ hour: 'numeric', minute: '2-digit' });
const isoFmt = new Intl.DateTimeFormat('en-CA', { timeZone: TZ });
// Une date seule (« 2026-12-14 ») est prise à midi : le même jour en hiver et en été
const at = (v) => new Date(v.length === 10 ? `${v}T17:00:00Z` : v);
export const day = (v) => dayFmt.format(at(v));
export const shortDay = (v) => shortFmt.format(at(v));
export const time = (v) => (v ? timeFmt.format(at(v)) : '–');
export const isoDay = (v) => isoFmt.format(at(v));
const clockFmt = fmt({ hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
/** « 15:00 », pour un champ heure. */
export const isoTime = (v) => clockFmt.format(at(v));
export const today = () => isoFmt.format(new Date());
export function addDays(iso, n) {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
