import { localState, memoize, afterUpdate, el, Group, elementRef } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';
import { ArrowUpRight, History, Pencil, RefreshCw, Settings2, Trash2 } from '../../sdk/icons.js';

import { mutationKey } from '../api/client.js';
import { Badge, Button, Dialog, PageHeading, RowButton } from '../components/Ui.js';
import { Empty, Failure, Field, Form, Resource } from '../components/Forms.js';
import { Home } from './Home.js';
import { Subscriptions } from './Subscriptions.js';
import { Connect } from './Connect.js';
import { appText as t, errorText, setupCaption } from '../i18n/app.js';
import { ru } from '../i18n/ru.js';
import { useAction, useApp, useBack, useResource } from '../runtime/context.js';
import { clients } from '../runtime/environment.js';
import { date, subscriptionView } from '../runtime/format.js';
import { remember, stored } from '../runtime/storage.js';
import { NativeConnection } from '../components/NativeConnection.js';
import { SubscriptionHosts } from '../components/SubscriptionHosts.js';
import { ClientPicker } from '../components/ClientPicker.js';
import { SubscriptionPicker } from '../components/SubscriptionPicker.js';
import { SubscriptionMetrics } from '../components/SubscriptionMetrics.js';
import { selectedSubscriptionId, useSelectedSubscription } from '../runtime/selected-subscription.js';
// The opaque preview cannot use browser storage. Keep only its client choice
// for this frame's lifetime, including navigation and presentation changes.
let previewClientId = clients[0].id;
function useClientChoice() {
  const { session, preview } = useApp();
  const key = `${session?.account_id}.client`;
  const [id, setId] = localState(() => (preview ? previewClientId : stored(key, clients[0].id)));
  return {
    client: clients.find((value) => value.id === id) ?? clients[0],
    select: (value) => {
      setId(value);
      if (preview) previewClientId = value;
      else remember(key, value);
    },
  };
}
function useClientImport(client, id) {
  const { api, environment, session, revision } = useApp();
  const action = useAction();
  const [notice, setNotice] = localState();
  const [retry, setRetry] = localState(0);
  const binding = memoize(() => ({ api, id }), [api, id, session?.account_id, revision, retry]);
  const [result, setResult] = localState();
  // Prepare owned access before the click, without persisting the secret. A new
  // subscription/account/refresh invalidates it immediately, even before effects.
  afterUpdate(() => {
    let active = true;
    if (binding.id !== null)
      binding.api.request('/subscriptions/' + encodeURIComponent(binding.id) + '/access').then(
        (data) => {
          if (active) setResult({ binding, data });
        },
        (error) => {
          if (active) setResult({ binding, error });
        }
      );
    return () => {
      active = false;
    };
  }, [binding]);
  const current = result?.binding === binding ? result : undefined;
  const access = {
    data: current?.data,
    error: current?.error,
    loading: id !== null && !current,
    retry: () => setRetry((value) => value + 1),
  };
  return {
    ...action,
    access,
    notice,
    add: () =>
      action.run(async () => {
        setNotice(undefined);
        if (!access.data) return;
        // The HTTPS handoff must open in the click's call stack, without a new read.
        if (client.scheme)
          await environment.importSubscription(client.id, access.data.url, access.data.client_import_url);
        else setNotice((await environment.copy(access.data.url)) ? ru.copied : ru.copyFailed);
      }),
  };
}
export function HomeAccount() {
  const { environment } = useApp();
  return el(Group, null, el(NativeConnection, { bridge: environment.native }), el(HomeAccountContent, null));
}
function HomeAccountContent() {
  const { navigate, bootstrap, environment } = useApp();
  const state = useSelectedSubscription();
  const { selected } = state;
  const { client, select } = useClientChoice();
  const canConnect = selected?.access_status === 'ready' && selected.state !== 'disabled';
  const clientImport = useClientImport(client, canConnect && !environment.native ? selected.id : null);
  const [choose, setChoose] = localState(false),
    [chooseSubscription, setChooseSubscription] = localState(false);
  const empty = {
    id: '',
    name: '',
    plan: '',
    state: 'active',
    expires: t.unknown,
    remaining: t.unknown,
    traffic: null,
    trafficPercent: null,
    devices: null,
  };
  if (environment.native && selected)
    return el(
      Group,
      null,
      el(PageHeading, { title: t.subscriptions }),
      el(
        'section',
        { className: 'panel form-panel' },
        el('h2', null, selected.name || selected.tariff_name),
        el('p', null, subscriptionView(selected).expires),
        el(Button, { onClick: () => navigate('connect/' + selected.id) }, _tr('NativeConnection.14')),
        el(Button, { tone: 'secondary', onClick: () => navigate('subscriptions') }, t.subscriptions)
      )
    );
  if (state.error) return el(Failure, { error: state.error, retry: state.retry });
  return el(
    Group,
    null,
    el(Home, {
      state: state.loading ? 'loading' : selected ? subscriptionView(selected).state : 'new',
      subscription: selected ? subscriptionView(selected) : empty,
      hasMultiple: state.hasMultiple,
      client: client,
      onSubscriptions: () => navigate('subscriptions'),
      onSelectSubscription: () => setChooseSubscription(true),
      onDetails: () => navigate('subscription/' + selected?.id),
      onDevices: selected?.devices_available ? () => navigate('devices/' + selected.id) : undefined,
      canConnect: canConnect,
      onConnect: () => void clientImport.add(),
      onGuide: () => navigate('connect/' + selected?.id),
      onClient: () => setChoose(true),
      onRenew: () => navigate('renewal/' + selected?.id),
      onBuy: () => navigate('purchase'),
      onTrial: () => navigate('trials'),
      onRetry: state.retry,
      trialAvailable: bootstrap.features.trial,
      renewAvailable: selected?.actions['key.renew.start']?.allowed ?? false,
      connecting: clientImport.busy || (canConnect && !clientImport.access.data),
      connectLabel: client.scheme ? undefined : ru.copyForClient(client.name),
    }),
    el(Failure, { error: clientImport.access.error, retry: clientImport.access.retry }),
    el(Failure, { error: clientImport.error }),
    clientImport.notice && el('p', { role: 'status', className: 'notice' }, clientImport.notice),
    choose &&
      el(ClientPicker, {
        selected: client.id,
        onSelect: (id) => {
          select(id);
          if (selected) navigate('connect/' + selected.id);
        },
        onClose: () => setChoose(false),
      }),
    chooseSubscription &&
      el(SubscriptionPicker, {
        selected: selected?.id,
        onSelect: state.select,
        onClose: () => setChooseSubscription(false),
      })
  );
}
export function SubscriptionList() {
  const { navigate, session, preview } = useApp();
  const [offset, setOffset] = localState(0);
  const state = useResource('/subscriptions?limit=50&offset=' + offset);
  return el(Resource, { state: state }, (data) =>
    el(
      Group,
      null,
      el(Subscriptions, {
        items: data.items.map(subscriptionView),
        selected: String(
          selectedSubscriptionId(session?.account_id, preview) ??
            (offset === 0 ? data.items[0]?.id : undefined) ??
            ''
        ),
        onSelect: (id) => navigate('subscription/' + id),
        onBuy: () => navigate('purchase'),
      }),
      el(
        'div',
        { className: 'button-row separated' },
        offset > 0 && el(Button, { tone: 'secondary', onClick: () => setOffset(offset - 50) }, t.back),
        data.items.length === 50 &&
          el(Button, { tone: 'secondary', onClick: () => setOffset(offset + 50) }, t.continue)
      )
    )
  );
}
export function SubscriptionDetails() {
  const back = useBack();
  const { api, param, navigate, refresh } = useApp();
  const state = useResource('/subscriptions/' + encodeURIComponent(param));
  const action = useAction();
  const [edit, setEdit] = localState(null);
  const [name, setName] = localState('');
  const [server, setServer] = localState();
  const [key, setKey] = localState(mutationKey);
  const setupAction = ['manual_required', 'awaiting_server'].includes(state.data?.setup_status)
    && state.data.actions['key.configure.start']?.allowed;
  const management = setupAction ? ['rename', 'replace'] : ['rename', 'configure', 'replace'];
  function start(next) {
    setEdit(next);
    setKey(mutationKey());
    setName(state.data?.name ?? '');
    setServer(state.data?.servers[0]?.id);
    action.clear();
  }
  async function mutate() {
    await action.run(async () => {
      const payload =
        edit === 'rename'
          ? { name }
          : edit === 'configure' || edit === 'replace'
            ? { server_id: server }
            : {};
      let result;
      try {
        result = await api.request(
          `/subscriptions/${encodeURIComponent(param)}/${edit}`,
          'POST',
          payload,
          key
        );
      } catch (error) {
        if (edit === 'configure' && error.code === 'key_operation_pending') {
          setEdit(null);
          state.retry();
          return;
        }
        if (edit === 'configure' && ['key_configuration_failed', 'server_unavailable'].includes(error.code)) {
          setKey(mutationKey());
          state.retry();
        }
        throw error;
      }
      setEdit(null);
      refresh();
      navigate(edit === 'delete' ? 'subscriptions' : 'operation/' + encodeURIComponent(result.operation_id));
    });
  }
  return el(
    Group,
    null,
    el(PageHeading, {
      title: state.data?.name || t.subscription,
      caption: state.data?.tariff_name ?? undefined,
      back: back,
    }),
    el(Resource, { state: state }, (item) =>
      el(
        'div',
        { className: 'detail-layout' },
        el(
          'div',
          { className: 'stack' },
          el(
            'section',
            { className: 'panel detail-hero' },
            el(
              Badge,
              {
                tone: ['active', 'trial', 'expiring'].includes(subscriptionView(item).state)
                  ? 'success'
                  : 'warning',
              },
              ru.status[subscriptionView(item).state]
            ),
            item.access_status === 'ready' &&
              el(
                Button,
                { className: 'wide', onClick: () => navigate('connect/' + item.id) },
                t.connect,
                el(ArrowUpRight, { size: 20, 'aria-hidden': 'true' })
              ),
            setupCaption(item.setup_status) &&
              el('p', { role: 'status', 'data-ui': 'subscription.setup' }, setupCaption(item.setup_status)),
            setupAction &&
              el(Button, { className: 'wide', onClick: () => start('configure') }, t.configure),
            item.setup_status &&
              el(Button, { tone: 'secondary', onClick: state.retry }, t.refresh),
            item.actions['key.renew.start']?.allowed &&
              el(
                Button,
                { className: 'wide', tone: 'secondary', onClick: () => navigate('renewal/' + item.id) },
                ru.renew
              )
          ),
          el(SubscriptionMetrics, {
            subscription: subscriptionView(item),
            onDevices: item.devices_available ? () => navigate('devices/' + item.id) : undefined,
          }),
          el(
            'section',
            { className: 'panel padded' },
            el(
              'dl',
              { className: 'detail-list' },
              el('div', null, el('dt', null, t.server), el('dd', null, item.server_name || t.unknown)),
              el('div', null, el('dt', null, ru.tariff), el('dd', null, item.tariff_name || t.unknown)),
              el('div', null, el('dt', null, ru.expires), el('dd', null, date(item.expires_at)))
            )
          )
        ),
        el(
          'div',
          { className: 'stack' },
          management.some(
            (verb) => item.actions['key.' + verb + '.start']?.allowed
          ) &&
            el(
              'section',
              { className: 'panel row-group' },
              management
                .filter((verb) => item.actions['key.' + verb + '.start']?.allowed)
                .map((verb) => {
                  const Icon = { rename: Pencil, configure: Settings2, replace: RefreshCw }[verb];
                  return el(RowButton, {
                    key: verb,
                    icon: el(Icon, { size: 21, 'aria-hidden': 'true' }),
                    title: t[verb],
                    onClick: () => start(verb),
                  });
                })
            ),
          el(
            'section',
            { className: 'panel row-group' },
            el(RowButton, {
              icon: el(History, { size: 21, 'aria-hidden': 'true' }),
              title: t.history,
              onClick: () => navigate('history/' + item.id),
            }),
            item.actions['key.delete']?.allowed &&
              el(RowButton, {
                danger: true,
                icon: el(Trash2, { size: 21, 'aria-hidden': 'true' }),
                title: t.delete,
                onClick: () => start('delete'),
              })
          ),
          item.pending_operations.length > 0 &&
            el(
              'section',
              { className: 'panel row-group' },
              item.pending_operations.map((operation) =>
                el(RowButton, {
                  icon: el(RefreshCw, { size: 21, 'aria-hidden': 'true' }),
                  key: operation.id,
                  title: t.checkOperation,
                  onClick: () => navigate('operation/' + encodeURIComponent(operation.id)),
                })
              )
            )
        )
      )
    ),
    edit &&
      el(
        Dialog,
        {
          title: edit === 'delete' ? t.confirmDelete : edit === 'replace' ? t.confirmReplace : t[edit],
          onClose: () => setEdit(null),
        },
        el(
          Form,
          { onSubmit: mutate, busy: action.busy, submit: t[edit],
            submitDisabled: edit === 'configure' && !server },
          edit === 'rename' &&
            el(
              Field,
              { label: t.name },
              el('input', {
                required: true,
                maxLength: 30,
                value: name,
                onInput: (e) => setName(e.target.value),
              })
            ),
          edit === 'configure' && !state.data?.servers.length &&
            el('p', { role: 'status' }, errorText({ code: 'panel_unavailable' })),
          (edit === 'replace' || (edit === 'configure' && state.data?.servers.length > 0)) &&
            el(
              Field,
              { label: t.server },
              el(
                'select',
                { required: true, value: server ?? '', onInput: (e) => setServer(Number(e.target.value)) },
                state.data?.servers.map((value) =>
                  el('option', { key: value.id, value: value.id }, value.name)
                )
              )
            )
        ),
        el(Failure, { error: action.error })
      )
  );
}
export function Connection() {
  const back = useBack();
  const { api, param, environment } = useApp();
  const subscription = useResource('/subscriptions/' + encodeURIComponent(param));
  const { client, select } = useClientChoice();
  const clientImport = useClientImport(client, environment.native ? null : param);
  const [choose, setChoose] = localState(false);
  if (environment.native)
    return el(
      Group,
      null,
      el(PageHeading, { title: t.connect, back: back }),
      el(NativeConnection, {
        bridge: environment.native,
        importProfile: async () => {
          const fresh = await api.request('/subscriptions/' + encodeURIComponent(param) + '/access');
          await environment.importSubscription('native', fresh.url);
        },
      })
    );
  return el(Resource, { state: subscription }, (item) =>
    el(
      Group,
      null,
      el(Resource, { state: clientImport.access }, (value) =>
        el(Connect, {
          subscription: subscriptionView(item),
          client: client,
          accessUrl: value.url,
          onBack: back,
          onClient: () => setChoose(true),
          canImport: Boolean(client.scheme),
          importing: clientImport.busy,
          onOpen: () => void clientImport.add(),
          onInstall: (url) => environment.openLink(url ?? client.install),
          copy: environment.copy,
        })
      ),
      el(Failure, { error: clientImport.error }),
      choose && el(ClientPicker, { selected: client.id, onSelect: select, onClose: () => setChoose(false) })
    )
  );
}
export function Trials() {
  const back = useBack();
  const { api, refresh, navigate } = useApp();
  const state = useResource('/trial-offers');
  const action = useAction();
  const keys = elementRef({});
  return el(
    Group,
    null,
    el(PageHeading, { title: t.trialTitle, back: back }),
    el(Resource, { state: state }, (data) =>
      el(
        'section',
        { className: 'panel form-panel' },
        !data.offers.length && el(Empty, null),
        data.offers.map((offer, index) =>
          el(
            'div',
            { className: 'action-list', key: offer.offer?.offer_id ?? index },
            el('h2', null, offer.offer?.tariff_name || t.trialTitle),
            el('p', null, offer.offer?.duration_days ?? t.unknown, ' ', _tr('Information.1')),
            el(
              Button,
              {
                disabled: !offer.eligible || !offer.offer || action.busy,
                onClick: () =>
                  action.run(async () => {
                    const id = offer.offer.offer_id;
                    const result = await api.request(
                      `/trials/${id}/activate`,
                      'POST',
                      {},
                      (keys.current[id] ??= mutationKey())
                    );
                    const selection =
                      result.composition &&
                      (!result.composition.ok || result.composition.status === 'selection_required');
                    refresh();
                    navigate(
                      result.key_id
                        ? (selection ? 'hosts/' : 'subscription/') + result.key_id
                        : 'subscriptions'
                    );
                  }),
              },
              t.trial
            )
          )
        ),
        el(Failure, { error: action.error })
      )
    )
  );
}
export function KeyOperation() {
  const back = useBack();
  const { param, navigate } = useApp();
  const state = useResource('/key-operations/' + encodeURIComponent(param));
  return el(
    Group,
    null,
    el(PageHeading, { title: t.subscription, back: back }),
    el(Resource, { state: state }, (value) =>
      el(
        Group,
        null,
        el(
          'section',
          { className: 'panel form-panel' },
          el(
            'h2',
            null,
            value.state === 'completed'
              ? t.saved
              : value.state === 'failed'
                ? t.operationFailed
                : t.operationPending
          ),
          value.result?.error && el(Failure, { error: { code: value.result.error } }),
          el(Button, { onClick: state.retry }, t.checkOperation),
          value.key_id &&
            el(
              Button,
              { tone: 'secondary', onClick: () => navigate('subscription/' + value.key_id) },
              t.details
            )
        ),
        value.state === 'completed' &&
          value.key_id &&
          value.result?.composition &&
          (!value.result.composition.ok || value.result.composition.status === 'selection_required') &&
          el(SubscriptionHosts, { keyId: value.key_id })
      )
    )
  );
}
export function Devices() {
  const back = useBack();
  const { api, param } = useApp();
  const state = useResource(`/subscriptions/${encodeURIComponent(param)}/devices`);
  const [selected, setSelected] = localState();
  const [key, setKey] = localState(mutationKey);
  const action = useAction();
  return el(
    Group,
    null,
    el(PageHeading, { title: t.devices, back: back }),
    el(Resource, { state: state }, (data) =>
      el(
        'section',
        { className: 'panel form-panel' },
        !data.devices.length && el(Empty, null),
        data.devices.map((device) =>
          el(
            'div',
            { className: 'list-row', key: device.id },
            el(
              'span',
              null,
              device.device_model || device.device_os || t.unknown,
              el('small', null, date(device.last_seen))
            ),
            el(
              Button,
              {
                tone: 'quiet',
                onClick: () => {
                  setSelected(device.id);
                  setKey(mutationKey());
                },
              },
              t.deleteDevice
            )
          )
        )
      )
    ),
    selected &&
      el(
        Dialog,
        { title: t.confirmDevice, onClose: () => setSelected(undefined) },
        el(
          Button,
          {
            disabled: action.busy,
            onClick: () =>
              action.run(async () => {
                await api.request(
                  `/subscriptions/${encodeURIComponent(param)}/devices/${encodeURIComponent(selected)}/delete`,
                  'POST',
                  {},
                  key
                );
                setSelected(undefined);
                state.retry();
              }),
          },
          t.deleteDevice
        ),
        el(Failure, { error: action.error })
      )
  );
}
export function Hosts() {
  const back = useBack();
  const { param, navigate } = useApp();
  return el(
    Group,
    null,
    el(PageHeading, { title: t.subscription, back: back }),
    el(SubscriptionHosts, { keyId: param, showEmpty: true, onClose: () => navigate('subscription/' + param) })
  );
}
