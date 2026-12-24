const BACKOFF_STEPS_MS = [1500, 3000, 6000, 12000, 30000];
const RESERVED_SEG_RE = /^(con|prn|aux|nul|com[0-9]|lpt[0-9]|conin\$|conout\$)(\..*)?$/i;

export function getBackoffDelayMs(attempt = 0) {
  const idx = Math.max(0, Math.min(BACKOFF_STEPS_MS.length - 1, Math.floor(attempt)));
  return BACKOFF_STEPS_MS[idx];
}

export function buildScopedDraftKey(scope, slotId, roll, host = '') {
  const cleanHost = String(host || (typeof window !== 'undefined' ? window.location.host : 'local')).toLowerCase().replace(/[^a-z0-9.:-]/g, '_');
  const cleanScope = String(scope || 'ide').toLowerCase().replace(/[^a-z0-9_-]/g, '_');
  const cleanSlot = String(slotId || 'default').replace(/[^a-zA-Z0-9_-]/g, '_');
  const cleanRoll = String(roll || 'anon').toUpperCase().replace(/[^a-zA-Z0-9_.-]/g, '_');
  return `ep_draft_v2:${cleanHost}:${cleanScope}:${cleanSlot}:${cleanRoll}`;
}

export function writeScopedDraft(storage, key, data, nowMs = Date.now()) {
  if (!storage || !key) return false;
  try {
    storage.setItem(key, JSON.stringify({ v: 2, saved_at: nowMs, data }));
    return true;
  } catch {
    return false;
  }
}

export function readScopedDraft(storage, key) {
  if (!storage || !key) return null;
  try {
    const raw = storage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed && parsed.v === 2 && typeof parsed.data === 'object' && parsed.data !== null) {
      return { saved_at: Number(parsed.saved_at || 0), data: parsed.data };
    }
    if (parsed && typeof parsed === 'object') {
      return { saved_at: 0, data: parsed };
    }
    return null;
  } catch {
    return null;
  }
}

export function removeScopedDraft(storage, key) {
  if (!storage || !key) return;
  try {
    storage.removeItem(key);
  } catch {
    return;
  }
}

export function clearAllScopedDrafts(storage) {
  if (!storage) return;
  try {
    const toDrop = [];
    for (let i = 0; i < storage.length; i += 1) {
      const k = storage.key(i);
      if (k && (k.startsWith('ep_draft_v2:') || k.startsWith('uai_draft_') || k.startsWith('uai_mcq_'))) {
        toDrop.push(k);
      }
    }
    toDrop.forEach((k) => storage.removeItem(k));
  } catch {
    return;
  }
}

export function createFifoRunner() {
  let chain = Promise.resolve();
  return function enqueue(task) {
    const run = chain.then(() => task(), () => task());
    chain = run.then(() => undefined, () => undefined);
    return run;
  };
}

export function createSeqGuard() {
  const seqs = new Map();
  return {
    next(key) {
      const v = (seqs.get(key) || 0) + 1;
      seqs.set(key, v);
      return v;
    },
    isLatest(key, seq) {
      return seqs.get(key) === seq;
    },
    clear(key) {
      seqs.delete(key);
    },
    reset() {
      seqs.clear();
    },
  };
}

export function validateWorkspacePath(name, opts = {}) {
  const {
    maxLength = 255,
    allowedExts = null,
    allowedLanguages = [],
    detectLang = null,
    existingFiles = [],
    existingFolders = [],
    ignoreFrom = null,
  } = opts;
  const n = String(name || '').trim().replace(/\\/g, '/');
  if (!n || n.length > maxLength || n.startsWith('/') || n.includes('..')) {
    return 'Invalid file name.';
  }
  const parts = n.split('/');
  if (parts.some((s) => !s || s.startsWith('.'))) {
    return 'Invalid file name.';
  }
  if (!/^[\w\-./ ]+$/.test(n)) {
    return 'Use letters, digits, - _ . / only.';
  }
  if (parts.length > 6) {
    return 'Folder nesting depth cannot exceed 6 levels.';
  }
  if (parts.some((seg) => seg.endsWith('.') || seg.endsWith(' '))) {
    return 'File or folder names cannot end with a dot or space.';
  }
  if (parts.some((seg) => RESERVED_SEG_RE.test(seg.trim()))) {
    return 'Reserved system file or folder name is not allowed.';
  }
  const base = parts[parts.length - 1] || '';
  const dotIdx = base.lastIndexOf('.');
  const upperBase = base.toUpperCase();
  const hasExt = dotIdx > 0 && dotIdx < base.length - 1;
  if (!hasExt && upperBase !== 'MAKEFILE' && upperBase !== 'README') {
    return 'Add a file extension (e.g. .py, .cpp, .sql, .html).';
  }
  const fext = hasExt ? base.slice(dotIdx + 1).toLowerCase() : '';
  if (fext === 'pdf') {
    return 'PDF files cannot be created as writable code files.';
  }
  if (fext && allowedExts && !allowedExts.has(fext)) {
    return `File type .${fext} is not permitted in this examination.`;
  }
  if (detectLang && allowedLanguages.length) {
    const lang = detectLang(n, fext);
    if (lang && !allowedLanguages.includes(lang)) {
      return `${lang} is not permitted in this exam.`;
    }
  }
  const nLow = n.toLowerCase();
  if (
    existingFiles.some((fp) => fp !== ignoreFrom && fp.toLowerCase() === nLow) ||
    existingFolders.some((fp) => fp.toLowerCase() === nLow)
  ) {
    return 'A file or folder with that name already exists.';
  }
  let prefix = '';
  for (let i = 0; i < parts.length - 1; i += 1) {
    prefix = prefix ? `${prefix}/${parts[i]}` : parts[i];
    const pLow = prefix.toLowerCase();
    if (existingFiles.some((fp) => fp !== ignoreFrom && fp.toLowerCase() === pLow)) {
      return `Parent path "${prefix}" collides with an existing file.`;
    }
  }
  return null;
}

export function formatSaveTime(dateObj) {
  if (!dateObj) return '';
  try {
    return dateObj.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  } catch {
    return '';
  }
}
