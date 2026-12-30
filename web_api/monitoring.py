"""Separate trusted operator application and cookie-free node transport."""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiohttp import web

from core.results import CoreError
from core.web_ui import require_preview_administrator
from database import requests as db
from database.monitor_history import RANGES, distribution, snapshot, switch_history, timeline
from localization import LANGUAGES, language
from monitoring.observations import ingest, subjects
from web_api.admin_assets import PRIVATE, admin_asset
from web_api.auth import SESSION_KEY, client_ip

BASE = Path(__file__).resolve().parents[1]
ASSETS = BASE / 'monitoring_web'
RELEASE = BASE / 'monitoring_agent' / 'release'


async def asset(request: web.Request) -> web.StreamResponse:
    name = request.match_info.get('name', 'index.html')
    if name in ('index.html', 'app.js', 'style.css', 'icons.js', 'charts.js', 'strings.json'):
        path = ASSETS / name
    elif re.fullmatch(r'manrope-(latin|cyrillic)(-ext)?-wght-normal\.woff2', name):
        path = BASE / 'web' / 'sdk' / 'files' / name
    else:
        raise web.HTTPNotFound()
    return admin_asset(path)


def _zone(request: web.Request) -> ZoneInfo:
    try:
        return ZoneInfo(request.query.get('tz', 'UTC'))
    except (ValueError, ZoneInfoNotFoundError):
        raise CoreError('invalid_request') from None


def _event_labels(topology: dict) -> dict[str, str]:
    nodes = {n['id']: n['name'] for n in topology['nodes']}
    labels = {'node:' + key: name for key, name in nodes.items()}
    labels.update({'online:' + key: name for key, name in nodes.items()})
    for network in topology['networks']:
        if network['panel']:
            labels[network['panel']] = '3x-UI · ' + network['name']
    for check in topology['checks']:
        protocol = 'Hysteria 2' if check['protocol'] == 'hysteria2' else check['protocol']
        labels[check['purpose'] + ':' + check['id']] = ' · '.join(filter(None, (
            nodes[check['source']] + ' → ' + nodes[check['target']], protocol,
            check['transport'], check['selector'])))
    return labels


def _scope(topology: dict, master_id: str | None) -> dict:
    if master_id is None:
        return topology
    for network in topology['networks']:
        if network['id'] == master_id:
            return db.monitor_scope(topology, network)
    raise CoreError('invalid_request')


async def overview(request: web.Request) -> web.Response:
    require_preview_administrator(request[SESSION_KEY])
    full = db.monitor_topology()
    networks = full['networks']
    master_id = request.query.get('master_id')
    topology = _scope(full, master_id)
    now = int(time.time())
    search = request.query.get('search', '').strip()
    view = {'now': now, 'latest': [], 'events': [], 'more': False, 'open_count': 0}
    if topology['nodes']:
        groups = {n['id']: set(subjects(db.monitor_scope(full, n))) for n in networks}
        event_subjects = None
        if master_id is not None:
            retired = db.monitor_history_subjects(master_id).difference(subjects(full))
            event_subjects = groups[master_id] | retired
        view = await asyncio.to_thread(snapshot, subjects(topology), now, int(request.query.get('offset', 0)),
                                       request.query.get('focus', ''), zone=_zone(request),
                                       status=request.query.get('status', 'all'), search=search,
                                       event_subjects=event_subjects, network_subjects=groups,
                                       labels=_event_labels(topology) if search else None)
        counts = view.pop('network_counts')
        for network in networks:
            network['open_count'] = counts[network['id']]
    locale = language()
    for group in (topology['nodes'], topology['checks']):
        for row in group:
            row.pop('revision')
    flags = db.monitor_preferences(with_threshold=True)
    warning_ms = flags.pop('warning_ms')
    return web.json_response({**topology, **view, 'networks': networks, 'alerts': flags, 'warning_ms': warning_ms,
                              'locale': locale, 'direction': LANGUAGES[locale]['direction']})


async def chart(request: web.Request) -> web.Response:
    require_preview_administrator(request[SESSION_KEY])
    key = request.query.get('subject', 'network')
    period = int(request.query.get('seconds', 3600))
    topology = _scope(db.monitor_topology(), request.query.get('master_id'))
    if period not in RANGES:
        raise CoreError('invalid_request')
    if key == 'network':
        targets = ['node:' + r['id'] for r in topology['nodes'] if 'entry' in r['roles']]
    elif key in subjects(topology):
        targets = [key]
    else:
        raise CoreError('invalid_request')
    return web.json_response(await asyncio.to_thread(timeline, targets, period))


