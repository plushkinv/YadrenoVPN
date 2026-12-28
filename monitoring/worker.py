"""Lifecycle-owned online readings and incident delivery."""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import time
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


async def online_readings(topology: dict) -> dict:
    master = next((r for r in topology['nodes'] if 'master' in r['roles']), None)
    if not master or master['server_id'] is None:
        return {}
    server = db.get_server_by_id(master['server_id'])
    if not server or not server['is_active']:
        return {'panel': {'state': 'unknown', 'reason': 'panel'}}
    ids = [r['id'] for r in db.get_all_servers() if panel_endpoint_key(server) == panel_endpoint_key(r)]
    entries = [r for r in topology['nodes'] if 'entry' in r['roles'] and r['guid']]
    try:
        client = get_client_from_server_data(server)
        online = await client.get_monitor_online()
    except (VPNAPIError, asyncio.TimeoutError):
        return {'panel': {'state': 'down', 'reason': 'panel'}}
    result = {'panel': {'state': 'ok', 'users': db.monitor_online(ids, online['all']),
                        'keys_online': len(online['all'])}}
    if entries:
        try:
            groups = await client.get_monitor_online(by_node=True)
        except (VPNAPIError, asyncio.TimeoutError):
            groups = None
        for row in entries:
            value = {'state': 'unknown', 'reason': 'measurement'} if groups is None or row['guid'] not in groups else {
                'state': 'ok', 'keys_online': len(groups.get(row['guid'], set()))}
            result['online:' + row['id']] = value
    return result


async def _send(bot: Any, *, recipient: int, message: str, origin: str) -> None:
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
    button = InlineKeyboardButton(text=text('monitor.title'), web_app=WebAppInfo(url=origin + '/monitoring/'))
    await bot.send_message(recipient, message, parse_mode='HTML',
                           reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]]))


def _lines(topology: dict, events: list[dict]) -> list[str]:
    """Group simultaneous changes by destination without inferring their cause."""
    names = {r['id']: r['name'] for r in topology['nodes']}
    checks = {r['id']: r for r in topology['checks']}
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
        else:
            target, label = key, ''
        grouped.setdefault((row['event'],kind,target), []).append(label)
    lines = []
    for (event,kind,target), routes in grouped.items():
        name = escape_html(names.get(target, '3x-UI'))
        line = f"{text('monitor.' + event)} · {name}"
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
                try:
                    readings = await asyncio.wait_for(online_readings(topology), timeout=12)
                except asyncio.TimeoutError:
                    readings = {'panel': {'state': 'down', 'reason': 'panel'}}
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
