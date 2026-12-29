"""Shared cache and resource policy for built-in administrator Mini Apps."""
from pathlib import Path

from aiohttp import web

PRIVATE = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer'}
CSP = ("default-src 'none'; script-src 'self' https://telegram.org; style-src 'self'; "
       "font-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors https://web.telegram.org; "
       "base-uri 'none'; form-action 'none'")


def admin_asset(path: Path) -> web.FileResponse:
    return web.FileResponse(path, headers={**PRIVATE, 'Content-Security-Policy': CSP})
