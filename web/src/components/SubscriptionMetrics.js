import { el, Group } from '../../sdk/dom.js';
import { ArrowRight } from '../../sdk/icons.js';
import { ru } from '../i18n/ru.js';
export function SubscriptionMetrics({ subscription, onDevices }) {
  const devices = el(
    Group,
    null,
    el('span', { className: 'muted' }, ru.devices),
    el('strong', null, subscription.devices ?? ru.unknown),
    onDevices &&
      el('span', { className: 'metric-link' }, ru.manage, el(ArrowRight, { size: 18, 'aria-hidden': 'true' }))
  );
  return el(
    'section',
    { className: 'panel usage-metrics', 'aria-label': ru.usage },
    el(
      'div',
      { className: 'traffic-metric' },
      el('span', { className: 'muted' }, ru.traffic),
      el('strong', null, subscription.traffic ?? ru.unknown),
      subscription.trafficPercent != null &&
        el('progress', { 'aria-label': ru.traffic, max: 100, value: subscription.trafficPercent })
    ),
    onDevices
      ? el('button', { type: 'button', className: 'device-metric', onClick: onDevices }, devices)
      : el('div', { className: 'device-metric' }, devices)
  );
}
