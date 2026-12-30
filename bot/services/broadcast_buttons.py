"""Broadcast-only button preferences and typed, recipient-independent templates."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from urllib.parse import urlsplit

from bot.utils.custom_pages import build_page_callback
from bot.utils.page_renderer import MAX_BUTTONS_PER_ROW, get_page_data, render_button_templates
from bot.utils.page_routes import build_page_route_callback
from bot.utils.placeholders import get_template_placeholder_specs
from bot.utils.web_app_buttons import public_web_app_url, validate_web_app_url
from database import requests as db
from database.page_button_styles import BUTTON_COLORS, require_emoji_id

_NAVIGATION = {
    "cmd_my_keys", "cmd_buy", "cmd_trial", "cmd_referral", "cmd_help", "cmd_support",
    "cmd_show_id", "cmd_show_profile", "cmd_balance_topup", "cmd_back_main",
}
_FIELDS = {"label", "color", "icon_custom_emoji_id", "action_type", "action_value"}
_TOKENS = {
    "telegram_id", "bot_username", "telegram_link_domain", "web_app_url",
    "referral_link", "referral_link_url", "user_name", "user_username",
    "user_balance", "user_registered_at", "keys_total", "keys_active", "keys_expired",
}


def button_settings(raw=None) -> dict:
    """Load optional preferences independently of the working message and poll."""
    empty = {"selected": [], "extra": [], "overrides": {}, "rows": []}
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
        if not isinstance(data, dict) or any(type(data.get(k)) is not type(v) for k, v in empty.items()):
            return empty
        if (all(isinstance(k, str) for k in data["selected"])
                and all(isinstance(row, list) and all(isinstance(k, str) for k in row) for row in data["rows"])
                and all(isinstance(b, dict) and isinstance(b.get("id"), str) and b["id"].startswith("extra:")
                        and isinstance(b.get("permanent"), bool) for b in data["extra"])
                and all(isinstance(patch, dict) and patch.keys() <= _FIELDS
                        for patch in data["overrides"].values())):
            return data
    except ValueError:
        pass
    return empty


def _targets() -> dict:
    pages, routes = db.get_broadcast_page_targets()
    routes = {key for key in routes if build_page_route_callback(key)}
    internal = _NAVIGATION.copy()
    if "profile" not in routes:
        internal.discard("cmd_show_profile")
    for offer in db.get_all_trial_offers():
        if offer["is_enabled"]:
            internal.add(db.trial_offer_action_value(offer["offer_id"]))
    return {"internal": sorted(internal), "page": sorted(p for p in pages if build_page_callback(p)),
            "route": sorted(routes)}


def _validate(button: dict, targets: dict) -> None:
    label, kind, value = (button.get(k) for k in ("label", "action_type", "action_value"))
    if not isinstance(label, str) or not label.strip() or not isinstance(value, str) or not value.strip():
        raise ValueError("A button requires a non-empty label and action_value")
    if button.get("color", "secondary") not in BUTTON_COLORS:
        raise ValueError("Invalid button color")
    require_emoji_id(button.get("icon_custom_emoji_id"))
    sample = value
    for source in (label, value):
        for token, spec in get_template_placeholder_specs(source).items():
            if not spec or spec[0] not in _TOKENS or spec[1]:
                raise ValueError("Unsupported button placeholder")
            if spec[0] in {"referral_link", "web_app_url"}:
                sample = sample.replace(token, "https://example.org")
    if kind == "web_app":
        validate_web_app_url(value, template=True)
    elif kind == "url":
        url = urlsplit(sample)
        if (url.scheme not in {"https", "http", "tg"} or not url.hostname or url.username or url.password
                or "\\" in value or any(c.isspace() or ord(c) < 32 for c in value)
                or url.port is not None and not 1 <= url.port <= 65535):
            raise ValueError("Invalid button URL")
    elif value not in targets.get(kind, ()):
        raise ValueError("Unsupported or unavailable button action")


def _home_buttons() -> list[dict]:
    return (get_page_data("main") or {}).get("buttons", [])


def _catalog(config: dict, targets: dict, home: list[dict] | None = None) -> dict:
    """Only copy fields understood by the page renderer. Never copy callbacks."""
    result = {}
    for source in _home_buttons() if home is None else home:
        key = source.get("id")
        if not isinstance(key, str) or not key.strip():
            continue
        if source.get("is_hidden", False) is not False and key not in {"btn_trial", "btn_referral"}:
            continue
        if any(type(source.get(field, 0)) is not int for field in ("row", "col")):
            continue
        ref = "main:" + key
        base = {"action_type": "internal", **{k: source[k] for k in _FIELDS if k in source}}
        try:
            _validate(base, targets)
            if ref in config["overrides"]:
                base.update(config["overrides"][ref])
                _validate(base, targets)
        except (ValueError, TypeError):
            continue
        result[ref] = base
    for extra in config["extra"]:
        try:
            _validate(extra, targets)
        except (ValueError, TypeError):
            continue
        result[extra["id"]] = {k: extra[k] for k in _FIELDS if k in extra}
    return result


def _rows(config: dict, catalog: dict) -> list[list[str]]:
    remaining = set(config["selected"]) & catalog.keys()
    rows = []
    for row in config["rows"]:
        present = [k for k in row if k in remaining]
        if present:
            rows.append(present)
            remaining.difference_update(present)
    return rows + [[k] for k in catalog if k in remaining]


def button_state(config: dict) -> dict:
    """Expose templates only. Existing external destinations may contain private query data."""
    targets = _targets()
    catalog = _catalog(config, targets)
    permanent = {b["id"] for b in config["extra"] if b["permanent"]}
    items = []
    for key, button in catalog.items():
        fields = dict(button)
        if fields["action_type"] in ("url", "web_app"):
            fields.pop("action_value")
        items.append({"id": key, **fields, "selected": key in config["selected"],
                      "permanent": key.startswith("main:") or key in permanent,
                      "overridden": sorted(config["overrides"].get(key, {}))})
    return {"items": items, "rows": _rows(config, catalog), "custom_rows": config["rows"],
            "unavailable": sorted((set(config["selected"]) | {b["id"] for b in config["extra"]}) - catalog.keys()),
            "targets": targets, "placeholders": sorted(_TOKENS)}


def _remove(config, key):
    config["extra"] = [b for b in config["extra"] if b["id"] != key]
    config["rows"] = [[k for k in row if k != key] for row in config["rows"] if row != [key]]


def _select(config, key, enabled):
    selected = config["selected"]
    if not isinstance(enabled, bool):
        raise ValueError("enabled must be boolean")
    if enabled and key not in selected:
        selected.append(key)
    elif not enabled and key in selected:
        selected.remove(key)
        if any(b["id"] == key and not b["permanent"] for b in config["extra"]):
            _remove(config, key)


def _change(config: dict, change: dict, targets: dict, home: list[dict]) -> None:
    op, key = change.get("op"), change.get("id")
    fields = {
        "select": {"id", "enabled"}, "add": {"id", "button", "permanent", "enabled"},
        "update": {"id", "button", "permanent"}, "reset": {"id", "fields"},
        "remove": {"id"}, "layout": {"rows"},
    }
    if op not in fields or change.keys() - fields[op] - {"op"}:
        raise ValueError("Invalid button operation or fields")
    if op == "layout":
        rows = change.get("rows")
        if not isinstance(rows, list) or not all(isinstance(r, list) and 1 <= len(r) <= MAX_BUTTONS_PER_ROW for r in rows):
            raise ValueError("Use one or two buttons per row")
        keys = [k for row in rows for k in row]
        if len(set(keys)) != len(keys) or set(keys) - set(config["selected"]):
            raise ValueError("Layout must reference selected buttons once at most")
        config["rows"] = rows
        return
    if not isinstance(key, str):
        raise ValueError("Button id required")
    extra = next((b for b in config["extra"] if b["id"] == key), None)
    if op == "remove" and extra:
        _select(config, key, False)
        _remove(config, key)
        return
    if op == "reset" and key.startswith("main:"):
        if key not in config["overrides"] and key not in _catalog(config, targets, home):
            raise ValueError("Unknown main button")
        reset = change.get("fields", list(_FIELDS))
        if not isinstance(reset, list) or set(reset) - _FIELDS:
            raise ValueError("Invalid reset fields")
        if {"action_type", "action_value"}.intersection(reset):
            reset = [*reset, "action_type", "action_value"]
        patch = config["overrides"].get(key, {})
        for field in reset:
            patch.pop(field, None)
        if not patch:
            config["overrides"].pop(key, None)
        return
    if op == "select":
        if key not in _catalog(config, targets, home) and (change.get("enabled") or key not in config["selected"]):
            raise ValueError("Unknown button")
        _select(config, key, change.get("enabled"))
        return
    patch = change.get("button", {})
    if not isinstance(patch, dict) or patch.keys() - _FIELDS or not isinstance(change.get("permanent", False), bool):
        raise ValueError("Invalid button properties")
    if op == "update" and not patch and "permanent" not in change:
        raise ValueError("Provide a button patch or permanence")
    if ("action_type" in patch) != ("action_value" in patch):
        raise ValueError("Set action_type and action_value together")
    if op == "add" and not extra and re.fullmatch(r"extra:[a-z][a-z0-9_]{0,47}", key):
        extra = {"id": key, "permanent": change.get("permanent", False), **patch}
        config["extra"].append(extra)
        _select(config, key, change.get("enabled", True))
    elif op == "update" and extra:
        extra.update(patch, permanent=change.get("permanent", extra["permanent"]))
    elif op == "update" and key.startswith("main:") and "permanent" not in change:
        config["overrides"].setdefault(key, {}).update(patch)
    else:
        raise ValueError("Invalid button id or operation")
    if extra:
        _validate(extra, targets)
        if not extra["permanent"] and key not in config["selected"]:
            raise ValueError("Temporary buttons must be selected")
    elif key not in _catalog(config, targets, home):
        raise ValueError("Invalid main button or override")


def change_buttons(config: dict, changes: list) -> dict:
    if not isinstance(changes, list) or not changes or not all(isinstance(c, dict) for c in changes):
        raise ValueError("button_changes must be a non-empty array of objects")
    updated, targets, home = copy.deepcopy(config), _targets(), _home_buttons()
    for change in changes:
        _change(updated, change, targets, home)
    return updated


def selected_button_count(raw) -> int:
    config = button_settings(raw)
    if not config["selected"]:
        return 0
    return len(set(config["selected"]) & _catalog(config, _targets()).keys())


def manual_buttons(telegram_id: int, toggle: str = "") -> list[tuple[str, str, bool]]:
    """Bind compact toggle payloads to the displayed selection and stable source id."""
    snapshot = db.get_broadcast_editor_snapshot(telegram_id)
    try:
        revision = max(0, int(snapshot.get("config_revision") or 0))
    except ValueError:
        revision = 0
    config = button_settings(snapshot["buttons"])
    catalog = _catalog(config, _targets())
    items = []
    for key, button in catalog.items():
        token = hashlib.sha256(f"{revision}:{key}".encode()).hexdigest()[:20]
        selected = key in config["selected"]
        if token == toggle:
            _select(config, key, not selected)
            db.set_broadcast_buttons_with_revision(json.dumps(config, ensure_ascii=False), revision)
            return manual_buttons(telegram_id)
        items.append((token, button["label"], selected))
    return items


def broadcast_templates(content: dict, raw) -> list[dict]:
    """Freeze the effective keyboard for confirmation and for the entire batch."""
    if content.get("kind") == "poll":
        return []
    config = button_settings(raw)
    if not config["selected"]:
        return []
    catalog = _catalog(config, _targets())
    templates = []
    for row, keys in enumerate(_rows(config, catalog)):
        for col, key in enumerate(keys):
            button = dict(catalog[key], id=key, row=row, col=col)
            if "%web_app_url%" in button["action_value"].casefold():
                origin = public_web_app_url()
                if not origin:
                    continue
                button["action_value"] = re.sub("%web_app_url%", origin, button["action_value"], flags=re.I)
            if any(spec[0] in {"referral_link", "referral_link_url"}
                   for spec in get_template_placeholder_specs(button["action_value"]).values() if spec):
                button["requires_referral"] = True
            templates.append(button)
    return templates


async def broadcast_markup(templates: list[dict], telegram_id: int, bot):
    visible = []
    for button in templates:
        action = button["action_value"]
        trial = action == "cmd_trial" or button["id"] == "main:btn_trial"
        referral = action == "cmd_referral" or button["id"] == "main:btn_referral" or button.get("requires_referral")
        if trial and not db.can_use_primary_trial(telegram_id):
            continue
        if referral and not db.is_referral_enabled():
            continue
        visible.append(button)
    if visible:
        return await render_button_templates(visible, {
            "telegram_id": telegram_id,
            "bot_username": getattr(bot, "my_username", None) or getattr(bot, "username", None) or "",
        })
