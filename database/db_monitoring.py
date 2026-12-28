"""Backup-owned topology. Raw observations are kept in a different database."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
from contextlib import nullcontext

from database.connection import get_db
from database.db_settings import get_setting, set_setting
from database.monitor_history import history, history_path, reconcile

__all__ = ['monitor_topology', 'monitor_register', 'monitor_revoke', 'monitor_identity','monitor_revisions',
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


def _topology(conn: sqlite3.Connection) -> dict:
    nodes = [dict(row) for row in conn.execute(
        'SELECT id,name,role,server_id,guid,created_at,revision,check_revision FROM monitor_nodes '
        'WHERE token_hash IS NOT NULL ORDER BY id')]
    links = [dict(row) for row in conn.execute('SELECT * FROM monitor_links WHERE revision>0 ORDER BY id')]
    return {'nodes': nodes, 'links': links}


def monitor_topology() -> dict:
    with get_db() as conn:
        conn.execute('BEGIN')
        return _topology(conn)


def monitor_identity(token: str) -> dict | None:
    if not re.fullmatch('[a-f0-9]{64}', token):
        return None
    with get_db() as conn:
        node = conn.execute('SELECT id,role,revision FROM monitor_nodes WHERE token_hash=?',
                            (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        return dict(node) if node else None


def monitor_revisions(topology: dict) -> dict[str, int]:
    """The revision is also the receiver's activation time in Unix microseconds."""
    result = {'node:' + row['id']: row['revision'] for row in topology['nodes']}
    result.update({'link:' + row['id']: row['revision'] for row in topology['links']})
    master = next((r for r in topology['nodes'] if r['role'] == 'master'), None)
    if master:
        if master['server_id'] is not None:
            result['panel'] = master['revision']
        for row in topology['nodes']:
            if row['role'] == 'entry':
                result['probe:' + row['id']] = row['check_revision']
                if 'panel' in result and row['guid']:
                    result['online:' + row['id']] = max(row['revision'], master['revision'])
    return result


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch('[a-zA-Z0-9_-]{1,63}', value):
        raise ValueError('invalid monitoring ID')
    return value


