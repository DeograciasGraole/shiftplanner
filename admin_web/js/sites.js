// Carte des maisons : qui est en service, le planning du jour, les individus.
import { get, time, today } from './api.js';
import { $, avEl, cameAt, chip, colorFor, esc, on, plural, recentShifts, state, TYPES, userName } from './common.js';
import { allResidents } from './dashboard.js';

// Adresses des maisons sans position enregistrée, pour la carte seulement (pas pour le pointage).
// Le fichier reste sur cet ordinateur : ces adresses ne vont pas sur GitHub.
// Format : { "mot du nom": ["adresse", "ville", latitude, longitude] }
let places = null;
const loadPlaces = async () => {
  places ??= await fetch('places.local.json').then((r) => (r.ok ? r.json() : {})).catch(() => ({}));
};
const LEAFLET = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet';
// Laisse de la place à la liste (gauche) quand on cadre toutes les maisons
const FIT = { paddingTopLeft: [320, 50], paddingBottomRight: [60, 50] };
let map = null;
let pins = {};
let houses = [];
let chosen = null;

function loadLeaflet() {
  if (window.L) return Promise.resolve();
  return new Promise((ok, ko) => {
    const add = (tag, props) => document.head.append(Object.assign(document.createElement(tag), { crossOrigin: 'anonymous', ...props }));
    add('link', { rel: 'stylesheet', href: `${LEAFLET}.css`, integrity: 'sha384-sHL9NAb7lN7rfvG5lfHpm643Xkcjzp4jFvuavGOndn6pjVqS6ny56CAt3nsEVT4H' });
    add('script', {
      src: `${LEAFLET}.js`, integrity: 'sha384-cxOPjt7s7Iz04uaHJceBmS+qpjv2JkIHNVcuOrM+YHwZOmJGBXI00mdUXEq65HTH',
      onload: ok, onerror: () => ko(new Error('Could not load the map. Check your connection.')),
    });
  });
}

export async function loadSites() {
  const [shifts, residents, schedules] = await Promise.all([
    recentShifts(3), allResidents(), get('schedules', { start: today(), end: today() }), loadLeaflet(), loadPlaces(),
  ]);
  houses = state.sites.map((s) => {
    const place = Object.entries(places).find(([k]) => s.name.toLowerCase().includes(k))?.[1] ?? [];
    const known = s.latitude != null && s.longitude != null;
    const here = (x) => x.site_id === s.id;
    return {
      ...s, address: s.address ?? place[0] ?? '', city: s.city ?? place[1] ?? '',
      lat: known ? s.latitude : place[2], lng: known ? s.longitude : place[3],
      onDuty: shifts.filter((x) => x.status === 'active' && here(x)), individuals: residents.filter(here), today: schedules.filter(here),
    };
  });
  drawMap();
  on.renderHouseList();
  if (chosen) on.selectHouse(chosen, false);
}
on.loadSites = loadSites;
const placed = () => houses.filter((h) => h.lat != null);

function pinIcon(h) {
  const live = h.onDuty.length;
  return window.L.divIcon({
    className: 'house-pin', iconSize: [40, 58], iconAnchor: [20, 46],
    html: `<div class="pin${h.id === chosen ? ' sel' : ''}${live ? ' live' : ''}"><span>${live || '⌂'}</span></div><div class="pin-lbl">${esc(h.name.replace(/^\d+\s+/, ''))}</div>`,
  });
}
const drawPins = () => placed().forEach((h) => pins[h.id].setIcon(pinIcon(h)));
const everyHouse = () => window.L.latLngBounds(placed().map((h) => [h.lat, h.lng]));
function drawMap() {
  const { L } = window;
  if (!map) {
    map = L.map('siteMap', { zoomControl: false });
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, referrerPolicy: 'strict-origin-when-cross-origin', // demandé par OpenStreetMap
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    L.control.zoom({ position: 'bottomleft' }).addTo(map);
    const lowZoom = () => map.getContainer().classList.toggle('zoom-low', map.getZoom() < 11);
    map.on('zoomend', lowZoom).whenReady(lowZoom);
  }
  Object.values(pins).forEach((m) => m.remove());
  pins = {};
  for (const h of placed()) {
    pins[h.id] = L.marker([h.lat, h.lng], { icon: pinIcon(h), riseOnHover: true, title: h.name }).addTo(map).on('click', () => on.selectHouse(h.id));
  }
  // La page vient d'apparaître : la carte doit recalculer sa taille
  setTimeout(() => {
    map.invalidateSize();
    if (!chosen && placed().length) map.fitBounds(everyHouse(), FIT);
  }, 60);
}

