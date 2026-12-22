"""Durable staged editor used by the contextual Yadreno Admin skill."""

from __future__ import annotations

from localization import text as _tr

import asyncio
import copy
import hashlib
import json
import secrets
import time
from typing import Any, Callable, Optional

from bot.utils.placeholders import get_placeholder_contract

from bot.services.broadcast_buttons import (
    broadcast_templates, button_settings, button_state, change_buttons,
)
from bot.services.broadcast_content import (
    BROADCAST_KIND_MESSAGE,
    BROADCAST_KIND_POLL,
    normalize_broadcast_content,
)
from bot.services.broadcast_audience import (
    broadcast_audience_state,
    broadcast_filter_summary,
)
from bot.services.broadcast_validation import (
    BroadcastValidationError,
    validate_broadcast_message,
    validate_generated_poll,
)
from database.requests import (
    apply_broadcast_editor_stage,
    BroadcastFilterError,
    compare_and_swap_broadcast_stage,
    count_users_for_broadcast,
    delete_broadcast_confirmation,
    delete_broadcast_editor_stage,
    get_broadcast_confirmation_raw,
    get_broadcast_editor_snapshot,
    insert_broadcast_stage_if_absent,
    normalize_broadcast_filters,
    pop_broadcast_confirmation_raw,
    set_broadcast_confirmation_raw,
)

BROADCAST_STAGE_TTL_SECONDS = 24 * 60 * 60
BROADCAST_CONFIRM_TTL_SECONDS = 10 * 60
BROADCAST_STAGE_SCHEMA_VERSION = 2

DEFAULT_BROADCAST_STYLE_PROFILE: dict[str, Any] = {
    "schema_version": 1,
    "tone": "friendly_professional",
    "address": "polite_you",
    "emoji_level": "medium",
    "length": "compact",
    "headline": "emoji_bold",
    "paragraphs": "short",
    "cta": "direct_calm",
    "use_lists": True,
    "custom_instructions": "",
}

_STYLE_ENUMS = {
    "tone": frozenset({
        "friendly_professional",
        "professional",
        "friendly",
        "empathetic",
        "formal",
        "informal",
    }),
    "address": frozenset({"polite_you", "informal_you", "neutral"}),
    "emoji_level": frozenset({"none", "low", "medium", "high"}),
    "length": frozenset({"compact", "standard", "detailed"}),
    "headline": frozenset({"none", "bold", "emoji_bold"}),
    "paragraphs": frozenset({"short", "standard"}),
    "cta": frozenset({"direct_calm", "direct", "soft", "none"}),
}
_STYLE_KEYS = frozenset(DEFAULT_BROADCAST_STYLE_PROFILE)


class BroadcastEditorError(ValueError):
    """Raised for invalid stage actions or stale local state."""


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def validate_style_profile(data: Any, *, partial: bool = False) -> dict[str, Any]:
    """Validate a complete style profile or an agent-authored patch."""
    if not isinstance(data, dict):
        raise BroadcastEditorError(_tr('broadcast_editor.validate_style_profile.1'))
    unknown = set(data) - _STYLE_KEYS
    if unknown:
        raise BroadcastEditorError(_tr('broadcast_editor.validate_style_profile.2') + ", ".join(sorted(unknown)))
    profile = dict(data) if partial else {**DEFAULT_BROADCAST_STYLE_PROFILE, **data}
    for key, allowed in _STYLE_ENUMS.items():
        if key in profile and profile[key] not in allowed:
            raise BroadcastEditorError(_tr('broadcast_editor.validate_style_profile.3', p0=f'{key}'))
    if "schema_version" in profile and profile["schema_version"] != 1:
        raise BroadcastEditorError(_tr('broadcast_editor.validate_style_profile.4'))
    if "use_lists" in profile and not isinstance(profile["use_lists"], bool):
        raise BroadcastEditorError(_tr('broadcast_editor.validate_style_profile.5'))
    if "custom_instructions" in profile:
        instructions = profile["custom_instructions"]
        if not isinstance(instructions, str):
            raise BroadcastEditorError(_tr('broadcast_editor.validate_style_profile.6'))
        if len(instructions) > 1000:
            raise BroadcastEditorError(_tr('broadcast_editor.validate_style_profile.7'))
    return profile


