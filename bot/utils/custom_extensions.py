"""Loader and public API for custom extensions."""
from __future__ import annotations

from localization import text as _tr

import ast
import hashlib
import importlib.util
import inspect
import logging
import re
import sqlite3
import sys
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

from bot.services.panels.base import PanelErrorKind, PanelRequestError
from bot.services.panels.http import PanelResponse

from bot.utils.action_registry import register_action_handler as _register_action_handler
from bot.utils.page_flow import register_page_guard as _register_page_guard
from bot.utils.page_flow import register_page_hook as _register_page_hook

logger = logging.getLogger(__name__)

CUSTOM_EXTENSIONS_DIR = Path(__file__).resolve().parents[2] / 'custom_extensions'
CUSTOM_EXTENSIONS_ENABLED_SETTING = 'custom_extensions_enabled'

_TRUE_VALUES = {'1', 'true', 'yes', 'on', 'enabled', 'да', 'вкл'}
_EXTENSION_FILENAME_RE = re.compile(r'^[a-z][a-z0-9_]*\.py$')
_BLOCKED_IMPORT_ROOTS = {'sqlite3', 'database', 'sys', 'core', 'runtime', 'web_api'}
_BLOCKED_IMPORT_PREFIXES = {
    'bot.handlers',
    'bot.keyboards',
    'bot.middlewares',
    'bot.services',
    'bot.utils.action_policy',
    'bot.states',
    'bot.utils.action_registry',
    'bot.utils.lifecycle_registry',
    'bot.utils.page_flow',
    'bot.utils.payment_provider_registry',
    'bot.utils.policy_registry',
    'bot.utils.extension_finance',
    'bot.utils.extension_event_registry',
}
_BLOCKED_IMPORT_MODULES = {'bot', 'bot.utils'}
_ALLOWED_IMPORT_PREFIXES = {'bot.utils.custom_extensions', 'core.extensions.api'}
_BLOCKED_DYNAMIC_CODE_CALLS = {'eval', 'exec', 'compile'}
_BLOCKED_INTROSPECTION_CALLS = {'vars', 'dir'}
_GETATTR_CALLS = {'getattr'}
_DUNDER_GETATTRIBUTE_CALLS = {'__getattribute__'}
_PUBLIC_CUSTOM_EXTENSIONS_API = {
    'get_bot', 'list_panels', 'get_panel_client',
    'PanelResponse', 'PanelRequestError', 'PanelErrorKind',
    'CUSTOM_EXTENSIONS_DIR',
    'CUSTOM_EXTENSIONS_ENABLED_SETTING',
    'CustomExtensionsLoadResult',
    'build_callback_data',
    'get_custom_extensions_diagnostics',
    'get_core_api',
    'get_extension_config',
    'get_extension_storage',
    'get_database',
    'is_custom_extensions_enabled',
    'load_custom_extensions',
    'register_action_policy',
    'register_action_handler',
    'register_access_guard',
    'register_callback_handler',
    'register_command_handler',
    'register_input_handler',
    'register_extension_schema',
    'register_extension_settings',
    'register_guard',
    'register_key_lifecycle_hook',
    'register_payment_completion_handler',
    'register_event_handler',
    'register_task_handler',
    'register_page_hook',
    'register_payment_provider',
    'register_pricing_policy',
    'register_promo_reward_policy',
    'register_referral_reward_policy',
    'register_user_access_guard',
    'validate_custom_extension_file',
    'validate_custom_extensions_dir',
}


@dataclass
class CustomExtensionsLoadResult:
    """Summary of downloading files from custom_extensions."""

    loaded: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)
    skipped: bool = False
    reason: str = ''
    loader_enabled: bool = False
    directory_fingerprint: str = ''


_REGISTRATION_KINDS = (
    'actions',
    'action_policies',
    'guards',
    'page_hooks',
    'pricing_policies',
    'promo_reward_policies',
    'referral_reward_policies',
    'key_lifecycle_hooks',
    'completion_handlers',
    'event_handlers',
    'task_handlers',
    'payment_providers',
    'callback_handlers',
    'command_handlers',
    'input_handlers',
    'user_access_guards',
    'schemas',
    'settings',
)

_LAST_LOAD_RESULT = CustomExtensionsLoadResult(skipped=True, reason='not_loaded')
_CURRENT_EXTENSION: ContextVar[str | None] = ContextVar('custom_extension_id', default=None)
_CURRENT_EXTENSION_BOT: ContextVar[Any | None] = ContextVar('custom_extension_bot', default=None)
_CURRENT_EXTENSION_TELEGRAM_ID: ContextVar[int | None] = ContextVar('custom_extension_telegram_id', default=None)
_CURRENT_EXTENSION_ACCOUNT_ID: ContextVar[int | None] = ContextVar('custom_extension_account_id', default=None)
_CURRENT_EXTENSION_INVOCATION_KIND: ContextVar[str | None] = ContextVar(
    'custom_extension_invocation_kind',
    default=None,
)
_EXTENSION_RUNTIME_BOT: Any | None = None
_EXTENSION_REGISTRATIONS: dict[str, dict[str, set[str]]] = {}


def register_guard(name: str, func: Callable) -> None:
    """Registers page/route guard extensions."""
    _ensure_extension_mutation_allowed('register_guard')
    guard_name = _require_extension_registry_name(name, 'guard')
    _register_page_guard(guard_name, _bind_extension_callable(func, invocation_kind='guard'))
    from bot.utils.page_flow import mark_page_flow_extension_owner

    extension_id = _CURRENT_EXTENSION.get()
    if extension_id is not None:
        mark_page_flow_extension_owner('guard', guard_name, extension_id)
    _record_registration('guards', guard_name)


def register_access_guard(name: str, func: Callable) -> None:
    """Registers access guard extensions for route/page transitions."""
    register_guard(name, func)


def register_user_access_guard(name: str, func: Callable, *, replace: bool = False) -> None:
    """Registers a global user-area access guard."""
    _ensure_extension_mutation_allowed('register_user_access_guard')
    from bot.utils.user_access import register_user_access_guard as _register_user_access_guard

    guard_name = _require_extension_registry_name(name, 'user access guard')
    _require_bool_option(replace, 'replace')
    _register_user_access_guard(
        guard_name,
        _bind_extension_callable(func, invocation_kind='guard'),
        replace=replace,
    )
    _record_registration('user_access_guards', guard_name)


def register_page_hook(name: str, func: Callable) -> None:
    """Registers the extension's before-render hook."""
    _ensure_extension_mutation_allowed('register_page_hook')
    hook_name = _require_extension_registry_name(name, 'page hook')
    _register_page_hook(hook_name, _bind_extension_callable(func, invocation_kind='page_hook'))
    from bot.utils.page_flow import mark_page_flow_extension_owner

    extension_id = _CURRENT_EXTENSION.get()
    if extension_id is not None:
        mark_page_flow_extension_owner('hook', hook_name, extension_id)
    _record_registration('page_hooks', hook_name)


def register_action_handler(action_value: str, callback_data: str, *, replace: bool = False) -> None:
    """Registers the extension's internal action as action_value -> callback_data."""
    _ensure_extension_mutation_allowed('register_action_handler')
    action_key = _require_text(action_value, 'action_value').strip()
    callback = _require_text(callback_data, 'callback_data').strip()
    _require_bool_option(replace, 'replace')
    if not action_key.startswith('cmd_ext_'):
        raise ValueError(_tr('custom_extensions.register_action_handler.1'))
    _register_action_handler(action_key, callback, replace=replace)
    _record_registration('actions', action_key)


def register_callback_handler(
    action_name: str,
    handler: Callable,
    *,
    replace: bool = False,
    bypass_user_access_guard: bool = False,
) -> str:
    """Registers the extension's declarative callback handler."""
    _ensure_extension_mutation_allowed('register_callback_handler')
    from bot.utils.extension_callbacks import register_extension_callback_handler

    extension_id = _require_current_extension()
    _require_bool_option(replace, 'replace')
    _require_bool_option(bypass_user_access_guard, 'bypass_user_access_guard')
    action_key = register_extension_callback_handler(
        extension_id,
        action_name,
        _bind_extension_callable(handler, invocation_kind='callback'),
        replace=replace,
        bypass_user_access_guard=bypass_user_access_guard,
    )
    _record_registration('callback_handlers', action_key)
    return action_key


def build_callback_data(action_name: str, payload: str | None = None) -> str:
    """Collects callback_data of the current extension into namespace `ext:`."""
    from bot.utils.extension_callbacks import build_extension_callback_data

    return build_extension_callback_data(_require_current_extension(), action_name, payload)


def register_command_handler(
    command: str,
    description: str,
    handler: Callable,
    *,
    replace: bool = False,
) -> str:
    """Registers the extension's Telegram bot command handler."""
    _ensure_extension_mutation_allowed('register_command_handler')
    from bot.utils.extension_commands import register_extension_command_handler

    extension_id = _require_current_extension()
    _require_bool_option(replace, 'replace')
    action_key = register_extension_command_handler(
        extension_id,
        command,
        description,
        _bind_extension_callable(handler, invocation_kind='command'),
        replace=replace,
    )
    _record_registration('command_handlers', action_key)
    return action_key


def register_input_handler(name: str, handler: Callable, *, replace: bool = False) -> str:
    """Register an owner-local handler for explicitly requested text input."""
    _ensure_extension_mutation_allowed('register_input_handler')
    from bot.utils.extension_inputs import register_extension_input_handler

    if not callable(handler):
        raise ValueError('input handler must be callable')
    key = register_extension_input_handler(
        _require_current_extension(), name,
        _bind_extension_callable(handler, invocation_kind='input_handler'),
        replace=replace,
    )
    _record_registration('input_handlers', key)
    return key


def register_action_policy(
    name: str,
    *,
    actions: list[str] | tuple[str, ...] | set[str],
    handler: Callable,
    replace: bool = False,
) -> None:
    """Register an extension-owned semantic action policy."""
    _ensure_extension_mutation_allowed('register_action_policy')
    from bot.utils.action_policy import register_action_policy as _register_action_policy

    extension_id = _require_current_extension()
    raw_name = _require_text(name, 'action policy name').strip()
    if raw_name.casefold().startswith(f'{extension_id}.'):
        policy_name = raw_name
    else:
        policy_name = f'{extension_id}.{raw_name}'
    _require_bool_option(replace, 'replace')
    _register_action_policy(
        extension_id,
        policy_name,
        actions=tuple(actions) if isinstance(actions, set) else actions,
        handler=_bind_extension_callable(handler, invocation_kind='action_policy'),
        replace=replace,
    )
    _record_registration('action_policies', policy_name)


