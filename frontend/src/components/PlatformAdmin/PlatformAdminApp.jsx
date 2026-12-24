import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Building2,
  CheckCircle2,
  CreditCard,
  ExternalLink,
  Eye,
  EyeOff,
  LayoutDashboard,
  Lock,
  LogOut,
  Mail,
  Menu,
  Palette,
  Plus,
  RefreshCw,
  ScrollText,
  Settings,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { facultyApi, platformApi, tokens } from '../../services/api';
import { Empty } from '../Faculty/common';
import CustomSelect from '../Common/CustomSelect';
import TurnstileWidget from '../Common/TurnstileWidget';
import { useBranding } from '../../hooks/useBranding';
import AddCollegeWizard from './AddCollegeWizard';
import TenantOnboardingEditor from './TenantOnboardingEditor';
import CollegesHub from './CollegesHub';
import BillingInvoicesPage from './BillingInvoicesPage';
import HealthDiagnosticsPage from './HealthDiagnosticsPage';
import AuditLogPage from './AuditLogPage';
import SettingsPage from './SettingsPage';
import { buildTenantUrl, getBaseDomain, getTenantColors } from './themePalettes';
import { STATUS_OPTS, STATUS_STYLE, badgeFontSize, formatShortBadge, tenantHeading } from './platformUtils';
import '../../styles/faculty.css';
import '../../styles/platform.css';

const NAV_MAIN = [
  ['overview', LayoutDashboard, 'Overview'],
  ['tenants', Building2, 'Colleges'],
  ['billing', CreditCard, 'Billing & Invoices'],
];

const NAV_GOV = [
  ['audit', ScrollText, 'Audit Log'],
  ['health', Activity, 'Health & Diagnostics'],
  ['settings', Settings, 'Settings'],
];

function PlatformBrandMark({ logoUrl, size = 38 }) {
  if (logoUrl) {
    return (
      <img
        src={logoUrl}
        alt=""
        style={{
          width: size,
          height: size,
          borderRadius: size >= 48 ? 14 : 10,
          objectFit: 'contain',
          background: '#fff',
          padding: 3,
          flexShrink: 0,
        }}
      />
    );
  }
  return (
    <div
      className="ep-sa-brand-icon"
      style={{ width: size, height: size, borderRadius: size >= 48 ? 14 : 10 }}
    >
      <ShieldCheck size={Math.round(size * 0.56)} />
    </div>
  );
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

  const pname = (branding?.platform_name || branding?.display_name || 'ExamProctor').trim();
  const psub = (branding?.console_subtitle || 'Super Admin Console').trim();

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
          <PlatformBrandMark logoUrl={branding?.logo_url} size={52} />
          <div>
            <div style={{ fontSize: '1.35rem', fontWeight: 900, letterSpacing: '-0.02em', color: '#fff' }}>
              {pname}
              <span className="ep-sa-badge">Super Admin</span>
            </div>
            <div style={{ fontSize: '.8rem', color: '#dbeafe' }}>{psub}</div>
          </div>
        </div>
        <h1>{pname} Platform Console</h1>
        <p>
          Onboard colleges with unique subdomains, custom logos, login backgrounds, and per-college themes. Manage module licenses, billing, GST invoices, and audited Support View from one command center.
        </p>
        <ul>
          <li>Subdomain-isolated colleges ({baseDomain ? `*.${baseDomain}` : 'wildcard DNS'})</li>
          <li>Unique branding, logos, login images &amp; color palettes per college</li>
          <li>Admin accounts strictly locked to their own college subdomain</li>
          <li>Per-tenant module entitlements, immutable billing ledger &amp; append-only audit log</li>
        </ul>
      </div>
      <form className="f-login-card" onSubmit={submit}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, marginBottom: 4 }}>
          <h2 style={{ margin: 0 }}>Sign in</h2>
          <span className="ep-sa-pill-badge">Platform HQ</span>
        </div>
        <p className="f-muted">{pname} — {psub}</p>
        {(err || notice) && <div className="f-alert"><AlertCircle size={16} /> <span>{err || notice}</span></div>}
        <label className="f-field">
          <span>Super Admin Email</span>
          <div className="f-input-icon">
            <Mail size={15} />
            <input type="email" autoComplete="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} placeholder="founder@domain.in" />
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
          {busy ? 'Signing in…' : <>Sign in to {pname} <ArrowRight size={16} /></>}
        </button>
        <p className="f-muted" style={{ fontSize: '.75rem', marginTop: 14 }}>
          Restricted to authorized Super Admin accounts. Every change and Support View access is logged immutably.
        </p>
      </form>
    </div>
  );
}

