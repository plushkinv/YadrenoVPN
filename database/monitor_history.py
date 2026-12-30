"""Seven-day observation store. No credentials, account references or customer records."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager, closing
from datetime import datetime, timezone, tzinfo
from pathlib import Path
from typing import Iterator

from database import connection

DEFAULT_WARNING_MS = 500
RETENTION = 7 * 86400
INTERVAL = 15
RANGES = {3600: 30, 21600: 180, 86400: 600, RETENTION: 3600}
BALANCE_METRICS = ('active', 'volume', 'score', 'key_share', 'traffic_share')
METRICS = ('rx', 'tx', 'down', 'up', 'delay', 'sent', 'lost', 'jitter', 'cpu', 'ram', 'disk',
           'users', 'keys_online', *BALANCE_METRICS)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
 subject TEXT NOT NULL, stamp INTEGER NOT NULL, state TEXT NOT NULL,
 rx REAL, tx REAL, down INTEGER, up INTEGER, delay REAL, sent INTEGER, lost INTEGER,
 jitter REAL, cpu REAL, ram REAL, disk REAL, users INTEGER, keys_online INTEGER,
 revision INTEGER NOT NULL, PRIMARY KEY(subject,stamp)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS sample_expiry ON samples(stamp);
CREATE TABLE IF NOT EXISTS latest (
 subject TEXT PRIMARY KEY, stamp INTEGER, state TEXT, reason TEXT, since INTEGER, failures INTEGER,
 successes INTEGER, last_ok INTEGER, data TEXT NOT NULL, revision INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS incidents (
 id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL, started INTEGER NOT NULL,
 ended INTEGER, state TEXT NOT NULL, reason TEXT NOT NULL, notified INTEGER NOT NULL DEFAULT 0,
 interrupted INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open ON incidents(subject) WHERE ended IS NULL;
CREATE INDEX IF NOT EXISTS incident_start ON incidents(started);
"""


def history_path() -> Path:
    return Path(connection.DB_PATH).with_name('monitoring.db')


def open_incidents() -> dict[str, tuple[str, int]]:
    """Read the partial index without creating a database or waiting for the writer."""
    path = history_path()
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=0)) as db:
        return {key: (state, revision) for key, state, revision in db.execute(
            'SELECT i.subject,i.state,l.revision FROM incidents i JOIN latest l ON i.subject=l.subject '
            'WHERE i.ended IS NULL')}


@contextmanager
def history(*, write: bool = False) -> Iterator[sqlite3.Connection]:
    """Use short independent transactions, never the payments database or its connection."""
    with closing(sqlite3.connect(history_path(), timeout=5)) as db:
        db.row_factory = sqlite3.Row
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version < 3:
            db.execute('PRAGMA journal_mode=WAL')
            with db:
                db.execute('BEGIN IMMEDIATE')
                if db.execute('PRAGMA user_version').fetchone()[0] < 3:
                    # Only the disposable, unreleased observation store changes format.
                    for name in ('samples','latest','incidents'):
                        db.execute('DROP TABLE IF EXISTS ' + name)
                    for statement in _SCHEMA.split(';'):
                        if statement.strip():
                            db.execute(statement)
                    db.execute('PRAGMA user_version=3')
        if version < 4:
            with db:
                db.execute('BEGIN IMMEDIATE')
                if db.execute('PRAGMA user_version').fetchone()[0] < 4:
                    for column in BALANCE_METRICS:
                        db.execute('ALTER TABLE samples ADD COLUMN ' + column + ' REAL')
                    db.execute("""CREATE TABLE switches (
                        node TEXT, stamp INTEGER, src TEXT, dest TEXT, reason TEXT, count INTEGER,
                        PRIMARY KEY(node,stamp,src,dest,reason)) WITHOUT ROWID""")
                    db.execute('CREATE INDEX switch_expiry ON switches(stamp)')
                    db.execute('PRAGMA user_version=4')
        if version < 5:
            with db:
                db.execute('BEGIN IMMEDIATE')
                if db.execute('PRAGMA user_version').fetchone()[0] < 5:
                    db.execute('ALTER TABLE samples ADD COLUMN reason TEXT')
                    db.execute('ALTER TABLE samples ADD COLUMN reading REAL')
                    db.execute('ALTER TABLE samples ADD COLUMN threshold INTEGER')
                    db.execute('PRAGMA user_version=5')
        db.execute('PRAGMA synchronous=NORMAL')
        with db:
            if write:
                db.execute('BEGIN IMMEDIATE')
            yield db


def _transition(db: sqlite3.Connection, subject: str, state: str, reason: str, since: int) -> None:
    db.execute('UPDATE incidents SET ended=? WHERE subject=? AND ended IS NULL', (since, subject))
    if state in ('down', 'missing', 'warn'):
        db.execute('INSERT INTO incidents(subject,started,state,reason) VALUES(?,?,?,?)',
                   (subject, since, state, reason))


