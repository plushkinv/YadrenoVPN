import { text as _tr, getLanguage } from '../i18n/runtime.js';
import { appText as t } from '../i18n/app.js';
export function money(minor, currency) {
  if (minor == null) return t.unknown;
  if (currency === 'XTR') return `${minor} ⭐`;
  if (currency === 'USDT') return paymentMoney(String(minor / 100), currency);
  try {
    const digits =
      new Intl.NumberFormat(getLanguage(), { style: 'currency', currency }).resolvedOptions()
        .maximumFractionDigits ?? 2;
    return new Intl.NumberFormat(getLanguage(), {
      style: 'currency',
      currency,
      minimumFractionDigits: 0,
    }).format(minor / 10 ** digits);
  } catch {
    return `${minor} ${currency}`;
  }
}
/** Format the provider's decimal amount without converting between currencies. */
export function paymentMoney(amount, currency) {
  if (currency === 'XTR') return `${amount} ⭐`;
  if (currency === 'USDT')
    return `${new Intl.NumberFormat(getLanguage(), { maximumFractionDigits: 2 }).format(Number(amount))} USDT`;
  try {
    return new Intl.NumberFormat(getLanguage(), {
      style: 'currency',
      currency,
      minimumFractionDigits: 0,
    }).format(Number(amount));
  } catch {
    return `${amount} ${currency}`;
  }
}
export function date(value) {
  if (value == null) return t.unknown;
  const instant = new Date(typeof value === 'number' ? value * 1000 : value);
  return Number.isNaN(instant.getTime())
    ? t.unknown
    : instant.toLocaleDateString(getLanguage(), { day: 'numeric', month: 'short', year: 'numeric' });
}
export function bytes(value) {
  return value == null
    ? t.unknown
    : new Intl.NumberFormat(getLanguage(), { maximumFractionDigits: 1 }).format(value / 1024 ** 3) +
        _tr('format.1');
}
export function subscriptionView(item) {
  const days = item.expires_at
    ? Math.ceil((new Date(item.expires_at).getTime() - Date.now()) / 86400000)
    : null;
  const state =
    item.access_status === 'pending' && !['awaiting_server', 'manual_required'].includes(item.setup_status)
      ? 'pending'
      : item.state === 'unconfigured'
        ? 'unconfigured'
        : item.state === 'disabled'
          ? 'disabled'
          : item.state === 'exhausted'
            ? 'traffic'
            : item.state === 'expired'
              ? 'expired'
              : item.state !== 'active'
                ? 'unknown'
                : days != null && days > 0 && days <= 3
                  ? 'expiring'
                  : 'active';
  const used = item.traffic.known ? item.traffic.used_bytes : null;
  const limit = item.traffic.limit_bytes;
  return {
    id: String(item.id),
    name: item.name || `${t.subscription} ${item.id}`,
    plan: item.tariff_name ?? t.unknown,
    state,
    expires: date(item.expires_at),
    remaining:
      days == null ? t.unknown : _tr('Checkout.1', { p0: Math.max(0, days), count: Math.max(0, days) }),
    traffic: used == null && limit == null ? null : `${bytes(used)} / ${limit ? bytes(limit) : t.unlimited}`,
    trafficPercent: used != null && limit ? Math.min(100, (used / limit) * 100) : null,
    devices: null,
  };
}
