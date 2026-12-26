import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Building2,
  CreditCard,
  ExternalLink,
  Eye,
  LayoutGrid,
  List,
  Palette,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Settings2,
  ShieldCheck,
  Sparkles,
  Upload,
  Users,
} from 'lucide-react';
import { platformApi } from '../../services/api';
import { Empty } from '../Faculty/common';
import CustomSelect from '../Common/CustomSelect';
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
import {
  DB_HEAVY_MODULES,
  STATUS_OPTS,
  STATUS_STYLE,
  badgeFontSize,
  buildLoginPreviewStyle,
  formatShortBadge,
  tenantHeading,
} from './platformUtils';

export default function CollegesHub({
  tenants = [],
  entCatalog = [],
  platConfig,
  viewMode = 'cards',
  setViewMode,
  selectedTid,
  setSelectedTid,
  workspaceOpen = false,
  setWorkspaceOpen,
  initialWorkspaceTab = 'overview',
  dupPairs = [],
  onRefreshTenants,
  onOpenAddWizard,
  onOpenEditModal,
  onStatusChange,
  onJumpToBilling,
  flash,
}) {
  const [collegeQ, setCollegeQ] = useState('');
  const [collegeStatus, setCollegeStatus] = useState('ALL');
  const [collegePlan, setCollegePlan] = useState('ALL');
  const [wsTab, setWsTab] = useState(initialWorkspaceTab);

  const activeTenant = useMemo(() => tenants.find((t) => t.id === selectedTid) || null, [tenants, selectedTid]);
  const totalModules = entCatalog.length || platConfig?.entitlement_count || 0;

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

  const [svData, setSvData] = useState({ slots: [], students: [], billing: null });
  const [svLoadedTid, setSvLoadedTid] = useState('');
  const [svError, setSvError] = useState('');
  const [stuPage, setStuPage] = useState(0);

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
  const [brandLoadedTid, setBrandLoadedTid] = useState('');
  const [brandSaving, setBrandSaving] = useState(false);
  const [brandError, setBrandError] = useState('');

  const [wsBilling, setWsBilling] = useState(null);
  const [wsInvoices, setWsInvoices] = useState([]);
  const [wsAdmins, setWsAdmins] = useState([]);
  const [wsMods, setWsMods] = useState(() => {
    const cur = {};
    const t = tenants.find((x) => x.id === selectedTid);
    entCatalog.forEach((m) => { cur[m.key] = (t?.entitlements || {})[m.key] !== false; });
    return cur;
  });
  const [modsSaving, setModsSaving] = useState(false);
  const [newAdmin, setNewAdmin] = useState({ full_name: '', email: '', password: '' });
  const [adminBusy, setAdminBusy] = useState(false);

  useEffect(() => {
    if (!workspaceOpen || !selectedTid) return undefined;
    let cancelled = false;
    if (wsTab === 'exams' && svLoadedTid !== selectedTid) {
      Promise.all([
        platformApi.supportGet(selectedTid, '/faculty/slots'),
        platformApi.supportGet(selectedTid, '/faculty/students'),
        platformApi.tenantBilling(selectedTid),
      ])
        .then(([sl, st, bil]) => {
          if (cancelled) return;
          setSvError('');
          setSvData({ slots: sl?.slots || [], students: st?.students || [], billing: bil });
          setSvLoadedTid(selectedTid);
          setStuPage(0);
        })
        .catch((e) => {
          if (!cancelled) {
            setSvError(e?.message || 'Failed to load read-only college data.');
            setSvLoadedTid(selectedTid);
          }
        });
    } else if (wsTab === 'branding' && brandLoadedTid !== selectedTid) {
      platformApi.getBranding(selectedTid)
        .then((b) => {
          if (cancelled) return;
          setBrandError('');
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
        })
        .catch((e) => {
          if (!cancelled) setBrandError(e?.message || 'Failed to load branding.');
        });
    } else if (wsTab === 'admins') {
      platformApi.listAdmins(selectedTid)
        .then((r) => { if (!cancelled) setWsAdmins(r?.admins || []); })
        .catch((e) => { if (!cancelled) flash(e?.message || 'Failed to load admins.', 'err'); });
    } else if (wsTab === 'billing') {
      Promise.all([
        platformApi.tenantBilling(selectedTid),
        platformApi.listInvoices(selectedTid),
      ])
        .then(([bil, inv]) => {
          if (cancelled) return;
          setWsBilling(bil);
          setWsInvoices(inv?.invoices || []);
        })
        .catch((e) => { if (!cancelled) flash(e?.message || 'Failed to load billing.', 'err'); });
    }
    return () => { cancelled = true; };
  }, [workspaceOpen, selectedTid, wsTab, svLoadedTid, brandLoadedTid, activeTenant, entCatalog, flash]);

  const dupBrandTenant = useMemo(
    () => findDuplicatePalette(brand.theme_colors, tenants, selectedTid),
    [brand.theme_colors, tenants, selectedTid]
  );

  const openWorkspace = (tid, tab = 'overview') => {
    setSelectedTid(tid);
    setWsTab(tab);
    setWorkspaceOpen(true);
  };

  const handleUpload = async (field, file, maxBytes) => {
    if (!file) return;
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

  const saveBranding = async (e) => {
    e.preventDefault();
    if (!selectedTid || brandLoadedTid !== selectedTid) return;
    setBrandSaving(true);
    try {
      const saved = await platformApi.updateBranding(selectedTid, brand);
      setBrand((prev) => ({ ...prev, ...saved }));
      await onRefreshTenants();
      flash(saved?.staged_notice ? `Saved! ${saved.staged_notice}` : 'College theme, logo & login background saved.');
    } catch (ex) {
      flash(ex.message, 'err');
    } finally {
      setBrandSaving(false);
    }
  };

  if (workspaceOpen && activeTenant) {
    const c = getTenantColors(activeTenant);
    const st = STATUS_STYLE[activeTenant.effective_status || activeTenant.status] || STATUS_STYLE.ACTIVE;
    const stuUrl = buildTenantUrl(activeTenant.slug);
    const facUrl = buildTenantUrl(activeTenant.slug, '/faculty');
    const heading = tenantHeading(activeTenant);
    const stuPageSize = 20;
    const pagedStudents = svData.students.slice(stuPage * stuPageSize, (stuPage + 1) * stuPageSize);

    return (
      <>
        <div className="f-page-head" style={{ alignItems: 'center' }}>
          <div>
            <button type="button" className="f-btn sm f-btn-ghost" style={{ marginBottom: 8, paddingLeft: 4 }} onClick={() => setWorkspaceOpen(false)}>
              <ArrowLeft size={14} /> Back to All Colleges
            </button>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
              {activeTenant.logo_url ? (
                <img src={activeTenant.logo_url} alt="" className="ep-college-logo" style={{ width: 42, height: 42 }} />
              ) : (
                <div className="ep-college-logo-ph" style={{ width: 42, height: 42, background: c.primary, fontSize: badgeFontSize(formatShortBadge(activeTenant.short_name, activeTenant.slug), 42) }}>
                  {formatShortBadge(activeTenant.short_name, activeTenant.slug)}
                </div>
              )}
              <div>
                <h1 style={{ margin: 0 }}>{heading}</h1>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginTop: 2 }}>
                  <code style={{ fontSize: '.76rem', background: '#f1f5f9', padding: '1px 6px', borderRadius: 4 }}>{activeTenant.slug}</code>
                  {activeTenant.slug === 'default' && <span className="f-sub">System default (fallback)</span>}
                  {activeTenant.is_sandbox && <span className="f-tag">SANDBOX</span>}
                  <CustomSelect
                    variant="pill"
                    ariaLabel="Change college status"
                    value={activeTenant.status}
                    options={STATUS_OPTS}
                    pillColors={st}
                    onChange={(v) => onStatusChange(activeTenant.id, v)}
                    align="left"
                  />
                </div>
              </div>
            </div>
          </div>
          <div className="f-btn-row">
            {stuUrl && (
              <a href={stuUrl} target="_blank" rel="noreferrer" className="f-btn sm">
                <ExternalLink size={13} /> Student Portal
              </a>
            )}
            {facUrl && (
              <a href={facUrl} target="_blank" rel="noreferrer" className="f-btn sm f-btn-primary">
                <ExternalLink size={13} /> Faculty / Admin
              </a>
            )}
          </div>
        </div>

        <div className="f-tabs" role="tablist" aria-label="College workspace tabs" style={{ marginBottom: 16 }}>
          <button type="button" role="tab" aria-selected={wsTab === 'overview'} className={wsTab === 'overview' ? 'on' : ''} onClick={() => setWsTab('overview')}>
            <Building2 size={14} /> Overview &amp; Details
          </button>
          <button type="button" role="tab" aria-selected={wsTab === 'exams'} className={wsTab === 'exams' ? 'on' : ''} onClick={() => setWsTab('exams')}>
            <Eye size={14} /> Exams &amp; Students (RO)
          </button>
          <button type="button" role="tab" aria-selected={wsTab === 'branding'} className={wsTab === 'branding' ? 'on' : ''} onClick={() => setWsTab('branding')}>
            <Palette size={14} /> Branding &amp; Theme
          </button>
          <button type="button" role="tab" aria-selected={wsTab === 'admins'} className={wsTab === 'admins' ? 'on' : ''} onClick={() => setWsTab('admins')}>
            <Users size={14} /> Admins &amp; Modules
          </button>
          <button type="button" role="tab" aria-selected={wsTab === 'billing'} className={wsTab === 'billing' ? 'on' : ''} onClick={() => setWsTab('billing')}>
            <CreditCard size={14} /> Billing
          </button>
        </div>

        {wsTab === 'overview' && (
          <section className="f-card">
            <div className="f-card-head">
              <h3>Institutional Profile &amp; Contract</h3>
              <button type="button" className="f-btn sm f-btn-primary" onClick={() => onOpenEditModal(activeTenant, 'identity')}>
                <Settings2 size={13} /> Edit Full Profile
              </button>
            </div>
            <div className="f-kv-grid">
              <div><span>Legal Name</span><b>{activeTenant.legal_name || heading}</b></div>
              <div><span>Institution Type</span><b>{activeTenant.institution_type || '—'}</b></div>
              <div><span>Custom Domain</span><b className="mono">{activeTenant.custom_domain || (activeTenant.slug === 'default' ? 'System default (fallback)' : '—')}</b></div>
              <div><span>GSTIN / State</span><b>{activeTenant.gstin || '—'}{activeTenant.state_code ? ` (${activeTenant.state_code})` : ''}</b></div>
              <div><span>Address</span><b>{[activeTenant.address_line1, activeTenant.city, activeTenant.state, activeTenant.postal_code].filter(Boolean).join(', ') || '—'}</b></div>
              <div><span>Primary Contact</span><b>{activeTenant.primary_contact_name || '—'}{activeTenant.primary_contact_email ? ` · ${activeTenant.primary_contact_email}` : ''}</b></div>
              <div><span>Plan &amp; Rate</span><b>{activeTenant.plan_type || 'PAYG'} · ₹{((activeTenant.unit_price_paise ?? 0) / 100).toFixed(0)} + {((activeTenant.gst_rate_bps ?? 0) / 100).toFixed(0)}% GST</b></div>
              <div><span>Quotas</span><b>Students {activeTenant.max_students ?? '∞'} · Faculty {activeTenant.max_faculty ?? '∞'} · Storage {activeTenant.max_storage_mb ? `${activeTenant.max_storage_mb} MB` : '∞'}</b></div>
              <div><span>Contract Window</span><b>{activeTenant.contract_start_date || '—'} → {activeTenant.contract_end_date || 'Open'}</b></div>
              <div><span>Semester</span><b>{activeTenant.active_semester_code || '—'}</b></div>
            </div>
          </section>
        )}

        {wsTab === 'exams' && (
          <>
            <div className="ep-warn-box" style={{ marginBottom: 14 }}>
              <ShieldCheck size={16} />
              <span><b>Read-Only Support View:</b> Viewing <b>{heading}</b> (<code>{activeTenant.slug}</code>). Mutations are blocked server-side and access is debounced once per 60s across workers.</span>
            </div>
            {svError && <div role="alert" className="f-alert" style={{ marginBottom: 14 }}>{svError}</div>}
            {svLoadedTid !== selectedTid ? (
              <div className="f-center-pad"><div className="spinner" /></div>
            ) : (
              <div className="f-two-col">
                <section className="f-card">
                  <div className="f-card-head"><h3>Exam Slots ({svData.slots.length})</h3></div>
                  {svData.slots.length === 0 ? <Empty text="No exam slots created yet." /> : (
                    <div className="f-table-wrap">
                      <table className="f-table">
                        <thead><tr><th>Lab ID</th><th>Title</th><th>Status</th></tr></thead>
                        <tbody>
                          {svData.slots.slice(0, 60).map((s) => (
                            <tr key={s.id}>
                              <td className="mono">{s.exam_lab_id}</td>
                              <td>{s.exam_title}</td>
                              <td><span className="f-tag">{s.status}</span></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
                <section className="f-card">
                  <div className="f-card-head">
                    <h3>Students ({svData.students.length})</h3>
                    {svData.students.length > stuPageSize && (
                      <div className="f-btn-row">
                        <button type="button" className="f-btn sm" disabled={stuPage === 0} onClick={() => setStuPage((p) => Math.max(0, p - 1))}>Prev</button>
                        <button type="button" className="f-btn sm" disabled={(stuPage + 1) * stuPageSize >= svData.students.length} onClick={() => setStuPage((p) => p + 1)}>Next</button>
                      </div>
                    )}
                  </div>
                  {svData.students.length === 0 ? <Empty text="No students enrolled yet." /> : (
                    <div className="f-table-wrap">
                      <table className="f-table">
                        <thead><tr><th>Roll</th><th>Name</th><th>Year</th></tr></thead>
                        <tbody>
                          {pagedStudents.map((s) => (
                            <tr key={s.id || s.roll_number}>
                              <td className="mono">{s.roll_number}</td>
                              <td>{s.full_name}</td>
                              <td>{s.year}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              </div>
            )}
          </>
        )}

        {wsTab === 'branding' && (
          <div className="ep-brand-editor-grid">
            <form className="f-card" onSubmit={saveBranding}>
              <div className="f-card-head">
                <h3><Palette size={16} /> Branding &amp; Theme — {heading}</h3>
                <button
                  type="button"
                  className="f-btn sm"
                  onClick={() => setBrand((p) => ({ ...p, theme_colors: pickUniquePalette(tenants, selectedTid) }))}
                >
                  <Sparkles size={12} /> Suggest Unique Palette
                </button>
              </div>
              {brandError && <div role="alert" className="f-alert" style={{ marginBottom: 10 }}>{brandError}</div>}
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
                  <span>Identical primary &amp; accent colors are already used by <b>{tenantHeading(dupBrandTenant)}</b>.</span>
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
                <div className="f-field" style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 10, background: '#f8fafc' }}>
                  <span><b>College Logo</b> (PNG/JPEG/WebP)</span>
                  <div className="f-sub" style={{ marginBottom: 6 }}>Shown on college login page, sidebar header, and gallery card.</div>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <label className="f-btn sm" style={{ cursor: 'pointer' }}>
                      <Upload size={13} /> Upload Logo
                      <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => { handleUpload('logo_url', e.target.files?.[0], Math.floor((platConfig?.max_logo_chars || 2_500_000) * 0.72)); e.target.value = ''; }} />
                    </label>
                    <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setBrand({ ...brand, logo_url: '' })}>Clear</button>
                  </div>
                </div>
                <div className="f-field" style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 10, background: '#f8fafc' }}>
                  <span><b>Browser Favicon</b> (PNG/JPEG/WebP)</span>
                  <div className="f-sub" style={{ marginBottom: 6 }}>Small square tab icon shown in browser tabs (32×32 or 64×64 recommended).</div>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <label className="f-btn sm" style={{ cursor: 'pointer' }}>
                      <Upload size={13} /> Upload Favicon
                      <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => { handleUpload('favicon_url', e.target.files?.[0], Math.floor((platConfig?.max_favicon_chars || 500_000) * 0.72)); e.target.value = ''; }} />
                    </label>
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
                    <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => { handleUpload('login_bg_url', e.target.files?.[0], 2_800_000); e.target.value = ''; }} />
                  </label>
                  <input className="f-input" placeholder="Or paste HTTPS campus image URL…" value={brand.login_bg_url.startsWith('data:') ? '' : brand.login_bg_url} onChange={(e) => setBrand({ ...brand, login_bg_url: e.target.value })} />
                </div>
              )}

              <button type="submit" disabled={brandSaving || brandLoadedTid !== selectedTid || Boolean(brandError)} className="f-btn f-btn-primary" style={{ marginTop: 8 }}>
                {brandSaving ? 'Saving…' : 'Save Branding & Theme'}
              </button>
            </form>

            <section className="f-card">
              <div className="f-card-head"><h3>Live College Portal Preview</h3></div>
              <div
                className="ep-mini-login"
                style={{
                  minHeight: 224,
                  borderRadius: 12,
                  overflow: 'hidden',
                  border: '1px solid #cbd5e1',
                  ...buildLoginPreviewStyle(
                    brand.theme_colors,
                    brand.login_bg_mode,
                    brand.login_bg_url,
                    brand.login_bg_color,
                    sanitizeCssUrl
                  ),
                }}
              >
                <div className="ep-mini-login-left" style={{ background: 'transparent' }}>
                  {brand.logo_url ? <img src={brand.logo_url} alt="" className="ep-mini-logo" /> : (
                    <div
                      className="ep-mini-logo-ph"
                      style={{
                        background: brand.theme_colors?.accent || '#38BDF8',
                        color: '#0f172a',
                        fontSize: badgeFontSize(formatShortBadge(brand.short_name, activeTenant.slug), 38),
                        minWidth: 42,
                        padding: '0 6px',
                      }}
                    >
                      {formatShortBadge(brand.short_name, activeTenant.slug)}
                    </div>
                  )}
                  <div className="ep-mini-name" style={{ textShadow: '0 1px 6px rgba(15,23,42,.35)' }}>{brand.display_name || heading}</div>
                  <div className="ep-mini-title" style={{ textShadow: '0 1px 4px rgba(15,23,42,.3)' }}>{brand.portal_title}</div>
                </div>
                <div className="ep-mini-login-right" style={{ background: '#ffffff', borderRadius: 10, margin: 14, padding: 14, boxShadow: '0 12px 26px -10px rgba(15,23,42,.18)' }}>
                  <div style={{ fontWeight: 800, fontSize: '.82rem', color: '#0f172a' }}>Sign in</div>
                  <div style={{ fontSize: '.62rem', color: brand.theme_colors?.primary_dark || '#1e40af', fontWeight: 700, textTransform: 'uppercase', marginTop: 4 }}>Email</div>
                  <div className="ep-mini-bar" />
                  <div style={{ fontSize: '.62rem', color: brand.theme_colors?.primary_dark || '#1e40af', fontWeight: 700, textTransform: 'uppercase', marginTop: 2 }}>Password</div>
                  <div className="ep-mini-bar" />
                  <div className="ep-mini-btn" style={{ background: `linear-gradient(135deg, ${brand.theme_colors?.primary || '#2563EB'}, ${brand.theme_colors?.primary_dark || '#1D4ED8'})` }}>Sign in →</div>
                </div>
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 10 }}>
                {[['Sidebar', brand.theme_colors?.sidebar_bg], ['Primary', brand.theme_colors?.primary], ['Primary Dark', brand.theme_colors?.primary_dark], ['Accent', brand.theme_colors?.accent]].map(([lbl, hex]) => (
                  <span key={lbl} style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: '.72rem', padding: '3px 8px', borderRadius: 6, border: '1px solid #e2e8f0', background: '#f8fafc', color: '#334155' }}>
                    <i style={{ width: 11, height: 11, borderRadius: 3, background: hex || '#2563EB', border: '1px solid rgba(15,23,42,.15)', display: 'inline-block' }} />
                    {lbl}: <code style={{ fontSize: '.7rem' }}>{hex || '—'}</code>
                  </span>
                ))}
              </div>
              <p className="f-sub" style={{ marginTop: 10 }}>
                Applies live to <code>{buildTenantUrl(activeTenant.slug) || `${activeTenant.slug}.${getBaseDomain()}`}</code>.
              </p>
            </section>
          </div>
        )}

        {wsTab === 'admins' && (
          <div className="f-two-col">
            <section className="f-card">
              <div className="f-card-head">
                <h3><Users size={16} /> College Admin Accounts ({wsAdmins.length})</h3>
                <button type="button" className="f-btn sm" onClick={() => onOpenEditModal(activeTenant, 'admins')}>Open Full Editor</button>
              </div>
              {wsAdmins.length === 0 ? <Empty text="No college ADMIN accounts yet." /> : (
                <div className="f-table-wrap" style={{ marginBottom: 14 }}>
                  <table className="f-table" style={{ tableLayout: 'fixed', width: '100%' }}>
                    <thead><tr><th style={{ width: '36%' }}>Email</th><th style={{ width: '28%' }}>Name</th><th style={{ width: '17%' }}>Status</th><th style={{ width: '19%' }}>Action</th></tr></thead>
                    <tbody>
                      {wsAdmins.map((ad) => (
                        <tr key={ad.id}>
                          <td className="mono" style={{ fontSize: '.78rem', wordBreak: 'break-all' }}>{ad.email}</td>
                          <td style={{ overflowWrap: 'anywhere' }}><b>{ad.full_name}</b></td>
                          <td><span className={`ep-status-pill ${ad.is_active ? 'active' : 'suspended'}`}>{ad.is_active ? 'ACTIVE' : 'DISABLED'}</span></td>
                          <td>
                            <button
                              type="button"
                              className="f-btn sm"
                              disabled={adminBusy}
                              onClick={async () => {
                                setAdminBusy(true);
                                try {
                                  await platformApi.updateAdmin(selectedTid, ad.id, { is_active: !ad.is_active });
                                  setWsAdmins((await platformApi.listAdmins(selectedTid))?.admins || []);
                                  await onRefreshTenants();
                                  flash('College admin updated.');
                                } catch (ex) { flash(ex.message, 'err'); } finally { setAdminBusy(false); }
                              }}
                            >
                              {ad.is_active ? 'Disable' : 'Enable'}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <form
                style={{ display: 'grid', gap: 8 }}
                onSubmit={async (e) => {
                  e.preventDefault();
                  setAdminBusy(true);
                  try {
                    await platformApi.createAdmin(selectedTid, { ...newAdmin });
                    setNewAdmin({ full_name: '', email: '', password: '' });
                    setWsAdmins((await platformApi.listAdmins(selectedTid))?.admins || []);
                    await onRefreshTenants();
                    flash('College admin created.');
                  } catch (ex) { flash(ex.message, 'err'); } finally { setAdminBusy(false); }
                }}
              >
                <div className="f-grid2">
                  <input required className="f-input sm" placeholder="Full name" aria-label="College admin full name" value={newAdmin.full_name} onChange={(e) => setNewAdmin((p) => ({ ...p, full_name: e.target.value }))} />
                  <input required type="email" className="f-input sm" placeholder="admin@college.edu" aria-label="College admin email" value={newAdmin.email} onChange={(e) => setNewAdmin((p) => ({ ...p, email: e.target.value }))} />
                </div>
                <div style={{ display: 'flex', gap: 8 }}>
                  <input required type="password" minLength={10} className="f-input sm" style={{ flex: 1 }} placeholder="Strong password (min 10 chars)" aria-label="College admin password" value={newAdmin.password} onChange={(e) => setNewAdmin((p) => ({ ...p, password: e.target.value }))} />
                  <button type="submit" disabled={adminBusy} className="f-btn sm f-btn-primary"><Plus size={13} /> Add Admin</button>
                </div>
              </form>
            </section>

            <section className="f-card">
              <div className="f-card-head">
                <h3>Module Entitlements ({Object.values(wsMods).filter(Boolean).length}/{totalModules})</h3>
                <button
                  type="button"
                  className="f-btn sm f-btn-primary"
                  disabled={modsSaving}
                  onClick={async () => {
                    setModsSaving(true);
                    try {
                      await platformApi.updateEntitlements(selectedTid, { entitlements: wsMods });
                      await onRefreshTenants();
                      flash('Module entitlements saved.');
                    } catch (ex) { flash(ex.message, 'err'); } finally { setModsSaving(false); }
                  }}
                >
                  {modsSaving ? 'Saving…' : 'Save Modules'}
                </button>
              </div>
              <div style={{ display: 'grid', gap: 6, maxHeight: 420, overflowY: 'auto', paddingRight: 4 }}>
                {entCatalog.map((m) => {
                  const isDbHeavy = DB_HEAVY_MODULES.has(m.key);
                  return (
                    <label
                      key={m.key}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 10,
                        padding: '7px 10px',
                        borderRadius: 8,
                        border: `1px solid ${isDbHeavy ? '#fde68a' : '#e2e8f0'}`,
                        background: isDbHeavy ? '#fffbeb' : '#ffffff',
                        cursor: 'pointer',
                      }}
                    >
                      <span style={{ fontSize: '.82rem', color: '#0f172a' }}>
                        <b>{m.label}</b>{' '}
                        {isDbHeavy && <span className="ep-sa-pill-badge" title="High DB storage usage; defaults OFF for new colleges">DB-Heavy Default OFF</span>}
                        <div className="f-sub">{m.group}</div>
                      </span>
                      <input
                        type="checkbox"
                        checked={Boolean(wsMods[m.key])}
                        onChange={(e) => setWsMods((p) => ({ ...p, [m.key]: e.target.checked }))}
                      />
                    </label>
                  );
                })}
              </div>
            </section>
          </div>
        )}

        {wsTab === 'billing' && (
          <section className="f-card">
            <div className="f-card-head">
              <h3><CreditCard size={16} /> Semester Ledger &amp; Invoices</h3>
              <button type="button" className="f-btn sm f-btn-primary" onClick={() => onJumpToBilling(activeTenant.id)}>
                Open Full Billing &amp; Invoices <ArrowRight size={13} />
              </button>
            </div>
            {wsBilling && (
              <div className="f-kv-grid" style={{ marginBottom: 14 }}>
                <div><span>Semester</span><b>{wsBilling.active_semester_code || activeTenant.active_semester_code}</b></div>
                <div><span>Billable Students</span><b>{wsBilling.billable_students ?? 0}</b></div>
                <div><span>Base Amount</span><b>₹{Number(wsBilling.base_amount_inr || 0).toFixed(2)}</b></div>
                <div><span>Total incl. GST</span><b>₹{Number(wsBilling.total_amount_inr || 0).toFixed(2)}</b></div>
              </div>
            )}
            {wsInvoices.length === 0 ? <Empty text="No invoices generated for this college yet." /> : (
              <div className="f-table-wrap">
                <table className="f-table">
                  <thead><tr><th>Invoice #</th><th>Semester</th><th>Status</th><th>Total (₹)</th></tr></thead>
                  <tbody>
                    {wsInvoices.map((inv) => (
                      <tr key={inv.id}>
                        <td className="mono">{inv.invoice_number}</td>
                        <td>{inv.semester_code}</td>
                        <td><span className="f-tag">{inv.status}</span></td>
                        <td><b>₹{Number(inv.total_amount_inr || 0).toFixed(2)}</b></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}
      </>
    );
  }

  return (
    <>
      <div className="f-page-head">
        <div>
          <h1>Colleges Hub</h1>
          <p>Browse college portals as square logo cards, compare brand themes, or open any college workspace for read-only support, branding, admins, modules, and billing.</p>
        </div>
        <div className="f-btn-row">
          <button type="button" className="f-btn" onClick={onRefreshTenants}><RefreshCw size={14} /> Refresh</button>
          <button type="button" className="f-btn f-btn-primary" onClick={onOpenAddWizard}><Plus size={15} /> Add College</button>
        </div>
      </div>

      <div className="f-toolbar" style={{ flexWrap: 'wrap', gap: 10 }}>
        <div className="f-toolbar-left" style={{ flexWrap: 'wrap' }}>
          <div className="f-search">
            <Search size={15} />
            <input aria-label="Search colleges" placeholder="Search college name, slug, city…" value={collegeQ} onChange={(e) => setCollegeQ(e.target.value)} />
          </div>
          <div style={{ width: 155 }}>
            <CustomSelect
              value={collegeStatus}
              ariaLabel="Filter colleges by status"
              onChange={setCollegeStatus}
              options={[{ value: 'ALL', label: 'All Statuses' }, ...STATUS_OPTS]}
            />
          </div>
          <div style={{ width: 150 }}>
            <CustomSelect
              value={collegePlan}
              ariaLabel="Filter colleges by plan"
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
          <span className="f-muted" style={{ fontSize: '.82rem' }}>{filteredTenants.length} {filteredTenants.length === 1 ? 'college' : 'colleges'}</span>
          <div className="f-segment" role="group" aria-label="Colleges view mode">
            <button type="button" className={viewMode === 'cards' ? 'on' : ''} onClick={() => setViewMode('cards')}>
              <LayoutGrid size={14} style={{ verticalAlign: -2 }} /> Cards
            </button>
            <button type="button" className={viewMode === 'table' ? 'on' : ''} onClick={() => setViewMode('table')}>
              <List size={14} style={{ verticalAlign: -2 }} /> Table
            </button>
            <button type="button" className={viewMode === 'themes' ? 'on' : ''} onClick={() => setViewMode('themes')}>
              <Palette size={14} style={{ verticalAlign: -2 }} /> Compare Themes
            </button>
          </div>
        </div>
      </div>

      {filteredTenants.length === 0 ? (
        <section className="f-card"><Empty text="No colleges match your filters." /></section>
      ) : viewMode === 'cards' ? (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 270px))',
            gap: 16,
          }}
        >
          {filteredTenants.map((t) => {
            const c = getTenantColors(t);
            const st = STATUS_STYLE[t.effective_status || t.status] || STATUS_STYLE.ACTIVE;
            const heading = tenantHeading(t);
            const hasLogo = Boolean(t.logo_url);
            return (
              <article
                key={t.id}
                style={{
                  position: 'relative',
                  aspectRatio: '1 / 1',
                  borderRadius: 16,
                  overflow: 'hidden',
                  background: hasLogo ? '#0f172a' : `linear-gradient(145deg, ${c.sidebar_bg}, ${c.primary_dark || c.primary}, ${c.primary})`,
                  border: '1px solid rgba(15,23,42,.12)',
                  boxShadow: '0 8px 24px -10px rgba(15,23,42,.2)',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'flex-end',
                }}
              >
                <button
                  type="button"
                  aria-label={`Open ${heading} workspace`}
                  onClick={() => openWorkspace(t.id, 'overview')}
                  style={{
                    position: 'absolute',
                    inset: 0,
                    width: '100%',
                    height: '100%',
                    padding: 0,
                    border: 'none',
                    background: 'transparent',
                    cursor: 'pointer',
                    zIndex: 1,
                  }}
                />
                {hasLogo ? (
                  <div
                    style={{
                      position: 'absolute',
                      top: 44,
                      left: 20,
                      right: 20,
                      bottom: 92,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      pointerEvents: 'none',
                    }}
                  >
                    <img
                      src={t.logo_url}
                      alt={`${heading} logo`}
                      style={{
                        maxWidth: '100%',
                        maxHeight: '100%',
                        objectFit: 'contain',
                        background: '#ffffff',
                        borderRadius: 12,
                        padding: '10px 14px',
                        boxShadow: '0 8px 20px -8px rgba(15, 23, 42, 0.32)',
                      }}
                    />
                  </div>
                ) : (
                  <div
                    style={{
                      position: 'absolute',
                      inset: 0,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      paddingBottom: 42,
                      fontSize: '2.5rem',
                      fontWeight: 900,
                      letterSpacing: '-0.03em',
                      color: 'rgba(255,255,255,0.92)',
                      pointerEvents: 'none',
                    }}
                  >
                    {formatShortBadge(t.short_name, t.slug)}
                  </div>
                )}

                <div
                  style={{ position: 'absolute', top: 10, right: 10, zIndex: 3 }}
                  onClick={(e) => e.stopPropagation()}
                >
                  <CustomSelect
                    variant="pill"
                    ariaLabel={`Status for ${heading}`}
                    value={t.status}
                    options={STATUS_OPTS}
                    pillColors={st}
                    onChange={(v) => onStatusChange(t.id, v)}
                    align="right"
                  />
                </div>

                <div
                  style={{
                    position: 'relative',
                    zIndex: 2,
                    padding: '44px 14px 14px',
                    background: 'linear-gradient(180deg, rgba(15,23,42,0) 0%, rgba(15,23,42,0.82) 56%, rgba(15,23,42,0.94) 100%)',
                    color: '#ffffff',
                    pointerEvents: 'none',
                  }}
                >
                  <div style={{ fontWeight: 800, fontSize: '1rem', lineHeight: 1.25 }}>{heading}</div>
                  <div style={{ fontSize: '.75rem', color: '#cbd5e1', marginTop: 2 }}>
                    {t.slug === 'default' ? 'System default (fallback)' : t.slug}
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 10, flexWrap: 'wrap' }}>
                    <span style={{ fontSize: '.7rem', fontWeight: 700, padding: '2px 7px', borderRadius: 999, background: 'rgba(255,255,255,.16)', color: '#fff' }}>
                      {t.slot_count ?? 0} {(t.slot_count ?? 0) === 1 ? 'slot' : 'slots'}
                    </span>
                    <span style={{ fontSize: '.7rem', fontWeight: 700, padding: '2px 7px', borderRadius: 999, background: 'rgba(255,255,255,.16)', color: '#fff' }}>
                      {t.student_count ?? 0} {(t.student_count ?? 0) === 1 ? 'student' : 'students'}
                    </span>
                    <span style={{ marginLeft: 'auto', display: 'inline-flex', borderRadius: 4, overflow: 'hidden', border: '1px solid rgba(255,255,255,.35)' }} title={`Primary ${c.primary} · Accent ${c.accent}`}>
                      <span style={{ width: 9, height: 13, background: c.sidebar_bg }} />
                      <span style={{ width: 9, height: 13, background: c.primary }} />
                      <span style={{ width: 9, height: 13, background: c.accent }} />
                    </span>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      ) : viewMode === 'themes' ? (
        <>
          {dupPairs.length > 0 && (
            <div className="ep-warn-box" style={{ marginBottom: 14 }}>
              <AlertTriangle size={16} />
              <span><b>{dupPairs.length}</b> duplicate theme palette group(s) detected. Give each college a distinct primary &amp; accent pair.</span>
            </div>
          )}
          <div className="ep-theme-gallery">
            {filteredTenants.map((t) => {
              const c = getTenantColors(t);
              const heading = tenantHeading(t);
              const isDup = dupPairs.some((grp) => grp.some((x) => x.id === t.id));
              return (
                <button
                  key={t.id}
                  type="button"
                  className="ep-theme-tile"
                  onClick={() => openWorkspace(t.id, 'branding')}
                >
                  <div className="ep-theme-tile-banner" style={{ background: `linear-gradient(135deg, ${c.sidebar_bg}, ${c.primary})` }}>
                    <span style={{ fontSize: '.72rem', fontWeight: 800, background: 'rgba(0,0,0,.38)', color: '#fff', padding: '2px 8px', borderRadius: 999 }}>
                      {formatShortBadge(t.short_name, t.slug)}
                    </span>
                    <span style={{ width: 15, height: 15, borderRadius: '50%', background: c.accent, border: '2px solid rgba(255,255,255,.8)' }} />
                  </div>
                  <div className="ep-theme-tile-body">
                    <div style={{ fontWeight: 800, color: '#0f172a', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{heading}</div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 6, gap: 6 }}>
                      <span className="mono f-sub">{c.primary}</span>
                      {isDup ? <span className="ep-palette-used">Duplicate</span> : <span className="f-sub">Unique</span>}
                    </div>
                    <div style={{ display: 'flex', gap: 4, marginTop: 8 }}>
                      <span style={{ flex: 1, height: 8, borderRadius: 4, background: c.sidebar_bg }} title={`Sidebar ${c.sidebar_bg}`} />
                      <span style={{ flex: 1, height: 8, borderRadius: 4, background: c.primary }} title={`Primary ${c.primary}`} />
                      <span style={{ flex: 1, height: 8, borderRadius: 4, background: c.accent }} title={`Accent ${c.accent}`} />
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </>
      ) : (
        <section className="f-card">
          <div className="f-table-wrap">
            <table className="f-table">
              <thead>
                <tr>
                  <th>College</th>
                  <th>Subdomain URLs</th>
                  <th>Theme Colors</th>
                  <th>Modules</th>
                  <th>Rate</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredTenants.map((t) => {
                  const c = getTenantColors(t);
                  const st = STATUS_STYLE[t.effective_status || t.status] || STATUS_STYLE.ACTIVE;
                  const modOn = entCatalog.length ? entCatalog.filter((m) => (t.entitlements || {})[m.key] !== false).length : 0;
                  const pct = Math.round((modOn / Math.max(1, totalModules)) * 100);
                  const stuUrl = buildTenantUrl(t.slug);
                  const facUrl = buildTenantUrl(t.slug, '/faculty');
                  const heading = tenantHeading(t);
                  return (
                    <tr key={t.id} className="clickable" style={{ minHeight: 62 }} onClick={() => openWorkspace(t.id, 'overview')}>
                      <td style={{ paddingTop: 14, paddingBottom: 14 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                          {t.logo_url ? <img src={t.logo_url} alt="" className="ep-college-logo" style={{ width: 34, height: 34 }} /> : (
                            <div className="ep-college-logo-ph" style={{ width: 34, height: 34, background: c.primary, fontSize: badgeFontSize(formatShortBadge(t.short_name, t.slug), 34) }}>{formatShortBadge(t.short_name, t.slug)}</div>
                          )}
                          <div>
                            <div style={{ fontWeight: 700, color: '#0f172a' }}>{heading}</div>
                            <div style={{ display: 'flex', gap: 5, alignItems: 'center', marginTop: 2, flexWrap: 'wrap' }}>
                              <code style={{ fontSize: '.71rem', background: '#f1f5f9', padding: '1px 5px', borderRadius: 4 }}>{t.slug}</code>
                              {t.is_sandbox && <span className="f-tag">SANDBOX</span>}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td onClick={(e) => e.stopPropagation()} style={{ paddingTop: 14, paddingBottom: 14 }}>
                        {t.slug === 'default' && !stuUrl ? (
                          <span className="f-sub">System default (fallback)</span>
                        ) : stuUrl ? (
                          <div style={{ display: 'grid', gap: 2 }}>
                            <a href={stuUrl} target="_blank" rel="noreferrer" className="f-link" style={{ fontSize: '.78rem', minHeight: 24, display: 'inline-flex', alignItems: 'center', gap: 3 }}>Student <ExternalLink size={11} /></a>
                            <a href={facUrl} target="_blank" rel="noreferrer" className="f-sub" style={{ color: '#475569', textDecoration: 'none', minHeight: 24, display: 'inline-flex', alignItems: 'center' }}>Admin / Faculty ↗</a>
                          </div>
                        ) : (
                          <span className="f-sub">{t.slug === 'default' ? 'System default (fallback)' : '—'}</span>
                        )}
                      </td>
                      <td style={{ paddingTop: 14, paddingBottom: 14 }}>
                        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                          <div style={{ display: 'inline-flex', borderRadius: 5, overflow: 'hidden', border: '1px solid rgba(15,23,42,.12)' }}>
                            <span style={{ width: 11, height: 17, background: c.sidebar_bg }} />
                            <span style={{ width: 11, height: 17, background: c.primary }} />
                            <span style={{ width: 11, height: 17, background: c.accent }} />
                          </div>
                          <span className="mono" style={{ fontSize: '.7rem', color: '#475569' }}>{c.primary}</span>
                        </div>
                      </td>
                      <td style={{ paddingTop: 14, paddingBottom: 14 }}>
                        <div style={{ fontWeight: 700, fontSize: '.78rem' }}>{modOn}/{totalModules}</div>
                        <div style={{ width: 62, height: 5, borderRadius: 99, background: '#e2e8f0', marginTop: 4, overflow: 'hidden' }}>
                          <div style={{ width: `${pct}%`, height: '100%', background: c.primary }} />
                        </div>
                      </td>
                      <td style={{ paddingTop: 14, paddingBottom: 14 }}>
                        <b>₹{((t.unit_price_paise ?? 0) / 100).toFixed(0)}</b>
                        <div className="f-sub">+ {((t.gst_rate_bps ?? 0) / 100).toFixed(0)}% GST</div>
                      </td>
                      <td onClick={(e) => e.stopPropagation()} style={{ paddingTop: 14, paddingBottom: 14 }}>
                        <CustomSelect
                          variant="pill"
                          ariaLabel={`Status for ${heading}`}
                          value={t.status}
                          options={STATUS_OPTS}
                          pillColors={st}
                          onChange={(v) => onStatusChange(t.id, v)}
                          align="right"
                        />
                      </td>
                      <td onClick={(e) => e.stopPropagation()} style={{ paddingTop: 14, paddingBottom: 14 }}>
                        <div className="f-btn-row">
                          <button type="button" className="f-btn sm f-btn-primary" onClick={() => openWorkspace(t.id, 'overview')}>
                            Open
                          </button>
                          <button type="button" className="f-btn sm" title="Branding & Theme" onClick={() => openWorkspace(t.id, 'branding')}>
                            <Palette size={13} />
                          </button>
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
  );
}
