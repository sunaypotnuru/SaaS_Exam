// Curated, high-contrast, distinct college brand palettes so every institution
// gets its own unique visual identity across login pages, sidebars, and portals.
export const COLLEGE_PALETTES = [
  {
    id: 'ocean-blue',
    name: 'Ocean Academic',
    primary: '#2563EB',
    primary_dark: '#1D4ED8',
    accent: '#38BDF8',
    sidebar_bg: '#0B1530',
  },
  {
    id: 'emerald-campus',
    name: 'Emerald Campus',
    primary: '#047857',
    primary_dark: '#065F46',
    accent: '#34D399',
    sidebar_bg: '#06281E',
  },
  {
    id: 'crimson-heritage',
    name: 'Crimson Heritage',
    primary: '#BE123C',
    primary_dark: '#9F1239',
    accent: '#FB7185',
    sidebar_bg: '#2A0B15',
  },
  {
    id: 'royal-plum',
    name: 'Royal Plum',
    primary: '#7C3AED',
    primary_dark: '#6D28D9',
    accent: '#A78BFA',
    sidebar_bg: '#1A1033',
  },
  {
    id: 'deep-teal',
    name: 'Deep Teal',
    primary: '#0F766E',
    primary_dark: '#115E59',
    accent: '#2DD4BF',
    sidebar_bg: '#072427',
  },
  {
    id: 'burnt-amber',
    name: 'Burnt Amber',
    primary: '#B45309',
    primary_dark: '#92400E',
    accent: '#FBBF24',
    sidebar_bg: '#271706',
  },
  {
    id: 'indigo-slate',
    name: 'Indigo Slate',
    primary: '#4F46E5',
    primary_dark: '#4338CA',
    accent: '#818CF8',
    sidebar_bg: '#111633',
  },
  {
    id: 'forest-sage',
    name: 'Forest Sage',
    primary: '#15803D',
    primary_dark: '#166534',
    accent: '#4ADE80',
    sidebar_bg: '#092413',
  },
  {
    id: 'ruby-slate',
    name: 'Ruby Slate',
    primary: '#DC2626',
    primary_dark: '#B91C1C',
    accent: '#F87171',
    sidebar_bg: '#250D0D',
  },
  {
    id: 'sapphire-bronze',
    name: 'Sapphire Cyan',
    primary: '#0369A1',
    primary_dark: '#075985',
    accent: '#22D3EE',
    sidebar_bg: '#081E2E',
  },
];

export const DEFAULT_THEME_COLORS = {
  primary: '#2563EB',
  primary_dark: '#1D4ED8',
  accent: '#38BDF8',
  sidebar_bg: '#0B1530',
};

export function normalizeHex(hex, fallback = '') {
  const s = String(hex || '').trim().toUpperCase();
  return /^#[0-9A-F]{6}$/.test(s) ? s : fallback;
}

export function getTenantColors(tenant) {
  const tc = tenant?.theme_colors && typeof tenant.theme_colors === 'object' ? tenant.theme_colors : {};
  return {
    primary: normalizeHex(tc.primary, DEFAULT_THEME_COLORS.primary),
    primary_dark: normalizeHex(tc.primary_dark, DEFAULT_THEME_COLORS.primary_dark),
    accent: normalizeHex(tc.accent, DEFAULT_THEME_COLORS.accent),
    sidebar_bg: normalizeHex(tc.sidebar_bg, DEFAULT_THEME_COLORS.sidebar_bg),
  };
}

export function findDuplicatePalette(colors, tenants = [], excludeTenantId = '') {
  const p = normalizeHex(colors?.primary);
  const a = normalizeHex(colors?.accent);
  if (!p) return null;
  return (
    tenants.find((t) => {
      if (!t || (excludeTenantId && t.id === excludeTenantId)) return false;
      const tc = getTenantColors(t);
      return tc.primary === p && (!a || tc.accent === a);
    }) || null
  );
}

export function pickUniquePalette(tenants = [], excludeTenantId = '') {
  const used = new Set(
    tenants
      .filter((t) => t && (!excludeTenantId || t.id !== excludeTenantId))
      .map((t) => getTenantColors(t).primary)
  );
  const free = COLLEGE_PALETTES.find((pal) => !used.has(pal.primary.toUpperCase()));
  if (free) {
    return {
      primary: free.primary,
      primary_dark: free.primary_dark,
      accent: free.accent,
      sidebar_bg: free.sidebar_bg,
    };
  }
  const idx = tenants.length % COLLEGE_PALETTES.length;
  const p = COLLEGE_PALETTES[idx];
  return {
    primary: p.primary,
    primary_dark: p.primary_dark,
    accent: p.accent,
    sidebar_bg: p.sidebar_bg,
  };
}

