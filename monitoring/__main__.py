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
    result = {}
    for key in sorted(previous.keys() | current.keys()):
        if previous.get(key) == current.get(key):
            continue
        prefix, _, name = key.partition(':')
        topology = after if key in current else before
        if prefix == 'node':
            result.setdefault(name, {}).update({'Revision': current[key]} if key in current else {'Retired': True})
        elif prefix in ('link','probe'):
            if prefix == 'link':
                link = next(row for row in topology['links'] if row['id'] == name)
                host, group = link['entry'], 'Links'
                result.setdefault(link['target'], {})['VerifyExit'] = True
            else:
                host = next(row['id'] for row in topology['nodes'] if row['role'] == 'master')
                group = 'Checks'
            target = result.setdefault(host, {})
            if key in current:
                target.setdefault(group, []).append({'ID': name, 'Revision': current[key]})
            else:
                target.setdefault('Remove' + group, []).append(name)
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
    print(json.dumps({**topology, 'enabled': bool(topology['nodes']), 'web': settings.enabled,
                      'origin': settings.public_origin, 'affected': changes, 'latest': state.get('latest', [])}))


if __name__ == '__main__':
    main()
