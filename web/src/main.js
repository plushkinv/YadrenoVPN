import { mountView, el, watchStore } from '../sdk/dom.js';
import { AppContext, BackContext } from './runtime/context.js';
import { applicationContext } from '../sdk/runtime/application-context.js';
import { bindApplicationStorage } from '../sdk/runtime/application-storage.js';
import { App } from './App.js';
import { text } from './i18n/runtime.js';

export function mount(element, runtime) {
  function render() {
    const snapshot = watchStore(runtime.subscribe, runtime.getSnapshot);
    const app = applicationContext(runtime, snapshot);
    bindApplicationStorage(app.storage);
    document.documentElement.style.colorScheme = snapshot.theme;
    for (const [key, value] of Object.entries(snapshot.insets)) {
      document.documentElement.style.setProperty(key, value);
    }
    return el(BackContext.Provider, { value: app.back }, el(AppContext.Provider, { value: app }, el(App)));
  }
  return mountView(element, render, () => {
    const message = document.createElement('p');
    message.setAttribute('role', 'alert');
    message.textContent = text('app.unavailable');
    const retry = document.createElement('button');
    retry.textContent = text('app.retry');
    retry.onclick = () => runtime.call('reload', []);
    element.replaceChildren(message, retry);
  });
}
