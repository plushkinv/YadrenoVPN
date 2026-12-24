"""One durable continuation per initial purchase/trial, independent of settlement."""
import json
import time

from .connection import get_db

__all__ = ['get_key_issuance', 'save_key_issuance', 'due_key_issuance', 'claim_issuance_notice',
           'record_issuance_notice', 'finish_issuance_notice', 'issuance_status',
           'take_setup_delivery_retry']


def enqueue_issuance(conn, key_id, order_id):
    """The first caller runs immediately. Recover if it disappears after commit."""
    conn.execute("INSERT INTO key_issuance(key_id,order_id,next_at) VALUES (?,?,?)",
                 (key_id, order_id, int(time.time()) + 60))


def get_key_issuance(key_id, order_id=None):
    with get_db() as conn:
        row = conn.execute('SELECT * FROM key_issuance WHERE key_id=?', (key_id,)).fetchone()
        if row and (order_id is None or row['order_id'] == order_id):
            return dict(row)


def issuance_status(key_id, order_id=None):
    row = get_key_issuance(key_id, order_id)
    if row and row['state'] in ('retrying', 'awaiting_server', 'manual_required'):
        return row['state']


def save_key_issuance(key_id, *, finish=None, **changes):
    """Called under the owner lock. Release only this draft's configure receipt."""
    if not changes or changes.keys() - {
        'state', 'server_id', 'candidate_email', 'attempts', 'started_at', 'deadline',
        'remaining', 'next_at', 'last_error', 'notice', 'recipient', 'notice_at',
    }:
        raise ValueError('invalid issuance update')
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        updated = conn.execute('UPDATE key_issuance SET ' + ','.join(k+'=?' for k in changes)
                               + ' WHERE key_id=?', (*changes.values(), key_id)).rowcount
        if updated and finish:
            conn.execute("""UPDATE account_operations SET result_json=?,completed_at=?
                WHERE kind='key.configure' AND result_json IS NULL
                AND json_extract(request_json,'$.inputs.key_id')=?
                AND json_extract(request_json,'$.headless') IS NOT 1""",
                (json.dumps(finish), int(time.time()), key_id))


def due_key_issuance(now, *, notices=False, limit=25):
    """Read due rows only, including expired windows after a restart."""
    field = 'notice_at' if notices else 'next_at'
    with get_db() as conn:
        return [dict(row) for row in conn.execute(f"""
            SELECT i.key_id, i.order_id, k.user_id FROM key_issuance i
            JOIN vpn_keys k ON k.id=i.key_id
            JOIN payments p ON p.order_id=i.order_id AND p.user_id=k.user_id AND p.vpn_key_id=i.key_id
            WHERE i.{field}<=? AND p.status='paid' AND p.fulfillment_status='completed'
              AND NOT EXISTS (SELECT 1 FROM account_operations a WHERE a.user_id=k.user_id
                  AND a.kind='key.configure' AND json_extract(a.request_json,'$.attach_order_id')=p.order_id
                  AND (a.result_json IS NULL OR json_extract(a.result_json,'$.state')='completed'))
            ORDER BY i.{field},i.key_id LIMIT ?""", (now, limit))]


def claim_issuance_notice(key_id, notice, now):
    """Reserve presentation before leaving SQLite, without holding the key lock."""
    with get_db() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if not conn.execute("""UPDATE key_issuance SET notice_at=? WHERE key_id=?
                AND notice=? AND notice_at<=?""", (now+120, key_id, notice, now)).rowcount:
            return None
        row = dict(conn.execute('SELECT * FROM key_issuance WHERE key_id=?', (key_id,)).fetchone())
        if notice == 'ready' and conn.execute(
                "SELECT 1 FROM core_events WHERE event_name='key.delivered' AND source_id=?",
                (row['order_id'],)).fetchone():
            conn.execute('UPDATE key_issuance SET notice_at=NULL WHERE key_id=?', (key_id,))
            return None
        row['notified'] = json.loads(row['notified'])
        return row


def record_issuance_notice(key_id, notice, recipient, outcome, *, role=None):
    with get_db() as conn:
        conn.execute("""UPDATE key_issuance SET notified=json_set(notified,?,?)
            WHERE key_id=? AND notice IS ?""", (f'$."{role or notice}:{int(recipient)}"', outcome, key_id, notice))


def take_setup_delivery_retry(key_id, recipient, stage):
    """Only a failed immediate Telegram send can be replayed by a payment retry."""
    path = f'$."{stage}:{int(recipient)}"'
    with get_db() as conn:
        return bool(conn.execute("""UPDATE key_issuance SET notified=json_remove(notified,?)
            WHERE key_id=? AND notice IS NULL AND json_extract(notified,?)='not_sent'""",
            (path, key_id, path)).rowcount)


def finish_issuance_notice(key_id, notice):
    with get_db() as conn:
        conn.execute('UPDATE key_issuance SET notice_at=NULL WHERE key_id=? AND notice=?', (key_id, notice))
