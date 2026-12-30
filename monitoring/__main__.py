"""Local installation commands. A node generates its own secret, only its digest is enrolled."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time

from database import requests as db
from database.monitor_history import snapshot
from monitoring.observations import subjects
from web_api.settings import get_web_settings


def affected(before: dict, after: dict) -> dict:
    """Group assignments by the machine that runs the measurement."""
    previous, current = subjects(before), subjects(after)
    checks = {r['id']: r for t in (before,after) for r in t['checks']}
    result = {}
    for key in sorted(previous.keys() | current.keys()):
        if previous.get(key) == current.get(key):
            continue
        prefix, _, name = key.partition(':')
        if prefix == 'node':
            result.setdefault(name, {}).update({'Revision': current[key]} if key in current else {'Retired': True})
        elif prefix in ('link','probe'):
            row = checks[name]
            host = result.setdefault(row['source'], {})
            if prefix == 'link':
                result.setdefault(row['target'], {})['VerifyExit'] = True
            if key in current:
                host.setdefault('Checks', []).append(dict(ID=name, Revision=current[key],
                    Purpose=prefix, Protocol=row['protocol']))
            else:
                host.setdefault('RemoveChecks', []).append(name)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['status', 'register', 'revoke'])
    parser.add_argument('--node')
    args = parser.parse_args()
    settings = get_web_settings()
    changes = {}
    try:
        if args.action == 'register':
            if not settings.enabled or not settings.public_origin:
                parser.error('Web HTTPS origin required')
            before, topology = db.monitor_register(json.load(sys.stdin))
            changes = affected(before, topology)
        elif args.action == 'revoke':
            if not args.node:
                parser.error('--node required')
            before, topology = db.monitor_revoke(args.node)
            changes = affected(before, topology)
        else:
            topology = db.monitor_topology()
    except (ValueError, sqlite3.IntegrityError) as error:
        parser.error(str(error))
    state = snapshot(subjects(topology), int(time.time())) if topology['nodes'] else {}
    print(json.dumps({**topology, 'balancer': 1, 'multi_master': 1, 'enabled': db.monitor_active(), 'web': settings.enabled,
                      'origin': settings.public_origin, 'affected': changes, 'latest': state.get('latest', [])}))


if __name__ == '__main__':
    main()
