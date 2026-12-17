/** Pure translator shared by the SDK; application and system own separate catalogs. */
import languages from './languages.js';
export const availableLanguages = languages;
export function direction(language) {
  return language === 'ar' || language === 'fa' ? 'rtl' : 'ltr';
}
export function createTranslator(modules, initial = 'ru') {
  const catalogs = Object.fromEntries(
    Object.entries(modules).map(([path, value]) => [
      path
        .split('/')
        .pop()
        .replace(/\.json$/, ''),
      value,
    ])
  );
  let language = Object.hasOwn(catalogs, initial) ? initial : 'ru';
  const listeners = new Set();
  const rules = new Map();
  return {
    getLanguage: () => language,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    setLanguage(value) {
      if (!Object.hasOwn(catalogs, value)) throw new Error(`Unsupported language: ${value}`);
      if (language === value) return;
      language = value;
      listeners.forEach((listener) => listener());
    },
    text(key, parameters = {}) {
      const message = catalogs[language]?.[key];
      if (message === undefined) throw new Error(`Missing translation: ${language}/${key}`);
      let template;
      if (typeof message === 'string') template = message;
      else {
        if (typeof parameters.count !== 'number') throw new Error(`Plural count required: ${key}`);
        if (!rules.has(language)) rules.set(language, new Intl.PluralRules(language));
        template = message[rules.get(language).select(parameters.count)] ?? message.other;
      }
      return template.replace(/\{([A-Za-z][A-Za-z0-9_]*)\}/g, (marker, name) => {
        if (!Object.hasOwn(parameters, name)) return marker;
        const value = String(parameters[name]);
        // Isolate inserted names/numbers from surrounding RTL prose without HTML injection.
        return direction(language) === 'rtl' ? `\u2068${value}\u2069` : value;
      });
    },
  };
}
