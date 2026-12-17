import { mountView, el } from '../sdk/dom.js';
import { Runtime } from './Runtime.js';
import { loadEnvironment } from './runtime/environment.js';
import { text } from './i18n/runtime.js';

const root = document.getElementById('platform');
function failure() {
  const box = document.createElement('section');
  box.setAttribute('role', 'alert');
  const reload = document.createElement('button');
  reload.textContent = text('ApplicationBoundary.3');
  reload.onclick = () => location.reload();
  box.append(text('ApplicationBoundary.1'), ' ', text('ApplicationBoundary.2'), reload);
  root.replaceChildren(box);
}

loadEnvironment().then(environment => {
  mountView(root, () => el(Runtime, { environment }), failure);
}, failure);