on.renderHouseList = () => {
  const q = $('siteFind').value.trim().toLowerCase();
  $('siteCount').textContent = `${plural(houses.length, 'house')} · ${houses.reduce((n, h) => n + h.onDuty.length, 0)} on duty now`;
  $('siteList').innerHTML = houses.filter((h) => `${h.name} ${h.city}`.toLowerCase().includes(q)).map((h) => `
    <button class="house-row${h.id === chosen ? ' sel' : ''}" data-click="selectHouse('${h.id}')">
      <span class="house-dot${h.onDuty.length ? ' live' : ''}"></span>
      <span class="house-txt"><b>${esc(h.name)}</b><i>${esc([h.city, plural(h.individuals.length, 'individual')].filter(Boolean).join(' · '))}</i></span>
      <span class="house-n">${h.onDuty.length ? `${h.onDuty.length} on duty` : ''}</span>
    </button>`).join('') || '<div class="who-sub" style="padding:12px">No house found</div>';
};
on.selectHouse = (id, fly = true) => {
  const h = houses.find((x) => x.id === id);
  chosen = id;
  drawPins();
  pins[id]?.setZIndexOffset(1000);
  // Centre la maison dans l'espace libre entre la liste (gauche) et la fiche (droite)
  if (fly && h.lat != null) map.flyTo(map.unproject(map.project([h.lat, h.lng], 13).add([25, 0]), 13), 13, { duration: .8 });
  on.renderHouseList();
  drawDetail(h);
};
on.closeHouse = () => {
  chosen = null;
  $('siteDetail').hidden = true;
  drawPins();
  on.renderHouseList();
  map.flyToBounds(everyHouse(), { ...FIT, duration: .8 });
};

function drawDetail(h) {
  const shift = (s) => {
    const who = s.individual ? `<i>${esc(s.individual)}</i>` : '';
    return s.is_open ? `<span class="sc open" style="display:inline-flex"><span>Open</span>${who}</span>`
      : `<span class="sc" style="display:inline-flex;--c:${colorFor(s.staff_name)}"><span>${esc(s.staff_name ?? '—')}</span>${who}</span>`;
  };
  const open = h.today.filter((s) => s.is_open).length;
  const slots = TYPES.map(([t, label, hours]) => {
    const list = h.today.filter((s) => s.shift_type === t);
    return list.length ? `<div class="sd-slot"><div class="sd-slot-l">${label}<small>${hours.replace(/:00 [AP]M/g, '').replace(' – ', '–')}</small></div><div class="sd-slot-c">${list.map(shift).join('')}</div></div>` : '';
  }).join('');
  const duty = (s) => `<div class="claim-who" style="margin-top:6px">${avEl(userName(s.user_id), 28)}<div><div style="font-weight:600;font-size:12px">${esc(userName(s.user_id))}</div><div class="who-sub">since ${time(cameAt(s))}</div></div></div>`;
  const way = encodeURIComponent(h.address || `${h.lat},${h.lng}`);
  $('siteDetail').innerHTML = `
    <div class="sd-hd">
      <div class="sd-icon">⌂</div>
      <div style="flex:1;min-width:0"><div class="sd-name">${esc(h.name)}</div><div class="who-sub">${esc(h.address)}</div></div>
      <button class="modal-close" data-click="closeHouse()" title="Close">✕</button>
    </div>
    <div style="margin:10px 0 2px">${h.onDuty.length ? chip(`● ${h.onDuty.length} on duty now`, 'var(--green)') : chip('Nobody clocked in', 'var(--text3)')}</div>
    <div class="sd-stats">
      <div><b>${h.individuals.length}</b><span>Individuals</span></div>
      <div><b>${h.today.length}</b><span>Shifts today</span></div>
      <div><b style="color:${open ? 'var(--orange)' : 'inherit'}">${open}</b><span>Open today</span></div>
    </div>
    <div class="sd-acts">
      ${h.address || h.lat != null ? `<a class="btn btn-ghost" href="https://www.google.com/maps/dir/?api=1&destination=${way}" target="_blank" rel="noopener">➜ Directions</a>` : ''}
      <button class="btn btn-primary" data-click="openHouseCalendar('${h.id}')">▦ Calendar</button>
    </div>
    ${h.onDuty.length ? `<div class="lbl">On duty now</div>${h.onDuty.map(duty).join('')}` : ''}
    <div class="lbl" style="margin-top:14px">Today's schedule</div>
    ${slots || '<div class="who-sub">No schedule for today — import the Excel file in Calendar.</div>'}
    ${h.individuals.length ? `<div class="lbl" style="margin-top:14px">Individuals</div><div class="chips">${h.individuals.map((r) => chip(r.full_name, 'var(--accent)')).join('')}</div>` : ''}`;
  $('siteDetail').hidden = false;
  $('siteDetail').scrollTop = 0;
}
