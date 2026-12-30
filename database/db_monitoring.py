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
from database.monitor_history import DEFAULT_WARNING_MS, history, history_path, reconcile

__all__ = ['monitor_topology', 'monitor_register', 'monitor_revoke', 'monitor_identity','monitor_revisions',
           'monitor_save_policy', 'monitor_scope', 'monitor_history_subjects',
           'monitor_preferences', 'monitor_save_preferences', 'monitor_online', 'monitor_active']

FLAGS = ('outage', 'missing', 'quality', 'recovery')


def monitor_preferences(*, with_threshold: bool = False) -> dict:
    try:
        values = json.loads(get_setting('monitor_alerts', '{}'))
    except (ValueError, TypeError):
        values = {}
    if not isinstance(values, dict):
        values = {}
    result = {name: values.get(name) is True for name in FLAGS}
    if with_threshold:
        limit = values.get('warning_ms')
        result['warning_ms'] = limit if type(limit) is int and 50 <= limit <= 5000 else DEFAULT_WARNING_MS
    return result


def monitor_save_preferences(values: dict) -> dict:
    if (set(values) - {'warning_ms'} != set(FLAGS) or any(type(values[k]) is not bool for k in FLAGS)
            or ('warning_ms' in values and (type(values['warning_ms']) is not int or not 50 <= values['warning_ms'] <= 5000))):
        raise ValueError('invalid settings')
    if 'warning_ms' not in values:
        values = dict(values, warning_ms=monitor_preferences(with_threshold=True)['warning_ms'])
    set_setting('monitor_alerts', json.dumps(values))
    return monitor_preferences()


def monitor_active() -> bool:
    with get_db() as conn:
        return bool(conn.execute("SELECT 1 FROM monitor_nodes WHERE token_hash IS NOT NULL LIMIT 1").fetchone())


ROLES = ('master', 'entry', 'exit')
PROTOCOLS = ('awg', 'wireguard', 'vless', 'hysteria2', 'trojan', 'shadowsocks', 'vmess')

POLICY = dict(interval=(10,5,60), failures=(3,1,20), latency=(500,50,5000),
              window=(300,60,3600), loss=(20,1,100), recovery=(180,10,3600),
              idle=(1800,60,86400), top=(3,1,100))


def monitor_save_policy(node: str, values: dict) -> dict:
    """A settings edit must never invalidate a probe credential or its active checks."""
    if (type(values) is not dict or set(values) != {*POLICY, 'revision'}
            or type(values['revision']) is not int or any(
                type(values[k]) is not int or not lo <= values[k] <= hi for k,(_,lo,hi) in POLICY.items())):
        raise ValueError('invalid policy')
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT policy FROM monitor_nodes WHERE id=? AND token_hash IS NOT NULL',
                           (_identifier(node),)).fetchone()
        if not row or not row[0] or json.loads(row[0])['revision'] != values['revision']:
            raise ValueError('stale policy')
        saved = dict(values, revision=values['revision'] + 1)
        conn.execute('UPDATE monitor_nodes SET policy=? WHERE id=?', (json.dumps(saved), node))
        return saved


