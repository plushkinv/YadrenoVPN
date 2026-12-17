import { elementRef, localState, el, Group } from '../../sdk/dom.js';

import { mutationKey } from '../api/client.js';
import { appText as t } from '../i18n/app.js';
import { useAction, useApp, useResource } from '../runtime/context.js';
import { Empty, Failure, Resource } from './Forms.js';
import { Button } from './Ui.js';
/** Optional continuation of a configured key; eligibility belongs to core. */
export function SubscriptionHosts({ keyId, onClose, showEmpty = false }) {
  const { api } = useApp();
  const state = useResource(`/subscriptions/${encodeURIComponent(keyId)}/host-candidates`);
  const action = useAction();
  const keys = elementRef({});
  const [dismissed, setDismissed] = localState(false);
  function close() {
    setDismissed(true);
    onClose?.();
  }
  if (dismissed || (!showEmpty && state.data?.hosts.length === 0)) return null;
  return el(Resource, { state: state }, (data) =>
    el(
      'section',
      { className: 'panel form-panel', 'data-ui': 'subscription.hosts' },
      data.hosts.length
        ? el(Group, null, el('h2', null, t.hosts), el('p', null, t.hostsCaption))
        : el(Empty, null),
      data.hosts.map((host) =>
        el(
          'div',
          { className: 'list-row', key: host.id },
          el('span', null, host.custom_name || host.tariff_name || `${t.subscription} ${host.id}`),
          el(
            Button,
            {
              disabled: action.busy,
              onClick: () =>
                action.run(async () => {
                  await api.request(
                    `/subscriptions/${encodeURIComponent(keyId)}/host`,
                    'POST',
                    { host_id: host.id },
                    (keys.current[host.id] ??= mutationKey())
                  );
                  close();
                }),
            },
            t.bind
          )
        )
      ),
      el(Button, { tone: 'quiet', disabled: action.busy, onClick: close }, t.skip),
      el(Failure, { error: action.error })
    )
  );
}