def _retire(db: sqlite3.Connection, subject: str, now: int) -> None:
    db.execute('DELETE FROM latest WHERE subject=?', (subject,))
    db.execute('UPDATE incidents SET ended=MAX(started,?),notified=2,interrupted=1 '
               'WHERE subject=? AND ended IS NULL', (now, subject))
    db.execute('UPDATE incidents SET notified=2 WHERE subject=? AND notified<>2', (subject,))


def reconcile(db: sqlite3.Connection, subjects: dict[str, int], now: int) -> None:
    """Retire only superseded live state. Samples and incident ranges keep their logical ID."""
    for row in db.execute('SELECT subject,revision FROM latest').fetchall():
        revision = subjects.get(row['subject'])
        if revision != row['revision']:
            _retire(db, row['subject'], revision // 1000000 if revision else now)


def _quality(db: sqlite3.Connection, subject: str, stamp: int, data: dict, revision: int,
             warning_ms: int) -> tuple[str, float | None, int | None]:
    """Only packet probes contribute to the loss threshold. Proxy failures have their own semantics."""
    sent, lost = data.get('sent', 0), data.get('lost', 0)
    packets = sent > 1
    delays = [data['delay']] if 'delay' in data else []
    for row in db.execute('SELECT sent,lost,delay FROM samples WHERE subject=? AND revision=? '
                          "AND state IN ('ok','warn') AND stamp>? AND stamp<?", (subject,revision,stamp-120,stamp)):
        sent += row['sent'] or 0
        lost += row['lost'] or 0
        if row['delay'] is not None:
            delays.append(row['delay'])
    if packets and sent >= 25 and lost / sent >= .05:
        return 'loss', 100 * lost / sent, 5
    if len(delays) >= 5 and sum(delays) / len(delays) >= warning_ms:
        return 'latency', sum(delays) / len(delays), warning_ms
    return '', None, None


def record(db: sqlite3.Connection, subject: str, stamp: int, data: dict, now: int, revision: int,
           warning_ms: int = DEFAULT_WARNING_MS) -> None:
    """A delayed/duplicate sample can fill a chart but cannot revive a host or fire a live alert."""
    old = db.execute('SELECT * FROM latest WHERE subject=?', (subject,)).fetchone()
    if old and old['revision'] != revision:
        _retire(db, subject, revision // 1000000)
        old = None
    timely = stamp > now - 3 * INTERVAL and (not old or stamp > old['stamp'])
    state = data['state']
    reason = data.get('reason', '')
    reading = threshold = None
    probe = subject.startswith('probe:')
    fails = successes = 0
    last_ok = old['last_ok'] if old else None
    if timely:
        previous = old['state'] if old else 'unknown'
        continuous = old and stamp - old['stamp'] <= (360 if probe else 45)
        if probe and state == 'unknown' and previous == 'down' and reason == 'probe':
            state, reason = previous, old['reason']
        if state == 'ok' and not subject.startswith('link:') and data.get('delay', 0) >= warning_ms:
            state, reason, reading, threshold = 'warn', 'latency', data['delay'], warning_ms
            data = dict(data, state=state, reason=reason)
        if state == 'down':
            fails = (old['failures'] if continuous else 0) + 1
            if not probe and fails < 3 and previous != 'down':
                state = 'checking'
        elif state == 'ok':
            last_ok = stamp
            successes = (old['successes'] if continuous else 0) + 1
            if previous == 'down' and not probe and successes < 2:
                state, reason = previous, old['reason']
        if state == 'ok' and subject.startswith('link:') and data.get('sent'):
            quality, reading, threshold = _quality(db, subject, stamp, data, revision, warning_ms)
            if quality:
                state, reason = 'warn', quality
        since = old['since'] if old and previous == state else stamp
        if state != previous:
            if previous == 'checking' and state == 'down':
                since = old['since']
            _transition(db, subject, state, reason, since)
        db.execute('INSERT OR REPLACE INTO latest VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (subject, stamp, state, reason, since, fails, successes, last_ok, json.dumps(data), revision))
    columns = 'subject,stamp,state,reason,reading,threshold,' + ','.join(METRICS) + ',revision'
    values = (subject, stamp, state, reason, reading, threshold, *(data.get(k) for k in METRICS), revision)
    db.execute(f"INSERT OR IGNORE INTO samples ({columns}) VALUES ({','.join('?' for _ in values)})", values)


def maintain(subjects: dict[str, int] | None, now: int, clean: bool) -> None:
    with history(write=True) as db:
        if subjects is None:
            from database.db_monitoring import monitor_revisions, monitor_topology
            subjects = monitor_revisions(monitor_topology())
        reconcile(db, subjects, now)
        rows = {r['subject']: r for r in db.execute('SELECT * FROM latest')}
        for subject, revision in subjects.items():
            created = revision // 1000000
            row = rows.get(subject)
            age = now - (row['stamp'] if row else created)
            deadline = 360 if subject.startswith('probe:') else 3 * INTERVAL
            if age < deadline or (row and row['state'] == 'missing'):
                continue
            _transition(db, subject, 'missing', 'missing', now)
            db.execute("INSERT INTO latest VALUES(?,?,'missing','missing',?,0,0,NULL,'{}',?) "
                       "ON CONFLICT(subject) DO UPDATE SET state='missing',reason='missing',since=excluded.since,"
                       "successes=0,failures=0", (subject, created, now, revision))
        if clean:
            db.execute('DELETE FROM samples WHERE stamp<?', (now - RETENTION,))
            db.execute('DELETE FROM incidents WHERE ended<?', (now - RETENTION,))
            db.execute('DELETE FROM switches WHERE stamp<?', (now - RETENTION,))


def _calendar(db: sqlite3.Connection, zone: tzinfo) -> None:
    """Count complete local days in the retained selection, before applying pagination."""
    db.create_function('local_day', 1, lambda stamp: datetime.fromtimestamp(stamp, zone).date().isoformat(),
                       deterministic=True)


def switch_history(node: str, offset: int, zone: tzinfo = timezone.utc) -> dict:
    with history() as db:
        _calendar(db, zone)
        rows = [dict(row) for row in db.execute(
            """SELECT stamp,src,dest,reason,count,COUNT(*) OVER day AS entries,
               SUM(CASE WHEN dest<>'' THEN count ELSE 0 END) OVER day AS transfers
               FROM switches WHERE node=? AND stamp>=?
               WINDOW day AS (PARTITION BY local_day(stamp))
               ORDER BY stamp DESC,src,dest,reason LIMIT 101 OFFSET ?""", (node, int(time.time())-RETENTION, offset))]
    return {'switches': rows[:100], 'more': len(rows)>100}


def distribution(links: list[str], seconds: int) -> dict:
    """Weight shares by customer bytes across all revisions of each current logical link."""
    now = int(time.time())
    slots = ','.join('?' for _ in links)
    with history() as db:
        amounts = dict(db.execute(
            f'SELECT subject, SUM(volume) FROM samples WHERE subject IN ({slots}) AND stamp>? AND stamp<=? '
            'GROUP BY subject', (*('link:' + key for key in links), now - seconds, now)))
    total = sum(v for v in amounts.values() if v is not None)
    routes = []
    for key in links:
        amount = amounts.get('link:' + key)
        share = 100 * amount / total if amount is not None and total else None
        routes.append(dict(id=key, volume=amount, traffic_share=share))
    return dict(seconds=seconds, routes=routes)


def notifications(flags: dict) -> list[dict]:
    """Consume transitions even while alerts are disabled. Suppress stale notices on restart."""
    pending = []
    with history(write=True) as db:
        for row in db.execute("SELECT * FROM incidents WHERE notified=0 OR (notified=1 AND ended IS NOT NULL)").fetchall():
            ended = row['ended'] is not None
            event = 'recovery' if ended else {'down': 'outage', 'warn': 'quality', 'missing': 'missing'}[row['state']]
            recovered = ended and row['notified'] == 1 and db.execute(
                "SELECT 1 FROM latest WHERE subject=? AND state='ok'", (row['subject'],)).fetchone()
            if flags[event] and (not ended or recovered):
                pending.append(dict(row, event=event))
            db.execute('UPDATE incidents SET notified=? WHERE id=?', (2 if ended else 1, row['id']))
    return pending


def snapshot(subjects: dict[str, int], now: int, offset: int = 0, focus: str = '', *,
             zone: tzinfo = timezone.utc, status: str = 'all', search: str = '',
             labels: dict[str, str] | None = None, event_subjects: set[str] | None = None,
             network_subjects: dict[str, set[str]] | None = None) -> dict:
    with history() as db:
        current = []
        for row in db.execute("SELECT * FROM latest"):
            if subjects.get(row['subject']) != row['revision']:
                continue
            item = {k: row[k] for k in ('subject', 'stamp', 'state', 'reason', 'since', 'last_ok')}
            deadline = 330 if row['subject'].startswith('probe:') else INTERVAL * 2
            if (now - row['stamp'] >= deadline
                    and row['state'] != 'missing'):
                item['state'] = 'stale'
            item['metrics'] = json.loads(row['data']) if now-row['stamp'] < RETENTION else {}
            if row['subject'].startswith(('link:', 'probe:')):
                strip = ['0'] * 30
                minutes = {}
                for sample in db.execute(
                        "SELECT stamp,state,reason,reading,threshold FROM samples "
                        "WHERE subject=? AND stamp BETWEEN ? AND ? ORDER BY stamp", (row['subject'], now-1799, now)):
                    idx = 29 - (now - sample['stamp']) // 60
                    rank = {'ok': '1', 'checking': '2', 'warn': '2', 'down': '3'}.get(sample['state'], '0')
                    if rank < strip[idx] or (sample['state']=='checking' and minutes.get(idx, {}).get('state')=='warn'):
                        continue
                    strip[idx] = rank
                    minutes[idx] = dict(sample, index=idx)
                item['strip'] = ''.join(strip)
                item['minutes'] = list(minutes.values())
            current.append(item)
        _calendar(db, zone)
        where = ['(ended IS NULL OR ended>=?)']
        args = [now-RETENTION]
        if event_subjects is not None:
            db.create_function('in_network', 1, event_subjects.__contains__)
            where.append('in_network(subject)')
        if focus:
            where.append('subject=?')
            args.append(focus)
        if status == 'issues':
            where.append('ended IS NULL')
        elif status != 'all':
            where.append('state=?')
            args.append(status)
        if search:
            titles = labels or {}
            query = search.casefold()
            db.create_function('matches', 1, lambda key: query in titles.get(key, key).casefold())
            where.append('matches(subject)')
        events = [dict(r, interrupted=bool(r['interrupted'])) for r in db.execute(
            f"""SELECT id,subject,started,ended,state,reason,interrupted,
                COUNT(*) OVER (PARTITION BY local_day(started)) AS entries
                FROM incidents WHERE {' AND '.join(where)} ORDER BY started DESC,id DESC LIMIT 101 OFFSET ?""",
            (*args, offset))]
        opened = {r[0] for r in db.execute('SELECT subject FROM incidents WHERE ended IS NULL')}
        counts = {key: len(opened & keys) for key, keys in (network_subjects or {}).items()}
        return {'now': now, 'latest': current, 'events': events[:100], 'more': len(events)>100,
                'open_count': len(opened.intersection(subjects)) if event_subjects is not None else len(opened),
                'network_counts': counts}


def timeline(subjects: list[str], seconds: int, now: int | None = None) -> dict:
    """Bucket after per-tick summation so fan-out never multiplies samples or averages speeds across entries."""
    now = now or int(time.time())
    step = RANGES[seconds]
    start = now - seconds
    combine = ','.join(('SUM' if k in ('rx','tx','up','down','sent','lost','volume') else 'AVG') + f'({k}) AS {k}'
                       for k in METRICS)
    outer = ','.join(('SUM' if k in ('down','up','sent','lost','volume') else 'AVG') + f'({k}) AS {k}' for k in METRICS)
    slots = ','.join('?' for _ in subjects)
    with history() as db:
        data = db.execute(f"""WITH ticks AS (
          SELECT stamp/15*15 t,{combine},MAX(state='down') AS bad,MAX(state='warn') AS weak,
          MAX(state IN ('ok','down','warn')) AS observed
          FROM samples WHERE subject IN ({slots}) AND stamp BETWEEN ? AND ? GROUP BY t)
          SELECT t/?*? AS stamp,{outer},SUM(bad) AS bad,SUM(weak) AS weak,SUM(observed) AS count
          FROM ticks GROUP BY t/? ORDER BY t""", (*subjects, start, now, step, step, step))
        points = [dict(row) for row in data]
        marks = []
        if len(subjects) == 1 and subjects[0].startswith(('link:', 'probe:')):
            # The strip opens the hourly view by exact time, even across a bucket boundary.
            # SQLite takes the associated columns from the latest sample per cause in longer ranges.
            mark_step = 1 if seconds == 3600 else step
            marks = [dict(row) for row in db.execute(
                """SELECT stamp/?*? AS bucket,MAX(stamp) AS stamp,state,reason,reading,threshold
                   FROM samples WHERE subject=? AND stamp BETWEEN ? AND ? AND state IN ('warn','checking')
                   GROUP BY stamp/?,state,reason ORDER BY MAX(stamp)""",
                (step, step, subjects[0], start, now, mark_step))]
        events = db.execute(f"""SELECT started,ended,state FROM incidents WHERE subject IN ({slots})
                                AND (ended IS NULL OR ended>?) AND started<=? ORDER BY started""",
                            (*subjects, start, now))
        downtime = gap = 0
        ends = {'down': start, 'missing': start}
        for row in events:
            kind = row['state']
            if kind not in ends:
                continue
            end = min(now, row['ended'] or now)
            duration = max(0, end - max(row['started'], ends[kind]))
            if kind == 'down':
                downtime += duration
            else:
                gap += duration
            ends[kind] = max(ends[kind], end)
    return {'now': now, 'start': start, 'step': step, 'points': points, 'marks': marks, 'downtime': downtime, 'gap': gap}
