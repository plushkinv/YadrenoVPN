import { elementRef, elementId, localState, afterUpdate, el } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';

import { WifiOff } from '../../sdk/icons.js';
export function EditorConnection() {
  const root = elementRef(null),
    id = elementId();
  const [hovered, setHovered] = localState(false),
    [focused, setFocused] = localState(false);
  const [pinned, setPinned] = localState(false),
    [dismissed, setDismissed] = localState(false);
  const open = !dismissed && (hovered || focused || pinned);
  const close = () => {
    setPinned(false);
    setDismissed(true);
  };
  afterUpdate(() => {
    if (!open) return;
    const outside = (event) => {
      if (!root.current?.contains(event.target)) close();
    };
    const escape = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        close();
      }
    };
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape, true);
    window.addEventListener('blur', close);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('keydown', escape, true);
      window.removeEventListener('blur', close);
    };
  }, [open]);
  return el(
    'div',
    { ref: root, className: 'admin-editor-connection' },
    el(
      'button',
      {
        type: 'button',
        className: 'admin-icon admin-connection-icon',
        'aria-label': _tr('EditorConnection.1'),
        'aria-describedby': open ? id : undefined,
        'aria-expanded': open,
        onPointerEnter: (event) => {
          if (event.pointerType === 'mouse') {
            setHovered(true);
            setDismissed(false);
          }
        },
        onPointerLeave: () => setHovered(false),
        onFocus: () => {
          setFocused(true);
          setDismissed(false);
        },
        onBlur: () => {
          setFocused(false);
          close();
        },
        onClick: () => {
          setPinned(!pinned);
          setDismissed(pinned);
        },
      },
      el(WifiOff, { 'aria-hidden': 'true' })
    ),
    open &&
      el('div', { id: id, role: 'tooltip', className: 'admin-connection-tooltip' }, _tr('EditorConnection.2'))
  );
}
