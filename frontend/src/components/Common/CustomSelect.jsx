import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Check, ChevronDown, Search } from 'lucide-react';
import { computeFloatingPosition } from './floatingPosition';

export default function CustomSelect({
  value,
  onChange,
  options = [],
  placeholder = 'Select an option…',
  disabled = false,
  searchable,
  searchPlaceholder = 'Search…',
  variant = 'default',
  pillColors,
  className = '',
  style,
  ariaLabel,
  id,
  name,
  emptyText = 'No matches found',
  menuMinWidth,
  align = 'left',
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIdx, setActiveIdx] = useState(0);
  const [floatPos, setFloatPos] = useState(null);
  const rootRef = useRef(null);
  const triggerRef = useRef(null);
  const menuRef = useRef(null);
  const searchRef = useRef(null);
  const listRef = useRef(null);

  const normalized = useMemo(
    () =>
      options.map((opt) =>
        typeof opt === 'string'
          ? { value: opt, label: opt }
          : { ...opt, value: opt.value ?? '', label: opt.label ?? String(opt.value ?? '') }
      ),
    [options]
  );

  const selected = useMemo(
    () => normalized.find((o) => String(o.value) === String(value ?? '')) || null,
    [normalized, value]
  );

  const showSearch = searchable ?? normalized.length > 7;

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return normalized;
    return normalized.filter((o) =>
      `${o.label} ${o.sub || ''} ${o.value} ${o.badge || ''}`.toLowerCase().includes(q)
    );
  }, [normalized, query]);

  const updatePosition = useCallback(() => {
    if (!triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const estW = Math.max(menuMinWidth || 0, menuRef.current?.offsetWidth || 0, variant === 'pill' ? 156 : rect.width);
    const estH = menuRef.current?.offsetHeight || Math.min(290, (filtered.length || 1) * 38 + (showSearch ? 46 : 14));
    const computed = computeFloatingPosition(rect, estW, estH, align, 5);
    setFloatPos(computed);
  }, [align, filtered.length, menuMinWidth, showSearch, variant]);

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
  }, [open, filtered.length, updatePosition]);

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (rootRef.current?.contains(e.target)) return;
      if (menuRef.current?.contains(e.target)) return;
      setOpen(false);
    };
    const onScroll = (e) => {
      if (menuRef.current?.contains(e.target)) return;
      setOpen(false);
    };
    const onResize = () => updatePosition();
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    window.addEventListener('resize', onResize);
    window.addEventListener('scroll', onScroll, true);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
      window.removeEventListener('resize', onResize);
      window.removeEventListener('scroll', onScroll, true);
    };
  }, [open, updatePosition]);

  useEffect(() => {
    if (open && showSearch) {
      const tid = setTimeout(() => searchRef.current?.focus(), 20);
      return () => clearTimeout(tid);
    }
    return undefined;
  }, [open, showSearch]);

  const openMenu = () => {
    const idx = Math.max(0, normalized.findIndex((o) => String(o.value) === String(value ?? '')));
    setActiveIdx(idx);
    setQuery('');
    setOpen(true);
  };

  const closeMenu = () => {
    setOpen(false);
    setQuery('');
    setFloatPos(null);
  };

  const toggle = (e) => {
    e?.stopPropagation?.();
    if (disabled) return;
    if (open) closeMenu();
    else openMenu();
  };

  const commit = (opt, e) => {
    e?.stopPropagation?.();
    if (!opt || opt.disabled) return;
    onChange?.(opt.value);
    closeMenu();
    triggerRef.current?.focus();
  };

  const onKeyDown = (e) => {
    if (disabled) return;
    if (e.key === 'Escape') {
      if (open) {
        e.preventDefault();
        e.stopPropagation();
        setOpen(false);
        triggerRef.current?.focus();
      }
      return;
    }
    if (!open) {
      if (e.key === 'Enter' || e.key === ' ' || e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        setOpen(true);
      }
      return;
    }
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIdx((i) => Math.min(Math.max(0, filtered.length - 1), i + 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIdx((i) => Math.max(0, i - 1));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (filtered[activeIdx]) commit(filtered[activeIdx], e);
    }
  };

  useEffect(() => {
    if (!open || !listRef.current) return;
    const el = listRef.current.querySelector(`[data-idx="${activeIdx}"]`);
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ block: 'nearest' });
    }
  }, [activeIdx, open]);

  const triggerStyle =
    variant === 'pill' && pillColors
      ? {
          background: pillColors.bg,
          color: pillColors.color,
          borderColor: pillColors.border || 'transparent',
          ...style,
        }
      : style;

  const listMaxH = floatPos ? Math.max(96, floatPos.maxHeight - (showSearch ? 46 : 12)) : 248;

  return (
    <div
      ref={rootRef}
      className={`csel csel-${variant}${open ? ' open' : ''}${disabled ? ' disabled' : ''}${className ? ` ${className}` : ''}`}
      onClick={(e) => e.stopPropagation()}
    >
      {name && <input type="hidden" name={name} value={value ?? ''} />}
      <button
        ref={triggerRef}
        id={id}
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={ariaLabel && selected ? `${selected.label} — ${ariaLabel}` : ariaLabel}
        className="csel-trigger"
        style={triggerStyle}
        onClick={toggle}
        onKeyDown={onKeyDown}
      >
        <span className="csel-value">
          {selected?.swatch && (
            <span className="csel-swatch" style={{ background: selected.swatch }} />
          )}
          {selected?.dot && (
            <span className="csel-dot" style={{ background: selected.dot }} />
          )}
          <span className="csel-label">
            {selected ? selected.label : <span className="csel-placeholder">{placeholder}</span>}
          </span>
          {selected?.badge && variant !== 'pill' && (
            <span className="csel-badge">{selected.badge}</span>
          )}
        </span>
        <ChevronDown size={variant === 'pill' ? 13 : 15} className="csel-chev" />
      </button>

      {open && typeof document !== 'undefined' && createPortal(
        <div
          ref={menuRef}
          className={`csel-menu csel-portal-menu${floatPos?.openUp ? ' up' : ''}`}
          style={{
            ...(floatPos?.style || { position: 'fixed', top: -9999, left: -9999, zIndex: 12000 }),
            ...(menuMinWidth ? { minWidth: menuMinWidth } : {}),
            visibility: floatPos ? 'visible' : 'hidden',
          }}
          role="listbox"
          aria-label={ariaLabel || placeholder}
          onClick={(e) => e.stopPropagation()}
          onKeyDown={onKeyDown}
        >
          {showSearch && (
            <div className="csel-search">
              <Search size={13} />
              <input
                ref={searchRef}
                type="text"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setActiveIdx(0);
                }}
                placeholder={searchPlaceholder}
                aria-label={searchPlaceholder}
              />
            </div>
          )}
          <div className="csel-list" ref={listRef} style={{ maxHeight: listMaxH }}>
            {filtered.length === 0 ? (
              <div className="csel-empty">{emptyText}</div>
            ) : (
              filtered.map((opt, idx) => {
                const isSel = String(opt.value) === String(value ?? '');
                const isActive = idx === activeIdx;
                return (
                  <button
                    key={`${opt.value}-${idx}`}
                    type="button"
                    role="option"
                    aria-selected={isSel}
                    data-idx={idx}
                    disabled={opt.disabled}
                    className={`csel-opt${isSel ? ' sel' : ''}${isActive ? ' active' : ''}`}
                    onMouseEnter={() => setActiveIdx(idx)}
                    onClick={(e) => commit(opt, e)}
                  >
                    <span className="csel-opt-main">
                      {opt.swatch && (
                        <span className="csel-swatch lg" style={{ background: opt.swatch }} />
                      )}
                      {opt.dot && (
                        <span className="csel-dot" style={{ background: opt.dot }} />
                      )}
                      <span className="csel-opt-text">
                        <span className="csel-opt-lbl">{opt.label}</span>
                        {opt.sub && <span className="csel-opt-sub">{opt.sub}</span>}
                      </span>
                    </span>
                    <span className="csel-opt-right">
                      {opt.badge && <span className="csel-badge">{opt.badge}</span>}
                      {isSel && <Check size={14} className="csel-check" />}
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>,
        document.body
      )}
    </div>
  );
}
