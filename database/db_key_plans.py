"""Shared access-plan arithmetic; callers own validation and transaction receipts."""


def renewal_traffic_values(key, traffic_limit_bytes):
    """Keep the original panel basis across consecutive unsynced purchases."""
    current_limit = int(key['traffic_limit'] or 0)
    purchased_limit = max(0, int(traffic_limit_bytes or 0))
    if not purchased_limit:
        return 0, None, None
    new_limit = (current_limit if current_limit > 0 else int(key['traffic_used'] or 0)) + purchased_limit
    if current_limit <= 0 or not (key['server_id'] and key['panel_email'] and key['sub_id']):
        return new_limit, None, None
    base = key['renewal_base_limit']
    return new_limit, current_limit if base is None else base, key['renewal_panel_offset']


def apply_key_plan_with_conn(conn, key, tariff, days, traffic_limit_bytes):
    """Extend cumulative quota without resetting identity or usage counters."""
    purchased_limit = max(0, int(traffic_limit_bytes or 0))
    traffic = renewal_traffic_values(key, purchased_limit)
    custom = bool(tariff.get('extension_custom_terms'))
    return conn.execute(
        """UPDATE vpn_keys SET expires_at = CASE WHEN ? = 0 THEN NULL
               ELSE MAX(datetime('now'), datetime(
                   CASE WHEN expires_at > datetime('now') THEN expires_at ELSE datetime('now') END, ?)) END,
               tariff_id=?, traffic_limit=?, renewal_base_limit=?, renewal_panel_offset=?,
               traffic_limit_override=?, max_ips_override=?,
               traffic_notified_pct=100 WHERE id=? AND user_id=?""",
        (int(days), f'{int(days):+} days', tariff['id'], *traffic,
         purchased_limit if custom else None, tariff['max_ips'] if custom else None,
         key['id'], key['user_id']),
    ).rowcount > 0


def set_custom_key_overrides_with_conn(conn, key_id, tariff):
    if tariff.get('extension_custom_terms'):
        conn.execute('UPDATE vpn_keys SET traffic_limit_override=?,max_ips_override=? WHERE id=?',
                     (int(tariff['traffic_limit_gb']) * 1024**3, tariff['max_ips'], key_id))
