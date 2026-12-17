
from localization import text as _tr
import json
import sqlite3
import logging
import secrets
import string
import datetime
from typing import Optional, List, Dict, Any, Tuple
from .connection import get_db

logger = logging.getLogger(__name__)

KEY_NAME_PREFIX_SETTING = 'key_name_prefix'
MAX_KEY_CUSTOM_NAME_LENGTH = 30


def _unnamed_key_display(key):
    from bot.utils.user_ui_texts import render_ui_text
    return render_ui_text('key.name.draft' if not key['server_id'] else 'key.name.default', key_id=key['id'])

__all__ = [
    'get_user_vpn_keys',
    'get_vpn_key_by_id',
    'extend_vpn_key',
    'create_vpn_key_admin',
    'update_vpn_key_binding',
    'create_initial_vpn_key',
    'is_key_active',
    'is_traffic_exhausted',
    'get_all_active_keys_with_server',
    'get_active_keys_for_monthly_traffic_reset',
    'get_all_panel_sync_keys',
    'get_changed_traffic_limit_ids',
    'prepare_renewal_traffic',
    'confirm_renewal_traffic',
    'bulk_update_traffic',
    'apply_panel_import_batch',
    'update_key_traffic',
    'update_key_notified_pct',
    'reset_key_traffic_notification',
    'update_key_traffic_limit',
    'update_vpn_key_tariff_and_traffic_limit',
    'reissue_vpn_key_plan',
    'delete_vpn_key',
    'get_all_keys_with_server',
    'get_user_keys_for_display',
    'get_user_key_snapshot_stats',
    'get_key_details_for_user',
    'get_key_details_for_account',
    'update_key_custom_name',
    'add_days_to_first_active_key',
    'get_user_by_panel_email',
]

def get_user_vpn_keys(user_id: int) -> List[Dict[str, Any]]:
    """
    Receives all the user's VPN keys with data about the tariff and server.
    
    Args:
        user_id: Internal user ID (users.id)
    
    Returns:
        List of keys with full information
    """
    with get_db() as conn:
        cursor = conn.execute("""
            SELECT
                vk.id, vk.custom_name, vk.expires_at,
                vk.created_at, vk.panel_email, vk.sub_id,
                t.name as tariff_name, t.duration_days,
                s.name as server_name, s.id as server_id
            FROM vpn_keys vk
            LEFT JOIN tariffs t ON vk.tariff_id = t.id
            LEFT JOIN servers s ON vk.server_id = s.id
            WHERE vk.user_id = ?
            ORDER BY vk.expires_at DESC
        """, (user_id,))
        return [dict(row) for row in cursor.fetchall()]

def get_vpn_key_by_id(key_id: int) -> Optional[Dict[str, Any]]:
    """
    Receives a VPN key by ID with complete information.
    
    Args:
        key_id: Key ID
    
    Returns:
        Dictionary with key data or None
    """
    with get_db() as conn:
        cursor = conn.execute("""
            SELECT 
                vk.*,
                t.name as tariff_name, t.duration_days, t.price_minor,
                COALESCE(json_extract(ke.tariff_json, '$.traffic_limit_gb'), t.traffic_limit_gb) as tariff_traffic_limit_gb,
                COALESCE(json_extract(ke.tariff_json, '$.max_ips'), t.max_ips) as tariff_max_ips, COALESCE(json_extract(ke.tariff_json, '$.group_id'), t.group_id) as tariff_group_id,
                t.system_type as tariff_system_type,
                COALESCE((SELECT value FROM settings WHERE key = 'base_currency'), 'RUB') AS base_currency,
                s.name as server_name, s.host, s.port, s.web_base_path,
                s.login, s.password, s.protocol, s.api_token,
                s.panel_version, s.panel_checked_at, s.inbound_group_id,
                s.is_active as server_active,
                u.telegram_id, u.username, u.is_banned
            FROM vpn_keys vk
            LEFT JOIN key_entitlements ke ON ke.key_id = vk.id
            LEFT JOIN tariffs t ON vk.tariff_id = t.id
            LEFT JOIN servers s ON vk.server_id = s.id
            LEFT JOIN users u ON vk.user_id = u.id
            WHERE vk.id = ?
        """, (key_id,))
        row = cursor.fetchone()
        return dict(row) if row else None


