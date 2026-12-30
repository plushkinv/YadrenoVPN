"""Typed, bounded customization operations exposed to Yadreno Admin."""

from __future__ import annotations

import json
import sqlite3
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Callable

from bot.services.yadreno_admin_page_validation import PageChecks, _normalize_page_create_payload
from bot.services.yadreno_admin_customization_results import (
    MAX_RESULT_CHARS as _MAX_RESULT_CHARS, inspection_result, json_result as _json_result,
)
from bot.services.yadreno_admin_page_patch import PAGE_CHANGE_FIELDS, PagePatch
from bot.services.yadreno_admin_customization_settings import (
    CUSTOM_SETTING_KEYS, setting_contract, validate_setting_value as _validate_setting_value,
)
from bot.services.yadreno_admin_replacement import (
    MESSAGE_TEMPLATE_KEYS, REPLACE_SCOPES, REPLACE_TYPES,
    prepare_replacement, validate_replace_args,
)

from bot.utils.custom_pages import build_page_callback
from bot.utils.custom_extensions import (
    CUSTOM_EXTENSIONS_DIR,
    CUSTOM_EXTENSIONS_ENABLED_SETTING,
    get_custom_extensions_diagnostics,
    validate_custom_extension_file,
)
from bot.utils.page_renderer import get_page_stored_data
from bot.utils.placeholders import get_placeholder_contract
from bot.utils.user_ui_texts import (
    prepare_ui_value,
    prepare_user_ui_text_cache,
    publish_user_ui_text_cache,
    user_ui_text_cache_write_lock,
    validate_user_ui_text_custom,
)
from database.requests import (
    CustomizationChanges,
    mutate_customization_data,
    create_custom_page,
    create_bot_database_backup,
    create_trial_offer,
    delete_trial_offer,
    get_all_groups,
    get_all_servers,
    get_all_tariffs,
    get_all_trial_offers,
    get_all_user_ui_texts,
    get_page,
    get_page_classification,
    get_page_kind_counts,
    get_page_keys,
    get_pages,
    get_setting,
    get_tariff_by_id,
    get_trial_offer_by_id,
    get_trial_usage_scope,
    get_user_ui_text,
    is_trial_offer_storage_ready,
    set_setting,
    set_trial_usage_scope,
    update_trial_offer,
)
from database.page_registry import (
    CORE_PAGE_KEYS,
    PAGE_KIND_CUSTOM,
    PAGE_KINDS,
    is_valid_custom_page_key,
)
from database.page_button_styles import (
    collection_item_color_override,
    resolve_collection_item_color,
)


CUSTOMIZATION_TOOL_NAMES = frozenset({
    'satellite_customization_inspect',
    'satellite_customization_apply',
    'satellite_customization_replace',
})
INSPECT_SCOPES = frozenset({
    'overview',
    'page',
    'ui_texts',
    'settings',
    'trial_offers',
    'extensions',
})
APPLY_OPERATIONS = frozenset({
    'page.create',
    'page.patch',
    'ui_text.set',
    'setting.set',
    'trial.scope.set',
    'trial.offer.create',
    'trial.offer.update',
    'trial.offer.delete',
    'extensions.loader.set',
})
_CUSTOM_SETTING_KEY_SET = frozenset(CUSTOM_SETTING_KEYS)
_NOTIFICATION_EVENT_TYPES = {
    'notification_text': 'key_expiring',
    'traffic_notification_text': 'key_traffic_low',
    'referral_new_ref_notification_text': 'referral_new_ref',
    'referral_purchase_notification_text': 'referral_purchase',
}
_TRIAL_USAGE_SCOPES = frozenset({'once_per_user', 'once_per_group'})
_APPLY_ARGUMENTS = {
    'page.create': frozenset({'operation', 'page_key', 'page'}),
    'page.patch': frozenset({'operation', 'page_key', 'changes'}),
    'ui_text.set': frozenset({'operation', 'text_key', 'value'}),
    'setting.set': frozenset({'operation', 'setting_key', 'value'}),
    'trial.scope.set': frozenset({'operation', 'scope'}),
    'trial.offer.create': frozenset({'operation', 'tariff_id', 'enabled'}),
    'trial.offer.update': frozenset({
        'operation', 'offer_id', 'tariff_id', 'enabled',
    }),
    'trial.offer.delete': frozenset({'operation', 'offer_id'}),
    'extensions.loader.set': frozenset({
        'operation',
        'enabled',
        'expected_extension_files',
        'confirm_all_existing_extensions',
    }),
}


def _error(message: str) -> str:
    return _json_result({'status': 'error', 'error': message})


def _unknown_key(scope: str, message: str) -> dict[str, Any]:
    return {
        'status': 'error', 'scope': scope, 'error': message,
        'next_action': f'Inspect scope="{scope}" without filters and follow next_cursor to find an available key.',
    }


