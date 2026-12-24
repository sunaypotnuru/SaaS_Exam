import React, { useState } from 'react';
import { Pause, Play } from 'lucide-react';

export default function PartnerMarquee({
  partners = [],
  assets = {},
  animation = {},
  showSampleNotice = true,
  reduced = false,
}) {
  const [paused, setPaused] = useState(false);
  if (!partners || partners.length === 0) return null;

  const hasSample = partners.some((p) => p.is_sample);
  const speed = Math.max(15, Math.min(90, Number(animation.marquee_speed_s) || 34));
  const animate = Boolean(animation.enable_marquee !== false && !reduced);
  const loopItems = animate ? [...partners, ...partners] : partners;

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 14 }}>
        {hasSample && showSampleNotice && (
          <span className="ps-notice-pill">Demo preview — sample partner institutions</span>
        )}
        {animate && (
          <button
            type="button"
            className="ps-cf-btn"
            onClick={() => setPaused((p) => !p)}
            aria-label={paused ? 'Resume partner strip' : 'Pause partner strip'}
          >
            {paused ? <Play size={14} /> : <Pause size={14} />} {paused ? 'Play' : 'Pause'}
          </button>
        )}
      </div>

      <div
        className={`ps-marquee-wrap ${paused || !animate ? 'is-paused' : ''}`}
        style={{ '--marquee-dur': `${speed}s` }}
      >
        <div
          className="ps-marquee-track"
          style={!animate ? { flexWrap: 'wrap', justifyContent: 'center', width: '100%', animation: 'none' } : undefined}
        >
          {loopItems.map((p, idx) => {
            const logo = p.logo_asset_id ? assets[p.logo_asset_id] : null;
            const inner = (
              <>
                <span className="ps-partner-logo" style={{ background: p.accent_color || '#1D4ED8' }}>
                  {logo?.url ? <img src={logo.url} alt="" aria-hidden="true" /> : (p.short_label || 'CLG')}
                </span>
                <span style={{ minWidth: 0 }}>
                  <span style={{ display: 'block', fontWeight: 700, fontSize: '0.9rem', color: '#0f172a', whiteSpace: 'nowrap' }}>{p.name}</span>
                  <span style={{ display: 'block', fontSize: '0.76rem', color: '#475569' }}>
                    {[p.category, p.city].filter(Boolean).join(' · ')}
                  </span>
                </span>
              </>
            );
            const isDup = animate && idx >= partners.length;
            return p.website_url ? (
              <a
                key={`${p.id}-${idx}`}
                href={p.website_url}
                target="_blank"
                rel="noopener noreferrer"
                className="ps-partner-card"
                aria-hidden={isDup ? 'true' : undefined}
                tabIndex={isDup ? -1 : undefined}
              >
                {inner}
              </a>
            ) : (
              <div
                key={`${p.id}-${idx}`}
                className="ps-partner-card"
                aria-hidden={isDup ? 'true' : undefined}
              >
                {inner}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
