import { localState, memoize, stableCallback, afterUpdate, el } from '../sdk/dom.js';

import { ApiError } from '../sdk/api/client.js';
import { HttpApi } from './api/http.js';
import { Failure, Loading } from './components/Forms.js';
import { AppContext, BackContext } from '../sdk/runtime/context.js';
import { useNavigation } from '../sdk/runtime/navigation.js';
import { AccountApi } from './runtime/cache.js';
import { customization } from '../sdk/config.js';
import { Surface } from './Surface.js';
import {
  announceSessionChange,
  configureStorage,
  forgetAccounts,
  logoutPending,
  observeSessionChange,
  remember,
  stored,
  syncGeneration,
} from './runtime/storage.js';
import { observeUiVersion, registerShell, updateShell } from './runtime/versions.js';
import { loginWithTelegram } from './runtime/telegram-login.js';
import { bindInstallationLanguage } from './i18n/runtime.js';
export function Runtime({ environment }) {
  const preview = false;
  const [configuration, setConfiguration] = localState();
  const [storageRevision, setStorageRevision] = localState(0);
  const [, environmentChanged] = localState(0);
  const launch = memoize(
    () =>
      Object.fromEntries(
        [...new URLSearchParams(location.search)].filter(
          ([key]) => !/^(tgWebApp|init_?data$|csrf$|token$)/i.test(key)
        )
      ),
    []
  );
  memoize(() => {
    configureStorage(customization.instance_id);
    syncGeneration();
  }, []);
  const api = memoize(() => new AccountApi(new HttpApi()), []);
  const { route, navigate, back, reset, section } = useNavigation(preview);
  const [session, setSession] = localState(null);
  const [bootstrap, setBootstrap] = localState();
  const [settings, setSettings] = localState();
  bindInstallationLanguage(settings?.language ?? customization.language ?? 'ru');
  const [error, setError] = localState();
  const [loading, setLoading] = localState(true);
  const [loggingOut, setLoggingOut] = localState(false);
  const [revision, setRevision] = localState(0);
  const [preset, setPreset] = localState('clear');
  const [theme, setTheme] = localState('light');
  const [offline, setOffline] = localState(!navigator.onLine);
  const [cachedAt, setCachedAt] = localState();
  const [attempt, setAttempt] = localState(0);
  const [newUi, setNewUi] = localState(false);
  const [updating, setUpdating] = localState(false);
  const refresh = stableCallback(() => setRevision((value) => value + 1), []);
  const [path, ...parts] = route.split('/');
  const param = parts.join('/');
  const bindSession = stableCallback(
    (value) => {
      const previous = stored('owner', null);
      if (previous !== value?.account_id) {
        forgetAccounts();
        syncGeneration();
        reset();
      }
      api.setAccount(value?.account_id ?? null);
      setSession(value);
      if (value) {
        remember('owner', value.account_id);
        remember('offline-session', {
          account_id: value.account_id,
          expires_at: value.expires_at,
          telegram_id: null,
          source: 'offline',
        });
      }
    },
    [api, reset]
  );
  afterUpdate(() => {
    let active = true;
    // Revalidate without discarding an initialized account's forms or editor.
    // Identity/authority results below still replace or revoke the surface.
    const retainApplication = Boolean(
      bootstrap && settings && session && session.expires_at * 1000 > Date.now() && !logoutPending()
    );
    setLoading(!retainApplication);
    setError(undefined);
    (async () => {
      let identity = null;
      let launch;
      const localLogout = !preview && logoutPending();
      if (localLogout && navigator.onLine) {
        try {
          await api.request('/auth/logout', 'POST');
          logoutPending(false);
        } catch (failure) {
          if (failure instanceof ApiError && failure.status === 401) logoutPending(false);
          else throw failure;
        }
      }
      const initial = await api.request('/bootstrap');
      const presentation = await api.request('/ui/settings');
      if (!localLogout) {
        // A valid Mini App session survives a long payment return even after
        // the original launch initData expires. Site sessions never authorize admin preview.
        try {
          identity = await api.request('/auth/session');
        } catch (failure) {
          if (!(failure instanceof ApiError && failure.status === 401)) throw failure;
        }
        if (environment.initData) {
          const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(environment.initData));
          const digest = Array.from(new Uint8Array(hash), (value) =>
            value.toString(16).padStart(2, '0')
          ).join('');
          const previous = stored('miniapp-launch', null);
          if (
            identity?.source !== 'mini_app' ||
            previous?.digest !== digest ||
            previous?.account_id !== identity.account_id
          )
            identity = await api.request('/auth/telegram', 'POST', { init_data: environment.initData });
          launch = { digest, account_id: identity.account_id };
        }
      }
      if (!active) return;
      let configuration;
      if (environment.kind === 'telegram' && identity?.source === 'mini_app') {
        try {
          configuration = await api.request('/admin/ui/preview');
        } catch (failure) {
          if (!(failure instanceof ApiError && failure.status === 403)) throw failure;
        }
      }
      if (!active) return;
      setConfiguration(configuration);
      bindSession(identity);
      setBootstrap(initial);
      setSettings(presentation);
      if (retainApplication && identity?.account_id === session?.account_id) refresh();
      remember('offline-admin', configuration ? { account: identity.account_id, configuration } : null);
      if (launch) remember('miniapp-launch', launch);
      const appearance = stored(`${identity?.account_id}.appearance`, null);
      setPreset(presentation.preset);
      setTheme(appearance?.theme ?? environment.initialTheme ?? presentation.theme);
      remember('bootstrap', initial);
      remember('ui-settings', presentation);
      if (identity) {
        const personal = await api.request('/bootstrap');
        if (active) {
          setBootstrap(personal);
          remember('bootstrap', personal);
        }
      }
    })()
      .catch((failure) => {
        if (!active) return;
        if (
          !navigator.onLine ||
          (failure instanceof ApiError && (failure.code === 'network_unavailable' || failure.status >= 500))
        ) {
          const savedBootstrap = stored('bootstrap', null),
            savedSettings = stored('ui-settings', null);
          const identity = stored('offline-session', null);
          if (
            savedBootstrap &&
            savedSettings &&
            identity &&
            identity.expires_at * 1000 > Date.now() &&
            !logoutPending()
          ) {
            const admin = stored('offline-admin', null);
            setConfiguration(admin?.account === identity.account_id ? admin.configuration : undefined);
            bindSession(identity);
            setBootstrap(savedBootstrap);
            setSettings(savedSettings);
            setPreset(savedSettings.preset);
            setTheme(savedSettings.theme);
            return;
          }
        }
        setError(failure);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [api, environment, attempt, bindSession, refresh]);
  afterUpdate(() => {
    const network = () => {
      setOffline(!navigator.onLine);
      if (navigator.onLine) {
        setCachedAt(undefined);
        setAttempt((value) => value + 1);
      }
    };
    const expired = () => {
      forgetAccounts();
      api.setAccount(null);
      setSession(null);
      setConfiguration(undefined);
      setCachedAt(undefined);
    };
    const accountChanged = () => {
      expired();
      if (navigator.onLine) setAttempt((value) => value + 1);
    };
    const cached = (event) => setCachedAt(event.detail);
    const recovered = () => {
      if (navigator.onLine) {
        setOffline(false);
        setCachedAt(undefined);
      }
    };
    window.addEventListener('online', network);
    window.addEventListener('offline', network);
    window.addEventListener('account-expired', expired);
    window.addEventListener('account-cache-used', cached);
    window.addEventListener('account-request-succeeded', recovered);
    window.addEventListener('account-changed', accountChanged);
    const stop = preview ? () => {} : observeSessionChange(accountChanged);
    return () => {
      stop();
      window.removeEventListener('account-changed', accountChanged);
      window.removeEventListener('online', network);
      window.removeEventListener('offline', network);
      window.removeEventListener('account-expired', expired);
      window.removeEventListener('account-cache-used', cached);
      window.removeEventListener('account-request-succeeded', recovered);
    };
  }, [api, refresh]);
  afterUpdate(() => environment.back(path !== 'home' && path !== 'login', back), [environment, path, back]);
  afterUpdate(
    () =>
      environment.observe?.((nextTheme) => {
        environmentChanged((value) => value + 1);
        if (nextTheme && !stored(`${session?.account_id}.appearance`, null)) setTheme(nextTheme);
      }),
    [environment, session?.account_id]
  );
  afterUpdate(() => {
    document.documentElement.style.colorScheme = theme;
  }, [theme]);
  afterUpdate(() => {
    if (preview) return;
    void registerShell();
    return observeUiVersion(() => setNewUi(true));
  }, [preview]);
  afterUpdate(() => {
    if (!session || !settings || preview) return;
    let active = true,
      pending = false;
    const update = async () => {
      if (!navigator.onLine || document.visibilityState !== 'visible' || pending) return;
      pending = true;
      refresh();
      try {
        const value = await api.request('/ui/settings');
        if (active) {
          setSettings(value);
          setPreset(value.preset);
          remember('ui-settings', value);
        }
      } catch {
        /* Keep the last confirmed presentation during a network failure. */
      } finally {
        pending = false;
      }
    };
    const timer = setInterval(update, settings.sync_interval_seconds * 1000);
    document.addEventListener('visibilitychange', update);
    return () => {
      active = false;
      clearInterval(timer);
      document.removeEventListener('visibilitychange', update);
    };
  }, [api, session?.account_id, settings?.sync_interval_seconds, preview, refresh]);
  const applicationStorage = memoize(() => {
    const key = `${session?.account_id ?? 'anonymous'}.application`;
    const values = stored(key, {});
    return {
      get: (name, fallback) =>
        name === '__snapshot__' ? values : Object.hasOwn(values, name) ? values[name] : fallback,
      set: (name, value) => {
        if (
          !name ||
          name === '__snapshot__' ||
          name.length > 256 ||
          ['__proto__', 'constructor', 'prototype'].includes(name)
        )
          throw new ApiError('invalid_request');
        values[name] = value;
        remember(key, values);
      },
    };
  }, [session?.account_id, storageRevision]);
  if (loading || loggingOut)
    return el(
      'div',
      { className: 'system-ui', 'data-preset': preset, 'data-theme': theme },
      el(Loading, null)
    );
  if (error || !bootstrap || !settings)
    return el(
      'div',
      { className: 'system-ui', 'data-preset': preset, 'data-theme': theme },
      el(Failure, { error: error, retry: () => setAttempt((value) => value + 1) })
    );
  const value = {
    api,
    environment,
    session,
    bootstrap,
    settings,
    route: path,
    param,
    revision,
    refresh,
    loginWithTelegram: async () => {
      const identity = await loginWithTelegram(api);
      if (identity) value.authenticated(identity);
    },
    navigate,
    preset,
    theme,
    preview,
    section,
    back,
    launch,
    storage: applicationStorage,
    status: { offline, cachedAt, newUi, updating },
    update: async () => {
      setUpdating(true);
      try {
        await updateShell();
      } finally {
        setUpdating(false);
      }
    },
    reload: () => setAttempt((value) => value + 1),
    setTheme: (nextTheme) => {
      setTheme(nextTheme);
      remember(`${session?.account_id}.appearance`, { theme: nextTheme });
    },
    authenticated: (identity) => {
      logoutPending(false);
      bindSession(identity);
      remember('ui-settings', settings);
      if (!preview) announceSessionChange();
      setStorageRevision((value) => value + 1);
      refresh();
      reset('home');
      api.request('/bootstrap').then((result) => {
        setBootstrap(result);
        remember('bootstrap', result);
      }, setError);
    },
    logout: async () => {
      setLoggingOut(true);
      if (!preview) logoutPending(true);
      try {
        await api.request('/auth/logout', 'POST');
        logoutPending(false);
      } finally {
        forgetAccounts();
        bindSession(null);
        setConfiguration(undefined);
        setStorageRevision((value) => value + 1);
        if (!preview) announceSessionChange();
        setCachedAt(undefined);
        reset('login');
        setLoggingOut(false);
      }
    },
  };
  return el(
    BackContext.Provider,
    { value: back },
    el(
      AppContext.Provider,
      { value: value },
      el(Surface, {
        key: session?.account_id ?? 'anonymous',
        configuration: configuration,
        onSettingsSaved: (value) => {
          setSettings(value);
          setPreset(value.preset);
          remember('ui-settings', value);
        },
      })
    )
  );
}