def _topology(conn: sqlite3.Connection) -> dict:
    nodes = []
    networks = {}
    for row in conn.execute(
            'SELECT n.id,n.name,n.master,n.entry,n.exit,n.server_id,n.guid,n.created_at,n.revision,n.policy,'
            'n.passive,n.master_id,n.legacy_panel,s.name AS panel_name FROM monitor_nodes n '
            'LEFT JOIN servers s ON s.id=n.server_id WHERE n.token_hash IS NOT NULL OR n.passive=1 ORDER BY n.id'):
        node = dict(row)
        name, legacy = node.pop('panel_name'), node.pop('legacy_panel')
        if node['master']:
            key = node['id']
            subject = 'panel' if legacy else 'panel:' + key
            networks[key] = dict(id=key, name=name or node['name'], node_ids={key}, check_ids=[],
                                 panel=subject if node['server_id'] is not None else None)
        node['roles'] = [role for role in ROLES if node.pop(role)]
        if raw := node.pop('policy'):
            node['policy'] = json.loads(raw)
            node['roles'].append('balancer')
        if node.pop('passive'):
            node['passive'] = True
        nodes.append(node)
    checks = [dict(row) for row in conn.execute('SELECT * FROM monitor_checks WHERE revision>0 ORDER BY id')]
    owners = {n['id']: n['master_id'] for n in nodes if 'entry' in n['roles']}
    for key, owner in owners.items():
        if owner in networks:
            networks[owner]['node_ids'].add(key)
    for check in checks:
        source = check['source']
        owner = source if check['purpose'] == 'probe' else owners.get(source)
        if owner in networks:
            networks[owner]['node_ids'].add(check['target'])
            networks[owner]['check_ids'].append(check['id'])
    if len(networks) == 1:
        # A standalone Exit remains visible when its last link is retired.
        network = next(iter(networks.values()))
        standalone = {n['id'] for n in nodes if n['roles'] == ['exit']} - network['node_ids']
        if standalone:
            foreign = conn.execute("SELECT c.target FROM monitor_checks c JOIN monitor_nodes n ON c.source=n.id "
                                   "WHERE c.purpose='link' AND n.master_id<>?", (network['id'],))
            network['node_ids'].update(standalone.difference(r[0] for r in foreign))
    for network in networks.values():
        network['node_ids'] = sorted(network['node_ids'])
    return {'nodes': nodes, 'checks': checks, 'networks': list(networks.values())}


def monitor_scope(topology: dict, network: dict) -> dict:
    """Project shared destinations as Exits only outside their own network."""
    members, checks = set(network['node_ids']), set(network['check_ids'])
    nodes = []
    for row in topology['nodes']:
        if row['id'] not in members:
            continue
        if row['id'] != network['id'] and row['master_id'] != network['id']:
            row = dict(row, roles=['exit'], guid=None, server_id=None, master_id=None)
            row.pop('policy', None)
        nodes.append(row)
    return dict(nodes=nodes, checks=[c for c in topology['checks'] if c['id'] in checks], networks=[network])


def monitor_history_subjects(master_id: str) -> set[str]:
    """Include retired checks and hosts in their original network's incident log."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT 'node:'||id FROM monitor_nodes WHERE id=? OR master_id=?
            UNION ALL SELECT 'online:'||id FROM monitor_nodes WHERE master_id=?
            UNION ALL SELECT CASE WHEN legacy_panel THEN 'panel' ELSE 'panel:'||id END
                FROM monitor_nodes WHERE id=?
            UNION ALL SELECT purpose||':'||c.id FROM monitor_checks c JOIN monitor_nodes n ON c.source=n.id
                WHERE (purpose='probe' AND source=?) OR (purpose='link' AND n.master_id=?)
            UNION ALL SELECT 'node:'||target FROM monitor_checks c JOIN monitor_nodes n ON c.source=n.id
                WHERE purpose='link' AND n.master_id=?
        """, (master_id,) * 7)
        return {r[0] for r in rows}


def monitor_topology() -> dict:
    with get_db() as conn:
        conn.execute('BEGIN')
        return _topology(conn)


