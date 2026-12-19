// Les mêmes conversations que l'app : pour chaque maison, le groupe de la maison et
// celui avec HR, nurse et coordinateur. Les annonces partent dans les groupes de maison.
import { api, day, get, isoDay, shortDay, time, today } from './api.js';
import { $, confirmed, empty, esc, loading, on, plural, ROLES, run, setBadge, state, toast } from './common.js';
import { staffColor } from './staff_colors.js';

const ANN = 'ann';
let groups = [];
let space = null;
let lastSeen = null;
let shown = '';
const keyOf = (g) => `${g.site_id}/${g.kind}`;
const groupOf = (key) => groups.find((g) => keyOf(g) === key);
const LOOK = {
  house: { ic: '⌂', col: 'var(--green)', sub: 'House team' },
  team: { ic: '✚', col: 'var(--blue)', sub: 'House · HR · Nurse · Coordinator' },
};
const iconHtml = ({ ic, col }) => `<div class="msg-ic" style="background:color-mix(in srgb,${col} 18%,transparent);color:${col}">${ic}</div>`;
const ANN_LOOK = { ic: '📣', col: 'var(--pink)' };

export function resetMessages() {
  groups = [];
  space = lastSeen = null;
}
/** Nouveaux messages : pastille du menu, aperçus, et un mot en bas de l'écran. */
export async function watchMessages() {
  groups = await get('chats');
  setBadge('msgBadge', groups.filter((g) => g.unread).length);
  const fresh = lastSeen && groups.find((g) => g.unread && g.last_message?.created_at > lastSeen && keyOf(g) !== space);
  if (fresh) toast(`${fresh.last_message.sender_name} in ${fresh.site_name}: ${fresh.last_message.text.slice(0, 60)}`);
  lastSeen = groups.map((g) => g.last_message?.created_at ?? '').sort().at(-1) || new Date().toISOString();
  if (state.page === 'messages') drawSpaces();
}
export async function loadMessages() {
  await watchMessages();
  await on.openSpace(space ?? (groups[0] ? keyOf(groups[0]) : ANN));
}
// La conversation ouverte se met à jour toute seule
async function refresh() {
  await watchMessages();
  if (space !== ANN) await drawChat();
}
setInterval(() => {
  if (state.me && state.page === 'messages' && space && document.visibilityState === 'visible') refresh().catch(() => {});
}, 8000);

function drawSpaces() {
  const row = (key, name, look, pre, when = '', unread = 0) => `<div class="msg-space${space === key ? ' on' : ''}" data-click="openSpace('${key}')">
    ${iconHtml(look)}
    <div style="flex:1;min-width:0"><div style="font-weight:700;font-size:13.5px">${esc(name)}</div><div class="msg-pre">${esc(pre)}</div></div>
    <div style="display:flex;flex-direction:column;align-items:flex-end;gap:5px"><span class="msg-pre">${when}</span>${unread ? `<span class="msg-unread" style="background:${look.col}">${unread}</span>` : ''}</div>
  </div>`;
  $('msgSpaces').innerHTML = row(ANN, 'Announcements', ANN_LOOK, 'To every house or one house') + groups.map((g) => {
    const m = g.last_message;
    const when = m ? (isoDay(m.created_at) === today() ? time : shortDay)(m.created_at) : '';
    return row(keyOf(g), g.site_name + (g.kind === 'team' ? ' · Team' : ''), LOOK[g.kind], m ? `${m.sender_name.split(' ')[0]}: ${m.text}` : LOOK[g.kind].sub, when, g.unread);
  }).join('');
}

on.openSpace = async (key) => {
  space = key;
  shown = '';
  drawSpaces();
  if (key === ANN) return drawAnnouncement();
  const g = groupOf(key);
  $('msgMain').innerHTML = `<div class="msg-hd">${iconHtml(LOOK[g.kind])}
      <div><div style="font-weight:700;font-size:15px">${esc(g.site_name)}</div><div class="who-sub">${LOOK[g.kind].sub} · same conversation as the app</div></div></div>
    <div class="msg-list" id="msgList">${loading}</div>
    <div class="msg-in"><textarea class="form-textarea" id="msgText" maxlength="2000" placeholder="Message ${esc(g.site_name)}…"></textarea><button class="btn btn-primary" id="msgSend" data-click="sendMsg(this)">Send</button></div>`;
  $('msgText').addEventListener('keydown', (e) => {
    if (e.key !== 'Enter' || e.shiftKey) return;
    e.preventDefault();
    $('msgSend').click();
  });
  await drawChat();
};

