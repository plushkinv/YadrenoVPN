import { text as _tr } from '../i18n/runtime.js';
export const scenarios = {
  get active() {
    return _tr('contracts.1');
  },
  get empty() {
    return _tr('contracts.2');
  },
  get loading() {
    return _tr('contracts.3');
  },
  get error() {
    return _tr('contracts.4');
  },
  get pending() {
    return _tr('contracts.5');
  },
  get confirmed() {
    return _tr('contracts.6');
  },
  get issuing() {
    return _tr('app.issuing');
  },
  get ready() {
    return _tr('app.ready');
  },
  get expired() {
    return _tr('contracts.7');
  },
  get traffic() {
    return _tr('contracts.8');
  },
  get unknown() {
    return _tr('contracts.9');
  },
  get unconfigured() {
    return _tr('contracts.10');
  },
  get disabled() {
    return _tr('app.disabled');
  },
};
