import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { computeFloatingPosition } from './floatingPosition';

export default function PortalMenu({
  trigger,
  items = [],
  align = 'right',
  minWidth = 180,
  ariaLabel = 'Actions menu',
}) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState(null);
  const [activeIdx, setActiveIdx] = useState(0);
  const triggerWrapRef = useRef(null);
  const menuRef = useRef(null);

  const enabledItems = items.filter((it) => it && !it.hidden);

  const reposition = useCallback(() => {
    const el = triggerWrapRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const mw = Math.max(minWidth, menuRef.current?.offsetWidth || minWidth);
    const mh = menuRef.current?.offsetHeight || Math.max(120, enabledItems.length * 36 + 12);
    setPos(computeFloatingPosition(rect, mw, mh, align));
  }, [align, enabledItems.length, minWidth]);

  useLayoutEffect(() => {
    if (!open) return;
    reposition();
  }, [open, reposition]);

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (triggerWrapRef.current?.contains(e.target)) return;
      if (menuRef.current?.contains(e.target)) return;
      setOpen(false);
    };
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        setOpen(false);
        triggerWrapRef.current?.querySelector('button')?.focus();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        setActiveIdx((i) => Math.min(enabledItems.length - 1, i + 1));
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        setActiveIdx((i) => Math.max(0, i - 1));
      }
    };
    const onScroll = (e) => {
      if (menuRef.current?.contains(e.target)) return;
      setOpen(false);
    };
    const onResize = () => setOpen(false);
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', onResize);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', onResize);
    };
  }, [open, enabledItems.length]);

  const toggle = (e) => {
    e?.stopPropagation?.();
    setActiveIdx(0);
    setOpen((v) => !v);
  };

  return (
    <>
      <span ref={triggerWrapRef} style={{ display: 'inline-flex' }}>
        {trigger({ open, toggle, ariaProps: { 'aria-haspopup': 'menu', 'aria-expanded': open, 'aria-label': ariaLabel } })}
      </span>
      {open && typeof document !== 'undefined' && createPortal(
        <div
          ref={menuRef}
          role="menu"
          aria-label={ariaLabel}
          className={`csel-portal-menu${pos?.openUp ? ' up' : ''}`}
          style={{ ...(pos?.style || { position: 'fixed', top: -9999, left: -9999, zIndex: 3200 }), minWidth }}
          onClick={(e) => e.stopPropagation()}
        >
          {enabledItems.map((item, idx) => (
            <button
              key={item.key || item.label || idx}
              type="button"
              role="menuitem"
              disabled={item.disabled}
              className={`csel-opt${item.danger ? ' danger' : ''}${idx === activeIdx ? ' active' : ''}`}
              onMouseEnter={() => setActiveIdx(idx)}
              onClick={(e) => {
                e.stopPropagation();
                if (item.disabled) return;
                setOpen(false);
                item.onSelect?.();
              }}
            >
              <span className="csel-opt-main">
                {item.icon}
                <span className="csel-opt-text">
                  <span className="csel-opt-lbl">{item.label}</span>
                  {item.sub && <span className="csel-opt-sub">{item.sub}</span>}
                </span>
              </span>
            </button>
          ))}
        </div>,
        document.body
      )}
    </>
  );
}
