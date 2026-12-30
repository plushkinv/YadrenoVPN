"""Fit one customization snapshot or confirmed write into the tool response."""
from __future__ import annotations

import json
from typing import Any


MAX_RESULT_CHARS = 12_000
_MAX_STRING = 8_000


def _encode(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(',', ':'), default=str)


def _bounded(payload: dict[str, Any], limit: int) -> dict[str, Any]:
    truncated = False

    def bound(value: Any) -> Any:
        nonlocal truncated
        if isinstance(value, str) and len(value) > limit:
            truncated = True
            return value[:limit] + '…'
        if isinstance(value, dict):
            return {key: bound(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [bound(item) for item in value]
        return value

    result = bound(payload)
    if truncated:
        result['content_truncated'] = True
    return result


def json_result(payload: dict[str, Any]) -> str:
    """Reduce read-back and examples before sacrificing a confirmed outcome."""
    data = dict(payload)
    if not data.get('warnings'):
        data.pop('warnings', None)
    bounded = _bounded(data, _MAX_STRING)
    rendered = _encode(bounded)
    partial_state = bounded.get('content_truncated') and 'read_back' in data
    if len(rendered) <= MAX_RESULT_CHARS and not partial_state:
        return rendered
    data['content_truncated'] = True
    if data.get('status') == 'ok' and 'operation' in data:
        state = data.get('read_back')
        if isinstance(state, dict):
            keys = {k: state[k] for k in ('page_key', 'text_key', 'setting_key', 'offer_id') if k in state}
            data['read_back'] = {**keys, 'inspect_required': True}
        if data.get('samples'):
            data.update(samples=[], samples_truncated=True)
        if data.get('warnings'):
            notices = data['warnings']
            data['warning_count'] = len(notices)
            data['warnings'] = notices[:10]
            data['warnings_truncated'] = len(notices) > 10
    for limit in (_MAX_STRING, 1000, 128):
        rendered = _encode(_bounded(data, limit))
        if len(rendered) <= MAX_RESULT_CHARS:
            return rendered
    compact = {key: data[key] for key in (
        'status', 'scope', 'operation', 'changed', 'changed_records', 'backup_path', 'restart_required',
        'dry_run', 'warning_count', 'cursor', 'total', 'next_cursor', 'error',
    ) if key in data}
    compact.update(content_truncated=True, reason='A single record exceeds the response limit.')
    return _encode(_bounded(compact, 1000))


def inspection_result(payload: dict[str, Any], cursor: int, limit: int) -> str:
    """Page the same detached snapshot, including nested lists, with no repeat DB reads."""
    scope = payload['scope']
    # A later catalog slice may be smaller. Continue button cursors even if
    # the unsliced keyboard would now fit alongside the remaining catalog.
    continuing_page = scope == 'page' and 'item' in payload and cursor > 0
    if not continuing_page and len(_encode(payload)) <= MAX_RESULT_CHARS:
        return json_result(payload)
    data = payload
    # Each entry holds the list owner, field, cursor metadata and original slice.
    lists: list[tuple[dict[str, Any], str, dict[str, Any], list[Any]]] = []

    def track(owner: dict[str, Any], key: str, meta: dict[str, Any]) -> None:
        lists.append((owner, key, meta, owner[key]))

    if 'items' in data:
        track(data, 'items', data)
    if scope == 'extensions':
        core, tasks = data['core_events'], data['scheduled_tasks']
        for owner in (core, core['deliveries'], tasks, tasks['jobs']):
            for name, meta in owner['pagination'].items():
                track(owner, name, meta)
    if scope == 'page' and 'item' in data:
        state = data['item']
        for info in state['effective']['collections'].values():
            if 'items' in info:
                track(info, 'items', info)
        for part, name in (('effective', 'buttons'), ('custom', 'buttons_custom')):
            owner = state[part]
            buttons = owner.get(name)
            if isinstance(buttons, list):
                meta = {'cursor': cursor, 'total': len(buttons)}
                owner['pagination'] = {name: meta}
                owner[name] = buttons[cursor:cursor + limit]
                track(owner, name, meta)
    if not lists:
        return json_result(data)

    for size in range(limit, 0, -1):
        for owner, name, meta, items in lists:
            owner[name] = items[:size]
            end = cursor + len(owner[name])
            meta.update(limit=size, next_cursor=end if end < meta['total'] else None)
        if scope == 'page' and 'items' in data and not any(row.get('render_allowed') is False for row in data['items']):
            data.pop('next_action', None)
        if scope == 'settings':
            if not any(row['setting_key'].startswith('web_ui_') for row in data['items']):
                data.pop('web_ui_contract', None)
            if not any('event_type' in row for row in data['items']):
                data.pop('placeholder_contract', None)
        if len(_encode(data)) <= MAX_RESULT_CHARS:
            return json_result(data)

    # Even one record can overflow (long strings or a large nested mapping).
    # Keep every cursor and identify any indivisible record that was omitted.
    for bound in (1000, 128):
        rendered = _encode(_bounded(data, bound))
        if len(rendered) <= MAX_RESULT_CHARS:
            return rendered
    data.update(content_truncated=True, reason='A single record exceeds the response limit.')
    for owner, name, _, _ in sorted(lists, key=lambda entry: -len(_encode(entry[0][entry[1]]))):
        if not owner[name]:
            continue
        item = owner[name][0]
        identity = ('id', 'file', 'page_key', 'text_key', 'setting_key', 'extension_id', 'offer_id')
        summary = {k: item[k] for k in identity if k in item} if isinstance(item, dict) else {}
        owner[name] = [{**summary, 'content_truncated': True}]
        rendered = _encode(_bounded(data, 1000))
        if len(rendered) <= MAX_RESULT_CHARS:
            return rendered
    return json_result(data)
