import { el, Group } from '../../sdk/dom.js';
import { ArrowRight, Check, Layers2, Plus } from '../../sdk/icons.js';
import { Badge, Button, PageHeading } from '../components/Ui.js';
import { ru } from '../i18n/ru.js';
export function Subscriptions({ items, selected, onSelect, onBuy }) {
  return el(
    Group,
    null,
    el(PageHeading, { title: ru.subscriptions }),
    !items.length
      ? el(
          'section',
          { className: 'panel empty-state' },
          el(Layers2, { size: 28, 'aria-hidden': 'true' }),
          el('h2', null, ru.noSubscriptions)
        )
      : el(
          'div',
          { className: 'subscription-list' },
          items.map((item) =>
            el(
              'button',
              {
                type: 'button',
                key: item.id,
                className: 'panel subscription-card',
                'data-ui': 'subscription.card',
                onClick: () => onSelect(item.id),
                'aria-label': ru.openSubscription + ': ' + item.name,
              },
              el(
                'span',
                { className: 'subscription-card-heading' },
                el(
                  'span',
                  { className: 'subscription-icon' },
                  el(Layers2, { size: 22, 'aria-hidden': 'true' })
                ),
                el(
                  'span',
                  { className: 'subscription-card-copy' },
                  el('strong', null, item.name),
                  el('span', null, item.plan)
                ),
                el(ArrowRight, { size: 21, 'aria-hidden': 'true' })
              ),
              el(
                'span',
                { className: 'subscription-card-foot' },
                el(
                  Badge,
                  { tone: ['active', 'trial', 'expiring'].includes(item.state) ? 'success' : 'warning' },
                  ru.status[item.state]
                ),
                el('span', null, item.expires)
              ),
              item.id === selected &&
                el(
                  'span',
                  { className: 'selected-label' },
                  el(Check, { size: 16, 'aria-hidden': 'true' }),
                  ru.onHome
                )
            )
          )
        ),
    el(
      Button,
      { tone: 'secondary', className: 'wide separated', onClick: onBuy },
      el(Plus, { size: 20, 'aria-hidden': 'true' }),
      ru.newSubscription
    )
  );
}
