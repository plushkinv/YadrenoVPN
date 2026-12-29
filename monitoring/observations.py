"""Closed metrics protocol and ownership checks, shared by agent HTTP and local acceptance."""
from __future__ import annotations

import ipaddress
import logging
import re
import sqlite3
import time

from database import requests
from database.monitor_history import BALANCE_METRICS, METRICS, history, open_incidents, record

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
    if (type(raw) is not dict or set(raw) - set(METRICS + EXTRA) or {'users', 'keys_online', *BALANCE_METRICS} & raw.keys()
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


def _distribution(db: sqlite3.Connection, report: dict, node: str, checks: dict) -> dict:
    """Validate all counters against this Entry's live routes, including delayed uploads."""
    data = report['balance']
    if (type(data) is not dict or set(data) != {'applied','error','sync','routes','switches'}
            or type(data['routes']) is not dict or type(data['switches']) is not list
            or type(data['applied']) is not int or not 0 <= data['applied'] < 2**53
            or type(data['error']) is not bool or type(data['sync']) is not bool
            or data['routes'].keys() != report['checks'].keys()):
        raise ValueError('invalid balancer report')
    result = {'node:'+node: dict(applied=data['applied'], policy_error=data['error'], synced=data['sync'])}
    for key, counts in data['routes'].items():
        if (type(counts) is not dict or set(counts) != {'active','bytes','score','ready'}
                or type(counts['ready']) is not bool or any(type(counts[k]) is not int or not 0<=counts[k]<2**53
                    for k in ('active','bytes','score')) or counts['score']>100):
            raise ValueError('invalid counters')
        if key in checks and (checks[key]['source'] != node or checks[key]['purpose'] != 'link'):
            raise ValueError('wrong link')
    routes = {k:v for k,v in data['routes'].items() if k in checks and type(report['checks'][k]) is dict
              and checks[k]['revision'] == report['checks'][k].get('revision')}
    active = sum(row['active'] for row in routes.values())
    volume = sum(row['bytes'] for row in routes.values())
    for key,row in routes.items():
        extra = dict(active=row['active'],volume=row['bytes'],score=row['score'],ready=row['ready'])
        if active:
            extra['key_share'] = 100*row['active']/active
        if volume:
            extra['traffic_share'] = 100*row['bytes']/volume
        result['link:'+key] = extra
    for event in data['switches']:
        if (type(event) is not dict or set(event) != {'from','to','reason','count'}
                or event['reason'] not in ('latency','loss','down','egress')
                or type(event['count']) is not int or not 0 < event['count'] < 2**53
                or type(event['from']) is not str or event['from'] not in data['routes']
                or event['to'] not in ('', *data['routes'])
                or event['from'] == event['to']):
            raise ValueError('invalid switch')
        if event['from'] in routes and (not event['to'] or event['to'] in routes):
            db.execute('INSERT OR IGNORE INTO switches VALUES(?,?,?,?,?,?)',
                       (node,report['at'],event['from'],event['to'],event['reason'],event['count']))
    return result


def ingest(identity: dict, report: dict, now: int | None = None) -> dict | None:
    now = now or int(time.time())
    node = identity['id']
    if (type(report) is not dict or set(report)-{'balance'} != {'at', 'version', 'node', 'checks'}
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
        policy = next(r for r in topology['nodes'] if r['id']==node).get('policy')
        if ('balance' in report) != bool(policy):
            raise ValueError('wrong balancer role')
        extra = _distribution(db,report,node,checks) if policy else {}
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
            value.update(extra.get(subject, {}))
            if not subject.startswith('link:') and value['state']=='ok' and value.get('delay',0)>=500:
                value.update(state='warn',reason='latency')
            if subject.startswith('node:'):
                value['version'] = report['version']
            record(db, subject, report['at'], value, now, raw['revision'])
        if policy and report['balance']['applied'] != policy['revision']:
            return policy
    return None
