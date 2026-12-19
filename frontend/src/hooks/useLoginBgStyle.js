import { useEffect, useState } from 'react';

const HEX_RE = /^#[0-9a-fA-F]{6}$/;

/**
 * Returns dynamic inline styles for Student/Faculty split login screens.
 * Preserves the exact existing default CSS background when `login_bg_mode === 'default'`.
 * Automatically falls back to default if a custom image fails to load.
 */
export function useLoginBgStyle(branding) {
  const mode = String(branding?.login_bg_mode || 'default').toLowerCase();
  const url = String(branding?.login_bg_url || '').trim();
  const color = String(branding?.login_bg_color || '').trim();
  const [failedUrl, setFailedUrl] = useState('');

  useEffect(() => {
    if (mode !== 'image' || !url || typeof Image === 'undefined') return undefined;
    let cancelled = false;
    const img = new Image();
    img.onload = () => {
      if (!cancelled) setFailedUrl('');
    };
    img.onerror = () => {
      if (!cancelled) setFailedUrl(url);
    };
    img.src = url;
    return () => {
      cancelled = true;
    };
  }, [mode, url]);

  if (mode === 'image' && url && failedUrl !== url) {
    const safeUrl = url.replace(/"/g, '%22').replace(/'/g, '%27');
    return {
      isCustom: true,
      mode: 'image',
      artStyle: {
        backgroundImage: `linear-gradient(135deg, rgba(15, 23, 42, 0.72), rgba(15, 23, 42, 0.52)), url("${safeUrl}")`,
        backgroundSize: 'cover',
        backgroundPosition: 'center',
        backgroundRepeat: 'no-repeat',
      },
      wrapStyle: undefined,
    };
  }

  if (mode === 'color' && HEX_RE.test(color)) {
    return {
      isCustom: true,
      mode: 'color',
      artStyle: {
        background: `linear-gradient(145deg, ${color}, ${color}DD)`,
      },
      wrapStyle: undefined,
    };
  }

  return { isCustom: false, mode: 'default', artStyle: undefined, wrapStyle: undefined };
}
