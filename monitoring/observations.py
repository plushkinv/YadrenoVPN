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
EXTRA = ('state', 'reason', 'uptime', 'handshake', 'service', 'interfaces', 'tunnel', 'egress', 'internet', 'dns', 'ip', 'tls_days')
FIELDS = (*METRICS, *EXTRA, 'version')


subjects = requests.monitor_revisions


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
    states = [state for key, (state, revision) in active.items() if current.get(key) == revision]
    return states.count('down'), states.count('warn') + states.count('missing')


def _metrics(raw: dict) -> dict:
    if (type(raw) is not dict or set(raw) - set(METRICS + EXTRA) or {'users', 'keys_online'} & raw.keys()
            or raw.get('state') not in ('ok', 'down', 'unknown') or raw.get('reason', '') not in REASONS):
        raise ValueError('metrics')
    data = dict(raw)
    for k, v in data.items():
        if k in ('state', 'reason'):
            continue
        if k in ('service', 'interfaces', 'tunnel', 'egress', 'dns', 'internet'):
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
        if data.get('tls_days', 365) < 7:
            data.update(state='warn', reason='certificate')
    return data


def ingest(identity: dict, report: dict, now: int | None = None) -> None:
    now = now or int(time.time())
    node = identity['id']
    if (type(report) is not dict or set(report) != {'at', 'version', 'node', 'checks'}
            or type(report['at']) is not int or not now - 86400 <= report['at'] <= now + 5
            or not isinstance(report['version'], str) or not re.fullmatch(r'\d{1,6}\.\d{1,6}\.\d{1,6}', report['version'])):
        raise ValueError('report')
    if not isinstance(report['checks'], dict):
        raise ValueError('checks')
    with history(write=True) as db:
        # Authentication may have preceded an entire upload and a concurrent replacement.
        topology = requests.monitor_topology()
        current = subjects(topology)
        if current.get('node:' + node) != identity['revision']:
            return
        values = {'node:' + node: report['node']}
        checks = {c['id']:c for c in topology['checks']}
        for key, raw in report['checks'].items():
            if not isinstance(key, str) or not re.fullmatch('[a-zA-Z0-9_-]{1,63}', key):
                raise ValueError('invalid check ID')
            check = checks.get(key)
            if not check:
                continue
            if check['source'] != node:
                raise ValueError('wrong owner')
            values[check['purpose'] + ':' + key] = raw
        for subject, raw in values.items():
            if not isinstance(raw, dict) or type(raw.get('revision')) is not int or raw['revision'] <= 0:
                raise ValueError('revision')
            if raw['revision'] != current.get(subject):
                continue
            value = _metrics({k:v for k,v in raw.items() if k != 'revision'})
            if not subject.startswith('link:') and value['state']=='ok' and value.get('delay',0)>=500:
                value.update(state='warn',reason='latency')
            if subject.startswith('node:'):
                value['version'] = report['version']
            record(db, subject, report['at'], value, now, raw['revision'])
