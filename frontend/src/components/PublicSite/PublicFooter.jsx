import React from 'react';
import { ShieldCheck } from 'lucide-react';

const CURRENT_YEAR = new Date().getFullYear();

export default function PublicFooter({
  platformBranding = {},
  footer = {},
  founderLoginUrl = '',
  onNavigate,
}) {
  const brandName = platformBranding.platform_name || 'ExamProctor';
  const columns = Array.isArray(footer.columns) ? footer.columns.slice(0, 4) : [];

  const handleLink = (e, href) => {
    if (href && href.startsWith('/') && !href.startsWith('//')) {
      e.preventDefault();
      onNavigate(href);
    }
  };

  return (
    <footer className="ps-footer">
      <div className="ps-container">
        <div className="ps-footer-grid">
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: '#fff', fontWeight: 800, fontSize: '1.08rem', marginBottom: 10 }}>
              <span className="ps-brand-mark">
                {platformBranding.logo_url ? <img src={platformBranding.logo_url} alt="" /> : <ShieldCheck size={20} />}
              </span>
              {brandName}
            </div>
            <p style={{ margin: 0, fontSize: '0.88rem', color: '#94a3b8', maxWidth: '34ch' }}>
              {footer.description || 'Reliable multi-college digital examination software.'}
            </p>
          </div>

          {columns.map((col, ci) => (
            <div key={ci}>
              <h4>{col.title}</h4>
              <ul>
                {(col.links || []).map((lk, li) => (
                  <li key={li}>
                    <a
                      href={lk.href}
                      onClick={(e) => handleLink(e, lk.href)}
                      {...(lk.href?.startsWith('https://') ? { target: '_blank', rel: 'noopener noreferrer' } : {})}
                    >
                      {lk.label}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <div className="ps-footer-bottom">
          <span>© {CURRENT_YEAR} {footer.copyright_text || `${brandName}. All rights reserved.`}</span>
          {footer.show_founder_login !== false && founderLoginUrl && (
            <a href={founderLoginUrl} className="ps-founder-link">
              Founder Login
            </a>
          )}
        </div>
      </div>
    </footer>
  );
}
