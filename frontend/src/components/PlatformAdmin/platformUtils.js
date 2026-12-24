export const STATUS_STYLE = {
  ACTIVE: { bg: '#dcfce7', color: '#166534', dot: '#16a34a' },
  GRACE: { bg: '#fef3c7', color: '#92400e', dot: '#d97706' },
  READ_ONLY: { bg: '#dbeafe', color: '#1e40af', dot: '#2563eb' },
  SUSPENDED: { bg: '#fee2e2', color: '#991b1b', dot: '#dc2626' },
};

export const STATUS_OPTS = ['ACTIVE', 'GRACE', 'READ_ONLY', 'SUSPENDED'].map((s) => ({
  value: s,
  label: s,
  dot: STATUS_STYLE[s].dot,
}));

export const DB_HEAVY_MODULES = new Set([
  'camera_proctoring',
  'code_history_snapshots',
  'student_avatars',
  'store_info_telemetry',
]);

export function fmtTime(iso) {
  if (!iso) return '—';
  return String(iso).slice(0, 19).replace('T', ' ');
}

export function fmtEpochIst(epochSeconds) {
  const num = Number(epochSeconds);
  if (!Number.isFinite(num) || num <= 0) return 'Not yet ticked';
  const d = new Date(num * 1000);
  try {
    return `${new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      year: 'numeric',
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: true,
    }).format(d)} IST`;
  } catch {
    return d.toISOString().slice(0, 19).replace('T', ' ') + ' UTC';
  }
}

export function fmtCleanCount(val) {
  const n = Number(val ?? 0);
  return Number.isFinite(n) ? String(Math.trunc(n)) : '0';
}

export function fmtUptime(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds || 0)));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rem = s % 60;
  if (d > 0) return `${d}d ${h}h ${m}m`;
  if (h > 0) return `${h}h ${m}m ${rem}s`;
  if (m > 0) return `${m}m ${rem}s`;
  return `${rem}s`;
}

export function tenantHeading(t) {
  if (!t) return 'College';
  const name = (t.display_name || '').trim();
  const slug = (t.slug || '').trim();
  if (!name || name.toLowerCase() === slug.toLowerCase()) {
    return slug === 'default' ? 'System Default' : (slug || 'College');
  }
  return name;
}

export function auditActionLabel(action, actorRole) {
  const a = String(action || '').toUpperCase();
  if (a === 'FACULTY_LOGIN' && String(actorRole || '').toUpperCase() === 'SUPER_ADMIN') {
    return 'Super Admin Login';
  }
  const map = {
    SUPER_ADMIN_LOGIN: 'Super Admin Login',
    PLATFORM_ADMIN_LOGOUT: 'Super Admin Logout',
    FACULTY_LOGIN: 'Faculty Login',
    FACULTY_LOGIN_FAILED: 'Faculty Login Failed',
    FACULTY_LOGOUT: 'Faculty Logout',
    SUPPORT_VIEW_READ: 'Support View Read',
    TENANT_CREATED: 'College Created',
    TENANT_STATUS_UPDATED: 'College Status Updated',
    TENANT_CONTRACT_UPDATED: 'Contract Updated',
    TENANT_PROFILE_UPDATED: 'Profile Updated',
    TENANT_UPDATED: 'College Updated',
    TENANT_ENTITLEMENTS_UPDATED: 'Modules Updated',
    TENANT_ADMIN_CREATED: 'College Admin Created',
    TENANT_ADMIN_UPDATED: 'College Admin Updated',
    PLATFORM_ADMIN_CREATED: 'Super Admin Created',
    PLATFORM_ADMIN_UPDATED: 'Super Admin Updated',
    PLATFORM_BRANDING_UPDATED: 'Platform Branding Updated',
    BRANDING_UPDATED: 'College Branding Updated',
    SUPPLIER_BANK_UPDATED: 'Bank Details Updated',
    INVOICE_DRAFT_CREATED: 'Invoice Draft Created',
    INVOICE_ISSUED: 'Invoice Issued',
    INVOICE_PAYMENT_RECORDED: 'Bank Transfer Recorded',
    INVOICE_MARKED_PAID: 'Invoice Marked Paid',
    INVOICE_VOIDED: 'Invoice Voided / CN',
    BILLING_CSV_EXPORTED: 'Billing CSV Exported',
  };
  return map[a] || a.replace(/_/g, ' ');
}

export function isBankConfigured(bank) {
  return Boolean(bank && bank.account_no && bank.ifsc);
}

export function formatShortBadge(shortName, slug, maxLen = 6) {
  const cleanSlug = String(slug || '').trim().toLowerCase();
  const cleanShort = String(shortName || '').trim().toUpperCase();
  if (cleanSlug === 'default' && (!cleanShort || cleanShort === 'EXAM')) {
    return 'SYS';
  }
  const raw = cleanShort || cleanSlug.toUpperCase() || 'EXAM';
  return raw ? raw.slice(0, maxLen) : 'EXAM';
}

export function badgeFontSize(text, boxSize = 40) {
  const len = String(text || '').length;
  if (len <= 2) return `${Math.round(boxSize * 0.36)}px`;
  if (len <= 3) return `${Math.round(boxSize * 0.3)}px`;
  if (len <= 4) return `${Math.round(boxSize * 0.25)}px`;
  return `${Math.round(boxSize * 0.2)}px`;
}

export function buildLoginPreviewStyle(themeColors = {}, mode = 'default', bgUrl = '', bgColor = '', sanitizeUrl) {
  const primary = themeColors?.primary || '#2563EB';
  const primaryDark = themeColors?.primary_dark || '#1E3A8A';
  const accent = themeColors?.accent || '#38BDF8';
  const sidebarBg = themeColors?.sidebar_bg || '#172554';
  const effMode = String(mode || 'default').toLowerCase();
  if (effMode === 'image' && bgUrl) {
    const safe = sanitizeUrl ? sanitizeUrl(bgUrl) : String(bgUrl).replace(/["\\()]/g, '');
    if (safe) {
      return {
        background: `linear-gradient(100deg, rgba(15,23,42,0.82) 0%, rgba(15,23,42,0.58) 54%, rgba(248,250,252,0.92) 72%, #ffffff 100%), url("${safe}") center/cover no-repeat`,
      };
    }
  }
  if (effMode === 'color' && bgColor) {
    return {
      background: `linear-gradient(96deg, ${bgColor} 0%, ${bgColor} 42%, color-mix(in srgb, ${bgColor} 40%, #ffffff) 56%, #f8fafc 72%, #ffffff 100%)`,
    };
  }
  return {
    background: [
      `radial-gradient(240px 210px at 14% 20%, color-mix(in srgb, ${accent} 30%, transparent) 0%, transparent 72%)`,
      `radial-gradient(260px 220px at 54% 50%, color-mix(in srgb, ${primary} 38%, transparent) 0%, color-mix(in srgb, ${accent} 18%, transparent) 48%, transparent 78%)`,
      `linear-gradient(96deg, ${sidebarBg} 0%, ${primaryDark} 24%, ${primary} 42%, color-mix(in srgb, ${primary} 48%, #ffffff) 54%, color-mix(in srgb, ${primary} 12%, #f8fafc) 63%, #f8fafc 74%, #ffffff 100%)`,
    ].join(', '),
  };
}
