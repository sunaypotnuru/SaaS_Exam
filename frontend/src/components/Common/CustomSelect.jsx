import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, Search } from 'lucide-react';

/**
 * Accessible custom dropdown menu with search, swatches, subtitles, badges,
 * keyboard navigation, and automatic upward/downward placement.
 */
export default function CustomSelect({
  value,
  onChange,
  options = [],
  placeholder = 'Select an option…',
  disabled = false,
  searchable,
  searchPlaceholder = 'Search…',
  variant = 'default', // 'default' | 'dark' | 'pill'
  pillColors, // { bg, color, border } when variant === 'pill'
  className = '',
  style,
  ariaLabel,
  id,
  name,
  emptyText = 'No matches found',
  menuMinWidth,
  align = 'left', // 'left' | 'right'
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIdx, setActiveIdx] = useState(0);
  const [openUp, setOpenUp] = useState(false);
  const rootRef = useRef(null);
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

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    const onScrollOrResize = () => {
      if (!rootRef.current) return;
      const r = rootRef.current.getBoundingClientRect();
      const spaceBelow = window.innerHeight - r.bottom;
      setOpenUp(spaceBelow < 270 && r.top > 270);
    };
    onScrollOrResize();
    document.addEventListener('mousedown', onDown);
    window.addEventListener('resize', onScrollOrResize);
    window.addEventListener('scroll', onScrollOrResize, true);
    return () => {
      document.removeEventListener('mousedown', onDown);
      window.removeEventListener('resize', onScrollOrResize);
      window.removeEventListener('scroll', onScrollOrResize, true);
    };
  }, [open]);

  useEffect(() => {
    if (open) {
      const idx = Math.max(
        0,
        filtered.findIndex((o) => String(o.value) === String(value ?? ''))
      );
      setActiveIdx(idx);
      if (showSearch) {
        setTimeout(() => searchRef.current?.focus(), 20);
      }
    } else {
      setQuery('');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const toggle = (e) => {
    e?.stopPropagation?.();
    if (disabled) return;
    setOpen((v) => !v);
  };

  const commit = (opt, e) => {
    e?.stopPropagation?.();
    if (!opt || opt.disabled) return;
    onChange?.(opt.value);
    setOpen(false);
  };

  const onKeyDown = (e) => {
    if (disabled) return;
    if (e.key === 'Escape') {
      if (open) {
        e.preventDefault();
        e.stopPropagation();
        setOpen(false);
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
      setActiveIdx((i) => Math.min(filtered.length - 1, i + 1));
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

  return (
    <div
      ref={rootRef}
      className={`csel csel-${variant}${open ? ' open' : ''}${disabled ? ' disabled' : ''}${className ? ` ${className}` : ''}`}
      onClick={(e) => e.stopPropagation()}
    >
      {name && <input type="hidden" name={name} value={value ?? ''} />}
      <button
        id={id}
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={ariaLabel}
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

      {open && (
        <div
          className={`csel-menu${openUp ? ' up' : ''}${align === 'right' ? ' right' : ''}`}
          style={menuMinWidth ? { minWidth: menuMinWidth } : undefined}
          role="listbox"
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
          <div className="csel-list" ref={listRef}>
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
        </div>
      )}
    </div>
  );
}
