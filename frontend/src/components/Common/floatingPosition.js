export function computeFloatingPosition(triggerRect, menuWidth, menuHeight, align = 'left', gap = 6) {
  const vw = window.innerWidth || 1280;
  const vh = window.innerHeight || 720;
  const margin = 8;
  const spaceBelow = vh - triggerRect.bottom - gap - margin;
  const spaceAbove = triggerRect.top - gap - margin;
  const openUp = spaceBelow < Math.min(menuHeight, 260) && spaceAbove > spaceBelow;
  const effW = Math.min(Math.max(menuWidth, triggerRect.width), vw - margin * 2);
  let left = align === 'right' ? triggerRect.right - effW : triggerRect.left;
  left = Math.max(margin, Math.min(left, vw - effW - margin));
  const maxHeight = Math.max(120, Math.min(300, openUp ? spaceAbove : spaceBelow));
  const style = {
    position: 'fixed',
    left: Math.round(left),
    minWidth: Math.round(Math.min(triggerRect.width, vw - margin * 2)),
    maxWidth: Math.round(vw - margin * 2),
    maxHeight: Math.round(maxHeight),
    zIndex: 12000,
    ...(openUp
      ? { bottom: Math.round(vh - triggerRect.top + gap), top: 'auto' }
      : { top: Math.round(triggerRect.bottom + gap), bottom: 'auto' }),
  };
  return { style, openUp, maxHeight };
}
