import React, { useEffect, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  Code2,
  Cpu,
  FileCheck2,
  History,
  Layers,
  Lock,
  Menu,
  Monitor,
  RefreshCw,
  Shield,
  ShieldCheck,
  Users,
  WifiOff,
  X,
} from 'lucide-react';
import { publicSiteApi } from '../../services/api';
import { usePointerTilt, useReducedMotion, useReveal } from './useMotion';
import ShowcaseCarousel from './ShowcaseCarousel';
import PartnerMarquee from './PartnerMarquee';
import ContactSalesSection from './ContactSalesSection';
import PublicFooter from './PublicFooter';
import './PublicSite.css';

const NAV_ITEMS = [
  ['/', 'Home'],
  ['/platform', 'Platform'],
  ['/how-it-works', 'How It Works'],
  ['/security', 'Security'],
  ['/contact', 'Contact'],
];

const SECURITY_ICONS = [Lock, Cpu, FileCheck2, Users, WifiOff, History];

const iconFor = (name) => {
  switch (name) {
    case 'code': return <Code2 size={20} />;
    case 'layers': return <Layers size={20} />;
    case 'refresh': return <RefreshCw size={20} />;
    default: return <Shield size={20} />;
  }
};

function Reveal({ children, reduced, className = '' }) {
  const [ref, visible] = useReveal(reduced);
  return (
    <div ref={ref} className={`ps-reveal ${visible ? 'is-visible' : ''} ${className}`}>
      {children}
    </div>
  );
}

function TiltCard({ enabled, children }) {
  const ref = usePointerTilt(enabled, 6);
  return (
    <article ref={ref} className="ps-tilt-card">
      {children}
    </article>
  );
}