def extend_vpn_key(
    key_id: int,
    days: int,
    *,
    finite_from_now_if_unlimited: bool = False,
) -> bool:
    """
    Extends the VPN key for the specified number of days.
    
    Args:
        key_id: Key ID
        days: Number of days to extend
    
    Returns:
        True if successful
    """
    with get_db() as conn:
        from .db_key_operations import _assert_key_mutation_ready
        _assert_key_mutation_ready(conn, key_id)
        normalized_days = int(days)
        modifier = f"{normalized_days:+} days"
        cursor = conn.execute("""
            UPDATE vpn_keys 
            SET expires_at = CASE
                WHEN ? = 0 THEN NULL
                WHEN expires_at IS NULL AND ? = 0 THEN NULL
                ELSE MAX(
                    datetime('now'),
                    datetime(
                        CASE
                            WHEN expires_at > datetime('now') THEN expires_at
                            ELSE datetime('now')
                        END,
                        ?
                    )
                )
            END
            WHERE id = ?
        """, (
            normalized_days,
            int(bool(finite_from_now_if_unlimited)),
            modifier,
            key_id,
        ))
        success = cursor.rowcount > 0
        if success:
            logger.info(f"Ключ ID {key_id} продлён на {days} дней")
        return success

def create_vpn_key_admin(
    user_id: int,
    server_id: int,
    tariff_id: int,
    panel_email: str,
    sub_id: str,
    days: int,
    traffic_limit: int = 0,
    traffic_limit_override: Optional[int] = None,
    max_ips_override: Optional[int] = None,
) -> int:
    """
    Creates a configured subscription key without payment.
    
    Args:
        user_id: Internal user ID
        server_id: Server ID
        tariff_id: Tariff ID
        panel_email: Logical client identifier in the panel
        sub_id: Subscription identifier shared by all client memberships
        days: Validity period in days
        traffic_limit: Traffic limit in bytes (0 = unlimited)
    
    Returns:
        Created key ID
    """
    with get_db() as conn:
        custom_name = _allocate_key_custom_name_with_conn(conn, user_id)
        cursor = conn.execute("""
            INSERT INTO vpn_keys
            (user_id, server_id, tariff_id, panel_email, sub_id,
             custom_name, expires_at, traffic_limit,
             traffic_limit_override, max_ips_override)
            VALUES (?, ?, ?, ?, ?, ?,
                    CASE WHEN ? = 0 THEN NULL
                         ELSE datetime('now', '+' || ? || ' days') END,
                    ?, ?, ?)
        """, (user_id, server_id, tariff_id, panel_email, sub_id,
              custom_name, days, days, traffic_limit,
              traffic_limit_override, max_ips_override))
        key_id = cursor.lastrowid
        logger.info(f"Администратор создал ключ ID {key_id} для user_id {user_id}")
        return key_id

def update_vpn_key_binding(
    key_id: int,
    server_id: int,
    panel_email: str,
    sub_id: str,
) -> bool:
    """Atomically binds a draft or replacement key to one subscription.

    Args:
        key_id: Key ID
        server_id: Target server ID
        panel_email: Logical panel client identifier
        sub_id: Non-empty subscription identifier

    Returns:
        True if successful
    """
    normalized_email = str(panel_email or '').strip()
    normalized_sub_id = str(sub_id or '').strip()
    if not normalized_email or not normalized_sub_id:
        raise ValueError('Configured subscription requires panel_email and sub_id')
    with get_db() as conn:
        from .db_key_operations import _assert_key_mutation_ready
        _assert_key_mutation_ready(conn, key_id)
        cursor = conn.execute(
            """
            UPDATE vpn_keys
            SET server_id = ?, panel_email = ?, sub_id = ?,
                renewal_base_limit = NULL, renewal_panel_offset = NULL
            WHERE id = ?
            """,
            (server_id, normalized_email, normalized_sub_id, key_id),
        )
        success = cursor.rowcount > 0
        if success:
            logger.info(
                "Ключ ID %s привязан к подписке на сервере %s",
                key_id,
                server_id,
            )
        return success

def _create_initial_vpn_key_with_conn(
    conn: sqlite3.Connection,
    user_id: int,
    tariff_id: int,
    days: int,
    traffic_limit: int = 0
) -> int:
    """Creates one draft key inside an existing database transaction."""
    custom_name = _allocate_key_custom_name_with_conn(conn, user_id)
    cursor = conn.execute("""
        INSERT INTO vpn_keys
        (user_id, tariff_id, custom_name, expires_at, created_at, traffic_limit)
        VALUES (?, ?, ?,
                CASE WHEN ? = 0 THEN NULL
                     ELSE datetime('now', '+' || ? || ' days') END,
                CURRENT_TIMESTAMP, ?)
    """, (user_id, tariff_id, custom_name, days, days, traffic_limit))
    return int(cursor.lastrowid)


