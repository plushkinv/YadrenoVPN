"""Backup-owned topology. Raw observations are kept in a different database."""
from __future__ import annotations

import hashlib
import json
import re
import time

from database.connection import get_db
from database.db_settings import get_setting, set_setting

__all__ = ['monitor_topology', 'monitor_register', 'monitor_revoke', 'monitor_identity',
           'monitor_preferences', 'monitor_save_preferences', 'monitor_online', 'monitor_active']

FLAGS = ('outage', 'missing', 'quality', 'recovery')


def monitor_preferences() -> dict:
    try:
        values = json.loads(get_setting('monitor_alerts', '{}'))
    except (ValueError, TypeError):
        values = {}
    return {name: isinstance(values, dict) and values.get(name) is True for name in FLAGS}


def monitor_save_preferences(values: dict) -> dict:
    if set(values) != set(FLAGS) or any(type(v) is not bool for v in values.values()):
        raise ValueError('invalid settings')
    set_setting('monitor_alerts', json.dumps(values))
    return monitor_preferences()


def monitor_active() -> bool:
    with get_db() as conn:
        return bool(conn.execute("SELECT 1 FROM monitor_nodes WHERE token_hash IS NOT NULL LIMIT 1").fetchone())


def monitor_topology() -> dict:
    with get_db() as conn:
        nodes = [dict(row) for row in conn.execute(
            "SELECT id,name,role,server_id,guid,created_at FROM monitor_nodes WHERE token_hash IS NOT NULL ORDER BY id")]
        links = [dict(row) for row in conn.execute(
            "SELECT l.* FROM monitor_links l JOIN monitor_nodes a ON a.id=l.entry "
            "JOIN monitor_nodes b ON b.id=l.target WHERE a.token_hash IS NOT NULL AND b.token_hash IS NOT NULL "
            "ORDER BY l.id")]
    return {'nodes': nodes, 'links': links}


def monitor_identity(token: str) -> dict | None:
    if not re.fullmatch('[a-f0-9]{64}', token):
        return None
    with get_db() as conn:
        node = conn.execute('SELECT id,role FROM monitor_nodes WHERE token_hash=?',
                            (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        return dict(node) if node else None


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch('[a-zA-Z0-9_-]{1,63}', value):
        raise ValueError('invalid monitoring ID')
    return value


def _label(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 128 or not value.isprintable():
        raise ValueError('invalid monitoring label')
    return value.strip()


def monitor_register(plan: dict) -> None:
    """Merge a verified batch. Neither link IDs nor node roles can silently change owners."""
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        seen = set()
        for row in plan.get('nodes', []):
            key = _identifier(row['id'])
            digest = row['token_hash']
            if key in seen or not re.fullmatch('[a-f0-9]{64}', digest):
                raise ValueError('invalid node registration')
            seen.add(key)
            saved = conn.execute('SELECT role,token_hash FROM monitor_nodes WHERE id=?', (key,)).fetchone()
            if saved and (saved['role'] != row['role'] or saved['token_hash'] not in (None, digest)):
                raise ValueError('node changed, revoke before replacing its credential')
            server = row.get('server_id')
            if server is not None and (type(server) is not int or server < 1):
                raise ValueError('invalid server')
            guid = _label(row['guid']) if row.get('guid') else None
            conn.execute('INSERT INTO monitor_nodes(id,name,role,token_hash,server_id,guid,created_at) '
                         'VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,'
                         'token_hash=excluded.token_hash, server_id=excluded.server_id,guid=excluded.guid',
                         (key, _label(row['name']), row['role'], digest, server, guid, int(time.time())))
        roles = dict(conn.execute('SELECT id,role FROM monitor_nodes WHERE token_hash IS NOT NULL'))
        if list(roles.values()).count('master') > 1:
            raise ValueError('only one probe master per installation')
        for row in plan.get('links', []):
            fields = (_identifier(row['id']), _identifier(row['entry']), _identifier(row['target']),
                      row['kind'], _label(row['selector']))
            if roles.get(fields[1]) != 'entry' or roles.get(fields[2]) != 'exit':
                raise ValueError('invalid link endpoints')
            if not conn.execute('INSERT INTO monitor_links(id,entry,target,kind,selector) VALUES(?,?,?,?,?) '
                                'ON CONFLICT(id) DO UPDATE SET selector=excluded.selector '
                                'WHERE entry=excluded.entry AND target=excluded.target AND kind=excluded.kind',
                                fields).rowcount:
                raise ValueError('link ID already in use')


def monitor_revoke(node: str) -> None:
    with get_db() as conn:
        conn.execute('UPDATE monitor_nodes SET token_hash=NULL WHERE id=?', (_identifier(node),))


def monitor_online(ids: list[int], emails: set[str]) -> int:
    """Only return a count. Never persist online identities or expose them to the UI."""
    if not ids or not emails:
        return 0
    with get_db() as conn:
        rows = conn.execute('SELECT user_id, panel_email FROM vpn_keys WHERE server_id IN ('
                            + ','.join('?' for _ in ids) + ') AND panel_email IS NOT NULL', ids)
        return len({r[0] for r in rows if r[1].casefold() in emails})
