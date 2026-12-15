"""Read-only detection of unresolved financial delivery; no execution policy."""
import json

from agentrader.shared.records import digest


def pending_entry_cancel(store, session, account_ref, *, target=None):
    """Match either journal key for this exact SINGLE LIMIT entry."""
    if (session.get('engine') != 'v2' or session.get('account_ref') != account_ref
            or session['prepared']['entry']['params']['type'] != 'LIMIT'):
        return None
    intent = store.intent(session['entry_id'])
    if not intent or not store.db.execute("SELECT 1 FROM sqlite_schema WHERE name='v2_cancellations'").fetchone():
        return None
    observed = json.loads(intent['response'] or '{}')
    identities = [{'origClientOrderId': session['entry_id']}]
    if type(observed.get('orderId')) is int and observed.get('clientOrderId') == session['entry_id']:
        identities.append({'orderId': observed['orderId']})
    targets = [{'symbol': session['symbol'], **identity} for identity in identities]
    if target is not None and target not in targets:
        return None
    for params in targets:
        body = json.dumps(['/fapi/v1/order', params], sort_keys=True)
        key = digest(body)
        row = store.db.execute("""
            SELECT c.state FROM v2_cancellations c JOIN control b ON b.name='cancel_account:'||c.command_id
            WHERE c.command_id=? AND c.body=? AND b.value=? AND c.state IN ('SUBMITTING','UNKNOWN','ACKNOWLEDGED')
        """, (key, body, account_ref)).fetchone()
        if row:
            return key
    return None


def uncertain_financial(store, *, except_cancel=None, settling_close=None):
    if store.unresolved_account_command():
        return True
    tables = {r[0] for r in store.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in ('intents','v2_cancellations','batch_cancellations','order_create_batches','ws_deliveries'):
        if table == 'v2_cancellations' and table in tables and except_cancel:
            if store.db.execute("SELECT 1 FROM v2_cancellations WHERE state IN ('SUBMITTING','UNKNOWN') AND command_id<>? LIMIT 1",
                                (except_cancel,)).fetchone():
                return True
            continue
        if table in tables and store.db.execute(
                f"SELECT 1 FROM {table} WHERE state IN ('SUBMITTING','UNKNOWN') LIMIT 1").fetchone():
            return True
    if 'exchange_commands' in tables:
        from agentrader.bot.operation_catalog import OPERATIONS
        for row in store.db.execute("SELECT operation,command_id,state FROM exchange_commands WHERE state IN ('SUBMITTING','UNKNOWN')"):
            if row[0]=='CLOSE_POSITION' and row[1]==settling_close and row[2]=='UNKNOWN':
                continue
            if OPERATIONS.get(row[0],{}).get('mutates', True):
                return True
    return False
