import { stableCallback, watchStore, el } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';

import { useAction } from '../runtime/context.js';
import { Button } from './Ui.js';
import { Failure } from './Forms.js';
const titles = {
  get unavailable() {
    return _tr('NativeConnection.1');
  },
  get disconnected() {
    return _tr('NativeConnection.2');
  },
  get permission() {
    return _tr('NativeConnection.3');
  },
  get denied() {
    return _tr('NativeConnection.4');
  },
  get connecting() {
    return _tr('NativeConnection.5');
  },
  get connected() {
    return _tr('NativeConnection.6');
  },
  get error() {
    return _tr('NativeConnection.7');
  },
};
/** The bridge alone reports connection state. Web/API health cannot set it. */
export function NativeConnection({ bridge, importProfile }) {
  const subscribe = stableCallback((listener) => bridge?.subscribe(listener) ?? (() => {}), [bridge]);
  watchStore(subscribe, () => (bridge ? `${bridge.state()}:${bridge.hasProfile()}` : 'unavailable:false'));
  const state = bridge?.state() ?? 'unavailable';
  const action = useAction();
  const cancel = useAction();
  if (!bridge) return null;
  return el(
    'section',
    { className: 'panel form-panel', 'data-ui': 'connection.native' },
    bridge.simulator && el('p', { className: 'notice' }, _tr('NativeConnection.8')),
    el('div', { role: 'status' }, el('h2', null, titles[state])),
    !bridge.hasProfile() && el('p', null, _tr('NativeConnection.9')),
    el(
      'div',
      { className: 'button-row' },
      state === 'connected'
        ? el(
            Button,
            { disabled: action.busy, onClick: () => action.run(() => bridge.disconnect()) },
            _tr('NativeConnection.10')
          )
        : state === 'permission' || state === 'connecting'
          ? el(
              Button,
              { disabled: cancel.busy, onClick: () => cancel.run(() => bridge.cancel()) },
              _tr('NativeConnection.11')
            )
          : el(
              Button,
              {
                disabled: action.busy || state === 'unavailable' || !bridge.hasProfile(),
                onClick: () => action.run(() => bridge.connect()),
              },
              state === 'error' || state === 'denied'
                ? _tr('NativeConnection.12')
                : _tr('NativeConnection.13')
            ),
      importProfile &&
        el(
          Button,
          { tone: 'secondary', disabled: action.busy, onClick: () => action.run(importProfile) },
          _tr('NativeConnection.14')
        )
    ),
    el(Failure, { error: action.error || cancel.error })
  );
}
