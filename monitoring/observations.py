"""Closed metrics protocol and ownership checks, shared by agent HTTP and local acceptance."""
from __future__ import annotations

import ipaddress
import logging
import re
import sqlite3
import time

from database import requests
from database.monitor_history import METRICS, history, open_incidents, record

REASONS = ('', 'service', 'tunnel', 'outbound', 'dns', 'internet', 'egress', 'probe',
           'loss', 'latency', 'panel', 'measurement', 'missing', 'certificate')
EXTRA = ('state', 'reason', 'uptime', 'handshake', 'xray', 'awg', 'internet', 'dns', 'ip', 'tls_days')
FIELDS = (*METRICS, *EXTRA, 'version')


def subjects(topology: dict) -> dict[str, int]:
    nodes = {r['id']: r for r in topology['nodes']}
    result = {'node:' + key: row['created_at'] for key, row in nodes.items()}
    for link in topology['links']:
        result['link:' + link['id']] = max(nodes[link[k]]['created_at'] for k in ('entry', 'target'))
    for node in nodes.values():
        if node['role'] == 'master':
            result.update({'probe:' + key: max(entry['created_at'], node['created_at'])
                           for key, entry in nodes.items() if entry['role'] == 'entry'})
            if node['server_id'] is not None:
                result['panel'] = node['created_at']
                for entry in nodes.values():
                    if entry['role'] == 'entry' and entry['guid']:
                        result['online:' + entry['id']] = entry['created_at']
    return result


def incident_counts() -> tuple[int, int]:
    """Count confirmed incidents for the enrolled topology, independently of notification delivery."""
    try:
        active = open_incidents()
        if not active:
            return 0, 0
        current = subjects(requests.monitor_topology())
    except (OSError, sqlite3.Error) as exc:
        logging.getLogger(__name__).debug('Monitoring badge unavailable: %s', type(exc).__name__)
        return 0, 0
    states = [state for key, state in active.items() if key in current]
    return states.count('down'), states.count('warn') + states.count('missing')


def _metrics(raw: dict) -> dict:
    if (type(raw) is not dict or set(raw) - set(METRICS + EXTRA) or {'users', 'keys_online'} & raw.keys()
            or raw.get('state') not in ('ok', 'down', 'unknown') or raw.get('reason', '') not in REASONS):
        raise ValueError('metrics')
    data = dict(raw)
    for k, v in data.items():
        if k in ('state', 'reason'):
            continue
        if k in ('xray', 'awg', 'dns', 'internet'):
            if type(v) is not bool:
                raise ValueError(k)
        elif k == 'ip':
            if not isinstance(v, str) or '%' in v:
                raise ValueError(k)
            ipaddress.ip_address(v)
        elif (type(v) not in (int, float) or not 0 <= v < 2**53 or
              (k in ('cpu', 'ram', 'disk') and v > 100) or
              (k not in ('cpu','ram','disk','rx','tx','delay','jitter') and type(v) is not int)):
            raise ValueError(k)
    if data.get('lost', 0) > data.get('sent', 0):
        raise ValueError('counts')
    if data['state'] == 'ok':
        if data.get('sent') and data.get('lost', 0) / data['sent'] >= .05:
            data.update(state='warn', reason='loss')
        elif data.get('delay', 0) >= 500:
            data.update(state='warn', reason='latency')
        elif data.get('tls_days', 365) < 7:
            data.update(state='warn', reason='certificate')
    return data


def ingest(identity: dict, topology: dict, report: dict, now: int | None = None) -> None:
    now = now or int(time.time())
    node = identity['id']
    allowed = {'node:' + node}
    if identity['role'] == 'entry':
        allowed.update('link:' + r['id'] for r in topology['links'] if r['entry'] == node)
    if identity['role'] == 'master':
        allowed.update('probe:' + r['id'] for r in topology['nodes'] if r['role'] == 'entry')
    if (type(report) is not dict or set(report) != {'at', 'version', 'node', 'links', 'checks'}
            or type(report['at']) is not int or not now - 86400 <= report['at'] <= now + 5
            or not isinstance(report['version'], str) or not re.fullmatch(r'\d{1,6}\.\d{1,6}\.\d{1,6}', report['version'])):
        raise ValueError('report')
    values = {'node:' + node: dict(_metrics(report['node']), version=report['version'])}
    for key, prefix in [('checks','probe:'), ('links','link:')]:
        if not isinstance(report[key], dict):
            raise ValueError('links')
        for target, metrics in report[key].items():
            if prefix + target not in allowed:
                raise ValueError('wrong owner')
            values[prefix + target] = _metrics(metrics)
    with history(write=True) as db:
        for subject, value in values.items():
            record(db, subject, report['at'], value, now)
