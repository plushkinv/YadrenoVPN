import { el } from '../sdk/dom.js';
import { text as _tr, bindInstallationLanguage, useLanguage, direction } from './i18n/runtime.js';
import { useApp, AppContext, useAction } from './runtime/context.js';
import { Shell } from './components/Shell.js';
import { Button } from './components/Ui.js';
import { registeredPages, customization } from './runtime/registry.js';
import { appText as t } from './i18n/app.js';
import { NativeConnection } from './components/NativeConnection.js';
import { Failure } from './components/Forms.js';
export function App() {
  const value = useApp();
  const { session, settings, bootstrap, environment, preset, theme, route, param, navigate, status } = value;
  bindInstallationLanguage(settings.language ?? 'ru');
  const language = useLanguage();
  const action = useAction();
  const definition = registeredPages.find((page) => page.id === route);
  const selected =
    definition && (definition.public || session)
      ? definition
      : registeredPages.find((page) => page.id === 'login');
  const Component = selected.component;
  return el(
    AppContext.Provider,
    { value: { ...value, route: selected.id } },
    el(
      'div',
      { lang: language, dir: direction(language), className: 'application-language' },
      el(
        Shell,
        {
          route: selected.id,
          activeRoute: value.section,
          navigate: navigate,
          preset: preset,
          theme: theme,
          title: settings.title,
          logo: settings.logo?.startsWith('/ui/assets/')
            ? customization.asset_base + settings.logo.slice(4)
            : settings.logo,
          accountLabel: session ? `${t.account} ${session.account_id}` : t.login,
          account: () => navigate('account'),
          help: () => navigate('help'),
          toggleTheme: () => value.setTheme(theme === 'light' ? 'dark' : 'light'),
        },
        (status.offline || status.cachedAt) &&
          el(
            'p',
            { className: 'notice', role: 'status' },
            t.offline,
            status.cachedAt && ` ${t.updated}: ${new Date(status.cachedAt).toLocaleString(language)}`
          ),
        status.newUi &&
          el(
            'p',
            { className: 'notice', role: 'status' },
            _tr('App.1'),
            el(
              Button,
              { tone: 'quiet', disabled: status.updating, onClick: () => void action.run(value.update) },
              _tr('App.2')
            )
          ),
        el(Failure, { error: action.error }),
        environment.native &&
          !['home', 'connect'].includes(selected.id) &&
          el(NativeConnection, { bridge: environment.native }),
        !definition
          ? el('h1', null, t.notFound)
          : definition.feature && !bootstrap.features[definition.feature]
            ? el('p', null, t.empty)
            : definition.module_id &&
                !bootstrap.modules?.some(
                  (module) =>
                    module.module_id === definition.module_id &&
                    module.state === 'available' &&
                    module.api_version === 1
                )
              ? el('p', { role: 'alert' }, _tr('App.3'))
              : el(Component, { app: value, key: `${selected.id}/${param}/${session?.account_id}` }),
        !session &&
          !['login', 'register', 'reset'].includes(selected.id) &&
          el(Button, { onClick: () => navigate('login') }, t.login)
      )
    )
  );
}