export function sanitizeCssUrl(raw) {
  const s = String(raw || '').trim();
  if (!s) return '';
  if (!s.startsWith('data:image/') && !s.startsWith('https://')) return '';
  return s.replace(/["\\()]/g, '');
}

export function getBaseDomain(adminSubdomain = 'admin') {
  if (typeof window === 'undefined') return '';
  const host = (window.location.hostname || '').toLowerCase();
  const pfx = `${String(adminSubdomain || 'admin').toLowerCase()}.`;
  if (host.startsWith(pfx)) return host.slice(pfx.length);
  return host;
}

export function buildTenantUrl(slug, path = '', adminSubdomain = 'admin') {
  if (typeof window === 'undefined' || !slug || slug === 'default') return '';
  const base = getBaseDomain(adminSubdomain);
  if (!base) return '';
  const proto = window.location.protocol || 'http:';
  const port = window.location.port || '';
  const cleanPort = !port || port === '80' || port === '443' ? '' : `:${port}`;
  return `${proto}//${slug}.${base}${cleanPort}${path}`;
}

export function readFileAsDataUrl(file, maxBytes = 2_000_000, maxEncodedChars = 0) {
  return new Promise((resolve, reject) => {
    if (!file) return reject(new Error('No file selected'));
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
      return reject(new Error('Only PNG, JPEG, and WebP images are permitted (SVG is blocked).'));
    }
    if (file.size > maxBytes) {
      return reject(new Error(`Image must be under ${(maxBytes / 1_000_000).toFixed(1)} MB.`));
    }
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result || '');
      if (maxEncodedChars > 0 && res.length > maxEncodedChars) {
        return reject(new Error(`Encoded image exceeds maximum allowed size (${(maxEncodedChars / 1_000_000).toFixed(1)} MB).`));
      }
      return resolve(res);
    };
    reader.onerror = () => reject(new Error('Failed to read image file.'));
    reader.readAsDataURL(file);
  });
}

export function generateStrongPassword(length = 14) {
  const upper = 'ABCDEFGHJKLMNPQRSTUVWXYZ';
  const lower = 'abcdefghijkmnopqrstuvwxyz';
  const digits = '23456789';
  const symbols = '!@#$%*?-_';
  const all = upper + lower + digits + symbols;
  const pick = (set) => {
    const arr = new Uint32Array(1);
    crypto.getRandomValues(arr);
    return set[arr[0] % set.length];
  };
  const chars = [pick(upper), pick(lower), pick(digits), pick(symbols)];
  while (chars.length < length) chars.push(pick(all));
  for (let i = chars.length - 1; i > 0; i -= 1) {
    const arr = new Uint32Array(1);
    crypto.getRandomValues(arr);
    const j = arr[0] % (i + 1);
    [chars[i], chars[j]] = [chars[j], chars[i]];
  }
  return chars.join('');
}

const GSTIN_CHARS = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ';
export function isValidGstinChecksum(raw, validStateCodes = null) {
  const g = String(raw || '').trim().toUpperCase();
  if (!g) return { empty: true, valid: true };
  if (!/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$/.test(g)) {
    return { empty: false, valid: false, reason: 'Expected 15-character GSTIN format (e.g. 27ABCDE1234F1Z5).' };
  }
  if (Array.isArray(validStateCodes) && validStateCodes.length && !validStateCodes.includes(g.slice(0, 2))) {
    return { empty: false, valid: false, reason: `Invalid GST state code prefix '${g.slice(0, 2)}'.` };
  }
  let sum = 0;
  for (let i = 0; i < 14; i += 1) {
    const val = GSTIN_CHARS.indexOf(g[i]);
    if (val < 0) return { empty: false, valid: false, reason: 'Invalid character in GSTIN.' };
    const prod = val * (i % 2 === 0 ? 1 : 2);
    sum += Math.floor(prod / 36) + (prod % 36);
  }
  const check = GSTIN_CHARS[(36 - (sum % 36)) % 36];
  if (g[14] !== check) {
    return { empty: false, valid: false, reason: `Check digit mismatch (expected '${check}').` };
  }
  return { empty: false, valid: true };
}

export function suggestSlugFromName(name) {
  return String(name || '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 32);
}

export function suggestShortName(name) {
  const words = String(name || '')
    .trim()
    .split(/\s+/)
    .filter((w) => w && !['of', 'and', 'the', 'for', 'in'].includes(w.toLowerCase()));
  if (words.length >= 2) {
    return words.map((w) => w[0]).join('').toUpperCase().slice(0, 8);
  }
  return String(name || '').replace(/[^A-Za-z0-9]/g, '').toUpperCase().slice(0, 8);
}

export function slugIsValid(slug, reservedList = null) {
  const s = String(slug || '').trim().toLowerCase();
  const reserved = new Set(Array.isArray(reservedList) && reservedList.length ? reservedList : ['admin', 'www', 'api', 'static', 'mail', 'status', 'docs', 'default']);
  if (!s || reserved.has(s)) return false;
  return /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(s);
}
