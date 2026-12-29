"""The opt-in aiohttp listener lives in the application's existing event loop."""
from __future__ import annotations

from dataclasses import dataclass
from aiohttp import web

from runtime.readiness import is_active
from web_api.settings import WebSettings, get_web_settings

SETTINGS_KEY = web.AppKey('web_settings', WebSettings)


@web.middleware
async def activation_middleware(request: web.Request, handler):
    if request.path != '/health' and not is_active():
        from bot.services import yadreno_admin_web_diagnostics as diagnostics
        from core.results import CoreError
        error = CoreError('temporarily_unavailable', retryable=True)
        operation = diagnostics.route_operation(request.path)
        if operation is not None:
            with diagnostics.scope(operation):
                diagnostics.update(stage='runtime')
                diagnostics.report(error)
        return web.json_response(error.as_dict(), status=503)
    return await handler(request)


async def health(request: web.Request) -> web.Response:
    ready = is_active()
    return web.json_response({'ready': ready}, status=200 if ready else 503)


def create_app(settings: WebSettings | None = None, *, ui_runtime=None) -> web.Application:
    from web_api.auth import add_routes, security_middleware
    app = web.Application(middlewares=[activation_middleware, security_middleware], client_max_size=64 * 1024)
    app[SETTINGS_KEY] = settings or get_web_settings()
    app.router.add_get('/health', health)
    from web_api.schemas import openapi
    app.router.add_get('/api/v1/openapi.json', openapi)
    add_routes(app)
    from web_api.phone_verification import add_routes as add_verification_routes
    add_verification_routes(app)
    from web_api.account_links import add_routes as add_account_link_routes
    add_account_link_routes(app)
    from web_api.subscription_import import add_routes as add_import_routes
    add_import_routes(app)
    from web_api.payments import add_routes as add_payment_routes
    add_payment_routes(app)
    from web_api.modules import add_routes as add_module_routes
    add_module_routes(app)
    from web_api.module_webhooks import add_routes as add_webhook_routes
    add_webhook_routes(app)
    from web_api.user import add_routes as add_user_routes
    add_user_routes(app)
    from web_api.client_import import add_routes as add_client_import_routes
    add_client_import_routes(app)
    from web_api.ui import add_routes as add_ui_routes
    add_ui_routes(app)
    from web_api.monitoring import add_routes as add_monitoring_routes
    add_monitoring_routes(app)
    from web_api.statistics import add_routes as add_statistics_routes
    add_statistics_routes(app)
    from web_api.editor import add_routes as add_editor_routes
    add_editor_routes(app)
    from web_api.ui_publications import add_routes as add_ui_publication_routes
    add_ui_publication_routes(app, ui_runtime)
    return app


@dataclass
class WebServer:
    runner: web.AppRunner
    settings: WebSettings

    async def stop(self) -> None:
        await self.runner.cleanup()


async def start_web_server() -> WebServer | None:
    from runtime.application import get_web_setup_error
    if get_web_setup_error():
        return None
    settings = get_web_settings()
    if not settings.enabled:
        return None
    runner = web.AppRunner(create_app(settings))
    await runner.setup()
    try:
        await web.TCPSite(runner, settings.host, settings.port).start()
    except BaseException:
        await runner.cleanup()
        raise
    return WebServer(runner, settings)
