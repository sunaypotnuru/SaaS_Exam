import React, { useMemo, useState } from 'react';
import { Calendar, Download, Eye, RefreshCw, RotateCcw, Search } from 'lucide-react';
import { Empty, Modal } from '../Faculty/common';
import CustomSelect from '../Common/CustomSelect';
import { auditActionLabel, fmtTime } from './platformUtils';

export default function AuditLogPage({
  tenants = [],
  tenantSelectOptions = [],
  auditRows = [],
  auditLoading = false,
  auditTenant,
  setAuditTenant,
  onRefresh,
  flash,
}) {
  const [auditQ, setAuditQ] = useState('');
  const [auditRole, setAuditRole] = useState('ALL');
  const [auditCat, setAuditCat] = useState('ALL');
  const [auditFrom, setAuditFrom] = useState('');
  const [auditTo, setAuditTo] = useState('');
  const [selectedAudit, setSelectedAudit] = useState(null);

  const tenantSlugOrName = (tid) => {
    if (!tid) return 'platform';
    const found = tenants.find((t) => t.id === tid);
    if (!found) return tid;
    return found.slug || found.display_name || tid;
  };

  const filteredAudit = useMemo(() => {
    const q = auditQ.trim().toLowerCase();
    return auditRows.filter((a) => {
      if (auditRole !== 'ALL' && String(a.actor_role || '') !== auditRole) return false;
      if (auditCat === 'SUPPORT' && !a.support_view_tenant_id) return false;
      if (auditCat === 'TENANT_MGMT' && !/TENANT_|BRANDING_|INVOICE_|ADMIN_|SUPPLIER_/.test(String(a.action || ''))) return false;
      if (auditCat === 'AUTH' && !/LOGIN|LOGOUT|PASSWORD/.test(String(a.action || ''))) return false;
      if (auditFrom && new Date(a.created_at).getTime() < new Date(`${auditFrom}T00:00:00`).getTime()) return false;
      if (auditTo && new Date(a.created_at).getTime() > new Date(`${auditTo}T23:59:59.999`).getTime()) return false;
      const friendly = auditActionLabel(a.action, a.actor_role);
      if (q && !`${a.actor} ${a.actor_role} ${a.action} ${friendly} ${a.target} ${a.tenant_id} ${a.support_view_tenant_id} ${a.ip}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [auditRows, auditQ, auditRole, auditCat, auditFrom, auditTo]);

  const exportAuditCsv = () => {
    if (!filteredAudit.length) {
      flash('No audit rows to export.', 'err');
      return;
    }
    const esc = (v) => {
      let s = String(v ?? '');
      if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
      return `"${s.replace(/"/g, '""')}"`;
    };
    const lines = ['Time,Actor,Role,Action,ActionLabel,Tenant,SupportViewTenant,Target,IP,Details'];
    filteredAudit.forEach((a) => {
      lines.push([
        esc(a.created_at),
        esc(a.actor),
        esc(a.actor_role),
        esc(a.action),
        esc(auditActionLabel(a.action, a.actor_role)),
        esc(a.tenant_id || 'platform'),
        esc(a.support_view_tenant_id || ''),
        esc(a.target || ''),
        esc(a.ip || ''),
        esc(a.details ? JSON.stringify(a.details) : ''),
      ].join(','));
    });
    const blob = new Blob([`\ufeff${lines.join('\r\n')}`], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `platform_audit_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    flash('Audit log exported to CSV.');
  };

  const renderScope = (a) => {
    if (a.support_view_tenant_id) {
      const svSlug = tenantSlugOrName(a.support_view_tenant_id);
      const tgt = a.target && a.target !== a.support_view_tenant_id ? tenantSlugOrName(a.target) : '';
      return (
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
          <span className="mono" style={{ fontSize: '.78rem', fontWeight: 700, color: '#0f172a' }}>
            {tgt && tgt !== svSlug ? `${svSlug} → ${tgt}` : svSlug}
          </span>
          <span className="ep-sa-pill-badge" title="Read-only Support View inspection">
            Support View
          </span>
        </span>
      );
    }
    const base = tenantSlugOrName(a.tenant_id);
    return <span className="mono" style={{ fontSize: '.76rem' }}>{base}</span>;
  };

  return (
    <>
      <div className="f-page-head">
        <div>
          <h1>Audit Log</h1>
          <p>Append-only record of every Super Admin action, login, college update, branding change, invoice event, and debounced Support View read.</p>
        </div>
      </div>

      <div className="f-toolbar" style={{ flexWrap: 'wrap', gap: 10 }}>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <div style={{ width: 210 }}>
            <CustomSelect
              value={auditTenant}
              onChange={setAuditTenant}
              ariaLabel="Filter by college"
              searchable
              searchPlaceholder="Filter college…"
              options={[{ value: 'ALL', label: 'All Colleges & Platform' }, ...tenantSelectOptions]}
            />
          </div>
          <div style={{ width: 150 }}>
            <CustomSelect
              value={auditRole}
              onChange={setAuditRole}
              ariaLabel="Filter by role"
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
          <div style={{ width: 160 }}>
            <CustomSelect
              value={auditCat}
              onChange={setAuditCat}
              ariaLabel="Filter by action category"
              options={[
                { value: 'ALL', label: 'All Actions' },
                { value: 'SUPPORT', label: 'Support View Reads' },
                { value: 'TENANT_MGMT', label: 'Colleges, Branding & Billing' },
                { value: 'AUTH', label: 'Logins & Passwords' },
              ]}
            />
          </div>
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '13px' }}>
            <Calendar size={14} className="f-muted" />
            <input type="date" aria-label="Audit start date" className="f-input sm" style={{ width: 136 }} value={auditFrom} onChange={(e) => setAuditFrom(e.target.value)} />
            <span>–</span>
            <input type="date" aria-label="Audit end date" className="f-input sm" style={{ width: 136 }} value={auditTo} onChange={(e) => setAuditTo(e.target.value)} />
          </div>
          {(auditFrom || auditTo || auditTenant !== 'ALL' || auditRole !== 'ALL' || auditCat !== 'ALL') && (
            <button
              type="button"
              className="f-btn sm f-btn-ghost"
              onClick={() => {
                setAuditFrom('');
                setAuditTo('');
                setAuditTenant('ALL');
                setAuditRole('ALL');
                setAuditCat('ALL');
              }}
            >
              <RotateCcw size={12} /> Reset
            </button>
          )}
        </div>
        <div className="f-toolbar-right">
          <span className="f-muted" style={{ fontSize: '.82rem' }}>{filteredAudit.length} {filteredAudit.length === 1 ? 'entry' : 'entries'}</span>
          <button type="button" className="f-btn sm" onClick={onRefresh}><RefreshCw size={13} /> Refresh</button>
          <button type="button" className="f-btn sm" onClick={exportAuditCsv}><Download size={14} /> Export CSV</button>
          <div className="f-search">
            <Search size={15} />
            <input aria-label="Search audit log" placeholder="Search actor, action, IP…" value={auditQ} onChange={(e) => setAuditQ(e.target.value)} />
          </div>
        </div>
      </div>

      <section className="f-card">
        {auditLoading && !auditRows.length ? (
          <div className="f-center-pad"><div className="spinner" /></div>
        ) : filteredAudit.length === 0 ? (
          <Empty text="No audit entries match your filters." />
        ) : (
          <div className="f-table-wrap">
            <table className="f-table f-audit-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Actor</th>
                  <th>Role</th>
                  <th>Action</th>
                  <th>College / Scope</th>
                  <th>IP Address</th>
                  <th style={{ textAlign: 'center' }}>Details</th>
                </tr>
              </thead>
              <tbody>
                {filteredAudit.slice(0, 400).map((a, idx) => (
                  <tr key={a.id || idx}>
                    <td className="nowrap">{fmtTime(a.created_at)}</td>
                    <td className="nowrap">{a.actor}</td>
                    <td className="nowrap"><span className="f-tag">{a.actor_role}</span></td>
                    <td className="nowrap">
                      <b className={(a.action || '').includes('FAILED') ? 'warn' : ''} title={a.action}>
                        {auditActionLabel(a.action, a.actor_role)}
                      </b>
                    </td>
                    <td className="nowrap">{renderScope(a)}</td>
                    <td className="mono nowrap">{a.ip || '—'}</td>
                    <td style={{ textAlign: 'center' }}>
                      <button
                        type="button"
                        className="f-icon-btn"
                        title="View complete activity details"
                        aria-label={`View audit details for ${a.action}`}
                        onClick={() => setSelectedAudit(a)}
                      >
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

      {selectedAudit && (
        <Modal
          title={`Audit Activity — ${auditActionLabel(selectedAudit.action, selectedAudit.actor_role)}`}
          subtitle={`${selectedAudit.action} · ${fmtTime(selectedAudit.created_at)}`}
          onClose={() => setSelectedAudit(null)}
          width={600}
          footer={<button type="button" className="f-btn f-btn-primary" onClick={() => setSelectedAudit(null)}>Close</button>}
        >
          <div className="f-kv-grid" style={{ marginBottom: 14 }}>
            <div><span>Actor</span><b>{selectedAudit.actor || '—'}</b></div>
            <div><span>Role</span><b>{selectedAudit.actor_role || '—'}</b></div>
            <div><span>Event Code</span><b className="mono">{selectedAudit.action || '—'}</b></div>
            <div><span>College / Scope</span><b>{renderScope(selectedAudit)}</b></div>
            <div><span>Target</span><b className="mono">{selectedAudit.target || '—'}</b></div>
            <div><span>IP Address</span><b className="mono">{selectedAudit.ip || '—'}</b></div>
          </div>
          <div className="f-section-title" style={{ marginTop: 0 }}>Complete Activity Payload</div>
          <pre className="mono" style={{ background: '#0b1530', color: '#e2e8f0', padding: 12, borderRadius: 8, fontSize: '.78rem', overflowX: 'auto', maxHeight: 280 }}>
            {JSON.stringify(selectedAudit.details || {}, null, 2)}
          </pre>
        </Modal>
      )}
    </>
  );
}
