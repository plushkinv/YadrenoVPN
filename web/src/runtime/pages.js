import { el } from '../../sdk/dom.js';
import { text } from '../i18n/runtime.js';
import { pages, templates } from './registry-data.js';

export const basePages = await Promise.all(pages.map(async page => {
  const component = page.file.endsWith('.html')
    ? () => el('section', { trustedHtml: templates[page.file] })
    : (await import(new URL('../../' + page.file, import.meta.url).href))[page.export ?? 'default'];
  if (typeof component !== 'function') throw new Error('Missing page export in ' + page.file);
  return {
    ...page, component,
    get title() { return page.title ?? text('app.' + page.title_key); },
  };
}));
