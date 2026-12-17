import { watchStore } from '../../sdk/dom.js';
import dictionaries from './dictionaries.js';

import { createTranslator } from '../../sdk/i18n/catalog.js';
export { availableLanguages, direction } from '../../sdk/i18n/catalog.js';
// All dictionaries are bundled with this editable application; translation does not fetch data.
const translator = createTranslator(dictionaries, document.documentElement.lang || 'ru');
let customized = false;
export const text = translator.text;
export const getLanguage = translator.getLanguage;
export function bindInstallationLanguage(language = 'ru') {
  if (!customized) translator.setLanguage(language);
}
/** Optional application-only customization. The stock UI has no language switch. */
export function setApplicationLanguage(language) {
  translator.setLanguage(language);
  customized = true;
}
export function useLanguage() {
  return watchStore(translator.subscribe, translator.getLanguage);
}
