"""Lifecycle-owned online readings and incident delivery."""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
from collections import Counter
from functools import partial
from typing import Any

from bot.services.panel_auth_notifications import panel_endpoint_key
from bot.services.panels.base import VPNAPIError
from bot.services.vpn_api import get_client_from_server_data
from bot.utils.text import escape_html
from config import ADMIN_IDS
from database import requests as db
from database.monitor_history import INTERVAL, history, history_path, maintain, notifications, record
from localization import text
from monitoring.observations import subjects
from runtime import delivery

logger = logging.getLogger(__name__)


async def _read_panel(subject: str, server: dict | None, ids: list[int], entries: list[dict]) -> dict:
    if not server or not server['is_active']:
        return {subject: {'state': 'unknown', 'reason': 'panel'}}
    deadline = time.monotonic() + 12
    try:
        client = get_client_from_server_data(server)
        online = await asyncio.wait_for(client.get_monitor_online(), timeout=12)
    except (VPNAPIError, OSError, asyncio.TimeoutError):
        return {subject: {'state': 'down', 'reason': 'panel'}}
    result = {subject: {'state': 'ok', 'users': db.monitor_online(ids, online['all']),
                        'keys_online': len(online['all'])}}
    if entries:
        try:
            groups = await asyncio.wait_for(client.get_monitor_online(by_node=True),
                                            timeout=deadline - time.monotonic())
        except (VPNAPIError, OSError, asyncio.TimeoutError):
            groups = None
        for row in entries:
            value = {'state': 'unknown', 'reason': 'measurement'} if groups is None or row['guid'] not in groups else {
                'state': 'ok', 'keys_online': len(groups.get(row['guid'], set()))}
            result['online:' + row['id']] = value
    return result


async def online_readings(topology: dict) -> dict:
    """Poll independent panel endpoints concurrently within the same tick."""
    panels = [n for n in topology['networks'] if n['panel']]
    if not panels:
        return {}
    servers = {row['id']: row for row in db.get_all_servers()}
    aliases = {}
    for server in servers.values():
        try:
            aliases.setdefault(panel_endpoint_key(server), []).append(server['id'])
        except (ValueError, TypeError):
            continue
    nodes = {n['id']: n for n in topology['nodes']}

    async def read(network: dict) -> dict:
        key = network['id']
        server = servers.get(nodes[key]['server_id'])
        entries = [n for n in nodes.values() if n['master_id'] == key and n['guid']]
        try:
            ids = aliases[panel_endpoint_key(server)] if server else []
            return await _read_panel(network['panel'], server, ids, entries)
        except Exception as error:
            # A failing adapter must not discard other panels' results in this tick.
            logger.warning('Monitoring panel read failed type=%s', type(error).__name__)
            return {network['panel']: {'state': 'unknown', 'reason': 'panel'}}

    results = await asyncio.gather(*(read(n) for n in panels))
    return {key: value for result in results for key, value in result.items()}


async def _send(bot: Any, *, recipient: int, message: str, origin: str) -> None:
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
    button = InlineKeyboardButton(text=text('monitor.title'), web_app=WebAppInfo(url=origin + '/monitoring/'))
    await bot.send_message(recipient, message, parse_mode='HTML',
                           reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]))


def _event_key(event: str, kind: str, reason: str) -> str:
    """Resolve one concrete notification label without merging outage and reason."""
    if event == 'outage':
        if reason == 'egress':
            return 'monitor.reason.egress'
        if reason == 'outbound':
            return 'monitor.reason.vpn_down' if kind == 'probe' else 'monitor.reason.exit_down' if kind == 'link' else 'monitor.outage'
        if reason == 'tunnel':
            return 'monitor.reason.vpn_down' if kind == 'probe' else 'monitor.reason.tunnel_down'
        return {
            'internet': 'monitor.reason.internet_down',
            'service': 'monitor.reason.service_down',
            'dns': 'monitor.reason.dns_error',
            'panel': 'monitor.reason.panel_down',
        }.get(reason, 'monitor.outage')
    if event == 'quality':
        return {
            'latency': 'monitor.reason.latency',
            'loss': 'monitor.reason.loss',
            'certificate': 'monitor.reason.certificate',
        }.get(reason, 'monitor.quality')
    return 'monitor.' + event


