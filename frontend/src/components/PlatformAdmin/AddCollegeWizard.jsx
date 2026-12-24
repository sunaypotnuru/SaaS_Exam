import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Building2,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  Eye,
  EyeOff,
  Image as ImageIcon,
  KeyRound,
  Palette,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Upload,
  UserPlus,
  X,
} from 'lucide-react';
import CustomSelect from '../Common/CustomSelect';
import { platformApi } from '../../services/api';
import {
  COLLEGE_PALETTES,
  buildTenantUrl,
  findDuplicatePalette,
  generateStrongPassword,
  getBaseDomain,
  isValidGstinChecksum,
  pickUniquePalette,
  readFileAsDataUrl,
  sanitizeCssUrl,
  slugIsValid,
  suggestShortName,
  suggestSlugFromName,
} from './themePalettes';
import { badgeFontSize, buildLoginPreviewStyle, formatShortBadge } from './platformUtils';

const INSTITUTION_TYPES = [
  { value: '', label: 'Select institution type…' },
  { value: 'UNIVERSITY', label: 'University', sub: 'State, Private, Deemed, or Central' },
  { value: 'AUTONOMOUS_COLLEGE', label: 'Autonomous College', sub: 'Independent exams & grading' },
  { value: 'AFFILIATED_COLLEGE', label: 'Affiliated College', sub: 'Affiliated to a parent university' },
  { value: 'INSTITUTE', label: 'Institute / Polytechnic', sub: 'Standalone technical institute' },
  { value: 'COACHING', label: 'Training / Coaching Center', sub: 'Competitive & skill tests' },
  { value: 'OTHER', label: 'Other Institution' },
];

const PLAN_OPTIONS = [
  { value: 'PAYG', label: 'PAYG — Pay-As-You-Go', sub: 'Billed per active student per semester' },
  { value: 'SEAT_PACK', label: 'SEAT_PACK — Prepaid Quota', sub: 'Fixed prepaid student seat allocation' },
];

const STEPS = [
  { id: 0, label: 'Identity & Domain', icon: Building2 },
  { id: 1, label: 'Branding & Theme', icon: Palette },
  { id: 2, label: 'College Admin', icon: UserPlus },
  { id: 3, label: 'Plan & Modules', icon: SlidersHorizontal },
];

