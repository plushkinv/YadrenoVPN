import { templates } from './registry-data.js';

// Signed data is available offline and inside the administrator's preview.
export function template(file) {
  if (!Object.hasOwn(templates, file)) throw new Error('Missing HTML template: ' + file);
  const fragment = document.createElement('template');
  fragment.innerHTML = templates[file];
  return fragment.content.cloneNode(true);
}
