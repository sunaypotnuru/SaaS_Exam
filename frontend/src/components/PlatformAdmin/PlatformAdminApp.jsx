import React, { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  ArrowRight,
  Building2,
  CheckCircle2,
  CreditCard,
  ExternalLink,
  Eye,
  EyeOff,
  Lock,
  LogOut,
  Mail,
  Palette,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Upload,
} from 'lucide-react';
import { facultyApi, platformApi, tokens } from '../../services/api';
import TenantOnboardingEditor from './TenantOnboardingEditor';
import '../../styles/platform.css';

function getBaseDomain() {
  if (typeof window === 'undefined') return '';
  const host = (window.location.hostname || '').toLowerCase();
  if (host.startsWith('admin.')) return host.slice(6);
  return host;
}

function buildTenantUrl(slug, path = '') {
  if (typeof window === 'undefined' || !slug || slug === 'default') return '';
  const base = getBaseDomain();
  if (!base) return '';
  const proto = window.location.protocol || 'http:';
  const port = window.location.port || '';
  const cleanPort = !port || port === '80' || port === '443' ? '' : `:${port}`;
  return `${proto}//${slug}.${base}${cleanPort}${path}`;
}

const STATUS_COLORS = {
  ACTIVE: { bg: '#dcfce7', color: '#166534' },
  GRACE: { bg: '#fef3c7', color: '#92400e' },
  READ_ONLY: { bg: '#dbeafe', color: '#1e40af' },
  SUSPENDED: { bg: '#fee2e2', color: '#991b1b' },
};

function readFileAsDataUrl(file, maxBytes = 2_800_000) {
  return new Promise((resolve, reject) => {
    if (!file) return reject(new Error('No file selected'));
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
      return reject(new Error('Only PNG, JPEG, and WebP images are permitted (SVG is blocked).'));
    }
    if (file.size > maxBytes) {
      return reject(new Error(`Image must be under ${(maxBytes / 1_000_000).toFixed(1)} MB.`));
    }
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(new Error('Failed to read image file.'));
    reader.readAsDataURL(file);
  });
}

function PlatformLogin({ onLogin }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPw, setShowPw] = useState(false);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setErr('');
    setBusy(true);
    try {
      const res = await facultyApi.login(email, password);
      if (res?.faculty?.role !== 'SUPER_ADMIN' || res?.faculty?.tenant_id) {
        throw new Error('Platform console requires a Founder SUPER_ADMIN account.');
      }
      tokens.setFaculty(res.token);
      onLogin(res.faculty);
    } catch (ex) {
      setErr(ex.message || 'Sign in failed.');
    } finally {
      setBusy(false);
    }
  };

  const baseDomain = getBaseDomain();

  return (
    <div className="ep-plat-login">
      <div className="ep-plat-login-grid" aria-hidden="true" />
      <section className="ep-plat-login-art">
        <div className="ep-plat-brand-row">
          <div className="ep-plat-brand-icon">
            <ShieldCheck size={30} strokeWidth={2.2} />
          </div>
          <div>
            <div className="ep-plat-brand-name">
              ExamProctor
              <span className="ep-plat-pill">Super Admin</span>
            </div>
            <div className="ep-plat-brand-sub">Multi-Tenant SaaS Control Plane</div>
          </div>
        </div>

        <h1>ExamProctor Founder Console</h1>
        <p>
          Central command plane to onboard institutions, enforce locked branding,
          license exam modules, inspect audited Support View telemetry, and manage
          GST-compliant semester billing.
        </p>

        <ul className="ep-plat-features">
          <li><CheckCircle2 size={18} className="ep-plat-check" /> Subdomain-isolated multi-tenant governance ({baseDomain ? `*.${baseDomain}` : 'wildcard DNS'})</li>
          <li><CheckCircle2 size={18} className="ep-plat-check" /> 17 granular module entitlements &amp; hardware quota enforcement</li>
          <li><CheckCircle2 size={18} className="ep-plat-check" /> Founder-locked branding, themes &amp; login experiences</li>
          <li><CheckCircle2 size={18} className="ep-plat-check" /> Immutable billing ledger, GST invoices &amp; audited Support View</li>
        </ul>

        <div className="ep-plat-plane-chip">
          <span className="ep-plat-dot" />
          Platform Plane · Strictly Audited SUPER_ADMIN Access
        </div>
      </section>

      <section className="ep-plat-login-right">
        <form className="ep-plat-login-card" onSubmit={submit}>
          <div className="ep-plat-card-head">
            <h2>Sign in</h2>
            <span className="ep-plat-role-tag">ExamProctor HQ</span>
          </div>
          <p className="ep-plat-card-sub">
            ExamProctor — Founder &amp; Platform Super Admin Portal. Authenticate to manage all institutions.
          </p>

          {err && (
            <div className="ep-plat-error" role="alert">
              <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 1 }} />
              <span>{err}</span>
            </div>
          )}

          <label className="ep-plat-field">
            <span className="ep-plat-field-lbl">Super Admin Email</span>
            <div className="ep-plat-input-wrap">
              <span className="ep-plat-input-icon"><Mail size={16} /></span>
              <input
                type="email"
                autoComplete="email"
                required
                autoFocus
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="ep-plat-input"
                placeholder="name@examproctor.org"
              />
            </div>
          </label>

          <label className="ep-plat-field">
            <span className="ep-plat-field-lbl">Password</span>
            <div className="ep-plat-input-wrap">
              <span className="ep-plat-input-icon"><Lock size={16} /></span>
              <input
                type={showPw ? 'text' : 'password'}
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="ep-plat-input has-toggle"
                placeholder="••••••••••••"
              />
              <button
                type="button"
                className="ep-plat-pw-toggle"
                onClick={() => setShowPw((v) => !v)}
                aria-label={showPw ? 'Hide password' : 'Show password'}
                title={showPw ? 'Hide password' : 'Show password'}
              >
                {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </label>

          <button type="submit" disabled={busy} className="ep-plat-submit">
            {busy ? 'Authenticating…' : <>Sign in to ExamProctor <ArrowRight size={17} /></>}
          </button>

          <div className="ep-plat-card-foot">
            <ShieldCheck size={15} style={{ color: '#34d399', flexShrink: 0, marginTop: 1 }} />
            <span>
              Restricted to authorized ExamProctor Founder accounts. Every login, configuration change, and Support View read is recorded in the immutable audit log.
            </span>
          </div>
        </form>
        <div className="ep-plat-powered">ExamProctor Multi-Tenant SaaS Platform</div>
      </section>
    </div>
  );
}

