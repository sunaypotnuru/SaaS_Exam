import React, { useState } from 'react';
import { Building2, MapPin, Users, FileText, SlidersHorizontal, Save, X } from 'lucide-react';

const INSTITUTION_TYPES = [
  '',
  'UNIVERSITY',
  'AUTONOMOUS_COLLEGE',
  'AFFILIATED_COLLEGE',
  'INSTITUTE',
  'COACHING',
  'OTHER',
];

const ONBOARDING_STATUSES = ['PENDING_REVIEW', 'APPROVED', 'LIVE', 'SUSPENDED', 'CHURNED'];

const TABS = [
  { id: 'identity', label: 'Identity & Domain', icon: Building2 },
  { id: 'address', label: 'Address & Tax', icon: MapPin },
  { id: 'contacts', label: 'Key Contacts', icon: Users },
  { id: 'contract', label: 'Contract & Quotas', icon: FileText },
  { id: 'modules', label: 'Licensed Modules', icon: SlidersHorizontal },
];

const inp = {
  width: '100%',
  boxSizing: 'border-box',
  padding: '8px 10px',
  borderRadius: 7,
  border: '1px solid #cbd5e1',
  fontSize: '0.84rem',
  background: '#fff',
  color: '#0f172a',
};

const lbl = {
  display: 'block',
  fontSize: '0.73rem',
  fontWeight: 700,
  color: '#475569',
  marginBottom: 4,
};

const grid2 = {
  display: 'grid',
  gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
  gap: 12,
};

function Field({ label, children, full }) {
  return (
    <div style={full ? { gridColumn: '1 / -1' } : undefined}>
      <label style={lbl}>{label}</label>
      {children}
    </div>
  );
}

