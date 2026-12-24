import React, { useEffect, useState } from 'react';
import {
  Building2,
  Eye,
  EyeOff,
  FileText,
  KeyRound,
  MapPin,
  RefreshCw,
  Save,
  ShieldCheck,
  SlidersHorizontal,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import CustomSelect from '../Common/CustomSelect';
import { platformApi } from '../../services/api';
import { buildTenantUrl, generateStrongPassword, getBaseDomain } from './themePalettes';

const INSTITUTION_TYPES = [
  { value: '', label: 'Select type…' },
  { value: 'UNIVERSITY', label: 'University' },
  { value: 'AUTONOMOUS_COLLEGE', label: 'Autonomous College' },
  { value: 'AFFILIATED_COLLEGE', label: 'Affiliated College' },
  { value: 'INSTITUTE', label: 'Institute' },
  { value: 'COACHING', label: 'Coaching Center' },
  { value: 'OTHER', label: 'Other' },
];

const ONBOARDING_STATUSES = [
  { value: 'PENDING_REVIEW', label: 'Pending Review' },
  { value: 'APPROVED', label: 'Approved' },
  { value: 'LIVE', label: 'Live' },
  { value: 'SUSPENDED', label: 'Suspended' },
  { value: 'CHURNED', label: 'Churned' },
];

const BILLING_STATUSES = [
  { value: 'ACTIVE', label: 'ACTIVE', dot: '#16a34a' },
  { value: 'GRACE', label: 'GRACE', dot: '#d97706' },
  { value: 'READ_ONLY', label: 'READ_ONLY', dot: '#2563eb' },
  { value: 'SUSPENDED', label: 'SUSPENDED', dot: '#dc2626' },
];

const PLAN_OPTIONS = [
  { value: 'PAYG', label: 'PAYG (Pay-As-You-Go)' },
  { value: 'SEAT_PACK', label: 'SEAT_PACK (Prepaid Quota)' },
];

const TABS = [
  { id: 'identity', label: 'Identity & Domain', icon: Building2 },
  { id: 'address', label: 'Address & Tax', icon: MapPin },
  { id: 'contacts', label: 'Contacts', icon: Users },
  { id: 'contract', label: 'Contract & Quotas', icon: FileText },
  { id: 'modules', label: 'Modules', icon: SlidersHorizontal },
  { id: 'admins', label: 'College Admins', icon: ShieldCheck },
];

function Field({ label, children, full }) {
  return (
    <div className="f-field" style={full ? { gridColumn: '1 / -1' } : undefined}>
      <span>{label}</span>
      {children}
    </div>
  );
}

export default function TenantOnboardingEditor({
  mode = 'edit',
  initialTenant = {},
  initialTab = 'identity',
  catalog = [],
  presets = {},
  platformConfig = null,
  onSave,
  onSaveEntitlements,
  onClose,
}) {
  const [sec, setSec] = useState(initialTab);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState('');
  const [notice, setNotice] = useState('');

  // College Admins tab state
  const [admins, setAdmins] = useState([]);
  const [adminsLoadedTid, setAdminsLoadedTid] = useState('');
  const adminsLoading = mode === 'edit' && sec === 'admins' && !!initialTenant?.id && adminsLoadedTid !== initialTenant.id;
  const [adminForm, setAdminForm] = useState({
    full_name: '',
    email: '',
    department: platformConfig?.default_department || 'Administration',
    designation: 'College Exam Administrator',
    password: '',
  });
  const [showPw, setShowPw] = useState(false);
  const [resetId, setResetId] = useState('');
  const [resetPw, setResetPw] = useState('');

  const [form, setForm] = useState(() => ({
    slug: initialTenant.slug || '',
    display_name: initialTenant.display_name || '',
    portal_title: initialTenant.portal_title || 'Online Examination System',
    short_name: initialTenant.short_name || '',
    custom_domain: initialTenant.custom_domain || '',
    legal_name: initialTenant.legal_name || '',
    institution_type: initialTenant.institution_type || '',
    affiliation_body: initialTenant.affiliation_body || '',
    affiliation_code: initialTenant.affiliation_code || '',
    website_url: initialTenant.website_url || '',
    address_line1: initialTenant.address_line1 || '',
    address_line2: initialTenant.address_line2 || '',
    city: initialTenant.city || '',
    district: initialTenant.district || '',
    state: initialTenant.state || '',
    state_code: initialTenant.state_code || '',
    postal_code: initialTenant.postal_code || '',
    country: initialTenant.country || platformConfig?.default_country || 'India',
    primary_contact_name: initialTenant.primary_contact_name || '',
    primary_contact_designation: initialTenant.primary_contact_designation || '',
    primary_contact_email: initialTenant.primary_contact_email || '',
    primary_contact_phone: initialTenant.primary_contact_phone || '',
    tech_contact_name: initialTenant.tech_contact_name || '',
    tech_contact_email: initialTenant.tech_contact_email || '',
    tech_contact_phone: initialTenant.tech_contact_phone || '',
    billing_contact_name: initialTenant.billing_contact_name || '',
    billing_contact_email: initialTenant.billing_contact_email || '',
    billing_contact_phone: initialTenant.billing_contact_phone || '',
    billing_same_as_address: initialTenant.billing_same_as_address !== false,
    billing_address: initialTenant.billing_address || '',
    gstin: initialTenant.gstin || '',
    pan: initialTenant.pan || '',
    tan: initialTenant.tan || '',
    mou_reference: initialTenant.mou_reference || '',
    contract_start_date: initialTenant.contract_start_date || '',
    contract_end_date: initialTenant.contract_end_date || '',
    auto_expire_to_read_only: !!initialTenant.auto_expire_to_read_only,
    onboarding_status: initialTenant.onboarding_status || (mode === 'create' ? 'APPROVED' : 'LIVE'),
    status: initialTenant.status || 'ACTIVE',
    plan_type: initialTenant.plan_type || 'PAYG',
    active_semester_code: initialTenant.active_semester_code || '2026-ODD',
    unit_price_paise: initialTenant.unit_price_paise ?? 10000,
    gst_rate_bps: initialTenant.gst_rate_bps ?? 1800,
    seat_quota: initialTenant.seat_quota ?? '',
    max_students: initialTenant.max_students ?? '',
    max_faculty: initialTenant.max_faculty ?? '',
    max_concurrent_candidates: initialTenant.max_concurrent_candidates ?? '',
    max_storage_mb: initialTenant.max_storage_mb ?? '',
    is_sandbox: !!initialTenant.is_sandbox,
    internal_notes: initialTenant.internal_notes || '',
  }));

  const [mods, setMods] = useState(() => {
    const out = {};
    const cur = initialTenant.entitlements || {};
    catalog.forEach((m) => {
      out[m.key] = cur[m.key] !== false;
    });
    return out;
  });

  useEffect(() => {
    if (mode !== 'edit' || sec !== 'admins' || !initialTenant?.id) return undefined;
    let cancelled = false;
    platformApi.listAdmins(initialTenant.id)
      .then((r) => {
        if (!cancelled) setAdmins(r?.admins || []);
      })
      .catch((e) => {
        if (!cancelled) setErr(e?.message || 'Failed to load college admins.');
      })
      .finally(() => {
        if (!cancelled) setAdminsLoadedTid(initialTenant.id);
      });
    return () => { cancelled = true; };
  }, [mode, sec, initialTenant?.id]);

  const setField = (k, v) => setForm((p) => ({ ...p, [k]: v }));
  const enabledCount = catalog.filter((m) => mods[m.key]).length;
  const groups = Array.from(new Set(catalog.map((m) => m.group)));
  const numOrNull = (v) => (v === '' || v == null ? null : Number(v));

  const submit = async (e) => {
    e.preventDefault();
    setErr('');
    setNotice('');
    setSaving(true);
    try {
      const upRaw = String(form.unit_price_paise ?? '').trim();
      const gstRaw = String(form.gst_rate_bps ?? '').trim();
      if (upRaw === '' || !Number.isFinite(Number(upRaw)) || Number(upRaw) < 0) {
        setErr('Unit price (paise) must be a valid non-negative number.');
        return;
      }
      if (gstRaw === '' || !Number.isFinite(Number(gstRaw)) || Number(gstRaw) < 0 || Number(gstRaw) > 10000) {
        setErr('GST rate (bps) must be between 0 and 10000 (0% to 100%).');
        return;
      }
      const payload = {
        ...form,
        unit_price_paise: Math.round(Number(upRaw)),
        gst_rate_bps: Math.round(Number(gstRaw)),
        seat_quota: numOrNull(form.seat_quota),
        max_students: numOrNull(form.max_students),
        max_faculty: numOrNull(form.max_faculty),
        max_concurrent_candidates: numOrNull(form.max_concurrent_candidates),
        max_storage_mb: numOrNull(form.max_storage_mb),
      };
      if (mode === 'create') {
        payload.entitlements = mods;
      } else {
        delete payload.portal_title;
        delete payload.short_name;
      }
      await onSave(payload);
      if (mode === 'edit' && onSaveEntitlements) {
        await onSaveEntitlements(mods);
      }
    } catch (ex) {
      setErr(ex?.message || 'Save failed');
    } finally {
      setSaving(false);
    }
  };

  const handleAddAdmin = async (e) => {
    e.preventDefault();
    setErr('');
    setNotice('');
    try {
      await platformApi.createAdmin(initialTenant.id, {
        email: adminForm.email.trim().toLowerCase(),
        full_name: adminForm.full_name.trim(),
        department: adminForm.department.trim() || 'Administration',
        designation: adminForm.designation.trim() || 'College Exam Administrator',
        password: adminForm.password,
      });
      setAdminForm({ full_name: '', email: '', department: 'Administration', designation: 'College Exam Administrator', password: '' });
      setNotice('College ADMIN account created and locked to this subdomain.');
      try {
        const r = await platformApi.listAdmins(initialTenant.id);
        setAdmins(r?.admins || []);
      } catch (reErr) {
        setErr(`Admin created, but list refresh failed: ${reErr?.message || 'error'}`);
      }
    } catch (ex) {
      setErr(ex?.message || 'Unable to create admin.');
    }
  };

  const toggleAdminActive = async (a) => {
    setErr('');
    try {
      await platformApi.updateAdmin(initialTenant.id, a.id, { is_active: !a.is_active });
      const r = await platformApi.listAdmins(initialTenant.id);
      setAdmins(r?.admins || []);
      setNotice(`Admin ${a.email} ${a.is_active ? 'deactivated' : 'reactivated'}.`);
    } catch (ex) {
      setErr(ex?.message || 'Failed to update admin.');
    }
  };

  const handleResetPw = async (adminId) => {
    if (!resetPw || resetPw.length < 10) {
      setErr('New password must be at least 10 characters with upper, lower, digit, and symbol.');
      return;
    }
    setErr('');
    try {
      await platformApi.updateAdmin(initialTenant.id, adminId, { password: resetPw });
      setResetId('');
      setResetPw('');
      setNotice('Password reset & existing sessions revoked.');
    } catch (ex) {
      setErr(ex?.message || 'Password reset failed.');
    }
  };

  const facUrl = buildTenantUrl(initialTenant.slug, '/faculty');
  const baseDomain = getBaseDomain();

  return (
    <div className="f-modal-bg" role="dialog" aria-modal="true" onClick={(e) => { if (e.target === e.currentTarget && !saving) onClose?.(); }}>
      <div className="f-modal ep-wiz-modal" style={{ width: 920 }}>
        <div className="f-modal-head">
          <div>
            <h2>{mode === 'create' ? 'Onboard College' : `Manage College — ${initialTenant.display_name || initialTenant.slug}`}</h2>
            <p className="f-muted" style={{ fontSize: '.78rem', marginTop: 2 }}>
              Institutional details, GSTIN/PAN/TAN, contract quotas, licensed modules &amp; subdomain-bound Admins.
            </p>
          </div>
          {onClose && (
            <button type="button" onClick={onClose} className="f-icon-btn" aria-label="Close">
              <X size={18} />
            </button>
          )}
        </div>

        <div className="f-tabs" style={{ padding: '0 22px', marginBottom: 0 }}>
          {TABS.filter((t) => mode === 'edit' || t.id !== 'admins').map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              className={sec === id ? 'on' : ''}
              onClick={() => { setSec(id); setErr(''); setNotice(''); }}
            >
              <Icon size={14} /> {label}
              {id === 'modules' && (
                <em style={{ background: '#dbeafe', color: '#1e40af' }}>
                  {enabledCount}/{catalog.length}
                </em>
              )}
            </button>
          ))}
        </div>

        <div className="f-modal-body" style={{ minHeight: 360 }}>
          {err && <div className="f-alert">{err}</div>}
          {notice && <div className="f-info ok">{notice}</div>}

          {sec !== 'admins' ? (
            <form id="tenant-edit-form" onSubmit={submit}>
              {sec === 'identity' && (
                <div className="f-grid2">
                  <Field label="Display Name *"><input required value={form.display_name} onChange={(e) => setField('display_name', e.target.value)} /></Field>
                  <Field label="Subdomain Slug *"><input required value={form.slug} onChange={(e) => setField('slug', e.target.value.toLowerCase())} /></Field>
                  <Field label="Legal Registered Name"><input value={form.legal_name} onChange={(e) => setField('legal_name', e.target.value)} /></Field>
                  <Field label="Institution Type">
                    <CustomSelect value={form.institution_type} onChange={(v) => setField('institution_type', v)} options={INSTITUTION_TYPES} />
                  </Field>
                  <Field label="Affiliation Body"><input value={form.affiliation_body} onChange={(e) => setField('affiliation_body', e.target.value)} /></Field>
                  <Field label="AISHE / Affiliation Code"><input value={form.affiliation_code} onChange={(e) => setField('affiliation_code', e.target.value)} /></Field>
                  <Field label="Official Website"><input value={form.website_url} onChange={(e) => setField('website_url', e.target.value)} /></Field>
                  <Field label="Custom Domain (optional)"><input value={form.custom_domain} onChange={(e) => setField('custom_domain', e.target.value)} /></Field>
                </div>
              )}

              {sec === 'address' && (
                <div className="f-grid2">
                  <Field label="Address Line 1"><input value={form.address_line1} onChange={(e) => setField('address_line1', e.target.value)} /></Field>
                  <Field label="Address Line 2"><input value={form.address_line2} onChange={(e) => setField('address_line2', e.target.value)} /></Field>
                  <Field label="City"><input value={form.city} onChange={(e) => setField('city', e.target.value)} /></Field>
                  <Field label="District"><input value={form.district} onChange={(e) => setField('district', e.target.value)} /></Field>
                  <Field label="State"><input value={form.state} onChange={(e) => setField('state', e.target.value)} /></Field>
                  <Field label="GST State Code (2-digit)"><input value={form.state_code} onChange={(e) => setField('state_code', e.target.value)} /></Field>
                  <Field label="Postal / PIN Code"><input value={form.postal_code} onChange={(e) => setField('postal_code', e.target.value)} /></Field>
                  <Field label="Country"><input value={form.country} onChange={(e) => setField('country', e.target.value)} /></Field>
                  <Field label="GSTIN (15-char)"><input value={form.gstin} onChange={(e) => setField('gstin', e.target.value.toUpperCase())} /></Field>
                  <Field label="PAN (10-char)"><input value={form.pan} onChange={(e) => setField('pan', e.target.value.toUpperCase())} /></Field>
                  <Field label="TAN (10-char)"><input value={form.tan} onChange={(e) => setField('tan', e.target.value.toUpperCase())} /></Field>
                  <Field label="Billing Address">
                    <label className="f-inline" style={{ marginTop: 8 }}>
                      <input type="checkbox" checked={form.billing_same_as_address} onChange={(e) => setField('billing_same_as_address', e.target.checked)} />
                      <span>Same as registered address</span>
                    </label>
                  </Field>
                  {!form.billing_same_as_address && (
                    <Field label="Separate Billing Address" full>
                      <textarea rows={2} value={form.billing_address} onChange={(e) => setField('billing_address', e.target.value)} />
                    </Field>
                  )}
                </div>
              )}

              {sec === 'contacts' && (
                <div className="f-grid2">
                  <Field label="Primary Contact Name"><input value={form.primary_contact_name} onChange={(e) => setField('primary_contact_name', e.target.value)} /></Field>
                  <Field label="Primary Designation"><input value={form.primary_contact_designation} onChange={(e) => setField('primary_contact_designation', e.target.value)} /></Field>
                  <Field label="Primary Email"><input type="email" value={form.primary_contact_email} onChange={(e) => setField('primary_contact_email', e.target.value)} /></Field>
                  <Field label="Primary Phone"><input value={form.primary_contact_phone} onChange={(e) => setField('primary_contact_phone', e.target.value)} /></Field>
                  <Field label="Technical / Lab IT Name"><input value={form.tech_contact_name} onChange={(e) => setField('tech_contact_name', e.target.value)} /></Field>
                  <Field label="Technical Email"><input type="email" value={form.tech_contact_email} onChange={(e) => setField('tech_contact_email', e.target.value)} /></Field>
                  <Field label="Technical Phone"><input value={form.tech_contact_phone} onChange={(e) => setField('tech_contact_phone', e.target.value)} /></Field>
                  <Field label="Billing Contact Name"><input value={form.billing_contact_name} onChange={(e) => setField('billing_contact_name', e.target.value)} /></Field>
                  <Field label="Billing Email"><input type="email" value={form.billing_contact_email} onChange={(e) => setField('billing_contact_email', e.target.value)} /></Field>
                  <Field label="Billing Phone"><input value={form.billing_contact_phone} onChange={(e) => setField('billing_contact_phone', e.target.value)} /></Field>
                </div>
              )}

              {sec === 'contract' && (
                <div className="f-grid3">
                  <Field label="Onboarding Status">
                    <CustomSelect value={form.onboarding_status} onChange={(v) => setField('onboarding_status', v)} options={ONBOARDING_STATUSES} />
                  </Field>
                  <Field label="Billing Status">
                    <CustomSelect value={form.status} onChange={(v) => setField('status', v)} options={BILLING_STATUSES} />
                  </Field>
                  <Field label="Plan Type">
                    <CustomSelect value={form.plan_type} onChange={(v) => setField('plan_type', v)} options={PLAN_OPTIONS} />
                  </Field>
                  <Field label="Active Semester Code"><input value={form.active_semester_code} onChange={(e) => setField('active_semester_code', e.target.value.toUpperCase())} /></Field>
                  <Field label="Unit Price (paise, 10000 = ₹100)"><input type="number" min="0" value={form.unit_price_paise} onChange={(e) => setField('unit_price_paise', e.target.value)} /></Field>
                  <Field label="GST Rate (bps, 1800 = 18%)"><input type="number" min="0" max="10000" value={form.gst_rate_bps} onChange={(e) => setField('gst_rate_bps', e.target.value)} /></Field>
                  <Field label="SEAT_PACK Quota"><input type="number" min="0" value={form.seat_quota} onChange={(e) => setField('seat_quota', e.target.value)} placeholder="Unlimited" /></Field>
                  <Field label="Max Students"><input type="number" min="0" value={form.max_students} onChange={(e) => setField('max_students', e.target.value)} placeholder="Unlimited" /></Field>
                  <Field label="Max Faculty"><input type="number" min="0" value={form.max_faculty} onChange={(e) => setField('max_faculty', e.target.value)} placeholder="Unlimited" /></Field>
                  <Field label="Max Concurrent Candidates"><input type="number" min="0" value={form.max_concurrent_candidates} onChange={(e) => setField('max_concurrent_candidates', e.target.value)} placeholder="Global" /></Field>
                  <Field label="Max Storage (MB)"><input type="number" min="0" value={form.max_storage_mb} onChange={(e) => setField('max_storage_mb', e.target.value)} placeholder="Unlimited" /></Field>
                  <Field label="MOU / PO Reference"><input value={form.mou_reference} onChange={(e) => setField('mou_reference', e.target.value)} /></Field>
                  <Field label="Contract Start Date"><input type="date" value={form.contract_start_date} onChange={(e) => setField('contract_start_date', e.target.value)} /></Field>
                  <Field label="Contract End Date"><input type="date" value={form.contract_end_date} onChange={(e) => setField('contract_end_date', e.target.value)} /></Field>
                  <Field label="Options">
                    <div style={{ display: 'grid', gap: 6, marginTop: 6, fontSize: '.8rem' }}>
                      <label className="f-inline"><input type="checkbox" checked={form.auto_expire_to_read_only} onChange={(e) => setField('auto_expire_to_read_only', e.target.checked)} /> Auto READ_ONLY on expiry</label>
                      <label className="f-inline"><input type="checkbox" checked={form.is_sandbox} onChange={(e) => setField('is_sandbox', e.target.checked)} /> Sandbox / billing exempt</label>
                    </div>
                  </Field>
                  <Field label="Internal Platform Notes (SUPER_ADMIN only)" full>
                    <textarea rows={2} value={form.internal_notes} onChange={(e) => setField('internal_notes', e.target.value)} />
                  </Field>
                </div>
              )}

              {sec === 'modules' && (
                <div>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 12 }}>
                    <span className="f-muted" style={{ fontSize: '.76rem', fontWeight: 700 }}>Presets:</span>
                    {Object.entries(presets).map(([pk, pinfo]) => (
                      <button key={pk} type="button" className="f-btn sm" onClick={() => setMods({ ...pinfo.modules })}>{pinfo.label}</button>
                    ))}
                    <span style={{ marginLeft: 'auto', fontSize: '.78rem', fontWeight: 700, color: '#1e40af' }}>
                      {enabledCount} / {catalog.length} enabled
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
                            <input type="checkbox" checked={!!mods[m.key]} onChange={(e) => setMods((p) => ({ ...p, [m.key]: e.target.checked }))} />
                            <div><b>{m.label}</b><small>{m.description}</small></div>
                          </label>
                        ))}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </form>
          ) : (
            <div>
              <div className="ep-info-banner" style={{ marginBottom: 14 }}>
                <ShieldCheck size={18} style={{ color: '#0f766e', flexShrink: 0 }} />
                <div>
                  College Admin accounts below are strictly locked to <code>{facUrl || `${initialTenant.slug}.${baseDomain}/faculty`}</code> and blocked on every other college subdomain and on <code>admin.{baseDomain}</code>.
                </div>
              </div>

              <div className="f-table-wrap" style={{ marginBottom: 16 }}>
                <table className="f-table">
                  <thead>
                    <tr><th>Email / Gmail ID</th><th>Name</th><th>Designation</th><th>Status</th><th>Last Login</th><th>Actions</th></tr>
                  </thead>
                  <tbody>
                    {adminsLoading ? (
                      <tr><td colSpan={6} style={{ textAlign: 'center', color: '#64748b' }}>Loading admins…</td></tr>
                    ) : admins.length === 0 ? (
                      <tr><td colSpan={6} style={{ textAlign: 'center', color: '#64748b' }}>No College ADMIN accounts yet. Add one below.</td></tr>
                    ) : admins.map((a) => (
                      <tr key={a.id}>
                        <td className="mono">{a.email}</td>
                        <td><b>{a.full_name}</b></td>
                        <td>{a.designation || '—'}</td>
                        <td><span className={`ep-status-pill ${a.is_active ? 'active' : 'suspended'}`}>{a.is_active ? 'ACTIVE' : 'DISABLED'}</span></td>
                        <td className="f-muted nowrap">{a.last_login_at ? String(a.last_login_at).slice(0, 16).replace('T', ' ') : 'Never'}</td>
                        <td>
                          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                            <button type="button" className="f-btn sm" onClick={() => { setResetId(resetId === a.id ? '' : a.id); setResetPw(generateStrongPassword(14)); }}>
                              <KeyRound size={12} /> Reset PW
                            </button>
                            <button type="button" className="f-btn sm f-btn-ghost" onClick={() => toggleAdminActive(a)}>
                              {a.is_active ? 'Disable' : 'Enable'}
                            </button>
                          </div>
                          {resetId === a.id && (
                            <div style={{ display: 'flex', gap: 4, marginTop: 6 }}>
                              <input className="f-input sm" type="password" minLength={10} autoComplete="new-password" placeholder="Min 10 chars" value={resetPw} onChange={(e) => setResetPw(e.target.value)} style={{ width: 150 }} />
                              <button type="button" className="f-btn sm f-btn-primary" onClick={() => handleResetPw(a.id)}>Save</button>
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <form onSubmit={handleAddAdmin} style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: 10, padding: 14 }}>
                <div className="f-section-title" style={{ marginTop: 0 }}><UserPlus size={13} /> Add College ADMIN ({initialTenant.slug})</div>
                <div className="f-grid3">
                  <Field label="Full Name *"><input required value={adminForm.full_name} onChange={(e) => setAdminForm((p) => ({ ...p, full_name: e.target.value }))} placeholder="Dr. Name" /></Field>
                  <Field label="Email / Gmail ID *"><input type="email" required value={adminForm.email} onChange={(e) => setAdminForm((p) => ({ ...p, email: e.target.value }))} placeholder="admin@gmail.com" /></Field>
                  <Field label="Password *">
                    <div style={{ display: 'flex', gap: 4 }}>
                      <div className="f-input-icon" style={{ flex: 1 }}>
                        <KeyRound size={14} />
                        <input required minLength={10} autoComplete="new-password" type={showPw ? 'text' : 'password'} value={adminForm.password} onChange={(e) => setAdminForm((p) => ({ ...p, password: e.target.value }))} placeholder="Min 10 chars" />
                        <button type="button" className="f-pw-toggle" onClick={() => setShowPw((v) => !v)}>{showPw ? <EyeOff size={14} /> : <Eye size={14} />}</button>
                      </div>
                      <button type="button" className="f-btn sm" onClick={() => { setAdminForm((p) => ({ ...p, password: generateStrongPassword(14) })); setShowPw(true); }} title="Generate strong password"><RefreshCw size={12} /></button>
                    </div>
                  </Field>
                </div>
                <button type="submit" className="f-btn f-btn-primary sm"><UserPlus size={13} /> Create College Admin</button>
              </form>
            </div>
          )}
        </div>

        <div className="f-modal-foot">
          <button type="button" onClick={onClose} className="f-btn f-btn-ghost">Close</button>
          {sec !== 'admins' && (
            <button type="submit" form="tenant-edit-form" disabled={saving} className="f-btn f-btn-primary">
              <Save size={14} /> {saving ? 'Saving…' : 'Save Profile & Modules'}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
