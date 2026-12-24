import React, { useEffect, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Monitor, Pause, Play, X } from 'lucide-react';

export default function ShowcaseCarousel({
  slides = [],
  assets = {},
  animation = {},
  reduced = false,
}) {
  const [active, setActive] = useState(0);
  const [paused, setPaused] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [zoomed, setZoomed] = useState(null);
  const touchStartX = useRef(0);
  const count = slides.length;
  const autoplayMs = Math.max(3000, Math.min(12000, Number(animation.autoplay_ms) || 5500));
  const canAuto = Boolean(animation.enable_autoplay && !paused && !hovered && !reduced && !zoomed && count > 1);
  const use3d = Boolean(animation.enable_3d !== false && !reduced);

  const safeActive = count > 0 ? active % count : 0;

  useEffect(() => {
    if (!canAuto) return undefined;
    const t = setTimeout(() => setActive((i) => (i + 1) % count), autoplayMs);
    return () => clearTimeout(t);
  }, [canAuto, safeActive, autoplayMs, count]);

  useEffect(() => {
    if (!zoomed) return undefined;
    const onKey = (e) => {
      if (e.key === 'Escape') setZoomed(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [zoomed]);

  if (count === 0) return null;

  const step = (delta) => setActive((i) => (i + delta + count) % count);
  const curSlide = slides[safeActive] || slides[0];
  const curAsset = assets[curSlide.asset_id];

  const slideStyle = (idx) => {
    let off = idx - safeActive;
    if (off > count / 2) off -= count;
    if (off < -count / 2) off += count;
    const absOff = Math.abs(off);
    if (absOff > 2) {
      return { opacity: 0, pointerEvents: 'none', zIndex: 1, transform: 'translateX(0) scale(0.7)' };
    }
    if (!use3d) {
      return {
        opacity: off === 0 ? 1 : 0,
        pointerEvents: off === 0 ? 'auto' : 'none',
        zIndex: off === 0 ? 5 : 1,
        transform: 'none',
      };
    }
    const tx = off * 56;
    const tz = -absOff * 160;
    const ry = -off * 24;
    const sc = off === 0 ? 1 : absOff === 1 ? 0.84 : 0.68;
    const op = off === 0 ? 1 : absOff === 1 ? 0.68 : 0.25;
    return {
      opacity: op,
      zIndex: 10 - absOff,
      filter: off === 0 ? 'none' : 'brightness(0.84)',
      transform: `translateX(${tx}%) translateZ(${tz}px) rotateY(${ry}deg) scale(${sc})`,
    };
  };

  return (
    <div
      className="ps-coverflow-wrap"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocus={() => setHovered(true)}
      onBlur={() => setHovered(false)}
      onKeyDown={(e) => {
        if (e.key === 'ArrowLeft') step(-1);
        if (e.key === 'ArrowRight') step(1);
      }}
      tabIndex={0}
      aria-label="Product screenshots carousel"
    >
      <div
        className="ps-coverflow-stage"
        onTouchStart={(e) => { touchStartX.current = e.touches[0]?.clientX || 0; }}
        onTouchEnd={(e) => {
          const dx = (e.changedTouches[0]?.clientX || 0) - touchStartX.current;
          if (Math.abs(dx) > 45) step(dx < 0 ? 1 : -1);
        }}
      >
        {slides.map((sl, idx) => {
          const asset = assets[sl.asset_id];
          const isActive = idx === safeActive;
          return (
            <button
              key={sl.id || idx}
              type="button"
              className="ps-cf-slide"
              style={slideStyle(idx)}
              aria-label={isActive ? `Inspect ${sl.title}` : `Show slide ${sl.title}`}
              onClick={() => {
                if (isActive && asset?.url) setZoomed({ slide: sl, asset });
                else setActive(idx);
              }}
            >
              {asset?.url ? (
                <img src={asset.url} alt={sl.alt || sl.title} loading={isActive ? 'eager' : 'lazy'} />
              ) : (
                <div className="ps-placeholder-shot">
                  <Monitor size={34} />
                  <strong>{sl.title}</strong>
                  <span>{sl.category}</span>
                </div>
              )}
            </button>
          );
        })}
      </div>

      <div className="ps-cf-caption">
        {curSlide.category && <span className="ps-eyebrow" style={{ marginBottom: 4 }}>{curSlide.category}</span>}
        <h3>{curSlide.title}</h3>
        <p>{curSlide.caption}</p>
      </div>

      {canAuto && (
        <div className="ps-cf-progress" aria-hidden="true">
          <span key={safeActive} style={{ animationDuration: `${autoplayMs}ms` }} />
        </div>
      )}

      <div className="ps-cf-controls">
        <button type="button" className="ps-cf-btn" onClick={() => step(-1)} aria-label="Previous screenshot">
          <ChevronLeft size={16} /> Prev
        </button>
        <div className="ps-cf-dots" role="tablist" aria-label="Select slide">
          {slides.map((sl, idx) => (
            <button
              key={sl.id || idx}
              type="button"
              role="tab"
              aria-selected={idx === safeActive}
              aria-label={`Slide ${idx + 1}: ${sl.title}`}
              className={`ps-cf-dot ${idx === safeActive ? 'is-active' : ''}`}
              onClick={() => setActive(idx)}
            />
          ))}
        </div>
        <button type="button" className="ps-cf-btn" onClick={() => step(1)} aria-label="Next screenshot">
          Next <ChevronRight size={16} />
        </button>
        {animation.enable_autoplay && !reduced && count > 1 && (
          <button
            type="button"
            className="ps-cf-btn"
            onClick={() => setPaused((p) => !p)}
            aria-label={paused ? 'Resume slideshow' : 'Pause slideshow'}
          >
            {paused ? <Play size={14} /> : <Pause size={14} />} {paused ? 'Play' : 'Pause'}
          </button>
        )}
        {curAsset?.url && (
          <button
            type="button"
            className="ps-cf-btn"
            onClick={() => setZoomed({ slide: curSlide, asset: curAsset })}
          >
            Zoom
          </button>
        )}
      </div>

      {zoomed && (
        <div
          className="ps-lightbox"
          role="dialog"
          aria-modal="true"
          aria-label={zoomed.slide.title}
          onClick={() => setZoomed(null)}
        >
          <div className="ps-lightbox-inner" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', color: '#f8fafc', marginBottom: 8 }}>
              <strong>{zoomed.slide.title}</strong>
              <button type="button" className="ps-cf-btn" aria-label="Close preview" onClick={() => setZoomed(null)}>
                <X size={16} /> Close
              </button>
            </div>
            <img src={zoomed.asset.url} alt={zoomed.slide.alt || zoomed.slide.title} />
          </div>
        </div>
      )}
    </div>
  );
}