def load_broadcast_style_profile(raw: Optional[str] = None) -> dict[str, Any]:
    """Load a valid style profile, falling back after damaged JSON."""
    if raw is None:
        raw = get_broadcast_editor_snapshot(0).get("style")
    try:
        data = json.loads(raw) if raw else {}
        return validate_style_profile(data)
    except (TypeError, json.JSONDecodeError, BroadcastEditorError):
        return copy.deepcopy(DEFAULT_BROADCAST_STYLE_PROFILE)


def style_profile_summary(profile: dict[str, Any]) -> str:
    """Return a short Russian description for the admin broadcast screen."""
    emoji_labels = {"none": _tr('broadcast_editor.style_profile_summary.1'), "low": _tr('broadcast_editor.style_profile_summary.2'), "medium": _tr('broadcast_editor.style_profile_summary.3'), "high": _tr('broadcast_editor.style_profile_summary.4')}
    length_labels = {"compact": _tr('broadcast_editor.style_profile_summary.5'), "standard": _tr('broadcast_editor.style_profile_summary.6'), "detailed": _tr('broadcast_editor.style_profile_summary.7')}
    tone_labels = {
        "friendly_professional": _tr('broadcast_editor.style_profile_summary.8'),
        "professional": _tr('broadcast_editor.style_profile_summary.9'),
        "friendly": _tr('broadcast_editor.style_profile_summary.10'),
        "empathetic": _tr('broadcast_editor.style_profile_summary.11'),
        "formal": _tr('broadcast_editor.style_profile_summary.12'),
        "informal": _tr('broadcast_editor.style_profile_summary.13'),
    }
    return ", ".join((
        tone_labels.get(str(profile.get("tone")), str(profile.get("tone"))),
        emoji_labels.get(str(profile.get("emoji_level")), str(profile.get("emoji_level"))),
        length_labels.get(str(profile.get("length")), str(profile.get("length"))),
    ))


def _parse_content(raw: Optional[str]) -> Optional[dict[str, Any]]:
    if not raw:
        return None
    try:
        return normalize_broadcast_content(json.loads(raw))
    except (TypeError, json.JSONDecodeError):
        return None


def _working_filter_keys(
    snapshot: dict[str, Optional[str]],
) -> tuple[str, ...]:
    """Read only the canonical JSON-array form used by working settings."""
    return normalize_broadcast_filters(
        snapshot.get("filters"),
        allow_legacy=False,
    )


def _new_stage(snapshot: dict[str, Optional[str]]) -> dict[str, Any]:
    now = int(time.time())
    try:
        filter_keys = _working_filter_keys(snapshot)
    except BroadcastFilterError:
        # The state payload will expose the damaged working selection and keep
        # launch/save fail-closed until the administrator explicitly replaces it.
        filter_keys = ()
    return {
        "schema_version": BROADCAST_STAGE_SCHEMA_VERSION,
        "base_config_revision": _safe_int(snapshot.get("config_revision")),
        "stage_revision": 0,
        "created_at": now,
        "updated_at": now,
        "content": _parse_content(snapshot.get("content")),
        "buttons": button_settings(snapshot.get("buttons")),
        "filters": list(filter_keys),
        "default_style_patch": {},
        "one_off_style_override": {},
        "dirty_fields": [],
        "style_rewrite_required": False,
    }


