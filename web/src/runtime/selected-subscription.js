import { localState, afterUpdate } from '../../sdk/dom.js';

import { ApiError } from '../api/client.js';
import { useApp, useResource } from './context.js';
import { remember, stored } from './storage.js';
// Opaque demos have their own module instance and never persist account choices.
let previewSelection = null;
export function selectedSubscriptionId(accountId, preview) {
  const value = preview ? previewSelection : stored(`${accountId}.selected`, null);
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0 ? value : null;
}
export function useSelectedSubscription() {
  const { api, revision, session, preview } = useApp();
  const [id, setId] = localState(() => selectedSubscriptionId(session?.account_id, preview));
  const first = useResource('/subscriptions?limit=50&offset=0');
  const listed = first.data?.items.find((item) => item.id === id);
  const [detail, setDetail] = localState({ id: null });
  afterUpdate(() => {
    let active = true;
    setDetail({ id });
    if (id && first.data && !listed) {
      api.request('/subscriptions/' + id).then(
        (data) => {
          if (active) setDetail({ id, data });
        },
        (error) => {
          if (active) setDetail({ id, error });
        }
      );
    }
    return () => {
      active = false;
    };
  }, [api, revision, id, listed, first.data, session?.account_id]);
  const current = detail.id === id ? detail : undefined;
  const missing = current?.error instanceof ApiError && current.error.code === 'subscription_not_found';
  const selected =
    id == null || missing
      ? first.data?.items[0]
      : (listed ?? (current?.data?.id === id ? current.data : undefined));
  function select(value) {
    setId(value);
    if (preview) previewSelection = value;
    else remember(`${session?.account_id}.selected`, value);
  }
  afterUpdate(() => {
    if (first.data && (id == null || missing)) {
      const next = first.data.items[0]?.id ?? null;
      if (next !== id) select(next);
    }
  }, [first.data, id, missing]);
  return {
    selected,
    select,
    error: first.error ?? (!missing ? current?.error : undefined),
    loading: first.loading || Boolean(id && !selected && !missing && !current?.error),
    hasMultiple:
      (first.data?.items.length ?? 0) > 1 || Boolean(selected && first.data?.items.length && !listed),
    retry: () => {
      first.retry();
    },
  };
}
