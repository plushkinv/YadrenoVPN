import { elementId, el, withAttributes } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';

import { Button } from './Ui.js';
import { errorText } from '../i18n/app.js';
export function Field({ label, children }) {
  const id = elementId();
  return el(
    'div',
    { className: 'form-field' },
    el('label', { htmlFor: id }, label),
    withAttributes(children, { id })
  );
}
export function Failure({ error, retry }) {
  if (!error) return null;
  return el(
    'div',
    { role: 'alert', className: 'system-failure' },
    el('p', null, errorText(error)),
    retry && el(Button, { onClick: retry }, _tr('ApplicationBoundary.3'))
  );
}
export function Loading() {
  return el('p', { role: 'status', className: 'system-loading' }, _tr('Forms.1'));
}