def register_pricing_policy(
    name: str, func: Callable, *, replace: bool = False, mode: str = 'provider',
) -> None:
    """Registers the pricing policy of the extension."""
    _ensure_extension_mutation_allowed('register_pricing_policy')
    from bot.utils.policy_registry import register_pricing_policy as _register_pricing_policy

    policy_name = _require_extension_owned_registry_name(name, 'pricing policy')
    _require_bool_option(replace, 'replace')
    _register_pricing_policy(
        policy_name,
        _bind_extension_callable(func, invocation_kind='policy'),
        replace=replace,
        mode=mode,
    )
    _record_registration('pricing_policies', policy_name)


def register_promo_reward_policy(name: str, func: Callable, *, replace: bool = False) -> None:
    """Registers the promo reward policy of the extension."""
    _ensure_extension_mutation_allowed('register_promo_reward_policy')
    from bot.utils.policy_registry import register_promo_reward_policy as _register_promo_reward_policy

    policy_name = _require_extension_owned_registry_name(name, 'promo reward policy')
    _require_bool_option(replace, 'replace')
    _register_promo_reward_policy(
        policy_name,
        _bind_extension_callable(func, invocation_kind='policy'),
        replace=replace,
    )
    _record_registration('promo_reward_policies', policy_name)


def register_referral_reward_policy(name: str, func: Callable, *, replace: bool = False) -> None:
    """Registers the extension's referral reward policy."""
    _ensure_extension_mutation_allowed('register_referral_reward_policy')
    from bot.utils.policy_registry import register_referral_reward_policy as _register_referral_reward_policy

    policy_name = _require_extension_owned_registry_name(name, 'referral reward policy')
    _require_bool_option(replace, 'replace')
    _register_referral_reward_policy(
        policy_name,
        _bind_extension_callable(func, invocation_kind='policy'),
        replace=replace,
    )
    _record_registration('referral_reward_policies', policy_name)


def register_key_lifecycle_hook(
    name: str,
    func: Callable,
    *,
    events: list[str] | tuple[str, ...] | set[str] | None = None,
    replace: bool = False,
) -> None:
    """Registers the extension's key lifecycle hook."""
    _ensure_extension_mutation_allowed('register_key_lifecycle_hook')
    from bot.utils.lifecycle_registry import register_key_lifecycle_hook as _register_key_lifecycle_hook

    hook_name = _require_extension_owned_registry_name(name, 'key lifecycle hook')
    _require_bool_option(replace, 'replace')
    _register_key_lifecycle_hook(
        hook_name,
        _bind_extension_callable(func, invocation_kind='lifecycle_hook'),
        events=events,
        replace=replace,
    )
    _record_registration('key_lifecycle_hooks', hook_name)


def register_payment_completion_handler(
    name: str,
    handler: Callable,
    *,
    replace: bool = False,
) -> str:
    """Register an extension-owned durable PaymentIntent completion handler."""
    _ensure_extension_mutation_allowed('register_payment_completion_handler')
    from bot.utils.extension_completion_registry import (
        register_extension_completion_handler,
    )

    extension_id = _require_current_extension()
    _require_bool_option(replace, 'replace')
    key = register_extension_completion_handler(
        extension_id,
        name,
        _bind_extension_callable(handler, invocation_kind='completion_handler'),
        replace=replace,
    )
    _record_registration('completion_handlers', key)
    return key


def register_event_handler(
    name: str, *, events, handler: Callable, replace: bool = False,
) -> str:
    """Subscribe an owner-local handler to committed core events."""
    _ensure_extension_mutation_allowed('register_event_handler')
    from bot.utils.extension_event_registry import register_extension_event_handler

    key = register_extension_event_handler(
        _require_current_extension(), name, events=events,
        handler=_bind_extension_callable(handler, invocation_kind='event_handler'),
        replace=replace,
    )
    _record_registration('event_handlers', key)
    return key


def register_task_handler(name: str, handler: Callable, *, replace: bool = False) -> str:
    """Register an owner-local callable for durable one-off invocations."""
    _ensure_extension_mutation_allowed('register_task_handler')
    if not callable(handler):
        raise ValueError('handler must be callable')
    from bot.utils.extension_task_registry import register_extension_task_handler

    key = register_extension_task_handler(
        _require_current_extension(), name,
        handler=_bind_extension_callable(handler, invocation_kind='task_handler'),
        replace=replace,
    )
    _record_registration('task_handlers', key)
    return key


def register_payment_provider(
    provider_id: str,
    *,
    create_payment: Callable,
    check_payment: Callable,
    webhook_handler: Callable | None = None,
    webhook_secret: str | None = None,
    title: str | None = None,
    label: str | None = None,
    currency: str = 'RUB',
    minimum_amount_minor: int | None = None,
    minimum_amount_cents: int = 0,
    is_enabled=True,
    auto_check_interval_seconds: int | None = 300,
    supported_purposes: list[str] | tuple[str, ...] | set[str] | frozenset[str] | None = None,
    channel: str = 'all',
    metadata: dict | None = None,
    replace: bool = False,
) -> None:
    """Registers a custom payment provider extension."""
    _ensure_extension_mutation_allowed('register_payment_provider')
    from bot.utils.payment_provider_registry import register_payment_provider as _register_payment_provider

    provider_key = _require_extension_payment_provider_id(provider_id)
    _require_bool_option(replace, 'replace')
    provider = _register_payment_provider(
        provider_key,
        create_payment=_bind_extension_callable(create_payment, invocation_kind='payment_provider'),
        check_payment=_bind_extension_callable(check_payment, invocation_kind='payment_provider'),
        webhook_handler=(
            _bind_extension_callable(webhook_handler, invocation_kind='payment_provider', bind_user=False)
            if webhook_handler is not None
            else None
        ),
        webhook_secret=webhook_secret,
        title=title,
        label=label,
        currency=currency,
        minimum_amount_minor=minimum_amount_minor,
        minimum_amount_cents=minimum_amount_cents,
        is_enabled=(
            _bind_extension_callable(is_enabled, invocation_kind='payment_provider')
            if callable(is_enabled)
            else is_enabled
        ),
        auto_check_interval_seconds=auto_check_interval_seconds,
        supported_purposes=supported_purposes,
        channel=channel,
        metadata=metadata,
        replace=replace,
    )
    provider._extension_id = _require_current_extension()
    _record_registration('payment_providers', provider.provider_id)


def register_extension_schema(extension_id: str, migrations: list[dict]) -> None:
    """Registers and applies the declarative schema of extension tables."""
    _ensure_extension_mutation_allowed('register_extension_schema')
    from database.requests import register_extension_schema as db_register_extension_schema

    ext_id = _require_current_extension_namespace(extension_id)
    db_register_extension_schema(ext_id, migrations)
    _record_registration('schemas', ext_id)


def get_extension_storage(extension_id: str):
    """Returns the extension's namespaced storage/repository API."""
    from database.requests import get_extension_storage as db_get_extension_storage

    return db_get_extension_storage(_require_current_extension_namespace(extension_id))


def get_database():
    """Return managed SQL access to the database and the shared ext_* area."""
    from database.extension_sql import ExtensionDatabase
    _require_current_extension()
    return ExtensionDatabase()


def get_bot():
    """Return borrowed aiogram access to the currently bound application bot."""
    from bot.utils.extension_telegram import ExtensionBot
    _require_current_extension()
    bot = _get_current_extension_bot()
    if bot is None:
        raise RuntimeError('get_bot requires a bound bot runtime')
    return ExtensionBot(bot)


def list_panels():
    """List saved panel connections without credentials."""
    from bot.utils.extension_panels import list_panels as list_connections
    _require_current_extension()
    return list_connections()


def get_panel_client(server_id: int):
    """Borrow an authorized panel client without making a network request."""
    from bot.utils.extension_panels import ExtensionPanelClient
    _require_current_extension()
    return ExtensionPanelClient(server_id)


def register_extension_settings(fields: list[dict]) -> list[dict]:
    """Registers admin-editable settings for the current extension."""
    _ensure_extension_mutation_allowed('register_extension_settings')
    from bot.utils.extension_settings import register_extension_settings as _register_extension_settings

    extension_id = _require_current_extension()
    normalized = _register_extension_settings(extension_id, fields)
    _record_registration('settings', extension_id)
    return normalized


def get_extension_config() -> dict[str, Any]:
    """Returns validated settings values for the current extension."""
    from bot.utils.extension_settings import get_extension_config as _get_extension_config

    return _get_extension_config(_require_current_extension())


def get_core_api():
    """Returns the limited core facade for the current extension."""
    from bot.utils.extension_core import ExtensionCoreAPI

    return ExtensionCoreAPI(_require_current_extension())


def is_custom_extensions_enabled() -> bool:
    """Returns whether loading custom extensions is enabled."""
    from database.requests import get_setting

    return _as_bool(get_setting(CUSTOM_EXTENSIONS_ENABLED_SETTING, '0'))


def load_custom_extensions(
    extensions_dir: str | Path | None = None,
    *,
    enabled: bool | None = None,
) -> CustomExtensionsLoadResult:
    """Loads extensions from the gitignored folder if they are explicitly enabled."""
    _ensure_extension_mutation_allowed('load_custom_extensions')
    global _LAST_LOAD_RESULT

    if enabled is None:
        enabled = is_custom_extensions_enabled()
    from core.extensions.registry import load_manifests, persist_module
    load_manifests()
    base_dir = Path(extensions_dir) if extensions_dir is not None else CUSTOM_EXTENSIONS_DIR
    result = CustomExtensionsLoadResult(
        loader_enabled=bool(enabled),
        directory_fingerprint=_extension_directory_fingerprint(base_dir),
    )
    if not enabled:
        result.skipped = True
        result.reason = 'disabled'
        _LAST_LOAD_RESULT = result
        return result

    if not base_dir.exists():
        result.skipped = True
        result.reason = 'directory_missing'
        _LAST_LOAD_RESULT = result
        return result
    if not base_dir.is_dir():
        result.skipped = True
        result.reason = 'not_directory'
        _LAST_LOAD_RESULT = result
        return result

    for path in sorted(base_dir.glob('*.py')):
        if path.name.startswith('_'):
            continue
        if not _EXTENSION_FILENAME_RE.fullmatch(path.name):
            result.failed[path.name] = 'invalid_filename'
            logger.warning("Расширение %s пропущено: имя файла не соответствует API", path.name)
            continue

        extension_id = path.stem
        registry_snapshot = _snapshot_runtime_registries()
        previous_registrations = _clone_extension_registrations(
            _EXTENSION_REGISTRATIONS.get(extension_id)
        )
        extension_token = _CURRENT_EXTENSION.set(extension_id)
        try:
            _remove_extension_runtime_registrations(extension_id)
            _EXTENSION_REGISTRATIONS.pop(extension_id, None)
            _load_extension_module(path)
            persist_module(extension_id)
        except Exception as e:
            _restore_runtime_registries(registry_snapshot)
            if previous_registrations is not None:
                _EXTENSION_REGISTRATIONS[extension_id] = previous_registrations
            else:
                _EXTENSION_REGISTRATIONS.pop(extension_id, None)
            result.failed[path.name] = str(e)
            logger.exception("Ошибка загрузки расширения %s: %s", path.name, e)
            continue
        finally:
            _CURRENT_EXTENSION.reset(extension_token)

        result.loaded.append(extension_id)

    _LAST_LOAD_RESULT = result
    return result


