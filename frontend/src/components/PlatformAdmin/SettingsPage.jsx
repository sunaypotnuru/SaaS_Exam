import React, { useEffect, useState } from 'react';
import {
  Building2,
  Globe,
  Inbox,
  KeyRound,
  Palette,
  Plus,
  School,
  ShieldCheck,
  Trash2,
  Upload,
  Users,
} from 'lucide-react';
import { platformApi } from '../../services/api';
import { useBranding } from '../../hooks/useBranding';
import { readFileAsDataUrl } from './themePalettes';
import { fmtTime, isBankConfigured } from './platformUtils';
import PublicSiteCmsTab from './PublicSiteCmsTab';
import ConnectedCollegesTab from './ConnectedCollegesTab';
import SalesInquiriesTab from './SalesInquiriesTab';

export default function SettingsPage({
  initialTab = 'branding',
  platConfig,
  bankForm,
  setBankForm,
  allowedSacCodes = ['998315', '998314'],
  bankLoadError = '',
  platAdmins = [],
  setPlatAdmins,
  onPlatformBrandingSaved,
  flash,
}) {
  const { setBrandingState } = useBranding();
  const [tab, setTab] = useState(initialTab);

  const [platBrand, setPlatBrand] = useState({
    platform_name: 'ExamProctor',
    console_subtitle: 'Super Admin Console',
    logo_url: '',
    favicon_url: '',
  });
  const [brandLoaded, setBrandLoaded] = useState(false);
  const [brandSaving, setBrandSaving] = useState(false);
  const [bankSaving, setBankSaving] = useState(false);
  const [newPlatAdmin, setNewPlatAdmin] = useState({ email: '', full_name: '', password: '' });
  const [adminBusy, setAdminBusy] = useState(false);
  const [resetTarget, setResetTarget] = useState({ id: '', email: '', password: '' });

  useEffect(() => {
    let cancelled = false;
    platformApi.getPlatformBranding()
      .then((r) => {
        if (cancelled) return;
        if (r?.branding) {
          setPlatBrand({
            platform_name: r.branding.platform_name || 'ExamProctor',
            console_subtitle: r.branding.console_subtitle || 'Super Admin Console',
            logo_url: r.branding.logo_url || '',
            favicon_url: r.branding.favicon_url || '',
          });
        }
        setBrandLoaded(true);
      })
      .catch((e) => {
        if (!cancelled) {
          setBrandLoaded(true);
          flash(e?.message || 'Failed to load platform branding.', 'err');
        }
      });
    return () => { cancelled = true; };
  }, [flash]);

  const handleUpload = async (field, file, maxBytes) => {
    if (!file) return;
    const maxChars = field === 'favicon_url'
      ? (platConfig?.max_favicon_chars || 500_000)
      : (platConfig?.max_logo_chars || 2_500_000);
    try {
      const url = await readFileAsDataUrl(file, maxBytes, maxChars);
      setPlatBrand((prev) => ({ ...prev, [field]: url }));
    } catch (ex) {
      flash(ex.message, 'err');
    }
  };

  const savePlatBrand = async (e) => {
    e.preventDefault();
    if (!platBrand.platform_name.trim()) {
      flash('Platform name cannot be empty.', 'err');
      return;
    }
    setBrandSaving(true);
    try {
      const r = await platformApi.updatePlatformBranding(platBrand);
      const saved = r?.branding || platBrand;
      setPlatBrand(saved);
      setBrandingState({
        platform_name: saved.platform_name,
        display_name: saved.platform_name,
        institution_name: saved.platform_name,
        console_subtitle: saved.console_subtitle,
        portal_title: `${saved.platform_name} — ${saved.console_subtitle}`,
        logo_url: saved.logo_url,
        favicon_url: saved.favicon_url,
      });
      onPlatformBrandingSaved?.(saved);
      flash('Platform branding saved.');
    } catch (ex) {
      flash(ex.message, 'err');
    } finally {
      setBrandSaving(false);
    }
  };

  const saveBank = async (e) => {
    e.preventDefault();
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
    } catch (ex) {
      flash(ex.message, 'err');
    } finally {
      setBankSaving(false);
    }
  };

  const activeAdminCount = platAdmins.filter((a) => a.is_active).length;

  return (
    <>
      <div className="f-page-head">
        <div>
          <h1>Platform Settings</h1>
          <p>Configure Super Admin console branding, GST invoice supplier bank details, and Founder SUPER_ADMIN logins.</p>
        </div>
      </div>

      <div className="f-tabs" role="tablist" aria-label="Settings sections" style={{ marginBottom: 16, flexWrap: 'wrap' }}>
        <button type="button" role="tab" aria-selected={tab === 'branding'} className={tab === 'branding' ? 'on' : ''} onClick={() => setTab('branding')}>
          <Palette size={15} /> Platform Branding
        </button>
        <button type="button" role="tab" aria-selected={tab === 'bank'} className={tab === 'bank' ? 'on' : ''} onClick={() => setTab('bank')}>
          <Building2 size={15} /> Supplier &amp; Bank Details
        </button>
        <button type="button" role="tab" aria-selected={tab === 'admins'} className={tab === 'admins' ? 'on' : ''} onClick={() => setTab('admins')}>
          <Users size={15} /> Admin Logins
        </button>
        <button type="button" role="tab" aria-selected={tab === 'website'} className={tab === 'website' ? 'on' : ''} onClick={() => setTab('website')}>
          <Globe size={15} /> Public Website
        </button>
        <button type="button" role="tab" aria-selected={tab === 'partners'} className={tab === 'partners' ? 'on' : ''} onClick={() => setTab('partners')}>
          <School size={15} /> Connected Colleges
        </button>
        <button type="button" role="tab" aria-selected={tab === 'inquiries'} className={tab === 'inquiries' ? 'on' : ''} onClick={() => setTab('inquiries')}>
          <Inbox size={15} /> Sales Inquiries
        </button>
      </div>

      {tab === 'branding' && (
        <form className="f-card" onSubmit={savePlatBrand}>
          <div className="f-card-head">
            <h3><Palette size={16} /> Platform Console Branding</h3>
            <span className="f-sub">Applies only to the Super Admin console &amp; invoice headers</span>
          </div>
          <p className="f-sub" style={{ marginTop: 0, marginBottom: 14 }}>
            Individual college portals keep their own logos, favicons, and themes configured inside <b>Colleges → Branding &amp; Theme</b>.
          </p>
          <div className="f-grid2" style={{ marginBottom: 14 }}>
            <label className="f-field">
              <span>Platform Name</span>
              <input
                required
                maxLength={80}
                value={platBrand.platform_name}
                onChange={(e) => setPlatBrand((p) => ({ ...p, platform_name: e.target.value }))}
                placeholder="ExamProctor"
              />
            </label>
            <label className="f-field">
              <span>Console Subtitle</span>
              <input
                maxLength={120}
                value={platBrand.console_subtitle}
                onChange={(e) => setPlatBrand((p) => ({ ...p, console_subtitle: e.target.value }))}
                placeholder="Super Admin Console"
              />
            </label>
          </div>

          <div className="f-grid2" style={{ marginBottom: 14 }}>
            <div className="f-field" style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 12, background: '#f8fafc' }}>
              <span><b>Platform Logo</b> (Sidebar, Login &amp; Invoice Header)</span>
              <div className="f-sub" style={{ marginBottom: 8 }}>PNG, JPEG, or WebP (horizontal or square mark). SVG files are blocked for security.</div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                {platBrand.logo_url ? (
                  <img src={platBrand.logo_url} alt="Platform logo preview" style={{ width: 44, height: 44, borderRadius: 9, objectFit: 'contain', background: '#fff', border: '1px solid #e2e8f0', padding: 3 }} />
                ) : (
                  <div className="ep-sa-brand-icon" style={{ width: 44, height: 44 }}><ShieldCheck size={22} /></div>
                )}
                <label className="f-btn sm" style={{ cursor: 'pointer' }}>
                  <Upload size={13} /> Upload Logo
                  <input
                    type="file"
                    hidden
                    accept="image/png,image/jpeg,image/webp"
                    onChange={(e) => {
                      handleUpload('logo_url', e.target.files?.[0], Math.floor((platConfig?.max_logo_chars || 2_500_000) * 0.72));
                      e.target.value = '';
                    }}
                  />
                </label>
                {platBrand.logo_url && (
                  <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setPlatBrand((p) => ({ ...p, logo_url: '' }))}>
                    <Trash2 size={13} /> Reset to Default
                  </button>
                )}
              </div>
            </div>

            <div className="f-field" style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 12, background: '#f8fafc' }}>
              <span><b>Platform Favicon</b> (Browser Tab Icon)</span>
              <div className="f-sub" style={{ marginBottom: 8 }}>Small square icon shown in the browser tab (PNG/JPEG/WebP, 32×32 or 64×64 recommended; falls back to <code>favicon.png</code>).</div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                {platBrand.favicon_url ? (
                  <img src={platBrand.favicon_url} alt="Platform favicon preview" style={{ width: 32, height: 32, borderRadius: 6, objectFit: 'contain', background: '#fff', border: '1px solid #e2e8f0', padding: 2 }} />
                ) : (
                  <img src="/favicon.png" alt="Default favicon" style={{ width: 32, height: 32, borderRadius: 6, background: '#fff', border: '1px solid #e2e8f0', padding: 2 }} />
                )}
                <label className="f-btn sm" style={{ cursor: 'pointer' }}>
                  <Upload size={13} /> Upload Favicon
                  <input
                    type="file"
                    hidden
                    accept="image/png,image/jpeg,image/webp"
                    onChange={(e) => {
                      handleUpload('favicon_url', e.target.files?.[0], Math.floor((platConfig?.max_favicon_chars || 500_000) * 0.72));
                      e.target.value = '';
                    }}
                  />
                </label>
                {platBrand.favicon_url && (
                  <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setPlatBrand((p) => ({ ...p, favicon_url: '' }))}>
                    <Trash2 size={13} /> Reset
                  </button>
                )}
              </div>
            </div>
          </div>

          <button type="submit" disabled={!brandLoaded || brandSaving} className="f-btn f-btn-primary">
            {brandSaving ? 'Saving…' : 'Save Platform Branding'}
          </button>
        </form>
      )}

      {tab === 'bank' && (
        <form className="f-card" onSubmit={saveBank}>
          <div className="f-card-head">
            <h3><Building2 size={16} /> Supplier Bank Details (NEFT / RTGS / IMPS)</h3>
            <button type="submit" className="f-btn sm f-btn-primary" disabled={bankSaving || Boolean(bankLoadError)}>
              {bankSaving ? 'Saving…' : 'Save Bank Details'}
            </button>
          </div>
          {!isBankConfigured(bankForm) && !bankLoadError && (
            <div style={{ margin: '0 0 12px', padding: '9px 12px', borderRadius: 8, background: 'rgba(245,158,11,0.12)', border: '1px solid rgba(245,158,11,0.38)', fontSize: '0.82rem', color: '#92400e' }}>
              Configure supplier bank details below so issued GST invoices display NEFT/RTGS/IMPS transfer instructions. No hardcoded bank details are used.
            </div>
          )}
          {bankLoadError && (
            <div role="alert" className="f-alert" style={{ marginBottom: 12 }}>
              {bankLoadError}
            </div>
          )}
          <div className="f-grid3" style={{ gap: 12 }}>
            <label className="f-field"><span>Account Name</span><input value={bankForm.account_name} onChange={(e) => setBankForm((p) => ({ ...p, account_name: e.target.value }))} placeholder="Legal beneficiary name" /></label>
            <label className="f-field"><span>Bank Name</span><input value={bankForm.bank_name} onChange={(e) => setBankForm((p) => ({ ...p, bank_name: e.target.value }))} placeholder="e.g. HDFC Bank" /></label>
            <label className="f-field"><span>Account Number</span><input value={bankForm.account_no} onChange={(e) => setBankForm((p) => ({ ...p, account_no: e.target.value }))} placeholder="Current account number" /></label>
            <label className="f-field"><span>IFSC Code</span><input value={bankForm.ifsc} onChange={(e) => setBankForm((p) => ({ ...p, ifsc: e.target.value.toUpperCase() }))} placeholder="e.g. HDFC0001234" /></label>
            <label className="f-field"><span>Branch</span><input value={bankForm.branch} onChange={(e) => setBankForm((p) => ({ ...p, branch: e.target.value }))} placeholder="Branch name & city" /></label>
            <label className="f-field"><span>UPI ID (Optional)</span><input value={bankForm.upi} onChange={(e) => setBankForm((p) => ({ ...p, upi: e.target.value }))} placeholder="billing@bank" /></label>
            <label className="f-field"><span>Authorized Signatory</span><input value={bankForm.authorized_signatory} onChange={(e) => setBankForm((p) => ({ ...p, authorized_signatory: e.target.value }))} placeholder="Authorized Signatory" /></label>
            <label className="f-field">
              <span>Default SAC Code</span>
              <select value={bankForm.sac_code} onChange={(e) => setBankForm((p) => ({ ...p, sac_code: e.target.value }))}>
                {allowedSacCodes.map((sc) => (
                  <option key={sc} value={sc}>SAC {sc}</option>
                ))}
              </select>
            </label>
          </div>
          <p className="f-sub" style={{ marginTop: 12 }}>
            Supplier legal name, GSTIN, address, and state code are controlled via server environment variables (`SELLER_LEGAL_NAME`, `SELLER_GSTIN`, `SELLER_ADDRESS`, `SELLER_STATE_CODE`).
          </p>
        </form>
      )}

      {tab === 'admins' && (
        <section className="f-card">
          <div className="f-card-head">
            <h3><Users size={16} /> Platform SUPER_ADMIN Accounts ({platAdmins.length})</h3>
            <span className="f-sub">{activeAdminCount} active</span>
          </div>
          <div className="f-table-wrap" style={{ marginBottom: 16 }}>
            <table className="f-table">
              <thead>
                <tr>
                  <th>Email</th>
                  <th>Name</th>
                  <th>Status</th>
                  <th>Last Login</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {platAdmins.map((pa) => {
                  const isSoleActive = Boolean(pa.is_sole_active) || (pa.is_active && activeAdminCount <= 1);
                  return (
                    <tr key={pa.id}>
                      <td className="mono">{pa.email}</td>
                      <td>
                        <b>{pa.full_name}</b>
                        {isSoleActive && (
                          <span
                            className="ep-sa-pill-badge"
                            style={{ marginLeft: 8 }}
                            title="At least one active platform SUPER_ADMIN must exist at all times."
                          >
                            Sole Active Admin
                          </span>
                        )}
                      </td>
                      <td>
                        <span className={`ep-status-pill ${pa.is_active ? 'active' : 'suspended'}`}>
                          {pa.is_active ? 'ACTIVE' : 'DISABLED'}
                        </span>
                      </td>
                      <td className="f-sub nowrap">{fmtTime(pa.last_login_at)}</td>
                      <td>
                        <div className="f-btn-row">
                          <button
                            type="button"
                            className="f-btn sm"
                            onClick={() => setResetTarget({ id: pa.id, email: pa.email, password: '' })}
                          >
                            <KeyRound size={12} /> Reset Password
                          </button>
                          <button
                            type="button"
                            className="f-btn sm"
                            disabled={adminBusy || isSoleActive}
                            title={isSoleActive ? 'Cannot deactivate the sole active platform SUPER_ADMIN.' : (pa.is_active ? 'Deactivate this account' : 'Reactivate this account')}
                            onClick={async () => {
                              setAdminBusy(true);
                              try {
                                await platformApi.updatePlatformAdmin(pa.id, { is_active: !pa.is_active });
                                setPlatAdmins((await platformApi.listPlatformAdmins())?.admins || []);
                                flash('Platform admin updated.');
                              } catch (ex) {
                                flash(ex.message, 'err');
                              } finally {
                                setAdminBusy(false);
                              }
                            }}
                          >
                            {pa.is_active ? 'Deactivate' : 'Reactivate'}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {resetTarget.id && (
            <form
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: 8,
                alignItems: 'end',
                background: '#f8fafc',
                border: '1px solid #e2e8f0',
                borderRadius: 10,
                padding: 12,
                marginBottom: 16,
              }}
              onSubmit={async (e) => {
                e.preventDefault();
                setAdminBusy(true);
                try {
                  await platformApi.updatePlatformAdmin(resetTarget.id, { password: resetTarget.password });
                  setResetTarget({ id: '', email: '', password: '' });
                  setPlatAdmins((await platformApi.listPlatformAdmins())?.admins || []);
                  flash('Password reset and existing sessions revoked.');
                } catch (ex) {
                  flash(ex.message, 'err');
                } finally {
                  setAdminBusy(false);
                }
              }}
            >
              <label className="f-field" style={{ flex: '1 1 220px' }}>
                <span>New Password for {resetTarget.email}</span>
                <input
                  required
                  type="password"
                  minLength={10}
                  value={resetTarget.password}
                  onChange={(e) => setResetTarget((p) => ({ ...p, password: e.target.value }))}
                  placeholder="Min 10 chars, strong password"
                />
              </label>
              <button type="submit" disabled={adminBusy} className="f-btn sm f-btn-primary">Save Password</button>
              <button type="button" className="f-btn sm f-btn-ghost" onClick={() => setResetTarget({ id: '', email: '', password: '' })}>Cancel</button>
            </form>
          )}

          <div className="f-section-title" style={{ marginTop: 0 }}>Add New SUPER_ADMIN</div>
          <form
            className="f-grid4"
            style={{ alignItems: 'end' }}
            onSubmit={async (e) => {
              e.preventDefault();
              setAdminBusy(true);
              try {
                await platformApi.createPlatformAdmin(newPlatAdmin);
                setNewPlatAdmin({ email: '', full_name: '', password: '' });
                setPlatAdmins((await platformApi.listPlatformAdmins())?.admins || []);
                flash('Platform SUPER_ADMIN created.');
              } catch (ex) {
                flash(ex.message, 'err');
              } finally {
                setAdminBusy(false);
              }
            }}
          >
            <label className="f-field"><span>Email</span><input required type="email" value={newPlatAdmin.email} onChange={(e) => setNewPlatAdmin({ ...newPlatAdmin, email: e.target.value })} placeholder="cofounder@domain.in" /></label>
            <label className="f-field"><span>Full Name</span><input required value={newPlatAdmin.full_name} onChange={(e) => setNewPlatAdmin({ ...newPlatAdmin, full_name: e.target.value })} placeholder="Full name" /></label>
            <label className="f-field"><span>Password</span><input required minLength={10} autoComplete="new-password" type="password" value={newPlatAdmin.password} onChange={(e) => setNewPlatAdmin({ ...newPlatAdmin, password: e.target.value })} placeholder="Min 10 chars" /></label>
            <div className="f-field"><button type="submit" disabled={adminBusy} className="f-btn f-btn-primary" style={{ width: '100%', justifyContent: 'center' }}><Plus size={14} /> Add SUPER_ADMIN</button></div>
          </form>
        </section>
      )}

      {tab === 'website' && <PublicSiteCmsTab flash={flash} />}
      {tab === 'partners' && <ConnectedCollegesTab flash={flash} />}
      {tab === 'inquiries' && <SalesInquiriesTab flash={flash} />}
    </>
  );
}
