"""Calendar periods and aggregated operator reports. All monetary values are in base minor units."""
from __future__ import annotations

from bisect import bisect_right
from datetime import date, datetime, time, timedelta, timezone

from bot.utils.datetime_format import get_display_tzinfo
from core.results import CoreError
from database import requests as db

PERIODS = ('day', 'week', 'month', 'quarter', 'year', 'all')
SALES = ('sales', 'orders', 'renewals', 'balance', 'topups', 'topup_orders', 'receipts')
USERS = ('registrations', 'buyers', 'first_buyers', 'trials')
MARKETING = ('referrals', 'referral_buyers', 'visits', 'conversions', 'promo_uses', 'coupon_uses', 'issued')
_DAY = timedelta(days=1)


def _month(day):
    return day.year * 12 + day.month - 1


def _month_start(index):
    year, m = divmod(index, 12)
    return date(year, m + 1, 1)


def _utc(stamp):
    return stamp.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0).isoformat(' ')


def _cutoff(now):
    # Advance in UTC so the repeated local hour keeps its actual offset.
    return _utc(now.astimezone(timezone.utc) + timedelta(seconds=1))


def _now(now):
    return (now or datetime.now(timezone.utc)).astimezone(get_display_tzinfo())


def _anchor(value, today):
    if value is None:
        return today
    try:
        day = date.fromisoformat(value)
        if not 3 <= day.year <= 9997 or value != day.isoformat():
            raise ValueError
        return day
    except ValueError:
        raise CoreError('invalid_request') from None


def _bounds(period, anchor, now):
    today = now.date()
    if anchor > today:
        raise CoreError('invalid_request')
    if period == 'day':
        return anchor, anchor + _DAY, 'hour'
    if period == 'week':
        start = anchor - _DAY * anchor.weekday()
        return start, start + 7 * _DAY, 'day'
    if period == 'all':
        origin = db.statistics_origin()
        first = datetime.fromisoformat(origin).replace(tzinfo=timezone.utc) if origin else now
        start = min(today, first.astimezone(now.tzinfo).date())
        unit = 'day' if (today - start).days < 62 else 'month' if _month(today) - _month(start) < 72 else 'year'
        return start, today + _DAY, unit
    months = {'month': 1, 'quarter': 3, 'year': 12}[period]
    index = _month(anchor) // months * months
    return _month_start(index), _month_start(index + months), 'month' if months == 12 else 'day'


def _calendar(period, anchor, now):
    start, stop, unit = _bounds(period, anchor, now)
    end = min(stop - _DAY, now.date())
    labels, edges = [], []
    cursor = datetime.combine(start, time.min, now.tzinfo)
    # Step through actual elapsed hours across daylight saving transitions.
    if unit == 'hour':
        cursor = cursor.astimezone(timezone.utc)
    while cursor.astimezone(now.tzinfo).date() <= end and cursor <= now:
        local = cursor.astimezone(now.tzinfo)
        labels.append(local.isoformat(timespec='minutes'))
        edges.append(_utc(cursor))
        if unit == 'hour':
            cursor += timedelta(hours=1)
        elif unit == 'day':
            cursor += _DAY
        else:
            next_month = _month(cursor) + 1 if unit == 'month' else (cursor.year + 1) * 12
            cursor = datetime.combine(_month_start(next_month), time.min, now.tzinfo)
    header = dict(period=period, timezone=str(now.tzinfo), start=start.isoformat(), end=end.isoformat(),
                  previous=(start - _DAY).isoformat() if period != 'all' and start.year > 3 else None,
                  next=stop.isoformat() if stop <= now.date() else None, unit=unit, labels=labels)
    return header, (edges[0], min(_utc(cursor), _cutoff(now)), lambda stamp: bisect_right(edges, stamp) - 1)


def _series(labels, keys):
    return [dict.fromkeys(keys, 0) for _ in labels]


def _totals(points):
    return {key: sum(point[key] for point in points) for key in points[0]}


def _plan(row, plans):
    days = row['days']
    days = days if isinstance(days, int) and days > 0 else None
    name = str(row['label'])
    return plans.setdefault((row['plan'], name, days), dict(name=name, days=days, amount=0, orders=0))


def _ranked(plans):
    return sorted(plans.values(), key=lambda p: (-p['amount'], -p['orders'], p['name']))


def _payments(labels, bounds):
    accounts = {}

    def account(code):
        if code not in accounts:
            accounts[code] = dict(currency=code, points=_series(labels, SALES), tariffs={})
        return accounts[code]

    account(db.get_base_currency())
    sales, topups = db.statistics_sales(*bounds)
    for row in sales:
        group = account(row['currency'])
        point = group['points'][row['bucket']]
        for key in ('orders', 'renewals', 'sales', 'balance'):
            point[key] += row[key]
        point['receipts'] += row['sales'] - row['balance']
        plan = _plan(row, group['tariffs'])
        plan['amount'] += row['sales']
        plan['orders'] += row['orders']
    for row in topups:
        point = account(row['currency'])['points'][row['bucket']]
        point['receipts'] += row['topups']
        point['topups'] += row['topups']
        point['topup_orders'] += row['topup_orders']
    for group in accounts.values():
        group['totals'] = _totals(group['points'])
        group['tariffs'] = _ranked(group['tariffs'])
    return {'currencies': list(accounts.values())}


