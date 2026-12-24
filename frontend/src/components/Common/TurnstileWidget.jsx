import { useEffect, useRef, useState } from 'react';

const SCRIPT_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
let scriptPromise = null;

function loadTurnstileScript() {
  if (typeof window === 'undefined') return Promise.resolve(null);
  if (window.turnstile) return Promise.resolve(window.turnstile);
  if (scriptPromise) return scriptPromise;
  scriptPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${SCRIPT_SRC}"]`);
    if (existing) {
      existing.addEventListener('load', () => resolve(window.turnstile || null), { once: true });
      existing.addEventListener('error', () => reject(new Error('turnstile_load_failed')), { once: true });
      return;
    }
    const s = document.createElement('script');
    s.src = SCRIPT_SRC;
    s.async = true;
    s.defer = true;
    s.onload = () => resolve(window.turnstile || null);
    s.onerror = () => {
      scriptPromise = null;
      reject(new Error('turnstile_load_failed'));
    };
    document.head.appendChild(s);
  });
  return scriptPromise;
}

export default function TurnstileWidget({ enabled, siteKey, resetKey = 0, onToken }) {
  const hostRef = useRef(null);
  const widgetIdRef = useRef(null);
  const onTokenRef = useRef(onToken);
  const [status, setStatus] = useState('');

  useEffect(() => {
    onTokenRef.current = onToken;
  }, [onToken]);

  useEffect(() => {
    if (!enabled || !siteKey) {
      onTokenRef.current?.('');
      return undefined;
    }
    let cancelled = false;
    loadTurnstileScript()
      .then((ts) => {
        if (cancelled || !ts || !hostRef.current) return;
        if (widgetIdRef.current !== null) {
          try { ts.remove(widgetIdRef.current); } catch { /* noop */ }
          widgetIdRef.current = null;
        }
        widgetIdRef.current = ts.render(hostRef.current, {
          sitekey: siteKey,
          callback: (tok) => {
            if (!cancelled) {
              setStatus('Security check verified.');
              onTokenRef.current?.(tok || '');
            }
          },
          'expired-callback': () => {
            if (!cancelled) {
              setStatus('Security check expired. Please verify again.');
              onTokenRef.current?.('');
            }
          },
          'error-callback': () => {
            if (!cancelled) {
              setStatus('Security check unavailable. Please retry.');
              onTokenRef.current?.('');
            }
          },
        });
        setStatus('');
      })
      .catch(() => {
        if (!cancelled) {
          setStatus('Unable to load security verification.');
          onTokenRef.current?.('');
        }
      });
    return () => {
      cancelled = true;
      if (widgetIdRef.current !== null && window.turnstile) {
        try { window.turnstile.remove(widgetIdRef.current); } catch { /* noop */ }
        widgetIdRef.current = null;
      }
    };
  }, [enabled, siteKey]);

  useEffect(() => {
    if (!enabled || !siteKey || !resetKey) return;
    onTokenRef.current?.('');
    if (widgetIdRef.current !== null && window.turnstile) {
      try { window.turnstile.reset(widgetIdRef.current); } catch { /* noop */ }
    }
  }, [enabled, siteKey, resetKey]);

  if (!enabled || !siteKey) return null;

  return (
    <div style={{ margin: '10px 0' }}>
      <div ref={hostRef} aria-label="Security verification challenge" />
      {status && (
        <p role="status" aria-live="polite" style={{ fontSize: '.75rem', margin: '4px 0 0', color: '#475569' }}>
          {status}
        </p>
      )}
    </div>
  );
}