def _allocate_key_custom_name_with_conn(
    conn: sqlite3.Connection,
    user_id: int,
) -> Optional[str]:
    """Allocates one per-user key number and builds its persisted display name."""
    cursor = conn.execute(
        """
        UPDATE users
        SET last_key_number = COALESCE(last_key_number, 0) + 1
        WHERE id = ?
        """,
        (int(user_id),),
    )
    if cursor.rowcount != 1:
        raise ValueError(f'User {user_id} does not exist')

    user_row = conn.execute(
        "SELECT last_key_number FROM users WHERE id = ?",
        (int(user_id),),
    ).fetchone()
    key_number = int(user_row['last_key_number'])
    setting_row = conn.execute(
        "SELECT value FROM settings WHERE key = ?",
        (KEY_NAME_PREFIX_SETTING,),
    ).fetchone()
    raw_prefix = setting_row['value'] if setting_row is not None else None
    has_line_break = (
        isinstance(raw_prefix, str)
        and ('\n' in raw_prefix or '\r' in raw_prefix)
    )
    prefix = raw_prefix.strip() if isinstance(raw_prefix, str) else ''
    if not prefix or has_line_break:
        logger.error(
            "New key %s for user %s has no generated name: invalid %s setting",
            key_number,
            user_id,
            KEY_NAME_PREFIX_SETTING,
        )
        return None

    custom_name = f'{prefix} {key_number}'
    if len(custom_name) > MAX_KEY_CUSTOM_NAME_LENGTH:
        logger.error(
            "New key %s for user %s has no generated name: effective name exceeds %s characters",
            key_number,
            user_id,
            MAX_KEY_CUSTOM_NAME_LENGTH,
        )
        return None
    return custom_name


def create_initial_vpn_key(
    user_id: int,
    tariff_id: int,
    days: int,
    traffic_limit: int = 0
) -> int:
    """
    Creates an initial (draft) VPN key without being tied to a server.
    The key is created immediately after payment.
    
    Args:
        user_id: User ID
        tariff_id: Tariff ID
        days: Validity period (days)
        traffic_limit: Traffic limit in bytes (0 = unlimited)
        
    Returns:
        Created key ID
    """
    with get_db() as conn:
        return _create_initial_vpn_key_with_conn(
            conn,
            user_id,
            tariff_id,
            days,
            traffic_limit,
        )

def is_key_active(key: dict) -> bool:
    """
    Checks the activity of the key (date + traffic).
    A single point of checking key status for the entire project.
    
    Args:
        key: Dictionary with key data (must contain expires_at, traffic_limit, traffic_used)
    
    Returns:
        True if the key is active
    """
    from datetime import datetime
    
    # Checking expiration date
    expires_at = key.get('expires_at')
    if expires_at:
        try:
            from datetime import timezone
            expires = datetime.fromisoformat(str(expires_at).replace('Z', '+00:00'))
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            if expires < now:
                return False
        except (ValueError, TypeError):

            pass
    
    # Traffic check
    traffic_limit = key.get('traffic_limit', 0) or 0
    traffic_used = key.get('traffic_used', 0) or 0
    if traffic_limit > 0 and traffic_used >= traffic_limit:
        return False
    
    return True

def is_traffic_exhausted(key: dict) -> bool:
    """
    Checks whether the key has exhausted traffic.
    
    Returns:
        True if traffic is exhausted (traffic_used >= traffic_limit > 0)
    """
    traffic_limit = key.get('traffic_limit', 0) or 0
    traffic_used = key.get('traffic_used', 0) or 0
    return traffic_limit > 0 and traffic_used >= traffic_limit

def get_all_active_keys_with_server() -> List[Dict[str, Any]]:
    """
    Retrieves all active keys with server data.
    For traffic synchronization scheduler.
    
    Returns:
        List of keys with server and user data
    """
    with get_db() as conn:
        cursor = conn.execute("""
            SELECT
                vk.id, vk.panel_email, vk.traffic_used, vk.traffic_limit,
                vk.renewal_base_limit, vk.renewal_panel_offset,
                vk.traffic_notified_pct, vk.custom_name,
                vk.tariff_id, vk.expires_at, vk.sub_id,
                vk.traffic_limit_override, vk.max_ips_override,
                COALESCE(json_extract(ke.tariff_json, '$.traffic_limit_gb'), t.traffic_limit_gb) AS tariff_traffic_limit_gb,
                COALESCE(json_extract(ke.tariff_json, '$.max_ips'), t.max_ips) AS tariff_max_ips, COALESCE(json_extract(ke.tariff_json, '$.group_id'), t.group_id) AS tariff_group_id,
                t.name AS tariff_name, t.system_type AS tariff_system_type,
                tg.monthly_traffic_reset_enabled,
                s.id as server_id, s.name as server_name,
                u.telegram_id, u.is_banned
            FROM vpn_keys vk
            LEFT JOIN key_entitlements ke ON ke.key_id = vk.id
            LEFT JOIN tariffs t ON vk.tariff_id = t.id
            LEFT JOIN tariff_groups tg ON COALESCE(json_extract(ke.tariff_json, '$.group_id'), t.group_id) = tg.id
            JOIN servers s ON vk.server_id = s.id
            JOIN users u ON vk.user_id = u.id
            WHERE (vk.expires_at > datetime('now') OR vk.expires_at IS NULL)
            AND vk.panel_email IS NOT NULL
            AND s.is_active = 1
        """)
        return [dict(row) for row in cursor.fetchall()]



