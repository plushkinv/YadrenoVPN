import { createScope, contextValue, memoize, localState, afterUpdate, elementRef } from '../dom.js';

import { ApiError } from '../api/client.js';
import { parentRoute } from './navigation.js';
export const AppContext = createScope(null);
export const BackContext = createScope(null);
export function useApp() {
  const value = contextValue(AppContext);
  if (!value) throw new Error('Application context is missing');
  return value;
}
/** Stock and custom pages share return behavior. */
export function useBack() {
  const back = contextValue(BackContext);
  const { navigate, route, param } = useApp();
  return back ?? (() => navigate(parentRoute(route + (param ? '/' + param : ''))));
}
/** Discard late responses after navigation/account switch; never replay a mutation. */
export function useResource(path) {
  const { api, revision, session } = useApp();
  const resource = memoize(
    () => ({ api, path, account: session?.account_id }),
    [api, path, session?.account_id]
  );
  const [state, setState] = localState({ resource, loading: Boolean(path) });
  const [retry, setRetry] = localState(0);
  afterUpdate(() => {
    let active = true;
    setState((previous) => {
      const data = previous.resource === resource ? previous.data : undefined;
      return { resource, data, loading: Boolean(resource.path) && data === undefined };
    });
    if (resource.path)
      resource.api.request(resource.path).then(
        (data) => {
          if (active) setState({ resource, data, loading: false });
        },
        (error) => {
          if (!active) return;
          const temporary =
            error instanceof ApiError &&
            (['offline', 'network_unavailable'].includes(error.code) || error.status >= 500);
          setState((previous) => ({
            resource,
            error,
            loading: false,
            data: temporary && previous.resource === resource ? previous.data : undefined,
          }));
        }
      );
    return () => {
      active = false;
    };
  }, [resource, revision, retry]);
  // Hide the previous owner/path immediately, before the next effect starts.
  const current =
    state.resource === resource ? state : { loading: Boolean(path), data: undefined, error: undefined };
  return {
    data: current.data,
    error: current.error,
    loading: current.loading,
    retry: () => setRetry((value) => value + 1),
  };
}
export function useAction() {
  const [busy, setBusy] = localState(false);
  const [error, setError] = localState();
  const running = elementRef(false);
  const mounted = elementRef(true);
  afterUpdate(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  async function run(action) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(undefined);
    try {
      return await action();
    } catch (failure) {
      if (mounted.current) setError(failure);
      return undefined;
    } finally {
      running.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  return { busy, error, run, clear: () => setError(undefined) };
}
