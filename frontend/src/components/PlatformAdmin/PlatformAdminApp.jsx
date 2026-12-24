import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Building2,
  Calendar,
  CheckCircle2,
  CreditCard,
  Download,
  ExternalLink,
  Eye,
  EyeOff,
  LayoutDashboard,
  LayoutGrid,
  List,
  Lock,
  LogOut,
  Mail,
  Menu,
  Palette,
  Plus,
  RefreshCw,
  RotateCcw,
  ScrollText,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  Upload,
  Users,
} from 'lucide-react';
import { facultyApi, platformApi, tokens } from '../../services/api';
import { Empty, Modal } from '../Faculty/common';
import CustomSelect from '../Common/CustomSelect';
import TurnstileWidget from '../Common/TurnstileWidget';
import { useBranding } from '../../hooks/useBranding';
import AddCollegeWizard from './AddCollegeWizard';
import TenantOnboardingEditor from './TenantOnboardingEditor';
import {
  COLLEGE_PALETTES,
  buildTenantUrl,
  findDuplicatePalette,
  getBaseDomain,
  getTenantColors,
  pickUniquePalette,
  readFileAsDataUrl,
  sanitizeCssUrl,
} from './themePalettes';
import '../../styles/faculty.css';
import '../../styles/platform.css';

const STATUS_STYLE = {
  ACTIVE: { bg: '#dcfce7', color: '#166534', dot: '#16a34a' },
  GRACE: { bg: '#fef3c7', color: '#92400e', dot: '#d97706' },
  READ_ONLY: { bg: '#dbeafe', color: '#1e40af', dot: '#2563eb' },
  SUSPENDED: { bg: '#fee2e2', color: '#991b1b', dot: '#dc2626' },
};

const STATUS_OPTS = ['ACTIVE', 'GRACE', 'READ_ONLY', 'SUSPENDED'].map((s) => ({
  value: s,
  label: s,
  dot: STATUS_STYLE[s].dot,
}));

const NAV_MAIN = [
  ['overview', LayoutDashboard, 'Overview'],
  ['tenants', Building2, 'Colleges'],
  ['branding', Palette, 'Branding & Themes'],
  ['billing', CreditCard, 'Billing & Invoices'],
  ['support', Eye, 'Support View (RO)'],
];

const NAV_OPS = [
  ['audit', ScrollText, 'Audit Log'],
  ['health', Activity, 'Health & Admins'],
];

function fmtTime(iso) {
  if (!iso) return '—';
  return String(iso).slice(0, 19).replace('T', ' ');
}

function PlatformLogin({ onLogin, notice = '' }) {
  const { branding } = useBranding() || {};
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [turnstileToken, setTurnstileToken] = useState('');
  const [turnstileReset, setTurnstileReset] = useState(0);

  const submit = async (e) => {
    e.preventDefault();
    setErr('');
    setBusy(true);
    try {
      const res = await facultyApi.login(email, password, turnstileToken);
      if (res?.faculty?.role !== 'SUPER_ADMIN' || res?.faculty?.tenant_id) {
        throw new Error('Platform console requires a Super Admin account.');
      }
      tokens.setFaculty(res.token);
      onLogin(res.faculty);
    } catch (ex) {
      setErr(ex.message || 'Sign in failed.');
      setTurnstileReset((n) => n + 1);
    } finally {
      setBusy(false);
    }
  };

  const baseDomain = getBaseDomain();

  return (
    <div className="f-login">
      <div className="f-login-art">
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div className="ep-sa-brand-icon" style={{ width: 52, height: 52, borderRadius: 14 }}>
            <ShieldCheck size={28} />
          </div>
          <div>
            <div style={{ fontSize: '1.35rem', fontWeight: 900, letterSpacing: '-0.02em', color: '#fff' }}>
              ExamProctor
              <span className="ep-sa-badge">Super Admin</span>
            </div>
            <div style={{ fontSize: '.8rem', color: '#dbeafe' }}>Multi-Tenant SaaS Control Plane</div>
          </div>
        </div>
        <h1>ExamProctor Platform Console</h1>
        <p>
          Onboard colleges with unique subdomains, custom logos, login backgrounds, and per-college themes. Manage module licenses, billing, GST invoices, and audited Support View from one command center.
        </p>
        <ul>
          <li>Subdomain-isolated colleges ({baseDomain ? `*.${baseDomain}` : 'wildcard DNS'})</li>
          <li>Unique branding, logos, login images &amp; color palettes per college</li>
          <li>Admin Gmail accounts strictly locked to their own college subdomain</li>
          <li>Per-tenant module entitlements, immutable billing ledger &amp; append-only audit log</li>
        </ul>
      </div>
      <form className="f-login-card" onSubmit={submit}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 4 }}>
          <h2 style={{ margin: 0 }}>Sign in</h2>
          <span className="ep-sa-pill-badge">Platform HQ</span>
        </div>
        <p className="f-muted">ExamProctor — Super Admin &amp; Founder Portal</p>
        {(err || notice) && <div className="f-alert"><AlertCircle size={16} /> <span>{err || notice}</span></div>}
        <label className="f-field">
          <span>Super Admin Email</span>
          <div className="f-input-icon">
            <Mail size={15} />
            <input type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} placeholder="founder@examproctor.org" />
          </div>
        </label>
        <label className="f-field">
          <span>Password</span>
          <div className="f-input-icon">
            <Lock size={15} />
            <input type={showPw ? 'text' : 'password'} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••••••" />
            <button type="button" onClick={() => setShowPw((v) => !v)} className="f-pw-toggle" aria-label={showPw ? 'Hide password' : 'Show password'}>
              {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
            </button>
          </div>
        </label>
        <TurnstileWidget
          enabled={Boolean(branding?.turnstile_enabled)}
          siteKey={branding?.turnstile_site_key || ''}
          resetKey={turnstileReset}
          onToken={setTurnstileToken}
        />
        <button type="submit" disabled={busy} className="f-btn f-btn-primary f-btn-block">
          {busy ? 'Signing in…' : <>Sign in to ExamProctor <ArrowRight size={16} /></>}
        </button>
        <p className="f-muted" style={{ fontSize: '.75rem', marginTop: 14 }}>
          Restricted to authorized Super Admin accounts. Every change and Support View access is logged immutably.
        </p>
      </form>
    </div>
  );
}