def _parse_stage(raw: Optional[str]) -> Optional[dict[str, Any]]:
    if not raw:
        return None
    try:
        stage = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(stage, dict) or stage.get("schema_version") not in {1, 2}:
        return None
    if not isinstance(stage.get("dirty_fields"), list):
        return None
    try:
        if stage.get("schema_version") == 1:
            if "filter" not in stage:
                return None
            filter_keys = normalize_broadcast_filters(stage["filter"])
        else:
            if not isinstance(stage.get("filters"), list):
                return None
            filter_keys = normalize_broadcast_filters(stage["filters"])
    except BroadcastFilterError:
        return None
    stage["schema_version"] = BROADCAST_STAGE_SCHEMA_VERSION
    stage["filters"] = list(filter_keys)
    stage.pop("filter", None)
    stage["content"] = normalize_broadcast_content(stage.get("content"))
    try:
        stage["default_style_patch"] = validate_style_profile(
            stage.get("default_style_patch") or {}, partial=True
        )
        stage["one_off_style_override"] = validate_style_profile(
            stage.get("one_off_style_override") or {}, partial=True
        )
    except BroadcastEditorError:
        return None
    stage["base_config_revision"] = _safe_int(stage.get("base_config_revision"))
    stage["stage_revision"] = _safe_int(stage.get("stage_revision"))
    stage["created_at"] = _safe_int(stage.get("created_at"))
    stage["updated_at"] = _safe_int(stage.get("updated_at"))
    stage["style_rewrite_required"] = bool(stage.get("style_rewrite_required"))
    stage["dirty_fields"] = sorted({str(item) for item in stage["dirty_fields"]})
    return stage


def ensure_broadcast_editor_stage(telegram_id: int) -> tuple[dict[str, Any], dict[str, Optional[str]]]:
    """Return a durable non-expired stage, creating or rebasing when safe."""
    snapshot = get_broadcast_editor_snapshot(telegram_id)
    stage = _parse_stage(snapshot.get("stage"))
    now = int(time.time())
    expired = bool(stage and now - stage.get("updated_at", 0) >= BROADCAST_STAGE_TTL_SECONDS)
    config_revision = _safe_int(snapshot.get("config_revision"))
    clean_stale = bool(
        stage
        and not stage.get("dirty_fields")
        and stage.get("base_config_revision") != config_revision
    )
    if stage is None or expired or clean_stale:
        if snapshot.get("stage") is not None:
            delete_broadcast_editor_stage(telegram_id)
        candidate = _new_stage(snapshot)
        insert_broadcast_stage_if_absent(telegram_id, _json_dumps(candidate))
        snapshot = get_broadcast_editor_snapshot(telegram_id)
        stage = _parse_stage(snapshot.get("stage")) or candidate
    stage["buttons"] = button_settings(stage.get("buttons", snapshot.get("buttons")))
    return stage, snapshot


def _effective_style(stage: dict[str, Any], snapshot: dict[str, Optional[str]]) -> dict[str, Any]:
    profile = load_broadcast_style_profile(snapshot.get("style"))
    profile.update(stage.get("default_style_patch") or {})
    profile.update(stage.get("one_off_style_override") or {})
    return validate_style_profile(profile)


def _validate_stage_content(content: Optional[dict[str, Any]]) -> None:
    if not content:
        raise BroadcastEditorError(_tr('broadcast_editor.validate_stage_content.1'))
    if content.get("kind") == BROADCAST_KIND_MESSAGE:
        validate_broadcast_message(
            content.get("text"),
            has_photo=bool(content.get("photo_file_id")),
        )
        return
    if content.get("kind") == BROADCAST_KIND_POLL:
        if content.get("poll_source") == "generated":
            validate_generated_poll(content)
            return
        if not content.get("draft_chat_id") or not content.get("draft_message_id"):
            raise BroadcastEditorError(_tr('broadcast_editor.validate_stage_content.2'))
        return
    raise BroadcastEditorError(_tr('broadcast_editor.validate_stage_content.3'))