def get_active_keys_for_monthly_traffic_reset() -> List[Dict[str, Any]]:
    """Returns every active key whose tariff group enables monthly reset."""
    with get_db() as conn:
        cursor = conn.execute(
            """
            SELECT
                vk.id, vk.server_id, vk.panel_email, vk.tariff_id,
                vk.expires_at, vk.traffic_limit, vk.traffic_used,
                vk.traffic_limit_override, vk.max_ips_override,
                COALESCE(json_extract(ke.tariff_json, '$.traffic_limit_gb'), t.traffic_limit_gb) AS tariff_traffic_limit_gb,
                COALESCE(json_extract(ke.tariff_json, '$.max_ips'), t.max_ips) AS tariff_max_ips,
                COALESCE(json_extract(ke.tariff_json, '$.group_id'), t.group_id) AS tariff_group_id,
                t.system_type AS tariff_system_type,
                tg.monthly_traffic_reset_enabled
            FROM vpn_keys vk
            LEFT JOIN key_entitlements ke ON ke.key_id = vk.id
            JOIN tariffs t ON t.id = vk.tariff_id
            JOIN tariff_groups tg ON tg.id = COALESCE(json_extract(ke.tariff_json, '$.group_id'), t.group_id)
            WHERE (vk.expires_at > datetime('now') OR vk.expires_at IS NULL)
              AND tg.monthly_traffic_reset_enabled = 1
            ORDER BY vk.id
            """
        )
        return [dict(row) for row in cursor.fetchall()]



def get_all_panel_sync_keys() -> List[Dict[str, Any]]:
    """Return all panel-linked keys on active servers, including expired keys."""
    with get_db() as conn:
        cursor = conn.execute("""
            SELECT
                vk.id, vk.panel_email, vk.traffic_used, vk.traffic_limit,
                vk.renewal_base_limit, vk.renewal_panel_offset,
                vk.traffic_notified_pct, vk.custom_name,
                vk.tariff_id, vk.expires_at, vk.sub_id,
                vk.traffic_limit_override, vk.max_ips_override,
                COALESCE(json_extract(ke.tariff_json, '$.traffic_limit_gb'), t.traffic_limit_gb) AS tariff_traffic_limit_gb,
                COALESCE(json_extract(ke.tariff_json, '$.max_ips'), t.max_ips) AS tariff_max_ips, COALESCE(json_extract(ke.tariff_json, '$.group_id'), t.group_id) AS tariff_group_id,
                t.system_type AS tariff_system_type,
                s.id AS server_id, s.name AS server_name,
                u.telegram_id, u.is_banned
            FROM vpn_keys vk
            LEFT JOIN key_entitlements ke ON ke.key_id = vk.id
            LEFT JOIN tariffs t ON vk.tariff_id = t.id
            JOIN servers s ON vk.server_id = s.id
            JOIN users u ON vk.user_id = u.id
            WHERE vk.panel_email IS NOT NULL
              AND s.is_active = 1
        """)
        return [dict(row) for row in cursor.fetchall()]


def get_all_keys_with_server() -> List[Dict[str, Any]]:
    """
    Receives ALL keys associated with the server (including expired ones).
    To synchronize remote keys.
    
    Returns:
        List of keys with server and user data
    """
    with get_db() as conn:
        cursor = conn.execute("""
            SELECT
                vk.id, vk.panel_email, vk.server_id, vk.sub_id,
                s.name as server_name,
                u.telegram_id
            FROM vpn_keys vk
            JOIN servers s ON vk.server_id = s.id
            JOIN users u ON vk.user_id = u.id
            WHERE vk.panel_email IS NOT NULL
            AND s.is_active = 1
        """)
        return [dict(row) for row in cursor.fetchall()]

def get_changed_traffic_limit_ids(keys) -> set[int]:
    """Recheck a whole batch after network I/O, before notifications or bulk actions."""
    observed = {key['id']: key['traffic_limit'] for key in keys if 'renewal_base_limit' in key}
    if not observed:
        return set()
    with get_db() as conn:
        rows = conn.execute('SELECT id, traffic_limit FROM vpn_keys WHERE id IN (SELECT value FROM json_each(?))',
                            (json.dumps(list(observed)),))
        return {row['id'] for row in rows if row['traffic_limit'] != observed[row['id']]}


def prepare_renewal_traffic(key, used: int, panel_used: int) -> bool:
    """Remember the counter offset before a write whose response can be lost."""
    with get_db() as conn:
        return conn.execute("""
            UPDATE vpn_keys SET renewal_panel_offset=:offset, traffic_used=:used,
                traffic_updated_at=CASE WHEN traffic_used<>:used THEN CURRENT_TIMESTAMP ELSE traffic_updated_at END
            WHERE id=:id AND server_id=:server_id AND panel_email=:panel_email AND sub_id=:sub_id
              AND traffic_limit=:traffic_limit AND renewal_base_limit=:renewal_base_limit
              AND traffic_used IS :traffic_used AND renewal_panel_offset IS :renewal_panel_offset
        """, {**key, 'used': used, 'offset': used - panel_used}).rowcount == 1


