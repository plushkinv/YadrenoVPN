"""Local installation commands. A node generates its own secret, only its digest is enrolled."""
from __future__ import annotations

import argparse
import json
import sys
import time

from database import requests as db
from database.monitor_history import snapshot
from monitoring.observations import subjects
from web_api.settings import get_web_settings


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['status', 'register', 'revoke'])
    parser.add_argument('--node')
    args = parser.parse_args()
    settings = get_web_settings()
    if args.action == 'register':
        if not settings.enabled or not settings.public_origin:
            parser.error('Web HTTPS origin required')
        db.monitor_register(json.load(sys.stdin))
    if args.action == 'revoke':
        if not args.node:
            parser.error('--node required')
        db.monitor_revoke(args.node)
    topology = db.monitor_topology()
    state = snapshot(subjects(topology), int(time.time())) if topology['nodes'] else {}
    print(json.dumps({**topology, 'enabled': bool(topology['nodes']), 'web': settings.enabled,
                      'origin': settings.public_origin, 'latest': state.get('latest', [])}))


if __name__ == '__main__':
    main()
