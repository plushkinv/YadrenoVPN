"""Built-in statistics assets and administrator-only aggregate reports."""
from __future__ import annotations

import asyncio
from functools import partial
from pathlib import Path

from aiohttp import web

from core.statistics import income_statistics, period_statistics
from core.web_ui import require_preview_administrator
from localization import LANGUAGES, language
from web_api.admin_assets import admin_asset
from web_api.auth import SESSION_KEY

ASSETS = Path(__file__).resolve().parents[1] / 'statistics_web'


async def asset(request: web.Request) -> web.StreamResponse:
    name = request.match_info.get('name', 'index.html')
    if name not in ('index.html', 'app.js', 'report.js', 'chart.js', 'style.css', 'strings.json'):
        raise web.HTTPNotFound()
    return admin_asset(ASSETS / name)


async def report(request: web.Request, *, section: str) -> web.Response:
    require_preview_administrator(request[SESSION_KEY])
    anchor = request.query.get('date')
    if section == 'income':
        data = await asyncio.to_thread(income_statistics, anchor)
    else:
        data = await asyncio.to_thread(period_statistics, section, request.query.get('period', 'month'), anchor)
    locale = language()
    return web.json_response({**data, 'locale': locale, 'direction': LANGUAGES[locale]['direction']})


def add_routes(app: web.Application) -> None:
    app.router.add_get('/statistics/', asset)
    app.router.add_get('/statistics/{name}', asset)
    for section in ('payments', 'income', 'users', 'marketing'):
        app.router.add_get('/api/v1/admin/statistics/' + section, partial(report, section=section))