def confirm_renewal_traffic(key) -> bool:
    """A late panel acknowledgement must never release a newer purchase."""
    with get_db() as conn:
        return conn.execute("""
            UPDATE vpn_keys SET renewal_base_limit=NULL, renewal_panel_offset=NULL
            WHERE id=:id AND server_id=:server_id AND panel_email=:panel_email AND sub_id=:sub_id
              AND traffic_limit=:traffic_limit AND renewal_base_limit=:renewal_base_limit
        """, key).rowcount == 1


def bulk_update_traffic(updates: List[tuple]) -> None:
    """
    Massive traffic update for keys.
    
    Args:
        updates: List of tuples (traffic_used, key_id)
    """
    if not updates:
        return
    
    from .db_key_operations import get_pending_key_mutation_ids
    pending = get_pending_key_mutation_ids()
    updates = [(used, key_id, used) for used, key_id in updates if int(key_id) not in pending]
    with get_db() as conn:
        # A poll started before a renewal retry can finish after a fresher read.
        cursor = conn.executemany("""
            UPDATE vpn_keys
            SET traffic_used = ?, traffic_updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND COALESCE(traffic_used, 0) < ?
        """, updates)
        logger.info(f"Обновлён трафик для {cursor.rowcount} ключей")

def apply_panel_import_batch(updates: List[Dict[str, Any]]) -> int:
    """Atomically apply a normalized Panel -> DB import for one server."""
    if not updates:
        return 0

    rows = [
        (
            update.get('expires_at'),
            max(0, int(update.get('traffic_used', 0) or 0)),
            max(0, int(update.get('traffic_limit', 0) or 0)),
            int(update.get('traffic_notified_pct', 100) or 0),
            int(update['key_id']),
            update.get('renewal_base_limit'),
            update.get('expected_traffic_limit'),
        )
        for update in updates
    ]
    with get_db() as conn:
        cursor = conn.executemany("""
            UPDATE vpn_keys
            SET expires_at = ?,
                traffic_used = ?,
                traffic_limit = ?,
                traffic_notified_pct = ?,
                traffic_updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND renewal_base_limit IS ? AND traffic_limit IS COALESCE(?, traffic_limit)
        """, rows)
        applied = cursor.rowcount
    logger.info("Applied Panel -> DB state for %s keys", applied)
    return applied