export default function PlatformAdminApp() {
  const [user, setUser] = useState(null);
  const [authNotice, setAuthNotice] = useState('');
  const [booting, setBooting] = useState(() => Boolean(tokens.faculty()));
  const [page, setPage] = useState('overview');
  const [mobileOpen, setMobileOpen] = useState(false);

  const [tenants, setTenants] = useState([]);
  const [selectedTid, setSelectedTid] = useState('');
  const [entCatalog, setEntCatalog] = useState([]);
  const [entPresets, setEntPresets] = useState({});
  const [toast, setToast] = useState({ type: '', text: '' });

  // Modals
  const [showWizard, setShowWizard] = useState(false);
  const [manageModal, setManageModal] = useState(null); // { tenant, tab }

  // Colleges filters & view mode
  const [collegeQ, setCollegeQ] = useState('');
  const [collegeStatus, setCollegeStatus] = useState('ALL');
  const [collegePlan, setCollegePlan] = useState('ALL');
  const [collegeView, setCollegeView] = useState('table'); // 'table' | 'cards'

  // Branding editor state
  const [brand, setBrand] = useState({
    display_name: '',
    portal_title: 'Online Examination System',
    short_name: 'EXAM',
    logo_url: '',
    favicon_url: '',
    theme_colors: { primary: '#2563EB', primary_dark: '#1D4ED8', accent: '#38BDF8', sidebar_bg: '#0B1530' },
    login_bg_mode: 'default',
    login_bg_url: '',
    login_bg_color: '#0B1530',
  });
  const [brandSaving, setBrandSaving] = useState(false);
  const [brandLoadedTid, setBrandLoadedTid] = useState('');
  const [brandError, setBrandError] = useState('');
  const [platConfig, setPlatConfig] = useState(null);
  const [allowedSacCodes, setAllowedSacCodes] = useState(['998315', '998314']);
  const [bankLoadError, setBankLoadError] = useState('');
  const [billingError, setBillingError] = useState('');
  const [invoicesError, setInvoicesError] = useState('');
  const [svError, setSvError] = useState('');

  // Billing / Invoices
  const [billing, setBilling] = useState(null);
  const [invoices, setInvoices] = useState([]);
  const [invAction, setInvAction] = useState({ id: '', mode: '', value: '', credit_note_ref: '', payment_mode: 'NEFT', payment_date: '', amount_inr: '', tds_inr: '', tds_section_note: '' });
  const [invBusy, setInvBusy] = useState(false);
  const [invSac, setInvSac] = useState('998315');
  const [invReverseCharge, setInvReverseCharge] = useState(false);
  const [bankForm, setBankForm] = useState({ account_name: '', bank_name: '', account_no: '', ifsc: '', branch: '', upi: '', authorized_signatory: 'Authorized Signatory', sac_code: '998315' });
  const [bankSaving, setBankSaving] = useState(false);

  // Support View
  const [svData, setSvData] = useState({ dashboard: null, students: [], slots: [], billing: null, audit: [] });
  const [svLoadedTid, setSvLoadedTid] = useState('');
  const svLoading = page === 'support' && !!selectedTid && svLoadedTid !== selectedTid;

  // Audit Log page
  const [auditRows, setAuditRows] = useState([]);
  const [auditLoading, setAuditLoading] = useState(false);
  const [renderNow] = useState(() => Date.now());
  const [auditQ, setAuditQ] = useState('');
  const [auditTenant, setAuditTenant] = useState('ALL');
  const [auditRole, setAuditRole] = useState('ALL');
  const [auditCat, setAuditCat] = useState('ALL');
  const [auditFrom, setAuditFrom] = useState('');
  const [auditTo, setAuditTo] = useState('');
  const [selectedAudit, setSelectedAudit] = useState(null);

  // Health & Platform Admins
  const [metrics, setMetrics] = useState(null);
  const [health, setHealth] = useState(null);
  const [platAdmins, setPlatAdmins] = useState([]);
  const [newPlatAdmin, setNewPlatAdmin] = useState({ email: '', full_name: '', password: '' });

  useEffect(() => {
    document.title = 'ExamProctor — Super Admin Console';
  }, []);

  useEffect(() => {
    const onUnauth = (ev) => {
      tokens.setFaculty(null);
      setUser(null);
      setAuthNotice(ev?.detail ? String(ev.detail) : 'Session expired due to inactivity. Please sign in again.');
    };
    window.addEventListener('uai:faculty-unauthorized', onUnauth);
    return () => window.removeEventListener('uai:faculty-unauthorized', onUnauth);
  }, []);

  const flash = useCallback((text, type = 'ok') => {
    setToast({ type, text });
    setTimeout(() => setToast((cur) => (cur.text === text ? { type: '', text: '' } : cur)), 4200);
  }, []);

  const loadTenants = useCallback(async () => {
    const res = await platformApi.tenants();
    const list = res?.tenants || [];
    setTenants(list);
    setSelectedTid((prev) => (prev && list.some((t) => t.id === prev) ? prev : (list[0]?.id || '')));
    return list;
  }, []);

  useEffect(() => {
    if (!tokens.faculty()) return undefined;
    let cancelled = false;
    facultyApi.me()
      .then((u) => {
        if (cancelled) return;
        if (u?.role === 'SUPER_ADMIN' && !u?.tenant_id) setUser(u);
        else tokens.setFaculty(null);
      })
      .catch(() => { if (!cancelled) tokens.setFaculty(null); })
      .finally(() => { if (!cancelled) setBooting(false); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!user) return undefined;
    let cancelled = false;
    Promise.all([
      platformApi.tenants(),
      platformApi.entitlementCatalog(),
      platformApi.billingSummary().catch((e) => { setBillingError(e?.message || 'Failed to load billing summary.'); return null; }),
      platformApi.config().catch(() => null),
    ])
      .then(([res, cat, bil, cfg]) => {
        if (cancelled) return;
        const list = res?.tenants || [];
        setTenants(list);
        setSelectedTid((prev) => prev || (list[0]?.id || ''));
        setEntCatalog(cat?.modules || []);
        setEntPresets(cat?.presets || {});
        if (bil) { setBilling(bil); setBillingError(''); }
        if (cfg) {
          setPlatConfig(cfg);
          if (Array.isArray(cfg.allowed_sac_codes) && cfg.allowed_sac_codes.length) {
            setAllowedSacCodes(cfg.allowed_sac_codes);
          }
        }
      })
      .catch((e) => { if (!cancelled) flash(e.message || 'Failed to load platform data.', 'err'); });
    return () => { cancelled = true; };
  }, [user, flash]);

  const loadAudit = useCallback(async () => {
    setAuditLoading(true);
    try {
      const r = await platformApi.audit(800, auditTenant !== 'ALL' ? auditTenant : '');
      setAuditRows(r?.audit || []);
    } catch (e) {
      flash(e.message, 'err');
    } finally {
      setAuditLoading(false);
    }
  }, [auditTenant, flash]);

  useEffect(() => {
    if (!user) return undefined;
    let cancelled = false;
    if (page === 'branding' && selectedTid) {
      setBrandLoadedTid('');
      setBrandError('');
      platformApi.getBranding(selectedTid).then((b) => {
        if (cancelled) return;
        const tc = b.theme_colors && Object.keys(b.theme_colors).length ? b.theme_colors : {};
        setBrand({
          display_name: b.display_name || '',
          portal_title: b.portal_title || 'Online Examination System',
          short_name: b.short_name || 'EXAM',
          logo_url: b.logo_url || '',
          favicon_url: b.favicon_url || '',
          theme_colors: {
            primary: tc.primary || '#2563EB',
            primary_dark: tc.primary_dark || '#1D4ED8',
            accent: tc.accent || '#38BDF8',
            sidebar_bg: tc.sidebar_bg || '#0B1530',
          },
          login_bg_mode: b.login_bg_mode || 'default',
          login_bg_url: b.login_bg_url || '',
          login_bg_color: b.login_bg_color || tc.sidebar_bg || '#0B1530',
        });
        setBrandLoadedTid(selectedTid);
      }).catch((e) => {
        if (!cancelled) {
          setBrandError(e?.message || 'Failed to load college branding.');
          flash(e.message, 'err');
        }
      });
    } else if (page === 'billing') {
      setBillingError('');
      setBankLoadError('');
      setInvoicesError('');
      platformApi.billingSummary()
        .then((r) => { if (!cancelled) { setBilling(r); setBillingError(''); } })
        .catch((e) => { if (!cancelled) { setBillingError(e?.message || 'Failed to load billing summary.'); flash(e.message, 'err'); } });
      platformApi.getBankDetails()
        .then((r) => {
          if (cancelled) return;
          if (Array.isArray(r?.allowed_sac_codes) && r.allowed_sac_codes.length) {
            setAllowedSacCodes(r.allowed_sac_codes);
          }
          if (r?.bank_details) {
            setBankForm((prev) => ({ ...prev, ...r.bank_details }));
            if (r.bank_details.sac_code) setInvSac(r.bank_details.sac_code);
          }
          setBankLoadError('');
        })
        .catch((e) => { if (!cancelled) setBankLoadError(e?.message || 'Failed to load bank details; saving is disabled.'); });
      if (selectedTid) {
        platformApi.listInvoices(selectedTid)
          .then((r) => { if (!cancelled) { setInvoices(r?.invoices || []); setInvoicesError(''); } })
          .catch((e) => { if (!cancelled) { setInvoices([]); setInvoicesError(e?.message || 'Failed to load invoices.'); } });
      }
    } else if (page === 'health') {
      platformApi.metrics().then((r) => { if (!cancelled) setMetrics(r); }).catch((e) => { if (!cancelled) { setMetrics(null); flash(e.message, 'err'); } });
      Promise.all([platformApi.health(), platformApi.listPlatformAdmins()])
        .then(([h, pa]) => { if (!cancelled) { setHealth(h); setPlatAdmins(pa?.admins || []); } })
        .catch((e) => { if (!cancelled) flash(e.message, 'err'); });
    } else if (page === 'audit') {
      platformApi.audit(800, auditTenant !== 'ALL' ? auditTenant : '')
        .then((r) => { if (!cancelled) setAuditRows(r?.audit || []); })
        .catch((e) => { if (!cancelled) flash(e.message, 'err'); });
    } else if (page === 'support' && selectedTid) {
      setSvLoadedTid('');
      setSvError('');
      setSvData({ dashboard: null, students: [], slots: [], billing: null, audit: [] });
      Promise.all([
        platformApi.supportGet(selectedTid, '/faculty/dashboard'),
        platformApi.supportGet(selectedTid, '/faculty/students'),
        platformApi.supportGet(selectedTid, '/faculty/slots'),
        platformApi.tenantBilling(selectedTid),
        platformApi.audit(80, selectedTid),
      ])
        .then(([d, st, sl, bil, aud]) => {
          if (!cancelled) {
            setSvData({ dashboard: d, students: st?.students || [], slots: sl?.slots || [], billing: bil, audit: aud?.audit || [] });
            setSvLoadedTid(selectedTid);
          }
        })
        .catch((e) => {
          if (!cancelled) {
            setSvError(e?.message || 'Failed to load college support snapshot.');
            flash(e.message, 'err');
          }
        });
    }
    return () => { cancelled = true; };
  }, [user, page, selectedTid, auditTenant, flash]);

  const activeTenant = useMemo(() => tenants.find((t) => t.id === selectedTid) || null, [tenants, selectedTid]);
  const totalModules = entCatalog.length || platConfig?.entitlement_count || 0;

  const tenantSelectOptions = useMemo(
    () =>
      tenants.map((t) => {
        const c = getTenantColors(t);
        return {
          value: t.id,
          label: t.display_name || t.slug,
          sub: t.slug,
          swatch: c.primary,
          badge: t.is_sandbox ? 'SANDBOX' : (t.effective_status || t.status),
        };
      }),
    [tenants]
  );

  const filteredTenants = useMemo(() => {
    const q = collegeQ.trim().toLowerCase();
    return tenants.filter((t) => {
      const eff = t.effective_status || t.status;
      if (collegeStatus !== 'ALL' && eff !== collegeStatus) return false;
      if (collegePlan !== 'ALL' && (t.plan_type || 'PAYG') !== collegePlan) return false;
      if (q && !`${t.display_name} ${t.slug} ${t.short_name} ${t.city} ${t.state} ${t.primary_contact_email}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [tenants, collegeQ, collegeStatus, collegePlan]);

  // Detect duplicate primary+accent theme combinations across colleges
  const dupPairs = useMemo(() => {
    const map = new Map();
    tenants.forEach((t) => {
      const c = getTenantColors(t);
      const key = `${c.primary}|${c.accent}`;
      const arr = map.get(key) || [];
      arr.push(t);
      map.set(key, arr);
    });
    return Array.from(map.values()).filter((arr) => arr.length > 1);
  }, [tenants]);

  const filteredAudit = useMemo(() => {
    const q = auditQ.trim().toLowerCase();
    return auditRows.filter((a) => {
      if (auditRole !== 'ALL' && String(a.actor_role || '') !== auditRole) return false;
      if (auditCat === 'SUPPORT' && !a.support_view_tenant_id) return false;
      if (auditCat === 'TENANT_MGMT' && !/TENANT_|BRANDING_|INVOICE_|ADMIN_/.test(String(a.action || ''))) return false;
      if (auditCat === 'AUTH' && !/LOGIN|LOGOUT|PASSWORD/.test(String(a.action || ''))) return false;
      if (auditFrom) {
        if (new Date(a.created_at).getTime() < new Date(`${auditFrom}T00:00:00`).getTime()) return false;
      }
      if (auditTo) {
        if (new Date(a.created_at).getTime() > new Date(`${auditTo}T23:59:59.999`).getTime()) return false;
      }
      if (q && !`${a.actor} ${a.actor_role} ${a.action} ${a.target} ${a.tenant_id} ${a.support_view_tenant_id} ${a.ip}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [auditRows, auditQ, auditRole, auditCat, auditFrom, auditTo]);

  const dupBrandTenant = useMemo(
    () => findDuplicatePalette(brand.theme_colors, tenants, selectedTid),
    [brand.theme_colors, tenants, selectedTid]
  );

  if (booting) {
    return <div className="f-center"><div className="spinner" /></div>;
  }
  if (!user) {
    return <PlatformLogin notice={authNotice} onLogin={(u) => { setAuthNotice(''); setUser(u); }} />;
  }

  const navGo = (k) => { setPage(k); setMobileOpen(false); };
  const activeCount = tenants.filter((t) => (t.effective_status || t.status) === 'ACTIVE').length;
  const sandboxCount = tenants.filter((t) => t.is_sandbox).length;
  const expiringTenants = tenants.filter((t) => t.contract_expired || (t.contract_end_date && (new Date(t.contract_end_date).getTime() - renderNow) < 30 * 86400_000));
  const fullName = user.full_name || user.email || 'Super Admin';
  const initials = fullName.replace(/^(prof|dr|mr|ms|mrs)\.?\s+/i, '').split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase() || 'SA';
  const activeTenantUrl = activeTenant ? buildTenantUrl(activeTenant.slug) : '';
  const pageTitle = [...NAV_MAIN, ...NAV_OPS].find(([k]) => k === page)?.[2] || 'Overview';

  const handleStatusChange = async (tid, status) => {
    try {
      await platformApi.updateTenant(tid, { status });
      await loadTenants();
      flash(`College status updated to ${status}.`);
    } catch (ex) {
      flash(ex.message, 'err');
    }
  };

  const handleSaveBranding = async (e) => {
    e.preventDefault();
    if (!selectedTid || brandLoadedTid !== selectedTid) {
      flash('Branding is still loading or failed to load; please retry before saving.', 'err');
      return;
    }
    setBrandSaving(true);
    try {
      const saved = await platformApi.updateBranding(selectedTid, brand);
      setBrand((prev) => ({ ...prev, ...saved }));
      await loadTenants();
      flash(saved?.staged_notice ? `Saved! ${saved.staged_notice}` : 'College theme, logo & login background saved.');
    } catch (ex) {
      flash(ex.message, 'err');
    } finally {
      setBrandSaving(false);
    }
  };

  const handleUpload = async (field, file, maxBytes) => {
    const maxChars = field === 'favicon_url'
      ? (platConfig?.max_favicon_chars || 500_000)
      : field === 'logo_url'
        ? (platConfig?.max_logo_chars || 2_500_000)
        : (platConfig?.max_login_bg_chars || 4_000_000);
    try {
      const url = await readFileAsDataUrl(file, maxBytes, maxChars);
      setBrand((prev) => ({ ...prev, [field]: url, ...(field === 'login_bg_url' ? { login_bg_mode: 'image' } : {}) }));
    } catch (ex) {
      flash(ex.message, 'err');
    }
  };

  const exportAuditCsv = () => {
    if (!filteredAudit.length) { flash('No audit rows to export.', 'err'); return; }
    const esc = (v) => {
      let s = String(v ?? '');
      if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
      return `"${s.replace(/"/g, '""')}"`;
    };
    const lines = ['Time,Actor,Role,Action,Tenant,SupportViewTenant,Target,IP,Details'];
    filteredAudit.forEach((a) => {
      lines.push([
        esc(a.created_at), esc(a.actor), esc(a.actor_role), esc(a.action),
        esc(a.tenant_id || 'platform'), esc(a.support_view_tenant_id || ''),
        esc(a.target || ''), esc(a.ip || ''), esc(a.details ? JSON.stringify(a.details) : ''),
      ].join(','));
    });
    const blob = new Blob([lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `platform_audit_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    flash('Audit log exported to CSV.');
  };

  const tenantNameById = (tid) => {
    if (!tid) return 'platform';
    const found = tenants.find((t) => t.id === tid);
    return found ? `${found.display_name || found.slug} (${found.slug})` : tid;
  };

  return (
    <div className="faculty-root">
      <div className="f-shell">
        <aside className={`f-sidebar${mobileOpen ? ' open' : ''}`}>
          <div className="f-brand" onClick={() => navGo('overview')}>
            <div className="ep-sa-brand-icon"><ShieldCheck size={22} /></div>
            <div>
              <b>ExamProctor</b>
              <span>Super Admin Console</span>
            </div>
          </div>

          <nav className="f-nav">
            <div className="ep-sa-nav-group">Platform</div>
            {NAV_MAIN.map(([key, Icon, label]) => (
              <button key={key} type="button" className={page === key ? 'on' : ''} onClick={() => navGo(key)}>
                <Icon size={18} />
                <span>{label}</span>
                {key === 'tenants' && <i className="f-nav-badge" style={{ background: 'rgba(255,255,255,.16)' }}>{tenants.length}</i>}
                {key === 'branding' && dupPairs.length > 0 && <i className="f-nav-badge" style={{ background: '#d97706' }}>{dupPairs.length}</i>}
              </button>
            ))}
            <div className="ep-sa-nav-group">Governance</div>
            {NAV_OPS.map(([key, Icon, label]) => (
              <button key={key} type="button" className={page === key ? 'on' : ''} onClick={() => navGo(key)}>
                <Icon size={18} />
                <span>{label}</span>
              </button>
            ))}
          </nav>

          <div className="f-side-bottom">
            <button type="button" className="f-nav-settings" onClick={() => setShowWizard(true)} style={{ background: 'rgba(37,99,235,.22)', color: '#dbeafe' }}>
              <Plus size={18} /><span>Add College</span>
            </button>
            <div className="f-user">
              <div className="f-avatar">{initials}</div>
              <div className="f-user-meta">
                <b title={fullName}>{fullName}</b>
                <span>SUPER ADMIN</span>
              </div>
              <button type="button" className="f-icon-btn dark" title="Sign out" onClick={() => { facultyApi.logout().catch(() => {}); tokens.setFaculty(null); setUser(null); }}>
                <LogOut size={16} />
              </button>
            </div>
          </div>
        </aside>
        {mobileOpen && <div className="f-sidebar-backdrop" onClick={() => setMobileOpen(false)} style={{ display: 'block' }} />}

        <div className="f-main">
          <header className="f-topbar">
            <div className="f-topbar-left">
              <button type="button" className="f-menu-btn" onClick={() => setMobileOpen(true)}><Menu size={16} /> Menu</button>
              <div className="ep-sa-topbar-title">
                <span>{pageTitle}</span>
                <span className="ep-sa-pill-badge">Platform Plane</span>
              </div>
            </div>
            <div className="f-topbar-right">
              {tenants.length > 0 && (
                <div style={{ width: 250 }}>
                  <CustomSelect
                    value={selectedTid}
                    onChange={setSelectedTid}
                    options={tenantSelectOptions}
                    searchable
                    searchPlaceholder="Switch college…"
                    placeholder="Select college…"
                    align="right"
                  />
                </div>
              )}
              {activeTenantUrl && (
                <a href={activeTenantUrl} target="_blank" rel="noreferrer" className="ep-sa-portal-link">
                  <ExternalLink size={13} /> Open Portal
                </a>
              )}
              <button type="button" className="f-btn sm f-btn-primary" onClick={() => setShowWizard(true)}>
                <Plus size={14} /> Add College
              </button>
            </div>
          </header>

          <main className="f-main-scroll">
            <div className="f-page">

              {/* ================= OVERVIEW ================= */}
              {page === 'overview' && (
                <>
                  <div className="f-page-head">
                    <div>
                      <h1>Platform Overview</h1>
                      <p>Manage all onboarded colleges, unique brand themes, subdomain admins, billing, and audited support access.</p>
                    </div>
                    <div className="f-btn-row">
                      <button type="button" className="f-btn" onClick={loadTenants}><RefreshCw size={14} /> Refresh</button>
                      <button type="button" className="f-btn f-btn-primary" onClick={() => setShowWizard(true)}><Plus size={15} /> Add College</button>
                    </div>
                  </div>

                  <div className="f-stats">
                    <div className="f-stat tone-blue">
                      <div className="f-stat-icon"><Building2 size={20} /></div>
                      <div><div className="f-stat-val">{tenants.length}</div><div className="f-stat-label">Total Colleges</div><div className="f-stat-hint">{sandboxCount} sandbox / demo</div></div>
                    </div>
                    <div className="f-stat tone-green">
                      <div className="f-stat-icon"><CheckCircle2 size={20} /></div>
                      <div><div className="f-stat-val">{activeCount}</div><div className="f-stat-label">Active Colleges</div><div className="f-stat-hint">Live exam portals</div></div>
                    </div>
                    <div className="f-stat tone-cyan">
                      <div className="f-stat-icon"><Users size={20} /></div>
                      <div><div className="f-stat-val">{billing?.total_billable_students ?? 0}</div><div className="f-stat-label">Billable Students</div><div className="f-stat-hint">Current semester ledger</div></div>
                    </div>
                    <div className="f-stat tone-violet">
                      <div className="f-stat-icon"><CreditCard size={20} /></div>
                      <div><div className="f-stat-val">₹{Number(billing?.total_inr || 0).toFixed(0)}</div><div className="f-stat-label">Semester Revenue</div><div className="f-stat-hint">Incl. GST (excl. sandbox)</div></div>
                    </div>
                    <div className="f-stat tone-amber">
                      <div className="f-stat-icon"><Palette size={20} /></div>
                      <div><div className="f-stat-val">{dupPairs.length}</div><div className="f-stat-label">Duplicate Themes</div><div className="f-stat-hint">{dupPairs.length ? 'Customize in Branding' : 'All palettes unique'}</div></div>
                    </div>
                  </div>

                  {(dupPairs.length > 0 || expiringTenants.length > 0) && (
                    <div className="f-two-col" style={{ marginBottom: 16 }}>
                      {dupPairs.length > 0 && (
                        <div className="ep-warn-box" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
                          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                            <AlertTriangle size={16} />
                            <span><b>{dupPairs.length}</b> college theme palette(s) are identical. Assign unique colors to each institution.</span>
                          </div>
                          <button type="button" className="f-btn sm" onClick={() => navGo('branding')}>Fix Themes</button>
                        </div>
                      )}
                      {expiringTenants.length > 0 && (
                        <div className="ep-warn-box" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
                          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                            <AlertCircle size={16} />
                            <span><b>{expiringTenants.length}</b> college contract(s) expired or expiring within 30 days.</span>
                          </div>
                          <button type="button" className="f-btn sm" onClick={() => navGo('tenants')}>Review</button>
                        </div>
                      )}
                    </div>
                  )}

                  <section className="f-card">
                    <div className="f-card-head">
                      <h3><Building2 size={16} /> Onboarded Colleges ({tenants.length})</h3>
                      <button type="button" className="f-link" onClick={() => navGo('tenants')}>View all →</button>
                    </div>
                    {tenants.length === 0 ? (
                      <Empty text="No colleges onboarded yet. Click 'Add College' to launch your first institution." />
                    ) : (
                      <div className="f-table-wrap">
                        <table className="f-table">
                          <thead>
                            <tr><th>College</th><th>Theme</th><th>Subdomain URLs</th><th>Admins / Staff</th><th>Modules</th><th>Status</th><th>Actions</th></tr>
                          </thead>
                          <tbody>
                            {tenants.slice(0, 8).map((t) => {
                              const c = getTenantColors(t);
                              const st = STATUS_STYLE[t.effective_status || t.status] || STATUS_STYLE.ACTIVE;
                              const modOn = entCatalog.length ? entCatalog.filter((m) => (t.entitlements || {})[m.key] !== false).length : 0;
                              const stuUrl = buildTenantUrl(t.slug);
                              const facUrl = buildTenantUrl(t.slug, '/faculty');
                              return (
                                <tr key={t.id} className="clickable" onClick={() => { setSelectedTid(t.id); setManageModal({ tenant: t, tab: 'identity' }); }}>
                                  <td>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                                      {t.logo_url ? <img src={t.logo_url} alt="" className="ep-college-logo" style={{ width: 32, height: 32 }} /> : (
                                        <div className="ep-college-logo-ph" style={{ width: 32, height: 32, background: c.primary, fontSize: '.68rem' }}>{(t.short_name || t.slug).slice(0, 3)}</div>
                                      )}
                                      <div>
                                        <b style={{ color: '#0f172a' }}>{t.display_name || t.slug}</b>
                                        <div className="f-sub"><code>{t.slug}</code> {t.is_sandbox ? '· SANDBOX' : ''}</div>
                                      </div>
                                    </div>
                                  </td>
                                  <td>
                                    <div style={{ display: 'inline-flex', borderRadius: 5, overflow: 'hidden', border: '1px solid rgba(15,23,42,.12)' }} title={`Primary ${c.primary} · Accent ${c.accent} · Sidebar ${c.sidebar_bg}`}>
                                      <span style={{ width: 12, height: 18, background: c.sidebar_bg }} />
                                      <span style={{ width: 12, height: 18, background: c.primary }} />
                                      <span style={{ width: 12, height: 18, background: c.accent }} />
                                    </div>
                                  </td>
                                  <td onClick={(e) => e.stopPropagation()}>
                                    {stuUrl ? (
                                      <div style={{ display: 'grid', gap: 2 }}>
                                        <a href={stuUrl} target="_blank" rel="noreferrer" className="f-link" style={{ fontSize: '.76rem', minHeight: 24, display: 'inline-flex', alignItems: 'center', gap: 3 }}>Student <ExternalLink size={11} /></a>
                                        <a href={facUrl} target="_blank" rel="noreferrer" className="f-sub" style={{ color: '#475569', textDecoration: 'none', minHeight: 24, display: 'inline-flex', alignItems: 'center' }}>Admin/Faculty ↗</a>
                                      </div>
                                    ) : <span className="f-muted">—</span>}
                                  </td>
                                  <td><b>{t.admin_count ?? '—'}</b> admin · {t.faculty_count ?? 0} staff</td>
                                  <td><b>{modOn}/{totalModules}</b></td>
                                  <td onClick={(e) => e.stopPropagation()}>
                                    <CustomSelect
                                      variant="pill"
                                      value={t.status}
                                      options={STATUS_OPTS}
                                      pillColors={st}
                                      onChange={(v) => handleStatusChange(t.id, v)}
                                      align="right"
                                    />
                                  </td>
                                  <td onClick={(e) => e.stopPropagation()}>
                                    <div className="f-btn-row">
                                      <button type="button" className="f-btn sm" onClick={() => { setSelectedTid(t.id); navGo('branding'); }}><Palette size={12} /> Theme</button>
                                      <button type="button" className="f-btn sm f-btn-ghost" onClick={() => { setSelectedTid(t.id); setManageModal({ tenant: t, tab: 'admins' }); }}>Admins</button>
                                    </div>
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </section>
                </>
              )}

              {/* ================= COLLEGES ================= */}
              {page === 'tenants' && (
                <>
                  <div className="f-page-head">
                    <div>
                      <h1>Colleges Directory</h1>
                      <p>Add new institutions, manage subdomain-locked Admin accounts, configure module licenses, or jump into Support View.</p>
                    </div>
                    <div className="f-btn-row">
                      <button type="button" className="f-btn" onClick={loadTenants}><RefreshCw size={14} /> Refresh</button>
                      <button type="button" className="f-btn f-btn-primary" onClick={() => setShowWizard(true)}><Plus size={15} /> Add College</button>
                    </div>
                  </div>

                  <div className="f-toolbar">
                    <div className="f-toolbar-left">
                      <div className="f-search">
                        <Search size={15} />
                        <input placeholder="Search college name, slug, city…" value={collegeQ} onChange={(e) => setCollegeQ(e.target.value)} />
                      </div>
                      <div style={{ width: 155 }}>
                        <CustomSelect
                          value={collegeStatus}
                          onChange={setCollegeStatus}
                          options={[{ value: 'ALL', label: 'All Statuses' }, ...STATUS_OPTS]}
                        />
                      </div>
                      <div style={{ width: 150 }}>
                        <CustomSelect
                          value={collegePlan}
                          onChange={setCollegePlan}
                          options={[
                            { value: 'ALL', label: 'All Plans' },
                            { value: 'PAYG', label: 'PAYG' },
                            { value: 'SEAT_PACK', label: 'SEAT_PACK' },
                          ]}
                        />
                      </div>
                    </div>
                    <div className="f-toolbar-right">
                      <span className="f-muted" style={{ fontSize: '.82rem' }}>{filteredTenants.length} college(s)</span>
                      <div className="f-segment">
                        <button type="button" className={collegeView === 'table' ? 'on' : ''} onClick={() => setCollegeView('table')}><List size={14} style={{ verticalAlign: -2 }} /> Table</button>
                        <button type="button" className={collegeView === 'cards' ? 'on' : ''} onClick={() => setCollegeView('cards')}><LayoutGrid size={14} style={{ verticalAlign: -2 }} /> Cards</button>
                      </div>
                    </div>
                  </div>

                  {filteredTenants.length === 0 ? (
                    <section className="f-card"><Empty text="No colleges match your filters." /></section>
                  ) : collegeView === 'cards' ? (
                    <div className="ep-college-grid">
                      {filteredTenants.map((t) => {
                        const c = getTenantColors(t);
                        const st = STATUS_STYLE[t.effective_status || t.status] || STATUS_STYLE.ACTIVE;
                        const modOn = entCatalog.length ? entCatalog.filter((m) => (t.entitlements || {})[m.key] !== false).length : 0;
                        const facUrl = buildTenantUrl(t.slug, '/faculty');
                        return (
                          <div key={t.id} className="ep-college-card" style={{ borderTop: `4px solid ${c.primary}` }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10 }}>
                              <div style={{ display: 'flex', gap: 10, alignItems: 'center', minWidth: 0 }}>
                                {t.logo_url ? <img src={t.logo_url} alt="" className="ep-college-logo" /> : (
                                  <div className="ep-college-logo-ph" style={{ background: c.primary }}>{(t.short_name || t.slug).slice(0, 3)}</div>
                                )}
                                <div style={{ minWidth: 0 }}>
                                  <div style={{ fontWeight: 800, color: '#0f172a', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{t.display_name || t.slug}</div>
                                  <div className="f-sub"><code>{t.slug}</code> {t.is_sandbox ? '· SANDBOX' : ''}</div>
                                </div>
                              </div>
                              <CustomSelect variant="pill" value={t.status} options={STATUS_OPTS} pillColors={st} onChange={(v) => handleStatusChange(t.id, v)} align="right" />
                            </div>
                            <div style={{ display: 'flex', gap: 14, fontSize: '.78rem', color: '#475569' }}>
                              <span><b>{t.student_count ?? 0}</b> students</span>
                              <span><b>{t.admin_count ?? 0}</b> admins</span>
                              <span><b>{modOn}/{totalModules}</b> modules</span>
                            </div>
                            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, paddingTop: 8, borderTop: '1px solid #f1f5f9' }}>
                              <div style={{ display: 'inline-flex', borderRadius: 5, overflow: 'hidden', border: '1px solid rgba(15,23,42,.12)' }}>
                                <span style={{ width: 12, height: 16, background: c.sidebar_bg }} />
                                <span style={{ width: 12, height: 16, background: c.primary }} />
                                <span style={{ width: 12, height: 16, background: c.accent }} />
                              </div>
                              <span className="f-sub">₹{((t.unit_price_paise ?? 10000) / 100).toFixed(0)} + {((t.gst_rate_bps ?? 1800) / 100).toFixed(0)}% GST</span>
                            </div>
                            <div className="f-btn-row">
                              <button type="button" className="f-btn sm f-btn-primary" onClick={() => { setSelectedTid(t.id); setManageModal({ tenant: t, tab: 'identity' }); }}><Settings2 size={12} /> Manage</button>
                              <button type="button" className="f-btn sm" onClick={() => { setSelectedTid(t.id); navGo('branding'); }}><Palette size={12} /> Theme</button>
                              <button type="button" className="f-btn sm" onClick={() => { setSelectedTid(t.id); setManageModal({ tenant: t, tab: 'admins' }); }}>Admins</button>
                              <button type="button" className="f-btn sm f-btn-ghost" onClick={() => { setSelectedTid(t.id); navGo('support'); }}><Eye size={12} /></button>
                              {facUrl && <a href={facUrl} target="_blank" rel="noreferrer" className="f-btn sm f-btn-ghost" title="Open Admin/Faculty Portal"><ExternalLink size={12} /></a>}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <section className="f-card">
                      <div className="f-table-wrap">
                        <table className="f-table">
                          <thead>
                            <tr><th>College</th><th>Portal Links</th><th>Theme Colors</th><th>Modules</th><th>Rate</th><th>Status</th><th>Actions</th></tr>
                          </thead>
                          <tbody>
                            {filteredTenants.map((t) => {
                              const c = getTenantColors(t);
                              const st = STATUS_STYLE[t.effective_status || t.status] || STATUS_STYLE.ACTIVE;
                              const modOn = entCatalog.length ? entCatalog.filter((m) => (t.entitlements || {})[m.key] !== false).length : 0;
                              const pct = Math.round((modOn / Math.max(1, totalModules)) * 100);
                              const stuUrl = buildTenantUrl(t.slug);
                              const facUrl = buildTenantUrl(t.slug, '/faculty');
                              return (
                                <tr key={t.id} style={t.id === selectedTid ? { background: '#eff6ff' } : undefined} onClick={() => setSelectedTid(t.id)}>
                                  <td>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                                      {t.logo_url ? <img src={t.logo_url} alt="" className="ep-college-logo" style={{ width: 34, height: 34 }} /> : (
                                        <div className="ep-college-logo-ph" style={{ width: 34, height: 34, background: c.primary, fontSize: '.7rem' }}>{(t.short_name || t.slug).slice(0, 3)}</div>
                                      )}
                                      <div>
                                        <div style={{ fontWeight: 700, color: '#0f172a' }}>{t.display_name || t.slug}</div>
                                        <div style={{ display: 'flex', gap: 5, alignItems: 'center', marginTop: 2, flexWrap: 'wrap' }}>
                                          <code style={{ fontSize: '.71rem', background: '#f1f5f9', padding: '1px 5px', borderRadius: 4 }}>{t.slug}</code>
                                          {t.is_sandbox && <span className="f-tag">SANDBOX</span>}
                                          {t.contract_expired && <span className="f-tag" style={{ background: '#fee2e2', color: '#991b1b', borderColor: '#fecaca' }}>EXPIRED→RO</span>}
                                        </div>
                                      </div>
                                    </div>
                                  </td>
                                  <td onClick={(e) => e.stopPropagation()}>
                                    {stuUrl ? (
                                      <div style={{ display: 'grid', gap: 2 }}>
                                        <a href={stuUrl} target="_blank" rel="noreferrer" className="f-link" style={{ fontSize: '.76rem', minHeight: 24, display: 'inline-flex', alignItems: 'center', gap: 3 }}>Student <ExternalLink size={11} /></a>
                                        <a href={facUrl} target="_blank" rel="noreferrer" className="f-sub" style={{ color: '#475569', textDecoration: 'none', minHeight: 24, display: 'inline-flex', alignItems: 'center' }}>Admin / Faculty ↗</a>
                                      </div>
                                    ) : <span className="f-muted">—</span>}
                                  </td>
                                  <td>
                                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                      <div style={{ display: 'inline-flex', borderRadius: 5, overflow: 'hidden', border: '1px solid rgba(15,23,42,.12)' }}>
                                        <span style={{ width: 11, height: 17, background: c.sidebar_bg }} />
                                        <span style={{ width: 11, height: 17, background: c.primary }} />
                                        <span style={{ width: 11, height: 17, background: c.accent }} />
                                      </div>
                                      <span className="mono" style={{ fontSize: '.7rem', color: '#64748b' }}>{c.primary}</span>
                                    </div>
                                  </td>
                                  <td>
                                    <div style={{ fontWeight: 700, fontSize: '.78rem' }}>{modOn}/{totalModules}</div>
                                    <div style={{ width: 62, height: 5, borderRadius: 99, background: '#e2e8f0', marginTop: 4, overflow: 'hidden' }}>
                                      <div style={{ width: `${pct}%`, height: '100%', background: c.primary }} />
                                    </div>
                                  </td>
                                  <td>
                                    <b>₹{((t.unit_price_paise ?? 10000) / 100).toFixed(0)}</b>
                                    <div className="f-sub">+ {((t.gst_rate_bps ?? 1800) / 100).toFixed(0)}% GST</div>
                                  </td>
                                  <td onClick={(e) => e.stopPropagation()}>
                                    <CustomSelect variant="pill" value={t.status} options={STATUS_OPTS} pillColors={st} onChange={(v) => handleStatusChange(t.id, v)} align="right" />
                                  </td>
                                  <td onClick={(e) => e.stopPropagation()}>
                                    <div className="f-btn-row">
                                      <button type="button" className="f-btn sm" onClick={() => setManageModal({ tenant: t, tab: 'identity' })}><Settings2 size={12} /> Manage</button>
                                      <button type="button" className="f-btn sm" onClick={() => { setSelectedTid(t.id); setManageModal({ tenant: t, tab: 'admins' }); }}>Admins ({t.admin_count ?? 0})</button>
                                      <button type="button" className="f-btn sm f-btn-ghost" title="Branding & Theme" onClick={() => { setSelectedTid(t.id); navGo('branding'); }}><Palette size={13} /></button>
                                      <button type="button" className="f-btn sm f-btn-ghost" title="Read-Only Support View" onClick={() => { setSelectedTid(t.id); navGo('support'); }}><Eye size={13} /></button>
                                    </div>
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    </section>
                  )}
                </>
              )}

              {/* ================= BRANDING & THEMES ================= */}
              {page === 'branding' && (
                <>
                  <div className="f-page-head">
                    <div>
                      <h1>Branding &amp; Unique College Themes</h1>
                      <p>Give every college its own logo, login background image/color, and distinct color combination. Locked read-only for college admins.</p>
                    </div>
                  </div>

                  <div className="ep-theme-gallery">
                    {tenants.map((t) => {
                      const c = getTenantColors(t);
                      const isDup = dupPairs.some((grp) => grp.some((x) => x.id === t.id));
                      return (
                        <button
                          key={t.id}
                          type="button"
                          className={`ep-theme-tile${t.id === selectedTid ? ' on' : ''}`}
                          onClick={() => setSelectedTid(t.id)}
                        >
                          <div className="ep-theme-tile-banner" style={{ background: `linear-gradient(135deg, ${c.sidebar_bg}, ${c.primary})` }}>
                            <span style={{ fontSize: '.7rem', fontWeight: 800, background: 'rgba(0,0,0,.3)', padding: '2px 7px', borderRadius: 999 }}>{(t.short_name || t.slug).slice(0, 8)}</span>
                            <span style={{ width: 14, height: 14, borderRadius: '50%', background: c.accent, border: '2px solid rgba(255,255,255,.7)' }} />
                          </div>
                          <div className="ep-theme-tile-body">
                            <div style={{ fontWeight: 800, color: '#0f172a', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{t.display_name || t.slug}</div>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 4 }}>
                              <span className="mono f-sub">{c.primary}</span>
                              {isDup ? <span className="ep-palette-used">Duplicate</span> : <span className="f-sub">{t.login_bg_mode || 'default'}</span>}
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>

                  {activeTenant && (
                    <div className="ep-brand-editor-grid">
                      <form className="f-card" onSubmit={handleSaveBranding}>
                        <div className="f-card-head">
                          <h3><Palette size={16} /> Edit Branding — {activeTenant.display_name || activeTenant.slug}</h3>
                          <button
                            type="button"
                            className="f-btn sm"
                            onClick={() => {
                              const pal = pickUniquePalette(tenants, selectedTid);
                              setBrand((p) => ({ ...p, theme_colors: pal }));
                            }}
                          >
                            <Sparkles size={12} /> Suggest Unique Palette
                          </button>
                        </div>

                        <div className="f-grid3">
                          <label className="f-field"><span>College Name</span><input value={brand.display_name} onChange={(e) => setBrand({ ...brand, display_name: e.target.value })} /></label>
                          <label className="f-field"><span>Portal Title</span><input value={brand.portal_title} onChange={(e) => setBrand({ ...brand, portal_title: e.target.value })} /></label>
                          <label className="f-field"><span>Short Badge</span><input maxLength={20} value={brand.short_name} onChange={(e) => setBrand({ ...brand, short_name: e.target.value.toUpperCase() })} /></label>
                        </div>

                        <div className="f-section-title">Theme Color Presets</div>
                        <div className="ep-palette-grid" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))' }}>
                          {COLLEGE_PALETTES.map((pal) => {
                            const active = (brand.theme_colors?.primary || '').toUpperCase() === pal.primary.toUpperCase();
                            return (
                              <button
                                key={pal.id}
                                type="button"
                                className={`ep-palette-chip${active ? ' on' : ''}`}
                                onClick={() => setBrand((p) => ({
                                  ...p,
                                  theme_colors: { primary: pal.primary, primary_dark: pal.primary_dark, accent: pal.accent, sidebar_bg: pal.sidebar_bg },
                                  login_bg_color: pal.sidebar_bg,
                                }))}
                              >
                                <span className="ep-palette-swatches">
                                  <i style={{ background: pal.sidebar_bg }} />
                                  <i style={{ background: pal.primary }} />
                                  <i style={{ background: pal.accent }} />
                                </span>
                                <span className="ep-palette-name">{pal.name}</span>
                              </button>
                            );
                          })}
                        </div>

                        {dupBrandTenant && (
                          <div className="ep-warn-box" style={{ marginTop: 10 }}>
                            <AlertTriangle size={14} />
                            <span>Identical primary &amp; accent colors are already used by <b>{dupBrandTenant.display_name || dupBrandTenant.slug}</b>.</span>
                          </div>
                        )}

                        <div className="f-grid4" style={{ marginTop: 12 }}>
                          {[['primary', 'Primary'], ['primary_dark', 'Primary Dark'], ['accent', 'Accent'], ['sidebar_bg', 'Sidebar']].map(([k, lbl]) => (
                            <label key={k} className="f-field">
                              <span>{lbl}</span>
                              <div className="ep-color-input">
                                <input type="color" value={brand.theme_colors?.[k] || '#2563EB'} onChange={(e) => setBrand({ ...brand, theme_colors: { ...brand.theme_colors, [k]: e.target.value.toUpperCase() } })} />
                                <input value={brand.theme_colors?.[k] || ''} onChange={(e) => setBrand({ ...brand, theme_colors: { ...brand.theme_colors, [k]: e.target.value.toUpperCase() } })} />
                              </div>
                            </label>
                          ))}
                        </div>

                        <div className="f-section-title">Logo &amp; Favicon</div>
                        <div className="f-grid2">
                          <div className="f-field">
                            <span>College Logo (PNG/JPEG/WebP)</span>
                            <div style={{ display: 'flex', gap: 6 }}>
                              <label className="f-btn sm" style={{ cursor: 'pointer' }}><Upload size={13} /> Upload<input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => handleUpload('logo_url', e.target.files?.[0], Math.floor((platConfig?.max_logo_chars || 2_500_000) * 0.72))} /></label>
                              <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setBrand({ ...brand, logo_url: '' })}>Clear</button>
                            </div>
                          </div>
                          <div className="f-field">
                            <span>Favicon (PNG/JPEG/WebP)</span>
                            <div style={{ display: 'flex', gap: 6 }}>
                              <label className="f-btn sm" style={{ cursor: 'pointer' }}><Upload size={13} /> Upload<input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => handleUpload('favicon_url', e.target.files?.[0], Math.floor((platConfig?.max_favicon_chars || 500_000) * 0.72))} /></label>
                              <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setBrand({ ...brand, favicon_url: '' })}>Clear</button>
                            </div>
                          </div>
                        </div>

                        <div className="f-section-title">Login Page Background</div>
                        <div className="f-btn-row" style={{ marginBottom: 10 }}>
                          <div className="f-segment">
                            {[['default', 'Theme Gradient'], ['color', 'Solid Color'], ['image', 'College Image']].map(([m, l]) => (
                              <button key={m} type="button" className={brand.login_bg_mode === m ? 'on' : ''} onClick={() => setBrand({ ...brand, login_bg_mode: m })}>{l}</button>
                            ))}
                          </div>
                          <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setBrand({ ...brand, login_bg_mode: 'default', login_bg_url: '', login_bg_color: '#0B1530' })}>
                            <RotateCcw size={12} /> Reset BG
                          </button>
                        </div>

                        {brand.login_bg_mode === 'color' && (
                          <div className="ep-color-input" style={{ maxWidth: 210, marginBottom: 10 }}>
                            <input type="color" value={brand.login_bg_color || '#0B1530'} onChange={(e) => setBrand({ ...brand, login_bg_color: e.target.value.toUpperCase() })} />
                            <input value={brand.login_bg_color} onChange={(e) => setBrand({ ...brand, login_bg_color: e.target.value.toUpperCase() })} />
                          </div>
                        )}
                        {brand.login_bg_mode === 'image' && (
                          <div style={{ display: 'grid', gap: 8, marginBottom: 10 }}>
                            <label className="f-btn sm" style={{ width: 'fit-content', cursor: 'pointer' }}>
                              <Upload size={13} /> Upload College Background (&le; 2.8 MB)
                              <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => handleUpload('login_bg_url', e.target.files?.[0], 2_800_000)} />
                            </label>
                            <input className="f-input" placeholder="Or paste HTTPS campus image URL…" value={brand.login_bg_url.startsWith('data:') ? '' : brand.login_bg_url} onChange={(e) => setBrand({ ...brand, login_bg_url: e.target.value })} />
                          </div>
                        )}

                        <button type="submit" disabled={brandSaving || brandLoadedTid !== selectedTid || Boolean(brandError)} className="f-btn f-btn-primary" style={{ marginTop: 8 }}>
                          {brandSaving ? 'Saving…' : brandError ? 'Reload required' : 'Save Branding & Theme'}
                        </button>
                      </form>

                      <section className="f-card">
                        <div className="f-card-head"><h3>Live College Portal Preview</h3></div>
                        <div className="ep-mini-login" style={{ minHeight: 210 }}>
                          <div
                            className="ep-mini-login-left"
                            style={{
                              background: brand.login_bg_mode === 'image' && sanitizeCssUrl(brand.login_bg_url)
                                ? `linear-gradient(135deg, rgba(15,23,42,.74), rgba(15,23,42,.5)), url("${sanitizeCssUrl(brand.login_bg_url)}") center/cover no-repeat`
                                : brand.login_bg_mode === 'color' && brand.login_bg_color
                                  ? `linear-gradient(145deg, ${brand.login_bg_color}, ${brand.login_bg_color}CC)`
                                  : `linear-gradient(145deg, ${brand.theme_colors?.sidebar_bg || '#0B1530'}, ${brand.theme_colors?.primary_dark || '#1D4ED8'}, ${brand.theme_colors?.primary || '#2563EB'})`,
                            }}
                          >
                            {brand.logo_url ? <img src={brand.logo_url} alt="" className="ep-mini-logo" /> : (
                              <div className="ep-mini-logo-ph" style={{ background: brand.theme_colors?.accent || '#38BDF8' }}>{(brand.short_name || activeTenant.slug).slice(0, 3)}</div>
                            )}
                            <div className="ep-mini-name">{brand.display_name || activeTenant.display_name}</div>
                            <div className="ep-mini-title">{brand.portal_title}</div>
                          </div>
                          <div className="ep-mini-login-right">
                            <div style={{ fontWeight: 800, fontSize: '.82rem', color: '#0f172a' }}>Sign in</div>
                            <div className="ep-mini-bar" />
                            <div className="ep-mini-bar" />
                            <div className="ep-mini-btn" style={{ background: brand.theme_colors?.primary || '#2563EB' }}>Sign in →</div>
                          </div>
                        </div>

                        <div className="f-section-title" style={{ marginTop: 16 }}>Sidebar &amp; Dashboard Preview</div>
                        <div className="ep-mini-shell" style={{ height: 145 }}>
                          <div className="ep-mini-side" style={{ background: brand.theme_colors?.sidebar_bg || '#0B1530' }}>
                            <div className="ep-mini-side-head"><span className="ep-mini-dot" style={{ background: brand.theme_colors?.accent || '#38BDF8' }} /><span>{(brand.short_name || 'EXAM').slice(0, 8)}</span></div>
                            <div className="ep-mini-nav-item on" style={{ background: brand.theme_colors?.primary || '#2563EB' }}>Dashboard</div>
                            <div className="ep-mini-nav-item">Exam Slots</div>
                            <div className="ep-mini-nav-item">Anomalies</div>
                            <div className="ep-mini-nav-item">Students</div>
                          </div>
                          <div className="ep-mini-main">
                            <div className="ep-mini-top">{brand.short_name || activeTenant.slug} Faculty Portal</div>
                            <div className="ep-mini-cards">
                              <div style={{ borderTopColor: brand.theme_colors?.primary || '#2563EB' }} />
                              <div style={{ borderTopColor: brand.theme_colors?.accent || '#38BDF8' }} />
                            </div>
                          </div>
                        </div>
                        <p className="f-sub" style={{ marginTop: 10 }}>
                          Applies live to both <b>Student</b> &amp; <b>Faculty/Admin</b> portals on <code>{buildTenantUrl(activeTenant.slug) || `${activeTenant.slug}.${getBaseDomain()}`}</code>.
                        </p>
                      </section>
                    </div>
                  )}
                </>
              )}

              {/* ================= BILLING & INVOICES ================= */}
              {page === 'billing' && (
                <>
                  <div className="f-page-head">
                    <div>
                      <h1>Billing &amp; GST Invoices</h1>
                      <p>Semester PAYG ledger (₹100 + 18% GST per active student) and immutable GST invoices.</p>
                    </div>
                  </div>
                  <div className="f-stats">
                    <div className="f-stat tone-blue"><div className="f-stat-icon"><Users size={20} /></div><div><div className="f-stat-val">{billing?.total_billable_students ?? 0}</div><div className="f-stat-label">Billable Students</div></div></div>
                    <div className="f-stat tone-slate"><div className="f-stat-icon"><CreditCard size={20} /></div><div><div className="f-stat-val">₹{Number(billing?.total_base_inr || 0).toFixed(2)}</div><div className="f-stat-label">Base Amount</div></div></div>
                    <div className="f-stat tone-amber"><div className="f-stat-icon"><CreditCard size={20} /></div><div><div className="f-stat-val">₹{Number(billing?.total_gst_inr || 0).toFixed(2)}</div><div className="f-stat-label">GST (18%)</div></div></div>
                    <div className="f-stat tone-green"><div className="f-stat-icon"><CheckCircle2 size={20} /></div><div><div className="f-stat-val">₹{Number(billing?.total_inr || 0).toFixed(2)}</div><div className="f-stat-label">Total Payable</div></div></div>
                  </div>

                  <section className="f-card">
                    <div className="f-card-head"><h3>College-Wise Semester Summary</h3></div>
                    <div className="f-table-wrap">
                      <table className="f-table">
                        <thead><tr><th>College</th><th>Students</th><th>Base (₹)</th><th>GST (₹)</th><th>Total (₹)</th></tr></thead>
                        <tbody>
                          {(billing?.tenants || []).map((t) => (
                            <tr key={t.tenant_id} className="clickable" onClick={() => setSelectedTid(t.tenant_id)} style={t.tenant_id === selectedTid ? { background: '#eff6ff' } : undefined}>
                              <td><b>{t.display_name}</b> <code className="f-sub">({t.slug})</code></td>
                              <td>{t.billable_students}</td>
                              <td>{Number(t.base_amount_inr || 0).toFixed(2)}</td>
                              <td>{Number(t.gst_amount_inr || 0).toFixed(2)}</td>
                              <td><b>{Number(t.total_amount_inr || 0).toFixed(2)}</b></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>

                  {activeTenant && (
                    <section className="f-card">
                      <div className="f-card-head" style={{ flexWrap: 'wrap', gap: 8 }}>
                        <h3>GST Invoices — {activeTenant.display_name || activeTenant.slug}</h3>
                        <div className="f-btn-row" style={{ alignItems: 'center' }}>
                          <select className="f-input sm" aria-label="SAC Code" value={invSac} onChange={(e) => setInvSac(e.target.value)}>
                            {allowedSacCodes.map((sc) => (
                              <option key={sc} value={sc}>SAC {sc}</option>
                            ))}
                          </select>
                          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 12 }}>
                            <input type="checkbox" checked={invReverseCharge} onChange={(e) => setInvReverseCharge(e.target.checked)} />
                            Reverse Charge
                          </label>
                          <button
                            type="button"
                            className="f-btn sm f-btn-primary"
                            disabled={invBusy}
                            onClick={async () => {
                              setInvBusy(true);
                              try {
                                await platformApi.createInvoice(selectedTid, { semester_code: activeTenant.active_semester_code, sac_code: invSac, reverse_charge: invReverseCharge });
                                setInvoices((await platformApi.listInvoices(selectedTid))?.invoices || []);
                                flash('Draft GST invoice generated.');
                              } catch (ex) { flash(ex.message, 'err'); } finally { setInvBusy(false); }
                            }}
                          >
                            <Plus size={13} /> Generate Draft Invoice
                          </button>
                        </div>
                      </div>
                      {billingError && <div role="alert" className="f-alert" style={{ margin: '8px 14px' }}>{billingError}</div>}
                      {invoicesError ? <div role="alert" className="f-alert" style={{ margin: '8px 14px' }}>{invoicesError}</div> : invoices.length === 0 ? <Empty text="No invoices generated for this college yet." /> : (
                        <div className="f-table-wrap">
                          <table className="f-table">
                            <thead><tr><th>Invoice #</th><th>Sem / FY</th><th>Status</th><th>Split</th><th>Total / Due (₹)</th><th>Actions</th></tr></thead>
                            <tbody>
                              {invoices.map((inv) => (
                                <tr key={inv.id}>
                                  <td className="mono">{inv.invoice_number}</td>
                                  <td>{inv.semester_code} · {inv.financial_year}</td>
                                  <td><span className="f-tag">{inv.status}</span></td>
                                  <td>{Number(inv.cgst_paise || 0) > 0 ? 'CGST+SGST' : 'IGST'}</td>
                                  <td>
                                    <b>₹{Number(inv.total_amount_inr || 0).toFixed(2)}</b>
                                    <div className="f-sub">Paid ₹{Number(inv.amount_paid_inr || 0).toFixed(2)} · TDS ₹{Number(inv.tds_deducted_inr || 0).toFixed(2)} · Due ₹{Number(inv.balance_due_inr || 0).toFixed(2)}</div>
                                  </td>
                                  <td>
                                    <div className="f-btn-row">
                                      <button type="button" className="f-btn sm" onClick={() => platformApi.openInvoicePrint(inv.id).catch((e) => flash(e.message, 'err'))}>Print</button>
                                      {inv.status === 'DRAFT' && <button type="button" className="f-btn sm f-btn-success" disabled={invBusy} onClick={async () => { setInvBusy(true); try { await platformApi.issueInvoice(inv.id); setInvoices((await platformApi.listInvoices(selectedTid))?.invoices || []); flash('Invoice issued.'); } catch (ex) { flash(ex.message, 'err'); } finally { setInvBusy(false); } }}>Issue</button>}
                                      {(inv.status === 'ISSUED' || inv.status === 'PARTIALLY_PAID') && <button type="button" className="f-btn sm" disabled={invBusy} onClick={() => setInvAction({ id: inv.id, mode: 'payment', value: '', credit_note_ref: '', payment_mode: 'NEFT', payment_date: new Date().toISOString().slice(0, 10), amount_inr: String(Number(inv.balance_due_inr || 0).toFixed(2)), tds_inr: '0', tds_section_note: '' })}>Record Bank Transfer</button>}
                                      {inv.status !== 'VOID' && <button type="button" className="f-btn sm f-btn-ghost-danger" disabled={invBusy} onClick={() => setInvAction({ id: inv.id, mode: 'void', value: '', credit_note_ref: '', payment_mode: 'NEFT', payment_date: new Date().toISOString().slice(0, 10), amount_inr: '', tds_inr: '', tds_section_note: '' })}>Void / CN</button>}
                                    </div>
                                    {invAction.id === inv.id && invAction.mode === 'payment' && (
                                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                                        <input className="f-input sm" style={{ width: 150 }} aria-label="Unique UTR or reference number" placeholder="Unique UTR / Ref" value={invAction.value} onChange={(e) => setInvAction((p) => ({ ...p, value: e.target.value }))} />
                                        <select className="f-input sm" style={{ width: 96 }} aria-label="Payment mode" value={invAction.payment_mode} onChange={(e) => setInvAction((p) => ({ ...p, payment_mode: e.target.value }))}>
                                          <option value="NEFT">NEFT</option>
                                          <option value="RTGS">RTGS</option>
                                          <option value="IMPS">IMPS</option>
                                          <option value="CHEQUE">CHEQUE</option>
                                          <option value="OTHER">OTHER</option>
                                        </select>
                                        <input type="date" className="f-input sm" style={{ width: 132 }} aria-label="Payment date" value={invAction.payment_date} onChange={(e) => setInvAction((p) => ({ ...p, payment_date: e.target.value }))} />
                                        <input type="number" step="0.01" min="0" className="f-input sm" style={{ width: 100 }} aria-label="Amount received in rupees" placeholder="Received ₹" value={invAction.amount_inr} onChange={(e) => setInvAction((p) => ({ ...p, amount_inr: e.target.value }))} />
                                        <input type="number" step="0.01" min="0" className="f-input sm" style={{ width: 88 }} aria-label="TDS deducted in rupees" placeholder="TDS ₹" value={invAction.tds_inr} onChange={(e) => setInvAction((p) => ({ ...p, tds_inr: e.target.value }))} />
                                        <input className="f-input sm" style={{ width: 140 }} aria-label="TDS section note" placeholder="TDS note (e.g. Sec 393)" value={invAction.tds_section_note} onChange={(e) => setInvAction((p) => ({ ...p, tds_section_note: e.target.value }))} />
                                        <button type="button" className="f-btn sm f-btn-primary" disabled={invBusy} onClick={async () => {
                                          if (!invAction.value.trim()) { flash('UTR reference is required.', 'err'); return; }
                                          const recvRaw = String(invAction.amount_inr ?? '').trim();
                                          const tdsRaw = String(invAction.tds_inr ?? '').trim();
                                          const recvNum = recvRaw === '' ? NaN : Number(recvRaw);
                                          const tdsNum = tdsRaw === '' ? 0 : Number(tdsRaw);
                                          if (!Number.isFinite(recvNum) || recvNum <= 0) { flash('Amount received must be greater than 0.', 'err'); return; }
                                          if (!Number.isFinite(tdsNum) || tdsNum < 0) { flash('TDS deducted must be 0 or greater.', 'err'); return; }
                                          const recvPaise = Math.round(recvNum * 100);
                                          const tdsPaise = Math.round(tdsNum * 100);
                                          setInvBusy(true);
                                          try {
                                            await platformApi.recordInvoicePayment(inv.id, {
                                              utr_reference: invAction.value.trim(),
                                              payment_mode: invAction.payment_mode,
                                              payment_date: invAction.payment_date,
                                              amount_received_paise: recvPaise,
                                              tds_deducted_paise: tdsPaise,
                                              tds_section_note: invAction.tds_section_note.trim(),
                                            });
                                            flash('Bank transfer recorded.');
                                            const todayLocal = new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
                                            setInvAction({ id: '', mode: '', value: '', credit_note_ref: '', payment_mode: 'NEFT', payment_date: todayLocal, amount_inr: '', tds_inr: '', tds_section_note: '' });
                                            try {
                                              setInvoices((await platformApi.listInvoices(selectedTid))?.invoices || []);
                                            } catch (reErr) { flash(`Payment saved, but refresh failed: ${reErr.message}`, 'err'); }
                                          } catch (ex) { flash(ex.message, 'err'); } finally { setInvBusy(false); }
                                        }}>Save Payment</button>
                                        <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setInvAction({ id: '', mode: '', value: '', credit_note_ref: '', payment_mode: 'NEFT', payment_date: new Date().toISOString().slice(0, 10), amount_inr: '', tds_inr: '', tds_section_note: '' })}>Cancel</button>
                                      </div>
                                    )}
                                    {invAction.id === inv.id && invAction.mode === 'void' && (
                                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 6 }}>
                                        <input className="f-input sm" style={{ width: 170 }} aria-label="Void reason" placeholder="Void reason (required)" value={invAction.value} onChange={(e) => setInvAction((p) => ({ ...p, value: e.target.value }))} />
                                        <input className="f-input sm" style={{ width: 140 }} aria-label="Credit note reference" placeholder="Credit Note # (opt)" value={invAction.credit_note_ref} onChange={(e) => setInvAction((p) => ({ ...p, credit_note_ref: e.target.value }))} />
                                        <button type="button" className="f-btn sm f-btn-primary" disabled={invBusy} onClick={async () => {
                                          if (!invAction.value.trim()) { flash('Void reason is required.', 'err'); return; }
                                          setInvBusy(true);
                                          try {
                                            await platformApi.voidInvoice(inv.id, { void_reason: invAction.value.trim(), credit_note_ref: invAction.credit_note_ref.trim() });
                                            flash('Invoice voided.');
                                            setInvAction({ id: '', mode: '', value: '', credit_note_ref: '', payment_mode: 'NEFT', payment_date: new Date().toISOString().slice(0, 10), amount_inr: '', tds_inr: '', tds_section_note: '' });
                                            setInvoices((await platformApi.listInvoices(selectedTid))?.invoices || []);
                                          } catch (ex) { flash(ex.message, 'err'); } finally { setInvBusy(false); }
                                        }}>Confirm</button>
                                        <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setInvAction({ id: '', mode: '', value: '', credit_note_ref: '', payment_mode: 'NEFT', payment_date: new Date().toISOString().slice(0, 10), amount_inr: '', tds_inr: '', tds_section_note: '' })}>Cancel</button>
                                      </div>
                                    )}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </section>
                  )}

                  <section className="f-card">
                    <div className="f-card-head">
                      <h3>Supplier Bank Details (NEFT / RTGS / IMPS)</h3>
                      <button
                        type="button"
                        className="f-btn sm f-btn-primary"
                        disabled={bankSaving || Boolean(bankLoadError)}
                        onClick={async () => {
                          const ifscClean = (bankForm.ifsc || '').trim().toUpperCase();
                          if (ifscClean && !/^[A-Z]{4}0[A-Z0-9]{6}$/.test(ifscClean)) {
                            flash('Invalid IFSC format (expected 11 chars, e.g. HDFC0001234).', 'err');
                            return;
                          }
                          setBankSaving(true);
                          try {
                            const r = await platformApi.updateBankDetails({ ...bankForm, ifsc: ifscClean });
                            if (r?.bank_details) setBankForm((prev) => ({ ...prev, ...r.bank_details }));
                            flash('Supplier bank details saved.');
                          } catch (ex) { flash(ex.message, 'err'); } finally { setBankSaving(false); }
                        }}
                      >
                        {bankSaving ? 'Saving...' : 'Save Bank Details'}
                      </button>
                    </div>
                    {(!bankForm.account_no || !bankForm.ifsc) && !bankLoadError && (
                      <div style={{ margin: '10px 14px 0', padding: '8px 12px', borderRadius: 8, background: 'rgba(245,158,11,0.12)', border: '1px solid rgba(245,158,11,0.35)', fontSize: '0.82rem', color: '#92400e' }}>
                        Configure supplier bank details below so issued invoices display NEFT/RTGS/IMPS transfer instructions.
                      </div>
                    )}
                    {bankLoadError && (
                      <div role="alert" style={{ margin: '10px 14px 0', padding: '8px 12px', borderRadius: 8, background: '#fee2e2', border: '1px solid #fca5a5', fontSize: '0.82rem', color: '#991b1b' }}>
                        {bankLoadError}
                      </div>
                    )}
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 10, padding: 14 }}>
                      <input className="f-input sm" aria-label="Account Name" placeholder="Account Name" value={bankForm.account_name} onChange={(e) => setBankForm((p) => ({ ...p, account_name: e.target.value }))} />
                      <input className="f-input sm" aria-label="Bank Name" placeholder="Bank Name" value={bankForm.bank_name} onChange={(e) => setBankForm((p) => ({ ...p, bank_name: e.target.value }))} />
                      <input className="f-input sm" aria-label="Account Number" placeholder="Account Number" value={bankForm.account_no} onChange={(e) => setBankForm((p) => ({ ...p, account_no: e.target.value }))} />
                      <input className="f-input sm" aria-label="IFSC Code" placeholder="IFSC (e.g. HDFC0001234)" value={bankForm.ifsc} onChange={(e) => setBankForm((p) => ({ ...p, ifsc: e.target.value.toUpperCase() }))} />
                      <input className="f-input sm" aria-label="Bank Branch" placeholder="Branch" value={bankForm.branch} onChange={(e) => setBankForm((p) => ({ ...p, branch: e.target.value }))} />
                      <input className="f-input sm" aria-label="UPI ID" placeholder="UPI ID (optional)" value={bankForm.upi} onChange={(e) => setBankForm((p) => ({ ...p, upi: e.target.value }))} />
                      <input className="f-input sm" aria-label="Authorized Signatory" placeholder="Authorized Signatory" value={bankForm.authorized_signatory} onChange={(e) => setBankForm((p) => ({ ...p, authorized_signatory: e.target.value }))} />
                      <select className="f-input sm" aria-label="Default SAC Code" value={bankForm.sac_code} onChange={(e) => setBankForm((p) => ({ ...p, sac_code: e.target.value }))}>
                        {allowedSacCodes.map((sc) => (
                          <option key={sc} value={sc}>SAC {sc}</option>
                        ))}
                      </select>
                    </div>
                  </section>
                </>
              )}

              {/* ================= SUPPORT VIEW (RO) ================= */}
              {page === 'support' && activeTenant && (
                <>
                  <div className="f-page-head">
                    <div>
                      <h1>Support View — {activeTenant.display_name || activeTenant.slug}</h1>
                      <p>Strictly read-only inspection across colleges. Every read is logged immutably to the audit trail.</p>
                    </div>
                  </div>
                  <div className="ep-warn-box" style={{ marginBottom: 16 }}>
                    {svError ? `Support view failed to load for this college: ${svError}` : null}
                    <ShieldCheck size={16} />
                    <span><b>Read-Only Support View Active:</b> Viewing <b>{activeTenant.display_name || activeTenant.slug}</b> (<code>{activeTenant.slug}</code>). All mutations are blocked server-side and logged with your SUPER_ADMIN identity.</span>
                  </div>
                  {svLoading ? <div className="f-center-pad"><div className="spinner" /></div> : (
                    <div className="f-two-col">
                      <section className="f-card">
                        <div className="f-card-head"><h3>Exam Slots ({svData.slots.length})</h3></div>
                        {svData.slots.length === 0 ? <Empty text="No slots created yet." /> : (
                          <div className="f-table-wrap"><table className="f-table"><thead><tr><th>Lab ID</th><th>Title</th><th>Status</th></tr></thead><tbody>{svData.slots.slice(0, 40).map((s) => <tr key={s.id}><td className="mono">{s.exam_lab_id}</td><td>{s.exam_title}</td><td><span className="f-tag">{s.status}</span></td></tr>)}</tbody></table></div>
                        )}
                      </section>
                      <section className="f-card">
                        <div className="f-card-head"><h3>Student Directory ({svData.students.length})</h3></div>
                        {svData.students.length === 0 ? <Empty text="No students enrolled yet." /> : (
                          <div className="f-table-wrap"><table className="f-table"><thead><tr><th>Roll</th><th>Name</th><th>Year</th></tr></thead><tbody>{svData.students.slice(0, 40).map((s) => <tr key={s.id || s.roll_number}><td className="mono">{s.roll_number}</td><td>{s.full_name}</td><td>{s.year}</td></tr>)}</tbody></table></div>
                        )}
                      </section>
                      <section className="f-card">
                        <div className="f-card-head"><h3>Institutional Profile &amp; Billing</h3></div>
                        <div style={{ fontSize: '.84rem', color: '#334155', lineHeight: 1.7 }}>
                          <div><b>Legal Name:</b> {activeTenant.legal_name || activeTenant.display_name || '—'}</div>
                          <div><b>GSTIN / State:</b> {activeTenant.gstin || '—'} ({activeTenant.state_code || '—'})</div>
                          <div><b>Contract:</b> {activeTenant.contract_start_date || '—'} → {activeTenant.contract_end_date || 'Open'}</div>
                          <div><b>Primary Contact:</b> {activeTenant.primary_contact_name || '—'} · {activeTenant.primary_contact_email || '—'}</div>
                          {svData.billing && <div style={{ marginTop: 6 }}><b>Semester ({svData.billing.active_semester_code}):</b> {svData.billing.billable_students} students · ₹{Number(svData.billing.total_amount_inr || 0).toFixed(2)}</div>}
                        </div>
                      </section>
                      <section className="f-card">
                        <div className="f-card-head"><h3>Recent College &amp; Support Audit ({svData.audit.length})</h3></div>
                        {svData.audit.length === 0 ? <Empty text="No audit rows yet." /> : (
                          <div className="f-table-wrap"><table className="f-table"><thead><tr><th>Time</th><th>Action</th><th>Actor</th></tr></thead><tbody>{svData.audit.slice(0, 25).map((a) => <tr key={a.id}><td className="nowrap f-sub">{fmtTime(a.created_at)}</td><td><b>{a.action}</b></td><td>{a.actor}</td></tr>)}</tbody></table></div>
                        )}
                      </section>
                    </div>
                  )}
                </>
              )}

              {/* ================= AUDIT LOG (matches Faculty AuditPage.jsx!) ================= */}
              {page === 'audit' && (
                <>
                  <div className="f-page-head">
                    <div>
                      <h1>Audit Log</h1>
                      <p>Append-only record of every Super Admin action, college onboarding, branding update, invoice event, login, and Support View read.</p>
                    </div>
                  </div>
                  <div className="f-toolbar" style={{ flexWrap: 'wrap', gap: 10 }}>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                      <div style={{ width: 210 }}>
                        <CustomSelect
                          value={auditTenant}
                          onChange={setAuditTenant}
                          searchable
                          searchPlaceholder="Filter college…"
                          options={[{ value: 'ALL', label: 'All Colleges & Platform' }, ...tenantSelectOptions]}
                        />
                      </div>
                      <div style={{ width: 150 }}>
                        <CustomSelect
                          value={auditRole}
                          onChange={setAuditRole}
                          options={[
                            { value: 'ALL', label: 'All Roles' },
                            { value: 'SUPER_ADMIN', label: 'SUPER_ADMIN' },
                            { value: 'ADMIN', label: 'ADMIN' },
                            { value: 'EXAM_DEPT', label: 'EXAM_DEPT' },
                            { value: 'FACULTY', label: 'FACULTY' },
                            { value: 'INVIGILATOR', label: 'INVIGILATOR' },
                            { value: 'STUDENT', label: 'STUDENT' },
                          ]}
                        />
                      </div>
                      <div style={{ width: 155 }}>
                        <CustomSelect
                          value={auditCat}
                          onChange={setAuditCat}
                          options={[
                            { value: 'ALL', label: 'All Actions' },
                            { value: 'SUPPORT', label: 'Support View Reads' },
                            { value: 'TENANT_MGMT', label: 'Colleges & Billing' },
                            { value: 'AUTH', label: 'Logins & Passwords' },
                          ]}
                        />
                      </div>
                      <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '13px' }}>
                        <Calendar size={14} className="f-muted" />
                        <input type="date" className="f-input sm" style={{ width: 136 }} value={auditFrom} onChange={(e) => setAuditFrom(e.target.value)} />
                        <span>–</span>
                        <input type="date" className="f-input sm" style={{ width: 136 }} value={auditTo} onChange={(e) => setAuditTo(e.target.value)} />
                      </div>
                      {(auditFrom || auditTo || auditTenant !== 'ALL' || auditRole !== 'ALL' || auditCat !== 'ALL') && (
                        <button type="button" className="f-btn sm f-btn-ghost" onClick={() => { setAuditFrom(''); setAuditTo(''); setAuditTenant('ALL'); setAuditRole('ALL'); setAuditCat('ALL'); }}>
                          <RotateCcw size={12} /> Reset
                        </button>
                      )}
                    </div>
                    <div className="f-toolbar-right">
                      <span className="f-muted" style={{ fontSize: '.82rem' }}>{filteredAudit.length} entry(s)</span>
                      <button type="button" className="f-btn sm" onClick={loadAudit}><RefreshCw size={13} /> Refresh</button>
                      <button type="button" className="f-btn sm" onClick={exportAuditCsv}><Download size={14} /> Export CSV</button>
                      <div className="f-search">
                        <Search size={15} />
                        <input placeholder="Search actor, action, IP…" value={auditQ} onChange={(e) => setAuditQ(e.target.value)} />
                      </div>
                    </div>
                  </div>

                  <section className="f-card">
                    {auditLoading && !auditRows.length ? <div className="f-center-pad"><div className="spinner" /></div> : filteredAudit.length === 0 ? <Empty text="No audit entries match your filters." /> : (
                      <div className="f-table-wrap">
                        <table className="f-table f-audit-table">
                          <thead><tr><th>Time</th><th>Actor</th><th>Role</th><th>Action</th><th>College / Scope</th><th>IP Address</th><th style={{ textAlign: 'center' }}>Details</th></tr></thead>
                          <tbody>
                            {filteredAudit.slice(0, 400).map((a, idx) => (
                              <tr key={a.id || idx}>
                                <td className="nowrap">{fmtTime(a.created_at)}</td>
                                <td className="nowrap">{a.actor}</td>
                                <td className="nowrap"><span className="f-tag">{a.actor_role}</span></td>
                                <td className="nowrap"><b className={(a.action || '').includes('FAILED') ? 'warn' : ''}>{a.action}</b></td>
                                <td className="nowrap">
                                  {a.support_view_tenant_id ? (
                                    <span className="ep-sa-pill-badge">SV: {tenantNameById(a.support_view_tenant_id)}</span>
                                  ) : (
                                    <span className="mono" style={{ fontSize: '.76rem' }}>{tenantNameById(a.tenant_id)}</span>
                                  )}
                                </td>
                                <td className="mono nowrap">{a.ip || '—'}</td>
                                <td style={{ textAlign: 'center' }}>
                                  <button type="button" className="f-icon-btn" title="View complete activity details" onClick={() => setSelectedAudit(a)}>
                                    <Eye size={15} />
                                  </button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </section>
                </>
              )}

              {/* ================= HEALTH & PLATFORM ADMINS ================= */}
              {page === 'health' && (
                <>
                  <div className="f-page-head">
                    <div>
                      <h1>Health &amp; Platform Admins</h1>
                      <p>Live zero-PII platform metrics, diagnostics, and Founder SUPER_ADMIN account management.</p>
                    </div>
                  </div>
                  {metrics && (
                    <div className="f-stats">
                      <div className="f-stat tone-blue"><div className="f-stat-icon"><Activity size={20} /></div><div><div className="f-stat-val">{metrics.http?.requests_total ?? 0}</div><div className="f-stat-label">HTTP Requests</div></div></div>
                      <div className="f-stat tone-cyan"><div className="f-stat-icon"><Activity size={20} /></div><div><div className="f-stat-val">{metrics.http?.latency_ms_avg ?? 0} ms</div><div className="f-stat-label">Avg Latency</div><div className="f-stat-hint">Max {metrics.http?.latency_ms_max ?? 0} ms</div></div></div>
                      <div className="f-stat tone-green"><div className="f-stat-icon"><ShieldCheck size={20} /></div><div><div className="f-stat-val">{metrics.websockets?.total_ws ?? 0}</div><div className="f-stat-label">Active WebSockets</div></div></div>
                      <div className="f-stat tone-amber"><div className="f-stat-icon"><AlertCircle size={20} /></div><div><div className="f-stat-val">{metrics.dropped_events ?? 0}</div><div className="f-stat-label">Dropped Events</div></div></div>
                    </div>
                  )}

                  <section className="f-card">
                    <div className="f-card-head"><h3>Platform SUPER_ADMIN Accounts ({platAdmins.length})</h3></div>
                    <div className="f-table-wrap" style={{ marginBottom: 14 }}>
                      <table className="f-table">
                        <thead><tr><th>Email</th><th>Name</th><th>Status</th><th>Last Login</th><th>Action</th></tr></thead>
                        <tbody>
                          {platAdmins.map((pa) => (
                            <tr key={pa.id}>
                              <td className="mono">{pa.email}</td>
                              <td><b>{pa.full_name}</b></td>
                              <td><span className={`ep-status-pill ${pa.is_active ? 'active' : 'suspended'}`}>{pa.is_active ? 'ACTIVE' : 'DISABLED'}</span></td>
                              <td className="f-sub nowrap">{fmtTime(pa.last_login_at)}</td>
                              <td>
                                <button
                                  type="button"
                                  className="f-btn sm"
                                  onClick={async () => {
                                    try {
                                      await platformApi.updatePlatformAdmin(pa.id, { is_active: !pa.is_active });
                                      setPlatAdmins((await platformApi.listPlatformAdmins())?.admins || []);
                                      flash('Platform admin updated.');
                                    } catch (ex) { flash(ex.message, 'err'); }
                                  }}
                                >
                                  {pa.is_active ? 'Deactivate' : 'Reactivate'}
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <form
                      className="f-grid4"
                      style={{ alignItems: 'end' }}
                      onSubmit={async (e) => {
                        e.preventDefault();
                        try {
                          await platformApi.createPlatformAdmin(newPlatAdmin);
                          setNewPlatAdmin({ email: '', full_name: '', password: '' });
                          setPlatAdmins((await platformApi.listPlatformAdmins())?.admins || []);
                          flash('Platform SUPER_ADMIN created.');
                        } catch (ex) { flash(ex.message, 'err'); }
                      }}
                    >
                      <label className="f-field"><span>Email</span><input required type="email" value={newPlatAdmin.email} onChange={(e) => setNewPlatAdmin({ ...newPlatAdmin, email: e.target.value })} placeholder="cofounder@domain.in" /></label>
                      <label className="f-field"><span>Full Name</span><input required value={newPlatAdmin.full_name} onChange={(e) => setNewPlatAdmin({ ...newPlatAdmin, full_name: e.target.value })} placeholder="Full name" /></label>
                      <label className="f-field"><span>Password</span><input required type="password" value={newPlatAdmin.password} onChange={(e) => setNewPlatAdmin({ ...newPlatAdmin, password: e.target.value })} placeholder="Min 10 chars" /></label>
                      <div className="f-field"><button type="submit" className="f-btn f-btn-primary" style={{ width: '100%', justifyContent: 'center' }}><Plus size={14} /> Add SUPER_ADMIN</button></div>
                    </form>
                  </section>

                  <section className="f-card">
                    <div className="f-card-head"><h3>Platform Diagnostics</h3></div>
                    <pre className="mono" style={{ background: '#0b1530', color: '#e2e8f0', padding: 14, borderRadius: 10, fontSize: '.79rem', overflowX: 'auto' }}>
                      {JSON.stringify(health, null, 2)}
                    </pre>
                  </section>
                </>
              )}
            </div>
          </main>
        </div>
      </div>

      {/* Add College Guided Wizard */}
      {showWizard && (
        <AddCollegeWizard
          tenants={tenants}
          catalog={entCatalog}
          presets={entPresets}
          onClose={() => setShowWizard(false)}
          onCreated={async (t) => {
            await loadTenants();
            if (t?.id) setSelectedTid(t.id);
            flash(`College '${t?.display_name || t?.slug}' created successfully!`);
          }}
        />
      )}

      {/* Manage College Modal (Profile / Tax / Contacts / Quotas / Modules / Admins) */}
      {manageModal?.tenant && (
        <TenantOnboardingEditor
          key={`${manageModal.tenant.id}-${manageModal.tab}`}
          mode="edit"
          initialTenant={manageModal.tenant}
          initialTab={manageModal.tab || 'identity'}
          catalog={entCatalog}
          presets={entPresets}
          onClose={() => { setManageModal(null); loadTenants(); }}
          onSave={async (payload) => {
            await platformApi.updateTenant(manageModal.tenant.id, payload);
          }}
          onSaveEntitlements={async (mods) => {
            const cur = manageModal.tenant.entitlements || {};
            const changed = Object.keys(mods).some((k) => Boolean(mods[k]) !== (cur[k] !== false));
            if (changed) {
              await platformApi.updateEntitlements(manageModal.tenant.id, { entitlements: mods });
            }
            await loadTenants();
            setManageModal(null);
            flash(changed ? 'College profile & licensed modules saved.' : 'College profile saved.');
          }}
        />
      )}

      {/* Audit Detail Modal */}
      {selectedAudit && (
        <Modal
          title={`Audit Activity — ${selectedAudit.action}`}
          subtitle={fmtTime(selectedAudit.created_at)}
          onClose={() => setSelectedAudit(null)}
          width={600}
          footer={<button type="button" className="f-btn f-btn-primary" onClick={() => setSelectedAudit(null)}>Close</button>}
        >
          <div className="f-kv-grid" style={{ marginBottom: 14 }}>
            <div><span>Actor</span><b>{selectedAudit.actor || '—'}</b></div>
            <div><span>Role</span><b>{selectedAudit.actor_role || '—'}</b></div>
            <div><span>Action</span><b>{selectedAudit.action || '—'}</b></div>
            <div><span>College / Scope</span><b>{selectedAudit.support_view_tenant_id ? `SV: ${tenantNameById(selectedAudit.support_view_tenant_id)}` : tenantNameById(selectedAudit.tenant_id)}</b></div>
            <div><span>Target</span><b className="mono">{selectedAudit.target || '—'}</b></div>
            <div><span>IP Address</span><b className="mono">{selectedAudit.ip || '—'}</b></div>
          </div>
          <div className="f-section-title" style={{ marginTop: 0 }}>Complete Activity Payload</div>
          <pre className="mono" style={{ background: '#0b1530', color: '#e2e8f0', padding: 12, borderRadius: 8, fontSize: '.78rem', overflowX: 'auto', maxHeight: 280 }}>
            {JSON.stringify(selectedAudit.details || {}, null, 2)}
          </pre>
        </Modal>
      )}

      {/* Toast */}
      {toast.text && (
        <div className={`ep-sa-toast ${toast.type || 'ok'}`} role="status">
          {toast.type === 'err' ? <AlertCircle size={16} /> : <CheckCircle2 size={16} />}
          <span>{toast.text}</span>
        </div>
      )}
    </div>
  );
}
