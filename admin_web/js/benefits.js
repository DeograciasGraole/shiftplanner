// Avantages de l'employeur : une tuile par avantage, comme dans l'app. Le bureau les écrit ici.
import { api, get } from './api.js';
import { $, closeModal, confirmed, empty, esc, on, openModal, run, toast } from './common.js';
import { rise } from './motion.js';

const COLORS = { coral: 'Coral', lime: 'Lime', sky: 'Sky', peach: 'Peach', butter: 'Butter', lavender: 'Lavender', plain: 'Plain' };
const TILE = { coral: 't-coral', lime: 't-lime', sky: 't-sky', peach: 't-peach', butter: 't-day', lavender: 't-night', plain: '' };
const ICONS = {
  shield: 'Insurance', piggy: 'Savings', school: 'School', file: 'Forms', beach: 'Time off',
  wallet: 'Money', heart: 'Wellness', tag: 'Discounts', info: 'Information',
};
let list = [];
let editing = null;

export async function loadBenefits() {
  list = await get('benefits');
  const grid = $('benBento');
  $('benCount').textContent = list.length
    ? `${list.filter((b) => b.visible).length} shown in the app${list.some((b) => !b.visible) ? `, ${list.filter((b) => !b.visible).length} hidden` : ''}`
    : 'What your employer offers, shown in the app';
  grid.innerHTML = list.length
    ? list.map((b) => `
      <button class="tile w3 ${TILE[b.color] ?? ''} ben-tile${b.visible ? '' : ' ben-hidden'}" data-click="editBenefit('${b.id}')">
        <div class="t-hd"><div>${esc(b.title)}<em>${esc(b.subtitle ?? '')}</em></div><span class="t-chip">${esc(ICONS[b.icon] ?? '')}</span></div>
        <div class="t-foot">${b.points.length ? `${b.points.length} condition${b.points.length === 1 ? '' : 's'}` : 'No conditions'} · ${b.links.length} link${b.links.length === 1 ? '' : 's'}${b.visible ? '' : ' · Hidden'}</div>
      </button>`).join('')
    : `<div class="w12">${empty('No benefits yet. Add the first one, and DSPs will see it in the app.')}</div>`;
  rise(grid.children);
}
on.loadBenefits = loadBenefits;

const lines = (v) => v.split('\n').map((x) => x.trim()).filter(Boolean);

on.editBenefit = (id) => {
  const b = list.find((x) => x.id === id) ?? { color: 'coral', icon: 'info', points: [], links: [], visible: true, sort_order: list.length };
  editing = id ?? null;
  $('benTitle').textContent = editing ? 'Edit benefit' : 'Add benefit';
  $('ben-title').value = b.title ?? '';
  $('ben-sub').value = b.subtitle ?? '';
  $('ben-color').innerHTML = Object.entries(COLORS).map(([k, v]) => `<option value="${k}"${k === b.color ? ' selected' : ''}>${v}</option>`).join('');
  $('ben-icon').innerHTML = Object.entries(ICONS).map(([k, v]) => `<option value="${k}"${k === b.icon ? ' selected' : ''}>${v}</option>`).join('');
  $('ben-intro').value = b.intro ?? '';
  $('ben-points').value = b.points.join('\n');
  $('ben-links').value = b.links.map((l) => `${l.label} | ${l.url}`).join('\n');
  $('ben-mail').value = b.contact_email ?? '';
  $('ben-order').value = b.sort_order ?? 0;
  $('ben-visible').checked = b.visible;
  $('ben-del').hidden = !editing;
  openModal('ben');
};

on.saveBenefit = async (btn) => {
  const links = [];
  for (const line of lines($('ben-links').value)) {
    const [label, url] = line.split('|').map((x) => x.trim());
    if (!label || !url) return toast('Write each link as: Label | https://…', 'error');
    links.push({ label, url });
  }
  const body = {
    title: $('ben-title').value.trim(), subtitle: $('ben-sub').value, color: $('ben-color').value, icon: $('ben-icon').value,
    intro: $('ben-intro').value, points: lines($('ben-points').value), links, contact_email: $('ben-mail').value,
    sort_order: Number($('ben-order').value) || 0, visible: $('ben-visible').checked,
  };
  if (!body.title) return toast('Give the benefit a title.', 'error');
  const ok = await run(btn, () => (editing ? api('PUT', `benefits/${editing}`, body) : api('POST', 'benefits', body)));
  if (!ok) return;
  closeModal('ben');
  toast(editing ? 'Benefit saved' : 'Benefit added');
  await loadBenefits();
};

on.deleteBenefit = async (btn) => {
  const b = list.find((x) => x.id === editing);
  if (!b || !(await confirmed(`Delete “${b.title}”?`, 'DSPs will no longer see it in the app. This cannot be undone.', 'Delete'))) return;
  if (!(await run(btn, () => api('DELETE', `benefits/${b.id}`)))) return;
  closeModal('ben');
  toast('Benefit deleted');
  await loadBenefits();
};