def get_custom_extensions_diagnostics(
    extensions_dir: str | Path | None = None,
    *,
    enabled: bool | None = None,
) -> dict[str, Any]:
    """Returns a read-only snapshot for admin diagnostics of extensions."""
    from core.payment_provider_specs import PAYMENT_CHANNELS
    from bot.services.payment_provider_adapters import provider_channels
    from database.requests import get_page_classification_diagnostics, get_setting
    from core.extensions.registry import inspect_modules
    from bot.utils.extension_inputs import input_capabilities
    from database.extension_sql_access import sql_capabilities
    from bot.utils.extension_telegram import telegram_capabilities
    from bot.utils.extension_panels import panel_capabilities

    configured_value = get_setting(CUSTOM_EXTENSIONS_ENABLED_SETTING, '0')
    if enabled is None:
        enabled = _as_bool(configured_value)

    base_dir = Path(extensions_dir) if extensions_dir is not None else CUSTOM_EXTENSIONS_DIR
    directory_status = _extension_directory_status(base_dir)
    files = _scan_extension_files(base_dir) if directory_status == 'ok' else []
    current_fingerprint = _extension_directory_fingerprint(base_dir)
    configured_enabled = bool(enabled)
    runtime_loader_enabled = bool(_LAST_LOAD_RESULT.loader_enabled)
    restart_required = configured_enabled != runtime_loader_enabled
    if configured_enabled and (
        current_fingerprint != _LAST_LOAD_RESULT.directory_fingerprint
    ):
        restart_required = True
    from bot.utils.extension_settings import get_all_extension_settings
    from bot.utils.page_flow import get_page_flow_runtime_diagnostics
    from bot.utils.extension_event_registry import CORE_EVENT_NAMES, EXTENSION_EVENT_HANDLERS
    from bot.utils.extension_task_registry import EXTENSION_TASK_HANDLERS
    from database.requests import get_core_event_diagnostics, get_extension_task_diagnostics

    try:
        event_deliveries = get_core_event_diagnostics()
    except sqlite3.Error:
        event_deliveries = {'totals': {}, 'handlers': [], 'issues': [], 'status': 'unavailable'}

    try:
        scheduled_tasks = get_extension_task_diagnostics()
    except sqlite3.Error:
        scheduled_tasks = {'totals': {}, 'handlers': [], 'issues': [], 'status': 'unavailable'}

    try:
        page_classification = get_page_classification_diagnostics(limit=8)
        page_classification['status'] = 'ok'
    except sqlite3.Error as exc:
        page_classification = {
            'status': 'unavailable',
            'reason': str(exc),
            'counts': {
                'core': 0,
                'custom': 0,
                'legacy_custom': 0,
                'unknown': 0,
            },
            'legacy': [],
            'legacy_total': 0,
            'unknown': [],
            'unknown_total': 0,
            'limit': 8,
        }

    return {
        'enabled': configured_enabled,
        'user_registration_before_guards': True,
        'configured_value': configured_value,
        'configured_enabled': configured_enabled,
        'runtime_loader_enabled': runtime_loader_enabled,
        'restart_required': restart_required,
        'directory': str(base_dir),
        'directory_status': directory_status,
        'files': files,
        'last_load': _load_result_to_dict(_LAST_LOAD_RESULT),
        'registrations': _registrations_snapshot(),
        'registry_totals': _registry_totals(),
        'page_flow_runtime': get_page_flow_runtime_diagnostics(),
        'page_classification': page_classification,
        'settings': get_all_extension_settings(),
        'core_events': {
            'catalog': list(CORE_EVENT_NAMES),
            'subscriptions': [
                {key: item[key] for key in ('extension_id', 'handler_name', 'events')}
                for item in list(EXTENSION_EVENT_HANDLERS.values())[:100]
            ],
            'deliveries': event_deliveries,
        },
        'scheduled_tasks': {
            'registrations': [
                {key: item[key] for key in ('extension_id', 'handler_name')}
                for item in list(EXTENSION_TASK_HANDLERS.values())[:100]
            ],
            'jobs': scheduled_tasks,
        },
        'task_capabilities': {
            'contract_version': 1,
            'methods': ['schedule_task'],
            'scheduling_modes': ['delay_seconds', 'run_at'],
            'delivery_policy': 'at_least_once',
        },
        'account_capabilities': {
            'contract_version': 2,
            'methods': ['import_subscription', 'issue_key', 'renew_key', 'attach_server_to_key'],
            'key_grants': {'terms': ['tariff_id', 'custom_terms'], 'owner': 'current_account',
                           'idempotency': 'permanent_extension_receipt', 'reason_required': True,
                           'server_selection': 'explicit_or_single', 'access_status': ['pending', 'ready', 'unavailable']},
            'owner': 'user_id',
            'telegram_id': 'optional',
            'sources': ['telegram', 'mini_app', 'site', 'system'],
            'current_user_versions': [1, 2],
            'event_versions': [1, 2],
            'legacy_numeric_selectors': 'telegram_id',
            'missing_telegram_delivery': 'not_sent',
            'credentials_access': 'core_only',
        },
        'shared_modules': {'contract_version': 1, 'modules': inspect_modules(),
            'operation_kinds': ['query', 'command'], 'schema_formats': ['legacy', 'pydantic'],
            'command_status': True, 'command_result_retention_days': 30,
            'file_api': {'max_bytes': 20 * 1024 * 1024, 'temporary_retention_days': 7,
                'methods': ['get_uploaded_file', 'read_uploaded_file', 'save_uploaded_file'],
                'support_attachments': True, 'persistent_files_in_backups': False},
            'webhook_api': {'registration': 'register_webhook', 'identity': 'saved_server_reference',
                'binding': 'bind_webhook_reference', 'delivery': 'existing_extension_tasks'}},
        'messaging_capabilities': {
            'contract_version': 1,
            'methods': ['send_user_page', 'send_current_user_page'],
            'recipient': 'explicit_or_current_user',
            'delivery_policy': 'single_attempt',
        },
        'input_capabilities': input_capabilities(),
        'sql_capabilities': sql_capabilities(),
        'telegram_capabilities': telegram_capabilities(),
        'panel_capabilities': panel_capabilities(),
        'finance_capabilities': {
            'contract_version': 1,
            'provider_channels': {'values': list(PAYMENT_CHANNELS), 'providers': provider_channels()},
            'payment_read_access': 'installation', 'promo_management_access': 'installation',
            'pricing_modes': ['provider', 'base'],
            'methods': [
                'get_payment', 'list_user_payments', 'get_user_payment_summary',
                'get_promo_code', 'list_promo_codes', 'check_promo_code', 'create_promo_code',
                'update_promo_code', 'set_promo_code_active', 'activate_promo_code',
                'clear_active_promo_code', 'preview_payment_price', 'recheck_payment',
                'create_quote', 'prepare_order', 'start_order', 'get_order_status',
            ],
            'automatic_orders': {'owner': 'current_account', 'terms': ['tariff_id', 'custom_terms'],
                                 'price_unit': 'base_currency_minor', 'saved_card_debit': False,
                                 'ambiguous_create': 'provider_specific'},
        },
    }


def validate_custom_extension_file(
    path: str | Path, *, declarations: dict[tuple[str, str], list[str]] | None = None,
) -> dict[str, Any]:
    """Statically checks one extension file without registering runtime points."""
    extension_path = Path(path)
    try:
        if not extension_path.is_file():
            raise ValueError('not_file')
        if not _EXTENSION_FILENAME_RE.fullmatch(extension_path.name):
            raise ValueError('invalid_filename')
        tree = _validate_extension_source(extension_path)
        _validate_static_extension_declarations(tree, extension_path.stem)
        if declarations is not None:
            for binding in _page_declarations(tree):
                declarations.setdefault(binding, []).append(extension_path.name)
    except Exception as exc:
        return {
            'file': extension_path.name,
            'ok': False,
            'error': str(exc),
        }
    return {
        'file': extension_path.name,
        'ok': True,
        'error': '',
    }


def validate_custom_extensions_dir(extensions_dir: str | Path | None = None) -> dict[str, Any]:
    """Statically checks the extension directory without downloading files."""
    base_dir = Path(extensions_dir) if extensions_dir is not None else CUSTOM_EXTENSIONS_DIR
    directory_status = _extension_directory_status(base_dir)
    if directory_status != 'ok':
        return {
            'ok': False,
            'directory': str(base_dir),
            'directory_status': directory_status,
            'files': [],
        }
    files = [validate_custom_extension_file(path) for path in sorted(base_dir.glob('*.py')) if not path.name.startswith('_')]
    return {
        'ok': all(item['ok'] for item in files),
        'directory': str(base_dir),
        'directory_status': directory_status,
        'files': files,
    }


def _load_extension_module(path: Path) -> ModuleType:
    _validate_extension_source(path)

    module_name = f"_custom_extensions_{path.stem}_{abs(hash(path.resolve()))}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(_tr('custom_extensions.load_extension_module.1', p0=f'{path.name}'))

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        # An explicit reload must use current source even when an old timestamp
        # .pyc matches a same-size edit within the filesystem's timestamp window.
        exec(compile(path.read_bytes(), str(path), 'exec', dont_inherit=True), module.__dict__)
    except Exception:
        sys.modules.pop(module_name, None)
        raise
    return module


