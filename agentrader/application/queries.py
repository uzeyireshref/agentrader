"""Sanitized local observations. Opens the execution store in SQLite read-only mode."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import time

from agentrader.bot.capabilities import list_capabilities


class StorageUnavailable(RuntimeError):
    pass


def _recorded_closes(db, owner, reviews):
    from agentrader.shared.records import digest
    from agentrader.bot.native_trailing import verify_session_binding
    from agentrader.bot.risk import number

    receipts = {}
    rows = db.execute('''SELECT c.command_id,c.body,c.result,s.body AS session,p.session_id,p.owner,p.action_id,p.digest
        FROM json_each(?) j JOIN exchange_commands c ON c.command_id=j.key AND c.digest=j.value->>1
        JOIN managed_sessions s ON s.session_id=(CASE WHEN json_valid(c.body) THEN c.body END)->>'$.request.parameters.session_id' AND s.active=0
        JOIN risk_reservations r ON r.reservation_id=s.session_id AND r.account_ref=c.account_ref AND r.state='RELEASED'
        JOIN plan_versions p ON p.plan_id=s.body->>'$.plan_ref.plan_id' AND p.version=s.body->>'$.plan_ref.version'
        WHERE c.owner=? AND c.account_ref=j.value->>2 AND c.operation='CLOSE_POSITION' AND c.state='APPLIED'
          AND p.state='CLOSED' AND p.session_id=s.session_id''', (json.dumps(reviews), owner))
    for row in rows:
        try:
            cid = row['command_id']
            job, expected, account = reviews[cid]
            body, result, session = (json.loads(row[k]) for k in ('body','result','session'))
            if (digest(body) != expected or result['phase'] != 'FULL_FILL' or result['source_plan_state'] != 'CLOSED'
                    or number(result['remaining_quantity']) != 0
                    or not 0 < number(result['filled_quantity']) == number(result['requested_quantity'])
                    or session['id'] != row['session_id'] or session['status'] != 'CLOSED' or session['active'] is not False):
                continue
            verify_session_binding(session, row, row['session_id'], account, owner)
            receipts[job] = cid
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            continue
    return receipts


def execution_status(database, owner, clock=time.time, *, close_reviews=None):
    database = Path(database)
    if not database.exists():
        return {'storage': 'NOT_INITIALIZED', 'observation': 'LOCAL_ONLY', 'exchange_access': 'NOT_CHECKED',
                'entry_halted': None, 'active_sessions': [], 'intent_counts': {}}
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')  # All summaries refer to the same local snapshot.
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'control', 'intents', 'managed_sessions'} <= tables:
                return {'storage': 'INCOMPLETE_SCHEMA', 'observation': 'LOCAL_ONLY', 'exchange_access': 'NOT_CHECKED',
                        'entry_halted': None, 'active_sessions': [], 'intent_counts': {}}
            from agentrader.shared.storage_context import execution_context_state
            context = execution_context_state(db)
            if context != 'VERIFIED':
                return {'storage': context, 'observation': 'LOCAL_ONLY', 'exchange_access': 'NOT_CHECKED',
                        'entry_halted': None, 'active_sessions': [], 'intent_counts': {}}
            owner_row = db.execute("SELECT value FROM control WHERE name='plan_owner'").fetchone() if 'control' in tables else None
            if owner_row and owner_row[0] != owner:
                return {'storage': 'OWNER_MISMATCH', 'observation': 'LOCAL_ONLY', 'exchange_access': 'NOT_CHECKED',
                        'entry_halted': None, 'active_sessions': [], 'intent_counts': {}}
            halted = bool(db.execute("SELECT 1 FROM control WHERE name='halt'").fetchone()) if 'control' in tables else False
            counts = {r['state']: r['n'] for r in db.execute('SELECT state,COUNT(*) AS n FROM intents GROUP BY state')} if 'intents' in tables else {}
            sessions = []
            if 'managed_sessions' in tables:
                rows = db.execute('SELECT session_id,body FROM managed_sessions WHERE active=1 ORDER BY session_id LIMIT 101').fetchall()
                if len(rows) > 100:
                    raise StorageUnavailable()
                for row in rows:
                    body = json.loads(row['body'])
                    from agentrader.bot.single_evidence import projected_status
                    item = {'session_id': row['session_id'], 'symbol': body.get('symbol'),
                            'engine': body.get('engine', 'legacy'), 'state': projected_status(db, body)}
                    if owner_row and item['engine']=='v2' and 'order_projection' in tables:
                        entry=db.execute('SELECT status FROM order_projection WHERE client_id=? AND owner=? AND symbol=?',
                                         (body.get('entry_id'),row['session_id'],item['symbol'])).fetchone()
                        if entry and entry[0] in ('CANCELED','EXPIRED','EXPIRED_IN_MATCH','FILLED'):
                            item['terminal_entry']=entry[0]
                    h = db.execute('SELECT value FROM control WHERE name=?', ('runtime_health:' + row['session_id'],)).fetchone() if 'control' in tables else None
                    item['monitor_paused'] = db.execute(
                        'SELECT 1 FROM control WHERE name=?', ('bot_monitor_paused:' + row['session_id'],)
                    ).fetchone() is not None
                    if h:
                        health = json.loads(h[0])
                        from agentrader.shared.monitor_health import SUCCESS_STATES, monitor_health
                        item['monitor'] = {'health': monitor_health(health,clock()),
                                           'observed_at': health['observed_at'], 'state': health['state'],
                                           'last_success_at': health.get('last_success_at', health['observed_at'] if health['state'] in SUCCESS_STATES else None)}
                        last = health.get('last_position')
                        if (owner_row and item['engine'] == 'v2' and isinstance(last, dict)
                                and isinstance(last.get('amount'), str)
                                and isinstance(last.get('observed_at'), (int, float))):
                            item['monitor']['last_position'] = {k: last[k] for k in ('amount', 'observed_at')}
                        diagnostic = health.get('diagnostic')
                        if owner_row and isinstance(diagnostic, dict) and diagnostic.get('category')=='TRADE_HISTORY_COVERAGE':
                            affected = diagnostic.get('affected_session_id')
                            if isinstance(affected, str):
                                item['trade_history_review'] = _history_review(db, tables, affected, diagnostic)
                    else:
                        item['monitor'] = {'health': 'NOT_OBSERVED'}
                        started = body.get('started_ms')
                        if type(started) is int and started > 0:
                            item['monitor']['started_ms'] = started
                    sessions.append(item)
            proof = db.execute("SELECT value FROM control WHERE name='worker_readiness'").fetchone()
            # Invalidation hints only. The ticket still reads its account-bound
            # snapshot before displaying a financial result.
            settled = []
            if owner_row and 'exchange_commands' in tables:
                settled = [r[0] for r in db.execute("""SELECT command_id FROM
                    (SELECT command_id,operation,state FROM exchange_commands
                     WHERE owner=? ORDER BY rowid DESC LIMIT 200)
                    WHERE operation IN ('CLOSE_POSITION','REDUCE_POSITION')
                    AND state IN ('APPLIED','FINAL_WITH_ERRORS')""",(owner,))]
            from agentrader.shared.restore_fence import review_required
            restoring = review_required(database,db)
            receipts = {}
            if close_reviews and owner_row and not restoring and {'exchange_commands','risk_reservations','plan_versions'} <= tables:
                receipts = _recorded_closes(db, owner, close_reviews)
            return {'storage': 'AVAILABLE', 'observation': 'LOCAL_ONLY', 'exchange_access': 'NOT_CHECKED',
                    'settled_reductions':settled,
                    'worker_evidence': json.loads(proof[0]) if proof else None,
                    'restore_required':restoring, 'recorded_closes':receipts,
                    'entry_halted': halted, 'active_sessions': sessions, 'intent_counts': counts}
    except (sqlite3.Error, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise StorageUnavailable('Yerel işlem durumu okunamadı.') from None


def _history_review(db, tables, affected, diagnostic):
    row = db.execute('SELECT body FROM managed_sessions WHERE session_id=?', (affected,)).fetchone()
    saved = json.loads(row['body']) if row else {}
    account = saved.get('account_ref')
    reservation = db.execute(
        'SELECT state FROM risk_reservations WHERE reservation_id=? AND account_ref=?',
        (affected,account)).fetchone() if account and 'risk_reservations' in tables else None
    return {
        **{key:diagnostic[key] for key in (
            'category','code','window_start_ms','window_end_ms',
            'checkpoint_covered_through_ms','checkpoint_digest') if key in diagnostic},
        'affected_session_id': affected, 'account_ref': account,
        'plan_digest': saved.get('plan_ref',{}).get('digest'),
        'reservation_state': reservation['state'] if reservation else None,
        'observation': 'LOCAL_ONLY', 'broker_evidence_verified': False,
        'next_review': 'VERIFY_ACCOUNT_ORDER_CHILD_AND_COMPLETE_FILL_HISTORY',
    }


def capabilities():
    return list_capabilities()