def _material_state(content: Optional[dict[str, Any]]) -> dict[str, Any]:
    if not content:
        return {"kind": "none"}
    if content.get("kind") == BROADCAST_KIND_POLL:
        return {
            "kind": "poll",
            "question": str(content.get("question") or ""),
            "options": list(content.get("options") or []),
            "poll_type": str(content.get("poll_type") or "regular"),
            "is_anonymous": bool(content.get("is_anonymous", True)),
            "allows_multiple_answers": bool(content.get("allows_multiple_answers", False)),
            "generated": content.get("poll_source") == "generated",
        }
    return {
        "kind": "message",
        "text": str(content.get("text") or ""),
        "has_photo": bool(content.get("photo_file_id")),
    }


def _state_payload(
    stage: dict[str, Any],
    snapshot: dict[str, Optional[str]],
    *,
    status: str = "ok",
    changed_fields: Optional[list[str]] = None,
) -> dict[str, Any]:
    filter_keys = normalize_broadcast_filters(stage.get("filters") or [])
    current_config_revision = _safe_int(snapshot.get("config_revision"))
    config_conflict = stage.get("base_config_revision") != current_config_revision
    dirty_fields = list(stage.get("dirty_fields") or [])
    audience_error = ""
    try:
        _working_filter_keys(snapshot)
    except BroadcastFilterError:
        if "filter" not in dirty_fields:
            audience_error = (
                _tr('broadcast_editor.state_payload.1')
            )
    recipient_count = (
        0
        if audience_error
        else count_users_for_broadcast(filter_keys)
    )
    validation_error = ""
    try:
        _validate_stage_content(stage.get("content"))
    except (BroadcastEditorError, BroadcastValidationError) as error:
        validation_error = str(error)
    effective_style = _effective_style(stage, snapshot)
    audience = broadcast_audience_state(filter_keys, recipient_count)
    if audience_error:
        audience["launch_blocker"] = audience_error
    if not filter_keys:
        legacy_filter_key = "all"
    elif len(filter_keys) == 1:
        legacy_filter_key = filter_keys[0]
    else:
        legacy_filter_key = "multiple"
    return {
        "status": status,
        "stage_revision": int(stage.get("stage_revision") or 0),
        "base_config_revision": int(stage.get("base_config_revision") or 0),
        "config_revision": current_config_revision,
        "config_conflict": config_conflict,
        "changed_fields": changed_fields or [],
        "dirty_fields": dirty_fields,
        "material": _material_state(stage.get("content")),
        **({"selected_button_count": len(stage["buttons"]["selected"])} if stage.get("buttons", {}).get("selected") else {}),
        "placeholder_contract": get_placeholder_contract(include_events=True),
        "audience": audience,
        "filter": {
            "key": legacy_filter_key,
            "keys": list(filter_keys),
            "label": broadcast_filter_summary(filter_keys),
            "recipient_count": recipient_count,
        },
        "style": {
            "effective": effective_style,
            "summary": style_profile_summary(effective_style),
            "default_patch": dict(stage.get("default_style_patch") or {}),
            "one_off_override": dict(stage.get("one_off_style_override") or {}),
            "rewrite_required": bool(stage.get("style_rewrite_required")),
        },
        "validation_error": validation_error,
        "audience_error": audience_error,
        "ready_to_launch": bool(
            not validation_error
            and not audience_error
            and not config_conflict
            and not stage.get("style_rewrite_required")
            and recipient_count > 0
        ),
    }


def get_broadcast_editor_state(telegram_id: int, *, include_buttons: bool = False) -> dict[str, Any]:
    """Keep button discovery out of the automatically refreshed runtime context."""
    stage, snapshot = ensure_broadcast_editor_stage(telegram_id)
    payload = _state_payload(stage, snapshot)
    if include_buttons:
        payload["buttons"] = button_state(stage["buttons"])
    return payload


def _conflict_payload(telegram_id: int, status: str = "conflict") -> dict[str, Any]:
    stage, snapshot = ensure_broadcast_editor_stage(telegram_id)
    return _state_payload(stage, snapshot, status=status)