export default function TenantOnboardingEditor({
  mode = 'edit',
  initialTenant = {},
  catalog = [],
  presets = {},
  onSave,
  onSaveEntitlements,
  onClose,
}) {
  const [sec, setSec] = useState('identity');
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState('');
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
    country: initialTenant.country || 'India',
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

  const setField = (k, v) => setForm((p) => ({ ...p, [k]: v }));
  const enabledCount = catalog.filter((m) => mods[m.key]).length;
  const groups = Array.from(new Set(catalog.map((m) => m.group)));

  const numOrNull = (v) => (v === '' || v == null ? null : Number(v));

  const submit = async (e) => {
    e.preventDefault();
    setErr('');
    setSaving(true);
    try {
      const payload = {
        ...form,
        unit_price_paise: Number(form.unit_price_paise || 0),
        gst_rate_bps: Number(form.gst_rate_bps || 0),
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
        delete payload.status; // keep status control clear or include if changed
        payload.status = form.status;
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

  return (
    <div style={{ background: '#fff', border: '1px solid #cbd5e1', borderRadius: 12, padding: 18, marginBottom: 16 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
        <div>
          <h3 style={{ margin: 0, fontSize: '1.05rem', color: '#0f172a' }}>
            {mode === 'create' ? 'Onboard New Institution' : `Edit Institution Profile — ${initialTenant.display_name || initialTenant.slug}`}
          </h3>
          <div style={{ fontSize: '.76rem', color: '#64748b' }}>
            Business &amp; tax identifiers only (GSTIN/PAN/TAN/AISHE). No personal government IDs collected.
          </div>
        </div>
        {onClose && (
          <button type="button" onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#64748b' }}>
            <X size={18} />
          </button>
        )}
      </div>

      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', borderBottom: '1px solid #e2e8f0', paddingBottom: 8, marginBottom: 14 }}>
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => setSec(id)}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              padding: '6px 12px',
              borderRadius: 7,
              border: '1px solid ' + (sec === id ? '#1e40af' : '#e2e8f0'),
              background: sec === id ? '#eff6ff' : '#fff',
              color: sec === id ? '#1e3a8a' : '#475569',
              fontSize: '.79rem',
              fontWeight: 700,
              cursor: 'pointer',
            }}
          >
            <Icon size={14} /> {label}
            {id === 'modules' && (
              <span style={{ fontSize: '.7rem', background: '#1e40af', color: '#fff', borderRadius: 999, padding: '1px 6px' }}>
                {enabledCount}/{catalog.length}
              </span>
            )}
          </button>
        ))}
      </div>

      <form onSubmit={submit}>
        {sec === 'identity' && (
          <div style={grid2}>
            <Field label="Display Name *"><input style={inp} required value={form.display_name} onChange={(e) => setField('display_name', e.target.value)} placeholder="ABC Institute of Technology" /></Field>
            <Field label="Subdomain Slug *"><input style={inp} required value={form.slug} onChange={(e) => setField('slug', e.target.value.toLowerCase())} placeholder="abcit" /></Field>
            <Field label="Legal Registered Name"><input style={inp} value={form.legal_name} onChange={(e) => setField('legal_name', e.target.value)} placeholder="ABC Educational Trust" /></Field>
            <Field label="Institution Type">
              <select style={inp} value={form.institution_type} onChange={(e) => setField('institution_type', e.target.value)}>
                {INSTITUTION_TYPES.map((t) => <option key={t} value={t}>{t || '— Select —'}</option>)}
              </select>
            </Field>
            <Field label="Affiliation Body"><input style={inp} value={form.affiliation_body} onChange={(e) => setField('affiliation_body', e.target.value)} placeholder="AICTE / UGC / Affiliating Univ" /></Field>
            <Field label="AISHE / Affiliation Code"><input style={inp} value={form.affiliation_code} onChange={(e) => setField('affiliation_code', e.target.value)} placeholder="C-12345" /></Field>
            <Field label="Official Website"><input style={inp} value={form.website_url} onChange={(e) => setField('website_url', e.target.value)} placeholder="https://www.abcit.edu.in" /></Field>
            <Field label="Custom Domain (optional)"><input style={inp} value={form.custom_domain} onChange={(e) => setField('custom_domain', e.target.value)} placeholder="exams.abcit.edu.in" /></Field>
            {mode === 'create' && (
              <>
                <Field label="Short Name"><input style={inp} value={form.short_name} onChange={(e) => setField('short_name', e.target.value)} placeholder="ABCIT" /></Field>
                <Field label="Portal Title"><input style={inp} value={form.portal_title} onChange={(e) => setField('portal_title', e.target.value)} placeholder="Online Examination System" /></Field>
              </>
            )}
          </div>
        )}

        {sec === 'address' && (
          <div style={grid2}>
            <Field label="Address Line 1"><input style={inp} value={form.address_line1} onChange={(e) => setField('address_line1', e.target.value)} /></Field>
            <Field label="Address Line 2"><input style={inp} value={form.address_line2} onChange={(e) => setField('address_line2', e.target.value)} /></Field>
            <Field label="City"><input style={inp} value={form.city} onChange={(e) => setField('city', e.target.value)} /></Field>
            <Field label="District"><input style={inp} value={form.district} onChange={(e) => setField('district', e.target.value)} /></Field>
            <Field label="State"><input style={inp} value={form.state} onChange={(e) => setField('state', e.target.value)} /></Field>
            <Field label="GST State Code (2-digit)"><input style={inp} value={form.state_code} onChange={(e) => setField('state_code', e.target.value)} placeholder="27 (Maharashtra)" /></Field>
            <Field label="Postal / PIN Code"><input style={inp} value={form.postal_code} onChange={(e) => setField('postal_code', e.target.value)} placeholder="400001" /></Field>
            <Field label="Country"><input style={inp} value={form.country} onChange={(e) => setField('country', e.target.value)} /></Field>
            <Field label="GSTIN (15-char)"><input style={inp} value={form.gstin} onChange={(e) => setField('gstin', e.target.value.toUpperCase())} placeholder="27ABCDE1234F1Z5" /></Field>
            <Field label="PAN (10-char)"><input style={inp} value={form.pan} onChange={(e) => setField('pan', e.target.value.toUpperCase())} placeholder="ABCDE1234F" /></Field>
            <Field label="TAN (10-char)"><input style={inp} value={form.tan} onChange={(e) => setField('tan', e.target.value.toUpperCase())} placeholder="ABCD12345E" /></Field>
            <Field label="Billing Same as Address">
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '.83rem', marginTop: 8 }}>
                <input type="checkbox" checked={form.billing_same_as_address} onChange={(e) => setField('billing_same_as_address', e.target.checked)} />
                Use registered address for GST invoices
              </label>
            </Field>
            {!form.billing_same_as_address && (
              <Field label="Separate Billing Address" full>
                <textarea style={{ ...inp, minHeight: 56 }} value={form.billing_address} onChange={(e) => setField('billing_address', e.target.value)} />
              </Field>
            )}
          </div>
        )}

        {sec === 'contacts' && (
          <div style={grid2}>
            <Field label="Primary Contact Name"><input style={inp} value={form.primary_contact_name} onChange={(e) => setField('primary_contact_name', e.target.value)} /></Field>
            <Field label="Primary Designation"><input style={inp} value={form.primary_contact_designation} onChange={(e) => setField('primary_contact_designation', e.target.value)} /></Field>
            <Field label="Primary Email"><input style={inp} type="email" value={form.primary_contact_email} onChange={(e) => setField('primary_contact_email', e.target.value)} /></Field>
            <Field label="Primary Phone"><input style={inp} value={form.primary_contact_phone} onChange={(e) => setField('primary_contact_phone', e.target.value)} /></Field>
            <Field label="Technical / Lab IT Name"><input style={inp} value={form.tech_contact_name} onChange={(e) => setField('tech_contact_name', e.target.value)} /></Field>
            <Field label="Technical Email"><input style={inp} type="email" value={form.tech_contact_email} onChange={(e) => setField('tech_contact_email', e.target.value)} /></Field>
            <Field label="Technical Phone"><input style={inp} value={form.tech_contact_phone} onChange={(e) => setField('tech_contact_phone', e.target.value)} /></Field>
            <Field label="Billing Contact Name"><input style={inp} value={form.billing_contact_name} onChange={(e) => setField('billing_contact_name', e.target.value)} /></Field>
            <Field label="Billing Email"><input style={inp} type="email" value={form.billing_contact_email} onChange={(e) => setField('billing_contact_email', e.target.value)} /></Field>
            <Field label="Billing Phone"><input style={inp} value={form.billing_contact_phone} onChange={(e) => setField('billing_contact_phone', e.target.value)} /></Field>
          </div>
        )}

        {sec === 'contract' && (
          <div style={grid2}>
            <Field label="Onboarding Status">
              <select style={inp} value={form.onboarding_status} onChange={(e) => setField('onboarding_status', e.target.value)}>
                {ONBOARDING_STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </Field>
            <Field label="Billing Status">
              <select style={inp} value={form.status} onChange={(e) => setField('status', e.target.value)}>
                {['ACTIVE', 'GRACE', 'READ_ONLY', 'SUSPENDED'].map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
            </Field>
            <Field label="Plan Type">
              <select style={inp} value={form.plan_type} onChange={(e) => setField('plan_type', e.target.value)}>
                <option value="PAYG">PAYG (Pay-As-You-Go)</option>
                <option value="SEAT_PACK">SEAT_PACK (Prepaid Quota)</option>
              </select>
            </Field>
            <Field label="Active Semester Code"><input style={inp} value={form.active_semester_code} onChange={(e) => setField('active_semester_code', e.target.value.toUpperCase())} /></Field>
            <Field label="Unit Price (paise, 10000 = ₹100)"><input style={inp} type="number" min="0" value={form.unit_price_paise} onChange={(e) => setField('unit_price_paise', e.target.value)} /></Field>
            <Field label="GST Rate (bps, 1800 = 18%)"><input style={inp} type="number" min="0" max="10000" value={form.gst_rate_bps} onChange={(e) => setField('gst_rate_bps', e.target.value)} /></Field>
            <Field label="SEAT_PACK Quota (blank = unlimited)"><input style={inp} type="number" min="0" value={form.seat_quota} onChange={(e) => setField('seat_quota', e.target.value)} /></Field>
            <Field label="Max Active Students (blank = ∞)"><input style={inp} type="number" min="0" value={form.max_students} onChange={(e) => setField('max_students', e.target.value)} /></Field>
            <Field label="Max Active Faculty (blank = ∞)"><input style={inp} type="number" min="0" value={form.max_faculty} onChange={(e) => setField('max_faculty', e.target.value)} /></Field>
            <Field label="Max Concurrent Candidates (blank = global)"><input style={inp} type="number" min="0" value={form.max_concurrent_candidates} onChange={(e) => setField('max_concurrent_candidates', e.target.value)} /></Field>
            <Field label="MOU / PO Reference"><input style={inp} value={form.mou_reference} onChange={(e) => setField('mou_reference', e.target.value)} /></Field>
            <Field label="Contract Start Date"><input style={inp} type="date" value={form.contract_start_date} onChange={(e) => setField('contract_start_date', e.target.value)} /></Field>
            <Field label="Contract End Date"><input style={inp} type="date" value={form.contract_end_date} onChange={(e) => setField('contract_end_date', e.target.value)} /></Field>
            <Field label="Options">
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 4, fontSize: '.82rem' }}>
                <label style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <input type="checkbox" checked={form.auto_expire_to_read_only} onChange={(e) => setField('auto_expire_to_read_only', e.target.checked)} />
                  Auto-switch to READ_ONLY after contract end date
                </label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <input type="checkbox" checked={form.is_sandbox} onChange={(e) => setField('is_sandbox', e.target.checked)} />
                  Sandbox / Demo Tenant (billing exempt)
                </label>
              </div>
            </Field>
            <Field label="Internal Platform Notes (SUPER_ADMIN ONLY — never shown to college)" full>
              <textarea style={{ ...inp, minHeight: 60 }} value={form.internal_notes} onChange={(e) => setField('internal_notes', e.target.value)} />
            </Field>
          </div>
        )}

        {sec === 'modules' && (
          <div>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 12 }}>
              <span style={{ fontSize: '.76rem', fontWeight: 700, color: '#475569' }}>Presets:</span>
              {Object.entries(presets).map(([pk, pinfo]) => (
                <button
                  key={pk}
                  type="button"
                  onClick={() => setMods({ ...pinfo.modules })}
                  style={{ padding: '5px 10px', borderRadius: 6, border: '1px solid #cbd5e1', background: '#f8fafc', fontSize: '.76rem', fontWeight: 600, cursor: 'pointer' }}
                >
                  {pinfo.label}
                </button>
              ))}
              <span style={{ marginLeft: 'auto', fontSize: '.78rem', fontWeight: 700, color: '#1e40af' }}>
                {enabledCount} / {catalog.length} modules enabled
              </span>
            </div>
            <div style={{ background: '#fffbeb', border: '1px solid #fcd34d', color: '#92400e', borderRadius: 8, padding: '8px 12px', fontSize: '.77rem', marginBottom: 12 }}>
              Disabling a module blocks new slots/launches/calls immediately with HTTP <code>403 MODULE_DISABLED</code>. In-flight coding/MCQ exams can still save and submit. Note: <b>GPU / CUDA Acceleration</b> allocates dedicated cost-center resources.
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 12 }}>
              {groups.map((grp) => (
                <div key={grp} style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 12 }}>
                  <div style={{ fontSize: '.72rem', fontWeight: 800, textTransform: 'uppercase', color: '#64748b', marginBottom: 8 }}>{grp}</div>
                  {catalog.filter((m) => m.group === grp).map((m) => (
                    <label key={m.key} style={{ display: 'flex', alignItems: 'flex-start', gap: 8, padding: '6px 0', borderBottom: '1px solid #f1f5f9', cursor: 'pointer' }}>
                      <input
                        type="checkbox"
                        checked={!!mods[m.key]}
                        onChange={(e) => setMods((p) => ({ ...p, [m.key]: e.target.checked }))}
                        style={{ marginTop: 3 }}
                      />
                      <div>
                        <div style={{ fontSize: '.81rem', fontWeight: 600, color: '#0f172a' }}>{m.label}</div>
                        <div style={{ fontSize: '.71rem', color: '#64748b' }}>{m.description}</div>
                      </div>
                    </label>
                  ))}
                </div>
              ))}
            </div>
          </div>
        )}

        {err && (
          <div style={{ marginTop: 12, background: '#fef2f2', border: '1px solid #fecaca', color: '#991b1b', borderRadius: 8, padding: '8px 12px', fontSize: '.82rem' }}>
            {err}
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 16 }}>
          {onClose && (
            <button type="button" onClick={onClose} style={{ padding: '8px 14px', borderRadius: 7, border: '1px solid #cbd5e1', background: '#fff', fontWeight: 600, cursor: 'pointer' }}>
              Cancel
            </button>
          )}
          <button type="submit" disabled={saving} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '8px 16px', borderRadius: 7, border: 'none', background: '#1e40af', color: '#fff', fontWeight: 700, cursor: 'pointer' }}>
            <Save size={14} /> {saving ? 'Saving…' : (mode === 'create' ? 'Create Institution' : 'Save Profile & Modules')}
          </button>
        </div>
      </form>
    </div>
  );
}
