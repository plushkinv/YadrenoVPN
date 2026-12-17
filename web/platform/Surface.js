import { elementRef, localState, afterPaint, afterUpdate, el } from '../sdk/dom.js';
import { text as _tr } from './i18n/runtime.js';

import { AppContext, useApp } from '../sdk/runtime/context.js';
import { RuntimeStore } from './runtime/contract.js';
import { dispatch } from './runtime/dispatch.js';
import { serveRuntime } from './runtime/channel.js';
import { loadApplication } from './loader.js';
import { customization } from '../sdk/config.js';
import { Failure } from './components/Forms.js';
import { AdminPreview } from './preview/AdminPreview.js';
export function Surface({ configuration, onSettingsSaved }) {
  const value = useApp();
  const current = elementRef(value);
  current.current = value;
  const [failure, setFailure] = localState(),
    [attempt, retry] = localState(0);
  const element = elementRef(null),
    frame = elementRef(null);
  const state = {
    session: value.session && {
      account_id: value.session.account_id,
      telegram_id: value.session.telegram_id,
      source: value.session.source,
      expires_at: value.session.expires_at,
    },
    bootstrap: value.bootstrap,
    settings: value.settings,
    route: value.route,
    param: value.param,
    revision: value.revision,
    preset: value.preset,
    theme: value.theme,
    preview: false,
    section: value.section,
    launch: value.launch,
    status: value.status,
    storage: value.storage.get('__snapshot__', {}),
    environment: { kind: value.environment.kind, initialTheme: value.environment.initialTheme },
    insets: Object.fromEntries(
      Array.from(document.documentElement.style)
        .filter((key) => key.startsWith('--tg-'))
        .map((key) => [key, document.documentElement.style.getPropertyValue(key)])
    ),
  };
  const runtime = elementRef(null);
  if (!runtime.current)
    runtime.current = new RuntimeStore(
      state,
      (method, args) =>
        method === 'reload'
          ? Promise.resolve(retry((count) => count + 1))
          : dispatch(current.current, method, args),
      value.environment.native
    );
  afterPaint(() => {
    runtime.current.update(state);
  });
  const isolated = Boolean(configuration);
  afterUpdate(() => {
    if (!isolated || !failure) return;
    // Recover the failed application frame without recreating the editor.
    const online = () => retry((count) => count + 1);
    window.addEventListener('online', online);
    return () => window.removeEventListener('online', online);
  }, [isolated, failure]);
  afterUpdate(() => {
    let active = true,
      cleanup;
    const controller = new AbortController();
    setFailure(undefined);
    if (!isolated) {
      void loadApplication(element.current, customization, runtime.current, controller.signal).then(
        (stop) => {
          if (active) cleanup = stop;
          else stop();
        },
        (error) => {
          if (active) setFailure(error);
        }
      );
      return () => {
        active = false;
        controller.abort();
        cleanup?.();
      };
    }
    const timeout = setTimeout(() => setFailure(new Error('Application frame unavailable')), 20000);
    const receive = (event) => {
      if (
        event.source !== frame.current?.contentWindow ||
        event.origin !== 'null' ||
        event.data?.type !== 'yadreno.application.ready'
      )
        return;
      clearTimeout(timeout);
      cleanup?.();
      const channel = new MessageChannel();
      cleanup = serveRuntime(channel.port1, runtime.current, () =>
        setFailure(new Error('Application failed'))
      );
      frame.current.contentWindow.postMessage(
        { type: 'yadreno.application.connect', state: runtime.current.getSnapshot() },
        '*',
        [channel.port2]
      );
    };
    window.addEventListener('message', receive);
    return () => {
      active = false;
      clearTimeout(timeout);
      cleanup?.();
      window.removeEventListener('message', receive);
    };
  }, [isolated, attempt]);
  return el(
    'div',
    {
      className: isolated ? 'system-frame-shell system-ui' : undefined,
      'data-preset': value.preset,
      'data-theme': value.theme,
    },
    el(
      'div',
      { className: 'system-application' },
      el(
        'div',
        { className: 'system-ui' },
        el(Failure, { error: failure, retry: () => retry((count) => count + 1) })
      ),
      isolated
        ? el('iframe', {
            key: attempt,
            ref: frame,
            src: customization.frame_url,
            sandbox: 'allow-scripts allow-forms',
            title: _tr('Surface.1'),
            referrerPolicy: 'no-referrer',
          })
        : el('div', { ref: element })
    ),
    configuration &&
      el(
        AppContext.Provider,
        { value: value },
        el(
          'div',
          { className: 'admin-review-slot' },
          el(AdminPreview, { configuration: configuration, onSettingsSaved: onSettingsSaved })
        )
      )
  );
}
