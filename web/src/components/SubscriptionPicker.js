import { localState, el, Group } from '../../sdk/dom.js';

import { Check, ChevronRight } from '../../sdk/icons.js';
import { useResource } from '../runtime/context.js';
import { subscriptionView } from '../runtime/format.js';
import { ru } from '../i18n/ru.js';
import { Button, Dialog } from './Ui.js';
import { Resource } from './Forms.js';
export function SubscriptionPicker({ selected, onSelect, onClose }) {
  const [offset, setOffset] = localState(0);
  const state = useResource('/subscriptions?limit=50&offset=' + offset);
  return el(
    Dialog,
    { title: ru.changeSubscription, onClose: onClose },
    el(Resource, { state: state }, (data) =>
      el(
        Group,
        null,
        el(
          'div',
          { className: 'picker-options' },
          data.items.map((item) => {
            const view = subscriptionView(item);
            return el(
              Button,
              {
                tone: 'secondary',
                className: 'picker-option',
                key: item.id,
                'aria-pressed': item.id === selected,
                onClick: () => {
                  onSelect(item.id);
                  onClose();
                },
              },
              el(
                'span',
                null,
                el('strong', null, view.name),
                el('small', null, view.plan, ' \u00B7 ', view.expires)
              ),
              item.id === selected
                ? el(Check, { size: 22, 'aria-hidden': 'true' })
                : el(ChevronRight, { size: 22, 'aria-hidden': 'true' })
            );
          })
        ),
        el(
          'div',
          { className: 'button-row separated' },
          offset > 0 && el(Button, { tone: 'secondary', onClick: () => setOffset(offset - 50) }, ru.back),
          data.items.length === 50 &&
            el(Button, { tone: 'secondary', onClick: () => setOffset(offset + 50) }, ru.continue)
        )
      )
    )
  );
}