def _mutate_stage(
    telegram_id: int,
    expected_stage_revision: int,
    mutator: Callable[[dict[str, Any]], list[str]],
    *, prepared=None,
) -> dict[str, Any]:
    stage, snapshot = prepared if prepared is not None else ensure_broadcast_editor_stage(telegram_id)
    if stage["stage_revision"] != int(expected_stage_revision):
        return _state_payload(stage, snapshot, status="conflict")
    if stage["base_config_revision"] != _safe_int(snapshot.get("config_revision")):
        return _state_payload(stage, snapshot, status="config_conflict")

    updated = copy.deepcopy(stage)
    changed_fields = mutator(updated)
    updated["stage_revision"] = stage["stage_revision"] + 1
    updated["updated_at"] = int(time.time())
    success, _current_raw = compare_and_swap_broadcast_stage(
        telegram_id,
        stage["stage_revision"],
        _json_dumps(updated),
        expected_snapshot=snapshot if prepared is not None or "buttons" in changed_fields else None,
    )
    if not success:
        return _conflict_payload(telegram_id)
    refreshed = get_broadcast_editor_snapshot(telegram_id)
    return _state_payload(updated, refreshed, changed_fields=changed_fields)


def execute_broadcast_editor_action(telegram_id: int, args: dict[str, Any]) -> str:
    """Execute one allowlisted local editor action and return compact JSON."""
    action = str(args.get("action") or "")
    try:
        if action == "get_state":
            payload = get_broadcast_editor_state(telegram_id, include_buttons=args.get("include_buttons") is True)
        else:
            if "expected_stage_revision" not in args:
                raise BroadcastEditorError(_tr('broadcast_editor.execute_broadcast_editor_action.1'))
            expected = int(args["expected_stage_revision"])
            if action == "stage_message":
                payload = _stage_message(telegram_id, expected, args)
            elif action == "stage_buttons":
                payload = _stage_buttons(telegram_id, expected, args)
            elif action == "stage_poll":
                payload = _stage_poll(telegram_id, expected, args)
            elif action == "stage_filter":
                payload = _stage_filter(telegram_id, expected, args)
            elif action == "stage_style":
                payload = _stage_style(telegram_id, expected, args)
            else:
                raise BroadcastEditorError(_tr('broadcast_editor.execute_broadcast_editor_action.2'))
    except (BroadcastEditorError, BroadcastValidationError, TypeError, ValueError) as error:
        payload = {"status": "error", "error": str(error)}
    return _json_dumps(payload)


def stage_local_broadcast_photo(telegram_id: int, photo_file_id: str) -> dict[str, Any]:
    """Stage a Telegram-owned photo locally without exposing its file id to the hub."""
    file_id = str(photo_file_id or "").strip()
    if not 1 <= len(file_id) <= 2048:
        raise BroadcastEditorError(_tr('broadcast_editor.stage_local_broadcast_photo.1'))
    stage, _snapshot = ensure_broadcast_editor_stage(telegram_id)

    def mutate(updated: dict[str, Any]) -> list[str]:
        current = updated.get("content") or {}
        current_text = (
            str(current.get("text") or "")
            if current.get("kind") == BROADCAST_KIND_MESSAGE
            else ""
        )
        updated["content"] = {
            "kind": BROADCAST_KIND_MESSAGE,
            "text": current_text,
            "photo_file_id": file_id,
        }
        dirty = set(updated.get("dirty_fields") or [])
        dirty.add("material")
        updated["dirty_fields"] = sorted(dirty)
        return ["material"]

    return _mutate_stage(telegram_id, stage["stage_revision"], mutate)


async def replace_generated_photo(telegram_id, args, upload) -> str:
    """Check the revision on both sides of the asynchronous Telegram upload."""
    expected = args.get("expected_stage_revision")
    if type(expected) is not int or expected < 0:
        return _json_dumps({'status': 'error', 'error': _tr('broadcast_editor.execute_broadcast_editor_action.1')})
    stage, snapshot = await asyncio.to_thread(ensure_broadcast_editor_stage, telegram_id)
    if stage["stage_revision"] != expected or stage["base_config_revision"] != _safe_int(snapshot.get("config_revision")):
        status = "conflict" if stage["stage_revision"] != expected else "config_conflict"
        state = await asyncio.to_thread(_state_payload, stage, snapshot, status=status)
        return _json_dumps(state)
    file_id = await upload()
    try:
        updated = await asyncio.to_thread(_stage_message, telegram_id, expected, args, photo=file_id,
                                          prepared=(stage, snapshot))
    except (BroadcastValidationError, BroadcastEditorError) as error:
        return _json_dumps({"status": "error", "error": str(error)})
    return _json_dumps(updated)


