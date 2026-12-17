import dictionaries from './dictionaries.js';
import { createTranslator, direction } from '../../sdk/i18n/catalog.js';
const translator = createTranslator(dictionaries, document.documentElement.lang || 'ru');
export const text = translator.text;
export const getLanguage = translator.getLanguage;
export function bindInstallationLanguage(language = 'ru') {
  translator.setLanguage(language);
  document.documentElement.lang = language;
  document.documentElement.dir = direction(language);
}
