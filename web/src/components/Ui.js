import { el, elementRef, afterUpdate, elementId } from '../../sdk/dom.js';

import { ArrowLeft, ArrowUpRight, Check, ChevronRight, X } from '../../sdk/icons.js';
import { ru } from '../i18n/ru.js';
function BaseButton({ children, tone = 'primary', className = '', ...props }) {
  return el(
    'button',
    { type: 'button', className: `button button--${tone} ${className}`, ...props },
    children
  );
}
function BasePageHeading({ title, caption, back, action, autoFocus = false }) {
  const heading = elementRef(null);
  afterUpdate(() => {
    if (autoFocus) heading.current?.focus({ preventScroll: true });
  }, [autoFocus, title]);
  return el(
    'div',
    { className: 'page-heading' },
    back &&
      el(
        Button,
        { tone: 'quiet', onClick: back, className: 'back-button' },
        el(ArrowLeft, { size: 18 }),
        ru.back
      ),
    el(
      'div',
      { className: 'heading-row' },
      el(
        'div',
        null,
        el('h1', { ref: heading, tabIndex: autoFocus ? -1 : undefined }, title),
        caption && el('p', null, caption)
      ),
      action
    )
  );
}
function BaseBadge({ children, tone = 'success' }) {
  return el('span', { className: `badge badge--${tone}` }, el('span', { className: 'status-dot' }), children);
}
function BaseRowButton({ icon, title, caption, onClick, trailing, danger = false, 'data-ui': dataUi }) {
  return el(
    'button',
    {
      className: 'row-button' + (danger ? ' row-button--danger' : ''),
      type: 'button',
      onClick: onClick,
      'data-ui': dataUi,
    },
    el('span', { className: 'icon-box' }, icon),
    el('span', { className: 'row-text' }, el('strong', null, title), caption && el('span', null, caption)),
    trailing ?? el(ChevronRight, { size: 20, className: 'muted', 'aria-hidden': 'true' })
  );
}
function BaseDialog({ title, children, onClose }) {
  const dialog = elementRef(null);
  const titleId = elementId();
  afterUpdate(() => {
    const element = dialog.current;
    const previous = document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    element?.showModal();
    return () => {
      element?.close();
      document.body.style.overflow = overflow;
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, []);
  return el(
    'dialog',
    {
      ref: dialog,
      className: 'dialog',
      'aria-labelledby': titleId,
      onCancel: (event) => {
        event.preventDefault();
        onClose();
      },
      onKeyDown: (event) => {
        if (event.key !== 'Tab') return;
        const focusable = Array.from(
          event.currentTarget.querySelectorAll(
            'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
          )
        ).filter((item) => item.getClientRects().length > 0);
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        }
        if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      },
      onClick: (event) => {
        if (event.target === event.currentTarget) onClose();
      },
    },
    el(
      'div',
      { className: 'dialog-body' },
      el(
        'div',
        { className: 'dialog-heading' },
        el('h2', { id: titleId }, title),
        el(
          Button,
          { tone: 'quiet', className: 'icon-button', onClick: onClose, 'aria-label': ru.close },
          el(X, { size: 21 })
        )
      ),
      children
    )
  );
}
function BaseCheckList({ items }) {
  return el(
    'ul',
    { className: 'check-list' },
    items.map((item) => el('li', { key: item }, el(Check, { size: 18 }), el('span', null, item)))
  );
}
export function ExternalArrow() {
  return el(ArrowUpRight, { size: 20, 'aria-hidden': 'true' });
}
export const Button = BaseButton;
export const PageHeading = BasePageHeading;
export const Badge = BaseBadge;
export const RowButton = BaseRowButton;
export const Dialog = BaseDialog;
export const CheckList = BaseCheckList;