function ShowcaseRow({ block, asset, tiltEnabled, onZoom }) {
  const mediaRef = usePointerTilt(tiltEnabled, 5);
  return (
    <div className={`ps-showcase-row ${block.reverse ? 'is-reverse' : ''}`}>
      <div className="ps-showcase-copy">
        {block.eyebrow && <span className="ps-eyebrow">{block.eyebrow}</span>}
        <h3>{block.title}</h3>
        <p>{block.body}</p>
        {Array.isArray(block.bullets) && block.bullets.length > 0 && (
          <ul className="ps-bullets">
            {block.bullets.map((b, bi) => (
              <li key={bi}>
                <CheckCircle2 size={17} style={{ color: '#0f766e', flexShrink: 0, marginTop: 3 }} />
                <span>{b}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="ps-showcase-media">
        <button
          ref={mediaRef}
          type="button"
          className="ps-shot-frame"
          onClick={() => asset?.url && onZoom({ title: block.title, alt: block.alt || block.title, url: asset.url })}
          aria-label={`Inspect screenshot: ${block.title}`}
        >
          {asset?.url ? (
            <img src={asset.url} alt={block.alt || block.title} loading="lazy" />
          ) : (
            <div className="ps-placeholder-shot">
              <Monitor size={34} />
              <strong>{block.title}</strong>
            </div>
          )}
        </button>
      </div>
    </div>
  );
}

export default function PublicSiteApp() {
  const reduced = useReducedMotion();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [path, setPath] = useState(() => window.location.pathname || '/');
  const [menuOpen, setMenuOpen] = useState(false);
  const [lightbox, setLightbox] = useState(null);

  useEffect(() => {
    document.documentElement.classList.add('ps-scroll-mode');
    return () => {
      document.documentElement.classList.remove('ps-scroll-mode');
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    publicSiteApi.getWebsite()
      .then((res) => {
        if (!cancelled) {
          setData(res);
          const brand = res?.platform_branding?.platform_name || 'ExamProctor';
          document.title = `${brand} — Multi-College Examination Platform`;
          if (res?.platform_branding?.favicon_url) {
            const lnk = document.querySelector('link[rel="icon"]');
            if (lnk) lnk.setAttribute('href', res.platform_branding.favicon_url);
          }
        }
      })
      .catch((ex) => {
        if (!cancelled) setError(ex?.message || 'Unable to load website right now.');
      });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    const onPop = () => {
      setPath(window.location.pathname || '/');
      setMenuOpen(false);
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  useEffect(() => {
    if (!lightbox) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') setLightbox(null); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [lightbox]);

  const navigate = (href) => {
    const [rawPath, hash] = (href || '/').split('#');
    const cleanPath = rawPath || '/';
    window.history.pushState({}, '', hash ? `${cleanPath}#${hash}` : cleanPath);
    setPath(cleanPath);
    setMenuOpen(false);
    if (hash) {
      setTimeout(() => document.getElementById(hash)?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth' }), 60);
    } else {
      window.scrollTo({ top: 0, behavior: reduced ? 'auto' : 'smooth' });
    }
  };

  const heroTiltRef = usePointerTilt(Boolean(data?.config?.animation?.enable_3d && data?.config?.animation?.enable_tilt && !reduced), 8);

  if (error) {
    return (
      <div className="ps-root" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 24 }}>
        <div className="ps-form-card" style={{ maxWidth: 460, textAlign: 'center' }}>
          <h1 style={{ fontSize: '1.35rem', marginTop: 0 }}>ExamProctor</h1>
          <p style={{ color: '#475569' }}>{error}</p>
        </div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="ps-root" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <div style={{ color: '#475569', fontWeight: 600 }}>Loading ExamProctor…</div>
      </div>
    );
  }

  const cfg = data.config || {};
  const anim = cfg.animation || {};
  const tiltEnabled = Boolean(anim.enable_tilt !== false && !reduced);
  const use3d = Boolean(anim.enable_3d !== false && !reduced);
  const assets = data.assets || {};
  const pbrand = data.platform_branding || {};
  const brandName = pbrand.platform_name || 'ExamProctor';
  const hero = cfg.hero || {};
  const sec = cfg.sections || {};
  const heroAsset = assets[hero.hero_asset_id];
  const activeRoute = NAV_ITEMS.some(([p]) => p === path) ? path : '/';

  if (!data.published) {
    return (
      <div className="ps-root" style={{ display: 'flex', flexDirection: 'column', minHeight: '100vh' }}>
        <main style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 24 }}>
          <div className="ps-form-card" style={{ maxWidth: 520, textAlign: 'center' }}>
            <div className="ps-brand-mark" style={{ margin: '0 auto 14px', width: 48, height: 48 }}>
              <ShieldCheck size={24} />
            </div>
            <h1 style={{ margin: '0 0 10px' }}>{brandName}</h1>
            <p style={{ color: '#475569' }}>Our public website is temporarily paused for updates.</p>
            {data.founder_login_url && (
              <a href={data.founder_login_url} className="ps-btn-secondary" style={{ marginTop: 10 }}>
                Founder Login
              </a>
            )}
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="ps-root">
      <header className="ps-nav-wrap">
        <div className="ps-container ps-nav">
          <button type="button" className="ps-brand" onClick={() => navigate('/')}>
            <span className="ps-brand-mark">
              {pbrand.logo_url ? <img src={pbrand.logo_url} alt="" /> : <ShieldCheck size={20} />}
            </span>
            <span>{brandName}</span>
          </button>

          <nav className="ps-nav-links" aria-label="Primary navigation">
            {NAV_ITEMS.map(([href, label]) => (
              <button
                key={href}
                type="button"
                className={`ps-nav-link ${activeRoute === href ? 'is-active' : ''}`}
                onClick={() => navigate(href)}
              >
                {label}
              </button>
            ))}
          </nav>

          <button type="button" className="ps-nav-cta desktop-only" onClick={() => navigate('/contact')}>
            {cfg.nav_cta_label || 'Request Walkthrough'} <ArrowRight size={15} />
          </button>

          <button
            type="button"
            className="ps-mobile-toggle"
            aria-label={menuOpen ? 'Close navigation menu' : 'Open navigation menu'}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((o) => !o)}
          >
            {menuOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
        <nav className={`ps-mobile-menu ${menuOpen ? 'is-open' : ''}`} aria-label="Mobile navigation">
          {NAV_ITEMS.map(([href, label]) => (
            <button
              key={href}
              type="button"
              className={`ps-nav-link ${activeRoute === href ? 'is-active' : ''}`}
              style={{ textAlign: 'left' }}
              onClick={() => navigate(href)}
            >
              {label}
            </button>
          ))}
          <button type="button" className="ps-nav-cta" style={{ marginTop: 6, justifyContent: 'center' }} onClick={() => navigate('/contact')}>
            {cfg.nav_cta_label || 'Request Walkthrough'}
          </button>
        </nav>
      </header>

      <main>
        {activeRoute === '/' && (
          <>
            <section className="ps-hero">
              <div className="ps-container ps-hero-grid">
                <div>
                  {hero.eyebrow && <span className="ps-eyebrow">{hero.eyebrow}</span>}
                  <h1>{hero.headline}</h1>
                  <p className="ps-hero-sub">{hero.subheadline}</p>
                  <div className="ps-cta-row">
                    <button type="button" className="ps-btn-primary" onClick={() => navigate(hero.primary_cta_href || '/contact')}>
                      {hero.primary_cta_label || 'Book a walkthrough'} <ArrowRight size={17} />
                    </button>
                    <button type="button" className="ps-btn-secondary" onClick={() => navigate(hero.secondary_cta_href || '/platform')}>
                      {hero.secondary_cta_label || 'Explore platform'}
                    </button>
                  </div>
                  <div className="ps-stats">
                    {(hero.stats || []).map((st, idx) => (
                      <div key={idx} className="ps-stat">
                        <strong>{st.value}</strong>
                        <span>{st.label}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="ps-hero-stage">
                  <div ref={heroTiltRef} className={`ps-hero-card-3d ${use3d ? '' : 'no-3d'}`}>
                    <div className="ps-hero-frame-bar" aria-hidden="true">
                      <span className="ps-dot" /><span className="ps-dot" /><span className="ps-dot" />
                    </div>
                    {heroAsset?.url ? (
                      <img src={heroAsset.url} alt={hero.hero_asset_alt || 'ExamProctor workspace preview'} />
                    ) : (
                      <div className="ps-placeholder-shot">
                        <Monitor size={42} />
                        <strong>{brandName}</strong>
                        <span>{cfg.brand_tagline}</span>
                      </div>
                    )}
                    {hero.badge_one && <div className="ps-float-badge one"><CheckCircle2 size={15} style={{ color: '#0f766e' }} /> {hero.badge_one}</div>}
                    {hero.badge_two && <div className="ps-float-badge two"><Shield size={15} style={{ color: '#1d4ed8' }} /> {hero.badge_two}</div>}
                  </div>
                </div>
              </div>
            </section>

            <section className="ps-section ps-section-alt">
              <div className="ps-container">
                <Reveal reduced={reduced}>
                  <div className="ps-section-head">
                    <h2>{sec.highlights_title || `Why colleges choose ${brandName}`}</h2>
                    <p>{cfg.brand_summary}</p>
                  </div>
                </Reveal>
                <div className="ps-cards-4">
                  {(cfg.highlights || []).map((item, idx) => (
                    <TiltCard key={idx} enabled={tiltEnabled}>
                      <div className="ps-icon-pill">{iconFor(item.icon)}</div>
                      <h3>{item.title}</h3>
                      <p>{item.body}</p>
                    </TiltCard>
                  ))}
                </div>
              </div>
            </section>

            <section className="ps-section">
              <div className="ps-container">
                <Reveal reduced={reduced}>
                  <div className="ps-section-head">
                    <h2>{sec.carousel_title || 'Tour every portal in 3D'}</h2>
                    <p>{sec.carousel_subtitle || 'Step through the actual student, faculty, grading, administration, and recovery screens side by side.'}</p>
                  </div>
                </Reveal>
                <ShowcaseCarousel slides={cfg.carousel_slides || []} assets={assets} animation={anim} reduced={reduced} />
              </div>
            </section>

            <section className="ps-section ps-section-alt">
              <div className="ps-container">
                <Reveal reduced={reduced}>
                  <div className="ps-section-head">
                    <h2>{sec.showcase_title || 'Designed for calm exam days'}</h2>
                    <p>{sec.showcase_subtitle || 'Clear explanations paired with real portal screens so faculty, exam cells, and leadership know what to expect.'}</p>
                  </div>
                </Reveal>
                <div className="ps-showcase-list">
                  {(cfg.showcase_blocks || []).map((blk, idx) => (
                    <Reveal key={blk.id || idx} reduced={reduced}>
                      <ShowcaseRow block={blk} asset={assets[blk.asset_id]} tiltEnabled={tiltEnabled} onZoom={setLightbox} />
                    </Reveal>
                  ))}
                </div>
              </div>
            </section>

            <section className="ps-section">
              <div className="ps-container">
                <Reveal reduced={reduced}>
                  <div className="ps-section-head">
                    <h2>{sec.partners_title || 'Connected colleges & institutions'}</h2>
                    <p>{sec.partners_subtitle || 'Built to keep every campus portal separate, branded, and ready on exam morning.'}</p>
                  </div>
                </Reveal>
                <PartnerMarquee
                  partners={data.partners || []}
                  assets={assets}
                  animation={anim}
                  showSampleNotice={cfg.show_sample_notice !== false}
                  reduced={reduced}
                />
              </div>
            </section>

            <section className="ps-section ps-section-alt">
              <div className="ps-container">
                <div style={{
                  borderRadius: 20,
                  padding: '38px 28px',
                  background: 'linear-gradient(135deg, #0f172a 0%, #1e3a8a 60%, #0f766e 100%)',
                  color: '#fff',
                  textAlign: 'center',
                  display: 'grid',
                  gap: 14,
                  justifyItems: 'center',
                }}>
                  <h2 style={{ margin: 0, fontSize: 'clamp(1.5rem, 2.8vw, 2.15rem)' }}>{sec.cta_heading || 'Ready to run smoother exams this semester?'}</h2>
                  <p style={{ margin: 0, color: '#e2e8f0', maxWidth: '58ch' }}>
                    {cfg.pricing_note?.body}
                  </p>
                  <button type="button" className="ps-btn-secondary" onClick={() => navigate('/contact')}>
                    {sec.cta_button_label || 'Schedule a Campus Demo'} <ArrowRight size={16} />
                  </button>
                </div>
              </div>
            </section>
          </>
        )}

        {activeRoute === '/platform' && (
          <section className="ps-section">
            <div className="ps-container">
              <div className="ps-section-head">
                <span className="ps-eyebrow">{sec.platform_eyebrow || 'Platform Walkthrough'}</span>
                <h1>{sec.platform_title || 'Every screen built for clarity under exam pressure'}</h1>
                <p>{sec.platform_subtitle || 'Explore how students, faculty, invigilators, and college administrators collaborate safely.'}</p>
              </div>
              <div className="ps-showcase-list" id="student">
                {(cfg.showcase_blocks || []).map((blk, idx) => (
                  <Reveal key={blk.id || idx} reduced={reduced}>
                    <ShowcaseRow block={blk} asset={assets[blk.asset_id]} tiltEnabled={tiltEnabled} onZoom={setLightbox} />
                  </Reveal>
                ))}
              </div>
              <div id="formats" style={{ marginTop: 64 }}>
                <div className="ps-section-head">
                  <h2>{sec.formats_title || 'Supported Languages, Databases & Exam Formats'}</h2>
                  <p>{sec.formats_subtitle || 'Everything ships ready to run offline on campus networks with zero per-machine setup.'}</p>
                </div>
                <div className="ps-cards-3">
                  {(cfg.supported_formats || []).map((grp, gi) => (
                    <TiltCard key={gi} enabled={tiltEnabled}>
                      <h3>{grp.group}</h3>
                      <div className="ps-chip-group">
                        {(grp.items || []).map((it, ii) => <span key={ii} className="ps-chip">{it}</span>)}
                      </div>
                    </TiltCard>
                  ))}
                </div>
              </div>
            </div>
          </section>
        )}

        {activeRoute === '/how-it-works' && (
          <section className="ps-section">
            <div className="ps-container">
              <div className="ps-section-head">
                <span className="ps-eyebrow">{sec.how_eyebrow || 'Simple Rollout'}</span>
                <h1>{sec.how_title || 'From onboarding to final marks in four clear steps'}</h1>
                <p>{sec.how_subtitle || 'No complicated IT migrations. Spin up your college portal and run a practice exam the same week.'}</p>
              </div>
              <div className="ps-steps-grid">
                {(cfg.how_it_works || []).map((st, idx) => (
                  <TiltCard key={idx} enabled={tiltEnabled}>
                    <div className="ps-step-num">{st.step}</div>
                    <h3>{st.title}</h3>
                    <p>{st.body}</p>
                  </TiltCard>
                ))}
              </div>
              <div id="recovery" style={{ marginTop: 56 }}>
                <ShowcaseCarousel slides={cfg.carousel_slides || []} assets={assets} animation={anim} reduced={reduced} />
              </div>
            </div>
          </section>
        )}

        {activeRoute === '/security' && (
          <section className="ps-section" id="privacy">
            <div className="ps-container">
              <div className="ps-section-head">
                <span className="ps-eyebrow">{sec.security_eyebrow || 'Trust & Governance'}</span>
                <h1>{sec.security_title || 'Built to protect exam fairness and campus privacy'}</h1>
                <p>{sec.security_subtitle || 'Plain-English safeguards designed for academic controllers, department heads, and university IT teams.'}</p>
              </div>
              <div className="ps-cards-3" id="governance">
                {(cfg.security_points || []).map((pt, idx) => {
                  const SecIcon = SECURITY_ICONS[idx % SECURITY_ICONS.length];
                  return (
                    <TiltCard key={idx} enabled={tiltEnabled}>
                      <div className="ps-icon-pill"><SecIcon size={20} /></div>
                      <h3>{pt.title}</h3>
                      <p>{pt.body}</p>
                    </TiltCard>
                  );
                })}
              </div>
              {cfg.pricing_note && (
                <div className="ps-form-card" style={{ marginTop: 42 }}>
                  <h2 style={{ margin: '0 0 8px', fontSize: '1.35rem' }}>{cfg.pricing_note.heading}</h2>
                  <p style={{ margin: '0 0 12px', color: '#475569' }}>{cfg.pricing_note.body}</p>
                  <ul className="ps-bullets">
                    {(cfg.pricing_note.highlights || []).map((h, hi) => (
                      <li key={hi}><CheckCircle2 size={17} style={{ color: '#0f766e', flexShrink: 0, marginTop: 3 }} /><span>{h}</span></li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </section>
        )}

        {activeRoute === '/contact' && (
          <section className="ps-section">
            <div className="ps-container">
              <ContactSalesSection
                contact={cfg.contact || {}}
                faqs={cfg.faqs || []}
                turnstileEnabled={Boolean(data.turnstile_enabled)}
                turnstileSiteKey={data.turnstile_site_key || ''}
              />
            </div>
          </section>
        )}
      </main>

      <PublicFooter
        platformBranding={pbrand}
        footer={cfg.footer || {}}
        founderLoginUrl={data.founder_login_url || ''}
        onNavigate={navigate}
      />

      {lightbox && (
        <div className="ps-lightbox" role="dialog" aria-modal="true" aria-label={lightbox.title} onClick={() => setLightbox(null)}>
          <div className="ps-lightbox-inner" onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', color: '#f8fafc', marginBottom: 8 }}>
              <strong>{lightbox.title}</strong>
              <button type="button" className="ps-cf-btn" aria-label="Close preview" onClick={() => setLightbox(null)}>
                <X size={16} /> Close
              </button>
            </div>
            <img src={lightbox.url} alt={lightbox.alt} />
          </div>
        </div>
      )}
    </div>
  );
}