def _normalize_pagination(args: dict[str, Any]) -> tuple[int, int]:
    cursor = args.get('cursor', 0)
    limit = args.get('limit', 20)
    if isinstance(cursor, bool) or not isinstance(cursor, int) or cursor < 0:
        raise ValueError('cursor must be a non-negative integer')
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
        raise ValueError('limit must be an integer between 1 and 50')
    return cursor, limit


def _paginated(
    scope: str,
    items: list[dict[str, Any]],
    cursor: int,
    limit: int,
    *,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    page = items[cursor:cursor + limit]
    next_cursor = cursor + len(page)
    result: dict[str, Any] = {
        'status': 'ok',
        'scope': scope,
        'cursor': cursor,
        'limit': limit,
        'total': len(items),
        'next_cursor': next_cursor if next_cursor < len(items) else None,
        'items': page,
    }
    if extra:
        result.update(extra)
    return result


def _page_state(page_key: str) -> dict[str, Any] | None:
    row = get_page(page_key)
    if row is None:
        return None
    classification = get_page_classification(page_key)
    from bot.services.yadreno_admin_page_validation import _PAGE_BUTTON_ACTION_TYPES
    return {
        'page_key': str(row['page_key']),
        'page_kind': classification.page_kind,
        'render_allowed': classification.render_allowed,
        'classification_reason': classification.reason,
        'button_action_types': sorted(_PAGE_BUTTON_ACTION_TYPES),
        'web_app_contract': {'url_scheme': 'https', 'chat_type': 'private', 'business_supported': False,
                             'origin_placeholder': '%web_app_url%'},
        'client_import_contract': {'action_type': 'url', 'placeholder': '%client_import_url(client=incy)%',
                                   'requires': ['enabled_web_origin', 'current_subscription_delivery'],
                                   'clients': get_placeholder_contract()['parameters']['client_import_url']['client']},
        'custom': {
            'text_custom': row.get('text_custom'),
            'image_custom': row.get('image_custom'),
            'media_type_custom': row.get('media_type_custom'),
            'buttons_custom': _decode_json_or_raw(row.get('buttons_custom')),
        },
        'effective': get_page_stored_data(page_key),
        'updated_at': row.get('updated_at'),
    }


def _decode_json_or_raw(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def _inspect_pages(
    key: str | None,
    cursor: int,
    limit: int,
    kind: str | None,
) -> dict[str, Any]:
    if kind is not None and kind not in PAGE_KINDS:
        raise ValueError(f'unsupported page kind: {kind}')
    if key:
        state = _page_state(key)
        if state is None:
            return _unknown_key('page', f'unknown page_key: {key}')
        if kind is not None and state['page_kind'] != kind:
            return _unknown_key('page', f'page_key {key!r} does not have page_kind {kind!r}')
        effective = state['effective']
        for button in effective['buttons']:
            info = effective['collections'].get(button.get('id'))
            if not info or not info['item_colors_supported']:
                continue
            catalog = (
                get_all_tariffs(include_hidden=True)
                if button['id'] == 'btn_tariff_items'
                else get_all_servers()
            )
            items = []
            for record in catalog[cursor:cursor + limit]:
                item_id = str(record['id'])
                items.append({
                    'item_id': item_id,
                    'name': record['name'],
                    'is_active': bool(record['is_active']),
                    'color_override': collection_item_color_override(button, item_id),
                    'effective_color': resolve_collection_item_color(button, item_id),
                })
            next_cursor = cursor + len(items)
            info.update({
                'cursor': cursor,
                'limit': limit,
                'total': len(catalog),
                'next_cursor': next_cursor if next_cursor < len(catalog) else None,
                'items': items,
            })
        result = {'status': 'ok', 'scope': 'page', 'item': state}
        if not state['render_allowed']:
            result['description'] = {
                'core_key_not_in_registry': 'This key is not a registered core page.',
                'custom_kind_requires_custom_prefix': 'This key is not valid for a custom page.',
                'unclassified_page': 'This stored page has no recognized page kind.',
                'invalid_page_kind': 'This stored page has an invalid page kind.',
            }.get(state['classification_reason'], 'This page cannot be rendered.')
            result['next_action'] = 'Link to a renderable page or use page.create for a new custom_* page.'
        return result
    items = []
    for row in get_pages(kind=kind):
        page_key = str(row['page_key'])
        classification = get_page_classification(page_key)
        items.append({
            'page_key': page_key,
            'page_kind': classification.page_kind,
            'render_allowed': classification.render_allowed,
            'classification_reason': classification.reason,
            'has_custom_text': row.get('text_custom') is not None,
            'has_custom_image': row.get('image_custom') is not None,
            'has_custom_buttons': row.get('buttons_custom') is not None,
            'updated_at': row.get('updated_at'),
        })
    result = _paginated('page', items, cursor, limit)
    if any(not page['render_allowed'] for page in result['items']):
        result['next_action'] = 'Inspect each page with render_allowed=false by key to see why it cannot open.'
    return result


def _ui_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        'text_key': row.get('text_key'),
        'text_default': row.get('text_default'),
        'text_custom': row.get('text_custom'),
        'text_effective': row.get('text_effective'),
        'text_format': row.get('text_format'),
        'updated_at': row.get('updated_at'),
    }


def _inspect_ui_texts(key: str | None, cursor: int, limit: int) -> dict[str, Any]:
    if key:
        row = get_user_ui_text(key)
        if row is None:
            return _unknown_key('ui_texts', f'unknown text_key: {key}')
        return {'status': 'ok', 'scope': 'ui_texts', 'item': _ui_row(row)}
    rows = [_ui_row(row) for row in get_all_user_ui_texts()]
    return _paginated('ui_texts', rows, cursor, limit)


def _inspect_settings(key: str | None, cursor: int, limit: int) -> dict[str, Any]:
    if key and key not in _CUSTOM_SETTING_KEY_SET:
        return _unknown_key('settings', f'setting is not customizable through this tool: {key}')
    keys = [key] if key else list(CUSTOM_SETTING_KEYS)
    rows = [{'setting_key': item, 'value': get_setting(item), **setting_contract(item)} for item in keys]
    for row in rows:
        if row['setting_key'] in _NOTIFICATION_EVENT_TYPES:
            row['event_type'] = _NOTIFICATION_EVENT_TYPES[row['setting_key']]
    result = _paginated('settings', rows, cursor, limit)
    result['settings_contract_version'] = 1
    if any(row['setting_key'].startswith('web_ui_') for row in result['items']):
        result['web_ui_contract'] = {'format_version': 1, 'core_api_version': 1, 'environment_contract': 1,
            'source_root': 'custom_web', 'runtime_root': 'web_runtime', 'manifest': 'custom_web/manifest.json',
            'local_cli': 'python -m web_tools', 'admin_preview_context_version': 1,
            'preview_authority': 'verified_mini_app_administrator'}
        result['web_ui_contract'].update(editor='vanilla', requires_compiler=False, entry='src/main.js')
    if any('event_type' in row for row in result['items']):
        result['placeholder_contract'] = get_placeholder_contract(include_events=True)
    return result


def _trial_offer_state(offer: dict[str, Any]) -> dict[str, Any]:
    offer_id = offer.get('offer_id')
    return {
        'offer_id': offer_id,
        'tariff_id': offer.get('tariff_id'),
        'tariff_name': offer.get('tariff_name'),
        'group_id': offer.get('group_id'),
        'group_name': offer.get('group_name'),
        'is_primary': bool(offer.get('is_primary')),
        'is_enabled': bool(offer.get('is_enabled')),
        'tariff_is_active': bool(offer.get('tariff_is_active')),
        'duration_days': int(offer.get('duration_days') or 0),
        'traffic_limit_gb': int(offer.get('traffic_limit_gb') or 0),
        'max_ips': int(offer.get('max_ips') or 1),
        'updated_at': offer.get('updated_at'),
        'action_type': 'internal',
        'action_value': (
            f'cmd_trial_offer:{int(offer_id)}'
            if offer_id is not None
            else None
        ),
    }


def _inspect_trial_offers(key: str | None, cursor: int, limit: int) -> dict[str, Any]:
    if not is_trial_offer_storage_ready():
        return {
            'status': 'unavailable',
            'scope': 'trial_offers',
            'reason': 'database_schema_not_ready',
            'next_action': 'Trial storage is unavailable. Inspect trial_offers again after the bot update finishes.',
        }
    if key == 'eligible_tariffs':
        group_names = {
            int(row['id']): row.get('name')
            for row in get_all_groups()
        }
        tariffs = [
            {
                'tariff_id': int(row['id']),
                'name': row.get('name'),
                'group_id': row.get('group_id'),
                'group_name': group_names.get(int(row.get('group_id') or 1)),
                'is_active': bool(row.get('is_active')),
                'duration_days': row.get('duration_days'),
                'traffic_limit_gb': row.get('traffic_limit_gb'),
                'max_ips': row.get('max_ips'),
            }
            for row in get_all_tariffs(include_hidden=True)
        ]
        return _paginated(
            'trial_offers',
            tariffs,
            cursor,
            limit,
            extra={'view': 'eligible_tariffs'},
        )
    if key:
        try:
            offer_id = int(key)
        except ValueError as exc:
            raise ValueError('trial offer key must be an offer id') from exc
        offer = get_trial_offer_by_id(offer_id)
        if offer is None:
            return _unknown_key('trial_offers', f'unknown trial offer: {offer_id}')
        return {
            'status': 'ok',
            'scope': 'trial_offers',
            'usage_scope': get_trial_usage_scope(),
            'item': _trial_offer_state(offer),
        }
    offers = [_trial_offer_state(item) for item in get_all_trial_offers()]
    return _paginated(
        'trial_offers',
        offers,
        cursor,
        limit,
        extra={'usage_scope': get_trial_usage_scope()},
    )


def _extension_file_states(diagnostics: dict[str, Any]) -> list[dict[str, Any]]:
    loaded = set(diagnostics.get('last_load', {}).get('loaded') or [])
    failed = diagnostics.get('last_load', {}).get('failed') or {}
    registrations = diagnostics.get('registrations') or {}
    result = []
    for item in diagnostics.get('files') or []:
        name = str(item.get('file') or '')
        extension_id = str(item.get('extension') or Path(name).stem)
        validation = (
            validate_custom_extension_file(CUSTOM_EXTENSIONS_DIR / name)
            if item.get('status') == 'candidate'
            else {'ok': None, 'error': ''}
        )
        result.append({
            'file': name,
            'extension': extension_id,
            'status': item.get('status'),
            'validation_ok': validation.get('ok'),
            'validation_error': validation.get('error') or None,
            'loaded': extension_id in loaded,
            'load_error': failed.get(name),
            'registrations': registrations.get(extension_id, {}),
        })
    return result


def _inspect_extensions(cursor: int, limit: int) -> dict[str, Any]:
    from extension_tools.capabilities import inspection as extension_check_capabilities
    diagnostics = get_custom_extensions_diagnostics()
    core_events = dict(diagnostics.get('core_events') or {})
    deliveries = dict(core_events.get('deliveries') or {})
    core_events['deliveries'] = deliveries
    scheduled_tasks = dict(diagnostics.get('scheduled_tasks') or {})
    task_jobs = dict(scheduled_tasks.get('jobs') or {})
    scheduled_tasks['jobs'] = task_jobs
    for snapshot, list_names in (
        (core_events, ('subscriptions',)),
        (deliveries, ('handlers', 'issues')),
        (scheduled_tasks, ('registrations',)),
        (task_jobs, ('handlers', 'issues')),
    ):
        pagination = {}
        for name in list_names:
            page = _paginated('extensions', snapshot.get(name) or [], cursor, limit)
            snapshot[name] = page['items']
            pagination[name] = {
                key: page[key] for key in ('cursor', 'limit', 'total', 'next_cursor')
            }
        snapshot['pagination'] = pagination
    last_load = diagnostics.get('last_load') or {}
    loader = {
        'configured_value': diagnostics.get('configured_value'),
        'configured_enabled': diagnostics.get('configured_enabled'),
        'runtime_loader_enabled': diagnostics.get('runtime_loader_enabled'),
        'restart_required': diagnostics.get('restart_required'),
        'directory_status': diagnostics.get('directory_status'),
        'last_load': {
            'loaded_count': len(last_load.get('loaded') or []),
            'failed_count': len(last_load.get('failed') or {}),
            'skipped': bool(last_load.get('skipped')),
            'reason': last_load.get('reason') or '',
            'loader_enabled': bool(last_load.get('loader_enabled')),
            'directory_fingerprint': last_load.get('directory_fingerprint') or '',
        },
    }
    files = _extension_file_states(diagnostics)
    if loader['directory_status'] == 'not_directory':
        loader['next_action'] = 'The extension path is not a directory. Ask the administrator to check it.'
    elif any(item.get('status') == 'invalid_filename' or item.get('validation_ok') is False for item in files):
        loader['next_action'] = 'Resolve invalid_filename and validation_error before enabling the loader or restarting.'
    elif loader['last_load']['failed_count']:
        loader['next_action'] = 'Review load_error for failed extensions. Verify the next load before reporting success.'
    elif loader['restart_required']:
        loader['next_action'] = 'Saved changes are pending. Inspect extensions again after a bot restart.'
    return _paginated(
        'extensions',
        files,
        cursor,
        limit,
        extra={
            'loader': loader,
            'user_registration_before_guards': diagnostics.get('user_registration_before_guards') is True,
            'page_classification': diagnostics.get('page_classification') or {},
            'core_events': core_events,
            'scheduled_tasks': scheduled_tasks,
            'task_capabilities': diagnostics.get('task_capabilities') or {},
            'account_capabilities': diagnostics.get('account_capabilities') or {},
            'shared_modules': diagnostics.get('shared_modules') or {},
            'extension_check': extension_check_capabilities(),
            'messaging_capabilities': diagnostics.get('messaging_capabilities') or {},
            'input_capabilities': diagnostics.get('input_capabilities') or {},
            'sql_capabilities': diagnostics.get('sql_capabilities') or {},
            'telegram_capabilities': diagnostics.get('telegram_capabilities') or {},
            'panel_capabilities': diagnostics.get('panel_capabilities') or {},
            'finance_capabilities': diagnostics.get('finance_capabilities') or {},
        },
    )


def inspect_customization(args: dict[str, Any]) -> str:
    """Return one bounded read-only customization snapshot."""
    scope = str(args.get('scope') or '')
    if scope not in INSPECT_SCOPES:
        return _error('unsupported customization inspect scope')
    unknown = sorted(set(args) - {'scope', 'key', 'kind', 'cursor', 'limit'})
    if unknown:
        return _error(f'unknown inspect arguments: {unknown}')
    try:
        cursor, limit = _normalize_pagination(args)
        key_value = args.get('key')
        key = str(key_value).strip() if key_value is not None else None
        kind_value = args.get('kind')
        kind = str(kind_value).strip() if kind_value is not None else None
        if kind is not None and scope != 'page':
            raise ValueError(f'kind is not supported for scope={scope}')
        inspectors: dict[str, Callable[[], dict[str, Any]]] = {
            'page': lambda: _inspect_pages(key, cursor, limit, kind),
            'ui_texts': lambda: _inspect_ui_texts(key, cursor, limit),
            'settings': lambda: _inspect_settings(key, cursor, limit),
            'trial_offers': lambda: _inspect_trial_offers(key, cursor, limit),
            'extensions': lambda: _inspect_extensions(cursor, limit),
        }
        if scope == 'overview':
            from localization.discovery import describe
            extension_state = get_custom_extensions_diagnostics()
            payload = {
                'status': 'ok',
                'scope': 'overview',
                'localization': describe(),
                'customization_contract': 'customization_tools_v2',
                'customization_contracts': ['customization_tools_v2', 'customization_tools_v3'],
                'apply_operations': sorted(APPLY_OPERATIONS),
                'page_change_types': sorted(PAGE_CHANGE_FIELDS),
                'replace_scopes': list(REPLACE_SCOPES),
                'replace_rule_types': list(REPLACE_TYPES),
                'counts': {
                    'pages': len(get_page_keys()),
                    'pages_by_kind': get_page_kind_counts(),
                    'ui_texts': len(get_all_user_ui_texts()),
                    'settings': len(CUSTOM_SETTING_KEYS),
                    'trial_offers': (
                        len(get_all_trial_offers())
                        if is_trial_offer_storage_ready()
                        else None
                    ),
                    'extension_files': len(extension_state.get('files') or []),
                },
                'trial_storage_ready': is_trial_offer_storage_ready(),
                'extensions': {
                    'configured_value': extension_state.get('configured_value'),
                    'configured_enabled': extension_state.get('configured_enabled'),
                    'runtime_loader_enabled': extension_state.get('runtime_loader_enabled'),
                    'restart_required': extension_state.get('restart_required'),
                    'directory_status': extension_state.get('directory_status'),
                },
            }
        else:
            payload = inspectors[scope]()
        return inspection_result(payload, cursor, limit)
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error) as exc:
        return _error(str(exc))