def _validate_extension_source(path: Path) -> ast.Module:
    """Rejects standard attempts to bypass the public extension API through direct access to the database."""
    source = path.read_text(encoding='utf-8')
    tree = ast.parse(source, filename=str(path))
    dynamic_import_names = {'__import__', 'import_module'}
    dynamic_code_names = set(_BLOCKED_DYNAMIC_CODE_CALLS)
    builtins_names = {'__builtins__'}
    introspection_names = set(_BLOCKED_INTROSPECTION_CALLS)
    getattr_names = set(_GETATTR_CALLS)
    dunder_getattribute_names = set(_DUNDER_GETATTRIBUTE_CALLS)
    constant_string_names: dict[str, str] = {}
    public_custom_extensions_aliases: dict[str, str] = {}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == 'builtins':
                    builtins_names.add(alias.asname or alias.name)
                if _is_public_custom_extensions_import(alias.name):
                    if not alias.asname:
                        raise ValueError(
                            _tr('custom_extensions.validate_extension_source.1')
                        )
                    public_custom_extensions_aliases[alias.asname] = alias.name
                    continue
                _raise_if_blocked_import(alias.name)
            continue

        if isinstance(node, ast.ImportFrom):
            public_from_bot_utils = _is_allowed_public_custom_extensions_import_from(node)
            public_from_api_module = _is_public_custom_extensions_import_from(node)
            if not public_from_bot_utils and not public_from_api_module:
                _raise_if_blocked_import(node.module or '')
            for alias in node.names:
                if public_from_api_module:
                    _raise_if_private_custom_extensions_api_name(alias.name, api_module=node.module)
                _raise_if_blocked_import(f"{node.module or ''}.{alias.name}")
                if public_from_bot_utils and alias.name == 'custom_extensions':
                    public_custom_extensions_aliases[alias.asname or alias.name] = 'bot.utils.custom_extensions'
            _collect_dynamic_import_aliases(node, dynamic_import_names)
            _collect_dynamic_code_aliases(node, dynamic_code_names)
            _collect_introspection_aliases(node, introspection_names)
            _collect_getattr_aliases(node, getattr_names)
            continue

        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            _collect_constant_string_assignment_aliases(node, constant_string_names)
            _collect_dynamic_import_assignment_aliases(
                node,
                dynamic_import_names,
                constant_string_names,
            )
            _collect_dynamic_code_assignment_aliases(
                node,
                dynamic_code_names,
                constant_string_names,
                builtins_names,
            )
            _collect_introspection_assignment_aliases(
                node,
                introspection_names,
                constant_string_names,
            )
            _collect_getattr_assignment_aliases(
                node,
                getattr_names,
                constant_string_names,
            )
            _collect_dunder_getattribute_assignment_aliases(
                node,
                dunder_getattribute_names,
                getattr_names,
                constant_string_names,
            )
            continue

        if (
            isinstance(node, ast.Call)
            and _is_custom_extensions_dynamic_import(
                node,
                dynamic_import_names,
                constant_string_names,
            )
        ):
            raise ValueError(
                _tr('custom_extensions.validate_extension_source.2')
            )
        if (
            isinstance(node, ast.Call)
            and _is_blocked_dynamic_import(node, dynamic_import_names, constant_string_names)
        ):
            _raise_if_blocked_import('database')
        if (
            isinstance(node, ast.Attribute)
            and _is_public_custom_extensions_alias(node.value, public_custom_extensions_aliases)
        ):
            _raise_if_private_custom_extensions_api_name(node.attr, api_module=public_custom_extensions_aliases[node.value.id])
        if (
            isinstance(node, ast.Call)
            and _is_blocked_custom_extensions_getattr(
                node,
                public_custom_extensions_aliases,
                getattr_names,
                constant_string_names,
            )
        ):
            raise ValueError(_tr('custom_extensions.validate_extension_source.3'))
        if (
            isinstance(node, ast.Call)
            and _is_blocked_custom_extensions_dunder_getattribute(
                node,
                public_custom_extensions_aliases,
                dunder_getattribute_names,
                constant_string_names,
            )
        ):
            raise ValueError(_tr('custom_extensions.validate_extension_source.4'))
        if (
            isinstance(node, ast.Call)
            and _is_blocked_custom_extensions_introspection(
                node,
                public_custom_extensions_aliases,
                introspection_names,
                constant_string_names,
            )
        ):
            raise ValueError(_tr('custom_extensions.validate_extension_source.4'))
        if (
            isinstance(node, ast.Call)
            and _is_blocked_dynamic_code_call(node, dynamic_code_names, constant_string_names, builtins_names)
        ):
            raise ValueError(
                _tr('custom_extensions.validate_extension_source.5')
            )
    return tree