def update_key_traffic(key_id: int, traffic_used: int) -> None:
    """
    Updates traffic for one key.
    
    Args:
        key_id: Key ID
        traffic_used: Traffic consumed in bytes
    """
    with get_db() as conn:
        conn.execute("""
            UPDATE vpn_keys 
            SET traffic_used = ?, traffic_updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (traffic_used, key_id))

def update_key_notified_pct(key_id: int, pct: int) -> None:
    """
    Updates the latest traffic notification threshold.
    
    Args:
        key_id: Key ID
        pct: Threshold in % (10, 5, 3, 2, 1, 0)
    """
    with get_db() as conn:
        conn.execute("""
            UPDATE vpn_keys SET traffic_notified_pct = ? WHERE id = ?
        """, (pct, key_id))

def reset_key_traffic_notification(key_id: int) -> None:
    """
    Resets traffic notifications and usage cache.
    Called only by intentional traffic-reset flows, such as the administrator
    reset action and enabled monthly quota resets.
    
    Args:
        key_id: Key ID
    """
    with get_db() as conn:
        from .db_key_operations import _assert_key_mutation_ready
        _assert_key_mutation_ready(conn, key_id)
        conn.execute("""
            UPDATE vpn_keys 
            SET traffic_notified_pct = 100, traffic_used = 0, traffic_updated_at = NULL,
                renewal_base_limit = NULL, renewal_panel_offset = NULL
            WHERE id = ?
        """, (key_id,))

def update_key_traffic_limit(key_id: int, traffic_limit_bytes: int) -> None:
    """
    Updates the traffic limit for the key.
    Used when replacing a key (remaining transfer) and during monthly reset.
    
    Args:
        key_id: Key ID
        traffic_limit_bytes: New traffic limit in bytes
    """
    with get_db() as conn:
        from .db_key_operations import _assert_key_mutation_ready
        _assert_key_mutation_ready(conn, key_id)
        conn.execute("""
            UPDATE vpn_keys SET traffic_limit = ?, renewal_base_limit = NULL, renewal_panel_offset = NULL
            WHERE id = ?
        """, (traffic_limit_bytes, key_id))

def update_vpn_key_tariff_and_traffic_limit(
    key_id: int,
    tariff_id: int,
    traffic_limit_bytes: int
) -> bool:
    """
    Applies the paid tariff to the existing key and adds a traffic package.

    traffic_limit_bytes=0 means purchasing unlimited. To switch from unlimited
    for a limit tariff, the new limit becomes traffic_used + purchased package,
    so that the user receives a full new balance from the current moment.
    """
    from .db_key_plans import renewal_traffic_values
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        from .db_key_operations import _assert_key_mutation_ready
        _assert_key_mutation_ready(conn, key_id)
        row = conn.execute("""
            SELECT traffic_limit, traffic_used, server_id, panel_email, sub_id,
                   renewal_base_limit, renewal_panel_offset
            FROM vpn_keys
            WHERE id = ?
        """, (key_id,)).fetchone()
        if not row:
            return False

        new_limit, base, offset = renewal_traffic_values(row, traffic_limit_bytes)
        cursor = conn.execute("""
            UPDATE vpn_keys
            SET tariff_id = ?,
                traffic_limit = ?,
                renewal_base_limit = ?,
                renewal_panel_offset = ?,
                traffic_limit_override = NULL,
                max_ips_override = NULL,
                traffic_notified_pct = 100
            WHERE id = ?
        """, (tariff_id, new_limit, base, offset, key_id))
        success = cursor.rowcount > 0
        if success:
            # This explicit legacy plan change supersedes a previous snapshot.
            conn.execute('DELETE FROM key_entitlements WHERE key_id=?', (key_id,))
            limit_gb = new_limit / (1024 ** 3) if new_limit > 0 else 0
            limit_text = _tr('key_plans.traffic_text.2', p0=f'{limit_gb:.1f}') if new_limit > 0 else _tr('db_keys.update_vpn_key_tariff_and_traffic_limit.1')
            added_gb = traffic_limit_bytes / (1024 ** 3) if traffic_limit_bytes > 0 else 0
            logger.info(
                f"Ключ ID {key_id} переведён на тариф {tariff_id}, "
                f"добавлено: {added_gb:.1f} ГБ, накопительный лимит: {limit_text}"
            )
        return success


def reissue_vpn_key_plan(
    key_id: int,
    tariff_id: int,
    duration_days: int,
    traffic_limit_bytes: int,
    *,
    traffic_limit_override: Optional[int] = None,
    max_ips_override: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """Atomically replaces a key plan and resets its billing counters."""
    duration = int(duration_days)
    traffic_limit = int(traffic_limit_bytes)
    if not 0 <= duration <= 99999:
        raise ValueError("duration_days must be between 0 and 99999")
    if traffic_limit < 0:
        raise ValueError("traffic_limit_bytes must not be negative")
    if traffic_limit_override is not None and int(traffic_limit_override) < 0:
        raise ValueError("traffic_limit_override must not be negative")
    if max_ips_override is not None and not 0 <= int(max_ips_override) <= 999:
        raise ValueError("max_ips_override must be between 0 and 999")

    with get_db() as conn:
        from .db_key_operations import _assert_key_mutation_ready
        _assert_key_mutation_ready(conn, key_id)
        before = conn.execute(
            """
            SELECT vk.user_id, vk.tariff_id, vk.expires_at,
                   t.group_id AS tariff_group_id
            FROM vpn_keys vk
            LEFT JOIN tariffs t ON t.id = vk.tariff_id
            WHERE vk.id = ?
            """,
            (int(key_id),),
        ).fetchone()
        target = conn.execute(
            "SELECT id, group_id FROM tariffs WHERE id = ?",
            (int(tariff_id),),
        ).fetchone()
        if before is None or target is None:
            return None
        from .db_payments import _key_tariff_group_allowed_with_conn
        if not _key_tariff_group_allowed_with_conn(conn, key_id, target['group_id']):
            raise ValueError("Target tariff must belong to the key tariff group")

        cursor = conn.execute(
            """
            UPDATE vpn_keys
            SET tariff_id = ?,
                expires_at = CASE
                    WHEN ? = 0 THEN NULL
                    ELSE datetime('now', '+' || ? || ' days')
                END,
                traffic_used = 0,
                traffic_limit = ?,
                renewal_base_limit = NULL,
                renewal_panel_offset = NULL,
                traffic_updated_at = NULL,
                traffic_notified_pct = 100,
                traffic_limit_override = ?,
                max_ips_override = ?
            WHERE id = ?
            """,
            (
                int(tariff_id),
                duration,
                duration,
                traffic_limit,
                traffic_limit_override,
                max_ips_override,
                int(key_id),
            ),
        )
        if cursor.rowcount <= 0:
            return None
        conn.execute('DELETE FROM key_entitlements WHERE key_id=?', (key_id,))
        after = conn.execute(
            "SELECT expires_at FROM vpn_keys WHERE id = ?",
            (int(key_id),),
        ).fetchone()
        return {
            'key_id': int(key_id),
            'user_id': int(before['user_id']),
            'tariff_id_before': int(before['tariff_id']) if before['tariff_id'] is not None else None,
            'tariff_id_after': int(tariff_id),
            'expires_before': before['expires_at'],
            'expires_after': after['expires_at'] if after else None,
            'duration_days': duration,
            'traffic_limit': traffic_limit,
            'traffic_limit_override': traffic_limit_override,
            'max_ips_override': max_ips_override,
        }

def delete_vpn_key(key_id: int) -> bool:
    """
    Removes the VPN key from the database.
    Also deletes connections with payments and notification logs so as not to violate FOREIGN KEY.
    
    Args:
        key_id: Key ID
    
    Returns:
        True if successful
    """
    with get_db() as conn:
        from .db_key_operations import _assert_key_mutation_ready
        _assert_key_mutation_ready(conn, key_id)
        # Remove the link in the payment history (to save the history itself)
        conn.execute("UPDATE payments SET vpn_key_id = NULL WHERE vpn_key_id = ?", (key_id,))
        # Deleting notification logs
        conn.execute("DELETE FROM notification_log WHERE vpn_key_id = ?", (key_id,))
        
        # We delete the key itself
        cursor = conn.execute("DELETE FROM vpn_keys WHERE id = ?", (key_id,))
        success = cursor.rowcount > 0
        if success:
            logger.info(f"Ключ ID {key_id} удален из БД")
        return success

def get_user_keys_for_display(telegram_id: int) -> List[Dict[str, Any]]:
    """
    Retrieves the user's keys for display in the My Keys section.
    
    Args:
        telegram_id: Telegram user ID
    
    Returns:
        List of keys with safe display and business-state fields.
    """
    with get_db() as conn:
        cursor = conn.execute("""
            SELECT
                vk.id, vk.custom_name, vk.expires_at,
                s.name as server_name, s.id as server_id, vk.panel_email,
                vk.sub_id,
                vk.traffic_used, vk.traffic_limit,
                t.name as tariff_name,
                COALESCE(vk.max_ips_override, COALESCE(json_extract(ke.tariff_json, '$.max_ips'), t.max_ips)) as tariff_max_ips,
                t.system_type as tariff_system_type,
                COALESCE(json_extract(ke.tariff_json, '$.group_id'), t.group_id) as tariff_group_id,
                CASE
                    WHEN vk.expires_at IS NULL
                      OR vk.expires_at > datetime('now') THEN 1
                    ELSE 0
                END as is_active
            FROM vpn_keys vk
            LEFT JOIN key_entitlements ke ON ke.key_id = vk.id
            LEFT JOIN servers s ON vk.server_id = s.id
            LEFT JOIN tariffs t ON vk.tariff_id = t.id
            JOIN users u ON vk.user_id = u.id
            WHERE u.telegram_id = ?
              AND NOT EXISTS (SELECT 1 FROM panel_identity_renames r WHERE r.key_id = vk.id AND r.state != 'done')
            ORDER BY vk.expires_at DESC
        """, (telegram_id,))
        
        keys = []
        for row in cursor.fetchall():
            key = dict(row)
            # Forming display_name
            if key['custom_name']:
                key['display_name'] = key['custom_name']
            else:
                if not key['server_id']:
                     key['display_name'] = _unnamed_key_display(key)
                else:
                     key['display_name'] = _unnamed_key_display(key)
            keys.append(key)
        
        return keys



def get_user_key_snapshot_stats(user_id: int) -> Dict[str, int]:
    """Returns bounded, independent key-state aggregates for one user."""
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_count,
                COALESCE(SUM(CASE
                    WHEN expires_at IS NULL OR expires_at > datetime('now')
                    THEN 1 ELSE 0
                END), 0) AS active_count,
                COALESCE(SUM(CASE
                    WHEN expires_at IS NOT NULL AND expires_at <= datetime('now')
                    THEN 1 ELSE 0
                END), 0) AS expired_count,
                COALESCE(SUM(CASE
                    WHEN server_id IS NULL
                     AND panel_email IS NULL
                     AND sub_id IS NULL
                    THEN 1 ELSE 0
                END), 0) AS draft_count,
                COALESCE(SUM(CASE
                    WHEN COALESCE(traffic_limit, 0) > 0
                     AND COALESCE(traffic_used, 0) >= traffic_limit
                    THEN 1 ELSE 0
                END), 0) AS traffic_exhausted_count
            FROM vpn_keys
            WHERE user_id = ?
            """,
            (int(user_id),),
        ).fetchone()
    return {
        key: int(row[key] or 0)
        for key in (
            'total_count',
            'active_count',
            'expired_count',
            'draft_count',
            'traffic_exhausted_count',
        )
    }