def _unchanged(
    operation: str,
    read_back: Any,
    *,
    restart_required: bool = False,
    warnings: list[dict[str, Any]] | None = None,
) -> str:
    return _json_result({
        'warnings': warnings,
        'status': 'ok',
        'operation': operation,
        'changed': False,
        'backup_path': None,
        'restart_required': restart_required,
        'read_back': read_back,
    })


def _changed(
    operation: str,
    backup_path: str,
    read_back: Any,
    *,
    restart_required: bool = False,
    warnings: list[dict[str, Any]] | None = None,
) -> str:
    return _json_result({
        'warnings': warnings,
        'status': 'ok',
        'operation': operation,
        'changed': True,
        'backup_path': backup_path,
        'restart_required': restart_required,
        'read_back': read_back,
    })


def _page_create_matches(row: dict[str, Any], page: dict[str, Any]) -> bool:
    return all((
        row.get('page_kind') == PAGE_KIND_CUSTOM,
        row.get('text_default') == page['text'],
        row.get('image_default') == page['image'],
        row.get('media_type_default') == page['media_type'],
        _decode_json_or_raw(row.get('buttons_default')) == page['buttons'],
        _decode_json_or_raw(row.get('guard_names')) == page['guard_names'],
        _decode_json_or_raw(row.get('hook_names')) == page['hook_names'],
        row.get('text_custom') is None,
        row.get('image_custom') is None,
        row.get('media_type_custom') is None,
        row.get('buttons_custom') is None,
    ))


