import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  CheckCircle2,
  CreditCard,
  Eye,
  Plus,
  Printer,
  Users,
} from 'lucide-react';
import { platformApi, tokens } from '../../services/api';
import { Empty, Modal } from '../Faculty/common';
import { isBankConfigured, tenantHeading } from './platformUtils';

function getLocalTodayIso() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

export default function BillingInvoicesPage({
  tenants = [],
  selectedTid,
  setSelectedTid,
  billing,
  billingError = '',
  invoices = [],
  setInvoices,
  invoicesError = '',
  platConfig,
  bankForm,
  allowedSacCodes = ['998315', '998314'],
  invSac,
  setInvSac,
  onOpenBankSettings,
  flash,
}) {
  const sym = platConfig?.currency_symbol || '₹';
  const [invAction, setInvAction] = useState(() => ({
    id: '',
    mode: '',
    value: '',
    credit_note_ref: '',
    payment_mode: 'NEFT',
    payment_date: getLocalTodayIso(),
    amount_inr: '',
    tds_inr: '',
    tds_section_note: '',
  }));
  const [invBusy, setInvBusy] = useState(false);
  const [invReverseCharge, setInvReverseCharge] = useState(false);
  const [previewInv, setPreviewInv] = useState(null);
  const [previewHtml, setPreviewHtml] = useState('');
  const [previewBusy, setPreviewBusy] = useState(false);

  const activeTenant = useMemo(() => tenants.find((t) => t.id === selectedTid) || null, [tenants, selectedTid]);
  const activeSummary = useMemo(
    () => (billing?.tenants || []).find((t) => t.tenant_id === selectedTid) || null,
    [billing, selectedTid]
  );

  const pricingSubtitle = useMemo(() => {
    const defPrice = platConfig?.default_unit_price_paise;
    const defGst = platConfig?.default_gst_rate_bps;
    const sym = platConfig?.currency_symbol || '₹';
    if (tenants.length > 0) {
      const prices = Array.from(new Set(tenants.map((t) => Number(t.unit_price_paise ?? defPrice ?? 0))));
      const gsts = Array.from(new Set(tenants.map((t) => Number(t.gst_rate_bps ?? defGst ?? 0))));
      if (prices.length === 1 && gsts.length === 1) {
        return `Semester PAYG ledger (${sym}${(prices[0] / 100).toFixed(0)} + ${(gsts[0] / 100).toFixed(0)}% GST per active student) and immutable GST invoices.`;
      }
      return `Semester PAYG ledger (college-specific rates, ${sym}${(Math.min(...prices) / 100).toFixed(0)}–${sym}${(Math.max(...prices) / 100).toFixed(0)} per active student) and immutable GST invoices.`;
    }
    if (defPrice != null && defGst != null) {
      return `Default semester PAYG rate (${sym}${(Number(defPrice) / 100).toFixed(0)} + ${(Number(defGst) / 100).toFixed(0)}% GST per active student) and immutable GST invoices.`;
    }
    return 'Semester PAYG ledger and immutable GST tax invoices.';
  }, [platConfig, tenants]);

  const defaultGstLabel = platConfig?.default_gst_rate_bps != null
    ? `GST (${(Number(platConfig.default_gst_rate_bps) / 100).toFixed(0)}%)`
    : 'GST';

  const openPreview = async (inv) => {
    setPreviewInv(inv);
    setPreviewHtml('');
    setPreviewBusy(true);
    try {
      const res = await fetch(`/api/platform/invoices/${encodeURIComponent(inv.id)}/print`, {
        headers: { Authorization: `Bearer ${tokens.faculty() || ''}` },
      });
      if (!res.ok) throw new Error('Unable to load invoice preview.');
      setPreviewHtml(await res.text());
    } catch (ex) {
      flash(ex.message, 'err');
      setPreviewInv(null);
    } finally {
      setPreviewBusy(false);
    }
  };

  const resetInvAction = () => {
    setInvAction({
      id: '',
      mode: '',
      value: '',
      credit_note_ref: '',
      payment_mode: 'NEFT',
      payment_date: getLocalTodayIso(),
      amount_inr: '',
      tds_inr: '',
      tds_section_note: '',
    });
  };

  const bankReady = isBankConfigured(bankForm);

  return (
    <>
      <div className="f-page-head">
        <div>
          <h1>Billing &amp; GST Invoices</h1>
          <p>{pricingSubtitle}</p>
        </div>
      </div>

      {!bankReady && (
        <div
          className="ep-warn-box"
          style={{
            marginBottom: 16,
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: 10,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <AlertTriangle size={16} />
            <span>
              <b>Supplier bank details not configured.</b> Add NEFT / RTGS / IMPS details before issuing GST invoices.
            </span>
          </div>
          <button type="button" className="f-btn sm" onClick={onOpenBankSettings}>
            Configure in Settings <ArrowRight size={13} />
          </button>
        </div>
      )}

      <div className="f-sub" style={{ fontWeight: 700, letterSpacing: '.04em', textTransform: 'uppercase', marginBottom: 6 }}>
        Platform Totals (All Colleges)
      </div>
      <div className="f-stats">
        <div className="f-stat tone-blue">
          <div className="f-stat-icon"><Users size={20} /></div>
          <div><div className="f-stat-val">{billing?.total_billable_students ?? 0}</div><div className="f-stat-label">Billable Students</div></div>
        </div>
        <div className="f-stat tone-slate">
          <div className="f-stat-icon"><CreditCard size={20} /></div>
          <div><div className="f-stat-val">{sym}{Number(billing?.total_base_inr || 0).toFixed(2)}</div><div className="f-stat-label">Base Amount</div></div>
        </div>
        <div className="f-stat tone-amber">
          <div className="f-stat-icon"><CreditCard size={20} /></div>
          <div><div className="f-stat-val">{sym}{Number(billing?.total_gst_inr || 0).toFixed(2)}</div><div className="f-stat-label">{defaultGstLabel}</div></div>
        </div>
        <div className="f-stat tone-green">
          <div className="f-stat-icon"><CheckCircle2 size={20} /></div>
          <div><div className="f-stat-val">{sym}{Number(billing?.total_inr || 0).toFixed(2)}</div><div className="f-stat-label">Total Payable</div></div>
        </div>
      </div>

      <section className="f-card">
        <div className="f-card-head">
          <h3>College-Wise Semester Summary</h3>
          <span className="f-sub">Click a college row to inspect details &amp; invoices</span>
        </div>
        <div className="f-table-wrap">
          <table className="f-table">
            <thead>
              <tr><th>College</th><th>Students</th><th>Base ({sym})</th><th>GST ({sym})</th><th>Total ({sym})</th></tr>
            </thead>
            <tbody>
              {(billing?.tenants || []).map((t) => (
                <tr
                  key={t.tenant_id}
                  className="clickable"
                  onClick={() => setSelectedTid(t.tenant_id)}
                  style={t.tenant_id === selectedTid ? { background: '#eff6ff' } : undefined}
                >
                  <td><b>{t.display_name || t.slug}</b> <code className="f-sub">({t.slug})</code></td>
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
          <div className="f-card-head">
            <h3><Building2 size={16} /> Selected College — {tenantHeading(activeTenant)}</h3>
            <span className="f-tag">{activeTenant.plan_type || 'PAYG'}</span>
          </div>
          <div className="f-kv-grid">
            <div><span>Legal Name</span><b>{activeTenant.legal_name || activeTenant.display_name || '—'}</b></div>
            <div><span>GSTIN</span><b className="mono">{activeTenant.gstin || 'Not supplied'}</b></div>
            <div><span>State / Place of Supply</span><b>{activeTenant.state ? `${activeTenant.state}${activeTenant.state_code ? ` (${activeTenant.state_code})` : ''}` : (activeTenant.state_code || '—')}</b></div>
            <div><span>Address</span><b>{[activeTenant.address_line1, activeTenant.city, activeTenant.postal_code].filter(Boolean).join(', ') || '—'}</b></div>
            <div><span>Billing Contact</span><b>{activeTenant.billing_contact_email || activeTenant.primary_contact_email || '—'}</b></div>
            <div><span>Unit Rate &amp; GST</span><b>{sym}{((activeTenant.unit_price_paise ?? 0) / 100).toFixed(2)} + {((activeTenant.gst_rate_bps ?? 0) / 100).toFixed(2)}%</b></div>
            <div><span>Seat Quota</span><b>{activeTenant.seat_quota != null ? activeTenant.seat_quota : 'Unlimited (PAYG)'}</b></div>
            <div><span>Billable ({activeTenant.active_semester_code || '—'})</span><b>{activeSummary?.billable_students ?? activeTenant.billable_current_sem ?? 0} students</b></div>
            <div><span>Contract Window</span><b>{activeTenant.contract_start_date || '—'} → {activeTenant.contract_end_date || 'Open'}</b></div>
          </div>
        </section>
      )}

      {activeTenant && (
        <section className="f-card">
          <div className="f-card-head" style={{ flexWrap: 'wrap', gap: 8 }}>
            <h3>GST Invoices — {tenantHeading(activeTenant)}</h3>
            <div className="f-btn-row" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
              <select
                className="f-input sm"
                aria-label="SAC Code"
                value={invSac}
                onChange={(e) => setInvSac(e.target.value)}
              >
                {allowedSacCodes.map((sc) => (
                  <option key={sc} value={sc}>SAC {sc}</option>
                ))}
              </select>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, minHeight: 28, cursor: 'pointer' }}>
                <input type="checkbox" style={{ width: 16, height: 16 }} checked={invReverseCharge} onChange={(e) => setInvReverseCharge(e.target.checked)} />
                Reverse Charge
              </label>
              <button
                type="button"
                className="f-btn sm f-btn-primary"
                disabled={invBusy || (activeSummary?.billable_students ?? activeTenant.billable_current_sem ?? 0) <= 0}
                title={(activeSummary?.billable_students ?? activeTenant.billable_current_sem ?? 0) <= 0 ? 'No billable students recorded for this semester yet' : 'Generate draft GST invoice'}
                onClick={async () => {
                  setInvBusy(true);
                  try {
                    await platformApi.createInvoice(selectedTid, {
                      semester_code: activeTenant.active_semester_code,
                      sac_code: invSac,
                      reverse_charge: invReverseCharge,
                    });
                    setInvoices((await platformApi.listInvoices(selectedTid))?.invoices || []);
                    flash('Draft GST invoice generated.');
                  } catch (ex) {
                    flash(ex.message, 'err');
                  } finally {
                    setInvBusy(false);
                  }
                }}
              >
                <Plus size={13} /> Generate Draft Invoice
              </button>
            </div>
          </div>

          {billingError && <div role="alert" className="f-alert" style={{ margin: '8px 14px' }}>{billingError}</div>}
          {invoicesError ? (
            <div role="alert" className="f-alert" style={{ margin: '8px 14px' }}>{invoicesError}</div>
          ) : invoices.length === 0 ? (
            <Empty text="No invoices generated for this college yet." />
          ) : (
            <div className="f-table-wrap">
              <table className="f-table">
                <thead>
                  <tr>
                    <th>Invoice #</th>
                    <th>Sem / FY</th>
                    <th>Status</th>
                    <th>Split</th>
                    <th>Total / Due ({sym})</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {invoices.map((inv) => (
                    <tr key={inv.id}>
                      <td className="mono">{inv.invoice_number}</td>
                      <td>{inv.semester_code} · {inv.financial_year}</td>
                      <td><span className="f-tag">{inv.status}</span></td>
                      <td>{Number(inv.cgst_paise || 0) > 0 ? 'CGST+SGST' : 'IGST'}</td>
                      <td>
                        <b>{sym}{Number(inv.total_amount_inr || 0).toFixed(2)}</b>
                        <div className="f-sub">
                          Paid {sym}{Number(inv.amount_paid_inr || 0).toFixed(2)} · TDS {sym}{Number(inv.tds_deducted_inr || 0).toFixed(2)} · Due {sym}{Number(inv.balance_due_inr || 0).toFixed(2)}
                        </div>
                      </td>
                      <td>
                        <div className="f-btn-row" style={{ flexWrap: 'wrap' }}>
                          <button type="button" className="f-btn sm" onClick={() => openPreview(inv)}>
                            <Eye size={12} /> Preview
                          </button>
                          <button
                            type="button"
                            className="f-btn sm"
                            onClick={() => platformApi.openInvoicePrint(inv.id).catch((e) => flash(e.message, 'err'))}
                          >
                            <Printer size={12} /> Print A4
                          </button>
                          {inv.status === 'DRAFT' && (
                            <button
                              type="button"
                              className="f-btn sm f-btn-success"
                              disabled={invBusy}
                              onClick={async () => {
                                if (String(inv.seller_legal_name || '').includes('Configure SELLER_LEGAL_NAME') || !inv.seller_gstin || !inv.seller_state_code) {
                                  if (!window.confirm('Seller GST details (SELLER_LEGAL_NAME / SELLER_GSTIN / SELLER_STATE_CODE) are not fully configured in .env. Issue this invoice anyway?')) return;
                                }
                                setInvBusy(true);
                                try {
                                  await platformApi.issueInvoice(inv.id);
                                  setInvoices((await platformApi.listInvoices(selectedTid))?.invoices || []);
                                  flash('Invoice issued.');
                                } catch (ex) {
                                  flash(ex.message, 'err');
                                } finally {
                                  setInvBusy(false);
                                }
                              }}
                            >
                              Issue
                            </button>
                          )}
                          {(inv.status === 'ISSUED' || inv.status === 'PARTIALLY_PAID') && (
                            <button
                              type="button"
                              className="f-btn sm"
                              disabled={invBusy}
                              onClick={() => setInvAction({
                                id: inv.id,
                                mode: 'payment',
                                value: '',
                                credit_note_ref: '',
                                payment_mode: 'NEFT',
                                payment_date: getLocalTodayIso(),
                                amount_inr: String(Number(inv.balance_due_inr || 0).toFixed(2)),
                                tds_inr: '0',
                                tds_section_note: '',
                              })}
                            >
                              Record Bank Transfer
                            </button>
                          )}
                          {inv.status !== 'VOID' && (
                            <button
                              type="button"
                              className="f-btn sm f-btn-ghost-danger"
                              disabled={invBusy}
                              onClick={() => setInvAction({
                                id: inv.id,
                                mode: 'void',
                                value: '',
                                credit_note_ref: '',
                                payment_mode: 'NEFT',
                                payment_date: getLocalTodayIso(),
                                amount_inr: '',
                                tds_inr: '',
                                tds_section_note: '',
                              })}
                            >
                              Void / CN
                            </button>
                          )}
                        </div>

                        {invAction.id === inv.id && invAction.mode === 'payment' && (
                          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                            <input className="f-input sm" style={{ width: 150 }} aria-label="Unique UTR or reference number" placeholder="Unique UTR / Ref" value={invAction.value} onChange={(e) => setInvAction((p) => ({ ...p, value: e.target.value }))} />
                            <select className="f-input sm" style={{ width: 96 }} aria-label="Payment mode" value={invAction.payment_mode} onChange={(e) => setInvAction((p) => ({ ...p, payment_mode: e.target.value }))}>
                              <option value="NEFT">NEFT</option>
                              <option value="RTGS">RTGS</option>
                              <option value="IMPS">IMPS</option>
                              <option value="CHEQUE">CHEQUE</option>
                              <option value="OTHER">OTHER</option>
                            </select>
                            <input type="date" className="f-input sm" style={{ width: 132 }} aria-label="Payment date" value={invAction.payment_date} onChange={(e) => setInvAction((p) => ({ ...p, payment_date: e.target.value }))} />
                            <input type="number" step="0.01" min="0" className="f-input sm" style={{ width: 100 }} aria-label="Amount received" placeholder={`Received ${sym}`} value={invAction.amount_inr} onChange={(e) => setInvAction((p) => ({ ...p, amount_inr: e.target.value }))} />
                            <input type="number" step="0.01" min="0" className="f-input sm" style={{ width: 88 }} aria-label="TDS deducted" placeholder={`TDS ${sym}`} value={invAction.tds_inr} onChange={(e) => setInvAction((p) => ({ ...p, tds_inr: e.target.value }))} />
                            <input className="f-input sm" style={{ width: 145 }} aria-label="TDS section note" placeholder="TDS note (e.g. Sec 393)" value={invAction.tds_section_note} onChange={(e) => setInvAction((p) => ({ ...p, tds_section_note: e.target.value }))} />
                            <button
                              type="button"
                              className="f-btn sm f-btn-primary"
                              disabled={invBusy}
                              onClick={async () => {
                                if (!invAction.value.trim()) { flash('UTR reference is required.', 'err'); return; }
                                const recvNum = String(invAction.amount_inr ?? '').trim() === '' ? NaN : Number(invAction.amount_inr);
                                const tdsNum = String(invAction.tds_inr ?? '').trim() === '' ? 0 : Number(invAction.tds_inr);
                                if (!Number.isFinite(recvNum) || recvNum <= 0) { flash('Amount received must be greater than 0.', 'err'); return; }
                                if (!Number.isFinite(tdsNum) || tdsNum < 0) { flash('TDS deducted must be 0 or greater.', 'err'); return; }
                                setInvBusy(true);
                                try {
                                  await platformApi.recordInvoicePayment(inv.id, {
                                    utr_reference: invAction.value.trim(),
                                    payment_mode: invAction.payment_mode,
                                    payment_date: invAction.payment_date,
                                    amount_received_paise: Math.round(recvNum * 100),
                                    tds_deducted_paise: Math.round(tdsNum * 100),
                                    tds_section_note: invAction.tds_section_note.trim(),
                                  });
                                  flash('Bank transfer recorded.');
                                  resetInvAction();
                                  try {
                                    setInvoices((await platformApi.listInvoices(selectedTid))?.invoices || []);
                                  } catch (reErr) {
                                    flash(`Payment saved, but refresh failed: ${reErr.message}`, 'err');
                                  }
                                } catch (ex) {
                                  flash(ex.message, 'err');
                                } finally {
                                  setInvBusy(false);
                                }
                              }}
                            >
                              Save Payment
                            </button>
                            <button type="button" className="f-btn sm f-btn-ghost" onClick={resetInvAction}>Cancel</button>
                          </div>
                        )}

                        {invAction.id === inv.id && invAction.mode === 'void' && (
                          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                            <input className="f-input sm" style={{ width: 170 }} aria-label="Void reason" placeholder="Void reason (required)" value={invAction.value} onChange={(e) => setInvAction((p) => ({ ...p, value: e.target.value }))} />
                            <input className="f-input sm" style={{ width: 150 }} aria-label="Credit note reference" placeholder="Credit Note # (req if paid)" value={invAction.credit_note_ref} onChange={(e) => setInvAction((p) => ({ ...p, credit_note_ref: e.target.value }))} />
                            <button
                              type="button"
                              className="f-btn sm f-btn-primary"
                              disabled={invBusy}
                              onClick={async () => {
                                if (!invAction.value.trim()) { flash('Void reason is required.', 'err'); return; }
                                setInvBusy(true);
                                try {
                                  await platformApi.voidInvoice(inv.id, {
                                    void_reason: invAction.value.trim(),
                                    credit_note_ref: invAction.credit_note_ref.trim(),
                                  });
                                  flash('Invoice voided.');
                                  resetInvAction();
                                  setInvoices((await platformApi.listInvoices(selectedTid))?.invoices || []);
                                } catch (ex) {
                                  flash(ex.message, 'err');
                                } finally {
                                  setInvBusy(false);
                                }
                              }}
                            >
                              Confirm Void
                            </button>
                            <button type="button" className="f-btn sm f-btn-ghost" onClick={resetInvAction}>Cancel</button>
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

      {previewInv && (
        <Modal
          title={`Invoice Preview — ${previewInv.invoice_number}`}
          subtitle={`${previewInv.status} · ${previewInv.semester_code} · ${previewInv.financial_year}`}
          onClose={() => { setPreviewInv(null); setPreviewHtml(''); }}
          width={980}
          footer={(
            <>
              <button
                type="button"
                className="f-btn"
                onClick={() => platformApi.openInvoicePrint(previewInv.id).catch((e) => flash(e.message, 'err'))}
              >
                <Printer size={14} /> Open A4 Print View
              </button>
              <button type="button" className="f-btn f-btn-primary" onClick={() => { setPreviewInv(null); setPreviewHtml(''); }}>
                Close
              </button>
            </>
          )}
        >
          {previewBusy ? (
            <div className="f-center-pad"><div className="spinner" /></div>
          ) : (
            <iframe
              title={`Tax Invoice ${previewInv.invoice_number}`}
              sandbox=""
              srcDoc={previewHtml}
              style={{
                width: '100%',
                height: 'min(76vh, 760px)',
                border: '1px solid #e2e8f0',
                borderRadius: 10,
                background: '#ffffff',
              }}
            />
          )}
        </Modal>
      )}
    </>
  );
}