async function drawChat() {
  const key = space;
  const list = await get(`chats/${key}/messages`, { limit: 100 });
  if (space !== key || !$('msgList')) return;
  const group = groupOf(key);
  if (group.unread) {
    await api('POST', `chats/${key}/read`);
    group.unread = 0;
    setBadge('msgBadge', groups.filter((g) => g.unread).length);
    drawSpaces();
  }
  const last = list.at(-1)?.id ?? 'none';
  if (space !== key || last === shown) return; // rien de neuf : on ne bouge pas la lecture
  shown = last;
  let prevDay = '';
  let prevWho = '';
  $('msgList').innerHTML = list.map((m) => {
    const d = isoDay(m.created_at);
    const mine = m.sender_id === state.me.id;
    let html = '';
    if (d !== prevDay) {
      html += `<div class="msg-day">${d === today() ? 'Today' : day(d)}</div>`;
      prevWho = '';
    }
    if (!mine && m.sender_id !== prevWho) {
      const c = ['manager', 'super_admin'].includes(m.sender_role) ? 'var(--orange)' : 'var(--blue)';
      html += `<div class="msg-who" style="color:${staffColor(m.sender_name)}">${esc(m.sender_name)} <span class="chip" style="color:${c};background:color-mix(in srgb,${c} 16%,transparent);font-size:10px;padding:1px 7px">${esc(ROLES[m.sender_role] ?? m.sender_role)}</span></div>`;
    }
    prevDay = d;
    prevWho = mine ? '' : m.sender_id;
    return `${html}<div class="msg-b ${mine ? 'me' : 'them'}">${esc(m.text)}</div><div class="msg-t${mine ? ' me' : ''}">${time(m.created_at)}</div>`;
  }).join('') || empty('No message yet — say hello to the team');
  $('msgList').scrollTop = $('msgList').scrollHeight;
}
on.sendMsg = async (btn) => {
  const input = $('msgText');
  const text = input.value.trim();
  if (!text) return;
  const ok = await run(btn, async () => {
    await api('POST', `chats/${space}/messages`, { text });
    input.value = '';
  });
  input.focus();
  if (ok) await refresh();
};

// ── Annonces ─────────────────────────────────────────────────────────
function drawAnnouncement() {
  $('msgMain').innerHTML = `<div class="msg-hd">${iconHtml(ANN_LOOK)}
      <div><div style="font-weight:700;font-size:15px">Announcements</div><div class="who-sub">Sent as a message in the house group · staff get an alert on their phone</div></div></div>
    <div class="msg-list" style="gap:0"><div class="ann-card" style="border-color:color-mix(in srgb,var(--pink) 35%,transparent)">
      <div style="font-weight:700;margin-bottom:10px">New announcement</div>
      <div class="form-row">
        <div class="form-group"><label class="form-label">Send to</label><select class="form-select" id="ann-aud"><option value="">All houses</option>${state.sites.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join('')}</select></div>
        <div class="form-group"><label class="form-label">Title</label><input class="form-input" id="ann-title" maxlength="120" placeholder="Fire drill Saturday 10 AM"/></div>
      </div>
      <div class="form-group"><label class="form-label">Message</label><textarea class="form-textarea" id="ann-body" maxlength="1800"></textarea></div>
      <div style="display:flex"><button class="btn btn-primary" style="margin-left:auto" data-click="postAnn(this)">📣 Post</button></div>
    </div></div>`;
}
on.postAnn = async (btn) => {
  const title = $('ann-title').value.trim();
  const body = $('ann-body').value.trim();
  if (!title || !body) return toast('Write a title and a message', 'error');
  const only = $('ann-aud').value;
  const to = state.sites.filter((s) => !only || s.id === only);
  if (!await confirmed('Post this announcement?', `It goes to ${to.length === 1 ? to[0].name : `all ${to.length} houses`}. It can't be taken back.`, 'Post')) return;
  const missed = [];
  await run(btn, async () => {
    for (const s of to) await api('POST', `chats/${s.id}/house/messages`, { text: `📣 ${title}\n${body}` }).catch(() => missed.push(s.name));
  });
  if (missed.length) return toast(`Not sent to ${missed.join(', ')}. Post it again for these only.`, 'error');
  $('ann-title').value = $('ann-body').value = '';
  toast(`Posted to ${plural(to.length, 'house')}`);
  await watchMessages();
};
