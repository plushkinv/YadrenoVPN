import { el } from '../../sdk/dom.js';
export function Button({ children, tone = 'primary', className = '', ...props }) {
  return el(
    'button',
    { type: 'button', className: `button button--${tone} ${className}`, ...props },
    children
  );
}