def _apply_page_create(args: dict[str, Any]) -> str:
    page_key = str(args.get('page_key') or '').strip()
    if not is_valid_custom_page_key(page_key):
        raise ValueError('page.create requires a valid custom_* page_key')
    if page_key in CORE_PAGE_KEYS:
        raise ValueError('page.create cannot use a reserved core page_key')
    if build_page_callback(page_key) is None:
        raise ValueError('page_key exceeds the Telegram callback_data limit')
    checks = PageChecks()
    page = _normalize_page_create_payload(page_key, args.get('page'), checks)
    before = get_page(page_key)
    if before is not None:
        if _page_create_matches(before, page):
            return _unchanged('page.create', _page_state(page_key), warnings=checks.warnings)
        raise ValueError(
            'page_key already exists with different content; use page.patch'
        )

    backup_path = create_bot_database_backup()
    if not create_custom_page(page_key, **page):
        raise RuntimeError('page.create did not insert a row')
    after = get_page(page_key)
    if after is None or not _page_create_matches(after, page):
        raise RuntimeError('page.create read-back mismatch')
    return _changed('page.create', backup_path, _page_state(page_key), warnings=checks.warnings)


def _mutate_content(
    transform: Callable[[dict[str, Any]], CustomizationChanges],
    *,
    scope: str,
    page_keys: list[str] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    with user_ui_text_cache_write_lock() if scope in {'all', 'ui_texts'} else nullcontext():
        return mutate_customization_data(
            transform,
            page_keys=page_keys,
            include_pages=scope in {"all", "pages"},
            include_ui_texts=scope in {"all", "ui_texts"},
            setting_keys=MESSAGE_TEMPLATE_KEYS if scope in {"all", "message_templates"} else (),
            dry_run=dry_run,
            backup=create_bot_database_backup,
            prepare_cache=prepare_user_ui_text_cache,
            publish_cache=publish_user_ui_text_cache,
        )


def _apply_page(args: dict[str, Any]) -> str:
    page_key = args.get("page_key")
    if not isinstance(page_key, str) or not page_key.strip():
        raise ValueError("page_key is required")

    def transform(snapshot: dict[str, Any]) -> CustomizationChanges:
        page = PagePatch(snapshot["pages"][page_key], backed_up_edit=True)
        page.apply(args.get("changes"))
        patch = page.patch()
        return CustomizationChanges(
            pages={page_key: patch} if patch else {},
            result={"operation": "page.patch", "page_key": page_key, "warnings": page.checks.warnings},
        )

    result = _mutate_content(transform, scope="pages", page_keys=[page_key])
    result["read_back"] = _page_state(page_key)
    return _json_result(result)


def replace_customization(args: dict[str, Any]) -> str:
    """Preview or atomically save ordered literal replacement rules."""
    try:
        scope, page_keys, rules = validate_replace_args(args)
        result = _mutate_content(
            lambda snapshot: prepare_replacement(snapshot, scope, rules),
            scope=scope, page_keys=page_keys, dry_run=args["dry_run"],
        )
        result["page_filter_count"] = len(page_keys) if page_keys is not None else None
        return _json_result(result)
    except (KeyError, TypeError, ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        return _error(str(exc))


def _apply_ui_text(args: dict[str, Any]) -> str:
    text_key = str(args.get('text_key') or '').strip()
    if not text_key or 'value' not in args:
        raise ValueError('text_key and value are required')
    warnings = []
    value = prepare_ui_value(text_key, args.get('value'), warnings)
    validate_user_ui_text_custom(text_key, value)

    def transform(snapshot: dict[str, Any]) -> CustomizationChanges:
        before = next((row for row in snapshot['ui_texts'] if row['text_key'] == text_key), None)
        if before is None:
            raise KeyError(f'unknown text_key: {text_key}')
        return CustomizationChanges(
            ui_texts={text_key: value} if before.get('text_custom') != value else {},
            result={'operation': 'ui_text.set', 'warnings': warnings},
        )

    result = _mutate_content(transform, scope='ui_texts')
    result['read_back'] = _ui_row(get_user_ui_text(text_key))
    return _json_result(result)


def _apply_setting(args: dict[str, Any]) -> str:
    key = str(args.get('setting_key') or '').strip()
    if 'value' not in args:
        raise ValueError('setting_key and value are required')
    warnings = []
    value = _validate_setting_value(key, args.get('value'), warnings=warnings)
    before = get_setting(key)
    if before == value:
        return _unchanged('setting.set', {'setting_key': key, 'value': before}, warnings=warnings)
    backup_path = create_bot_database_backup()
    if key.startswith('web_ui_'):
        from core.web_ui import set_presentation_setting
        set_presentation_setting(key.removeprefix('web_ui_'), value)
    else:
        set_setting(key, value)
    read_back = get_setting(key)
    if read_back != value:
        raise RuntimeError('setting read-back mismatch')
    return _changed(
        'setting.set',
        backup_path,
        {'setting_key': key, 'value': read_back},
        warnings=warnings,
    )


def _apply_trial_scope(args: dict[str, Any]) -> str:
    scope = str(args.get('scope') or '').strip()
    if scope not in _TRIAL_USAGE_SCOPES:
        raise ValueError('scope must be once_per_user or once_per_group')
    before = get_trial_usage_scope()
    if before == scope:
        return _unchanged('trial.scope.set', {'scope': before})
    backup_path = create_bot_database_backup()
    set_trial_usage_scope(scope)
    read_back = get_trial_usage_scope()
    if read_back != scope:
        raise RuntimeError('trial scope read-back mismatch')
    return _changed('trial.scope.set', backup_path, {'scope': read_back})


def _apply_trial_offer(operation: str, args: dict[str, Any]) -> str:
    if not is_trial_offer_storage_ready():
        raise RuntimeError('trial offer database schema is not ready')
    if operation == 'trial.offer.create':
        tariff_id = args.get('tariff_id')
        if isinstance(tariff_id, bool) or not isinstance(tariff_id, int):
            raise ValueError('tariff_id is required')
        _validate_trial_tariff(tariff_id)
        enabled = args.get('enabled', True)
        if not isinstance(enabled, bool):
            raise TypeError('enabled must be bool')
        backup_path = create_bot_database_backup()
        offer_id = create_trial_offer(tariff_id, enabled=enabled)
        after = get_trial_offer_by_id(offer_id)
        if (
            after is None
            or int(after.get('tariff_id') or 0) != tariff_id
            or bool(after.get('is_enabled')) != enabled
        ):
            raise RuntimeError('trial offer read-back mismatch')
        return _changed(operation, backup_path, _trial_offer_state(after))

    offer_id = args.get('offer_id')
    if isinstance(offer_id, bool) or not isinstance(offer_id, int):
        raise ValueError('offer_id is required')
    before = get_trial_offer_by_id(offer_id)
    if before is None:
        raise KeyError(f'unknown trial offer: {offer_id}')
    if bool(before.get('is_primary')):
        raise ValueError('the primary trial offer is protected')
    if operation == 'trial.offer.delete':
        backup_path = create_bot_database_backup()
        if not delete_trial_offer(offer_id):
            raise RuntimeError('trial offer was not deleted')
        if get_trial_offer_by_id(offer_id) is not None:
            raise RuntimeError('trial offer delete read-back mismatch')
        return _changed(operation, backup_path, {'offer_id': offer_id, 'exists': False})

    tariff_id = args.get('tariff_id')
    enabled = args.get('enabled')
    if tariff_id is None and enabled is None:
        raise ValueError('tariff_id or enabled is required')
    if tariff_id is not None and (isinstance(tariff_id, bool) or not isinstance(tariff_id, int)):
        raise TypeError('tariff_id must be an integer')
    if tariff_id is not None:
        _validate_trial_tariff(tariff_id)
    if enabled is not None and not isinstance(enabled, bool):
        raise TypeError('enabled must be bool')
    unchanged = (
        (tariff_id is None or int(before['tariff_id']) == tariff_id)
        and (enabled is None or bool(before['is_enabled']) == enabled)
    )
    if unchanged:
        return _unchanged(operation, _trial_offer_state(before))
    backup_path = create_bot_database_backup()
    if not update_trial_offer(offer_id, tariff_id=tariff_id, enabled=enabled):
        raise RuntimeError('trial offer was not updated')
    after = get_trial_offer_by_id(offer_id)
    if (
        after is None
        or (tariff_id is not None and int(after.get('tariff_id') or 0) != tariff_id)
        or (enabled is not None and bool(after.get('is_enabled')) != enabled)
    ):
        raise RuntimeError('trial offer read-back mismatch')
    return _changed(operation, backup_path, _trial_offer_state(after))


def _validate_trial_tariff(tariff_id: int) -> None:
    tariff = get_tariff_by_id(int(tariff_id))
    if tariff is None:
        raise ValueError('trial tariff does not exist')
    if tariff.get('system_type') is not None:
        raise ValueError('system tariffs cannot be used for trial offers')


def _extension_validation() -> dict[str, Any]:
    if not CUSTOM_EXTENSIONS_DIR.exists():
        return {
            'ok': True,
            'directory_status': 'directory_missing',
            'files': [],
        }
    if not CUSTOM_EXTENSIONS_DIR.is_dir():
        return {'ok': False, 'directory_status': 'not_directory', 'files': []}
    files = [
        validate_custom_extension_file(path)
        for path in sorted(CUSTOM_EXTENSIONS_DIR.glob('*.py'))
        if not path.name.startswith('_')
    ]
    return {
        'ok': all(item.get('ok') for item in files),
        'directory_status': 'ok',
        'files': files,
    }


def _expected_extension_files(args: dict[str, Any]) -> set[str]:
    raw = args.get('expected_extension_files') or []
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise TypeError('expected_extension_files must be an array of filenames')
    normalized = {item.strip() for item in raw if item.strip()}
    if any(Path(item).name != item or not item.endswith('.py') for item in normalized):
        raise ValueError('expected_extension_files must contain plain .py filenames')
    return normalized


def _apply_extension_loader(args: dict[str, Any]) -> str:
    enabled = args.get('enabled')
    if not isinstance(enabled, bool):
        raise TypeError('enabled is required and must be bool')
    confirmed = args.get('confirm_all_existing_extensions', False)
    if not isinstance(confirmed, bool):
        raise TypeError('confirm_all_existing_extensions must be bool')
    diagnostics_before = get_custom_extensions_diagnostics()
    configured_before = bool(diagnostics_before.get('configured_enabled'))
    if configured_before == enabled:
        restart_required = bool(diagnostics_before.get('restart_required'))
        return _unchanged(
            'extensions.loader.set',
            {
                'configured_value': diagnostics_before.get('configured_value'),
                'configured_enabled': configured_before,
                'runtime_loader_enabled': diagnostics_before.get('runtime_loader_enabled'),
                'restart_required': restart_required,
            },
            restart_required=restart_required,
        )

    validation: dict[str, Any] | None = None
    if enabled:
        validation = _extension_validation()
        if not validation['ok']:
            return _json_result({
                'status': 'validation_failed',
                'operation': 'extensions.loader.set',
                'changed': False,
                'backup_path': None,
                'restart_required': False,
                'validation': validation,
            })
        expected = _expected_extension_files(args)
        existing = {
            str(item.get('file') or '')
            for item in validation.get('files') or []
            if item.get('file')
        }
        unrelated = sorted(existing - expected)
        if unrelated and not confirmed:
            return _json_result({
                'status': 'confirmation_required',
                'operation': 'extensions.loader.set',
                'changed': False,
                'backup_path': None,
                'restart_required': False,
                'unrelated_extension_files': unrelated,
                'validation': validation,
            })

    backup_path = create_bot_database_backup()
    set_setting(CUSTOM_EXTENSIONS_ENABLED_SETTING, '1' if enabled else '0')
    diagnostics_after = get_custom_extensions_diagnostics()
    if bool(diagnostics_after.get('configured_enabled')) != enabled:
        raise RuntimeError('extension loader setting read-back mismatch')
    return _changed(
        'extensions.loader.set',
        backup_path,
        {
            'configured_value': diagnostics_after.get('configured_value'),
            'configured_enabled': diagnostics_after.get('configured_enabled'),
            'runtime_loader_enabled': diagnostics_after.get('runtime_loader_enabled'),
            'restart_required': diagnostics_after.get('restart_required'),
            'validation': validation,
        },
        restart_required=bool(diagnostics_after.get('restart_required')),
    )


def apply_customization(args: dict[str, Any]) -> str:
    """Apply one allowlisted mutation with backup and read-back."""
    operation = str(args.get('operation') or '')
    if operation not in APPLY_OPERATIONS:
        return _error('unsupported customization apply operation')
    unknown = sorted(set(args) - _APPLY_ARGUMENTS[operation])
    if unknown:
        return _error(f'unknown arguments for {operation}: {unknown}')
    handlers: dict[str, Callable[[], str]] = {
        'page.create': lambda: _apply_page_create(args),
        'page.patch': lambda: _apply_page(args),
        'ui_text.set': lambda: _apply_ui_text(args),
        'setting.set': lambda: _apply_setting(args),
        'trial.scope.set': lambda: _apply_trial_scope(args),
        'trial.offer.create': lambda: _apply_trial_offer(operation, args),
        'trial.offer.update': lambda: _apply_trial_offer(operation, args),
        'trial.offer.delete': lambda: _apply_trial_offer(operation, args),
        'extensions.loader.set': lambda: _apply_extension_loader(args),
    }
    try:
        return handlers[operation]()
    except (KeyError, TypeError, ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        return _error(str(exc))


def execute_customization_tool(tool: str, args: dict[str, Any]) -> str:
    """Dispatch one typed customization tool without a generic fallback."""
    if not isinstance(args, dict):
        return _error('tool arguments must be an object')
    if tool == 'satellite_customization_inspect':
        return inspect_customization(args)
    if tool == 'satellite_customization_apply':
        return apply_customization(args)
    if tool == 'satellite_customization_replace':
        return replace_customization(args)
    return _error(f'unknown typed customization tool: {tool}')
