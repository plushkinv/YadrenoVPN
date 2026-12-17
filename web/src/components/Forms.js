import { elementId, el, withAttributes, Group } from '../../sdk/dom.js';

import { appText as t, errorText } from '../i18n/app.js';
import { Button } from './Ui.js';
import { ApiError } from '../api/client.js';
export function Field({ label, children, hideLabel = false }) {
  const id = elementId();
  return el(
    'div',
    { className: 'form-field' },
    el('label', { className: hideLabel ? 'visually-hidden' : undefined, htmlFor: id }, label),
    withAttributes(children, { id })
  );
}
export function Form({ children, onSubmit, busy, submit = t.continue, submitDisabled = false }) {
  return el(
    'form',
    {
      className: 'app-form',
      onSubmit: (event) => {
        event.preventDefault();
        if (!busy && !submitDisabled) onSubmit();
      },
    },
    el('fieldset', { disabled: busy }, children),
    el(Button, { type: 'submit', disabled: busy || submitDisabled }, busy ? t.loading : submit)
  );
}
export function Failure({ error, retry }) {
  if (!error) return null;
  return el(
    'div',
    { className: 'notice notice--error', role: 'alert' },
    el('p', null, errorText(error)),
    error instanceof ApiError &&
      error.operationId &&
      el('a', { href: '#operation/' + encodeURIComponent(error.operationId) }, t.checkOperation),
    retry && el(Button, { tone: 'secondary', onClick: retry }, t.retry)
  );
}
export function Loading() {
  return el(
    'div',
    { className: 'panel empty-state', role: 'status', 'aria-busy': 'true' },
    el('span', { className: 'loader' }),
    el('p', null, t.loading)
  );
}
export function Empty() {
  return el('p', { className: 'muted' }, t.empty);
}
export function Resource({ state, children }) {
  if (state.data !== undefined)
    return el(Group, null, children(state.data), el(Failure, { error: state.error, retry: state.retry }));
  return state.loading
    ? el(Loading, null)
    : state.error
      ? el(Failure, { error: state.error, retry: state.retry })
      : el(Empty, null);
}