def _stage_message(telegram_id: int, expected: int, args: dict[str, Any], *,
                   photo: str | None = None, prepared=None) -> dict[str, Any]:
    media_action = str(args.get("media_action") or "keep")
    if media_action not in {"keep", "remove"} and not (media_action == "replace" and photo):
        raise BroadcastEditorError(_tr('broadcast_editor.stage_message.1'))

    def mutate(stage: dict[str, Any]) -> list[str]:
        current = stage.get("content") or {}
        photo_file_id = (
            current.get("photo_file_id")
            if media_action == "keep" and current.get("kind") == BROADCAST_KIND_MESSAGE
            else None
        )
        photo_file_id = photo or photo_file_id
        preserve_caption = photo is not None and "message_text" not in args
        text = current.get("text", "") if preserve_caption else args.get("message_text")
        if text or not preserve_caption:
            text = validate_broadcast_message(text, has_photo=bool(photo_file_id))
        stage["content"] = {
            "kind": BROADCAST_KIND_MESSAGE,
            "text": text,
            "photo_file_id": photo_file_id,
        }
        dirty = set(stage.get("dirty_fields") or [])
        dirty.add("material")
        stage["dirty_fields"] = sorted(dirty)
        if not preserve_caption:
            stage["style_rewrite_required"] = False
        return ["material"]

    return _mutate_stage(telegram_id, expected, mutate, prepared=prepared)


def _stage_poll(telegram_id: int, expected: int, args: dict[str, Any]) -> dict[str, Any]:
    poll = validate_generated_poll(args.get("poll"))

    def mutate(stage: dict[str, Any]) -> list[str]:
        stage["content"] = poll
        dirty = set(stage.get("dirty_fields") or [])
        dirty.add("material")
        stage["dirty_fields"] = sorted(dirty)
        stage["style_rewrite_required"] = False
        return ["material"]

    return _mutate_stage(telegram_id, expected, mutate)


def _stage_buttons(telegram_id: int, expected: int, args: dict[str, Any]) -> dict[str, Any]:
    if type(args["expected_stage_revision"]) is not int or expected < 0:
        raise ValueError("expected_stage_revision must be a non-negative integer")

    def mutate(stage: dict[str, Any]) -> list[str]:
        stage["buttons"] = change_buttons(stage["buttons"], args.get("button_changes"))
        stage["dirty_fields"] = sorted(set(stage["dirty_fields"]) | {"buttons"})
        return ["buttons"]

    return _mutate_stage(telegram_id, expected, mutate)


def _stage_filter(telegram_id: int, expected: int, args: dict[str, Any]) -> dict[str, Any]:
    if "audience_filters" in args:
        raw_filters = args.get("audience_filters")
        if not isinstance(raw_filters, list):
            raise BroadcastEditorError(_tr('broadcast_editor.stage_filter.1'))
    else:
        legacy_filter = str(args.get("audience_filter") or "")
        raw_filters = [] if legacy_filter == "all" else [legacy_filter]
    try:
        filter_keys = normalize_broadcast_filters(raw_filters)
    except BroadcastFilterError as error:
        raise BroadcastEditorError(_tr('broadcast_editor.stage_filter.2')) from error

    def mutate(stage: dict[str, Any]) -> list[str]:
        stage["filters"] = list(filter_keys)
        dirty = set(stage.get("dirty_fields") or [])
        dirty.add("filter")
        stage["dirty_fields"] = sorted(dirty)
        return ["filter"]

    return _mutate_stage(telegram_id, expected, mutate)


