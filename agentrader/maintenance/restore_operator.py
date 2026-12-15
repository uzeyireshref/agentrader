"""Verify an operator's external close against the session and broker fills."""
import json
import time

from agentrader.bot.account_ownership import AccountOwnership
from agentrader.bot.history import record_closed_trade_proof, save_trade_checkpoints
from agentrader.shared.records import canonical, digest, transaction
from agentrader.bot.restore_close import read_operator_orders
from agentrader.shared.execution_owner import execution_owner
from agentrader.shared.locking import mutation_lock
from agentrader.shared.restore_fence import review_required


def reconcile_operator_close(runner, session_id, order_ids):
    if (not order_ids or len(order_ids) > 20 or any(type(v) is not int or v <= 0 for v in order_ids)
            or len(set(order_ids)) != len(order_ids)):
        raise ValueError('RESTORE_OPERATOR_ORDER_IDS_INVALID')
    ids = sorted(order_ids)
    store = runner.store
    with mutation_lock(store.path), execution_owner(store.path):
        restoring = review_required(store.path, store.db)
        row = store.db.execute('SELECT active,body FROM managed_sessions WHERE session_id=?', (session_id,)).fetchone()
        if row is None:
            raise ValueError('RESTORE_OPERATOR_SESSION_REQUIRED')
        if not restoring and json.loads(row['body']).get('engine') not in ('v2','grid-v2','neutral-v2'):
            raise ValueError('RESTORE_REVIEW_NOT_PENDING')
        if not row['active']:
            session = json.loads(row['body'])
            proof = session.get('restore_operator_close', {})
            body = {key: value for key, value in proof.items() if key != 'digest'}
            if (session['status'] == 'CLOSED' and body.get('order_ids') == ids
                    and body.get('account_ref') == runner.account_ref and proof.get('digest') == digest(body)
                    and runner.book.state(session_id) == 'RELEASED'):
                return {'state':'CLOSED','session_id':session_id,'duplicate':True}
            raise ValueError('RESTORE_OPERATOR_ALREADY_CLOSED')
        session = runner._session(session_id)
        baseline = row['body']
        if session['account_ref'] != runner.account_ref:
            raise ValueError('RESTORE_ACCOUNT_MISMATCH')
        started = time.monotonic()
        runner.x.sync_time()
        ids_in_use = set()
        for (old_body,) in store.db.execute('SELECT body FROM managed_sessions WHERE active=0'):
            old = json.loads(old_body)
            if old.get('symbol') == session['symbol']:
                ids_in_use.update(old.get('restore_operator_close', {}).get('order_ids', []))
        if ids_in_use.intersection(ids):
            raise ValueError('RESTORE_OPERATOR_ORDER_ALREADY_BOUND')
        orders = read_operator_orders(runner, session, ids)
        trades = {}
        proof = AccountOwnership(runner).verify(
            account_positions=runner.x.get('/fapi/v3/account')['positions'],
            verified_trades=trades, closing_session=session_id, operator_orders=orders)
        if any(amount for (symbol, _), amount in proof['positions'].items() if symbol == session['symbol']):
            raise ValueError('RESTORE_OPERATOR_POSITION_NOT_FLAT')
        record_closed_trade_proof(session, trades[session_id])
        close = dict(order_ids=ids, account_ref=runner.account_ref, owner=runner.service.owner,
                     symbol=session['symbol'], session_id=session_id, plan_digest=session['plan_ref']['digest'],
                     order_hashes={str(o['orderId']):digest(o) for o in orders},
                     trade_hashes={str(t['id']):digest(t) for t in trades[session_id] if t['orderId'] in ids},
                     verified_at=time.time())
        session.update(active=False, status='CLOSED', restore_operator_close=close | {'digest':digest(close)})
        if 'phase' in session:
            session['phase'] = 'CLOSED'
        with transaction(store) as db:
            current = db.execute('SELECT body FROM managed_sessions WHERE session_id=? AND active=1',
                                 (session_id,)).fetchone()
            if current is None or current[0] != baseline or time.monotonic()-started > runner.limits.max_age_seconds:
                raise ValueError('RESTORE_OPERATOR_EVIDENCE_CHANGED_OR_EXPIRED')
            save_trade_checkpoints(db, proof['checkpoints'])
            for cid, status, actual in proof['terminal_intents']:
                db.execute('UPDATE intents SET state=?,response=? WHERE client_id=?',
                           (status, canonical(actual), cid))
                settle_cancel_aliases(db, runner.account_ref, session['symbol'], cid, actual)
            runner.book.close_session(session, flat_verified=True, orders_terminal=True, _db=db)
            runner.service.sync(db)
            event = 'restore_operator_close_verified' if restoring else 'operator_close_verified'
            runner.service.event(db, event, session['restore_operator_close'])
        return {'state':'CLOSED','session_id':session_id,'duplicate':False}


def settle_cancel_aliases(db, account_ref, symbol, cid, actual):
    if 'algoId' in actual:
        aliases = [('/fapi/v1/algoOrder', {'clientAlgoId':cid})]
    else:
        aliases = [('/fapi/v1/order', {'symbol':symbol, 'origClientOrderId':cid}),
                   ('/fapi/v1/order', {'symbol':symbol, 'orderId':actual['orderId']})]
    for route, params in aliases:
        body = json.dumps([route, params], sort_keys=True)
        key = digest(body)
        db.execute("""UPDATE v2_cancellations SET state='TERMINAL_OBSERVED'
            WHERE command_id=? AND body=? AND EXISTS
                (SELECT 1 FROM control WHERE name=? AND value=?)""",
            (key, body, 'cancel_account:'+key, account_ref))