def _label(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 128 or not value.isprintable():
        raise ValueError('invalid monitoring label')
    return value.strip()


def _rows(plan: dict, key: str, allowed: set[str]) -> dict[str, dict]:
    rows = plan.get(key, [])
    if not isinstance(rows, list):
        raise ValueError('expected list: ' + key)
    result = {}
    for row in rows:
        if not isinstance(row, dict) or row.keys() - allowed:
            raise ValueError('invalid fields: ' + key)
        name = _identifier(row.get('id'))
        if name in result:
            raise ValueError('duplicate ID: ' + name)
        result[name] = row
    return result


def _remove(plan: dict, key: str, updates: dict) -> set[str]:
    ids = plan.get(key, [])
    if not isinstance(ids, list):
        raise ValueError('expected list: ' + key)
    result = {_identifier(item) for item in ids}
    if result.intersection(updates):
        raise ValueError('conflicting registration and removal')
    return result


def _save_node(conn: sqlite3.Connection, key: str, row: dict, rev: int) -> bool:
    saved = conn.execute('SELECT * FROM monitor_nodes WHERE id=?', (key,)).fetchone()
    old = dict(saved) if saved else {}
    new = {**old, **row}
    role = new.get('role')
    digest = new.get('token_hash')
    if role not in ('entry', 'exit', 'master') or old.get('role', role) != role:
        raise ValueError('invalid node role')
    if not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
        raise ValueError('invalid node registration')
    server = new.get('server_id')
    if server is not None and (type(server) is not int or server < 1 or role != 'master'):
        raise ValueError('invalid server')
    guid = _label(new['guid']) if new.get('guid') is not None else None
    if guid and role != 'entry':
        raise ValueError('only entries have a guid')
    values = (_label(new.get('name')), digest, server, guid)
    if 'replace' in row:
        expected = row['replace']
        if ('token_hash' not in row or not old.get('token_hash') or type(expected) is not int
                or not 0 < expected <= old['revision']
                or (expected == old['revision'] and digest == old['token_hash'])):
            raise ValueError('replacement requires current revision and a new credential')
    if saved and values == (saved['name'], saved['token_hash'], saved['server_id'], saved['guid']):
        return False
    rotated = digest != old.get('token_hash')
    if (rotated and old.get('token_hash') or 'replace' in row) and row.get('replace') != old.get('revision'):
        raise ValueError('credential change requires replace with the current revision')
    changed = rotated or guid != old.get('guid')
    revision = rev if changed or server != old.get('server_id') else old['revision']
    conn.execute('INSERT INTO monitor_nodes(id,role,name,token_hash,server_id,guid,created_at,revision,check_revision) '
                 'VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,'
                 'token_hash=excluded.token_hash, server_id=excluded.server_id,guid=excluded.guid,'
                 'revision=excluded.revision,check_revision=excluded.check_revision',
                 (key, role, *values, rev // 1000000, revision, rev if changed else old['check_revision']))
    return changed


def _register(conn: sqlite3.Connection, plan: dict, before: dict) -> None:
    if not isinstance(plan, dict) or plan.keys() - {'nodes','links','remove_nodes','remove_links','refresh'}:
        raise ValueError('invalid registration')
    nodes = _rows(plan, 'nodes', {'id','role','name','token_hash','server_id','guid','replace'})
    links = _rows(plan, 'links', {'id','entry','target','kind','selector'})
    removed = _remove(plan, 'remove_nodes', nodes)
    drop = _remove(plan, 'remove_links', links)
    active = monitor_revisions(before)
    rev = max(time.time_ns() // 1000, max(active.values(), default=0) + 1)
    for key in removed:
        conn.execute('UPDATE monitor_nodes SET token_hash=NULL WHERE id=?', (key,))
        conn.execute('UPDATE monitor_links SET revision=0 WHERE entry=? OR target=?', (key, key))
    changed = {key for key, row in nodes.items() if _save_node(conn, key, row, rev)}
    roles = dict(conn.execute('SELECT id,role FROM monitor_nodes WHERE token_hash IS NOT NULL'))
    if list(roles.values()).count('master') > 1:
        raise ValueError('only one probe master per installation')
    if any(roles[key] == 'master' for key in changed):
        conn.execute("UPDATE monitor_nodes SET check_revision=? WHERE role='entry' AND token_hash IS NOT NULL", (rev,))
    for key in changed:
        conn.execute('UPDATE monitor_links SET revision=? WHERE revision>0 AND (entry=? OR target=?)', (rev,key,key))

    # Release the old selector set together so a swap is validated against the final topology.
    old = {r['id']: r for r in before['links']}
    for key in drop | links.keys():
        conn.execute('UPDATE monitor_links SET revision=0 WHERE id=?', (key,))
    for key, row in links.items():
        new = {**old.get(key, {}), **row}
        entry, target, kind = new.get('entry'), new.get('target'), new.get('kind')
        selector = _label(new.get('selector'))
        if roles.get(_identifier(entry)) != 'entry' or roles.get(_identifier(target)) != 'exit':
            raise ValueError('invalid link endpoints')
        revision = rev
        if key in old and selector == old[key]['selector'] and not changed.intersection((entry, target)):
            revision = old[key]['revision']
        if not conn.execute('INSERT INTO monitor_links(id,entry,target,kind,selector,revision) VALUES(?,?,?,?,?,?) '
                            'ON CONFLICT(id) DO UPDATE SET selector=excluded.selector,revision=excluded.revision '
                            'WHERE entry=excluded.entry AND target=excluded.target AND kind=excluded.kind',
                            (key, entry, target, kind, selector, revision)).rowcount:
            raise ValueError('use a new link ID for another pair or protocol')

    # Local-only changes (e.g. a new VLESS profile) have no public field to compare.
    refresh = plan.get('refresh', {})
    if not isinstance(refresh, dict):
        raise ValueError('invalid refresh')
    for subject, expected in refresh.items():
        prefix, _, key = subject.partition(':')
        if (prefix not in ('node','link','probe') or subject not in active
                or type(expected) is not int or not 0 < expected <= active[subject]):
            raise ValueError('refresh requires the current subject revision')
        if active[subject] != expected:
            continue
        if prefix == 'link':
            conn.execute('UPDATE monitor_links SET revision=? WHERE id=? AND revision>0', (rev,key))
        elif prefix == 'probe':
            conn.execute('UPDATE monitor_nodes SET check_revision=? WHERE id=?', (rev,key))
        else:
            conn.execute('UPDATE monitor_nodes SET revision=? WHERE id=?', (rev,key))


def monitor_register(plan: dict) -> tuple[dict, dict]:
    """Commit a verified batch once. Repeating it preserves every effective revision."""
    with history(write=True) if history_path().exists() else nullcontext() as live:
        with get_db() as conn:
            conn.execute('BEGIN IMMEDIATE')
            before = _topology(conn)
            _register(conn, plan, before)
            after = _topology(conn)
            if live is not None:
                reconcile(live, monitor_revisions(after), int(time.time()))
    return before, after


def monitor_revoke(node: str) -> tuple[dict, dict]:
    return monitor_register({'remove_nodes': [node]})


def monitor_online(ids: list[int], emails: set[str]) -> int:
    """Only return a count. Never persist online identities or expose them to the UI."""
    if not ids or not emails:
        return 0
    with get_db() as conn:
        rows = conn.execute('SELECT user_id, panel_email FROM vpn_keys WHERE server_id IN ('
                            + ','.join('?' for _ in ids) + ') AND panel_email IS NOT NULL', ids)
        return len({r[0] for r in rows if r[1].casefold() in emails})
