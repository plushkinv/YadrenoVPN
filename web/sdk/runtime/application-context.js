import { ApiError } from '../api/client.js';
const applicationBindings = new WeakMap();
/** The SDK exposes the same operations regardless of the rendering surface. */
export function applicationContext(runtime, state) {
  const call = async (method, args) => {
    try {
      return await runtime.call(method, args);
    } catch (error) {
      if (error && typeof error === 'object' && 'code' in error) {
        const value = error;
        throw new ApiError(value.code, value.retryable, value.status, value.details, value.operationId);
      }
      throw error;
    }
  };
  const fire = (method, args = []) => {
    void call(method, args).catch(() => {});
  };
  // Presentation snapshots must not restart resources or polling effects.
  let bindings = applicationBindings.get(runtime);
  if (!bindings) {
    bindings = {
      refresh: () => fire('refresh'),
      api: {
        request: (path, method = 'GET', body, key) => {
          if (body instanceof FormData) {
            const file = body.get('file');
            if (method !== 'POST' || !(file instanceof File) || [...body.keys()].length !== 1)
              return Promise.reject(new ApiError('invalid_request'));
            return call('upload', [path, file, file.name]);
          }
          return call('api', [path, method, body, key]);
        },
        download: (path) => call('download', [path]),
      },
    };
    applicationBindings.set(runtime, bindings);
  }
  return {
    ...state,
    ...bindings,
    environment: {
      ...state.environment,
      native: runtime.native,
      copy: (value) => call('copy', [value]),
      share: (url) => call('share', [url]),
      openLink: (url) => fire('openLink', [url]),
      importSubscription: (client, url, importUrl) => call('importSubscription', [client, url, importUrl]),
      payment: (url, presentation) => call('payment', [url, presentation]),
      back: () => () => {},
    },
    storage: {
      get: (key, fallback) => (Object.hasOwn(state.storage, key) ? state.storage[key] : fallback),
      set: (key, value) => {
        state.storage[key] = value;
        fire('storage.set', [key, value]);
      },
    },
    navigate: (route) => fire('navigate', [route]),
    back: () => fire('back'),
    authenticated: (session) => fire('authenticated', [session]),
    logout: () => call('logout', []),
    loginWithTelegram: () => call('loginWithTelegram', []),
    setTheme: (theme) => fire('setTheme', [theme]),
    update: () => call('update', []),
    reload: () => fire('reload'),
  };
}
export function transportError(error) {
  return error instanceof ApiError
    ? {
        code: error.code,
        retryable: error.retryable,
        status: error.status,
        details: error.details,
        operationId: error.operationId,
      }
    : { code: 'request_failed', retryable: false, status: 0 };
}