export default function PlatformAdminApp() {
  const { branding } = useBranding() || {};
  const [user, setUser] = useState(null);
  const [authNotice, setAuthNotice] = useState('');
  const [booting, setBooting] = useState(() => Boolean(tokens.faculty()));
  const [page, setPage] = useState('overview');
  const [mobileOpen, setMobileOpen] = useState(false);

  const [tenants, setTenants] = useState([]);
  const [selectedTid, setSelectedTid] = useState('');
  const [collegeView, setCollegeView] = useState('cards');
  const [workspaceOpen, setWorkspaceOpen] = useState(false);
  const [workspaceTab, setWorkspaceTab] = useState('overview');
  const [settingsTab, setSettingsTab] = useState('branding');

  const [entCatalog, setEntCatalog] = useState([]);
  const [entPresets, setEntPresets] = useState({});
  const [platConfig, setPlatConfig] = useState(null);
  const [toast, setToast] = useState({ type: '', text: '' });

  const [showWizard, setShowWizard] = useState(false);
  const [manageModal, setManageModal] = useState(null);

  const [billing, setBilling] = useState(null);
  const [billingError, setBillingError] = useState('');
  const [invoices, setInvoices] = useState([]);
  const [invoicesError, setInvoicesError] = useState('');
  const [allowedSacCodes, setAllowedSacCodes] = useState(['998315', '998314']);
  const [invSac, setInvSac] = useState('998315');
  const [bankForm, setBankForm] = useState({
    account_name: '',
    bank_name: '',
    account_no: '',
    ifsc: '',
    branch: '',
    upi: '',
    authorized_signatory: 'Authorized Signatory',
    sac_code: '998315',
  });
  const [bankLoadError, setBankLoadError] = useState('');

  const [auditRows, setAuditRows] = useState([]);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditTenant, setAuditTenant] = useState('ALL');
  const [renderNow] = useState(() => Date.now());

  const [metrics, setMetrics] = useState(null);
  const [health, setHealth] = useState(null);
  const [platAdmins, setPlatAdmins] = useState([]);

  const pname = (branding?.platform_name || branding?.display_name || 'ExamProctor').trim();
  const psub = (branding?.console_subtitle || 'Super Admin Console').trim();

  useEffect(() => {
    document.title = `${pname} — ${psub}`;
  }, [pname, psub]);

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

  const loadHealth = useCallback(async () => {
    try {
      const [m, h] = await Promise.all([platformApi.metrics(), platformApi.health()]);
      setMetrics(m);
      setHealth(h);
    } catch (e) {
      flash(e?.message || 'Failed to load diagnostics.', 'err');
    }
  }, [flash]);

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

  useEffect(() => {
    if (!user) return undefined;
    let cancelled = false;
    const syncBank = () => {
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
        .catch((e) => {
          if (!cancelled) setBankLoadError(e?.message || 'Failed to load bank details; saving is disabled.');
        });
    };
    if (page === 'billing') {
      platformApi.billingSummary()
        .then((r) => { if (!cancelled) { setBilling(r); setBillingError(''); } })
        .catch((e) => { if (!cancelled) { setBillingError(e?.message || 'Failed to load billing summary.'); flash(e.message, 'err'); } });
      syncBank();
      if (selectedTid) {
        platformApi.listInvoices(selectedTid)
          .then((r) => { if (!cancelled) { setInvoices(r?.invoices || []); setInvoicesError(''); } })
          .catch((e) => { if (!cancelled) { setInvoices([]); setInvoicesError(e?.message || 'Failed to load invoices.'); } });
      }
    } else if (page === 'health') {
      Promise.all([platformApi.metrics(), platformApi.health()])
        .then(([m, h]) => { if (!cancelled) { setMetrics(m); setHealth(h); } })
        .catch((e) => { if (!cancelled) flash(e?.message || 'Failed to load diagnostics.', 'err'); });
    } else if (page === 'settings') {
      syncBank();
      platformApi.listPlatformAdmins()
        .then((r) => { if (!cancelled) setPlatAdmins(r?.admins || []); })
        .catch((e) => { if (!cancelled) flash(e.message, 'err'); });
    } else if (page === 'audit') {
      platformApi.audit(800, auditTenant !== 'ALL' ? auditTenant : '')
        .then((r) => { if (!cancelled) setAuditRows(r?.audit || []); })
        .catch((e) => { if (!cancelled) flash(e.message, 'err'); });
    }
    return () => { cancelled = true; };
  }, [user, page, selectedTid, auditTenant, flash]);

  const totalModules = entCatalog.length || platConfig?.entitlement_count || 0;

  const tenantSelectOptions = useMemo(
    () =>
      tenants.map((t) => {
        const c = getTenantColors(t);
        return {
          value: t.id,
          label: tenantHeading(t),
          sub: t.slug,
          swatch: c.primary,
          badge: t.is_sandbox ? 'SANDBOX' : (t.effective_status || t.status),
        };
      }),
    [tenants]
  );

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

  if (booting) return <div className="f-center"><div className="spinner" /></div>;
  if (!user) return <PlatformLogin notice={authNotice} onLogin={(u) => { setAuthNotice(''); setUser(u); }} />;

  const navGo = (k) => {
    setPage(k);
    if (k === 'tenants') setWorkspaceOpen(false);
    setMobileOpen(false);
  };

  const openCollegeWorkspace = (tid, tab = 'overview') => {
    setSelectedTid(tid);
    setWorkspaceTab(tab);
    setWorkspaceOpen(true);
    setPage('tenants');
  };

  const openCompareThemes = () => {
    setWorkspaceOpen(false);
    setCollegeView('themes');
    setPage('tenants');
  };

  const handleStatusChange = async (tid, status) => {
    try {
      await platformApi.updateTenant(tid, { status });
      await loadTenants();
      flash(`College status updated to ${status}.`);
    } catch (ex) {
      flash(ex.message, 'err');
    }
  };

  const activeCount = tenants.filter((t) => (t.effective_status || t.status) === 'ACTIVE').length;
  const sandboxCount = tenants.filter((t) => t.is_sandbox).length;
  const expiringTenants = tenants.filter((t) => t.contract_expired || (t.contract_end_date && (new Date(t.contract_end_date).getTime() - renderNow) < 30 * 86400_000));
  const fullName = user.full_name || user.email || 'Super Admin';
  const initials = fullName.replace(/^(prof|dr|mr|ms|mrs)\.?\s+/i, '').split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase() || 'SA';
  const pageTitle = [...NAV_MAIN, ...NAV_GOV].find(([k]) => k === page)?.[2] || 'Overview';

  return (
    <div className="faculty-root">
      <div className="f-shell">
        <aside className={`f-sidebar${mobileOpen ? ' open' : ''}`}>
          <div className="f-brand" onClick={() => navGo('overview')}>
            <PlatformBrandMark logoUrl={branding?.logo_url} size={38} />
            <div>
              <b>{pname}</b>
              <span>{psub}</span>
            </div>
          </div>

          <nav className="f-nav" aria-label="Platform navigation">
            <div className="ep-sa-nav-group">Platform</div>
            {NAV_MAIN.map(([key, Icon, label]) => (
              <button key={key} type="button" className={page === key ? 'on' : ''} onClick={() => navGo(key)}>
                <Icon size={18} />
                <span>{label}</span>
                {key === 'tenants' && (
                  <i className="f-nav-badge" style={{ background: dupPairs.length > 0 ? '#d97706' : 'rgba(255,255,255,.16)' }}>
                    {tenants.length}
                  </i>
                )}
              </button>
            ))}
            <div className="ep-sa-nav-group">Governance</div>
            {NAV_GOV.map(([key, Icon, label]) => (
              <button key={key} type="button" className={page === key ? 'on' : ''} onClick={() => navGo(key)}>
                <Icon size={18} />
                <span>{label}</span>
              </button>
            ))}
          </nav>

          <div className="f-side-bottom">
            <div className="f-user">
              <div className="f-avatar">{initials}</div>
              <div className="f-user-meta">
                <b title={fullName}>{fullName}</b>
                <span>SUPER ADMIN</span>
              </div>
              <button
                type="button"
                className="f-icon-btn dark"
                title="Sign out"
                aria-label="Sign out"
                onClick={() => {
                  facultyApi.logout().catch(() => {});
                  tokens.setFaculty(null);
                  setUser(null);
                }}
              >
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
          </header>

          <main className="f-main-scroll">
            <div className="f-page">

              {page === 'overview' && (
                <>
                  <div className="f-page-head">
                    <div>
                      <h1>Platform Overview</h1>
                      <p>Manage onboarded colleges, unique brand themes, subdomain admins, billing, and audited Support View.</p>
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
                    <div
                      className="f-stat tone-amber"
                      role="button"
                      tabIndex={0}
                      style={{ cursor: 'pointer' }}
                      onClick={openCompareThemes}
                      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openCompareThemes(); } }}
                    >
                      <div className="f-stat-icon"><Palette size={20} /></div>
                      <div><div className="f-stat-val">{dupPairs.length}</div><div className="f-stat-label">Duplicate Themes</div><div className="f-stat-hint">{dupPairs.length ? 'Compare in Colleges' : 'All palettes unique'}</div></div>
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
                          <button type="button" className="f-btn sm" onClick={openCompareThemes}>Compare Themes</button>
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
                              const heading = tenantHeading(t);
                              return (
                                <tr key={t.id} className="clickable" onClick={() => openCollegeWorkspace(t.id, 'overview')}>
                                  <td style={{ paddingTop: 14, paddingBottom: 14 }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                                      {t.logo_url ? <img src={t.logo_url} alt="" className="ep-college-logo" style={{ width: 34, height: 34 }} /> : (
                                        <div className="ep-college-logo-ph" style={{ width: 34, height: 34, background: c.primary, fontSize: badgeFontSize(formatShortBadge(t.short_name, t.slug), 34) }}>{formatShortBadge(t.short_name, t.slug)}</div>
                                      )}
                                      <div>
                                        <b style={{ color: '#0f172a' }}>{heading}</b>
                                        <div className="f-sub"><code>{t.slug}</code> {t.is_sandbox ? '· SANDBOX' : ''}</div>
                                      </div>
                                    </div>
                                  </td>
                                  <td style={{ paddingTop: 14, paddingBottom: 14 }}>
                                    <div style={{ display: 'inline-flex', borderRadius: 5, overflow: 'hidden', border: '1px solid rgba(15,23,42,.12)' }} title={`Primary ${c.primary} · Accent ${c.accent} · Sidebar ${c.sidebar_bg}`}>
                                      <span style={{ width: 12, height: 18, background: c.sidebar_bg }} />
                                      <span style={{ width: 12, height: 18, background: c.primary }} />
                                      <span style={{ width: 12, height: 18, background: c.accent }} />
                                    </div>
                                  </td>
                                  <td style={{ paddingTop: 14, paddingBottom: 14 }} onClick={(e) => e.stopPropagation()}>
                                    {stuUrl ? (
                                      <div style={{ display: 'grid', gap: 2 }}>
                                        <a href={stuUrl} target="_blank" rel="noreferrer" className="f-link" style={{ fontSize: '.78rem', minHeight: 24, display: 'inline-flex', alignItems: 'center', gap: 3 }}>Student <ExternalLink size={11} /></a>
                                        <a href={facUrl} target="_blank" rel="noreferrer" className="f-sub" style={{ color: '#475569', textDecoration: 'none', minHeight: 24, display: 'inline-flex', alignItems: 'center' }}>Admin/Faculty ↗</a>
                                      </div>
                                    ) : (
                                      <span className="f-sub">{t.slug === 'default' ? 'System default (fallback)' : '—'}</span>
                                    )}
                                  </td>
                                  <td style={{ paddingTop: 14, paddingBottom: 14 }}><b>{t.admin_count ?? 0}</b> admin · {t.faculty_count ?? 0} staff</td>
                                  <td style={{ paddingTop: 14, paddingBottom: 14 }}><b>{modOn}/{totalModules}</b></td>
                                  <td style={{ paddingTop: 14, paddingBottom: 14 }} onClick={(e) => e.stopPropagation()}>
                                    <CustomSelect
                                      variant="pill"
                                      ariaLabel={`Status for ${heading}`}
                                      value={t.status}
                                      options={STATUS_OPTS}
                                      pillColors={st}
                                      onChange={(v) => handleStatusChange(t.id, v)}
                                      align="right"
                                    />
                                  </td>
                                  <td style={{ paddingTop: 14, paddingBottom: 14 }} onClick={(e) => e.stopPropagation()}>
                                    <div className="f-btn-row">
                                      <button type="button" className="f-btn sm" onClick={() => openCollegeWorkspace(t.id, 'branding')}><Palette size={12} /> Theme</button>
                                      <button type="button" className="f-btn sm f-btn-ghost" onClick={() => openCollegeWorkspace(t.id, 'admins')}>Admins</button>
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

              {page === 'tenants' && (
                <CollegesHub
                  key={`${selectedTid || 'all'}-${workspaceOpen ? workspaceTab : 'list'}`}
                  tenants={tenants}
                  entCatalog={entCatalog}
                  platConfig={platConfig}
                  viewMode={collegeView}
                  setViewMode={setCollegeView}
                  selectedTid={selectedTid}
                  setSelectedTid={setSelectedTid}
                  workspaceOpen={workspaceOpen}
                  setWorkspaceOpen={setWorkspaceOpen}
                  initialWorkspaceTab={workspaceTab}
                  dupPairs={dupPairs}
                  onRefreshTenants={loadTenants}
                  onOpenAddWizard={() => setShowWizard(true)}
                  onOpenEditModal={(tenant, tab) => setManageModal({ tenant, tab })}
                  onStatusChange={handleStatusChange}
                  onJumpToBilling={(tid) => { setSelectedTid(tid); navGo('billing'); }}
                  flash={flash}
                />
              )}

              {page === 'billing' && (
                <BillingInvoicesPage
                  tenants={tenants}
                  selectedTid={selectedTid}
                  setSelectedTid={setSelectedTid}
                  billing={billing}
                  billingError={billingError}
                  invoices={invoices}
                  setInvoices={setInvoices}
                  invoicesError={invoicesError}
                  platConfig={platConfig}
                  bankForm={bankForm}
                  allowedSacCodes={allowedSacCodes}
                  invSac={invSac}
                  setInvSac={setInvSac}
                  onOpenBankSettings={() => { setSettingsTab('bank'); navGo('settings'); }}
                  flash={flash}
                />
              )}

              {page === 'audit' && (
                <AuditLogPage
                  tenants={tenants}
                  tenantSelectOptions={tenantSelectOptions}
                  auditRows={auditRows}
                  auditLoading={auditLoading}
                  auditTenant={auditTenant}
                  setAuditTenant={setAuditTenant}
                  onRefresh={loadAudit}
                  flash={flash}
                />
              )}

              {page === 'health' && (
                <HealthDiagnosticsPage
                  metrics={metrics}
                  health={health}
                  onRefresh={loadHealth}
                  onOpenSettings={() => { setSettingsTab('admins'); navGo('settings'); }}
                />
              )}

              {page === 'settings' && (
                <SettingsPage
                  key={settingsTab}
                  initialTab={settingsTab}
                  platConfig={platConfig}
                  bankForm={bankForm}
                  setBankForm={setBankForm}
                  allowedSacCodes={allowedSacCodes}
                  bankLoadError={bankLoadError}
                  platAdmins={platAdmins}
                  setPlatAdmins={setPlatAdmins}
                  flash={flash}
                />
              )}
            </div>
          </main>
        </div>
      </div>

      {showWizard && (
        <AddCollegeWizard
          tenants={tenants}
          catalog={entCatalog}
          presets={entPresets}
          platformConfig={platConfig}
          onClose={() => setShowWizard(false)}
          onCreated={async (t) => {
            await loadTenants();
            if (t?.id) setSelectedTid(t.id);
            flash(`College '${t?.display_name || t?.slug}' created successfully!`);
          }}
        />
      )}

      {manageModal?.tenant && (
        <TenantOnboardingEditor
          key={`${manageModal.tenant.id}-${manageModal.tab}`}
          mode="edit"
          initialTenant={manageModal.tenant}
          initialTab={manageModal.tab || 'identity'}
          catalog={entCatalog}
          presets={entPresets}
          platformConfig={platConfig}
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

      {toast.text && (
        <div className={`ep-sa-toast ${toast.type || 'ok'}`} role="status">
          {toast.type === 'err' ? <AlertCircle size={16} /> : <CheckCircle2 size={16} />}
          <span>{toast.text}</span>
        </div>
      )}
    </div>
  );
}