def _stage_style(telegram_id: int, expected: int, args: dict[str, Any]) -> dict[str, Any]:
    scope = str(args.get("style_scope") or "")
    if scope not in {"default", "one_off"}:
        raise BroadcastEditorError(_tr('broadcast_editor.stage_style.1'))
    patch = validate_style_profile(args.get("style_patch"), partial=True)
    if not patch:
        raise BroadcastEditorError(_tr('broadcast_editor.stage_style.2'))

    def mutate(stage: dict[str, Any]) -> list[str]:
        key = "default_style_patch" if scope == "default" else "one_off_style_override"
        stage[key] = {**stage.get(key, {}), **patch}
        dirty = set(stage.get("dirty_fields") or [])
        dirty.add("style" if scope == "default" else "style_override")
        stage["dirty_fields"] = sorted(dirty)
        if (stage.get("content") or {}).get("kind") == BROADCAST_KIND_MESSAGE:
            stage["style_rewrite_required"] = True
        return ["style"]

    return _mutate_stage(telegram_id, expected, mutate)


def broadcast_stage_is_dirty(telegram_id: int) -> bool:
    """Return whether an administrator has unapplied staged changes."""
    stage, _snapshot = ensure_broadcast_editor_stage(telegram_id)
    return bool(stage.get("dirty_fields"))


def discard_broadcast_editor_stage(telegram_id: int) -> None:
    """Discard all unsaved editor changes and any pending confirmation."""
    delete_broadcast_editor_stage(telegram_id)
    delete_broadcast_confirmation(telegram_id)


def save_broadcast_editor_stage(telegram_id: int) -> dict[str, Any]:
    """Atomically apply the stage to working content/filter/default style."""
    stage, snapshot = ensure_broadcast_editor_stage(telegram_id)
    if stage["base_config_revision"] != _safe_int(snapshot.get("config_revision")):
        return _state_payload(stage, snapshot, status="config_conflict")
    dirty_fields = set(stage.get("dirty_fields") or [])
    if not dirty_fields:
        return _state_payload(stage, snapshot, status="saved")
    try:
        _working_filter_keys(snapshot)
    except BroadcastFilterError:
        if "filter" not in dirty_fields:
            return {
                "status": "error",
                "error": (
                    _tr('broadcast_editor.state_payload.1')
                ),
            }
    if stage.get("content") is not None or "material" in dirty_fields:
        try:
            _validate_stage_content(stage.get("content"))
        except (BroadcastEditorError, BroadcastValidationError) as error:
            return {"status": "error", "error": str(error)}
    if stage.get("style_rewrite_required"):
        return {
            "status": "error",
            "error": _tr('broadcast_editor.save_broadcast_editor_stage.1'),
        }

    current_style = load_broadcast_style_profile(snapshot.get("style"))
    default_patch = dict(stage.get("default_style_patch") or {})
    raw_style = None
    if default_patch:
        current_style.update(default_patch)
        raw_style = _json_dumps(validate_style_profile(current_style))

    next_config_revision = stage["base_config_revision"] + 1
    saved_stage = copy.deepcopy(stage)
    saved_stage["stage_revision"] += 1
    saved_stage["base_config_revision"] = next_config_revision
    saved_stage["updated_at"] = int(time.time())
    saved_stage["dirty_fields"] = []
    saved_stage["default_style_patch"] = {}
    result = apply_broadcast_editor_stage(
        telegram_id,
        expected_stage_revision=stage["stage_revision"],
        expected_config_revision=stage["base_config_revision"],
        raw_content=_json_dumps(stage["content"]),
        filter_keys=stage["filters"],
        raw_style=raw_style,
        raw_buttons=_json_dumps(stage["buttons"]) if "buttons" in dirty_fields else None,
        raw_saved_stage=_json_dumps(saved_stage),
    )
    if result.get("status") != "ok":
        return _conflict_payload(telegram_id, str(result.get("status") or "conflict"))
    refreshed = get_broadcast_editor_snapshot(telegram_id)
    return _state_payload(saved_stage, refreshed, status="saved")