def get_key_details_for_user(key_id: int, telegram_id: int) -> Optional[Dict[str, Any]]:
    """
    Receives detailed information about the key with verification of ownership.
    
    Args:
        key_id: Key ID
        telegram_id: Telegram user ID
    
    Returns:
        Dictionary with key data or None if not found or not owned
    """
    return _get_key_details(key_id, telegram_id, by_account=False)


def get_key_details_for_account(key_id: int, user_id: int) -> Optional[Dict[str, Any]]:
    """Read the same key details using explicit internal ownership."""
    return _get_key_details(key_id, user_id, by_account=True)


def _get_key_details(key_id, owner_id, *, by_account):
    owner_column = 'u.id' if by_account else 'u.telegram_id'
    with get_db() as conn:
        cursor = conn.execute(f"""
            SELECT 
                vk.*, 
                s.name as server_name, s.id as server_id,
                t.name as tariff_name, t.duration_days, t.price_minor,
                COALESCE((SELECT value FROM settings WHERE key = 'base_currency'), 'RUB') AS base_currency,
                COALESCE(vk.max_ips_override, COALESCE(json_extract(ke.tariff_json, '$.max_ips'), t.max_ips)) as tariff_max_ips,
                COALESCE(json_extract(ke.tariff_json, '$.group_id'), t.group_id) as tariff_group_id,
                t.system_type as tariff_system_type,
                u.telegram_id, u.username,
                s.is_active as server_active,
                CASE 
                    WHEN vk.expires_at IS NULL
                      OR vk.expires_at > datetime('now') THEN 1
                    ELSE 0 
                END as is_active
            FROM vpn_keys vk
            LEFT JOIN key_entitlements ke ON ke.key_id = vk.id
            LEFT JOIN servers s ON vk.server_id = s.id
            LEFT JOIN tariffs t ON vk.tariff_id = t.id
            JOIN users u ON vk.user_id = u.id
            WHERE vk.id = ? AND {owner_column} = ?
              AND (? OR NOT EXISTS (SELECT 1 FROM panel_identity_renames r WHERE r.key_id = vk.id AND r.state != 'done'))
        """, (key_id, owner_id, by_account))
        row = cursor.fetchone()
        if not row:
            return None
        
        key = dict(row)
        # Forming display_name
        if key['custom_name']:
            key['display_name'] = key['custom_name']
        else:
            if not key['server_id']:
                 key['display_name'] = _unnamed_key_display(key)
            else:
                 key['display_name'] = _unnamed_key_display(key)
        
        return key


