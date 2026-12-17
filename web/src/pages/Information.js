import { localState, el, Group } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';
import { CreditCard, LifeBuoy, Link, Ticket, UserRound, Users, Wallet } from '../../sdk/icons.js';

import { mutationKey } from '../api/client.js';
import { Button, PageHeading, RowButton } from '../components/Ui.js';
import { Empty, Failure, Field, Form, Resource } from '../components/Forms.js';
import { appText as t } from '../i18n/app.js';
import { useApp, useAction, useBack, useResource } from '../runtime/context.js';
import { date, money } from '../runtime/format.js';
const financialPurposes = new Set(['key_purchase', 'key_renewal', 'balance_topup']);
export function History() {
  const back = useBack();
  const { route, param, navigate } = useApp();
  const [offset, setOffset] = localState(0);
  const path =
    route === 'balance'
      ? '/balance'
      : route === 'history'
        ? `/subscriptions/${encodeURIComponent(param)}/history`
        : '/payments';
  const state = useResource(path + '?limit=50&offset=' + offset);
  return el(
    Group,
    null,
    el(PageHeading, { title: route === 'balance' ? t.balance : t.history, back: back }),
    el(Resource, { state: state }, (value) => {
      const items = 'history' in value ? value.history : value.items;
      return el(
        'section',
        { className: 'panel form-panel' },
        'amount_minor' in value && el('h2', null, money(value.amount_minor, value.currency)),
        !items.length && el(Empty, null),
        items.map((item, index) =>
          el(
            'div',
            { className: 'list-row', key: item.order_id ?? item.id ?? index },
            el(
              'span',
              null,
              item.purpose === 'key_renewal' ? t.renew : item.purpose === 'key_purchase' ? t.buy : t.history,
              el('small', null, date(item.created_at))
            ),
            el(
              'span',
              null,
              money(item.delta_minor ?? item.payable_amount_minor, item.currency ?? item.base_currency ?? ''),
              item.delta_days != null && el('small', null, item.delta_days, ' ', _tr('Information.1')),
              item.expires_after && el('small', null, date(item.expires_after))
            ),
            item.order_id &&
              financialPurposes.has(item.purpose ?? '') &&
              el(
                Button,
                { tone: 'quiet', onClick: () => navigate('payment/' + encodeURIComponent(item.order_id)) },
                t.details
              )
          )
        ),
        el(
          'div',
          { className: 'button-row' },
          offset > 0 && el(Button, { tone: 'quiet', onClick: () => setOffset(offset - 50) }, t.back),
          items.length === 50 && el(Button, { onClick: () => setOffset(offset + 50) }, t.continue)
        )
      );
    })
  );
}
export function Promotion() {
  const back = useBack();
  const { api, refresh } = useApp();
  const [code, setCode] = localState('');
  const [result, setResult] = localState();
  const action = useAction();
  const [key, setKey] = localState(mutationKey);
  return el(
    Group,
    null,
    el(PageHeading, { title: t.promo, back: back }),
    el(
      'section',
      { className: 'panel form-panel' },
      el(
        Form,
        {
          busy: action.busy,
          submit: t.activate,
          onSubmit: () =>
            action.run(async () => {
              await api.request('/promotions/check', 'POST', { code });
              await api.request('/promotions/activate', 'POST', { code }, key);
              setResult(t.promoDone);
              refresh();
            }),
        },
        el(
          Field,
          { label: t.code },
          el('input', {
            required: true,
            maxLength: 128,
            value: code,
            onInput: (e) => {
              setCode(e.target.value);
              setResult(undefined);
              setKey(mutationKey());
            },
          })
        )
      ),
      el(
        Button,
        {
          tone: 'quiet',
          disabled: action.busy,
          onClick: () =>
            action.run(async () => {
              await api.request('/promotions/clear', 'POST', {}, mutationKey());
              setResult(t.saved);
              refresh();
            }),
        },
        t.clearPromo
      ),
      result && el('p', { role: 'status' }, result),
      el(Failure, { error: action.error })
    )
  );
}
export function Referrals() {
  const back = useBack();
  const { environment } = useApp();
  const state = useResource('/referrals');
  const [copied, setCopied] = localState();
  return el(
    Group,
    null,
    el(PageHeading, { title: t.referrals, back: back }),
    el(Resource, { state: state }, (data) =>
      el(
        'section',
        { className: 'panel form-panel' },
        !data.enabled
          ? el(Empty, null)
          : el(
              Group,
              null,
              el('div', { className: 'rich-content', trustedHtml: data.conditions_html ?? '' }),
              data.site_url &&
                el(
                  Group,
                  null,
                  el(
                    Field,
                    { label: t.share },
                    el('input', {
                      type: 'url',
                      value: data.site_url,
                      readOnly: true,
                      onFocus: (e) => e.target.select(),
                    })
                  ),
                  el(
                    'div',
                    { className: 'button-row' },
                    el(
                      Button,
                      { onClick: async () => setCopied(await environment.copy(data.site_url)) },
                      t.copy
                    ),
                    el(
                      Button,
                      { tone: 'secondary', onClick: () => environment.share(data.site_url) },
                      t.share
                    )
                  )
                ),
              copied !== undefined && el('p', { role: 'status' }, copied ? t.copied : t.copyFailed),
              data.statistics?.map((item) =>
                el(
                  'div',
                  { className: 'list-row', key: item.level },
                  el('span', null, item.level, ' \u00B7 ', item.count, ' / ', item.paying_count),
                  el(
                    'span',
                    null,
                    money(item.total_reward_minor, item.reward_currency ?? ''),
                    ' \u00B7 ',
                    item.total_reward_days,
                    ' ',
                    _tr('Information.1')
                  )
                )
              )
            )
      )
    )
  );
}
export function Help() {
  const back = useBack();
  const { environment } = useApp();
  const state = useResource('/help');
  return el(
    Group,
    null,
    el(PageHeading, { title: t.help, back: back }),
    el(Resource, { state: state }, (data) =>
      el(
        'section',
        { className: 'panel form-panel' },
        el('div', { className: 'rich-content', trustedHtml: data.content_html }),
        el(
          'div',
          { className: 'action-list' },
          data.links.map((link, index) =>
            el(
              Button,
              { tone: 'secondary', key: index, onClick: () => environment.openLink(link.url) },
              link.label || t.help
            )
          )
        )
      )
    )
  );
}
export function MoreAccount() {
  const { navigate, bootstrap } = useApp();
  const groups = [
    {
      label: t.account,
      items: [
        { path: 'account', label: t.account, icon: UserRound, visible: true },
        { path: 'payments', label: t.paymentHistory, icon: CreditCard, visible: true },
        { path: 'balance', label: t.balance, icon: Wallet, visible: bootstrap.features.balance },
      ],
    },
    {
      label: t.bonuses,
      items: [
        { path: 'promotion', label: t.promo, icon: Ticket, visible: bootstrap.features.promotions },
        { path: 'referrals', label: t.referrals, icon: Users, visible: bootstrap.features.referrals },
      ],
    },
    {
      label: t.connection,
      items: [
        { path: 'import', label: t.import, icon: Link, visible: bootstrap.features.subscription_import },
        { path: 'help', label: t.help, icon: LifeBuoy, visible: true },
      ],
    },
  ];
  return el(
    Group,
    null,
    el(PageHeading, { title: _tr('ru.more') }),
    el(
      'div',
      { className: 'more-list' },
      groups.map((group) => {
        const items = group.items.filter((item) => item.visible);
        return (
          items.length > 0 &&
          el(
            'section',
            { key: group.label },
            el('h2', { className: 'group-label' }, group.label),
            el(
              'div',
              { className: 'panel row-group' },
              items.map(({ path, label, icon: Icon }) =>
                el(RowButton, {
                  key: path,
                  icon: el(Icon, { size: 22, 'aria-hidden': 'true' }),
                  title: label,
                  onClick: () => navigate(path),
                })
              )
            )
          )
        );
      })
    )
  );
}
