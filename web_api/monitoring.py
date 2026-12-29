"""Separate trusted operator application and cookie-free node transport."""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path

from aiohttp import web

from core.results import CoreError
from core.web_ui import require_preview_administrator
from database import requests as db
from database.monitor_history import RANGES, snapshot, switch_history, timeline
from localization import LANGUAGES, language
from monitoring.observations import ingest, subjects
from web_api.auth import SESSION_KEY, client_ip

BASE = Path(__file__).resolve().parents[1]
ASSETS = BASE / 'monitoring_web'
RELEASE = BASE / 'monitoring_agent' / 'release'
PRIVATE = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer'}
CSP = ("default-src 'none'; script-src 'self' https://telegram.org; style-src 'self'; "
       "font-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors https://web.telegram.org; "
       "base-uri 'none'; form-action 'none'")


async def asset(request: web.Request) -> web.StreamResponse:
    name = request.match_info.get('name', 'index.html')
    if name in ('index.html', 'app.js', 'style.css', 'icons.js', 'charts.js', 'strings.json'):
        path = ASSETS / name
    elif re.fullmatch(r'manrope-(latin|cyrillic)(-ext)?-wght-normal\.woff2', name):
        path = BASE / 'web' / 'sdk' / 'files' / name
    else:
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers={**PRIVATE, 'Content-Security-Policy': CSP})


async def overview(request: web.Request) -> web.Response:
    require_preview_administrator(request[SESSION_KEY])
    topology = db.monitor_topology()
    now = int(time.time())
    view = {'now': now, 'latest': [], 'events': [], 'more': False}
    if topology['nodes']:
        view = await asyncio.to_thread(snapshot, subjects(topology), now, int(request.query.get('offset', 0)),
                                       request.query.get('focus', ''))
    locale = language()
    for group in topology.values():
        for row in group:
            row.pop('revision')
    return web.json_response({**topology, **view, 'alerts': db.monitor_preferences(),
                              'locale': locale, 'direction': LANGUAGES[locale]['direction']})


async def chart(request: web.Request) -> web.Response:
    require_preview_administrator(request[SESSION_KEY])
    key = request.query.get('subject', 'network')
    period = int(request.query.get('seconds', 3600))
    topology = db.monitor_topology()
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


async def switches(request: web.Request) -> web.Response:
    require_preview_administrator(request[SESSION_KEY])
    node = request.query.get('node')
    if not any(n['id']==node and 'policy' in n for n in db.monitor_topology()['nodes']):
        raise CoreError('invalid_request')
    return web.json_response(await asyncio.to_thread(switch_history,node,int(request.query.get('offset',0))))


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