def update_key_custom_name(key_id: int, telegram_id: int, new_name: str) -> bool:
    """
    Updates the custom key name.
    
    Args:
        key_id: Key ID
        telegram_id: Telegram ID of the owner
        new_name: New name (or empty string to reset)
    
    Returns:
        True if successful
    """
    if new_name and len(new_name) > MAX_KEY_CUSTOM_NAME_LENGTH:
        logger.warning(f"Попытка установить слишком длинное имя ключа {key_id}: {new_name}")
        return False

    key = get_key_details_for_user(key_id, telegram_id)
    if not key:
        return False
    
    with get_db() as conn:
        from .db_key_operations import _assert_key_mutation_ready
        _assert_key_mutation_ready(conn, key_id)
        conn.execute("""
            UPDATE vpn_keys SET custom_name = ? WHERE id = ?
        """, (new_name or None, key_id))
        logger.info(f"Ключ {key_id}: переименован в '{new_name}'")
        return True

def add_days_to_first_active_key(user_id: int, days: int) -> bool:
    """
    Add days to the user's first active key.
    
    Args:
        user_id: Internal user ID
        days: Number of days to add
    
    Returns:
        True if successful, False if there are no active keys
    """
    with get_db() as conn:
        cursor = conn.execute("""
            SELECT id FROM vpn_keys 
            WHERE user_id = ?
              AND (expires_at > datetime('now') OR expires_at IS NULL)
            ORDER BY expires_at IS NULL, expires_at DESC
            LIMIT 1
        """, (user_id,))
        row = cursor.fetchone()
        
        if not row:
            logger.info(f"Нет активных ключей у пользователя {user_id} для добавления дней")
            return False
        
        key_id = row['id']
        from .db_key_operations import _assert_key_mutation_ready
        _assert_key_mutation_ready(conn, key_id)
        conn.execute("""
            UPDATE vpn_keys 
            SET expires_at = datetime(expires_at, '+' || ? || ' days')
            WHERE id = ?
        """, (days, key_id))
        
        logger.info(f"Ключ {key_id} пользователя {user_id} продлён на {days} дней (реферальное вознаграждение)")
        return True

def get_user_by_panel_email(email: str) -> Optional[Dict[str, Any]]:
    """
    Finds the key owner user by panel_email from the 3X-UI panel.
    
    Args:
        email: Email (client ID) in the proxy panel
    
    Returns:
        Dictionary with user data or None
    """
    with get_db() as conn:
        cursor = conn.execute("""
            SELECT u.* FROM users u
            JOIN vpn_keys vk ON u.id = vk.user_id
            WHERE LOWER(vk.panel_email) = LOWER(?)
            LIMIT 1
        """, (email,))
        row = cursor.fetchone()
        return dict(row) if row else None
