import { localState, elementRef, afterUpdate, el, Group } from '../../sdk/dom.js';
import { text as _tr } from '../i18n/runtime.js';
import { Check, CircleCheck, Clock3, LoaderCircle, XCircle } from '../../sdk/icons.js';

import { ApiError, mutationKey } from '../api/client.js';
import { PageHeading, Button, Dialog } from '../components/Ui.js';
import { Field, Failure, Resource } from '../components/Forms.js';
import { useApp, useAction, useBack, useResource } from '../runtime/context.js';
import { money, paymentMoney } from '../runtime/format.js';
import { appText as t, paymentMethodName, setupCaption } from '../i18n/app.js';
import { ru } from '../i18n/ru.js';
import { Purchase } from './Purchase.js';
import { SubscriptionHosts } from '../components/SubscriptionHosts.js';
const invalidQuotes = ['quote_changed', 'quote_expired', 'quote_unavailable', 'quote_not_found'];

async function cancelOrder(api, orderId) {
  // Both callers reload the same order, including when settlement wins the race.
  try {
    const result = await api.request('/orders/' + encodeURIComponent(orderId) + '/cancel', 'POST');
    return result.status === 'pending' && !result.provider_confirmed;
  } catch (error) {
    if (!(error instanceof ApiError) || error.code !== 'order_already_paid') throw error;
    return false;
  }
}

