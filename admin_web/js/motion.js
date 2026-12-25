// Les animations du panel. Courtes, jamais bloquantes, et arrêtées si l'ordinateur demande moins de mouvement.
const calm = matchMedia('(prefers-reduced-motion: reduce)');
const OUT = 'cubic-bezier(.2,.8,.2,1)';
export const still = () => calm.matches || document.hidden;
const play = (el, frames, duration, options = {}) => el.animate(frames, { duration, easing: OUT, fill: 'backwards', ...options });
/** La fin d'une animation, même si elle est coupée (page changée, onglet caché). */
const ended = (animation) => Promise.race([animation.finished.catch(() => {}), new Promise((ok) => setTimeout(ok, 900))]);

/** Un nombre qui compte jusqu'à sa valeur. */
const counting = new WeakMap();
export function countTo(el, value, from = 0) {
  cancelAnimationFrame(counting.get(el));
  const show = (n) => (el.textContent = Math.round(n).toLocaleString('en-US'));
  if (still() || Math.round(from) === Math.round(value)) return show(value);
  const start = performance.now();
  const step = (now) => {
    const t = Math.min(1, Math.max(0, (now - start) / 700));
    show(from + (value - from) * (1 - (1 - t) ** 4));
    if (t < 1) counting.set(el, requestAnimationFrame(step));
  };
  show(from);
  counting.set(el, requestAnimationFrame(step));
}

/** Les barres poussent depuis le bas, l'une après l'autre. */
export function growBars(box) {
  if (still()) return;
  const cols = [...box.children];
  cols.forEach((col, i) => {
    const delay = i * Math.min(50, 350 / cols.length);
    for (const bar of col.querySelectorAll('.done')) play(bar, { scale: ['1 0', '1 1'] }, 550, { delay });
    for (const label of col.querySelectorAll('.b-plot span')) play(label, { opacity: [0, 1] }, 250, { delay: delay + 300 });
  });
}

/** Le fond du menu glisse jusqu'à la page choisie. */
const pill = document.querySelector('.nav-pill');
export function movePill() {
  const item = document.querySelector('.nav-item.active');
  if (!item?.offsetHeight) return;
  pill.style.height = `${item.offsetHeight}px`;
  pill.style.transform = `translateY(${item.offsetTop}px)`;
  // La première fois, il se pose sans glisser
  if (!pill.classList.contains('ready')) requestAnimationFrame(() => pill.classList.add('ready'));
}
new ResizeObserver(movePill).observe(document.querySelector('.nav'));

/** Une case du Dashboard passe du corail au blanc : la personne vient de pointer. */
export function lightUp(el) {
  if (still()) return;
  const coral = getComputedStyle(document.documentElement).getPropertyValue('--coral');
  play(el, [{ background: coral }, { background: coral, offset: 0.3 }, { scale: 1.3, offset: 0.6 }, {}], 900, { easing: 'linear' });
}

/** Une demande traitée se colore, part sur le côté, et les suivantes remontent. */
export async function leave(el, approved) {
  if (!el || still()) return;
  const tint = approved ? 'var(--lime)' : 'color-mix(in srgb,var(--rose) 16%,var(--card))';
  const next = [];
  for (let x = el.nextElementSibling; x; x = x.nextElementSibling) next.push(x);
  const up = el.nextElementSibling ? el.getBoundingClientRect().top - el.nextElementSibling.getBoundingClientRect().top : 0;
  el.style.background = tint;
  el.style.pointerEvents = 'none';
  const out = play(el, [{}, { transform: 'none', opacity: 1, offset: 0.4, easing: 'ease-in' }, { transform: `translateX(${approved ? 60 : -60}%)`, opacity: 0 }], 520, { easing: 'linear', fill: 'both' });
  for (const x of next) play(x, { transform: ['none', `translateY(${up}px)`] }, 240, { delay: 340, fill: 'both' });
  await ended(out);
}

/** Nouvelle demande : la cloche sonne. */
export function ringBell() {
  if (still()) return;
  play(document.querySelector('.bell'), [0, 18, -15, 11, -7, 3, 0].map((r) => ({ transform: `rotate(${r}deg)`, easing: 'ease-in-out' })), 900, { easing: 'linear' });
}
export function bump(el) {
  if (!still()) play(el, { scale: [1, 1.5, 1] }, 400);
}

/** Le nouveau thème s'ouvre en cercle depuis le bouton. */
export function circleFrom(el, change) {
  if (still() || !document.startViewTransition) return change();
  const b = el.getBoundingClientRect();
  const [x, y] = [b.left + b.width / 2, b.top + b.height / 2];
  const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.startViewTransition(change).ready.then(() => document.documentElement.animate(
    { clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
    { duration: 520, easing: 'cubic-bezier(.4,0,.2,1)', pseudoElement: '::view-transition-new(root)' },
  )).catch(() => {});
}

/** La tuile s'agrandit jusqu'à la fenêtre de détail (ou le chemin inverse). */
export async function expand(tile, panel, open = true) {
  if (!tile?.isConnected || still()) return;
  const place = (el) => {
    const { left, top, width, height } = el.getBoundingClientRect();
    const { backgroundColor, borderRadius } = getComputedStyle(el);
    return { left: `${left}px`, top: `${top}px`, width: `${width}px`, height: `${height}px`, backgroundColor, borderRadius };
  };
  const ghost = Object.assign(document.createElement('div'), { className: 'ghost' });
  const way = [place(tile), place(panel)];
  document.body.append(ghost);
  if (!open) way.reverse();
  else play(panel, { opacity: [0, 0, 1], offset: [0, 0.6, 1] }, 420, { easing: 'linear' });
  if (open) play(ghost, { opacity: [1, 1, 0], offset: [0, 0.6, 1] }, 480, { easing: 'linear', fill: 'both' });
  await ended(play(ghost, way, open ? 340 : 240, { fill: 'both' }));
  if (open) setTimeout(() => ghost.remove(), 140);
  else ghost.remove();
}

/** Des éléments montent et apparaissent l'un après l'autre. */
export function rise(els, gap = 45, distance = 14) {
  if (still()) return;
  [...els].forEach((el, i) => play(el, { opacity: [0, 1], transform: [`translateY(${distance}px)`, 'none'] }, 420, { delay: i * gap }));
}

/** Le contenu glisse depuis un côté (1 : depuis la droite, -1 : depuis la gauche). */
export function slideIn(el, way = 1) {
  if (!still()) play(el, { opacity: [0, 1], transform: [`translateX(${way * 28}px)`, 'none'] }, 300);
}