export default function AddCollegeWizard({
  tenants = [],
  catalog = [],
  presets = {},
  platformConfig = null,
  onClose,
  onCreated,
}) {
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  const [showMoreProfile, setShowMoreProfile] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const [skipAdmin, setSkipAdmin] = useState(false);
  const [slugTouched, setSlugTouched] = useState(false);
  const [shortTouched, setShortTouched] = useState(false);
  const [copiedKey, setCopiedKey] = useState('');
  const [createdTenant, setCreatedTenant] = useState(null);
  const [createdAdmin, setCreatedAdmin] = useState(null);
  const [done, setDone] = useState(false);

  const initialPalette = useMemo(() => pickUniquePalette(tenants), [tenants]);

  const [identity, setIdentity] = useState({
    display_name: '',
    short_name: '',
    portal_title: 'Online Examination System',
    slug: '',
    institution_type: 'UNIVERSITY',
    legal_name: '',
    affiliation_body: '',
    affiliation_code: '',
    website_url: '',
    city: '',
    state: '',
    state_code: '',
    postal_code: '',
    gstin: '',
    primary_contact_name: '',
    primary_contact_email: '',
    primary_contact_phone: '',
  });

  const [brand, setBrand] = useState({
    logo_url: '',
    favicon_url: '',
    theme_colors: { ...initialPalette },
    login_bg_mode: 'default',
    login_bg_url: '',
    login_bg_color: initialPalette.sidebar_bg,
  });

  const [admin, setAdmin] = useState({
    full_name: '',
    email: '',
    department: platformConfig?.default_department || 'Administration',
    designation: 'College Exam Administrator',
    password: '',
  });

  const [plan, setPlan] = useState({
    active_semester_code: platformConfig?.default_semester_code || '2026-ODD',
    plan_type: 'PAYG',
    unit_price_inr: platformConfig?.default_unit_price_paise != null ? String(Math.round(Number(platformConfig.default_unit_price_paise) / 100)) : '100',
    gst_rate_pct: platformConfig?.default_gst_rate_bps != null ? String(Number(platformConfig.default_gst_rate_bps) / 100) : '18',
    seat_quota: '',
    max_students: '',
    max_faculty: '',
    max_concurrent_candidates: '',
    max_storage_mb: platformConfig?.default_max_storage_mb != null ? String(platformConfig.default_max_storage_mb) : '',
    contract_start_date: '',
    contract_end_date: '',
    auto_expire_to_read_only: false,
    is_sandbox: false,
  });

  const defaultFalseSet = useMemo(
    () => new Set(platformConfig?.new_tenant_default_false_keys || ['camera_proctoring', 'code_history_snapshots', 'student_avatars', 'store_info_telemetry']),
    [platformConfig?.new_tenant_default_false_keys]
  );

  const [modsOverride, setModsOverride] = useState(null);
  const mods = useMemo(() => {
    if (modsOverride) return modsOverride;
    const out = {};
    catalog.forEach((m) => {
      out[m.key] = !defaultFalseSet.has(m.key);
    });
    return out;
  }, [modsOverride, catalog, defaultFalseSet]);
  const setMods = (updater) => {
    setModsOverride((prev) => {
      const base = prev || mods;
      return typeof updater === 'function' ? updater(base) : updater;
    });
  };

  const baseDomain = getBaseDomain();
  const previewStudentUrl = identity.slug ? buildTenantUrl(identity.slug) : '';
  const previewFacultyUrl = identity.slug ? buildTenantUrl(identity.slug, '/faculty') : '';
  const dupPaletteTenant = useMemo(
    () => findDuplicatePalette(brand.theme_colors, tenants),
    [brand.theme_colors, tenants]
  );
  const slugConflict = useMemo(
    () => tenants.find((t) => (t.slug || '').toLowerCase() === identity.slug.trim().toLowerCase()) || null,
    [tenants, identity.slug]
  );
  const gstCheck = useMemo(() => isValidGstinChecksum(identity.gstin), [identity.gstin]);
  const enabledCount = catalog.filter((m) => mods[m.key]).length;
  const groups = useMemo(() => Array.from(new Set(catalog.map((m) => m.group))), [catalog]);

  const copy = (k, val) => {
    try {
      navigator.clipboard?.writeText(String(val));
      setCopiedKey(k);
      setTimeout(() => setCopiedKey(''), 1800);
    } catch {
      /* ignore */
    }
  };

  const handleNameChange = (val) => {
    setIdentity((p) => ({
      ...p,
      display_name: val,
      slug: slugTouched ? p.slug : suggestSlugFromName(val),
      short_name: shortTouched ? p.short_name : suggestShortName(val),
    }));
  };

  const handleImageUpload = async (field, file, maxBytes) => {
    setErr('');
    const maxEncoded = field === 'favicon_url' ? 500_000 : (field === 'login_bg_url' ? 4_000_000 : 2_500_000);
    try {
      const dataUrl = await readFileAsDataUrl(file, maxBytes, maxEncoded);
      setBrand((p) => ({
        ...p,
        [field]: dataUrl,
        ...(field === 'login_bg_url' ? { login_bg_mode: 'image' } : {}),
      }));
    } catch (ex) {
      setErr(ex.message || 'Image upload failed.');
    }
  };

  const validateStep = (idx) => {
    setErr('');
    if (idx === 0) {
      if (!identity.display_name.trim()) return 'College name is required.';
      if (!slugIsValid(identity.slug)) {
        return 'Subdomain slug must be 2–63 lowercase letters, digits, or hyphens (and not reserved like admin, www, api).';
      }
      if (slugConflict) return `Subdomain '${identity.slug}' is already used by ${slugConflict.display_name || slugConflict.slug}.`;
      if (!gstCheck.empty && !gstCheck.valid) return gstCheck.reason;
    } else if (idx === 1) {
      if (brand.login_bg_mode === 'image' && !brand.login_bg_url.trim()) {
        return 'Upload a campus background image or enter an HTTPS image URL, or switch mode to Default / Solid Color.';
      }
      if (brand.login_bg_mode === 'color' && !/^#[0-9a-fA-F]{6}$/.test(brand.login_bg_color || '')) {
        return 'Enter a valid 6-digit hex background color (e.g. #0F172A).';
      }
    } else if (idx === 2 && !skipAdmin) {
      if (!admin.full_name.trim()) return 'College Admin full name is required (or toggle "Skip admin creation").';
      if (!admin.email.trim() || !admin.email.includes('@')) {
        return 'Enter a valid Admin email / Gmail ID (e.g. examadmin@gmail.com).';
      }
      if (!admin.password || admin.password.length < 10) {
        return 'Password must be at least 10 characters with upper, lower, digit, and symbol.';
      }
    }
    return '';
  };

  const next = () => {
    const msg = validateStep(step);
    if (msg) {
      setErr(msg);
      return;
    }
    setStep((s) => Math.min(STEPS.length - 1, s + 1));
  };

  const submitAll = async () => {
    for (let i = 0; i <= 2; i += 1) {
      const m = validateStep(i);
      if (m) {
        setStep(i);
        setErr(m);
        return;
      }
    }
    const rawGst = Number(plan.gst_rate_pct);
    if (plan.gst_rate_pct !== '' && (!Number.isFinite(rawGst) || rawGst < 0 || rawGst > 100)) {
      setErr('GST rate must be between 0% and 100%.');
      return;
    }
    setBusy(true);
    setErr('');
    try {
      let tenant = createdTenant;
      if (!tenant) {
        const toNullNum = (v) => (v === '' || v == null ? null : Number(v));
        const tenantPayload = {
          slug: identity.slug.trim().toLowerCase(),
          display_name: identity.display_name.trim(),
          short_name: (identity.short_name || suggestShortName(identity.display_name)).trim().slice(0, 20),
          portal_title: (identity.portal_title || 'Online Examination System').trim(),
          institution_type: identity.institution_type || null,
          legal_name: identity.legal_name.trim() || null,
          affiliation_body: identity.affiliation_body.trim() || null,
          affiliation_code: identity.affiliation_code.trim() || null,
          website_url: identity.website_url.trim() || null,
          city: identity.city.trim() || null,
          state: identity.state.trim() || null,
          state_code: identity.state_code.trim() || null,
          postal_code: identity.postal_code.trim() || null,
          gstin: identity.gstin.trim().toUpperCase() || null,
          primary_contact_name: identity.primary_contact_name.trim() || null,
          primary_contact_email: identity.primary_contact_email.trim() || null,
          primary_contact_phone: identity.primary_contact_phone.trim() || null,
          active_semester_code: (plan.active_semester_code || '2026-ODD').trim().toUpperCase(),
          plan_type: plan.plan_type,
          unit_price_paise: Math.max(0, Math.round(Number(plan.unit_price_inr || 0) * 100)),
          gst_rate_bps: Math.round(Number(plan.gst_rate_pct || 0) * 100),
          seat_quota: toNullNum(plan.seat_quota),
          max_students: toNullNum(plan.max_students),
          max_faculty: toNullNum(plan.max_faculty),
          max_concurrent_candidates: toNullNum(plan.max_concurrent_candidates),
          max_storage_mb: toNullNum(plan.max_storage_mb),
          contract_start_date: plan.contract_start_date || null,
          contract_end_date: plan.contract_end_date || null,
          auto_expire_to_read_only: !!plan.auto_expire_to_read_only,
          is_sandbox: !!plan.is_sandbox,
          onboarding_status: 'LIVE',
          entitlements: mods,
        };
        const res = await platformApi.createTenant(tenantPayload);
        tenant = res?.tenant;
        setCreatedTenant(tenant);
      }

      if (tenant?.id) {
        const brandPayload = {
          display_name: identity.display_name.trim(),
          portal_title: (identity.portal_title || 'Online Examination System').trim(),
          short_name: (identity.short_name || suggestShortName(identity.display_name)).trim().slice(0, 20),
          logo_url: brand.logo_url || '',
          favicon_url: brand.favicon_url || '',
          theme_colors: brand.theme_colors,
          login_bg_mode: brand.login_bg_mode,
          login_bg_url: brand.login_bg_mode === 'image' ? brand.login_bg_url : '',
          login_bg_color: brand.login_bg_mode === 'color' ? brand.login_bg_color : '',
        };
        await platformApi.updateBranding(tenant.id, brandPayload);
      }

      if (tenant?.id && !skipAdmin && !createdAdmin) {
        const adminRes = await platformApi.createAdmin(tenant.id, {
          email: admin.email.trim().toLowerCase(),
          full_name: admin.full_name.trim(),
          department: admin.department.trim() || 'Administration',
          designation: admin.designation.trim() || 'College Exam Administrator',
          password: admin.password,
        });
        setCreatedAdmin(adminRes?.admin || { email: admin.email.trim().toLowerCase(), full_name: admin.full_name.trim() });
      }

      await onCreated?.(tenant);
      setDone(true);
    } catch (ex) {
      const prefix = createdTenant
        ? `College '${createdTenant.slug}' was created, but finishing setup hit an error: `
        : '';
      setErr(prefix + (ex?.message || 'Unable to complete college onboarding.'));
    } finally {
      setBusy(false);
    }
  };

  if (done && createdTenant) {
    const stuUrl = buildTenantUrl(createdTenant.slug);
    const facUrl = buildTenantUrl(createdTenant.slug, '/faculty');
    return (
      <div className="f-modal-bg" role="dialog" aria-modal="true">
        <div className="f-modal ep-wiz-modal" style={{ width: 640 }}>
          <div className="f-modal-head">
            <div>
              <h2 style={{ display: 'flex', alignItems: 'center', gap: 8, color: '#065f46' }}>
                <CheckCircle2 size={22} color="#059669" /> College Onboarded Successfully
              </h2>
              <p className="f-muted" style={{ fontSize: '.82rem', marginTop: 2 }}>
                {createdTenant.display_name} is now live with its own subdomain, unique theme, and licensed modules.
              </p>
            </div>
            <button type="button" className="f-icon-btn" onClick={onClose} aria-label="Close"><X size={18} /></button>
          </div>
          <div className="f-modal-body">
            <div className="ep-wiz-success-band" style={{ borderLeftColor: brand.theme_colors.primary }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                {brand.logo_url ? (
                  <img src={brand.logo_url} alt="" style={{ width: 44, height: 44, borderRadius: 10, objectFit: 'contain', background: '#fff', border: '1px solid #e2e8f0', padding: 3 }} />
                ) : (
                  <div style={{ width: 46, height: 46, borderRadius: 10, background: brand.theme_colors.primary, color: '#fff', fontWeight: 800, fontSize: badgeFontSize(formatShortBadge(identity.short_name, createdTenant.slug), 46), display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    {formatShortBadge(identity.short_name, createdTenant.slug)}
                  </div>
                )}
                <div>
                  <div style={{ fontWeight: 800, fontSize: '1.05rem', color: '#0f172a' }}>{createdTenant.display_name}</div>
                  <div style={{ fontSize: '.8rem', color: '#64748b' }}>
                    Slug: <code>{createdTenant.slug}</code> · Semester: <b>{createdTenant.active_semester_code}</b> · {enabledCount}/{catalog.length} modules
                  </div>
                </div>
              </div>
              <div style={{ display: 'flex', gap: 6, marginTop: 12 }}>
                {['primary', 'primary_dark', 'accent', 'sidebar_bg'].map((k) => (
                  <span key={k} title={`${k}: ${brand.theme_colors[k]}`} style={{ width: 22, height: 22, borderRadius: 6, background: brand.theme_colors[k], border: '1px solid rgba(15,23,42,.12)' }} />
                ))}
              </div>
            </div>

            <div className="ep-wiz-cred-box">
              <div className="f-section-title" style={{ marginTop: 0 }}>Subdomain Portal Links (Port-Free)</div>
              <div className="ep-wiz-copy-row">
                <span>Student Portal</span>
                <a href={stuUrl} target="_blank" rel="noreferrer">{stuUrl} <ExternalLink size={12} /></a>
                <button type="button" className="f-btn sm" onClick={() => copy('stu', stuUrl)}>
                  {copiedKey === 'stu' ? <><Check size={12} /> Copied</> : <><Copy size={12} /> Copy</>}
                </button>
              </div>
              <div className="ep-wiz-copy-row">
                <span>Admin &amp; Faculty</span>
                <a href={facUrl} target="_blank" rel="noreferrer">{facUrl} <ExternalLink size={12} /></a>
                <button type="button" className="f-btn sm" onClick={() => copy('fac', facUrl)}>
                  {copiedKey === 'fac' ? <><Check size={12} /> Copied</> : <><Copy size={12} /> Copy</>}
                </button>
              </div>
            </div>

            {createdAdmin && (
              <div className="ep-wiz-cred-box" style={{ background: '#fffbeb', borderColor: '#fde68a' }}>
                <div className="f-section-title" style={{ marginTop: 0, color: '#92400e', borderBottomColor: '#fde68a' }}>
                  One-Time College Admin Credentials (Subdomain-Locked)
                </div>
                <p style={{ fontSize: '.78rem', color: '#92400e', margin: '0 0 10px' }}>
                  Share these securely. This account works <b>ONLY</b> on <code>{createdTenant.slug}.{baseDomain}</code> and is automatically blocked on every other college and on <code>admin.{baseDomain}</code>.
                </p>
                <div className="ep-wiz-copy-row">
                  <span>Admin Email</span>
                  <code>{createdAdmin.email}</code>
                  <button type="button" className="f-btn sm" onClick={() => copy('email', createdAdmin.email)}>
                    {copiedKey === 'email' ? <><Check size={12} /> Copied</> : <><Copy size={12} /> Copy</>}
                  </button>
                </div>
                <div className="ep-wiz-copy-row">
                  <span>Initial Password</span>
                  <code>{admin.password}</code>
                  <button type="button" className="f-btn sm" onClick={() => copy('pw', admin.password)}>
                    {copiedKey === 'pw' ? <><Check size={12} /> Copied</> : <><Copy size={12} /> Copy</>}
                  </button>
                </div>
              </div>
            )}
          </div>
          <div className="f-modal-foot">
            <a href={facUrl} target="_blank" rel="noreferrer" className="f-btn">
              <ExternalLink size={14} /> Open College Portal
            </a>
            <button type="button" className="f-btn f-btn-primary" onClick={onClose}>
              Done
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="f-modal-bg" role="dialog" aria-modal="true" onClick={(e) => { if (e.target === e.currentTarget && !busy) onClose?.(); }}>
      <div className="f-modal ep-wiz-modal" style={{ width: 920 }}>
        <div className="f-modal-head">
          <div>
            <h2>Add New College</h2>
            <p className="f-muted" style={{ fontSize: '.8rem', marginTop: 2 }}>
              Provision a subdomain-isolated college with its own logo, unique theme colors, login background, Admin Gmail, and licensed modules.
            </p>
          </div>
          <button type="button" className="f-icon-btn" onClick={onClose} disabled={busy} aria-label="Close"><X size={18} /></button>
        </div>

        <div className="ep-wiz-steps">
          {STEPS.map(({ id, label, icon: Icon }) => {
            const state = id === step ? 'on' : id < step ? 'done' : '';
            return (
              <button
                key={id}
                type="button"
                className={`ep-wiz-step ${state}`}
                onClick={() => {
                  if (id <= step) {
                    setErr('');
                    setStep(id);
                  } else {
                    const m = validateStep(step);
                    if (m) setErr(m);
                    else setStep(id);
                  }
                }}
              >
                <span className="ep-wiz-step-num">{id < step ? <Check size={13} /> : id + 1}</span>
                <Icon size={14} />
                <span>{label}</span>
              </button>
            );
          })}
        </div>

        <div className="f-modal-body" style={{ minHeight: 380 }}>
          {err && (
            <div className="f-alert" role="alert">
              <AlertTriangle size={16} style={{ flexShrink: 0 }} />
              <span>{err}</span>
            </div>
          )}

          {step === 0 && (
            <div>
              <div className="f-grid2">
                <label className="f-field">
                  <span>College / University Full Name *</span>
                  <input
                    required
                    autoFocus
                    value={identity.display_name}
                    onChange={(e) => handleNameChange(e.target.value)}
                    placeholder="e.g. St. Xavier's Institute of Technology"
                  />
                </label>
                <label className="f-field">
                  <span>Subdomain Slug *</span>
                  <input
                    required
                    value={identity.slug}
                    onChange={(e) => {
                      setSlugTouched(true);
                      setIdentity((p) => ({ ...p, slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, '') }));
                    }}
                    placeholder="e.g. sxit"
                  />
                  {identity.slug && (
                    <small style={{ color: slugConflict || !slugIsValid(identity.slug) ? '#dc2626' : '#059669', fontWeight: 600 }}>
                      {slugConflict
                        ? `Already taken by ${slugConflict.display_name || slugConflict.slug}`
                        : !slugIsValid(identity.slug)
                          ? 'Use 2–63 lowercase letters, numbers, or hyphens (not reserved).'
                          : `Live URL: ${previewStudentUrl || `${identity.slug}.${baseDomain}`}`}
                    </small>
                  )}
                </label>
                <label className="f-field">
                  <span>Short Name / Badge *</span>
                  <input
                    maxLength={20}
                    value={identity.short_name}
                    onChange={(e) => {
                      setShortTouched(true);
                      setIdentity((p) => ({ ...p, short_name: e.target.value.toUpperCase() }));
                    }}
                    placeholder="e.g. SXIT"
                  />
                  <small>Shown on browser tabs, sidebar badges &amp; desktop chrome.</small>
                </label>
                <label className="f-field">
                  <span>Portal Title</span>
                  <input
                    value={identity.portal_title}
                    onChange={(e) => setIdentity((p) => ({ ...p, portal_title: e.target.value }))}
                    placeholder="Online Examination System"
                  />
                </label>
                <div className="f-field">
                  <span>Institution Type</span>
                  <CustomSelect
                    value={identity.institution_type}
                    onChange={(v) => setIdentity((p) => ({ ...p, institution_type: v }))}
                    options={INSTITUTION_TYPES}
                    placeholder="Select institution type…"
                  />
                </div>
                <label className="f-field">
                  <span>Legal Registered Name</span>
                  <input
                    value={identity.legal_name}
                    onChange={(e) => setIdentity((p) => ({ ...p, legal_name: e.target.value }))}
                    placeholder="Trust / Society / University legal entity"
                  />
                </label>
              </div>

              {previewStudentUrl && (
                <div className="ep-wiz-url-preview">
                  <div>
                    <span className="ep-wiz-url-lbl">Student Portal</span>
                    <code>{previewStudentUrl}</code>
                  </div>
                  <div>
                    <span className="ep-wiz-url-lbl">Admin &amp; Faculty Portal</span>
                    <code>{previewFacultyUrl}</code>
                  </div>
                </div>
              )}

              <button
                type="button"
                className="f-link"
                style={{ marginTop: 12 }}
                onClick={() => setShowMoreProfile((v) => !v)}
              >
                {showMoreProfile ? 'Hide optional address, GSTIN & contact details' : '+ Add optional address, GSTIN, affiliation & contact details'}
              </button>

              {showMoreProfile && (
                <div className="f-grid3" style={{ marginTop: 12, paddingTop: 12, borderTop: '1px solid #e2e8f0' }}>
                  <label className="f-field">
                    <span>Affiliation Body</span>
                    <input value={identity.affiliation_body} onChange={(e) => setIdentity((p) => ({ ...p, affiliation_body: e.target.value }))} placeholder="UGC / AICTE" />
                  </label>
                  <label className="f-field">
                    <span>AISHE / Affiliation Code</span>
                    <input value={identity.affiliation_code} onChange={(e) => setIdentity((p) => ({ ...p, affiliation_code: e.target.value }))} placeholder="C-12345" />
                  </label>
                  <label className="f-field">
                    <span>Website</span>
                    <input value={identity.website_url} onChange={(e) => setIdentity((p) => ({ ...p, website_url: e.target.value }))} placeholder="https://college.edu.in" />
                  </label>
                  <label className="f-field">
                    <span>City</span>
                    <input value={identity.city} onChange={(e) => setIdentity((p) => ({ ...p, city: e.target.value }))} />
                  </label>
                  <label className="f-field">
                    <span>State</span>
                    <input value={identity.state} onChange={(e) => setIdentity((p) => ({ ...p, state: e.target.value }))} />
                  </label>
                  <label className="f-field">
                    <span>GST State Code (2-digit)</span>
                    <input maxLength={2} value={identity.state_code} onChange={(e) => setIdentity((p) => ({ ...p, state_code: e.target.value.replace(/\D/g, '') }))} placeholder="27" />
                  </label>
                  <label className="f-field">
                    <span>GSTIN (15-char)</span>
                    <input value={identity.gstin} onChange={(e) => setIdentity((p) => ({ ...p, gstin: e.target.value.toUpperCase() }))} placeholder="27ABCDE1234F1Z5" />
                    {!gstCheck.empty && (
                      <small style={{ color: gstCheck.valid ? '#059669' : '#dc2626', fontWeight: 600 }}>
                        {gstCheck.valid ? 'Valid GSTIN checksum' : gstCheck.reason}
                      </small>
                    )}
                  </label>
                  <label className="f-field">
                    <span>Primary Contact Name</span>
                    <input value={identity.primary_contact_name} onChange={(e) => setIdentity((p) => ({ ...p, primary_contact_name: e.target.value }))} />
                  </label>
                  <label className="f-field">
                    <span>Primary Contact Phone</span>
                    <input value={identity.primary_contact_phone} onChange={(e) => setIdentity((p) => ({ ...p, primary_contact_phone: e.target.value }))} />
                  </label>
                </div>
              )}
            </div>
          )}

          {step === 1 && (
            <div className="ep-wiz-brand-grid">
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                  <div className="f-section-title" style={{ margin: 0, border: 'none', padding: 0 }}>Unique Color Combination</div>
                  <button
                    type="button"
                    className="f-btn sm"
                    onClick={() => {
                      const pal = pickUniquePalette(tenants);
                      setBrand((p) => ({ ...p, theme_colors: pal, login_bg_color: pal.sidebar_bg }));
                    }}
                  >
                    <Sparkles size={12} /> Suggest Unique Palette
                  </button>
                </div>

                <div className="ep-palette-grid">
                  {COLLEGE_PALETTES.map((pal) => {
                    const active =
                      brand.theme_colors.primary.toUpperCase() === pal.primary.toUpperCase() &&
                      brand.theme_colors.sidebar_bg.toUpperCase() === pal.sidebar_bg.toUpperCase();
                    const usedBy = tenants.find(
                      (t) => String(t?.theme_colors?.primary || '').toUpperCase() === pal.primary.toUpperCase()
                    );
                    return (
                      <button
                        key={pal.id}
                        type="button"
                        className={`ep-palette-chip${active ? ' on' : ''}`}
                        onClick={() =>
                          setBrand((p) => ({
                            ...p,
                            theme_colors: {
                              primary: pal.primary,
                              primary_dark: pal.primary_dark,
                              accent: pal.accent,
                              sidebar_bg: pal.sidebar_bg,
                            },
                            login_bg_color: pal.sidebar_bg,
                          }))
                        }
                        title={usedBy ? `Used by ${usedBy.display_name || usedBy.slug}` : pal.name}
                      >
                        <span className="ep-palette-swatches">
                          <i style={{ background: pal.sidebar_bg }} />
                          <i style={{ background: pal.primary }} />
                          <i style={{ background: pal.accent }} />
                        </span>
                        <span className="ep-palette-name">{pal.name}</span>
                        {usedBy && <span className="ep-palette-used">Used</span>}
                      </button>
                    );
                  })}
                </div>

                {dupPaletteTenant && (
                  <div className="ep-warn-box" style={{ marginTop: 10 }}>
                    <AlertTriangle size={14} />
                    <span>
                      Same primary &amp; accent colors are already used by <b>{dupPaletteTenant.display_name || dupPaletteTenant.slug}</b>. Pick a different palette so every college looks distinct.
                    </span>
                  </div>
                )}

                <div className="f-grid4" style={{ marginTop: 12 }}>
                  {[
                    ['primary', 'Primary'],
                    ['primary_dark', 'Primary Dark'],
                    ['accent', 'Accent'],
                    ['sidebar_bg', 'Sidebar'],
                  ].map(([key, label]) => (
                    <label key={key} className="f-field">
                      <span>{label}</span>
                      <div className="ep-color-input">
                        <input
                          type="color"
                          value={brand.theme_colors[key] || '#2563EB'}
                          onChange={(e) =>
                            setBrand((p) => ({
                              ...p,
                              theme_colors: { ...p.theme_colors, [key]: e.target.value.toUpperCase() },
                            }))
                          }
                        />
                        <input
                          value={brand.theme_colors[key] || ''}
                          onChange={(e) =>
                            setBrand((p) => ({
                              ...p,
                              theme_colors: { ...p.theme_colors, [key]: e.target.value.toUpperCase() },
                            }))
                          }
                        />
                      </div>
                    </label>
                  ))}
                </div>

                <div className="f-section-title">Logo &amp; Favicon</div>
                <div className="f-grid2">
                  <div className="f-field">
                    <span>College Logo (PNG/JPEG/WebP)</span>
                    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                      <label className="f-btn sm" style={{ cursor: 'pointer' }}>
                        <Upload size={13} /> Upload Logo
                        <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => { handleImageUpload('logo_url', e.target.files?.[0], 2_000_000); e.target.value = ''; }} />
                      </label>
                      {brand.logo_url && <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setBrand((p) => ({ ...p, logo_url: '' }))}>Clear</button>}
                    </div>
                  </div>
                  <div className="f-field">
                    <span>Browser Favicon (PNG/JPEG/WebP)</span>
                    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                      <label className="f-btn sm" style={{ cursor: 'pointer' }}>
                        <Upload size={13} /> Upload Icon
                        <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => { handleImageUpload('favicon_url', e.target.files?.[0], 400_000); e.target.value = ''; }} />
                      </label>
                      {brand.favicon_url && <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setBrand((p) => ({ ...p, favicon_url: '' }))}>Clear</button>}
                    </div>
                  </div>
                </div>

                <div className="f-section-title">Login Page Background</div>
                <div className="f-segment" style={{ marginBottom: 10 }}>
                  {[
                    ['default', 'Theme Gradient'],
                    ['color', 'Solid Color'],
                    ['image', 'College Image'],
                  ].map(([m, lbl]) => (
                    <button
                      key={m}
                      type="button"
                      className={brand.login_bg_mode === m ? 'on' : ''}
                      onClick={() => setBrand((p) => ({ ...p, login_bg_mode: m }))}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
                {brand.login_bg_mode === 'color' && (
                  <label className="f-field">
                    <span>Background Hex Color</span>
                    <div className="ep-color-input" style={{ maxWidth: 200 }}>
                      <input type="color" value={brand.login_bg_color || '#0F172A'} onChange={(e) => setBrand((p) => ({ ...p, login_bg_color: e.target.value.toUpperCase() }))} />
                      <input value={brand.login_bg_color} onChange={(e) => setBrand((p) => ({ ...p, login_bg_color: e.target.value.toUpperCase() }))} />
                    </div>
                  </label>
                )}
                {brand.login_bg_mode === 'image' && (
                  <div style={{ display: 'grid', gap: 8 }}>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                      <label className="f-btn sm" style={{ cursor: 'pointer' }}>
                        <ImageIcon size={13} /> Upload Campus Photo (&le; 2.8 MB)
                        <input type="file" hidden accept="image/png,image/jpeg,image/webp" onChange={(e) => { handleImageUpload('login_bg_url', e.target.files?.[0], 2_800_000); e.target.value = ''; }} />
                      </label>
                      {brand.login_bg_url && <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setBrand((p) => ({ ...p, login_bg_url: '' }))}>Clear</button>}
                    </div>
                    <input
                      className="f-input sm"
                      placeholder="Or paste HTTPS campus image URL…"
                      value={brand.login_bg_url.startsWith('data:') ? '' : brand.login_bg_url}
                      onChange={(e) => setBrand((p) => ({ ...p, login_bg_url: e.target.value }))}
                    />
                  </div>
                )}
              </div>

              <div className="ep-wiz-preview-col">
                <div className="f-section-title" style={{ marginTop: 0 }}>Live Login Preview</div>
                <div
                  className="ep-mini-login"
                  style={{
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
                    {brand.logo_url ? (
                      <img src={brand.logo_url} alt="" className="ep-mini-logo" />
                    ) : (
                      <div className="ep-mini-logo-ph" style={{ background: brand.theme_colors.accent, color: '#0f172a', fontSize: badgeFontSize(formatShortBadge(identity.short_name, identity.slug || 'EX'), 38), minWidth: 42, padding: '0 6px' }}>
                        {formatShortBadge(identity.short_name, identity.slug || 'EX')}
                      </div>
                    )}
                    <div className="ep-mini-name" style={{ textShadow: '0 1px 6px rgba(15,23,42,.35)' }}>{identity.display_name || 'Your College Name'}</div>
                    <div className="ep-mini-title" style={{ textShadow: '0 1px 4px rgba(15,23,42,.3)' }}>{identity.portal_title || 'Online Examination System'}</div>
                  </div>
                  <div className="ep-mini-login-right" style={{ background: '#ffffff', borderRadius: 10, margin: 12, padding: 12, boxShadow: '0 12px 26px -10px rgba(15,23,42,.18)' }}>
                    <div style={{ fontWeight: 800, fontSize: '.78rem', color: '#0f172a' }}>Sign in</div>
                    <div className="ep-mini-bar" />
                    <div className="ep-mini-bar" />
                    <div className="ep-mini-btn" style={{ background: `linear-gradient(135deg, ${brand.theme_colors.primary}, ${brand.theme_colors.primary_dark})` }}>Sign in →</div>
                  </div>
                </div>

                <div className="f-section-title" style={{ marginTop: 14 }}>Live Sidebar Preview</div>
                <div className="ep-mini-shell">
                  <div className="ep-mini-side" style={{ background: brand.theme_colors.sidebar_bg }}>
                    <div className="ep-mini-side-head">
                      <span className="ep-mini-dot" style={{ background: brand.theme_colors.accent }} />
                      <span>{(identity.short_name || 'EXAM').slice(0, 8)}</span>
                    </div>
                    <div className="ep-mini-nav-item on" style={{ background: brand.theme_colors.primary }}>Dashboard</div>
                    <div className="ep-mini-nav-item">Exam Slots</div>
                    <div className="ep-mini-nav-item">Students</div>
                    <div className="ep-mini-nav-item">Audit Log</div>
                  </div>
                  <div className="ep-mini-main">
                    <div className="ep-mini-top">Exam Slots</div>
                    <div className="ep-mini-cards">
                      <div style={{ borderTopColor: brand.theme_colors.primary }} />
                      <div style={{ borderTopColor: brand.theme_colors.accent }} />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}

          {step === 2 && (
            <div>
              <div className="ep-info-banner">
                <ShieldCheck size={18} style={{ color: '#0f766e', flexShrink: 0 }} />
                <div>
                  <b>Strict Subdomain Lock:</b> This Admin account (e.g. a Gmail ID) will <b>ONLY</b> work on{' '}
                  <code>{previewFacultyUrl || `http://${identity.slug || '<slug>'}.${baseDomain}/faculty`}</code>.
                  If someone tries the same Gmail ID on any other college&apos;s subdomain or on <code>admin.{baseDomain}</code>, login is rejected with HTTP 401.
                </div>
              </div>

              <label className="f-toggle" style={{ marginBottom: 14 }}>
                <input type="checkbox" checked={skipAdmin} onChange={(e) => setSkipAdmin(e.target.checked)} />
                <i />
                <div>
                  <b>Skip creating an Admin account for now</b>
                  <small>You can add or manage College Admins later from the Colleges page.</small>
                </div>
              </label>

              {!skipAdmin && (
                <div className="f-grid2">
                  <label className="f-field">
                    <span>Admin Full Name *</span>
                    <input
                      required
                      value={admin.full_name}
                      onChange={(e) => setAdmin((p) => ({ ...p, full_name: e.target.value }))}
                      placeholder="e.g. Dr. Ramesh Kulkarni"
                    />
                  </label>
                  <label className="f-field">
                    <span>Admin Email / Gmail ID *</span>
                    <input
                      type="email"
                      required
                      value={admin.email}
                      onChange={(e) => setAdmin((p) => ({ ...p, email: e.target.value }))}
                      placeholder="e.g. college.examadmin@gmail.com"
                    />
                  </label>
                  <label className="f-field">
                    <span>Department</span>
                    <input
                      value={admin.department}
                      onChange={(e) => setAdmin((p) => ({ ...p, department: e.target.value }))}
                    />
                  </label>
                  <label className="f-field">
                    <span>Designation</span>
                    <input
                      value={admin.designation}
                      onChange={(e) => setAdmin((p) => ({ ...p, designation: e.target.value }))}
                    />
                  </label>
                  <label className="f-field" style={{ gridColumn: '1 / -1' }}>
                    <span>Initial Password *</span>
                    <div style={{ display: 'flex', gap: 8 }}>
                      <div className="f-input-icon" style={{ flex: 1 }}>
                        <KeyRound size={15} />
                        <input
                          type={showPw ? 'text' : 'password'}
                          value={admin.password}
                          onChange={(e) => setAdmin((p) => ({ ...p, password: e.target.value }))}
                          placeholder="Min 10 chars (upper, lower, number, symbol)"
                        />
                        <button type="button" className="f-pw-toggle" onClick={() => setShowPw((v) => !v)}>
                          {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
                        </button>
                      </div>
                      <button
                        type="button"
                        className="f-btn"
                        onClick={() => {
                          setAdmin((p) => ({ ...p, password: generateStrongPassword(14) }));
                          setShowPw(true);
                        }}
                      >
                        <RefreshCw size={13} /> Generate
                      </button>
                    </div>
                  </label>
                </div>
              )}
            </div>
          )}

          {step === 3 && (
            <div>
              <div className="f-grid3">
                <div className="f-field">
                  <span>Billing Plan</span>
                  <CustomSelect
                    value={plan.plan_type}
                    onChange={(v) => setPlan((p) => ({ ...p, plan_type: v }))}
                    options={PLAN_OPTIONS}
                  />
                </div>
                <label className="f-field">
                  <span>Active Semester Code</span>
                  <input value={plan.active_semester_code} onChange={(e) => setPlan((p) => ({ ...p, active_semester_code: e.target.value.toUpperCase() }))} />
                </label>
                <label className="f-field">
                  <span>Unit Price (₹ / student / sem)</span>
                  <input type="number" min="0" value={plan.unit_price_inr} onChange={(e) => setPlan((p) => ({ ...p, unit_price_inr: e.target.value }))} />
                </label>
                <label className="f-field">
                  <span>GST Rate (%)</span>
                  <input type="number" min="0" max="100" step="0.5" value={plan.gst_rate_pct} onChange={(e) => setPlan((p) => ({ ...p, gst_rate_pct: e.target.value }))} />
                </label>
                <label className="f-field">
                  <span>Max Students (blank = ∞)</span>
                  <input type="number" min="0" value={plan.max_students} onChange={(e) => setPlan((p) => ({ ...p, max_students: e.target.value }))} />
                </label>
                <label className="f-field">
                  <span>Max Storage MB (blank = ∞)</span>
                  <input type="number" min="0" value={plan.max_storage_mb} onChange={(e) => setPlan((p) => ({ ...p, max_storage_mb: e.target.value }))} />
                </label>
                <label className="f-field">
                  <span>Contract Start Date</span>
                  <input type="date" value={plan.contract_start_date} onChange={(e) => setPlan((p) => ({ ...p, contract_start_date: e.target.value }))} />
                </label>
                <label className="f-field">
                  <span>Contract End Date</span>
                  <input type="date" value={plan.contract_end_date} onChange={(e) => setPlan((p) => ({ ...p, contract_end_date: e.target.value }))} />
                </label>
                <label className="f-field">
                  <span>Sandbox / Demo</span>
                  <label className="f-inline" style={{ marginTop: 10 }}>
                    <input type="checkbox" checked={plan.is_sandbox} onChange={(e) => setPlan((p) => ({ ...p, is_sandbox: e.target.checked }))} />
                    <span>Billing exempt demo tenant</span>
                  </label>
                </label>
              </div>

              <div className="f-section-title" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span>Licensed Modules ({enabledCount} / {catalog.length})</span>
                <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                  {Object.entries(presets).map(([pk, pinfo]) => (
                    <button
                      key={pk}
                      type="button"
                      className="f-btn sm"
                      style={{ textTransform: 'none', letterSpacing: 0 }}
                      onClick={() => setMods({ ...pinfo.modules })}
                    >
                      {pinfo.label}
                    </button>
                  ))}
                </span>
              </div>

              <div className="ep-mod-grid">
                {groups.map((grp) => (
                  <div key={grp} className="ep-mod-card">
                    <div className="ep-mod-grp">{grp}</div>
                    {grp === 'Storage & Media Controls' && (
                      <div className="f-muted" style={{ fontSize: '.72rem', marginBottom: 8 }}>
                        Image capture & history toggles default OFF for new colleges. Changes apply to new slots created/edited afterward.
                      </div>
                    )}
                    {catalog.filter((m) => m.group === grp).map((m) => (
                      <label key={m.key} className="ep-mod-row">
                        <input
                          type="checkbox"
                          checked={!!mods[m.key]}
                          onChange={(e) => setMods((p) => ({ ...p, [m.key]: e.target.checked }))}
                        />
                        <div>
                          <b>{m.label}</b>
                          <small>{m.description}</small>
                        </div>
                      </label>
                    ))}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="f-modal-foot" style={{ justifyContent: 'space-between' }}>
          <div>
            {step > 0 ? (
              <button type="button" className="f-btn" disabled={busy} onClick={() => { setErr(''); setStep((s) => s - 1); }}>
                <ArrowLeft size={14} /> Back
              </button>
            ) : (
              <button type="button" className="f-btn f-btn-ghost" disabled={busy} onClick={onClose}>Cancel</button>
            )}
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <span className="f-muted" style={{ fontSize: '.76rem' }}>Step {step + 1} of {STEPS.length}</span>
            {step < STEPS.length - 1 ? (
              <button type="button" className="f-btn f-btn-primary" onClick={next}>
                Next <ArrowRight size={14} />
              </button>
            ) : (
              <button type="button" className="f-btn f-btn-primary" disabled={busy} onClick={submitAll}>
                {busy ? 'Creating College…' : createdTenant ? 'Retry Finish Setup' : <><Check size={14} /> Create College</>}
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