def monitor_identity(token: str) -> dict | None:
    if not re.fullmatch('[a-f0-9]{64}', token):
        return None
    with get_db() as conn:
        node = conn.execute('SELECT id,revision FROM monitor_nodes WHERE token_hash=?',
                            (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        return dict(node) if node else None


def monitor_revisions(topology: dict) -> dict[str, int]:
    """The revision is also the receiver's activation time in Unix microseconds."""
    result = {'node:' + row['id']: row['revision'] for row in topology['nodes'] if not row.get('passive')}
    result.update({r['purpose'] + ':' + r['id']: r['revision'] for r in topology['checks']})
    panels = {n['id']: n['panel'] for n in topology['networks'] if n['panel']}
    for key, panel in panels.items():
        result[panel] = result['node:' + key]
    for row in topology['nodes']:
        if row['guid'] and row['master_id'] in panels:
            result['online:' + row['id']] = max(row['revision'], result[panels[row['master_id']]])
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
    roles = row.get('roles', [role for role in ROLES if old.get(role)] + (['balancer'] if old.get('policy') else []))
    if (not isinstance(roles, list) or not roles or any(r not in (*ROLES,'balancer') for r in roles)
            or len(roles) != len(set(roles))):
        raise ValueError('invalid node roles')
    digest = new.get('token_hash')
    passive = row.get('passive', bool(old.get('passive')) and not digest)
    if type(passive) is not bool or passive and (roles != ['exit'] or digest is not None or old.get('token_hash')):
        raise ValueError('only uninstrumented exits can be passive')
    policy = None
    if 'balancer' in roles:
        if set(roles) != {'entry', 'balancer'}:
            raise ValueError('dedicated balancer Entry required')
        policy = old.get('policy') or json.dumps(dict(revision=1, **{k:v[0] for k,v in POLICY.items()}))
    if not passive and (not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest)):
        raise ValueError('invalid node registration')
    server = new.get('server_id')
    if server is not None and (type(server) is not int or server < 1 or 'master' not in roles):
        raise ValueError('invalid server')
    guid = _label(new['guid']) if new.get('guid') is not None else None
    if guid and 'entry' not in roles:
        raise ValueError('only entries have a guid')
    flags = tuple(int(r in roles) for r in ROLES)
    name = _label(new.get('name'))
    rotated = digest != old.get('token_hash') or int(passive) != old.get('passive', 0)
    if 'replace' in row:
        expected = row['replace']
        if ('token_hash' not in row or not old.get('token_hash') or type(expected) is not int
                or not 0 < expected <= old['revision'] or (expected == old['revision'] and not rotated)):
            raise ValueError('replacement requires current revision and a new credential')
    fields = (*flags, server, guid)
    unchanged = saved and fields == tuple(old[k] for k in (*ROLES, 'server_id', 'guid')) and policy == old.get('policy')
    if unchanged and not rotated and name == old['name']:
        return False
    if (rotated and old.get('token_hash') or 'replace' in row) and row.get('replace') != old.get('revision'):
        raise ValueError('credential change requires replace with the current revision')
    revision = rev if rotated or not unchanged else old['revision']
    conn.execute('INSERT INTO monitor_nodes(id,name,token_hash,master,entry,exit,server_id,guid,created_at,revision) '
                 'VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,'
                 'master=excluded.master,entry=excluded.entry,exit=excluded.exit,token_hash=excluded.token_hash,'
                 'server_id=excluded.server_id,guid=excluded.guid,revision=excluded.revision',
                 (key, name, digest, *fields, rev // 1000000, revision))
    conn.execute('UPDATE monitor_nodes SET policy=?,passive=? WHERE id=?', (policy,int(passive),key))
    return rotated or guid != old.get('guid') or policy != old.get('policy')


def _bind_entries(conn: sqlite3.Connection, updates: dict, checks: dict, before: dict) -> dict:
    """Resolve assignments against the complete batch, independent of input order."""
    from core.panel_identity import physical_panel_key

    hosts = {r['id']: r for r in _topology(conn)['nodes']}
    masters = {key for key, row in hosts.items() if 'master' in row['roles']}
    endpoints = set()
    for server in conn.execute('SELECT host,port,protocol,web_base_path FROM servers s '
                               'JOIN monitor_nodes n ON s.id=n.server_id WHERE n.master=1 AND n.token_hash IS NOT NULL'):
        endpoint = physical_panel_key(dict(server))
        if endpoint in endpoints:
            raise ValueError('panel already monitored')
        endpoints.add(endpoint)

    single = next(iter(masters)) if len(masters) == 1 else None
    if single and not before['networks'] and not conn.execute(
            'SELECT 1 FROM monitor_nodes WHERE legacy_panel=1 OR (master=1 AND id<>?)', (single,)).fetchone():
        conn.execute('UPDATE monitor_nodes SET legacy_panel=1 WHERE id=?', (single,))

    # A legacy batch can enrol its Entry and its first client check in different steps.
    # Leave unrelated, previously unassigned hosts alone when a Master is added.
    assigned = set(updates)
    if single:
        assigned.update(_identifier(c['target']) for c in checks.values()
                        if c.get('purpose') == 'probe' and c.get('source') == single and 'target' in c)
    for key, row in hosts.items():
        update = updates.get(key, {})
        current = row['master_id']
        owner = current
        if 'entry' not in row['roles']:
            if update.get('master_id') is not None:
                raise ValueError('only entries have a master_id')
            owner = None
        elif 'master_id' in update:
            owner = _identifier(update['master_id'])
            if owner not in masters or (current and current != owner):
                raise ValueError('invalid entry master')
        elif key in masters:
            owner = key
        elif not current and key in assigned:
            if len(masters) > 1:
                raise ValueError('master_id required for an entry with multiple masters')
            owner = single
        if key in masters and 'entry' in row['roles'] and (owner != key or current not in (None, key)):
            raise ValueError('a local entry belongs to its master')
        if current != owner:
            conn.execute('UPDATE monitor_nodes SET master_id=? WHERE id=?', (owner, key))
            row['master_id'] = owner
    return hosts


def _register(conn: sqlite3.Connection, plan: dict, before: dict) -> None:
    if not isinstance(plan, dict) or plan.keys() - {'nodes','checks','remove_nodes','remove_checks','refresh'}:
        raise ValueError('invalid registration')
    nodes = _rows(plan, 'nodes', {'id','roles','name','token_hash','server_id','guid','replace','passive','master_id'})
    checks = _rows(plan, 'checks', {'id','source','target','purpose','protocol','transport','selector'})
    removed = _remove(plan, 'remove_nodes', nodes)
    drop = _remove(plan, 'remove_checks', checks)
    active = monitor_revisions(before)
    rev = max(time.time_ns() // 1000, max(active.values(), default=0) + 1)
    for key in removed:
        conn.execute('UPDATE monitor_nodes SET token_hash=NULL, passive=0 WHERE id=?', (key,))
    changed = {key for key, row in nodes.items() if _save_node(conn, key, row, rev)}
    hosts = _bind_entries(conn, nodes, checks, before)

    # Validate the final assignments, including unchanged checks on hosts whose roles changed.
    old = {r['id']: r for r in before['checks']}
    conn.execute('UPDATE monitor_checks SET revision=0 WHERE revision>0')
    paths = set()
    for key in sorted((old.keys() | checks.keys()) - drop):
        prev = old.get(key, {})
        row = {**prev, **checks.get(key, {})}
        source, target = _identifier(row.get('source')), _identifier(row.get('target'))
        if key not in checks and removed.intersection((source, target)):
            continue
        purpose, protocol = row.get('purpose'), row.get('protocol')
        if purpose not in ('link','probe') or protocol not in PROTOCOLS:
            raise ValueError('invalid check purpose or protocol')
        origin, dest = ('entry','exit') if purpose=='link' else ('master','entry')
        if (source not in hosts or target not in hosts or origin not in hosts[source]['roles']
                or dest not in hosts[target]['roles']):
            raise ValueError('invalid check endpoints')
        if purpose == 'probe' and hosts[target]['master_id'] != source:
            raise ValueError('probe belongs to another master')
        if 'balancer' in hosts[source]['roles']:
            if (source,target) in paths:
                raise ValueError('only one route per exit')
            paths.add((source,target))
        selector = _label(row.get('selector'))
        transport = _label(row['transport']) if row.get('transport') else ''
        same = prev and (selector,transport)==(prev['selector'],prev['transport'])
        version = prev['revision'] if same and not changed.intersection((source,target)) else rev
        if not conn.execute('INSERT INTO monitor_checks(id,purpose,source,target,protocol,transport,selector,revision) '
                            'VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET selector=excluded.selector,'
                            'transport=excluded.transport,revision=excluded.revision WHERE purpose=excluded.purpose '
                            'AND source=excluded.source AND target=excluded.target AND protocol=excluded.protocol',
                            (key,purpose,source,target,protocol,transport,selector,version)).rowcount:
            raise ValueError('use a new check ID for another purpose, pair or protocol')

    refresh = plan.get('refresh', {})
    if not isinstance(refresh, dict):
        raise ValueError('invalid refresh')
    for subject, expected in refresh.items():
        prefix, _, key = subject.partition(':')
        if (prefix not in ('node','link','probe') or subject not in active
                or type(expected) is not int or not 0 < expected <= active[subject]):
            raise ValueError('refresh requires the current subject revision')
        if active[subject] == expected:
            if prefix == 'node':
                conn.execute('UPDATE monitor_nodes SET revision=? WHERE id=?', (rev,key))
            else:
                conn.execute('UPDATE monitor_checks SET revision=? WHERE id=? AND revision>0', (rev,key))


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
