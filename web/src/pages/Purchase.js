import { el, Group } from '../../sdk/dom.js';
import { ArrowRight, Check, CreditCard, LockKeyhole } from '../../sdk/icons.js';
import { Button, CheckList, PageHeading } from '../components/Ui.js';
import { ru } from '../i18n/ru.js';
export function Purchase({
  quotes,
  selected,
  included,
  method,
  onSelect,
  onContinue,
  onBack,
  renewalName,
  methodControl,
  summary,
  total,
  totalLabel,
  breakdown,
  continueLabel,
  disabled = false,
  selectionDisabled = false,
}) {
  return el(
    Group,
    null,
    el(PageHeading, {
      title: renewalName ? ru.renewalPageTitle : ru.purchaseTitle,
      caption: renewalName ?? ru.purchaseCaption,
      back: onBack,
    }),
    el(
      'div',
      { className: 'purchase-layout' },
      el(
        'div',
        { className: 'purchase-options' },
        el(
          'section',
          { className: 'panel purchase-period' },
          el('h2', null, ru.tariff),
          el(
            'div',
            { role: 'group', 'aria-label': ru.tariff, className: 'quote-grid' },
            quotes.map((quote) =>
              el(
                'button',
                {
                  type: 'button',
                  disabled: selectionDisabled,
                  key: quote.id,
                  className: `quote-option ${quote.id === selected.id ? 'is-selected' : ''}`,
                  'aria-pressed': quote.id === selected.id,
                  onClick: () => onSelect(quote),
                },
                el(
                  'span',
                  { className: 'quote-copy' },
                  el('strong', null, quote.title),
                  el('small', null, quote.caption),
                  quote.details && el('small', null, quote.details.join(' · '))
                ),
                el(
                  'span',
                  { className: 'quote-price' },
                  quote.price,
                  quote.id === selected.id && el(Check, { size: 22, 'aria-hidden': 'true' })
                )
              )
            )
          ),
          !selected.details &&
            el(
              'div',
              { className: 'included' },
              el('h3', null, ru.included),
              el(CheckList, { items: included })
            )
        ),
        el(
          'section',
          { className: 'panel method-card' },
          el('h2', null, ru.paymentMethod),
          methodControl ??
            el(
              'div',
              { className: 'payment-method' },
              el('span', { className: 'method-symbol' }, el(CreditCard, { size: 25 })),
              el('div', null, el('strong', null, method), el('span', null, ru.paymentMethodCaption)),
              el('span', { className: 'selected-radio' }, el(Check, { size: 14 }))
            )
        )
      ),
      el(
        'aside',
        { className: 'panel order-summary', 'data-ui': 'purchase.summary' },
        el('span', { className: 'eyebrow' }, ru.orderSummary),
        el('h2', null, renewalName ?? ru.subscription),
        el(
          'dl',
          null,
          el('div', null, el('dt', null, ru.tariff), el('dd', null, selected.title)),
          el('div', null, el('dt', null, ru.paymentMethod), el('dd', null, method))
        ),
        el(
          'div',
          { className: 'order-total', 'aria-live': 'polite' },
          el('span', null, totalLabel ?? ru.total),
          el('strong', null, total ?? selected.price)
        ),
        breakdown,
        el(
          Button,
          { disabled: disabled, onClick: onContinue, 'data-ui': 'purchase.continue' },
          continueLabel ?? ru.continue,
          el(ArrowRight, { size: 20 })
        ),
        summary,
        el('p', { className: 'payment-safety' }, el(LockKeyhole, { size: 16 }), ru.paymentSecure)
      )
    )
  );
}
