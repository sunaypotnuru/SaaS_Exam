import React, { useEffect, useState } from 'react';
import { Download, Mail, Trash2 } from 'lucide-react';
import { platformApi } from '../../services/api';
import CustomSelect from '../Common/CustomSelect';
import { fmtTime } from './platformUtils';

const STATUS_OPTS = [
  { value: 'NEW', label: 'New' },
  { value: 'CONTACTED', label: 'Contacted' },
  { value: 'DEMO_BOOKED', label: 'Demo Booked' },
  { value: 'CLOSED', label: 'Closed' },
];

const csvCell = (val) => {
  const s = val == null ? '' : String(val);
  const safe = s && ['=', '+', '-', '@', '\t', '\r'].includes(s[0]) ? `'${s}` : s;
  return `"${safe.replaceAll('"', '""')}"`;
};

export default function SalesInquiriesTab({ flash }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    platformApi.listWebsiteInquiries()
      .then((r) => {
        if (!cancelled) setRows(r?.inquiries || []);
      })
      .catch((ex) => {
        if (!cancelled) flash(ex?.message || 'Failed to load inquiries.', 'err');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [flash]);

  const changeStatus = async (id, status) => {
    try {
      const r = await platformApi.updateWebsiteInquiry(id, status);
      setRows((prev) => prev.map((x) => (x.id === id ? (r?.inquiry || { ...x, status }) : x)));
      flash(`Inquiry marked ${status}.`);
    } catch (ex) {
      flash(ex?.message || 'Update failed.', 'err');
    }
  };

  const remove = async (id) => {
    if (!window.confirm('Delete this sales inquiry?')) return;
    try {
      await platformApi.deleteWebsiteInquiry(id);
      setRows((prev) => prev.filter((x) => x.id !== id));
      flash('Inquiry deleted.');
    } catch (ex) {
      flash(ex?.message || 'Delete failed.', 'err');
    }
  };

  const exportCsv = () => {
    const header = ['ID', 'Created At', 'Status', 'Name', 'Institution', 'Email', 'Phone', 'Role', 'Students', 'Message'];
    const lines = [
      header.map(csvCell).join(','),
      ...rows.map((r) => [r.id, r.created_at, r.status, r.name, r.institution, r.email, r.phone, r.role, r.student_count, r.message].map(csvCell).join(',')),
    ];
    const blob = new Blob([`\uFEFF${lines.join('\r\n')}`], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `examproctor_sales_inquiries_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  if (loading) return <div className="f-card"><div className="f-sub">Loading sales inquiries…</div></div>;

  return (
    <div className="f-card">
      <div className="f-card-head" style={{ flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h3>Sales Inquiries ({rows.length})</h3>
          <span className="f-sub">Submissions received via the public Contact Sales page.</span>
        </div>
        <button type="button" className="f-btn sm" onClick={exportCsv} disabled={rows.length === 0}>
          <Download size={14} /> Export CSV
        </button>
      </div>

      {rows.length === 0 ? (
        <div className="f-sub" style={{ padding: '18px 0' }}>No sales inquiries submitted yet.</div>
      ) : (
        <div className="f-table-wrap">
          <table className="f-table">
            <thead>
              <tr>
                <th>Received</th>
                <th>Institution &amp; Contact</th>
                <th>Details</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((inq) => (
                <tr key={inq.id}>
                  <td style={{ whiteSpace: 'nowrap', fontSize: '0.78rem' }}>{fmtTime(inq.created_at)}</td>
                  <td>
                    <div style={{ fontWeight: 700 }}>{inq.institution}</div>
                    <div className="f-sub">{inq.name}{inq.role ? ` · ${inq.role}` : ''}</div>
                    <div className="f-sub">{inq.email}{inq.phone ? ` · ${inq.phone}` : ''}</div>
                  </td>
                  <td style={{ maxWidth: 320 }}>
                    {inq.student_count && <div className="f-sub"><b>Students:</b> {inq.student_count}</div>}
                    <div style={{ fontSize: '0.82rem', whiteSpace: 'pre-wrap' }}>{inq.message}</div>
                  </td>
                  <td style={{ minWidth: 145 }}>
                    <CustomSelect
                      ariaLabel={`Status for ${inq.institution}`}
                      value={inq.status || 'NEW'}
                      options={STATUS_OPTS}
                      onChange={(val) => changeStatus(inq.id, val)}
                    />
                  </td>
                  <td>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                      <a
                        className="f-btn sm"
                        style={{ textDecoration: 'none' }}
                        href={`mailto:${encodeURIComponent(inq.email || '')}?subject=${encodeURIComponent(`Re: ExamProctor Walkthrough — ${inq.institution || ''}`)}`}
                      >
                        <Mail size={13} /> Reply
                      </a>
                      <button type="button" className="f-btn sm f-btn-danger" aria-label={`Delete inquiry from ${inq.institution}`} onClick={() => remove(inq.id)}>
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