def _users(labels, bounds):
    points = _series(labels, USERS)
    registrations, trials, buyers, first = db.statistics_users(*bounds)
    for rows, key in zip((registrations, buyers, first, trials), USERS):
        for row in rows:
            points[row['bucket']][key] = row[key]
    totals = _totals(points)
    totals['buyers'] = sum(row['unique_buyers'] for row in first)
    totals['converted'] = sum(row['converted'] for row in first)
    return dict(points=points, totals=totals)


def _marketing(labels, bounds):
    points = _series(labels, MARKETING)
    referrals, buyers, rewards, visits, uses, issued = db.statistics_marketing(*bounds)
    promos, coupons = {}, {}

    def promo(code):
        return promos.setdefault(code, dict(name=code, visits=0, conversions=0, uses=0, free=0))

    def coupon(channel):
        return coupons.setdefault(channel, dict(name=channel, issued=0, uses=0, free=0))

    for rows, key in ((referrals, 'referrals'), (buyers, 'referral_buyers')):
        for row in rows:
            points[row['bucket']][key] += row[key]
    for row in visits:
        item = promo(row['code'])
        for key in ('visits', 'conversions'):
            points[row['bucket']][key] += row[key]
            item[key] += row[key]
    for row in issued:
        points[row['bucket']]['issued'] += row['issued']
        coupon(row['channel'])['issued'] += row['issued']
    for row in uses:
        name = row['label']
        points[row['bucket']][row['type'] + '_uses'] += row['uses']
        item = promo(name) if row['type'] == 'promo' else coupon(name)
        item['uses'] += row['uses']
        item['free'] += row['free']
    return dict(points=points, totals=_totals(points), rewards=[dict(row) for row in rewards],
                promos=sorted(promos.values(), key=lambda item: (-item['uses'], -item['visits'], item['name'])),
                coupons=sorted(coupons.values(), key=lambda item: (-item['uses'], -item['issued'], item['name'])))


def period_statistics(section, period='month', anchor=None, *, now=None):
    current = _now(now)
    header, bounds = _calendar(period, _anchor(anchor, current.date()), current)
    report = {'payments': _payments, 'users': _users, 'marketing': _marketing}[section]
    return {**header, **report(header['labels'], bounds)}


def _term_months(days):
    """Round the recorded term to whole months, including twelve for a 365-day year."""
    return max(1, (days * 12 + 182) // 365) if isinstance(days, int) else 1


def income_statistics(anchor=None, *, now=None):
    """Twelve months around the focus, including portions of previously paid orders."""
    current = _now(now)
    focus = _month(_anchor(anchor, current.date()))
    start = focus - 5
    labels = [_month_start(start + i).isoformat() for i in range(12)]
    accounts = {}

    def account(code):
        if code not in accounts:
            accounts[code] = [dict(amount=0, earlier=0, orders=0, tariffs={}) for _ in labels]
        return accounts[code]

    def local_month(stamp):
        paid = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
        return _month(paid.astimezone(current.tzinfo))

    account(db.get_base_currency())
    sales, _ = db.statistics_sales('0001-01-01', _cutoff(current), local_month, monthly=True)
    earliest = latest = _month(current)
    for row in sales:
        month = row['bucket']
        term = _term_months(row['days'])
        earliest = min(earliest, month)
        latest = max(latest, month + term - 1)
        if month + term <= start or month >= start + len(labels):
            continue
        # SQL grouped identical tickets. Split each ticket independently so a cent
        # never disappears and regrouping or changing the visible window is stable.
        count = row['orders']
        share, extra = divmod(row['sales'] // count, term)
        points = account(row['currency'])
        for index in range(max(start, month), min(start + len(labels), month + term)):
            part = (share + (index - month < extra)) * count
            point = points[index - start]
            plan = _plan(row, point['tariffs'])
            point['amount'] += part
            point['orders'] += count
            plan['amount'] += part
            plan['orders'] += count
            if month < index:
                point['earlier'] += part
    for points in accounts.values():
        for point in points:
            point['tariffs'] = _ranked(point['tariffs'])
    return dict(timezone=str(current.tzinfo), current=_month_start(_month(current)).isoformat(),
                labels=labels, focus=labels[5],
                previous=_month_start(focus - 12).isoformat() if earliest < start and focus >= 48 else None,
                next=_month_start(focus + 12).isoformat() if latest >= start + 12 and focus < 9997 * 12 else None,
                currencies=[dict(currency=code, points=points) for code, points in accounts.items()])
