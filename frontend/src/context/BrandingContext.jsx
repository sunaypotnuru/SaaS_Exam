import React, { useEffect, useState, useCallback, useRef } from 'react';
import { publicApi, syncDesktopChrome } from '../services/api';
import { BrandingContext, DEFAULT_BRANDING } from './brandingConstants';

function _hostKey(suffix = '') {
  const host = (typeof window !== 'undefined' ? window.location.host : 'default') || 'default';
  return `uai_branding:${host}${suffix}`;
}

function _cacheSmallBranding(obj) {
  try {
    // Never write multi-MB base64 background images into localStorage (avoids QuotaExceededError).
    const safe = { ...obj };
    if (safe.login_bg_url && safe.login_bg_url.length > 4096) {
      safe.login_bg_url = '';
    }
    if (safe.logo_url && safe.logo_url.length > 200000) {
      safe.logo_url = '';
    }
    if (safe.favicon_url && safe.favicon_url.length > 100000) {
      safe.favicon_url = '';
    }
    localStorage.setItem(_hostKey(), JSON.stringify(safe));
    localStorage.setItem(_hostKey(':ts'), String(Date.now()));
  } catch {
    /* ignore quota or storage errors */
  }
}

function _isPublicShowcaseHost() {
  if (typeof document === 'undefined') return false;
  const meta = document.querySelector('meta[name="ep-host-mode"]');
  return (meta?.getAttribute('content') || '').toLowerCase() === 'public';
}

export function BrandingProvider({ children }) {
  const [branding, setBranding] = useState(() => {
    try {
      const cached = localStorage.getItem(_hostKey());
      if (cached) return { ...DEFAULT_BRANDING, ...JSON.parse(cached) };
    } catch {
      /* ignore */
    }
    return DEFAULT_BRANDING;
  });
  const genRef = useRef(0);

  const reloadBranding = useCallback(async () => {
    if (_isPublicShowcaseHost()) return;
    const myGen = ++genRef.current;
    try {
      const data = await publicApi.branding();
      if (myGen === genRef.current && data && typeof data === 'object') {
        setBranding((prev) => {
          const next = {
            ...DEFAULT_BRANDING,
            ...prev,
            ...data,
            logo_url: (data.logo_url || '').trim(),
            favicon_url: (data.favicon_url || '').trim(),
            login_bg_mode: (data.login_bg_mode || 'default').toLowerCase(),
            login_bg_url: (data.login_bg_url || '').trim(),
            login_bg_color: (data.login_bg_color || '').trim(),
          };
          _cacheSmallBranding(next);
          return next;
        });
      }
    } catch {
      // offline or server starting up; cached / default values persist
    }
  }, []);

  useEffect(() => {
    if (_isPublicShowcaseHost()) return undefined;
    let ignore = false;
    const myGen = genRef.current;
    publicApi.branding().then((data) => {
      if (!ignore && myGen === genRef.current && data && typeof data === 'object') {
        setBranding((prev) => {
          const next = {
            ...DEFAULT_BRANDING,
            ...prev,
            ...data,
            logo_url: (data.logo_url || '').trim(),
            favicon_url: (data.favicon_url || '').trim(),
            login_bg_mode: (data.login_bg_mode || 'default').toLowerCase(),
            login_bg_url: (data.login_bg_url || '').trim(),
            login_bg_color: (data.login_bg_color || '').trim(),
          };
          _cacheSmallBranding(next);
          return next;
        });
      }
    }).catch(() => {
      /* ignore */
    });
    return () => {
      ignore = true;
    };
  }, []);

  useEffect(() => {
    if (_isPublicShowcaseHost()) return undefined;
    const syncOnVisible = () => {
      if (typeof document !== 'undefined' && document.visibilityState !== 'visible') return;
      try {
        const lastTs = Number(localStorage.getItem(_hostKey(':ts')) || 0);
        if (lastTs && (Date.now() - lastTs) < 20000) return;
      } catch {
        /* ignore */
      }
      reloadBranding();
    };
    window.addEventListener('focus', syncOnVisible);
    document.addEventListener('visibilitychange', syncOnVisible);
    return () => {
      window.removeEventListener('focus', syncOnVisible);
      document.removeEventListener('visibilitychange', syncOnVisible);
    };
  }, [reloadBranding]);

  useEffect(() => {
    const isPlatform = typeof window !== 'undefined' && (window.location.hostname || '').toLowerCase().startsWith('admin.');
    if (isPlatform) {
      const pname = (branding?.platform_name || branding?.display_name || 'ExamProctor').trim();
      const psub = (branding?.console_subtitle || 'Super Admin Console').trim();
      document.title = `${pname} — ${psub}`;
      return;
    }
    const title = branding?.portal_title || DEFAULT_BRANDING.portal_title;
    document.title = title;
    const shortName = (branding?.short_name || '').trim();
    const isFaculty = typeof window !== 'undefined' && window.ExamProctorShell?.role === 'faculty';
    syncDesktopChrome({
      title: isFaculty
        ? (shortName ? `${shortName} · ExamProctor Faculty` : 'ExamProctor Faculty')
        : (shortName ? `${shortName} · ExamProctor` : title),
    });
  }, [branding?.portal_title, branding?.short_name, branding?.platform_name, branding?.display_name, branding?.console_subtitle]);

  // Apply per-tenant theme color CSS variables dynamically
  useEffect(() => {
    if (typeof document === 'undefined') return;
    const tc = branding?.theme_colors && typeof branding.theme_colors === 'object' ? branding.theme_colors : {};
    const root = document.documentElement;
    const map = {
      primary: '--ep-primary',
      primary_dark: '--ep-primary-dark',
      accent: '--ep-accent',
      sidebar_bg: '--ep-sidebar-bg',
      surface_bg: '--ep-surface-bg',
    };
    Object.entries(map).forEach(([k, cssVar]) => {
      const val = tc[k];
      if (val && /^#[0-9a-fA-F]{6}$/.test(val)) {
        root.style.setProperty(cssVar, val);
      } else {
        root.style.removeProperty(cssVar);
      }
    });
  }, [branding?.theme_colors]);

  useEffect(() => {
    if (typeof document === 'undefined' || _isPublicShowcaseHost()) return;
    const icon = (branding?.favicon_url || branding?.logo_url || '').trim();
    const targetHref = icon || '/favicon.png';
    const mimeMatch = /^data:(image\/[a-zA-Z0-9+.-]+);/i.exec(targetHref);
    const targetType = mimeMatch ? mimeMatch[1] : (targetHref.endsWith('.svg') ? 'image/svg+xml' : 'image/png');
    document.querySelectorAll('link[rel="icon"], link[rel="shortcut icon"], link[rel="apple-touch-icon"]').forEach((el) => el.remove());
    ['icon', 'shortcut icon', 'apple-touch-icon'].forEach((rel) => {
      const link = document.createElement('link');
      link.setAttribute('rel', rel);
      if (rel !== 'apple-touch-icon') link.setAttribute('type', targetType);
      link.setAttribute('href', targetHref);
      document.head.appendChild(link);
    });
  }, [branding?.favicon_url, branding?.logo_url]);

  const setBrandingState = useCallback((newValues) => {
    genRef.current += 1;
    setBranding((prev) => {
      const updated = { ...prev, ...newValues };
      _cacheSmallBranding(updated);
      return updated;
    });
  }, []);

  return (
    <BrandingContext.Provider value={{ branding, reloadBranding, setBrandingState }}>
      {children}
    </BrandingContext.Provider>
  );
}