async def alerts(request: web.Request) -> web.Response:
    require_preview_administrator(request[SESSION_KEY])
    return web.json_response(db.monitor_save_preferences(await request.json()))


async def policy(request: web.Request) -> web.Response:
    require_preview_administrator(request[SESSION_KEY])
    data = await request.json()
    try:
        return web.json_response(db.monitor_save_policy(data['node'],data['policy']))
    except (ValueError, KeyError, TypeError):
        raise CoreError('invalid_request') from None


def _balancer(request: web.Request) -> tuple[str, dict]:
    require_preview_administrator(request[SESSION_KEY])
    node = request.query.get('node')
    topology = db.monitor_topology()
    if not any(n['id'] == node and 'policy' in n for n in topology['nodes']):
        raise CoreError('invalid_request')
    return node, topology


async def switches(request: web.Request) -> web.Response:
    node, _ = _balancer(request)
    return web.json_response(await asyncio.to_thread(switch_history, node, int(request.query.get('offset', 0)),
                                                     _zone(request)))


async def traffic_distribution(request: web.Request) -> web.Response:
    node, topology = _balancer(request)
    period = int(request.query.get('seconds', 3600))
    if period not in RANGES:
        raise CoreError('invalid_request')
    links = [c['id'] for c in topology['checks'] if c['purpose'] == 'link' and c['source'] == node]
    return web.json_response(await asyncio.to_thread(distribution, links, period))


def _identity(request: web.Request) -> dict:
    header = request.headers.get('Authorization', '')
    node = db.monitor_identity(header[7:]) if header.startswith('Bearer ') else None
    if not node:
        raise web.HTTPUnauthorized(headers=PRIVATE)
    return node


async def report(request: web.Request) -> web.Response:
    owner = _identity(request)
    if request.content_type != 'application/json':
        raise web.HTTPUnsupportedMediaType()
    try:
        data = await request.json()
        desired = await asyncio.to_thread(ingest, owner, data)
    except (ValueError, TypeError, RecursionError):
        raise web.HTTPBadRequest(headers=PRIVATE) from None
    manifest = RELEASE / 'manifest.json'
    result = {}
    if manifest.is_file():
        try:
            result = json.loads(manifest.read_bytes())
        except (OSError, ValueError):
            result = {}
    if desired:
        result['policy'] = desired
    return web.json_response(result, headers=PRIVATE)


async def download(request: web.Request) -> web.StreamResponse:
    _identity(request)
    path = RELEASE / ('monitor-' + request.match_info['arch'])
    if not path.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers=PRIVATE)


async def installer(request: web.Request) -> web.StreamResponse:
    return web.FileResponse(BASE / 'monitoring_agent' / 'install.py', headers=PRIVATE)


async def manifest(request: web.Request) -> web.StreamResponse:
    _identity(request)
    path = RELEASE / 'manifest.json'
    if not path.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers=PRIVATE)


async def check(request: web.Request) -> web.Response:
    """Tiny control target for a request forced through a specific VPN route."""
    return web.Response(status=204, headers={**PRIVATE, 'X-Monitor-IP': client_ip(request)})


def add_routes(app: web.Application) -> None:
    app.router.add_get('/monitoring/', asset)
    app.router.add_get('/monitoring/{name}', asset)
    app.router.add_get('/monitoring/v1/check', check)
    app.router.add_get('/monitoring/v1/installer', installer)
    app.router.add_get('/monitoring/v1/manifest', manifest)
    app.router.add_post('/monitoring/v1/report', report)
    app.router.add_get('/monitoring/v1/agent/{arch:amd64|arm64}', download)
    app.router.add_get('/api/v1/admin/monitoring', overview)
    app.router.add_get('/api/v1/admin/monitoring/history', chart)
    app.router.add_post('/api/v1/admin/monitoring/alerts', alerts)
    app.router.add_post('/api/v1/admin/monitoring/policy', policy)
    app.router.add_get('/api/v1/admin/monitoring/switches', switches)
    app.router.add_get('/api/v1/admin/monitoring/distribution', traffic_distribution)