def _lines(topology: dict, events: list[dict]) -> list[str]:
    """Group simultaneous changes by destination and concrete status without inferring their cause."""
    if not events:
        return []
    names = {r['id']: r['name'] for r in topology['nodes']}
    checks = {r['id']: r for r in topology['checks']}
    owners = {}
    for network in topology['networks']:
        for subject in subjects(db.monitor_scope(topology, network)):
            owners.setdefault(subject, []).append(network['id'])
    titles = {n['id']: n['name'] for n in topology['networks']}
    counts = Counter(titles.values())
    for key, title in titles.items():
        if counts[title] > 1:
            titles[key] = f'{title} ({key})'
    grouped = {}
    for row in events:
        kind, _, key = row['subject'].partition(':')
        if kind in ('link','probe'):
            check = checks.get(key)
            if not check or check['purpose'] != kind:
                continue
            target = check['target']
            label = ' · '.join(filter(None, (names[check['source']], check['protocol'].upper(),
                                             check['transport'], check['selector'])))
        elif kind == 'panel':
            target, label = '', ''
        else:
            target, label = key, ''
        scope = tuple(owners.get(row['subject'], ()))
        label_key = _event_key(row['event'], kind, row.get('reason', ''))
        grouped.setdefault((label_key,scope,kind,target), []).append(label)
    lines = []
    for (label_key,scope,kind,target), routes in grouped.items():
        name = escape_html(names.get(target, '3x-UI'))
        if scope:
            name = escape_html(' / '.join(titles[key] for key in scope)) + ' · ' + name
        line = f"{text(label_key)} · {name}"
        if kind in ('link','probe'):
            line += f' × {len(routes)}' if len(routes)>1 else ''
            line += ''.join('\n  ← ' + escape_html(label) for label in routes)
        lines.append(line)
    return lines


def dispatch(bot: Any, topology: dict, events: list[dict]) -> None:
    lines = _lines(topology,events)
    if not lines:
        return
    message = '<b>' + text('monitor.title') + '</b>\n\n' + '\n'.join(lines)
    if len(message) > 3700:
        message = '<b>' + text('monitor.title') + '</b>\n\n'
        for i, line in enumerate(lines):
            header = line.splitlines()[0]
            if len(message)+len(header)>3650:
                message += f'+{len(lines)-i}'
                break
            message += header + '\n'
    origin = db.get_setting('web_public_origin', '').rstrip('/')
    for recipient in set(ADMIN_IDS):
        delivery.dispatch(partial(_send, recipient=recipient, message=message, origin=origin), bot=bot)


def _tick(readings: dict, topology: dict, clean: bool) -> list:
    now = int(time.time())
    if readings:
        with history(write=True) as conn:
            expected = subjects(topology)
            current = subjects(db.monitor_topology())
            for subject, value in readings.items():
                if subject in expected and current.get(subject) == expected[subject]:
                    record(conn, subject, now, value, now, expected[subject])
    maintain(None, now, clean)
    return notifications(db.monitor_preferences())


async def run_monitoring(bot: Any) -> None:
    last_clean = 0
    while True:
        started = time.monotonic()
        try:
            if db.get_setting('web_enabled', '0') == '1' and db.monitor_active():
                topology = db.monitor_topology()
                readings = await online_readings(topology)
                clean = not last_clean or started - last_clean >= 600
                events = await asyncio.to_thread(_tick, readings, topology, clean)
                if clean:
                    last_clean = started
                dispatch(bot, topology, events)
            elif (not last_clean or started - last_clean >= 600):
                if history_path().exists():
                    await asyncio.to_thread(maintain, {}, int(time.time()), True)
                last_clean = started
        except (sqlite3.Error, OSError, VPNAPIError, asyncio.TimeoutError, ValueError, KeyError) as error:
            logger.warning('Monitoring tick failed type=%s', type(error).__name__)
        await asyncio.sleep(max(1, INTERVAL - (time.monotonic() - started)))