const inputStyle = {
  display: 'block',
  width: '100%',
  marginTop: 5,
  padding: '9px 11px',
  borderRadius: 8,
  border: '1px solid #cbd5e1',
  fontSize: '0.88rem',
  boxSizing: 'border-box',
};

const btnPrimary = {
  background: '#1d4ed8',
  color: '#fff',
  border: 'none',
  borderRadius: 8,
  padding: '9px 16px',
  fontWeight: 600,
  fontSize: '0.86rem',
  cursor: 'pointer',
  display: 'inline-flex',
  alignItems: 'center',
  justifyContent: 'center',
  gap: 6,
};

const btnGhost = {
  background: '#fff',
  color: '#0f172a',
  border: '1px solid #cbd5e1',
  borderRadius: 8,
  padding: '7px 12px',
  fontWeight: 600,
  fontSize: '0.82rem',
  cursor: 'pointer',
  display: 'inline-flex',
  alignItems: 'center',
  gap: 6,
};

export default function PlatformAdminApp() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(() => Boolean(tokens.faculty()));
  const [tab, setTab] = useState('tenants');
  const [tenants, setTenants] = useState([]);
  const [selectedTid, setSelectedTid] = useState('');
  const [msg, setMsg] = useState({ type: '', text: '' });

  // Tenant create form
  const [newTenant, setNewTenant] = useState({
    slug: '',
    display_name: '',
    active_semester_code: '2026-ODD',
    plan_type: 'PAYG',
    unit_price_paise: 10000,
    gst_rate_bps: 1800,
    is_sandbox: false,
  });

  // College ADMIN bootstrap form
  const [adminForm, setAdminForm] = useState({ email: '', full_name: '', password: '' });

  // Branding editor state
  const [brand, setBrand] = useState({
    display_name: '',
    portal_title: 'Online Examination System',
    short_name: 'EXAM',
    logo_url: '',
    favicon_url: '',
    theme_colors: { primary: '#1D4ED8', accent: '#0EA5E9' },
    login_bg_mode: 'default',
    login_bg_url: '',
    login_bg_color: '#0F172A',
  });

  // Billing / Audit / Health / Support View / Entitlement Catalog
  const [billing, setBilling] = useState(null);
  const [invoices, setInvoices] = useState([]);
  const [invAction, setInvAction] = useState({ id: '', mode: '', value: '' });
  const [metrics, setMetrics] = useState(null);
  const [auditRows, setAuditRows] = useState([]);
  const [health, setHealth] = useState(null);
  const [platAdmins, setPlatAdmins] = useState([]);
  const [newPlatAdmin, setNewPlatAdmin] = useState({ email: '', full_name: '', password: '' });
  const [svData, setSvData] = useState({ dashboard: null, students: [], slots: [], billing: null, audit: [] });
  const [entCatalog, setEntCatalog] = useState([]);
  const [entPresets, setEntPresets] = useState({});
  const [editorMode, setEditorMode] = useState(null);

  useEffect(() => {
    document.title = 'ExamProctor — Founder & Super Admin Console';
  }, []);

  const flash = (text, type = 'ok') => {
    setMsg({ type, text });
    setTimeout(() => setMsg({ type: '', text: '' }), 4500);
  };

  const loadTenants = useCallback(async () => {
    const res = await platformApi.tenants();
    const list = res?.tenants || [];
    setTenants(list);
    setSelectedTid((prev) => prev || (list.length ? list[0].id : ''));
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
      .catch(() => {
        if (!cancelled) tokens.setFaculty(null);
      })
      .finally(() => {
        if (!cancelled) setBooting(false);
      });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    if (!user) return undefined;
    let cancelled = false;
    Promise.all([platformApi.tenants(), platformApi.entitlementCatalog()])
      .then(([res, cat]) => {
        if (cancelled) return;
        const list = res?.tenants || [];
        setTenants(list);
        setSelectedTid((prev) => prev || (list.length ? list[0].id : ''));
        setEntCatalog(cat?.modules || []);
        setEntPresets(cat?.presets || {});
      })
      .catch((e) => {
        if (!cancelled) setMsg({ type: 'err', text: e.message || 'Failed to load tenants.' });
      });
    return () => { cancelled = true; };
  }, [user]);

  useEffect(() => {
    if (!user) return;
    if (tab === 'branding' && selectedTid) {
      platformApi.getBranding(selectedTid).then((b) => {
        setBrand({
          display_name: b.display_name || '',
          portal_title: b.portal_title || 'Online Examination System',
          short_name: b.short_name || 'EXAM',
          logo_url: b.logo_url || '',
          favicon_url: b.favicon_url || '',
          theme_colors: b.theme_colors && Object.keys(b.theme_colors).length ? b.theme_colors : { primary: '#1D4ED8', accent: '#0EA5E9' },
          login_bg_mode: b.login_bg_mode || 'default',
          login_bg_url: b.login_bg_url || '',
          login_bg_color: b.login_bg_color || '#0F172A',
        });
      }).catch((e) => flash(e.message, 'err'));
    } else if (tab === 'billing') {
      platformApi.billingSummary().then(setBilling).catch((e) => flash(e.message, 'err'));
      if (selectedTid) platformApi.listInvoices(selectedTid).then((r) => setInvoices(r?.invoices || [])).catch(() => setInvoices([]));
    } else if (tab === 'health') {
      platformApi.metrics().then(setMetrics).catch(() => setMetrics(null));
      Promise.all([platformApi.health(), platformApi.audit(200), platformApi.listPlatformAdmins()])
        .then(([h, a, pa]) => {
          setHealth(h);
          setAuditRows(a?.audit || []);
          setPlatAdmins(pa?.admins || []);
        })
        .catch((e) => flash(e.message, 'err'));
    } else if (tab === 'support' && selectedTid) {
      Promise.all([
        platformApi.supportGet(selectedTid, '/faculty/dashboard'),
        platformApi.supportGet(selectedTid, '/faculty/students'),
        platformApi.supportGet(selectedTid, '/faculty/slots'),
        platformApi.tenantBilling(selectedTid),
        platformApi.audit(80, selectedTid),
      ])
        .then(([d, st, sl, bil, aud]) => setSvData({ dashboard: d, students: st?.students || [], slots: sl?.slots || [], billing: bil, audit: aud?.audit || [] }))
        .catch((e) => flash(e.message, 'err'));
    }
  }, [user, tab, selectedTid]);

  if (booting) {
    return <div style={{ padding: 48, textAlign: 'center', color: '#64748b' }}>Loading Platform Console…</div>;
  }
  if (!user) {
    return <PlatformLogin onLogin={(u) => setUser(u)} />;
  }

  const activeTenant = tenants.find((t) => t.id === selectedTid);

  const handleCreateTenant = async (e) => {
    e.preventDefault();
    try {
      await platformApi.createTenant(newTenant);
      setNewTenant({ ...newTenant, slug: '', display_name: '' });
      await loadTenants();
      flash('College tenant provisioned.');
    } catch (ex) {
      flash(ex.message, 'err');
    }
  };

  const handleStatusChange = async (tid, status) => {
    try {
      await platformApi.updateTenant(tid, { status });
      await loadTenants();
      flash(`Tenant status set to ${status}.`);
    } catch (ex) {
      flash(ex.message, 'err');
    }
  };

  const handleCreateAdmin = async (e) => {
    e.preventDefault();
    if (!selectedTid) return;
    try {
      await platformApi.createAdmin(selectedTid, adminForm);
      setAdminForm({ email: '', full_name: '', password: '' });
      flash('College ADMIN created.');
    } catch (ex) {
      flash(ex.message, 'err');
    }
  };

  const handleSaveBranding = async (e) => {
    e.preventDefault();
    if (!selectedTid) return;
    try {
      const saved = await platformApi.updateBranding(selectedTid, brand);
      setBrand((prev) => ({ ...prev, ...saved }));
      flash(
        saved?.staged_notice
          ? `Saved! ${saved.staged_notice}`
          : 'Branding & login background saved (locked for college admins).'
      );
    } catch (ex) {
      flash(ex.message, 'err');
    }
  };

  const handleUpload = async (field, file, maxBytes) => {
    try {
      const url = await readFileAsDataUrl(file, maxBytes);
      setBrand((prev) => ({
        ...prev,
        [field]: url,
        ...(field === 'login_bg_url' ? { login_bg_mode: 'image' } : {}),
      }));
    } catch (ex) {
      flash(ex.message, 'err');
    }
  };

  const tabs = [
    { id: 'tenants', label: 'Tenants', icon: Building2 },
    { id: 'branding', label: 'Branding & Login BG', icon: Palette },
    { id: 'billing', label: 'Billing & Revenue', icon: CreditCard },
    { id: 'support', label: 'Support View (RO)', icon: Eye },
    { id: 'health', label: 'Health & Audit', icon: Activity },
  ];

  const activeCount = tenants.filter((t) => (t.effective_status || t.status) === 'ACTIVE').length;
  const sandboxCount = tenants.filter((t) => t.is_sandbox).length;
  const totalModules = entCatalog.length || 17;
  const activeTenantUrl = activeTenant ? buildTenantUrl(activeTenant.slug) : '';

  return (
    <div className="ep-plat-root">
      <header className="ep-plat-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <div style={{ width: 38, height: 38, borderRadius: 10, background: 'linear-gradient(135deg,#10b981,#0d9488)', display: 'flex', alignItems: 'center', justifyContent: 'center', boxShadow: '0 6px 16px rgba(16,185,129,0.38)' }}>
            <ShieldCheck size={22} color="#041310" strokeWidth={2.3} />
          </div>
          <div>
            <div style={{ fontWeight: 800, fontSize: '1.06rem', display: 'flex', alignItems: 'center', gap: 8, letterSpacing: '-0.015em' }}>
              ExamProctor
              <span style={{ fontSize: '0.64rem', fontWeight: 800, letterSpacing: '0.08em', textTransform: 'uppercase', padding: '2px 7px', borderRadius: 999, background: 'rgba(245,158,11,0.16)', color: '#fcd34d', border: '1px solid rgba(245,158,11,0.4)' }}>
                Founder Console
              </span>
            </div>
            <div style={{ fontSize: '0.74rem', color: '#94a3b8' }}>{user.email} · SUPER_ADMIN · Platform Plane</div>
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          {tenants.length > 0 && (
            <select value={selectedTid} onChange={(e) => setSelectedTid(e.target.value)} style={{ padding: '7px 11px', borderRadius: 9, border: '1px solid #334155', background: '#1e293b', color: '#fff', fontSize: '0.82rem', fontWeight: 600 }}>
              {tenants.map((t) => (
                <option key={t.id} value={t.id}>{t.display_name || t.slug} ({t.slug})</option>
              ))}
            </select>
          )}
          {activeTenantUrl && (
            <a href={activeTenantUrl} target="_blank" rel="noreferrer" style={{ ...btnGhost, background: 'rgba(37,99,235,0.2)', color: '#bfdbfe', borderColor: 'rgba(96,165,250,0.4)', textDecoration: 'none' }}>
              <ExternalLink size={13} /> Open Portal
            </a>
          )}
          <button type="button" onClick={() => { tokens.setFaculty(null); setUser(null); }} style={{ ...btnGhost, background: '#1e293b', color: '#f8fafc', borderColor: '#334155' }}>
            <LogOut size={14} /> Sign Out
          </button>
        </div>
      </header>

      <nav className="ep-plat-nav">
        {tabs.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            style={{
              padding: '13px 16px',
              border: 'none',
              borderBottom: tab === id ? '2.5px solid #0d9488' : '2.5px solid transparent',
              background: 'transparent',
              color: tab === id ? '#0f766e' : '#475569',
              fontWeight: tab === id ? 700 : 600,
              fontSize: '0.86rem',
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: 7,
              whiteSpace: 'nowrap',
            }}
          >
            <Icon size={15} /> {label}
          </button>
        ))}
      </nav>

      <main style={{ maxWidth: 1280, margin: '0 auto', padding: '22px 24px 36px' }}>
        {msg.text && (
          <div style={{ marginBottom: 16, padding: '11px 14px', borderRadius: 10, background: msg.type === 'err' ? '#fef2f2' : '#f0fdf4', color: msg.type === 'err' ? '#991b1b' : '#166534', border: `1px solid ${msg.type === 'err' ? '#fecaca' : '#bbf7d0'}`, fontSize: '0.86rem', fontWeight: 600, display: 'flex', alignItems: 'center', gap: 8 }}>
            {msg.type === 'err' ? <AlertCircle size={16} /> : <CheckCircle2 size={16} />}
            {msg.text}
          </div>
        )}

        <div className="ep-plat-kpi-grid">
          <div className="ep-plat-kpi">
            <div>
              <div className="ep-plat-kpi-lbl">Total Institutions</div>
              <div className="ep-plat-kpi-val">{tenants.length}</div>
            </div>
            <div className="ep-plat-kpi-icon" style={{ background: '#eff6ff', color: '#2563eb' }}><Building2 size={20} /></div>
          </div>
          <div className="ep-plat-kpi">
            <div>
              <div className="ep-plat-kpi-lbl">Active Tenants</div>
              <div className="ep-plat-kpi-val" style={{ color: '#15803d' }}>{activeCount}</div>
            </div>
            <div className="ep-plat-kpi-icon" style={{ background: '#f0fdf4', color: '#16a34a' }}><CheckCircle2 size={20} /></div>
          </div>
          <div className="ep-plat-kpi">
            <div>
              <div className="ep-plat-kpi-lbl">Sandbox / Demo</div>
              <div className="ep-plat-kpi-val" style={{ color: '#475569' }}>{sandboxCount}</div>
            </div>
            <div className="ep-plat-kpi-icon" style={{ background: '#f1f5f9', color: '#475569' }}><Sparkles size={20} /></div>
          </div>
          <div className="ep-plat-kpi">
            <div>
              <div className="ep-plat-kpi-lbl">Module Catalog</div>
              <div className="ep-plat-kpi-val" style={{ color: '#1d4ed8' }}>{totalModules}</div>
            </div>
            <div className="ep-plat-kpi-icon" style={{ background: '#eef2ff', color: '#4f46e5' }}><ShieldCheck size={20} /></div>
          </div>
        </div>

        {tab === 'tenants' && (
          <div>
            {editorMode === 'create' && (
              <TenantOnboardingEditor
                mode="create"
                catalog={entCatalog}
                presets={entPresets}
                onClose={() => setEditorMode(null)}
                onSave={async (payload) => {
                  const res = await platformApi.createTenant(payload);
                  await loadTenants();
                  if (res?.tenant?.id) setSelectedTid(res.tenant.id);
                  setEditorMode(null);
                  flash('Institution onboarded with profile & licensed modules.');
                }}
              />
            )}
            {editorMode === 'edit' && activeTenant && (
              <TenantOnboardingEditor
                key={activeTenant.id}
                mode="edit"
                initialTenant={activeTenant}
                catalog={entCatalog}
                presets={entPresets}
                onClose={() => setEditorMode(null)}
                onSave={async (payload) => {
                  await platformApi.updateTenant(activeTenant.id, payload);
                }}
                onSaveEntitlements={async (mods) => {
                  await platformApi.updateEntitlements(activeTenant.id, { entitlements: mods });
                  await loadTenants();
                  setEditorMode(null);
                  flash('Institution profile & licensed modules saved.');
                }}
              />
            )}
          <div className="ep-plat-main-grid">
            <section style={cardStyle}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 14, gap: 8, flexWrap: 'wrap' }}>
                <h2 style={{ margin: 0, fontSize: '1.05rem', fontWeight: 800 }}>Registered Institutions ({tenants.length})</h2>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button type="button" style={btnPrimary} onClick={() => setEditorMode('create')}><Plus size={13} /> Onboard College</button>
                  {activeTenant && <button type="button" style={btnGhost} onClick={() => setEditorMode('edit')}>Edit Profile &amp; Modules</button>}
                  <button type="button" style={btnGhost} onClick={loadTenants}><RefreshCw size={13} /> Refresh</button>
                </div>
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.84rem' }}>
                  <thead>
                    <tr style={{ textAlign: 'left', borderBottom: '1px solid #e2e8f0', color: '#64748b', fontSize: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.03em' }}>
                      <th style={thStyle}>Institution</th>
                      <th style={thStyle}>Portal Links (Port 80)</th>
                      <th style={thStyle}>Modules</th>
                      <th style={thStyle}>Rate</th>
                      <th style={thStyle}>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tenants.map((t) => {
                      const st = STATUS_COLORS[t.effective_status || t.status] || STATUS_COLORS.ACTIVE;
                      const ent = t.entitlements || {};
                      const modOn = entCatalog.length ? entCatalog.filter((m) => ent[m.key] !== false).length : Object.values(ent).filter(Boolean).length;
                      const pct = Math.round((modOn / Math.max(1, totalModules)) * 100);
                      const stuUrl = buildTenantUrl(t.slug);
                      const facUrl = buildTenantUrl(t.slug, '/faculty');
                      return (
                        <tr key={t.id} style={{ borderBottom: '1px solid #f1f5f9', background: t.id === selectedTid ? '#eff6ff' : 'transparent', cursor: 'pointer' }} onClick={() => setSelectedTid(t.id)}>
                          <td style={tdStyle}>
                            <div style={{ fontWeight: 700, color: '#0f172a' }}>{t.display_name || '(Default Fallback)'}</div>
                            <div style={{ marginTop: 2, display: 'flex', gap: 5, alignItems: 'center', flexWrap: 'wrap' }}>
                              <code style={{ fontSize: '0.72rem', color: '#475569', background: '#f1f5f9', padding: '1px 5px', borderRadius: 4 }}>{t.slug}</code>
                              {t.is_sandbox ? <span style={{ fontSize: '0.65rem', fontWeight: 700, background: '#e2e8f0', color: '#334155', padding: '1px 6px', borderRadius: 4 }}>SANDBOX</span> : null}
                              {t.contract_expired ? <span style={{ fontSize: '0.65rem', fontWeight: 700, background: '#fee2e2', color: '#991b1b', padding: '1px 6px', borderRadius: 4 }}>EXPIRED→RO</span> : null}
                            </div>
                          </td>
                          <td style={tdStyle} onClick={(e) => e.stopPropagation()}>
                            {stuUrl ? (
                              <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                                <a href={stuUrl} target="_blank" rel="noreferrer" className="ep-plat-link">Student <ExternalLink size={11} /></a>
                                <a href={facUrl} target="_blank" rel="noreferrer" className="ep-plat-link" style={{ color: '#475569' }}>Admin / Faculty <ExternalLink size={11} /></a>
                              </div>
                            ) : <span style={{ color: '#94a3b8', fontSize: '0.74rem' }}>Internal fallback</span>}
                          </td>
                          <td style={tdStyle}>
                            <div style={{ fontWeight: 700, fontSize: '0.78rem' }}>{modOn}/{totalModules}</div>
                            <div style={{ width: 64, height: 5, borderRadius: 99, background: '#e2e8f0', marginTop: 4, overflow: 'hidden' }}>
                              <div style={{ width: `${pct}%`, height: '100%', background: pct === 100 ? '#16a34a' : '#2563eb' }} />
                            </div>
                          </td>
                          <td style={tdStyle}>
                            <div style={{ fontWeight: 600 }}>₹{((t.unit_price_paise ?? 10000) / 100).toFixed(0)}</div>
                            <div style={{ fontSize: '0.7rem', color: '#64748b' }}>+ {((t.gst_rate_bps ?? 1800) / 100).toFixed(0)}% GST</div>
                          </td>
                          <td style={tdStyle}>
                            <select value={t.status} onClick={(e) => e.stopPropagation()} onChange={(e) => handleStatusChange(t.id, e.target.value)} style={{ background: st.bg, color: st.color, border: 'none', borderRadius: 999, padding: '4px 10px', fontWeight: 700, fontSize: '0.74rem', cursor: 'pointer' }}>
                              {['ACTIVE', 'GRACE', 'READ_ONLY', 'SUSPENDED'].map((s) => <option key={s} value={s}>{s}</option>)}
                            </select>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
              <form style={cardStyle} onSubmit={handleCreateTenant}>
                <h3 style={{ margin: '0 0 12px', fontSize: '0.98rem' }}><Plus size={15} /> Provision New College</h3>
                <label style={labelStyle}>Subdomain Slug <input required value={newTenant.slug} onChange={(e) => setNewTenant({ ...newTenant, slug: e.target.value.toLowerCase() })} style={inputStyle} placeholder="uai" /></label>
                <label style={labelStyle}>Display Name <input required value={newTenant.display_name} onChange={(e) => setNewTenant({ ...newTenant, display_name: e.target.value })} style={inputStyle} placeholder="College Alpha" /></label>
                <label style={labelStyle}>Active Semester <input required value={newTenant.active_semester_code} onChange={(e) => setNewTenant({ ...newTenant, active_semester_code: e.target.value })} style={inputStyle} /></label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.82rem', margin: '10px 0 14px' }}>
                  <input type="checkbox" checked={newTenant.is_sandbox} onChange={(e) => setNewTenant({ ...newTenant, is_sandbox: e.target.checked })} />
                  Sandbox / demo tenant (billing exempt)
                </label>
                <button type="submit" style={{ ...btnPrimary, width: '100%' }}>Create Tenant</button>
              </form>

              {activeTenant && (
                <form style={cardStyle} onSubmit={handleCreateAdmin}>
                  <h3 style={{ margin: '0 0 10px', fontSize: '0.98rem' }}>Bootstrap College ADMIN ({activeTenant.slug})</h3>
                  <label style={labelStyle}>Email <input type="email" required value={adminForm.email} onChange={(e) => setAdminForm({ ...adminForm, email: e.target.value })} style={inputStyle} placeholder="controller@college.edu" /></label>
                  <label style={labelStyle}>Full Name <input required value={adminForm.full_name} onChange={(e) => setAdminForm({ ...adminForm, full_name: e.target.value })} style={inputStyle} /></label>
                  <label style={labelStyle}>Initial Password <input type="password" required value={adminForm.password} onChange={(e) => setAdminForm({ ...adminForm, password: e.target.value })} style={inputStyle} /></label>
                  <button type="submit" style={{ ...btnPrimary, width: '100%', marginTop: 6 }}>Create College ADMIN</button>
                </form>
              )}
            </div>
          </div>
          </div>
        )}

        {tab === 'branding' && activeTenant && (
          <div style={{ display: 'grid', gridTemplateColumns: '1.3fr 1fr', gap: 20 }}>
            <form style={cardStyle} onSubmit={handleSaveBranding}>
              <h2 style={{ margin: '0 0 6px', fontSize: '1.05rem' }}>Branding Lockdown — {activeTenant.display_name}</h2>
              <p style={{ margin: '0 0 16px', fontSize: '0.82rem', color: '#64748b' }}>
                Exclusive founder controls. College administrators see these fields strictly read-only.
              </p>
              <label style={labelStyle}>Institution Name <input value={brand.display_name} onChange={(e) => setBrand({ ...brand, display_name: e.target.value })} style={inputStyle} /></label>
              <label style={labelStyle}>Portal Title <input value={brand.portal_title} onChange={(e) => setBrand({ ...brand, portal_title: e.target.value })} style={inputStyle} /></label>
              <label style={labelStyle}>Short Badge <input maxLength={16} value={brand.short_name} onChange={(e) => setBrand({ ...brand, short_name: e.target.value })} style={inputStyle} /></label>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginTop: 8 }}>
                <label style={labelStyle}>
                  Logo (PNG/JPEG/WebP or https://)
                  <div style={{ display: 'flex', gap: 6, marginTop: 5 }}>
                    <label style={btnGhost}>
                      <Upload size={13} /> Upload
                      <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => handleUpload('logo_url', e.target.files?.[0], 2_000_000)} />
                    </label>
                    <button type="button" style={btnGhost} onClick={() => setBrand({ ...brand, logo_url: '' })}>Clear</button>
                  </div>
                </label>
                <label style={labelStyle}>
                  Favicon (PNG/JPEG/WebP)
                  <div style={{ display: 'flex', gap: 6, marginTop: 5 }}>
                    <label style={btnGhost}>
                      <Upload size={13} /> Upload
                      <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => handleUpload('favicon_url', e.target.files?.[0], 400_000)} />
                    </label>
                    <button type="button" style={btnGhost} onClick={() => setBrand({ ...brand, favicon_url: '' })}>Clear</button>
                  </div>
                </label>
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginTop: 8 }}>
                <label style={labelStyle}>
                  Primary Theme Color
                  <input type="color" value={brand.theme_colors?.primary || '#1D4ED8'} onChange={(e) => setBrand({ ...brand, theme_colors: { ...brand.theme_colors, primary: e.target.value.toUpperCase() } })} style={{ display: 'block', width: '100%', height: 36, marginTop: 5, borderRadius: 6, border: '1px solid #cbd5e1' }} />
                </label>
                <label style={labelStyle}>
                  Accent Color
                  <input type="color" value={brand.theme_colors?.accent || '#0EA5E9'} onChange={(e) => setBrand({ ...brand, theme_colors: { ...brand.theme_colors, accent: e.target.value.toUpperCase() } })} style={{ display: 'block', width: '100%', height: 36, marginTop: 5, borderRadius: 6, border: '1px solid #cbd5e1' }} />
                </label>
              </div>

              <hr style={{ margin: '18px 0', border: 'none', borderTop: '1px solid #e2e8f0' }} />
              <h3 style={{ margin: '0 0 10px', fontSize: '0.96rem' }}>Login Background (Student &amp; Faculty)</h3>
              <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
                {['default', 'color', 'image'].map((m) => (
                  <button key={m} type="button" onClick={() => setBrand({ ...brand, login_bg_mode: m })} style={{ ...btnGhost, background: brand.login_bg_mode === m ? '#eff6ff' : '#fff', borderColor: brand.login_bg_mode === m ? '#1d4ed8' : '#cbd5e1', color: brand.login_bg_mode === m ? '#1d4ed8' : '#334155' }}>
                    {m === 'default' ? 'Default' : m === 'color' ? 'Color' : 'College Image'}
                  </button>
                ))}
                <button type="button" style={btnGhost} onClick={() => setBrand({ ...brand, login_bg_mode: 'default', login_bg_url: '', login_bg_color: '#0F172A' })}>
                  <RotateCcw size={13} /> Reset to Default
                </button>
              </div>

              {brand.login_bg_mode === 'color' && (
                <label style={labelStyle}>
                  Background Color (#RRGGBB)
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginTop: 5 }}>
                    <input type="color" value={brand.login_bg_color || '#0F172A'} onChange={(e) => setBrand({ ...brand, login_bg_color: e.target.value.toUpperCase() })} style={{ width: 52, height: 36 }} />
                    <input value={brand.login_bg_color} onChange={(e) => setBrand({ ...brand, login_bg_color: e.target.value })} style={{ ...inputStyle, marginTop: 0 }} placeholder="#0F172A" />
                  </div>
                </label>
              )}

              {brand.login_bg_mode === 'image' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                  <label style={btnGhost}>
                    <Upload size={13} /> Upload College Background (PNG/JPEG/WebP, &le; 2.8 MB)
                    <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => handleUpload('login_bg_url', e.target.files?.[0], 2_800_000)} />
                  </label>
                  <label style={labelStyle}>
                    Or paste HTTPS URL
                    <input value={brand.login_bg_url.startsWith('data:') ? '' : brand.login_bg_url} onChange={(e) => setBrand({ ...brand, login_bg_url: e.target.value })} style={inputStyle} placeholder="https://cdn.example.edu/campus.jpg" />
                  </label>
                </div>
              )}

              <button type="submit" style={{ ...btnPrimary, marginTop: 18 }}>Save Branding &amp; Login Background</button>
            </form>

            <section style={cardStyle}>
              <h3 style={{ margin: '0 0 12px', fontSize: '0.96rem' }}>Live Mini Login Preview</h3>
              <div style={{
                borderRadius: 12,
                overflow: 'hidden',
                border: '1px solid #e2e8f0',
                display: 'grid',
                gridTemplateColumns: '1.1fr 1fr',
                minHeight: 240,
              }}>
                <div style={{
                  padding: 18,
                  color: '#fff',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'center',
                  background: brand.login_bg_mode === 'image' && brand.login_bg_url
                    ? `linear-gradient(135deg, rgba(15,23,42,0.72), rgba(15,23,42,0.52)), url("${brand.login_bg_url}") center/cover no-repeat`
                    : brand.login_bg_mode === 'color' && brand.login_bg_color
                      ? `linear-gradient(145deg, ${brand.login_bg_color}, ${brand.login_bg_color}CC)`
                      : 'linear-gradient(135deg, #0f172a, #1e3a8a)',
                }}>
                  {brand.logo_url && <img src={brand.logo_url} alt="" style={{ width: 34, height: 34, borderRadius: 6, objectFit: 'contain', background: '#fff', padding: 2, marginBottom: 8 }} />}
                  <div style={{ fontWeight: 700, fontSize: '0.98rem' }}>{brand.display_name || activeTenant.display_name}</div>
                  <div style={{ fontSize: '0.74rem', opacity: 0.85, marginTop: 4 }}>{brand.portal_title}</div>
                </div>
                <div style={{ padding: 18, background: '#fff', display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 8 }}>
                  <div style={{ fontWeight: 700, fontSize: '0.9rem' }}>Sign in</div>
                  <div style={{ height: 26, background: '#f1f5f9', borderRadius: 6 }} />
                  <div style={{ height: 26, background: '#f1f5f9', borderRadius: 6 }} />
                  <div style={{ height: 28, background: brand.theme_colors?.primary || '#1d4ed8', borderRadius: 6 }} />
                </div>
              </div>
              <p style={{ fontSize: '0.76rem', color: '#64748b', marginTop: 10 }}>
                Mode: <b>{brand.login_bg_mode}</b> · SVG uploads are blocked for XSS safety.
              </p>
            </section>
          </div>
        )}

        {tab === 'billing' && (
          <section style={cardStyle}>
            <h2 style={{ margin: '0 0 14px', fontSize: '1.05rem' }}>Platform Revenue Summary (INR 100 + 18% GST / Active Student / Semester)</h2>
            {billing ? (
              <>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 12, marginBottom: 18 }}>
                  <div style={statBox}><span>Billable Students</span><b>{billing.total_billable_students}</b></div>
                  <div style={statBox}><span>Base Amount</span><b>₹{Number(billing.total_base_inr || 0).toFixed(2)}</b></div>
                  <div style={statBox}><span>GST (18%)</span><b>₹{Number(billing.total_gst_inr || 0).toFixed(2)}</b></div>
                  <div style={statBox}><span>Total Payable</span><b>₹{Number(billing.total_inr || 0).toFixed(2)}</b></div>
                </div>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.84rem' }}>
                  <thead>
                    <tr style={{ textAlign: 'left', borderBottom: '1px solid #e2e8f0', color: '#64748b' }}>
                      <th style={thStyle}>College</th>
                      <th style={thStyle}>Students</th>
                      <th style={thStyle}>Base (₹)</th>
                      <th style={thStyle}>GST (₹)</th>
                      <th style={thStyle}>Total (₹)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(billing.tenants || []).map((t) => (
                      <tr key={t.tenant_id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                        <td style={tdStyle}><b>{t.display_name}</b> <code>({t.slug})</code></td>
                        <td style={tdStyle}>{t.billable_students}</td>
                        <td style={tdStyle}>{Number(t.base_amount_inr || 0).toFixed(2)}</td>
                        <td style={tdStyle}>{Number(t.gst_amount_inr || 0).toFixed(2)}</td>
                        <td style={tdStyle}><b>{Number(t.total_amount_inr || 0).toFixed(2)}</b></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            ) : <div style={{ color: '#64748b' }}>Loading billing summary…</div>}
            {selectedTid && (
              <div style={{ marginTop: 22, paddingTop: 18, borderTop: '1px solid #e2e8f0' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                  <h3 style={{ margin: 0, fontSize: '0.96rem' }}>GST Invoices — {activeTenant?.display_name || selectedTid}</h3>
                  <button
                    type="button"
                    style={btnPrimary}
                    onClick={async () => {
                      try {
                        await platformApi.createInvoice(selectedTid, { semester_code: activeTenant?.active_semester_code });
                        const r = await platformApi.listInvoices(selectedTid);
                        setInvoices(r?.invoices || []);
                        flash('Draft GST invoice generated.');
                      } catch (ex) { flash(ex.message, 'err'); }
                    }}
                  >
                    + Generate Draft Invoice
                  </button>
                </div>
                {invoices.length === 0 ? (
                  <div style={{ color: '#64748b', fontSize: '0.84rem' }}>No invoices yet for this college.</div>
                ) : (
                  <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
                    <thead>
                      <tr style={{ textAlign: 'left', borderBottom: '1px solid #e2e8f0', color: '#64748b' }}>
                        <th style={thStyle}>Invoice #</th>
                        <th style={thStyle}>Sem / FY</th>
                        <th style={thStyle}>Status</th>
                        <th style={thStyle}>Split</th>
                        <th style={thStyle}>Total (₹)</th>
                        <th style={thStyle}>Actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {invoices.map((inv) => (
                        <tr key={inv.id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                          <td style={tdStyle}><code>{inv.invoice_number}</code></td>
                          <td style={tdStyle}>{inv.semester_code} · {inv.financial_year}</td>
                          <td style={tdStyle}><b>{inv.status}</b></td>
                          <td style={tdStyle}>{Number(inv.cgst_paise || 0) > 0 ? 'CGST+SGST' : 'IGST'}</td>
                          <td style={tdStyle}><b>₹{Number(inv.total_amount_inr || 0).toFixed(2)}</b></td>
                          <td style={{ ...tdStyle, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                            <button type="button" style={btnSm} onClick={() => platformApi.openInvoicePrint(inv.id).catch((e) => flash(e.message, 'err'))}>Print</button>
                            {inv.status === 'DRAFT' && (
                              <button type="button" style={btnSm} onClick={async () => { try { await platformApi.issueInvoice(inv.id); setInvoices((await platformApi.listInvoices(selectedTid))?.invoices || []); flash('Invoice issued.'); } catch (ex) { flash(ex.message, 'err'); } }}>Issue</button>
                            )}
                            {inv.status === 'ISSUED' && (
                              <button type="button" style={btnSm} onClick={() => setInvAction({ id: inv.id, mode: 'paid', value: '' })}>Mark Paid</button>
                            )}
                            {inv.status !== 'VOID' && (
                              <button type="button" style={btnSm} onClick={() => setInvAction({ id: inv.id, mode: 'void', value: '' })}>Void</button>
                            )}
                            {invAction.id === inv.id && (
                              <div style={{ display: 'flex', gap: 4, alignItems: 'center', marginTop: 4, width: '100%' }}>
                                <input
                                  type="text"
                                  placeholder={invAction.mode === 'paid' ? 'Payment ref (UTR/NEFT)' : 'Void reason (required)'}
                                  value={invAction.value}
                                  onChange={(e) => setInvAction((prev) => ({ ...prev, value: e.target.value }))}
                                  style={{ ...inputStyle, width: 160, marginTop: 0, padding: '3px 6px', fontSize: '0.75rem' }}
                                />
                                <button
                                  type="button"
                                  style={btnSm}
                                  onClick={async () => {
                                    try {
                                      if (invAction.mode === 'paid') {
                                        await platformApi.markInvoicePaid(inv.id, { payment_reference: invAction.value.trim() });
                                        flash('Invoice marked paid.');
                                      } else {
                                        if (!invAction.value.trim()) { flash('Void reason is required.', 'err'); return; }
                                        await platformApi.voidInvoice(inv.id, { void_reason: invAction.value.trim() });
                                        flash('Invoice voided.');
                                      }
                                      setInvAction({ id: '', mode: '', value: '' });
                                      setInvoices((await platformApi.listInvoices(selectedTid))?.invoices || []);
                                    } catch (ex) { flash(ex.message, 'err'); }
                                  }}
                                >
                                  Confirm
                                </button>
                                <button type="button" style={btnSm} onClick={() => setInvAction({ id: '', mode: '', value: '' })}>Cancel</button>
                              </div>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}
          </section>
        )}

        {tab === 'support' && activeTenant && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div style={{ background: '#fffbeb', border: '1px solid #fcd34d', color: '#92400e', borderRadius: 10, padding: '12px 16px', fontSize: '0.86rem', fontWeight: 600 }}>
              Read-Only Support View — Audited · Viewing <b>{activeTenant.display_name}</b> ({activeTenant.slug}). All mutations are disabled and every access is logged.
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
              <section style={cardStyle}>
                <h3 style={{ margin: '0 0 10px' }}>Exam Slots ({svData.slots.length})</h3>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: '0.84rem' }}>
                  {svData.slots.slice(0, 20).map((s) => (
                    <li key={s.id}><b>{s.exam_lab_id}</b> — {s.exam_title} ({s.status})</li>
                  ))}
                  {svData.slots.length === 0 && <li style={{ color: '#64748b' }}>No slots found.</li>}
                </ul>
              </section>
              <section style={cardStyle}>
                <h3 style={{ margin: '0 0 10px' }}>Student Directory ({svData.students.length})</h3>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: '0.84rem' }}>
                  {svData.students.slice(0, 20).map((s) => (
                    <li key={s.id || s.roll_number}><b>{s.roll_number}</b> — {s.full_name} ({s.year})</li>
                  ))}
                  {svData.students.length === 0 && <li style={{ color: '#64748b' }}>No students found.</li>}
                </ul>
              </section>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
              <section style={cardStyle}>
                <h3 style={{ margin: '0 0 10px' }}>Institutional Profile &amp; Billing Summary</h3>
                <div style={{ fontSize: '0.82rem', color: '#334155', lineHeight: 1.6 }}>
                  <div><b>Legal Name:</b> {activeTenant.legal_name || activeTenant.display_name || '—'}</div>
                  <div><b>GSTIN / State:</b> {activeTenant.gstin || '—'} ({activeTenant.state_code || '—'})</div>
                  <div><b>Contract:</b> {activeTenant.contract_start_date || '—'} → {activeTenant.contract_end_date || 'Open'} {activeTenant.contract_expired ? '(EXPIRED→RO)' : ''}</div>
                  <div><b>Primary Contact:</b> {activeTenant.primary_contact_name || '—'} · {activeTenant.primary_contact_email || '—'}</div>
                  {svData.billing && (
                    <div style={{ marginTop: 6 }}>
                      <b>Billing ({svData.billing.active_semester_code}):</b> {svData.billing.billable_students} students · ₹{Number(svData.billing.total_amount_inr || 0).toFixed(2)} incl. GST
                    </div>
                  )}
                </div>
              </section>
              <section style={cardStyle}>
                <h3 style={{ margin: '0 0 10px' }}>Recent Tenant &amp; Support Audit ({svData.audit.length})</h3>
                <ul style={{ margin: 0, paddingLeft: 18, fontSize: '0.78rem', maxHeight: 160, overflowY: 'auto' }}>
                  {svData.audit.slice(0, 20).map((a) => (
                    <li key={a.id}><b>{a.action}</b> by {a.actor} ({a.actor_role})</li>
                  ))}
                  {svData.audit.length === 0 && <li style={{ color: '#64748b' }}>No audit rows yet.</li>}
                </ul>
              </section>
            </div>
          </div>
        )}

        {tab === 'health' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {metrics && (
              <section style={cardStyle}>
                <h2 style={{ margin: '0 0 10px', fontSize: '1.05rem' }}>Live Platform Metrics (Zero PII)</h2>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 12 }}>
                  <div style={statBox}><span>HTTP Requests</span><b>{metrics.http?.requests_total ?? 0}</b></div>
                  <div style={statBox}><span>Avg / Max Latency</span><b>{metrics.http?.latency_ms_avg ?? 0} / {metrics.http?.latency_ms_max ?? 0} ms</b></div>
                  <div style={statBox}><span>Active WebSockets</span><b>{metrics.websockets?.total_ws ?? 0}</b></div>
                  <div style={statBox}><span>Dropped Events</span><b>{metrics.dropped_events ?? 0}</b></div>
                </div>
              </section>
            )}
            <section style={cardStyle}>
              <h2 style={{ margin: '0 0 10px', fontSize: '1.05rem' }}>Platform SUPER_ADMIN Accounts ({platAdmins.length})</h2>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem', marginBottom: 12 }}>
                <thead>
                  <tr style={{ textAlign: 'left', borderBottom: '1px solid #e2e8f0', color: '#64748b' }}>
                    <th style={thStyle}>Email</th>
                    <th style={thStyle}>Name</th>
                    <th style={thStyle}>Status</th>
                    <th style={thStyle}>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {platAdmins.map((pa) => (
                    <tr key={pa.id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                      <td style={tdStyle}>{pa.email}</td>
                      <td style={tdStyle}>{pa.full_name}</td>
                      <td style={tdStyle}>{pa.is_active ? 'ACTIVE' : 'DISABLED'}</td>
                      <td style={tdStyle}>
                        <button
                          type="button"
                          style={btnGhost}
                          onClick={async () => {
                            try {
                              await platformApi.updatePlatformAdmin(pa.id, { is_active: !pa.is_active });
                              const res = await platformApi.listPlatformAdmins();
                              setPlatAdmins(res?.admins || []);
                              flash('Platform admin updated.');
                            } catch (ex) {
                              flash(ex.message, 'err');
                            }
                          }}
                        >
                          {pa.is_active ? 'Deactivate' : 'Reactivate'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <form
                style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}
                onSubmit={async (e) => {
                  e.preventDefault();
                  try {
                    await platformApi.createPlatformAdmin(newPlatAdmin);
                    setNewPlatAdmin({ email: '', full_name: '', password: '' });
                    const res = await platformApi.listPlatformAdmins();
                    setPlatAdmins(res?.admins || []);
                    flash('Platform SUPER_ADMIN created.');
                  } catch (ex) {
                    flash(ex.message, 'err');
                  }
                }}
              >
                <input required type="email" placeholder="co-founder@domain.in" value={newPlatAdmin.email} onChange={(e) => setNewPlatAdmin({ ...newPlatAdmin, email: e.target.value })} style={{ ...inputStyle, flex: 1, minWidth: 180 }} />
                <input required placeholder="Full name" value={newPlatAdmin.full_name} onChange={(e) => setNewPlatAdmin({ ...newPlatAdmin, full_name: e.target.value })} style={{ ...inputStyle, flex: 1, minWidth: 160 }} />
                <input required type="password" placeholder="Strong password" value={newPlatAdmin.password} onChange={(e) => setNewPlatAdmin({ ...newPlatAdmin, password: e.target.value })} style={{ ...inputStyle, flex: 1, minWidth: 160 }} />
                <button type="submit" style={btnPrimary}>Add SUPER_ADMIN</button>
              </form>
            </section>
            <section style={cardStyle}>
              <h2 style={{ margin: '0 0 10px', fontSize: '1.05rem' }}>Platform Diagnostics</h2>
              <pre style={{ background: '#0f172a', color: '#e2e8f0', padding: 14, borderRadius: 8, fontSize: '0.8rem', overflowX: 'auto' }}>
                {JSON.stringify(health, null, 2)}
              </pre>
            </section>
            <section style={cardStyle}>
              <h2 style={{ margin: '0 0 10px', fontSize: '1.05rem' }}>Global Audit Trail &amp; Support View Log ({auditRows.length})</h2>
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.78rem' }}>
                <thead>
                  <tr style={{ textAlign: 'left', borderBottom: '1px solid #e2e8f0', color: '#64748b' }}>
                    <th style={thStyle}>Time</th>
                    <th style={thStyle}>Actor</th>
                    <th style={thStyle}>Role</th>
                    <th style={thStyle}>Action</th>
                    <th style={thStyle}>Tenant / Target</th>
                  </tr>
                </thead>
                <tbody>
                  {auditRows.slice(0, 100).map((a) => (
                    <tr key={a.id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                      <td style={tdStyle}>{String(a.created_at || '').slice(0, 19).replace('T', ' ')}</td>
                      <td style={tdStyle}>{a.actor}</td>
                      <td style={tdStyle}>{a.actor_role}</td>
                      <td style={tdStyle}><b>{a.action}</b></td>
                      <td style={tdStyle}>{a.support_view_tenant_id ? `SV:${a.support_view_tenant_id}` : (a.tenant_id || a.target || 'platform')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          </div>
        )}
      </main>
    </div>
  );
}

const cardStyle = {
  background: '#fff',
  borderRadius: 12,
  border: '1px solid #e2e8f0',
  padding: 20,
  boxShadow: '0 1px 3px rgba(15,23,42,0.04)',
};
const labelStyle = { display: 'block', marginBottom: 10, fontSize: '0.8rem', fontWeight: 600, color: '#334155' };
const thStyle = { padding: '8px 6px', fontWeight: 600 };
const tdStyle = { padding: '9px 6px', verticalAlign: 'middle' };
const statBox = { background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 10, padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: 4, fontSize: '0.8rem', color: '#475569' };
const btnSm = { border: '1px solid #cbd5e1', background: '#fff', color: '#0f172a', borderRadius: 6, padding: '3px 8px', fontSize: '0.76rem', fontWeight: 600, cursor: 'pointer' };
