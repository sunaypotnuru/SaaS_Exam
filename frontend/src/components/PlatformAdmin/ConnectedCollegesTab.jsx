import React, { useEffect, useState } from 'react';
import { ArrowDown, ArrowUp, MapPin, Plus, Save, Trash2 } from 'lucide-react';
import { platformApi } from '../../services/api';

const moveItem = (arr, idx, dir) => {
  const next = [...arr];
  const target = idx + dir;
  if (target < 0 || target >= next.length) return next;
  const tmp = next[idx];
  next[idx] = next[target];
  next[target] = tmp;
  return next;
};

export default function ConnectedCollegesTab({ flash }) {
  const [partners, setPartners] = useState([]);
  const [assets, setAssets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.all([platformApi.getWebsitePartners(), platformApi.listWebsiteAssets()])
      .then(([pr, ar]) => {
        if (cancelled) return;
        setPartners(pr?.partners || []);
        setAssets(ar?.assets || []);
      })
      .catch((ex) => {
        if (!cancelled) flash(ex?.message || 'Failed to load connected colleges.', 'err');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [flash]);

  const saveAll = async () => {
    setSaving(true);
    try {
      const r = await platformApi.updateWebsitePartners(partners);
      if (r?.partners) setPartners(r.partners);
      flash('Connected colleges marquee updated.');
    } catch (ex) {
      flash(ex?.message || 'Failed to save connected colleges.', 'err');
    } finally {
      setSaving(false);
    }
  };

  const updateRow = (idx, field, val) => {
    setPartners((prev) => prev.map((p, i) => (i === idx ? { ...p, [field]: val } : p)));
  };

  if (loading) return <div className="f-card"><div className="f-sub">Loading connected colleges…</div></div>;

  return (
    <div className="f-card">
      <div className="f-card-head" style={{ flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h3>Connected Colleges Marquee</h3>
          <span className="f-sub">Displayed on the public website. Entries flagged Sample show a subtle demo notice when enabled.</span>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button
            type="button"
            className="f-btn sm"
            onClick={() => setPartners((prev) => [...prev, {
              id: `partner_${Date.now()}`,
              name: 'New Partner College',
              short_label: 'NPC',
              city: '',
              category: 'Engineering',
              accent_color: '#1D4ED8',
              logo_asset_id: '',
              website_url: '',
              is_sample: false,
              active: true,
            }])}
          >
            <Plus size={14} /> Add College
          </button>
          <button type="button" className="f-btn sm f-btn-primary" onClick={saveAll} disabled={saving}>
            <Save size={14} /> {saving ? 'Saving…' : 'Save Marquee'}
          </button>
        </div>
      </div>

      <div style={{ marginBottom: 12 }}>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, padding: '3px 9px', borderRadius: 999, background: '#eff6ff', border: '1px solid #bfdbfe', color: '#1e3a8a', fontSize: '0.72rem', fontWeight: 700 }}>
          <MapPin size={12} /> Displayed at: Home Page (/) → Connected Colleges Sliding Marquee
        </span>
      </div>

      <div style={{ display: 'grid', gap: 10 }}>
        {partners.map((p, idx) => (
          <div key={p.id || idx} style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 12, background: '#f8fafc', display: 'grid', gap: 8 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                {(() => {
                  const asset = assets.find((a) => a.id === p.logo_asset_id);
                  return asset?.url ? (
                    <img src={asset.url} alt="" style={{ width: 34, height: 34, borderRadius: 8, objectFit: 'cover', border: '1px solid #cbd5e1', background: '#fff' }} />
                  ) : (
                    <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', minWidth: 38, height: 32, padding: '0 6px', borderRadius: 8, background: p.accent_color || '#1D4ED8', color: '#fff', fontWeight: 700, fontSize: '0.72rem' }}>
                      {p.short_label || 'CLG'}
                    </span>
                  );
                })()}
                <b>{p.name || 'Unnamed College'}</b>
                {p.is_sample && <span style={{ fontSize: '0.7rem', fontWeight: 700, padding: '2px 7px', borderRadius: 99, background: '#fef3c7', color: '#92400e', border: '1px solid #fcd34d' }}>Sample / Placeholder</span>}
                {!p.active && <span style={{ fontSize: '0.7rem', fontWeight: 700, padding: '2px 7px', borderRadius: 99, background: '#e2e8f0', color: '#475569' }}>Hidden</span>}
              </div>
              <div style={{ display: 'flex', gap: 4 }}>
                <button type="button" className="f-btn sm" aria-label={`Move ${p.name} up`} onClick={() => setPartners((prev) => moveItem(prev, idx, -1))}><ArrowUp size={13} /></button>
                <button type="button" className="f-btn sm" aria-label={`Move ${p.name} down`} onClick={() => setPartners((prev) => moveItem(prev, idx, 1))}><ArrowDown size={13} /></button>
                <button type="button" className="f-btn sm f-btn-danger" aria-label={`Delete ${p.name}`} onClick={() => setPartners((prev) => prev.filter((_, i) => i !== idx))}><Trash2 size={13} /></button>
              </div>
            </div>
            <div className="f-grid4">
              <label className="f-field"><span>Institution Name</span><input value={p.name || ''} onChange={(e) => updateRow(idx, 'name', e.target.value)} /></label>
              <label className="f-field"><span>Short Label</span><input maxLength={12} value={p.short_label || ''} onChange={(e) => updateRow(idx, 'short_label', e.target.value.toUpperCase())} /></label>
              <label className="f-field"><span>City</span><input value={p.city || ''} onChange={(e) => updateRow(idx, 'city', e.target.value)} /></label>
              <label className="f-field"><span>Category</span><input value={p.category || ''} onChange={(e) => updateRow(idx, 'category', e.target.value)} /></label>
            </div>
            <div className="f-grid3">
              <label className="f-field"><span>Logo Asset ID</span><input list="ep-partner-assets" value={p.logo_asset_id || ''} onChange={(e) => updateRow(idx, 'logo_asset_id', e.target.value)} placeholder="partner_northbridge" /></label>
              <label className="f-field"><span>Website URL (optional)</span><input value={p.website_url || ''} onChange={(e) => updateRow(idx, 'website_url', e.target.value)} placeholder="https://college.edu" /></label>
              <label className="f-field">
                <span>Accent Color</span>
                <input type="color" style={{ height: 34, width: '100%' }} value={/^#[0-9a-fA-F]{6}$/.test(p.accent_color || '') ? p.accent_color : '#1D4ED8'} onChange={(e) => updateRow(idx, 'accent_color', e.target.value.toUpperCase())} />
              </label>
            </div>
            <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap' }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer', minHeight: 26 }}>
                <input type="checkbox" checked={p.active !== false} onChange={(e) => updateRow(idx, 'active', e.target.checked)} />
                <span>Visible on public marquee</span>
              </label>
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer', minHeight: 26 }}>
                <input type="checkbox" checked={Boolean(p.is_sample)} onChange={(e) => updateRow(idx, 'is_sample', e.target.checked)} />
                <span>Mark as Sample / Placeholder</span>
              </label>
            </div>
          </div>
        ))}
        {partners.length === 0 && <div className="f-sub">No connected colleges configured yet.</div>}
      </div>

      <datalist id="ep-partner-assets">
        {assets.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
      </datalist>
    </div>
  );
}
