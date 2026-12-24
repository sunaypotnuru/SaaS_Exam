import React, { useEffect, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  ExternalLink,
  Image as ImageIcon,
  Plus,
  RotateCcw,
  Save,
  Trash2,
  Upload,
} from 'lucide-react';
import { platformApi } from '../../services/api';
import { readFileAsDataUrl } from './themePalettes';

const moveItem = (arr, idx, dir) => {
  const next = [...arr];
  const target = idx + dir;
  if (target < 0 || target >= next.length) return next;
  const tmp = next[idx];
  next[idx] = next[target];
  next[target] = tmp;
  return next;
};

export default function PublicSiteCmsTab({ flash }) {
  const [cfg, setCfg] = useState(null);
  const [assets, setAssets] = useState([]);
  const [previewUrl, setPreviewUrl] = useState('/');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [assetForm, setAssetForm] = useState({ asset_id: '', label: '', alt: '', kind: 'screenshot' });
  const [uploading, setUploading] = useState(false);
  const [sub, setSub] = useState('general');

  useEffect(() => {
    let cancelled = false;
    platformApi.getWebsite()
      .then((r) => {
        if (cancelled) return;
        setCfg(r?.config || null);
        setAssets(r?.assets || []);
        setPreviewUrl(r?.preview_url || '/');
      })
      .catch((ex) => {
        if (!cancelled) flash(ex?.message || 'Failed to load public website settings.', 'err');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [flash]);

  const saveConfig = async (e) => {
    e?.preventDefault?.();
    if (!cfg) return;
    setSaving(true);
    try {
      const r = await platformApi.updateWebsite(cfg);
      if (r?.config) setCfg(r.config);
      flash('Public website configuration saved.');
    } catch (ex) {
      flash(ex?.message || 'Save failed.', 'err');
    } finally {
      setSaving(false);
    }
  };

  const resetDefaults = async () => {
    if (!window.confirm('Reset public website copy and sample colleges to defaults? Uploaded images stay intact.')) return;
    setSaving(true);
    try {
      const r = await platformApi.resetWebsiteDefaults();
      if (r?.config) setCfg(r.config);
      flash('Public website reset to default copy.');
    } catch (ex) {
      flash(ex?.message || 'Reset failed.', 'err');
    } finally {
      setSaving(false);
    }
  };

  const handleUploadAsset = async (file) => {
    if (!file) return;
    const rawId = (assetForm.asset_id || file.name.replace(/\.[^.]+$/, '')).toLowerCase().replace(/[^a-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 48);
    if (rawId.length < 3) {
      flash('Asset ID must be at least 3 characters (a-z, 0-9, _, -).', 'err');
      return;
    }
    setUploading(true);
    try {
      const dataUrl = await readFileAsDataUrl(file, 500 * 1024, 720000);
      await platformApi.uploadWebsiteAsset({
        asset_id: rawId,
        data_url: dataUrl,
        label: assetForm.label || rawId,
        alt: assetForm.alt || '',
        kind: assetForm.kind,
      });
      setAssetForm({ asset_id: '', label: '', alt: '', kind: assetForm.kind });
      const lr = await platformApi.listWebsiteAssets();
      setAssets(lr?.assets || []);
      flash(`Uploaded asset "${rawId}".`);
    } catch (ex) {
      flash(ex?.message || 'Asset upload failed.', 'err');
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteAsset = async (id) => {
    if (!window.confirm(`Delete website asset "${id}"?`)) return;
    try {
      await platformApi.deleteWebsiteAsset(id);
      setAssets((prev) => prev.filter((a) => a.id !== id));
      flash(`Deleted asset "${id}".`);
    } catch (ex) {
      flash(ex?.message || 'Delete failed.', 'err');
    }
  };

  if (loading) {
    return <div className="f-card"><div className="f-sub">Loading public website configuration…</div></div>;
  }
  if (!cfg) {
    return <div className="f-card"><div className="f-sub">Public website configuration unavailable.</div></div>;
  }

  const updateHero = (k, v) => setCfg((p) => ({ ...p, hero: { ...p.hero, [k]: v } }));
  const updateAnim = (k, v) => setCfg((p) => ({ ...p, animation: { ...p.animation, [k]: v } }));
  const updateContact = (k, v) => setCfg((p) => ({ ...p, contact: { ...p.contact, [k]: v } }));
  const updateFooter = (k, v) => setCfg((p) => ({ ...p, footer: { ...p.footer, [k]: v } }));

  const screenshots = assets.filter((a) => a.kind !== 'partner_logo');

  return (
    <div className="f-card">
      <div className="f-card-head" style={{ flexWrap: 'wrap', gap: 10 }}>
        <div>
          <h3>Public Showcase Website CMS</h3>
          <span className="f-sub">Changes appear live on the main public domain without rebuilding or restarting.</span>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <a href={previewUrl} target="_blank" rel="noopener noreferrer" className="f-btn sm" style={{ textDecoration: 'none' }}>
            <ExternalLink size={14} /> Preview Live Site
          </a>
          <button type="button" className="f-btn sm" onClick={resetDefaults} disabled={saving}>
            <RotateCcw size={14} /> Reset Defaults
          </button>
          <button type="button" className="f-btn sm f-btn-primary" onClick={saveConfig} disabled={saving}>
            <Save size={14} /> {saving ? 'Saving…' : 'Save Website'}
          </button>
        </div>
      </div>

      <div className="f-tabs" role="tablist" aria-label="Website CMS sections" style={{ marginBottom: 14, flexWrap: 'wrap' }}>
        {[
          ['general', 'General & Motion'],
          ['hero', 'Hero & Contact'],
          ['carousel', '3D Carousel'],
          ['blocks', 'Showcase Blocks'],
          ['footer', '4-Col Footer'],
          ['assets', `Media Assets (${assets.length})`],
        ].map(([k, lbl]) => (
          <button key={k} type="button" role="tab" aria-selected={sub === k} className={sub === k ? 'on' : ''} onClick={() => setSub(k)}>
            {lbl}
          </button>
        ))}
      </div>

      {sub === 'general' && (
        <div style={{ display: 'grid', gap: 14 }}>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 18 }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', minHeight: 28 }}>
              <input type="checkbox" checked={Boolean(cfg.published)} onChange={(e) => setCfg((p) => ({ ...p, published: e.target.checked }))} />
              <span><b>Published</b> (show full public website)</span>
            </label>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', minHeight: 28 }}>
              <input type="checkbox" checked={Boolean(cfg.show_sample_notice)} onChange={(e) => setCfg((p) => ({ ...p, show_sample_notice: e.target.checked }))} />
              <span>Show &ldquo;Demo preview&rdquo; note for sample colleges</span>
            </label>
          </div>

          <div className="f-grid2">
            <label className="f-field">
              <span>Brand Tagline</span>
              <input value={cfg.brand_tagline || ''} maxLength={140} onChange={(e) => setCfg((p) => ({ ...p, brand_tagline: e.target.value }))} />
            </label>
            <label className="f-field">
              <span>Brand Summary</span>
              <input value={cfg.brand_summary || ''} maxLength={400} onChange={(e) => setCfg((p) => ({ ...p, brand_summary: e.target.value }))} />
            </label>
          </div>

          <div style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 14, background: '#f8fafc' }}>
            <div style={{ fontWeight: 700, fontSize: '0.88rem', marginBottom: 10 }}>3D Animations &amp; Motion</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 18, marginBottom: 12 }}>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', minHeight: 28 }}>
                <input type="checkbox" checked={Boolean(cfg.animation?.enable_3d)} onChange={(e) => updateAnim('enable_3d', e.target.checked)} />
                <span>3D perspective scenes</span>
              </label>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', minHeight: 28 }}>
                <input type="checkbox" checked={Boolean(cfg.animation?.enable_tilt)} onChange={(e) => updateAnim('enable_tilt', e.target.checked)} />
                <span>Pointer tilt cards</span>
              </label>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', minHeight: 28 }}>
                <input type="checkbox" checked={Boolean(cfg.animation?.enable_autoplay)} onChange={(e) => updateAnim('enable_autoplay', e.target.checked)} />
                <span>Carousel autoplay</span>
              </label>
              <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', minHeight: 28 }}>
                <input type="checkbox" checked={Boolean(cfg.animation?.enable_marquee)} onChange={(e) => updateAnim('enable_marquee', e.target.checked)} />
                <span>Partner marquee motion</span>
              </label>
            </div>
            <div className="f-grid2">
              <label className="f-field">
                <span>Carousel Autoplay Interval (ms, 3000–12000)</span>
                <input type="number" min={3000} max={12000} step={500} value={cfg.animation?.autoplay_ms ?? 5500} onChange={(e) => updateAnim('autoplay_ms', Number(e.target.value))} />
              </label>
              <label className="f-field">
                <span>Marquee Speed (seconds/loop, 15–90)</span>
                <input type="number" min={15} max={90} value={cfg.animation?.marquee_speed_s ?? 34} onChange={(e) => updateAnim('marquee_speed_s', Number(e.target.value))} />
              </label>
            </div>
          </div>
        </div>
      )}

      {sub === 'hero' && (
        <div style={{ display: 'grid', gap: 14 }}>
          <div className="f-grid2">
            <label className="f-field"><span>Hero Eyebrow</span><input value={cfg.hero?.eyebrow || ''} maxLength={100} onChange={(e) => updateHero('eyebrow', e.target.value)} /></label>
            <label className="f-field">
              <span>Hero Screenshot Asset ID</span>
              <input list="ep-asset-list" value={cfg.hero?.hero_asset_id || ''} onChange={(e) => updateHero('hero_asset_id', e.target.value)} placeholder="hero_workspace" />
            </label>
          </div>
          <label className="f-field"><span>Hero Headline</span><input value={cfg.hero?.headline || ''} maxLength={180} onChange={(e) => updateHero('headline', e.target.value)} /></label>
          <label className="f-field"><span>Hero Subheadline</span><textarea rows={3} value={cfg.hero?.subheadline || ''} maxLength={420} onChange={(e) => updateHero('subheadline', e.target.value)} /></label>
          <div className="f-grid2">
            <label className="f-field"><span>Primary CTA Label</span><input value={cfg.hero?.primary_cta_label || ''} onChange={(e) => updateHero('primary_cta_label', e.target.value)} /></label>
            <label className="f-field"><span>Primary CTA Link</span><input value={cfg.hero?.primary_cta_href || ''} onChange={(e) => updateHero('primary_cta_href', e.target.value)} /></label>
            <label className="f-field"><span>Secondary CTA Label</span><input value={cfg.hero?.secondary_cta_label || ''} onChange={(e) => updateHero('secondary_cta_label', e.target.value)} /></label>
            <label className="f-field"><span>Secondary CTA Link</span><input value={cfg.hero?.secondary_cta_href || ''} onChange={(e) => updateHero('secondary_cta_href', e.target.value)} /></label>
          </div>

          <div style={{ borderTop: '1px solid #e2e8f0', paddingTop: 12 }}>
            <div style={{ fontWeight: 700, fontSize: '0.88rem', marginBottom: 10 }}>Contact Page Details</div>
            <div className="f-grid2">
              <label className="f-field"><span>Sales Email</span><input type="email" value={cfg.contact?.email || ''} onChange={(e) => updateContact('email', e.target.value)} /></label>
              <label className="f-field"><span>Phone (optional)</span><input value={cfg.contact?.phone || ''} onChange={(e) => updateContact('phone', e.target.value)} /></label>
              <label className="f-field"><span>Office Hours</span><input value={cfg.contact?.office_hours || ''} onChange={(e) => updateContact('office_hours', e.target.value)} /></label>
              <label className="f-field"><span>Location</span><input value={cfg.contact?.location || ''} onChange={(e) => updateContact('location', e.target.value)} /></label>
            </div>
          </div>
        </div>
      )}

      {sub === 'carousel' && (
        <div style={{ display: 'grid', gap: 10 }}>
          {(cfg.carousel_slides || []).map((sl, idx) => (
            <div key={sl.id || idx} style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 12, background: '#f8fafc', display: 'grid', gap: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                <b style={{ fontSize: '0.86rem' }}>Slide {idx + 1}: {sl.title || 'Untitled'}</b>
                <div style={{ display: 'flex', gap: 4 }}>
                  <button type="button" className="f-btn sm" aria-label={`Move slide ${idx + 1} up`} onClick={() => setCfg((p) => ({ ...p, carousel_slides: moveItem(p.carousel_slides, idx, -1) }))}><ArrowUp size={13} /></button>
                  <button type="button" className="f-btn sm" aria-label={`Move slide ${idx + 1} down`} onClick={() => setCfg((p) => ({ ...p, carousel_slides: moveItem(p.carousel_slides, idx, 1) }))}><ArrowDown size={13} /></button>
                  <button type="button" className="f-btn sm f-btn-danger" aria-label={`Delete slide ${idx + 1}`} onClick={() => setCfg((p) => ({ ...p, carousel_slides: p.carousel_slides.filter((_, i) => i !== idx) }))}><Trash2 size={13} /></button>
                </div>
              </div>
              <div className="f-grid3">
                <label className="f-field"><span>Title</span><input value={sl.title || ''} onChange={(e) => setCfg((p) => ({ ...p, carousel_slides: p.carousel_slides.map((x, i) => (i === idx ? { ...x, title: e.target.value } : x)) }))} /></label>
                <label className="f-field"><span>Category</span><input value={sl.category || ''} onChange={(e) => setCfg((p) => ({ ...p, carousel_slides: p.carousel_slides.map((x, i) => (i === idx ? { ...x, category: e.target.value } : x)) }))} /></label>
                <label className="f-field"><span>Asset ID</span><input list="ep-asset-list" value={sl.asset_id || ''} onChange={(e) => setCfg((p) => ({ ...p, carousel_slides: p.carousel_slides.map((x, i) => (i === idx ? { ...x, asset_id: e.target.value } : x)) }))} /></label>
              </div>
              <label className="f-field"><span>Caption</span><input value={sl.caption || ''} onChange={(e) => setCfg((p) => ({ ...p, carousel_slides: p.carousel_slides.map((x, i) => (i === idx ? { ...x, caption: e.target.value } : x)) }))} /></label>
            </div>
          ))}
          <button
            type="button"
            className="f-btn sm"
            style={{ justifySelf: 'start' }}
            onClick={() => setCfg((p) => ({
              ...p,
              carousel_slides: [...(p.carousel_slides || []), { id: `slide_${Date.now()}`, asset_id: screenshots[0]?.id || '', title: 'New Slide', category: 'Overview', caption: '', alt: '' }],
            }))}
          >
            <Plus size={14} /> Add Slide
          </button>
        </div>
      )}

      {sub === 'blocks' && (
        <div style={{ display: 'grid', gap: 10 }}>
          {(cfg.showcase_blocks || []).map((blk, idx) => (
            <div key={blk.id || idx} style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 12, background: '#f8fafc', display: 'grid', gap: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <b style={{ fontSize: '0.86rem' }}>Block {idx + 1}: {blk.title}</b>
                <div style={{ display: 'flex', gap: 4 }}>
                  <button type="button" className="f-btn sm" aria-label={`Move block ${idx + 1} up`} onClick={() => setCfg((p) => ({ ...p, showcase_blocks: moveItem(p.showcase_blocks, idx, -1) }))}><ArrowUp size={13} /></button>
                  <button type="button" className="f-btn sm" aria-label={`Move block ${idx + 1} down`} onClick={() => setCfg((p) => ({ ...p, showcase_blocks: moveItem(p.showcase_blocks, idx, 1) }))}><ArrowDown size={13} /></button>
                  <button type="button" className="f-btn sm f-btn-danger" aria-label={`Delete block ${idx + 1}`} onClick={() => setCfg((p) => ({ ...p, showcase_blocks: p.showcase_blocks.filter((_, i) => i !== idx) }))}><Trash2 size={13} /></button>
                </div>
              </div>
              <div className="f-grid3">
                <label className="f-field"><span>Eyebrow</span><input value={blk.eyebrow || ''} onChange={(e) => setCfg((p) => ({ ...p, showcase_blocks: p.showcase_blocks.map((x, i) => (i === idx ? { ...x, eyebrow: e.target.value } : x)) }))} /></label>
                <label className="f-field"><span>Asset ID</span><input list="ep-asset-list" value={blk.asset_id || ''} onChange={(e) => setCfg((p) => ({ ...p, showcase_blocks: p.showcase_blocks.map((x, i) => (i === idx ? { ...x, asset_id: e.target.value } : x)) }))} /></label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8, paddingTop: 18 }}>
                  <input type="checkbox" checked={Boolean(blk.reverse)} onChange={(e) => setCfg((p) => ({ ...p, showcase_blocks: p.showcase_blocks.map((x, i) => (i === idx ? { ...x, reverse: e.target.checked } : x)) }))} />
                  <span>Image on left</span>
                </label>
              </div>
              <label className="f-field"><span>Title</span><input value={blk.title || ''} onChange={(e) => setCfg((p) => ({ ...p, showcase_blocks: p.showcase_blocks.map((x, i) => (i === idx ? { ...x, title: e.target.value } : x)) }))} /></label>
              <label className="f-field"><span>Description</span><textarea rows={2} value={blk.body || ''} onChange={(e) => setCfg((p) => ({ ...p, showcase_blocks: p.showcase_blocks.map((x, i) => (i === idx ? { ...x, body: e.target.value } : x)) }))} /></label>
            </div>
          ))}
          <button
            type="button"
            className="f-btn sm"
            style={{ justifySelf: 'start' }}
            onClick={() => setCfg((p) => ({
              ...p,
              showcase_blocks: [...(p.showcase_blocks || []), { id: `blk_${Date.now()}`, eyebrow: 'Highlight', title: 'New Feature Section', body: '', bullets: [], asset_id: screenshots[0]?.id || '', alt: '', reverse: (p.showcase_blocks?.length || 0) % 2 === 1 }],
            }))}
          >
            <Plus size={14} /> Add Showcase Block
          </button>
        </div>
      )}

      {sub === 'footer' && (
        <div style={{ display: 'grid', gap: 14 }}>
          <div className="f-grid2">
            <label className="f-field"><span>Footer Description</span><input value={cfg.footer?.description || ''} maxLength={260} onChange={(e) => updateFooter('description', e.target.value)} /></label>
            <label className="f-field"><span>Copyright Line</span><input value={cfg.footer?.copyright_text || ''} maxLength={140} onChange={(e) => updateFooter('copyright_text', e.target.value)} /></label>
          </div>
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', minHeight: 28 }}>
            <input type="checkbox" checked={cfg.footer?.show_founder_login !== false} onChange={(e) => updateFooter('show_founder_login', e.target.checked)} />
            <span>Show muted dynamic <b>Founder Login</b> link in footer</span>
          </label>
          <div className="f-grid2">
            {(cfg.footer?.columns || []).map((col, ci) => (
              <div key={ci} style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 12, background: '#f8fafc', display: 'grid', gap: 8 }}>
                <label className="f-field">
                  <span>Column {ci + 1} Heading</span>
                  <input value={col.title || ''} onChange={(e) => updateFooter('columns', cfg.footer.columns.map((c, i) => (i === ci ? { ...c, title: e.target.value } : c)))} />
                </label>
                {(col.links || []).map((lk, li) => (
                  <div key={li} style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                    <input aria-label={`Column ${ci + 1} link ${li + 1} label`} style={{ flex: 1 }} placeholder="Label" value={lk.label || ''} onChange={(e) => updateFooter('columns', cfg.footer.columns.map((c, i) => (i === ci ? { ...c, links: c.links.map((x, j) => (j === li ? { ...x, label: e.target.value } : x)) } : c)))} />
                    <input aria-label={`Column ${ci + 1} link ${li + 1} URL`} style={{ flex: 1 }} placeholder="/platform" value={lk.href || ''} onChange={(e) => updateFooter('columns', cfg.footer.columns.map((c, i) => (i === ci ? { ...c, links: c.links.map((x, j) => (j === li ? { ...x, href: e.target.value } : x)) } : c)))} />
                    <button type="button" className="f-btn sm f-btn-ghost" aria-label={`Remove link ${li + 1}`} onClick={() => updateFooter('columns', cfg.footer.columns.map((c, i) => (i === ci ? { ...c, links: c.links.filter((_, j) => j !== li) } : c)))}><Trash2 size={13} /></button>
                  </div>
                ))}
                <button type="button" className="f-btn sm" style={{ justifySelf: 'start' }} onClick={() => updateFooter('columns', cfg.footer.columns.map((c, i) => (i === ci ? { ...c, links: [...(c.links || []), { label: 'Link', href: '/' }] } : c)))}>
                  <Plus size={13} /> Add Link
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {sub === 'assets' && (
        <div style={{ display: 'grid', gap: 14 }}>
          <div style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 12, background: '#f8fafc', display: 'grid', gap: 10 }}>
            <div style={{ fontWeight: 700, fontSize: '0.88rem' }}><ImageIcon size={15} style={{ verticalAlign: 'middle' }} /> Upload Website Image (WebP, PNG, JPEG — max 500 KB)</div>
            <div className="f-grid3">
              <label className="f-field"><span>Asset ID (lowercase)</span><input placeholder="e.g. coding_ide" value={assetForm.asset_id} onChange={(e) => setAssetForm((p) => ({ ...p, asset_id: e.target.value }))} /></label>
              <label className="f-field"><span>Label</span><input placeholder="Coding Workspace" value={assetForm.label} onChange={(e) => setAssetForm((p) => ({ ...p, label: e.target.value }))} /></label>
              <label className="f-field"><span>Alt Text</span><input placeholder="Describe screenshot" value={assetForm.alt} onChange={(e) => setAssetForm((p) => ({ ...p, alt: e.target.value }))} /></label>
            </div>
            <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
              <label className="f-field" style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
                <span>Type:</span>
                <select aria-label="Asset kind" value={assetForm.kind} onChange={(e) => setAssetForm((p) => ({ ...p, kind: e.target.value }))}>
                  <option value="screenshot">Screenshot</option>
                  <option value="partner_logo">Partner Logo</option>
                </select>
              </label>
              <label className="f-btn sm f-btn-primary" style={{ cursor: uploading ? 'wait' : 'pointer' }}>
                <Upload size={14} /> {uploading ? 'Uploading…' : 'Choose Image & Upload'}
                <input
                  type="file"
                  hidden
                  accept="image/webp,image/png,image/jpeg"
                  disabled={uploading}
                  onChange={(e) => {
                    handleUploadAsset(e.target.files?.[0]);
                    e.target.value = '';
                  }}
                />
              </label>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 12 }}>
            {assets.map((a) => (
              <div key={a.id} style={{ border: '1px solid #e2e8f0', borderRadius: 10, padding: 10, background: '#fff', display: 'grid', gap: 6 }}>
                <img src={a.url} alt={a.alt || a.label} style={{ width: '100%', height: 110, objectFit: a.kind === 'partner_logo' ? 'contain' : 'cover', borderRadius: 6, background: '#f1f5f9' }} />
                <div style={{ fontSize: '0.82rem', fontWeight: 700 }}>{a.id}</div>
                <div className="f-sub">{a.kind} · {Math.round(a.bytes / 1024)} KB · {a.width}×{a.height}</div>
                <button type="button" className="f-btn sm f-btn-danger" onClick={() => handleDeleteAsset(a.id)}><Trash2 size={13} /> Delete</button>
              </div>
            ))}
            {assets.length === 0 && <div className="f-sub">No uploaded website images yet.</div>}
          </div>
        </div>
      )}

      <datalist id="ep-asset-list">
        {assets.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
      </datalist>
    </div>
  );
}