def _page_declarations(tree: ast.Module) -> list[tuple[str, str]]:
    """Recognize direct module-level registrations from the public imports only."""
    kinds = {'register_action_handler': 'action', 'register_guard': 'guard',
             'register_access_guard': 'guard', 'register_page_hook': 'hook'}
    names: dict[str, str] = {}
    modules: set[str] = set()
    constants: dict[str, str] = {}
    result = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.level == 0:
            for alias in node.names:
                local = alias.asname or alias.name
                if _is_public_custom_extensions_import_from(node) and alias.name in kinds:
                    names[local] = alias.name
                elif _is_allowed_public_custom_extensions_import_from(node):
                    modules.add(local)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if _is_public_custom_extensions_import(alias.name):
                    modules.add(alias.asname or alias.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            _collect_constant_string_assignment_aliases(node, constants)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            func = call.func
            name = names.get(func.id) if isinstance(func, ast.Name) else None
            if isinstance(func, ast.Attribute) and ast.unparse(func.value) in modules:
                name = func.attr
            if name not in kinds:
                continue
            kind = kinds[name]
            key = 'action_value' if kind == 'action' else 'name'
            arg = call.args[0] if call.args else next((kw.value for kw in call.keywords if kw.arg == key), None)
            value = _resolve_static_string(arg, constants) if arg is not None else None
            if value:
                result.append((kind, value.strip() if kind == 'action' else value.strip().casefold()))
    return result


def inspect_page_declarations() -> dict[tuple[str, str], list[str]]:
    """Index checked candidates for one request without importing extensions."""
    declarations: dict[tuple[str, str], list[str]] = {}
    for path in sorted(CUSTOM_EXTENSIONS_DIR.glob('*.py')):
        if _EXTENSION_FILENAME_RE.fullmatch(path.name):
            validate_custom_extension_file(path, declarations=declarations)
    return declarations


def extension_registration_hint(filename: str) -> str:
    """Report known loader facts, without assuming that a future import will succeed."""
    if not is_custom_extensions_enabled():
        return 'Extension loader is disabled. Check activation and restart the bot after enabling.'
    if filename in _LAST_LOAD_RESULT.failed:
        return 'Last load failed. Inspect extensions, fix the failure and restart.'
    if (not _LAST_LOAD_RESULT.loader_enabled
            or _LAST_LOAD_RESULT.directory_fingerprint != _extension_directory_fingerprint(CUSTOM_EXTENSIONS_DIR)):
        return 'Loader or directory changed. Restart the bot and inspect registrations.'
    return 'Inspect extension registrations. The declaration is not registered at runtime.'


def _validate_static_extension_declarations(tree: ast.AST, extension_id: str) -> None:
    """Checks obvious static public API calls without executing extension code."""
    from bot.utils.action_registry import normalize_callback_data
    from bot.utils.action_policy import normalize_action_policy_actions
    from bot.utils.extension_callbacks import normalize_extension_action_name
    from bot.utils.extension_commands import normalize_extension_command, normalize_extension_command_description
    from bot.utils.extension_settings import normalize_extension_settings_fields
    from database.db_extensions import normalize_extension_id, validate_extension_schema_migrations

    expected_extension_id = normalize_extension_id(extension_id)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func_name = _static_call_name(node.func)
        if func_name == 'register_callback_handler' and node.args:
            action_name = _literal_string_arg(node.args[0])
            if action_name is not None:
                normalize_extension_action_name(action_name)
        elif func_name == 'register_action_policy':
            for keyword in node.keywords:
                if keyword.arg != 'actions':
                    continue
                actions = _literal_value_arg(keyword.value)
                if actions is not None:
                    normalize_action_policy_actions(actions)
                break
        elif func_name in {'register_task_handler', 'register_input_handler'}:
            from bot.utils.action_origin_context import normalize_completion_handler_name

            name = _literal_string_arg(node.args[0]) if node.args else _literal_keyword_string_arg(node, 'name')
            if name is not None:
                normalize_completion_handler_name(name)
        elif func_name == 'register_command_handler':
            command = _literal_string_arg(node.args[0]) if node.args else None
            if command is None:
                command = _literal_keyword_string_arg(node, 'command')
            if command is not None:
                normalized_command = normalize_extension_command(command)
                if normalized_command in {'start', 'id', 'help', 'support', 'buy', 'mykeys', 'my_keys'}:
                    raise ValueError(f"extension command '/{normalized_command}' is reserved by the core")
            description = None
            if len(node.args) >= 2:
                description = _literal_string_arg(node.args[1])
            if description is None:
                description = _literal_keyword_string_arg(node, 'description')
            if description is not None:
                normalize_extension_command_description(description)
        elif func_name == 'register_action_handler' and node.args:
            action_value = _literal_string_arg(node.args[0])
            if action_value is not None and not action_value.strip().startswith('cmd_ext_'):
                raise ValueError(_tr('custom_extensions.register_action_handler.1'))
            if len(node.args) >= 2:
                callback_data = _literal_string_arg(node.args[1])
                if callback_data is not None:
                    normalize_callback_data(callback_data, 'callback_data')
        elif func_name in {'register_extension_schema', 'register_storage_schema'}:
            offset = int(func_name == 'register_extension_schema')
            if offset:
                schema_extension_id = (_literal_string_arg(node.args[0]) if node.args
                                       else _literal_keyword_string_arg(node, 'extension_id'))
                if schema_extension_id is not None and normalize_extension_id(schema_extension_id) != expected_extension_id:
                    raise ValueError(_tr('custom_extensions.validate_static_extension_declarations.1'))
            declaration = node.args[offset] if len(node.args) > offset else next(
                (keyword.value for keyword in node.keywords if keyword.arg == 'migrations'), None)
            migrations = _literal_value_arg(declaration) if declaration is not None else None
            if migrations is not None:
                validate_extension_schema_migrations(expected_extension_id, migrations)
        elif func_name == 'register_extension_settings' and node.args:
            fields = _literal_value_arg(node.args[0])
            if fields is not None:
                normalize_extension_settings_fields(fields)


def _static_call_name(func: ast.AST) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ''


def _literal_string_arg(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _literal_keyword_string_arg(node: ast.Call, name: str) -> str | None:
    for keyword in node.keywords:
        if keyword.arg == name:
            return _literal_string_arg(keyword.value)
    return None


def _literal_value_arg(node: ast.AST) -> Any | None:
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return None


def _raise_if_blocked_import(module_name: str) -> None:
    if _is_blocked_import_module(module_name):
        raise ValueError(
            _tr('custom_extensions.raise_if_blocked_import.1')
        )


def _is_allowed_public_custom_extensions_import_from(node: ast.ImportFrom) -> bool:
    return (
        str(node.module or '').casefold() == 'bot.utils'
        and bool(node.names)
        and all(alias.name == 'custom_extensions' for alias in node.names)
    )


def _is_public_custom_extensions_import(module_name: str) -> bool:
    return str(module_name or '').strip().casefold() in {'bot.utils.custom_extensions', 'core.extensions.api'}


def _is_public_custom_extensions_import_from(node: ast.ImportFrom) -> bool:
    return str(node.module or '').casefold() in {'bot.utils.custom_extensions', 'core.extensions.api'}


def _raise_if_private_custom_extensions_api_name(name: str, *, api_module='bot.utils.custom_extensions') -> None:
    names = _PUBLIC_CUSTOM_EXTENSIONS_API
    if api_module == 'core.extensions.api':
        from core.extensions.api import __all__ as names
    if name == '*' or name not in names:
        raise ValueError(_tr('custom_extensions.validate_extension_source.3'))


def _is_public_custom_extensions_alias(node: ast.AST, aliases: set[str]) -> bool:
    return isinstance(node, ast.Name) and node.id in aliases


def _is_blocked_custom_extensions_getattr(
    node: ast.Call,
    aliases: set[str],
    getattr_names: set[str],
    constant_string_names: dict[str, str],
) -> bool:
    if not _is_getattr_reference(node.func, getattr_names, constant_string_names) or len(node.args) < 2:
        return False
    if not _is_public_custom_extensions_alias(node.args[0], aliases):
        return False
    attr_name = _resolve_static_string(node.args[1], constant_string_names)
    return attr_name not in _PUBLIC_CUSTOM_EXTENSIONS_API


def _is_blocked_custom_extensions_dunder_getattribute(
    node: ast.Call,
    aliases: set[str],
    dunder_getattribute_names: set[str],
    constant_string_names: dict[str, str],
) -> bool:
    if not node.args or not _is_public_custom_extensions_alias(node.args[0], aliases):
        return False
    if isinstance(node.func, ast.Attribute):
        return node.func.attr in _DUNDER_GETATTRIBUTE_CALLS
    if isinstance(node.func, ast.Name):
        return node.func.id in dunder_getattribute_names
    if isinstance(node.func, ast.Subscript):
        return _is_subscript_dunder_getattribute_reference(node.func, constant_string_names)
    return False


def _is_blocked_custom_extensions_introspection(
    node: ast.Call,
    aliases: set[str],
    introspection_names: set[str],
    constant_string_names: dict[str, str],
) -> bool:
    if not _is_introspection_reference(node.func, introspection_names, constant_string_names):
        return False
    return bool(node.args) and _is_public_custom_extensions_alias(node.args[0], aliases)


def _collect_dynamic_import_aliases(node: ast.ImportFrom, names: set[str]) -> None:
    module_name = str(node.module or '')
    if module_name == 'importlib':
        for alias in node.names:
            if alias.name == 'import_module':
                names.add(alias.asname or alias.name)
    if module_name == 'builtins':
        for alias in node.names:
            if alias.name == '__import__':
                names.add(alias.asname or alias.name)


def _collect_dynamic_code_aliases(node: ast.ImportFrom, names: set[str]) -> None:
    module_name = str(node.module or '')
    if module_name != 'builtins':
        return
    for alias in node.names:
        if alias.name in _BLOCKED_DYNAMIC_CODE_CALLS:
            names.add(alias.asname or alias.name)


def _collect_introspection_aliases(node: ast.ImportFrom, names: set[str]) -> None:
    module_name = str(node.module or '')
    if module_name != 'builtins':
        return
    for alias in node.names:
        if alias.name in _BLOCKED_INTROSPECTION_CALLS:
            names.add(alias.asname or alias.name)


def _collect_getattr_aliases(node: ast.ImportFrom, names: set[str]) -> None:
    module_name = str(node.module or '')
    if module_name != 'builtins':
        return
    for alias in node.names:
        if alias.name in _GETATTR_CALLS:
            names.add(alias.asname or alias.name)


def _collect_dynamic_import_assignment_aliases(
    node: ast.Assign | ast.AnnAssign,
    names: set[str],
    constant_string_names: dict[str, str],
) -> None:
    value = node.value
    if value is None or not _is_dynamic_import_reference(value, names, constant_string_names):
        return

    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        if isinstance(target, ast.Name):
            names.add(target.id)


def _collect_dynamic_code_assignment_aliases(
    node: ast.Assign | ast.AnnAssign,
    names: set[str],
    constant_string_names: dict[str, str],
    builtins_names: set[str],
) -> None:
    """Track simple aliases of builtin namespaces and prohibited callables."""
    value = node.value
    if _is_builtins_reference(value, builtins_names):
        aliases = builtins_names
    elif value is not None and _is_dynamic_code_reference(
        value, names, constant_string_names, builtins_names=builtins_names,
    ):
        aliases = names
    else:
        return

    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        if isinstance(target, ast.Name):
            aliases.add(target.id)


def _collect_introspection_assignment_aliases(
    node: ast.Assign | ast.AnnAssign,
    names: set[str],
    constant_string_names: dict[str, str],
) -> None:
    value = node.value
    if value is None or not _is_introspection_reference(value, names, constant_string_names):
        return

    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        if isinstance(target, ast.Name):
            names.add(target.id)


def _collect_getattr_assignment_aliases(
    node: ast.Assign | ast.AnnAssign,
    names: set[str],
    constant_string_names: dict[str, str],
) -> None:
    value = node.value
    if value is None or not _is_getattr_reference(value, names, constant_string_names):
        return

    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        if isinstance(target, ast.Name):
            names.add(target.id)


def _collect_dunder_getattribute_assignment_aliases(
    node: ast.Assign | ast.AnnAssign,
    names: set[str],
    getattr_names: set[str],
    constant_string_names: dict[str, str],
) -> None:
    value = node.value
    if value is None or not _is_dunder_getattribute_reference(
        value,
        names,
        getattr_names,
        constant_string_names,
    ):
        return

    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        if isinstance(target, ast.Name):
            names.add(target.id)


def _collect_constant_string_assignment_aliases(
    node: ast.Assign | ast.AnnAssign,
    names: dict[str, str],
) -> None:
    value = node.value
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        resolved_value = value.value
    elif isinstance(value, ast.Name) and value.id in names:
        resolved_value = names[value.id]
    else:
        resolved_value = None

    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        if not isinstance(target, ast.Name):
            continue
        if resolved_value is None:
            names.pop(target.id, None)
        else:
            names[target.id] = resolved_value


def _is_dynamic_import_reference(
    node: ast.AST,
    dynamic_import_names: set[str],
    constant_string_names: dict[str, str] | None = None,
) -> bool:
    if isinstance(node, ast.Name):
        return node.id in dynamic_import_names
    if isinstance(node, ast.Attribute):
        return node.attr in {'import_module', '__import__'}
    if isinstance(node, ast.Subscript):
        return _is_subscript_dynamic_import_reference(node, constant_string_names or {})
    if isinstance(node, ast.Call):
        return _is_getattr_dynamic_import_reference(node, constant_string_names or {})
    return False


def _is_dynamic_code_reference(
    node: ast.AST,
    dynamic_code_names: set[str],
    constant_string_names: dict[str, str] | None = None,
    *,
    builtins_names: set[str],
) -> bool:
    if isinstance(node, ast.Name):
        return node.id in dynamic_code_names
    if isinstance(node, ast.Attribute):
        return node.attr in _BLOCKED_DYNAMIC_CODE_CALLS and _is_builtins_reference(node.value, builtins_names)
    if isinstance(node, ast.Subscript):
        return _is_subscript_dynamic_code_reference(node, constant_string_names or {}, builtins_names)
    if isinstance(node, ast.Call):
        return _is_getattr_dynamic_code_reference(node, constant_string_names or {}, builtins_names)
    return False


def _is_introspection_reference(
    node: ast.AST,
    introspection_names: set[str],
    constant_string_names: dict[str, str] | None = None,
) -> bool:
    if isinstance(node, ast.Name):
        return node.id in introspection_names
    if isinstance(node, ast.Attribute):
        return node.attr in _BLOCKED_INTROSPECTION_CALLS
    if isinstance(node, ast.Subscript):
        return _is_subscript_introspection_reference(node, constant_string_names or {})
    if isinstance(node, ast.Call):
        return _is_getattr_introspection_reference(node, constant_string_names or {})
    return False


def _is_getattr_reference(
    node: ast.AST,
    getattr_names: set[str],
    constant_string_names: dict[str, str] | None = None,
) -> bool:
    if isinstance(node, ast.Name):
        return node.id in getattr_names
    if isinstance(node, ast.Attribute):
        return node.attr in _GETATTR_CALLS
    if isinstance(node, ast.Subscript):
        return _is_subscript_getattr_reference(node, constant_string_names or {})
    if isinstance(node, ast.Call):
        return _is_getattr_getattr_reference(node, constant_string_names or {})
    return False


def _is_dunder_getattribute_reference(
    node: ast.AST,
    dunder_getattribute_names: set[str],
    getattr_names: set[str],
    constant_string_names: dict[str, str] | None = None,
) -> bool:
    if isinstance(node, ast.Name):
        return node.id in dunder_getattribute_names
    if isinstance(node, ast.Attribute):
        return node.attr in _DUNDER_GETATTRIBUTE_CALLS
    if isinstance(node, ast.Subscript):
        return _is_subscript_dunder_getattribute_reference(node, constant_string_names or {})
    if isinstance(node, ast.Call):
        return _is_getattr_dunder_getattribute_reference(
            node,
            getattr_names,
            constant_string_names or {},
        )
    return False


def _is_blocked_dynamic_import(
    node: ast.Call,
    dynamic_import_names: set[str],
    constant_string_names: dict[str, str],
) -> bool:
    func = node.func
    if not _is_dynamic_import_reference(func, dynamic_import_names, constant_string_names) or not node.args:
        return False

    first_arg = node.args[0]
    module_name = _resolve_static_string(first_arg, constant_string_names)
    if module_name is None:
        return False
    return _is_blocked_import_module(module_name)


def _is_custom_extensions_dynamic_import(
    node: ast.Call,
    dynamic_import_names: set[str],
    constant_string_names: dict[str, str],
) -> bool:
    func = node.func
    if not _is_dynamic_import_reference(func, dynamic_import_names, constant_string_names) or not node.args:
        return False

    module_name = _resolve_static_string(node.args[0], constant_string_names)
    return _is_public_custom_extensions_import(module_name or '')


def _is_blocked_import_module(module_name: str) -> bool:
    value = str(module_name or '').strip().casefold()
    if not value:
        return False
    if any(value == prefix or value.startswith(f'{prefix}.') for prefix in _ALLOWED_IMPORT_PREFIXES):
        return False
    if value == 'bot' or value.startswith('bot.'):
        return True
    if value in _BLOCKED_IMPORT_MODULES:
        return True
    root = value.split('.', 1)[0]
    if root in _BLOCKED_IMPORT_ROOTS:
        return True
    return any(
        value == prefix or value.startswith(f'{prefix}.')
        for prefix in _BLOCKED_IMPORT_PREFIXES
    )


def _is_blocked_dynamic_code_call(
    node: ast.Call,
    dynamic_code_names: set[str],
    constant_string_names: dict[str, str],
    builtins_names: set[str],
) -> bool:
    return _is_dynamic_code_reference(
        node.func, dynamic_code_names, constant_string_names, builtins_names=builtins_names,
    )


def _is_getattr_dynamic_import_reference(node: ast.Call, constant_string_names: dict[str, str]) -> bool:
    if not isinstance(node.func, ast.Name) or node.func.id != 'getattr' or len(node.args) < 2:
        return False
    attr_name = _resolve_static_string(node.args[1], constant_string_names)
    return attr_name in {'import_module', '__import__'}


def _is_subscript_dynamic_import_reference(node: ast.Subscript, constant_string_names: dict[str, str]) -> bool:
    if not _is_builtins_reference(node.value):
        return False
    item_name = _resolve_static_string(node.slice, constant_string_names)
    return item_name == '__import__'


def _is_getattr_dynamic_code_reference(
    node: ast.Call, constant_string_names: dict[str, str], builtins_names: set[str],
) -> bool:
    if not isinstance(node.func, ast.Name) or node.func.id != 'getattr' or len(node.args) < 2:
        return False
    if not _is_builtins_reference(node.args[0], builtins_names):
        return False
    attr_name = _resolve_static_string(node.args[1], constant_string_names)
    return attr_name in _BLOCKED_DYNAMIC_CODE_CALLS


def _is_subscript_dynamic_code_reference(
    node: ast.Subscript, constant_string_names: dict[str, str], builtins_names: set[str],
) -> bool:
    if not _is_builtins_reference(node.value, builtins_names):
        return False
    item_name = _resolve_static_string(node.slice, constant_string_names)
    return item_name in _BLOCKED_DYNAMIC_CODE_CALLS


def _is_getattr_introspection_reference(node: ast.Call, constant_string_names: dict[str, str]) -> bool:
    if not isinstance(node.func, ast.Name) or node.func.id != 'getattr' or len(node.args) < 2:
        return False
    attr_name = _resolve_static_string(node.args[1], constant_string_names)
    return attr_name in _BLOCKED_INTROSPECTION_CALLS


def _is_subscript_introspection_reference(node: ast.Subscript, constant_string_names: dict[str, str]) -> bool:
    if not _is_builtins_reference(node.value):
        return False
    item_name = _resolve_static_string(node.slice, constant_string_names)
    return item_name in _BLOCKED_INTROSPECTION_CALLS


def _is_getattr_getattr_reference(node: ast.Call, constant_string_names: dict[str, str]) -> bool:
    if not isinstance(node.func, ast.Name) or node.func.id != 'getattr' or len(node.args) < 2:
        return False
    attr_name = _resolve_static_string(node.args[1], constant_string_names)
    return attr_name in _GETATTR_CALLS


def _is_getattr_dunder_getattribute_reference(
    node: ast.Call,
    getattr_names: set[str],
    constant_string_names: dict[str, str],
) -> bool:
    if not _is_getattr_reference(node.func, getattr_names, constant_string_names) or len(node.args) < 2:
        return False
    attr_name = _resolve_static_string(node.args[1], constant_string_names)
    return attr_name in _DUNDER_GETATTRIBUTE_CALLS


def _is_subscript_dunder_getattribute_reference(node: ast.Subscript, constant_string_names: dict[str, str]) -> bool:
    item_name = _resolve_static_string(node.slice, constant_string_names)
    return item_name in _DUNDER_GETATTRIBUTE_CALLS


def _is_subscript_getattr_reference(node: ast.Subscript, constant_string_names: dict[str, str]) -> bool:
    if not _is_builtins_reference(node.value):
        return False
    item_name = _resolve_static_string(node.slice, constant_string_names)
    return item_name in _GETATTR_CALLS


def _is_builtins_reference(node: ast.AST, names: set[str] | None = None) -> bool:
    return isinstance(node, ast.Name) and node.id in (names if names is not None else {'__builtins__'})


def _resolve_static_string(node: ast.AST, names: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return names.get(node.id)
    return None


def _ensure_extension_mutation_allowed(operation: str) -> None:
    """Keep semantic action policies declarative and side-effect free."""
    from bot.utils.action_policy import ensure_action_policy_read_only

    ensure_action_policy_read_only(operation)


def _record_registration(kind: str, name: object) -> None:
    current_extension = _CURRENT_EXTENSION.get()
    if current_extension is None or kind not in _REGISTRATION_KINDS:
        return
    normalized_name = _normalize_registration_name(kind, name)
    if not normalized_name:
        return
    extension_items = _EXTENSION_REGISTRATIONS.setdefault(
        current_extension,
        {item: set() for item in _REGISTRATION_KINDS},
    )
    extension_items.setdefault(kind, set()).add(normalized_name)


def _normalize_registration_name(kind: str, name: object) -> str:
    value = str(name or '').strip()
    if kind == 'actions':
        return value
    return value.casefold()


def _require_current_extension_namespace(extension_id: str) -> str:
    from database.requests import normalize_extension_id

    ext_id = normalize_extension_id(extension_id)
    current_extension = _CURRENT_EXTENSION.get()
    if current_extension is None:
        return ext_id

    current_id = normalize_extension_id(current_extension)
    if ext_id != current_id:
        raise ValueError(_tr('custom_extensions.require_current_extension_namespace.1'))
    return ext_id


def _require_current_extension() -> str:
    from database.requests import normalize_extension_id

    current_extension = _CURRENT_EXTENSION.get()
    if current_extension is None:
        raise ValueError(_tr('custom_extensions.require_current_extension.1'))
    return normalize_extension_id(current_extension)


def _require_extension_registry_name(name: str, kind: str) -> str:
    registry_name = _require_text(name, f'{kind} name').strip()
    if not registry_name.casefold().startswith('ext_'):
        raise ValueError(_tr('custom_extensions.require_extension_registry_name.1', p0=f'{kind}'))
    return registry_name


def _require_extension_owned_registry_name(name: str, kind: str) -> str:
    from database.requests import normalize_extension_id

    registry_name = _require_text(name, f'{kind} name').strip()
    normalized_name = registry_name.casefold()
    if normalized_name.startswith(('ext_', 'ext.')):
        return registry_name

    current_extension = _CURRENT_EXTENSION.get()
    if current_extension is not None:
        current_id = normalize_extension_id(current_extension)
        if normalized_name.startswith(f'{current_id}.'):
            return registry_name

    raise ValueError(
        _tr('custom_extensions.require_extension_owned_registry_name.1', p0=f'{kind}')
    )


def _require_text(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(_tr('action_registry.require_text.1', p0=f'{field}'))
    return value


def _require_bool_option(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(_tr('action_registry.require_bool.1', p0=f'{field}'))
    return value


def _require_extension_payment_provider_id(provider_id: str) -> str:
    from bot.utils.payment_provider_registry import normalize_payment_provider_id
    from database.requests import normalize_extension_id

    provider_key = normalize_payment_provider_id(provider_id)
    current_extension = _CURRENT_EXTENSION.get()
    if current_extension is None:
        raise ValueError(_tr('custom_extensions.require_extension_payment_provider_id.1'))

    current_id = normalize_extension_id(current_extension)
    if provider_key == current_id or provider_key.startswith(f'{current_id}_'):
        return provider_key

    raise ValueError(_tr('custom_extensions.require_extension_payment_provider_id.2'))


def _bind_extension_callable(
    func: Callable, *, invocation_kind: str, bind_user: bool = True,
) -> Callable:
    extension_id = _CURRENT_EXTENSION.get()
    if extension_id is None:
        return func

    if inspect.iscoroutinefunction(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            bot = _extract_extension_bot(args, kwargs)
            account_id, telegram_id = _extract_extension_identity(args, kwargs, invocation_kind=invocation_kind) if bind_user else (None, None)
            token = _CURRENT_EXTENSION.set(extension_id)
            invocation_token = _CURRENT_EXTENSION_INVOCATION_KIND.set(invocation_kind)
            bot_token = _CURRENT_EXTENSION_BOT.set(bot) if bot is not None else None
            telegram_token = _CURRENT_EXTENSION_TELEGRAM_ID.set(telegram_id)
            account_token = _CURRENT_EXTENSION_ACCOUNT_ID.set(account_id)
            try:
                return await func(*args, **kwargs)
            finally:
                _CURRENT_EXTENSION_ACCOUNT_ID.reset(account_token)
                if telegram_token is not None:
                    _CURRENT_EXTENSION_TELEGRAM_ID.reset(telegram_token)
                if bot_token is not None:
                    _CURRENT_EXTENSION_BOT.reset(bot_token)
                _CURRENT_EXTENSION_INVOCATION_KIND.reset(invocation_token)
                _CURRENT_EXTENSION.reset(token)

        return async_wrapper

    @wraps(func)
    def wrapper(*args, **kwargs):
        bot = _extract_extension_bot(args, kwargs)
        account_id, telegram_id = _extract_extension_identity(args, kwargs, invocation_kind=invocation_kind) if bind_user else (None, None)
        token = _CURRENT_EXTENSION.set(extension_id)
        invocation_token = _CURRENT_EXTENSION_INVOCATION_KIND.set(invocation_kind)
        bot_token = _CURRENT_EXTENSION_BOT.set(bot) if bot is not None else None
        telegram_token = _CURRENT_EXTENSION_TELEGRAM_ID.set(telegram_id)
        account_token = _CURRENT_EXTENSION_ACCOUNT_ID.set(account_id)
        try:
            result = func(*args, **kwargs)
            if inspect.isawaitable(result):
                return _await_with_extension_context(
                    result,
                    extension_id,
                    bot=bot,
                    telegram_id=telegram_id,
                    account_id=account_id,
                    invocation_kind=invocation_kind,
                )
            return result
        finally:
            _CURRENT_EXTENSION_ACCOUNT_ID.reset(account_token)
            if telegram_token is not None:
                _CURRENT_EXTENSION_TELEGRAM_ID.reset(telegram_token)
            if bot_token is not None:
                _CURRENT_EXTENSION_BOT.reset(bot_token)
            _CURRENT_EXTENSION_INVOCATION_KIND.reset(invocation_token)
            _CURRENT_EXTENSION.reset(token)

    return wrapper


async def _await_with_extension_context(
    awaitable: Any,
    extension_id: str,
    *,
    bot: Any = None,
    telegram_id: int | None = None,
    account_id: int | None = None,
    invocation_kind: str | None = None,
) -> Any:
    token = _CURRENT_EXTENSION.set(extension_id)
    invocation_token = _CURRENT_EXTENSION_INVOCATION_KIND.set(invocation_kind)
    bot_token = _CURRENT_EXTENSION_BOT.set(bot) if bot is not None else None
    telegram_token = _CURRENT_EXTENSION_TELEGRAM_ID.set(telegram_id)
    account_token = _CURRENT_EXTENSION_ACCOUNT_ID.set(account_id)
    try:
        return await awaitable
    finally:
        _CURRENT_EXTENSION_ACCOUNT_ID.reset(account_token)
        if telegram_token is not None:
            _CURRENT_EXTENSION_TELEGRAM_ID.reset(telegram_token)
        if bot_token is not None:
            _CURRENT_EXTENSION_BOT.reset(bot_token)
        _CURRENT_EXTENSION_INVOCATION_KIND.reset(invocation_token)
        _CURRENT_EXTENSION.reset(token)


@contextmanager
def _extension_bot_context(bot: Any):
    """Temporarily exposes the runtime bot to the extension core facade."""
    if bot is None:
        yield
        return
    token = _CURRENT_EXTENSION_BOT.set(bot)
    try:
        yield
    finally:
        _CURRENT_EXTENSION_BOT.reset(token)


def _get_current_extension_bot() -> Any:
    context_bot = _CURRENT_EXTENSION_BOT.get()
    return context_bot if context_bot is not None else _EXTENSION_RUNTIME_BOT


def _set_extension_runtime_bot(bot: Any | None) -> None:
    """Binds the application bot for background extension lifecycle hooks."""
    global _EXTENSION_RUNTIME_BOT
    _EXTENSION_RUNTIME_BOT = bot


def _get_current_extension_telegram_id() -> int | None:
    return _CURRENT_EXTENSION_TELEGRAM_ID.get()


def _get_current_extension_account_id() -> int | None:
    return _CURRENT_EXTENSION_ACCOUNT_ID.get()


def _get_current_extension_invocation_kind() -> str | None:
    return _CURRENT_EXTENSION_INVOCATION_KIND.get()


def _extract_extension_bot(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    # A real Bot necessarily has its defining module loaded. Pure business
    # invocations must not import the Telegram framework just for this check.
    bot_type = getattr(sys.modules.get('aiogram'), 'Bot', ())
    for item in list(args) + list(kwargs.values()):
        if isinstance(item, bot_type):
            return item
        bot = getattr(item, 'bot', None)
        if bot is not None:
            return bot
        message = getattr(item, 'message', None)
        bot = getattr(message, 'bot', None)
        if bot is not None:
            return bot
    return None


def _extract_extension_telegram_id(
    args: tuple[Any, ...], kwargs: dict[str, Any], *, invocation_kind: str | None = None,
) -> int | None:
    return _extract_extension_identity(args, kwargs, invocation_kind=invocation_kind)[1]


def _extract_extension_identity(
    args: tuple[Any, ...], kwargs: dict[str, Any], *, invocation_kind: str | None = None,
) -> tuple[int | None, int | None]:
    """Resolve core-provided identity; an internal id always denotes its payer."""
    for item in list(args) + list(kwargs.values()):
        if isinstance(item, Mapping):
            internal_id = item.get('payer_id', item.get('user_id'))
            telegram_id = item.get('telegram_id')
            if type(internal_id) is int and internal_id > 0:
                from database.requests import get_extension_user_identity

                identity = get_extension_user_identity(user_id=internal_id)
                if identity is None:
                    if invocation_kind in {'event_handler', 'task_handler'} and type(telegram_id) is int and telegram_id > 0:
                        return None, telegram_id
                    return None, None
                resolved = int(identity['telegram_id']) if identity['telegram_id'] is not None else None
                if invocation_kind not in {'event_handler', 'task_handler'} and type(telegram_id) is int and telegram_id != resolved:
                    raise ValueError('extension user_id and telegram_id do not match')
                return int(identity['user_id']), resolved
            if type(telegram_id) is int and telegram_id > 0:
                return None, telegram_id
            key_id = item.get('key_id')
            if invocation_kind == 'lifecycle_hook' and type(key_id) is int and key_id > 0:
                from database.requests import get_extension_key_user_identity

                identity = get_extension_key_user_identity(key_id)
                if identity:
                    return int(identity['user_id']), (
                        int(identity['telegram_id']) if identity['telegram_id'] is not None else None
                    )
                return None, None
        user = getattr(item, 'from_user', None)
        if user is not None and isinstance(getattr(user, 'id', None), int):
            return None, user.id
        message = getattr(item, 'message', None)
        user = getattr(message, 'from_user', None)
        if user is not None and isinstance(getattr(user, 'id', None), int):
            return None, user.id
    from core.context import get_account_context

    context = get_account_context()
    if context is not None:
        return context.account_id, context.telegram_id
    return None, None


def _extension_directory_status(base_dir: Path) -> str:
    if not base_dir.exists():
        return 'directory_missing'
    if not base_dir.is_dir():
        return 'not_directory'
    return 'ok'


def _scan_extension_files(base_dir: Path) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    for path in sorted(base_dir.glob('*.py')):
        if path.name.startswith('_'):
            status = 'ignored_private'
        elif _EXTENSION_FILENAME_RE.fullmatch(path.name):
            status = 'candidate'
        else:
            status = 'invalid_filename'
        files.append({
            'file': path.name,
            'extension': path.stem,
            'status': status,
        })
    return files


def _extension_directory_fingerprint(base_dir: Path) -> str:
    """Hash extension filenames and bytes without exposing their source."""
    digest = hashlib.sha256()
    status = _extension_directory_status(base_dir)
    digest.update(status.encode('utf-8'))
    if status != 'ok':
        return digest.hexdigest()
    for path in sorted(base_dir.glob('*.py')):
        digest.update(path.name.encode('utf-8'))
        try:
            digest.update(path.read_bytes())
        except OSError as exc:
            digest.update(f'error:{type(exc).__name__}'.encode('utf-8'))
    return digest.hexdigest()


def _load_result_to_dict(result: CustomExtensionsLoadResult) -> dict[str, Any]:
    return {
        'loaded': list(result.loaded),
        'failed': dict(result.failed),
        'skipped': bool(result.skipped),
        'reason': str(result.reason or ''),
        'loader_enabled': bool(result.loader_enabled),
        'directory_fingerprint': str(result.directory_fingerprint or ''),
    }


def _registrations_snapshot() -> dict[str, dict[str, list[str]]]:
    snapshot: dict[str, dict[str, list[str]]] = {}
    for extension_name, registrations in sorted(_EXTENSION_REGISTRATIONS.items()):
        snapshot[extension_name] = {
            kind: sorted(value for value in registrations.get(kind, set()) if value)
            for kind in _REGISTRATION_KINDS
        }
    return snapshot


def _clone_extension_registrations(
    registrations: dict[str, set[str]] | None,
) -> dict[str, set[str]] | None:
    if registrations is None:
        return None
    return {
        kind: set(registrations.get(kind, set()))
        for kind in _REGISTRATION_KINDS
    }


def _remove_extension_runtime_registrations(extension_id: str) -> None:
    from core.extensions.registry import remove_module
    remove_module(extension_id)
    from bot.utils.extension_task_registry import EXTENSION_TASK_HANDLERS
    from bot.utils.policy_registry import BASE_PRICING_POLICIES
    registrations = _EXTENSION_REGISTRATIONS.get(extension_id)
    if not registrations:
        return

    from bot.utils import page_flow
    from bot.utils.action_policy import remove_action_policies
    from bot.utils.action_registry import ACTION_REGISTRY
    from bot.utils.extension_callbacks import remove_extension_callback_handlers
    from bot.utils.extension_commands import remove_extension_command_handlers
    from bot.utils.extension_inputs import remove_extension_input_handlers
    from bot.utils.extension_completion_registry import remove_extension_completion_handlers
    from bot.utils.extension_event_registry import EXTENSION_EVENT_HANDLERS
    from bot.utils.extension_settings import remove_extension_settings
    from bot.utils.lifecycle_registry import KEY_LIFECYCLE_HOOKS
    from bot.utils.payment_provider_registry import PAYMENT_PROVIDERS
    from bot.utils.policy_registry import (
        PRICING_POLICIES,
        PROMO_REWARD_POLICIES,
        REFERRAL_REWARD_POLICIES,
    )
    from bot.utils.user_access import remove_user_access_guards

    for name in registrations.get('actions', set()):
        ACTION_REGISTRY.pop(name, None)
    remove_action_policies(registrations.get('action_policies', set()))
    for name in registrations.get('guards', set()):
        page_flow.remove_page_flow_registration('guard', name)
    for name in registrations.get('page_hooks', set()):
        page_flow.remove_page_flow_registration('hook', name)
    for name in registrations.get('pricing_policies', set()):
        PRICING_POLICIES.pop(name, None)
        BASE_PRICING_POLICIES.pop(name, None)
    for name in registrations.get('promo_reward_policies', set()):
        PROMO_REWARD_POLICIES.pop(name, None)
    for name in registrations.get('referral_reward_policies', set()):
        REFERRAL_REWARD_POLICIES.pop(name, None)
    for name in registrations.get('key_lifecycle_hooks', set()):
        KEY_LIFECYCLE_HOOKS.pop(name, None)
    remove_extension_completion_handlers(
        extension_id,
        registrations.get('completion_handlers', set()),
    )
    for name in registrations.get('event_handlers', set()):
        EXTENSION_EVENT_HANDLERS.pop(name, None)
    for name in registrations.get('task_handlers', set()):
        EXTENSION_TASK_HANDLERS.pop(name, None)
    for name in registrations.get('payment_providers', set()):
        provider = PAYMENT_PROVIDERS.get(name)
        if provider is not None and provider._extension_id in {None, extension_id}:
            PAYMENT_PROVIDERS.pop(name, None)
    remove_extension_callback_handlers(extension_id, registrations.get('callback_handlers', set()))
    remove_extension_command_handlers(extension_id, registrations.get('command_handlers', set()))
    remove_extension_input_handlers(extension_id, registrations.get('input_handlers', set()))
    remove_user_access_guards(registrations.get('user_access_guards', set()))
    if registrations.get('settings'):
        remove_extension_settings(extension_id)


def _snapshot_runtime_registries() -> dict[str, Any]:
    from bot.utils.extension_inputs import EXTENSION_INPUT_HANDLERS
    from core.extensions.registry import snapshot as snapshot_shared_modules
    from bot.utils.extension_task_registry import EXTENSION_TASK_HANDLERS
    from bot.utils.policy_registry import BASE_PRICING_POLICIES
    from bot.utils.extension_event_registry import EXTENSION_EVENT_HANDLERS
    from bot.utils import page_flow
    from bot.utils.action_policy import ACTION_POLICIES
    from bot.utils.action_registry import ACTION_REGISTRY
    from bot.utils.extension_callbacks import EXTENSION_ACCESS_CHECK_CALLBACKS, EXTENSION_CALLBACK_HANDLERS
    from bot.utils.extension_commands import EXTENSION_COMMAND_DEFINITIONS, EXTENSION_COMMAND_HANDLERS
    from bot.utils.extension_completion_registry import EXTENSION_COMPLETION_HANDLERS
    from bot.utils.extension_settings import EXTENSION_SETTINGS
    from bot.utils.lifecycle_registry import KEY_LIFECYCLE_HOOKS
    from bot.utils.payment_provider_registry import PAYMENT_PROVIDERS
    from bot.utils.policy_registry import (
        PRICING_POLICIES,
        PROMO_REWARD_POLICIES,
        REFERRAL_REWARD_POLICIES,
    )
    from bot.utils.user_access import USER_ACCESS_GUARDS

    return {
        'shared_modules': snapshot_shared_modules(),
        'actions': dict(ACTION_REGISTRY),
        'action_policies': {
            name: dict(registration)
            for name, registration in ACTION_POLICIES.items()
        },
        'guards': dict(page_flow.PAGE_GUARDS),
        'page_hooks': dict(page_flow.PAGE_HOOKS),
        'page_flow_runtime': page_flow.snapshot_page_flow_runtime_state(),
        'pricing_policies': dict(PRICING_POLICIES),
        'base_pricing_policies': dict(BASE_PRICING_POLICIES),
        'promo_reward_policies': dict(PROMO_REWARD_POLICIES),
        'referral_reward_policies': dict(REFERRAL_REWARD_POLICIES),
        'key_lifecycle_hooks': dict(KEY_LIFECYCLE_HOOKS),
        'completion_handlers': dict(EXTENSION_COMPLETION_HANDLERS),
        'event_handlers': dict(EXTENSION_EVENT_HANDLERS),
        'task_handlers': dict(EXTENSION_TASK_HANDLERS),
        'payment_providers': dict(PAYMENT_PROVIDERS),
        'callback_handlers': dict(EXTENSION_CALLBACK_HANDLERS),
        'access_check_callbacks': set(EXTENSION_ACCESS_CHECK_CALLBACKS),
        'command_handlers': dict(EXTENSION_COMMAND_HANDLERS),
        'input_handlers': dict(EXTENSION_INPUT_HANDLERS),
        'command_definitions': dict(EXTENSION_COMMAND_DEFINITIONS),
        'user_access_guards': dict(USER_ACCESS_GUARDS),
        'settings': {
            extension_id: [dict(field) for field in fields]
            for extension_id, fields in EXTENSION_SETTINGS.items()
        },
    }


def _restore_runtime_registries(snapshot: dict[str, Any]) -> None:
    from bot.utils.extension_inputs import EXTENSION_INPUT_HANDLERS
    from core.extensions.registry import restore as restore_shared_modules
    restore_shared_modules(snapshot.get('shared_modules', {}))
    from bot.utils.extension_task_registry import EXTENSION_TASK_HANDLERS
    from bot.utils.policy_registry import BASE_PRICING_POLICIES
    from bot.utils.extension_event_registry import EXTENSION_EVENT_HANDLERS
    from bot.utils import page_flow
    from bot.utils.action_policy import ACTION_POLICIES
    from bot.utils.action_registry import ACTION_REGISTRY
    from bot.utils.extension_callbacks import EXTENSION_ACCESS_CHECK_CALLBACKS, EXTENSION_CALLBACK_HANDLERS
    from bot.utils.extension_commands import EXTENSION_COMMAND_DEFINITIONS, EXTENSION_COMMAND_HANDLERS
    from bot.utils.extension_completion_registry import EXTENSION_COMPLETION_HANDLERS
    from bot.utils.extension_settings import EXTENSION_SETTINGS
    from bot.utils.lifecycle_registry import KEY_LIFECYCLE_HOOKS
    from bot.utils.payment_provider_registry import PAYMENT_PROVIDERS
    from bot.utils.policy_registry import (
        PRICING_POLICIES,
        PROMO_REWARD_POLICIES,
        REFERRAL_REWARD_POLICIES,
    )
    from bot.utils.user_access import USER_ACCESS_GUARDS

    ACTION_REGISTRY.clear()
    ACTION_REGISTRY.update(snapshot['actions'])
    ACTION_POLICIES.clear()
    ACTION_POLICIES.update(snapshot.get('action_policies', {}))
    page_flow.PAGE_GUARDS.clear()
    page_flow.PAGE_GUARDS.update(snapshot['guards'])
    page_flow.PAGE_HOOKS.clear()
    page_flow.PAGE_HOOKS.update(snapshot['page_hooks'])
    page_flow.restore_page_flow_runtime_state(snapshot.get('page_flow_runtime', {}))
    PRICING_POLICIES.clear()
    PRICING_POLICIES.update(snapshot['pricing_policies'])
    BASE_PRICING_POLICIES.clear()
    BASE_PRICING_POLICIES.update(snapshot.get('base_pricing_policies', {}))
    PROMO_REWARD_POLICIES.clear()
    PROMO_REWARD_POLICIES.update(snapshot['promo_reward_policies'])
    REFERRAL_REWARD_POLICIES.clear()
    REFERRAL_REWARD_POLICIES.update(snapshot['referral_reward_policies'])
    KEY_LIFECYCLE_HOOKS.clear()
    KEY_LIFECYCLE_HOOKS.update(snapshot['key_lifecycle_hooks'])
    EXTENSION_COMPLETION_HANDLERS.clear()
    EXTENSION_COMPLETION_HANDLERS.update(snapshot.get('completion_handlers', {}))
    EXTENSION_EVENT_HANDLERS.clear()
    EXTENSION_EVENT_HANDLERS.update(snapshot.get('event_handlers', {}))
    EXTENSION_TASK_HANDLERS.clear()
    EXTENSION_TASK_HANDLERS.update(snapshot.get('task_handlers', {}))
    PAYMENT_PROVIDERS.clear()
    PAYMENT_PROVIDERS.update(snapshot['payment_providers'])
    EXTENSION_CALLBACK_HANDLERS.clear()
    EXTENSION_CALLBACK_HANDLERS.update(snapshot['callback_handlers'])
    EXTENSION_ACCESS_CHECK_CALLBACKS.clear()
    EXTENSION_ACCESS_CHECK_CALLBACKS.update(snapshot.get('access_check_callbacks', set()))
    EXTENSION_COMMAND_HANDLERS.clear()
    EXTENSION_COMMAND_HANDLERS.update(snapshot.get('command_handlers', {}))
    EXTENSION_INPUT_HANDLERS.clear()
    EXTENSION_INPUT_HANDLERS.update(snapshot.get('input_handlers', {}))
    EXTENSION_COMMAND_DEFINITIONS.clear()
    EXTENSION_COMMAND_DEFINITIONS.update(snapshot.get('command_definitions', {}))
    USER_ACCESS_GUARDS.clear()
    USER_ACCESS_GUARDS.update(snapshot.get('user_access_guards', {}))
    EXTENSION_SETTINGS.clear()
    EXTENSION_SETTINGS.update(snapshot.get('settings', {}))


def _registry_totals() -> dict[str, int]:
    from bot.utils.extension_inputs import EXTENSION_INPUT_HANDLERS
    from bot.utils.extension_task_registry import EXTENSION_TASK_HANDLERS
    from bot.utils.policy_registry import BASE_PRICING_POLICIES
    from bot.utils.extension_event_registry import EXTENSION_EVENT_HANDLERS
    from bot.utils import page_flow
    from bot.utils.action_policy import ACTION_POLICIES
    from bot.utils.action_registry import ACTION_REGISTRY
    from bot.utils.extension_callbacks import EXTENSION_CALLBACK_HANDLERS
    from bot.utils.extension_commands import EXTENSION_COMMAND_DEFINITIONS
    from bot.utils.extension_completion_registry import EXTENSION_COMPLETION_HANDLERS
    from bot.utils.extension_settings import EXTENSION_SETTINGS
    from bot.utils.lifecycle_registry import KEY_LIFECYCLE_HOOKS
    from bot.utils.payment_provider_registry import PAYMENT_PROVIDERS
    from bot.utils.policy_registry import (
        PRICING_POLICIES,
        PROMO_REWARD_POLICIES,
        REFERRAL_REWARD_POLICIES,
    )
    from bot.utils.user_access import USER_ACCESS_GUARDS

    return {
        'actions': len(ACTION_REGISTRY),
        'action_policies': len(ACTION_POLICIES),
        'guards': len(page_flow.PAGE_GUARDS),
        'page_hooks': len(page_flow.PAGE_HOOKS),
        'pricing_policies': len(PRICING_POLICIES) + len(BASE_PRICING_POLICIES),
        'promo_reward_policies': len(PROMO_REWARD_POLICIES),
        'referral_reward_policies': len(REFERRAL_REWARD_POLICIES),
        'key_lifecycle_hooks': len(KEY_LIFECYCLE_HOOKS),
        'completion_handlers': len(EXTENSION_COMPLETION_HANDLERS),
        'event_handlers': len(EXTENSION_EVENT_HANDLERS),
        'task_handlers': len(EXTENSION_TASK_HANDLERS),
        'payment_providers': len(PAYMENT_PROVIDERS),
        'callback_handlers': len(EXTENSION_CALLBACK_HANDLERS),
        'command_handlers': len(EXTENSION_COMMAND_DEFINITIONS),
        'input_handlers': len(EXTENSION_INPUT_HANDLERS),
        'user_access_guards': len(USER_ACCESS_GUARDS),
        'settings': sum(len(fields) for fields in EXTENSION_SETTINGS.values()),
    }


def reset_custom_extensions_runtime() -> dict[str, dict[str, int]]:
    """Removes all currently registered custom extension runtime objects."""
    global _LAST_LOAD_RESULT
    from core.extensions.registry import restore as reset_shared_modules
    reset_shared_modules({})

    before = _registry_totals()
    for extension_id in list(_EXTENSION_REGISTRATIONS):
        _remove_extension_runtime_registrations(extension_id)
        _EXTENSION_REGISTRATIONS.pop(extension_id, None)
    from bot.utils.page_flow import reset_page_flow_runtime_health

    reset_page_flow_runtime_health()
    for module_name in list(sys.modules):
        if module_name.startswith('_custom_extensions_'):
            sys.modules.pop(module_name, None)
    _LAST_LOAD_RESULT = CustomExtensionsLoadResult(skipped=True, reason='reset')
    after = _registry_totals()
    return {'before': before, 'after': after}


def _as_bool(value: object) -> bool:
    return str(value or '').strip().casefold() in _TRUE_VALUES


__all__ = [
    'get_bot', 'list_panels', 'get_panel_client',
    'PanelResponse', 'PanelRequestError', 'PanelErrorKind',
    'get_database',
    'CUSTOM_EXTENSIONS_DIR',
    'CUSTOM_EXTENSIONS_ENABLED_SETTING',
    'CustomExtensionsLoadResult',
    'build_callback_data',
    'get_custom_extensions_diagnostics',
    'get_core_api',
    'get_extension_config',
    'get_extension_storage',
    'is_custom_extensions_enabled',
    'load_custom_extensions',
    'register_action_policy',
    'register_action_handler',
    'register_access_guard',
    'register_callback_handler',
    'register_command_handler',
    'register_extension_schema',
    'register_extension_settings',
    'register_guard',
    'register_key_lifecycle_hook',
    'register_payment_completion_handler',
    'register_page_hook',
    'register_payment_provider',
    'register_pricing_policy',
    'register_promo_reward_policy',
    'register_referral_reward_policy',
    'register_user_access_guard',
    'reset_custom_extensions_runtime',
    'register_input_handler',
    'register_event_handler',
    'register_task_handler',
    'validate_custom_extension_file',
    'validate_custom_extensions_dir',
]