def broadcast_material_hash(content: dict[str, Any], templates: list[dict] | None = None) -> str:
    """Return a stable digest without exposing broadcast material in callbacks."""
    material = [content, templates] if templates else content
    return hashlib.sha256(_json_dumps(material).encode("utf-8")).hexdigest()


def create_broadcast_confirmation(
    telegram_id: int, *, preview_hash: str | None = None, preview_revision: int | None = None,
) -> dict[str, Any]:
    """Create a ten-minute one-time confirmation bound to current working state."""
    snapshot = get_broadcast_editor_snapshot(telegram_id)
    content = _parse_content(snapshot.get("content"))
    _validate_stage_content(content)
    try:
        filter_keys = _working_filter_keys(snapshot)
    except BroadcastFilterError as error:
        raise BroadcastEditorError(
            _tr('broadcast_editor.create_broadcast_confirmation.1')
        ) from error
    recipient_count = count_users_for_broadcast(filter_keys)
    if recipient_count <= 0:
        raise BroadcastEditorError(
            _tr('broadcast.broadcast_empty_audience.1')
        )
    now = int(time.time())
    if not filter_keys:
        legacy_filter = "all"
    elif len(filter_keys) == 1:
        legacy_filter = filter_keys[0]
    else:
        legacy_filter = "multiple"
    confirmation = {
        "schema_version": 2,
        "token": secrets.token_urlsafe(18),
        "config_revision": _safe_int(snapshot.get("config_revision")),
        "material_hash": broadcast_material_hash(
            content or {}, broadcast_templates(content or {}, snapshot.get("buttons")),
        ),
        "filters": list(filter_keys),
        "filter": legacy_filter,
        "recipient_count": recipient_count,
        "created_at": now,
        "expires_at": now + BROADCAST_CONFIRM_TTL_SECONDS,
    }
    if preview_hash is not None and (confirmation["material_hash"] != preview_hash
                                     or confirmation["config_revision"] != preview_revision):
        raise BroadcastEditorError(_tr('broadcast.broadcast_confirm.3'))
    set_broadcast_confirmation_raw(telegram_id, _json_dumps(confirmation))
    return confirmation


def consume_valid_broadcast_confirmation(telegram_id: int, token: str) -> Optional[dict[str, Any]]:
    """Validate all bound launch fields and consume the matching token once."""
    raw = get_broadcast_confirmation_raw(telegram_id)
    if not raw:
        return None
    try:
        confirmation = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        delete_broadcast_confirmation(telegram_id)
        return None
    if (
        not isinstance(confirmation, dict)
        or confirmation.get("schema_version") != 2
        or confirmation.get("token") != token
    ):
        if isinstance(confirmation, dict) and confirmation.get("token") == token:
            delete_broadcast_confirmation(telegram_id)
        return None
    if _safe_int(confirmation.get("expires_at")) <= int(time.time()):
        delete_broadcast_confirmation(telegram_id)
        return None

    snapshot = get_broadcast_editor_snapshot(telegram_id)
    content = _parse_content(snapshot.get("content"))
    try:
        filter_keys = _working_filter_keys(snapshot)
    except BroadcastFilterError:
        delete_broadcast_confirmation(telegram_id)
        return None
    current = {
        "config_revision": _safe_int(snapshot.get("config_revision")),
        "material_hash": broadcast_material_hash(
            content or {}, broadcast_templates(content or {}, snapshot.get("buttons")),
        ),
        "filters": list(filter_keys),
        "recipient_count": count_users_for_broadcast(filter_keys),
    }
    if current["recipient_count"] <= 0:
        delete_broadcast_confirmation(telegram_id)
        return None
    if any(confirmation.get(key) != value for key, value in current.items()):
        delete_broadcast_confirmation(telegram_id)
        return None
    consumed = pop_broadcast_confirmation_raw(telegram_id, token)
    return confirmation if consumed else None
