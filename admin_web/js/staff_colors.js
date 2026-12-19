// web_admin/staff_colors.js
// Une couleur par employé, calculée à partir de son nom.
// Même calcul que lib/core/theme/staff_colors.dart : la couleur est identique
// dans l'app et dans le panel.

/** « Victor (TL) », « victor » et « Victor  » donnent la même clé. */
export function staffKey(name) {
  return String(name ?? '')
    .toLowerCase()
    .replace(/\(.*?\)/g, ' ')
    .replace(/\btl\b/g, ' ')
    .replace(/[^a-z]/g, '');
}

// FNV-1a 32 bits
function hash(key) {
  let h = 0x811c9dc5;
  for (let i = 0; i < key.length; i++) {
    h ^= key.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h;
}

const LIGHTNESS = [58, 66, 74];

/** Teinte tirée du nom, saturée et assez claire pour le fond violet foncé. */
export function staffColor(name) {
  const key = staffKey(name);
  if (!key) return 'hsl(220, 9%, 65%)';
  const h = hash(key);
  return `hsl(${h % 360}, 80%, ${LIGHTNESS[Math.floor(h / 360) % 3]}%)`;
}
