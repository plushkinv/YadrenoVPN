import { el, Group } from '../../sdk/dom.js';
import { ArrowRight, Check, CircleCheck, Clock3, LoaderCircle, RefreshCw, XCircle } from '../../sdk/icons.js';
import { Badge, Button, ExternalArrow, PageHeading } from '../components/Ui.js';
import { ru } from '../i18n/ru.js';
export function Payment({ order, onBack, onPay, onCheck, onConnect }) {
  const paid = order.state === 'issuing' || order.state === 'ready';
  const ready = order.state === 'ready';
  const messages = {
    pending: [ru.paymentPending, ru.paymentPendingCaption],
    issuing: [ru.paymentIssuing, ru.paymentIssuingCaption],
    ready: [ru.paymentReady, ru.paymentReadyCaption],
    refused: [ru.paymentRefused, ru.paymentRefusedCaption],
  };
  return el(
    Group,
    null,
    el(PageHeading, { title: ru.payment, caption: `${ru.order} ${order.id}`, back: onBack }),
    el(
      'section',
      { className: 'panel payment-result', 'data-ui': 'payment.result' },
      el(
        'ol',
        { className: 'payment-progress' },
        el('li', { className: 'is-complete' }, el(Check, { size: 16 }), ru.order),
        el(
          'li',
          { className: paid ? 'is-complete' : 'is-current' },
          paid ? el(Check, { size: 16 }) : el('span', null, '2'),
          ru.payment
        ),
        el(
          'li',
          { className: ready ? 'is-complete' : paid ? 'is-current' : '' },
          ready ? el(Check, { size: 16 }) : el('span', null, '3'),
          ru.access
        )
      ),
      el(
        'div',
        { className: `payment-symbol payment-symbol--${order.state}` },
        ready
          ? el(CircleCheck, { size: 42 })
          : order.state === 'issuing'
            ? el(LoaderCircle, { size: 42 })
            : order.state === 'refused'
              ? el(XCircle, { size: 42 })
              : el(Clock3, { size: 42 })
      ),
      el(
        'div',
        { role: 'status', 'aria-live': 'polite' },
        el('h2', null, messages[order.state][0]),
        el('p', null, messages[order.state][1])
      ),
      el(
        'div',
        { className: 'payment-receipt' },
        el(
          'div',
          null,
          el('strong', null, order.subscriptionName),
          el('span', null, order.quote.title, ' \u00B7 ', order.method)
        ),
        el('strong', null, order.quote.price)
      ),
      el(
        'dl',
        { className: 'payment-statuses' },
        el(
          'div',
          null,
          el('dt', null, ru.payment),
          el(
            'dd',
            null,
            el(
              Badge,
              { tone: paid ? 'success' : 'neutral' },
              paid ? ru.paid : order.state === 'refused' ? ru.paymentRefused : ru.awaiting
            )
          )
        ),
        el(
          'div',
          null,
          el('dt', null, ru.access),
          el('dd', null, ready ? ru.ready : paid ? ru.preparing : '—')
        )
      ),
      el(
        'div',
        { className: 'payment-actions' },
        ready
          ? el(Button, { onClick: onConnect }, ru.goConnect, el(ArrowRight, { size: 20 }))
          : paid
            ? el(
                Button,
                { tone: 'secondary', onClick: onCheck },
                el(RefreshCw, { size: 18 }),
                ru.checkPayment
              )
            : order.state === 'refused'
              ? el(Button, { onClick: onBack }, ru.returnOrder, el(ArrowRight, { size: 20 }))
              : el(
                  Group,
                  null,
                  el(Button, { onClick: onPay }, ru.pay, el(ExternalArrow, null)),
                  el(
                    Button,
                    { tone: 'quiet', onClick: onCheck },
                    el(RefreshCw, { size: 17 }),
                    ru.checkPayment
                  )
                )
      )
    )
  );
}
