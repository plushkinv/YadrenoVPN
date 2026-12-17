import { el, Group } from '../../sdk/dom.js';
import {
  ArrowRight,
  ArrowUpRight,
  ChevronDown,
  Clock3,
  Layers2,
  Smartphone,
  WifiOff,
} from '../../sdk/icons.js';
import { Badge, Button, PageHeading, RowButton } from '../components/Ui.js';
import { SubscriptionMetrics } from '../components/SubscriptionMetrics.js';
import { ru } from '../i18n/ru.js';
export function Home({
  state,
  subscription,
  hasMultiple,
  client,
  onSubscriptions,
  onConnect,
  onGuide,
  onClient,
  onRenew,
  onBuy,
  onTrial,
  onRetry,
  trialAvailable = true,
  renewAvailable = true,
  connecting = false,
  connectLabel,
  onSelectSubscription,
  onDevices,
  onDetails,
  canConnect = true,
}) {
  if (state === 'loading' || state === 'offline' || state === 'unavailable')
    return el(
      Group,
      null,
      el(PageHeading, { title: ru.mySubscription }),
      el(
        'section',
        { className: 'panel empty-state', 'aria-busy': state === 'loading' },
        state === 'loading'
          ? el(Group, null, el('span', { className: 'loader' }), el('h2', null, ru.loading))
          : el(
              Group,
              null,
              el(WifiOff, { size: 28, 'aria-hidden': 'true' }),
              el('h2', null, state === 'offline' ? ru.offlineTitle : ru.unavailableTitle),
              el('p', null, state === 'offline' ? ru.offlineCaption : ru.unavailableCaption),
              el(Button, { onClick: onRetry }, ru.retry)
            )
      )
    );
  if (state === 'new')
    return el(
      Group,
      null,
      el(PageHeading, { title: ru.welcome, caption: ru.noSubscriptions }),
      el(
        'section',
        { className: 'panel welcome-card' },
        el('span', { className: 'icon-box' }, el(Layers2, { size: 28, 'aria-hidden': 'true' })),
        el('h2', null, ru.newTitle),
        el('p', null, ru.newCaption),
        el(
          'div',
          { className: 'action-list' },
          trialAvailable &&
            el(Button, { onClick: onTrial }, ru.try, el(ArrowRight, { size: 20, 'aria-hidden': 'true' })),
          el(Button, { tone: trialAvailable ? 'secondary' : 'primary', onClick: onBuy }, ru.buy)
        )
      )
    );
  const renewal = (state === 'expired' || state === 'traffic') && renewAvailable;
  const devices = state === 'devices';
  const healthy = ['active', 'trial', 'expiring'].includes(state);
  const label = renewal
    ? ru.renew
    : devices
      ? ru.manageDevices
      : !canConnect
        ? ru.openSubscription
        : (connectLabel ?? ru.openClient(client.name));
  const action = renewal
    ? onRenew
    : devices
      ? (onDevices ?? onDetails ?? onSubscriptions)
      : !canConnect
        ? (onDetails ?? onSubscriptions)
        : onConnect;
  return el(
    'div',
    { className: 'home-grid' },
    el(
      'section',
      { className: 'panel focus-card', 'data-ui': 'home.connection' },
      el('p', { className: 'section-kicker' }, ru.mySubscription),
      el(
        'div',
        { className: 'subscription-heading' },
        el('h1', null, subscription.name),
        hasMultiple &&
          el(
            Button,
            {
              tone: 'secondary',
              className: 'icon-button subscription-switch',
              'aria-label': ru.changeSubscription,
              'aria-haspopup': onSelectSubscription ? 'dialog' : undefined,
              onClick: onSelectSubscription ?? onSubscriptions,
            },
            el(ChevronDown, { size: 22, 'aria-hidden': 'true' })
          )
      ),
      el(
        'div',
        { className: 'status-line' },
        el(Badge, { tone: healthy ? 'success' : 'warning' }, ru.status[subscription.state])
      ),
      el('p', { className: 'expiry' }, ru.expires, ': ', subscription.expires),
      state === 'unknown' && el('p', { className: 'state-hint' }, ru.unknownCaption),
      state === 'expired' && el('p', { className: 'state-hint' }, ru.expiredCaption),
      state === 'traffic' && el('p', { className: 'state-hint' }, ru.trafficCaption),
      devices && el('p', { className: 'state-hint' }, ru.devicesCaption),
      el(
        Button,
        {
          className: 'wide main-action',
          disabled: connecting && !renewal && !devices && canConnect,
          onClick: action,
          'data-ui': 'home.connect.primary',
        },
        label,
        renewal || devices || !canConnect
          ? el(ArrowRight, { size: 20, 'aria-hidden': 'true' })
          : el(ArrowUpRight, { size: 20, 'aria-hidden': 'true' })
      ),
      canConnect &&
        !renewal &&
        !devices &&
        el(
          Group,
          null,
          el(RowButton, {
            'data-ui': 'home.client.change',
            icon: el(Smartphone, { size: 21, 'aria-hidden': 'true' }),
            title: client.name,
            caption: ru.client,
            onClick: onClient,
          }),
          el(
            Button,
            { tone: 'secondary', className: 'wide', onClick: onGuide },
            ru.connectionHelp,
            el(ArrowRight, { size: 20, 'aria-hidden': 'true' })
          )
        ),
      !canConnect &&
        el(Button, { tone: 'secondary', className: 'wide separated', onClick: onRetry }, ru.refresh)
    ),
    el(
      'div',
      { className: 'home-aside' },
      el(SubscriptionMetrics, { subscription: subscription, onDevices: onDevices }),
      renewAvailable &&
        !renewal &&
        el(
          'section',
          { className: 'panel', 'data-ui': 'home.renew' },
          el(RowButton, {
            icon: el(Clock3, { size: 22, 'aria-hidden': 'true' }),
            title: ru.renew,
            caption: ru.renewalCompactCaption,
            onClick: onRenew,
          })
        )
    )
  );
}