export function Checkout() {
  const back = useBack();
  const { api, route, param, bootstrap, session, navigate, preview, storage } = useApp();
  const requestKey = `${session?.account_id}.order-request`;
  const [pending, setPending] = localState(() => storage.get(requestKey, null));
  const catalog = useResource(
    '/catalog' + (route === 'renewal' ? `?subscription_id=${encodeURIComponent(param)}` : '')
  );
  const [tariffId, setTariff] = localState(pending?.quote?.tariff_id ?? undefined);
  const [method, setMethod] = localState(pending?.payment_type ?? '');
  const [useBalance, setBalance] = localState(pending?.use_balance ?? false);
  const [calculation, setCalculation] = localState();
  const [revision, setRevision] = localState(0);
  const action = useAction();
  const [confirmCancel, setConfirmCancel] = localState(false);
  const tariff = catalog.data?.tariffs.find((item) => item.id === tariffId) ?? catalog.data?.tariffs[0];
  const selectedMethod =
    tariff?.payment_methods.find((item) => item.id === method)?.id ?? tariff?.payment_methods[0]?.id ?? '';
  const scope = `${session?.account_id}:${route}:${param}`;
  const currentScope = elementRef(scope);
  currentScope.current = scope;
  const mounted = elementRef(false);
  const apiRef = elementRef(api);
  apiRef.current = api;
  const calculationKey = JSON.stringify([scope, tariff?.id, selectedMethod, useBalance, revision]);
  const quote = pending?.quote ?? (calculation?.key === calculationKey ? calculation.quote : undefined);
  const quoteError = calculation?.key === calculationKey ? calculation.error : undefined;
  afterUpdate(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  afterUpdate(() => {
    let active = true;
    if (!preview && !pending && tariff?.available && selectedMethod) {
      setCalculation({ key: calculationKey });
      apiRef.current
        .request('/quotes', 'POST', {
          purpose: route === 'renewal' ? 'key_renewal' : 'key_purchase',
          tariff_id: tariff.id,
          ...(route === 'renewal' ? { key_id: Number(param) } : {}),
          payment_type: selectedMethod,
          use_balance: useBalance,
        })
        .then(
          (value) => {
            if (active) setCalculation({ key: calculationKey, quote: value });
          },
          (error) => {
            if (active) setCalculation({ key: calculationKey, error });
          }
        );
    }
    return () => {
      active = false;
    };
  }, [calculationKey, preview, Boolean(pending), tariff?.available]);
  function refreshQuote() {
    setCalculation(undefined);
    setRevision((value) => value + 1);
  }
  const active = () => mounted.current && currentScope.current === scope;
  function savePending(value, next) {
    // A late response cannot overwrite a newer checkout after cancellation.
    if (storage.get(requestKey, null)?.key !== value.key) return;
    storage.set(requestKey, next);
    if (active()) setPending(next);
  }
  async function readOrder(value) {
    const order = value.order_id
      ? await api.request('/orders/' + encodeURIComponent(value.order_id))
      : await api.request('/orders', 'POST', { quote_id: value.quote_id }, value.key);
    savePending(value, { ...value, order_id: order.order_id });
    return order;
  }
  function showOrder(value, order) {
    if (!active()) return;
    if (order.presentation)
      storage.set(`${session?.account_id}.order.${order.order_id}.presentation`, order.presentation);
    savePending(value, null);
    navigate('payment/' + encodeURIComponent(order.order_id));
  }
  async function cancelPreparation(value) {
    try {
      // Recover only the original order identity; never retry invoice creation.
      const order = await readOrder(value);
      if (!active()) return;
      if (order.status !== 'paid' && !order.provider_confirmed) {
        const retained = await cancelOrder(api, order.order_id);
        if (active() && retained) storage.set(`${session?.account_id}.check-later`, order.order_id);
      }
      showOrder(value, order);
    } catch (error) {
      if (!value.order_id && error instanceof ApiError && invalidQuotes.includes(error.code)) {
        savePending(value, null);
        if (active()) {
          setConfirmCancel(false);
          refreshQuote();
        }
        return;
      }
      throw error;
    }
  }
  async function createOrder(value) {
    storage.set(requestKey, value);
    setPending(value);
    try {
      let order = await readOrder(value);
      value = {
        ...value,
        order_id: order.order_id,
        payment_type: value.payment_type ?? order.payment_type ?? undefined,
      };
      savePending(value, value);
      if (!active()) return;
      if (order.status === 'pending' && !order.provider_confirmed && !order.payment_url) {
        order = await api.request('/orders/' + encodeURIComponent(order.order_id) + '/method', 'POST', {
          payment_type: value.payment_type,
        });
      }
      showOrder(value, order);
    } catch (error) {
      if (!value.order_id && error instanceof ApiError && invalidQuotes.includes(error.code)) {
        savePending(value, null);
        if (active()) refreshQuote();
        throw new ApiError('quote_changed');
      }
      throw error;
    }
  }
  const recovery =
    pending &&
    !action.busy &&
    el(
      'div',
      { className: 'payment-actions' },
      el(Button, { onClick: () => action.run(() => createOrder(pending)) }, t.retry),
      el(
        Button,
        {
          tone: 'quiet',
          onClick: () => {
            action.clear();
            setConfirmCancel(true);
          },
        },
        t.cancelOrder
      )
    );
  return el(
    Group,
    null,
    el(Resource, { state: catalog }, (data) => {
      if (!tariff)
        return el(
          Group,
          null,
          el(PageHeading, { title: t.buy, back: back }),
          el('p', null, t.empty),
          recovery,
          el(Failure, { error: action.error })
        );
      const options = data.tariffs.map((item) => ({
        id: String(item.id),
        title: item.name,
        price: money(item.payable_amount_minor, item.base_currency),
        caption: item.duration_days
          ? _tr('Checkout.1', { p0: item.duration_days, count: item.duration_days })
          : t.unlimited,
        details: [
          item.traffic_limit_gb
            ? _tr('Checkout.2', { p0: item.traffic_limit_gb })
            : `${ru.traffic}: ${t.unlimited}`,
          item.max_ips ? `${ru.devices}: ${item.max_ips}` : `${ru.devices}: ${t.unlimited}`,
        ],
      }));
      const selected = options.find((item) => item.id === String(tariff.id));
      const balanceOnly =
        quote &&
        quote.balance_deduct_minor > 0 &&
        (quote.payment_type === 'balance' || quote.charge_minor === 0);
      const free = quote && quote.charge_minor === 0 && quote.balance_deduct_minor === 0;
      const locked = action.busy || Boolean(pending);
      return el(Purchase, {
        quotes: options,
        selected: selected,
        included: [
          tariff.traffic_limit_gb ? _tr('Checkout.2', { p0: tariff.traffic_limit_gb }) : t.unlimited,
          tariff.max_ips ? `${t.devices}: ${tariff.max_ips}` : `${t.devices}: ${t.unlimited}`,
        ],
        method: paymentMethodName(
          selectedMethod,
          tariff.payment_methods.find((item) => item.id === selectedMethod)?.label
        ),
        renewalName: route === 'renewal' ? t.renew : undefined,
        onBack: back,
        onSelect: (item) => {
          setTariff(Number(item.id));
          action.clear();
        },
        total: preview
          ? selected.price
          : quote
            ? money(
                balanceOnly ? quote.balance_deduct_minor : quote.charge_minor,
                balanceOnly ? quote.base_currency : quote.charge_currency
              )
            : quoteError || pending || !tariff.available || !selectedMethod
              ? t.unknown
              : t.calculating,
        totalLabel: balanceOnly ? t.fromBalance : t.charged,
        breakdown:
          quote &&
          !balanceOnly &&
          quote.balance_deduct_minor > 0 &&
          el(
            'dl',
            null,
            el(
              'div',
              null,
              el('dt', null, t.fromBalance),
              el('dd', null, money(quote.balance_deduct_minor, quote.base_currency))
            )
          ),
        disabled: locked || !tariff.available || !selectedMethod || (!preview && !quote),
        selectionDisabled: locked,
        continueLabel: action.busy
          ? t.preparingPayment
          : balanceOnly
            ? t.payBalance
            : free
              ? route === 'renewal'
                ? t.renewFree
                : t.purchaseFree
              : t.pay,
        onContinue: () =>
          action.run(async () => {
            if (preview) throw new ApiError('preview_only');
            if (!quote || pending) return;
            if (quote.expires_at <= Date.now() / 1000) {
              refreshQuote();
              throw new ApiError('quote_changed');
            }
            await createOrder({
              quote_id: quote.quote_id,
              key: mutationKey(),
              payment_type: selectedMethod,
              quote,
              use_balance: useBalance,
            });
          }),
        methodControl: el(
          'div',
          { className: 'action-list' },
          el(
            Field,
            { label: t.method, hideLabel: true },
            el(
              'select',
              {
                disabled: locked,
                value: selectedMethod,
                onInput: (e) => {
                  setMethod(e.target.value);
                  action.clear();
                },
              },
              tariff.payment_methods.map((item) =>
                el('option', { value: item.id, key: item.id }, paymentMethodName(item.id, item.label))
              )
            )
          ),
          bootstrap.features.balance &&
            el(
              'label',
              { className: 'check-field' },
              el('input', {
                type: 'checkbox',
                disabled: locked,
                checked: useBalance,
                onInput: (e) => {
                  setBalance(e.target.checked);
                  action.clear();
                },
              }),
              t.balanceUse
            ),
          !tariff.available && el('p', null, t.methodUnavailable)
        ),
        summary: el(
          Group,
          null,
          recovery,
          el(Failure, { error: quoteError, retry: refreshQuote }),
          el(Failure, { error: action.error })
        ),
      });
    }),
    !catalog.data &&
      pending &&
      el('section', { className: 'panel' }, recovery, el(Failure, { error: action.error })),
    confirmCancel &&
      pending &&
      el(
        Dialog,
        { title: t.confirmCancel, onClose: () => setConfirmCancel(false) },
        el(
          Button,
          { disabled: action.busy, onClick: () => action.run(() => cancelPreparation(pending)) },
          t.cancelOrder
        ),
        el(Failure, { error: action.error })
      )
  );
}
export function OrderStatus() {
  const back = useBack();
  const { api, param, environment, navigate, session, storage } = useApp();
  const state = useResource('/orders/' + encodeURIComponent(param));
  const noticeKey = `${session?.account_id}.check-later`;
  const [retainedId, setRetainedId] = localState(() => storage.get(noticeKey, null));
  const action = useAction();
  const [confirm, setConfirm] = localState(false);
  const [placeholder, setPlaceholder] = localState(
    () => storage.get(`${session?.account_id}.order.${param}.presentation`, '') === 'placeholder'
  );
  afterUpdate(() => {
    if (storage.get(noticeKey, null) === param) storage.set(noticeKey, null);
    const refresh = () => {
      if (document.visibilityState === 'visible') state.retry();
    };
    window.addEventListener('pageshow', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      window.removeEventListener('pageshow', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [param]);
  return el(
    Group,
    null,
    el(PageHeading, { title: ru.payment, back: back }),
    el(Resource, { state: state }, (order) => {
      const paid = order.status === 'paid';
      const confirmed = paid || order.provider_confirmed;
      const ready = paid && order.access_status === 'ready';
      const canCheck = order.can_check ?? !(ready || (paid && order.purpose === 'balance_topup'));
      const canceled = order.status === 'canceled';
      const closed = canceled && !canCheck;
      const setup = paid && !ready && setupCaption(order.setup_status);
      const manual = !!setup && order.setup_status === 'manual_required';
      const title = ready
        ? t.ready
        : paid
          ? (setup || order.purpose === 'balance_topup')
            ? t.paid
            : t.issuing
          : confirmed
            ? t.paymentCompleting
            : closed
              ? t.paymentCanceled
              : order.status === 'pending'
                ? t.pendingPayment
                : t.refused;
      return el(
        Group,
        null,
        el(
          'section',
          { className: 'panel payment-result', 'data-ui': 'payment.status' },
          el(
            'ol',
            { className: 'payment-progress', 'aria-label': ru.order },
            el('li', { className: 'is-complete' }, el(Check, { size: 18, 'aria-hidden': 'true' }), ru.order),
            el(
              'li',
              { className: confirmed ? 'is-complete' : 'is-current' },
              confirmed && el(Check, { size: 18, 'aria-hidden': 'true' }),
              ru.payment
            ),
            order.purpose !== 'balance_topup' &&
              el(
                'li',
                { className: ready ? 'is-complete' : confirmed ? 'is-current' : '' },
                ready && el(Check, { size: 18, 'aria-hidden': 'true' }),
                ru.access
              )
          ),
          el(
            'div',
            {
              className:
                'payment-symbol payment-symbol--' +
                (ready
                  ? 'ready'
                  : confirmed
                    ? 'issuing'
                    : order.status === 'pending'
                      ? 'pending'
                      : 'refused'),
              'aria-hidden': 'true',
            },
            setup || ready || (paid && order.purpose === 'balance_topup')
              ? el(CircleCheck, { size: 32 })
              : confirmed
                ? el(LoaderCircle, { size: 32 })
                : order.status === 'pending'
                  ? el(Clock3, { size: 32 })
                  : el(XCircle, { size: 32 })
          ),
          el(
            'div',
            { role: 'status', 'aria-live': 'polite' },
            el('h2', null, title),
            el(
              'p',
              null,
              setup || (ready
                ? ru.paymentReadyCaption
                : confirmed && order.purpose !== 'balance_topup'
                  ? ru.paymentIssuingCaption
                  : closed
                    ? t.paymentCanceledCaption
                    : order.status === 'pending'
                      ? (retainedId === order.order_id ? _tr('app.paymentCheckLater') : t.paymentReturn)
                      : confirmed
                        ? t.paid
                        : ru.paymentRefusedCaption)
            )
          ),
          el(
            'div',
            { className: 'payment-receipt' },
            el('div', null, el('strong', null, ru.order), el('span', null, order.order_id)),
            el(
              'strong',
              null,
              order.charge_amount != null && order.charge_currency
                ? paymentMoney(order.charge_amount, order.charge_currency)
                : money(order.payable_amount_minor, order.base_currency)
            )
          ),
          order.balance_deduct_minor > 0 &&
            el(
              'dl',
              null,
              el(
                'div',
                null,
                el('dt', null, t.fromBalance),
                el('dd', null, money(order.balance_deduct_minor, order.base_currency))
              )
            ),
          el(
            'div',
            { className: 'payment-actions' },
            !confirmed &&
              order.status === 'pending' &&
              el(
                Button,
                {
                  disabled: action.busy,
                  onClick: () =>
                    action.run(async () => {
                      const presentation =
                        order.presentation ??
                        storage.get(`${session?.account_id}.order.${order.order_id}.presentation`, undefined);
                      if (presentation === 'placeholder') {
                        setPlaceholder(true);
                        return;
                      }
                      if (order.payment_url) {
                        await environment.payment(order.payment_url, presentation);
                        state.retry();
                        return;
                      }
                      const result = await api.request(
                        '/orders/' + encodeURIComponent(param) + '/method',
                        'POST',
                        { payment_type: order.payment_type }
                      );
                      state.retry();
                      if (result.presentation)
                        storage.set(
                          `${session?.account_id}.order.${order.order_id}.presentation`,
                          result.presentation
                        );
                      if (result.presentation === 'placeholder') {
                        setPlaceholder(true);
                        return;
                      }
                      if (result.payment_url)
                        await environment.payment(result.payment_url, result.presentation);
                      state.retry();
                    }),
                },
                t.pay
              ),
            setup && order.subscription_id &&
              el(Button, { onClick: () => navigate('subscription/' + order.subscription_id) },
                manual || order.setup_status === 'awaiting_server' ? t.configure : t.details),
            canCheck && !setup &&
              el(
                Button,
                {
                  tone: 'secondary',
                  disabled: action.busy,
                  onClick: () =>
                    action.run(async () => {
                      await api.request('/orders/' + encodeURIComponent(param) + '/check', 'POST');
                      state.retry();
                    }),
                },
                t.checkPayment
              ),
            ready &&
              order.subscription_id &&
              el(Button, { onClick: () => navigate('connect/' + order.subscription_id) }, t.connect),
            canceled &&
              order.purpose !== 'balance_topup' &&
              el(
                Button,
                {
                  onClick: () =>
                    navigate(
                      order.purpose === 'key_renewal' && order.subscription_id
                        ? 'renewal/' + order.subscription_id
                        : 'purchase'
                    ),
                },
                t.chooseTariff
              ),
            !confirmed &&
              order.status === 'pending' &&
              el(Button, { tone: 'quiet', onClick: () => setConfirm(true) }, t.cancelOrder)
          ),
          placeholder && el('p', { role: 'status' }, t.placeholder),
          el(Failure, { error: action.error })
        ),
        ready &&
          order.purpose === 'key_purchase' &&
          order.subscription_id &&
          el(SubscriptionHosts, { keyId: order.subscription_id })
      );
    }),
    confirm &&
      el(
        Dialog,
        { title: t.confirmCancel, onClose: () => setConfirm(false) },
        el(
          Button,
          {
            disabled: action.busy,
            onClick: () =>
              action.run(async () => {
                const retained = await cancelOrder(api, param);
                setRetainedId(retained ? param : null);
                setConfirm(false);
                state.retry();
              }),
          },
          t.cancelOrder
        ),
        el(Failure, { error: action.error })
      )
  );
}
