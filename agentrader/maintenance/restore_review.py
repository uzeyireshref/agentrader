"""Retire restored authority and require live evidence to resume execution."""
from contextlib import ExitStack, closing, contextmanager
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from agentrader.shared.records import transaction
from agentrader.bot.risk import number
from agentrader.bot.uncertainty import uncertain_financial
from agentrader.shared.execution_owner import execution_owner, require_owner, transfer_owner
from agentrader.shared.locking import execution_lock
from agentrader.shared.restore_fence import MARKER, ORIGIN_KEY, REQUIRED, REVIEW_KEY, review_required
from agentrader.shared.state import StateStore
from agentrader.shared.storage_context import tables


def retire_execution_authority(db):
    db.execute("DELETE FROM control WHERE name='worker_readiness'")
    db.execute("""DELETE FROM plan_slots WHERE EXISTS (
        SELECT 1 FROM plan_versions p WHERE p.plan_id=plan_slots.plan_id
        AND p.version=plan_slots.version AND p.state IN ('PENDING_APPROVAL','PENDING_ACTIVATION','AUTHORIZED'))""")
    db.execute("""UPDATE plan_versions SET state='CANCELED',approval_until=NULL
        WHERE state IN ('PENDING_APPROVAL','PENDING_ACTIVATION','AUTHORIZED')""")
    existing = tables(db)
    if 'terminal_review_receipts' in existing:
        db.execute('DELETE FROM terminal_review_receipts')
    for table in ('exchange_commands', 'account_commands', 'margin_commands', 'order_modifications',
                  'order_modify_batches', 'order_create_batches'):
        if table in existing:
            db.execute(f"UPDATE {table} SET state='CANCELED' WHERE state='PREPARED'")
    if 'cancel_timers' in existing:
        db.execute("UPDATE cancel_timers SET state='PAUSED_UNSAFE' WHERE state='ACTIVE'")


def retire_application_authority(db):
    existing = tables(db)
    now = time.time()
    if 'app_bot_jobs' in existing:
        db.execute("""UPDATE app_bot_jobs SET state='NEEDS_REVIEW',error_code=?,updated_at=?
            WHERE state='RUNNING' AND action='CONFIRM'""", (REQUIRED, now))
        db.execute("""UPDATE app_bot_jobs SET state='FAILED',error_code=?,updated_at=?
            WHERE (state IN ('PENDING','RUNNING') AND action IN
                ('SAVE_PLAN','PREVIEW_PLAN','PREVIEW_PLAN_AUTHORIZATION','PREVIEW_COMMAND','PREVIEW_CONTROL','CONFIRM'))
            OR (state='SUCCEEDED' AND action IN
                ('PREVIEW_PLAN','PREVIEW_PLAN_AUTHORIZATION','PREVIEW_COMMAND','PREVIEW_CONTROL'))""",
                   (REQUIRED, now))
    if 'app_chart_approvals' in existing:
        db.execute("""UPDATE app_chart_approvals SET state='EXPIRED',updated_at=?
            WHERE state IN ('PENDING','RUNNING')""", (now,))


def fence_restored_set(staging):
    with closing(StateStore(staging / 'execution.sqlite3')) as store, transaction(store) as db:
        db.execute('INSERT OR REPLACE INTO control VALUES (?,?)', (REVIEW_KEY, 'required'))
        retire_execution_authority(db)
    with closing(sqlite3.connect(staging / 'application.sqlite3')) as app, app:
        retire_application_authority(app)
        # Invalidate only the restored copy before it can serve requests.
        # The table is absent in backups from before migration 18.
        if 'app_browser_sessions' in tables(app):
            app.execute('DELETE FROM app_browser_sessions')


def local_blockers(store, account_ref, owner):
    db = store.db
    binding = db.execute("SELECT value FROM control WHERE name='plan_owner'").fetchone()
    if binding and binding[0] != owner:
        return True
    if store.sessions() or unresolved_delivery(store):
        return True
    if db.execute("SELECT 1 FROM plan_versions WHERE state IN ('EXECUTING','MANAGING','NEEDS_REVIEW') LIMIT 1").fetchone():
        return True
    if db.execute("""SELECT 1 FROM intents WHERE state NOT IN
            ('FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED','FINISHED','RESOLVED_FLAT','NOT_SENT') LIMIT 1""").fetchone():
        return True
    existing = tables(db)
    if 'risk_reservations' in existing and db.execute("SELECT 1 FROM risk_reservations WHERE state!='RELEASED' LIMIT 1").fetchone():
        return True
    return account_binding_mismatch(store, account_ref)


def unresolved_delivery(store):
    if uncertain_financial(store):
        return True
    db = store.db
    existing = tables(db)
    for table, condition in (
        ('order_modifications', "state IN ('SUBMITTING','UNKNOWN')"),
        ('order_modify_batches', "state IN ('SUBMITTING','UNKNOWN')"),
        ('cancellation_members', "state IN ('SUBMITTING','UNKNOWN','RESPONSE_RECEIVED')"),
        ('cancel_timer_attempts', "state IN ('SUBMITTING','UNKNOWN')"),
        ('v2_cancellations', "state IN ('ACKNOWLEDGED','RESPONSE_RECEIVED')"),
    ):
        if table in existing and db.execute(f'SELECT 1 FROM {table} WHERE {condition} LIMIT 1').fetchone():
            return True
    return False


def account_binding_mismatch(store, account_ref):
    db = store.db
    existing = tables(db)
    for table in ('managed_sessions', 'risk_reservations', 'exchange_commands', 'account_commands', 'margin_commands'):
        if table in existing and db.execute(
            f"""SELECT 1 FROM {table} WHERE json_extract(body,'$.account_ref') IS NOT NULL
            AND json_extract(body,'$.account_ref')!=? LIMIT 1""", (account_ref,),
        ).fetchone():
            return True
    return False


def verify_flat_account(exchange):
    from agentrader.bot.history_reconciliation import flat_proof

    started = time.monotonic()
    exchange.sync_time()
    config = exchange.get('/fapi/v1/accountConfig')
    if config.get('canTrade') is not True:
        raise ValueError('RESTORE_ACCOUNT_NOT_READY')
    flat_proof(exchange, time.monotonic)
    rows = exchange.get('/dapi/v1/positionRisk')
    if not isinstance(rows, list) or any(number(row['positionAmt']) != 0 for row in rows):
        raise ValueError('RESTORE_ACCOUNT_NOT_FLAT')
    if exchange.get('/dapi/v1/openOrders') != [] or exchange.get('/dapi/v1/openAlgoOrders') != []:
        raise ValueError('RESTORE_OPEN_ORDERS_PRESENT')
    if time.monotonic() - started > 15:
        raise ValueError('RESTORE_EVIDENCE_EXPIRED')
    return started


def confirmation_blocked(app, store, owner, account_ref):
    """Prove an interrupted confirmation from its stored review and command journal."""
    from agentrader.application.bot_inbox import BotInbox, checksum
    from agentrader.bot.operation_catalog import OPERATIONS
    from agentrader.shared.records import digest

    if 'app_bot_jobs' not in tables(app):
        return False
    app.row_factory = sqlite3.Row
    for job in app.execute("""SELECT * FROM app_bot_jobs WHERE action='CONFIRM'
                             AND state IN ('RUNNING','NEEDS_REVIEW')"""):
        try:
            payload = json.loads(job['payload'])
            BotInbox._validate_payload('CONFIRM', payload)
            review_id = payload['review_id']
            if (job['owner'] != owner or payload['account_ref'] != account_ref or
                    job['payload_hash'] != checksum([owner, 'CONFIRM', payload]) or
                    job['job_id'] != 'job-' + checksum([owner, ['confirm', review_id]])[:40]):
                return True
            row = app.execute("SELECT * FROM app_bot_jobs WHERE job_id=? AND owner=?", (review_id, owner)).fetchone()
            if (row is None or row['action'] not in
                    ('PREVIEW_PLAN','PREVIEW_PLAN_AUTHORIZATION','PREVIEW_COMMAND','PREVIEW_CONTROL') or
                    row['payload_hash'] != checksum([owner, row['action'], json.loads(row['payload'])])):
                return True
            review = json.loads(row['result'])
            if (checksum(review) != row['result_hash'] or
                    checksum({key: value for key, value in review.items() if key != 'review_digest'}) != payload['review_digest'] or
                    review['review_digest'] != payload['review_digest'] or review['account_ref'] != account_ref):
                return True
            if (row['action'] == 'PREVIEW_CONTROL' and review['kind'] == 'CONTROL' and
                    review['payload']['kind'] in ('HALT_ENTRY', 'RESUME_MONITOR')):
                continue
            if row['action'] in ('PREVIEW_PLAN','PREVIEW_PLAN_AUTHORIZATION') and review['kind'] == 'PLAN':
                ref = review['payload']
                plan = store.db.execute('SELECT * FROM plan_versions WHERE plan_id=? AND version=?',
                                        (ref['plan_id'], ref['version'])).fetchone()
                if (plan is not None and plan['owner'] == owner and plan['digest'] == ref['plan_digest'] and
                        digest(json.loads(plan['body'])) == ref['plan_digest'] and not plan['action_id'] and
                        not store.db.execute('SELECT 1 FROM plan_actions WHERE plan_id=? AND version=?',
                                             (ref['plan_id'], ref['version'])).fetchone()):
                    continue
                return True
            if review['kind'] != 'COMMAND' or row['action'] != 'PREVIEW_COMMAND':
                return True
            ref = review['payload']
            command = store.db.execute('SELECT * FROM exchange_commands WHERE command_id=?', (ref['command_id'],)).fetchone()
            if command is None:
                return True
            body = json.loads(command['body'])
            if (command['digest'] != ref['digest'] or digest(body) != ref['digest'] or
                    command['owner'] != owner or command['account_ref'] != account_ref or
                    body['command_id'] != command['command_id'] or body['owner'] != owner or
                    body['account_ref'] != account_ref or body['request']['operation'] != command['operation']):
                return True
            if (OPERATIONS[command['operation']]['mutates'] and command['state'] not in
                    ('PREPARED','CANCELED','REJECTED','NOT_SENT','EXPIRED','APPLIED','FINAL_WITH_ERRORS')):
                return True
        except (ValueError, TypeError, KeyError, sqlite3.Error):
            return True
    return False


def restore_origin(db):
    row = db.execute('SELECT value FROM control WHERE name=?', (ORIGIN_KEY,)).fetchone()
    if row is None:
        raise ValueError('RESTORE_ORIGIN_REQUIRED')
    files = json.loads(row[0])
    if (not isinstance(files, list) or len(files) != 2 or
            any(not isinstance(p, str) or not Path(p).is_absolute() for p in files)):
        raise ValueError('RESTORE_ORIGIN_INVALID')
    return tuple(Path(p).resolve() for p in files)


@contextmanager
def restore_stores(settings, exchange, expected_account_ref):
    from .backup import readonly, service_locks

    database, app_path = settings.execution_database, settings.application_database
    if (app_path != database.parent / 'application.sqlite3'
            or database.name != 'execution.sqlite3' or not app_path.is_file() or not database.is_file()):
        raise ValueError('RESTORE_STORE_SET_REQUIRED')
    if not exchange.config.api_key:
        raise ValueError('RESTORE_ACCOUNT_IDENTITY_REQUIRED')
    account_ref = hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
    if expected_account_ref != account_ref:
        raise ValueError('RESTORE_ACCOUNT_MISMATCH')
    with closing(readonly(database)) as snapshot:
        if not review_required(database, snapshot):
            raise ValueError('RESTORE_REVIEW_NOT_PENDING')
        source_path, source_app = restore_origin(snapshot)
    source = replace(settings, execution_database=source_path, application_database=source_app)
    if {source_path, source_app} & {database, app_path}:
        raise ValueError('RESTORE_ORIGIN_INVALID')
    with ExitStack() as stack:
        locks = set(service_locks(settings)) | set(service_locks(source))
        for lock in sorted(locks, key=lambda p: (p.name.endswith('.execution.lock'), str(p))):
            stack.enter_context(execution_lock(lock))
        authority = stack.enter_context(execution_owner())
        store = stack.enter_context(closing(StateStore(database)))
        if not review_required(database, store.db) or restore_origin(store.db) != (source_path, source_app):
            raise ValueError('RESTORE_REVIEW_CHANGED')
        active = authority.execute('SELECT path FROM active_store').fetchone()
        prior = None
        if active is None or Path(active[0]).resolve() != database:
            if not source_path.is_file() or not source_app.is_file():
                raise ValueError('RESTORE_SOURCE_STORE_REQUIRED')
            prior = stack.enter_context(closing(StateStore(source_path)))
            require_owner(authority, source_path)
            if review_required(source_path, prior.db):
                raise ValueError('RESTORE_SOURCE_REVIEW_REQUIRED')
            with closing(readonly(source_app)) as app:
                if confirmation_blocked(app, prior, settings.owner, account_ref):
                    raise ValueError('RESTORE_APPLICATION_RECONCILIATION_REQUIRED')
        else:
            require_owner(authority, database)
        # Check source (and any resumed target) dispatches left by an OS kill.
        validate_interrupted_dispatch(authority, prior or store)
        yield store, prior, authority, account_ref


def compare_source_evidence(prior, store):
    from agentrader.shared.records import digest

    proof_tables = ('managed_sessions', 'intents', 'single_protection_evidence', 'risk_reservations',
                    'plan_actions', 'v2_cancellations', 'batch_cancellations',
                    'position_actions', 'order_modifications', 'order_modify_batches', 'cancel_timers',
                    'cancel_timer_attempts', 'ws_deliveries', 'exchange_commands',
                    'account_commands', 'margin_commands', 'cancellation_members',
                    'position_source_cancellations', 'order_create_batches',
                    'session_trade_checkpoints', 'single_reservation_caps')
    source_tables, target_tables = tables(prior.db), tables(store.db)
    for table in proof_tables:
        if table in source_tables or table in target_tables:
            if table not in source_tables or table not in target_tables:
                raise ValueError('RESTORE_SOURCE_EVIDENCE_CHANGED')
            # Authority retired in the target is intentionally different.
            sql = f'SELECT * FROM {table}'
            if table in ('exchange_commands','account_commands','margin_commands','order_modifications','order_modify_batches','order_create_batches'):
                sql += " WHERE state NOT IN ('PREPARED','CANCELED')"
            elif table == 'cancel_timers':
                sql = "SELECT timer_id,account_ref,owner,symbol,body,digest,seq,last_attempt_ms,expected_deadline_ms,settle_until_ms,CASE WHEN state='ACTIVE' THEN 'PAUSED_UNSAFE' ELSE state END FROM cancel_timers"
            if sorted(map(lambda row: digest(list(row)),prior.db.execute(sql))) != sorted(map(lambda row: digest(list(row)),store.db.execute(sql))):
                raise ValueError('RESTORE_SOURCE_EVIDENCE_CHANGED')


def moved_stop_recovery(store, exchange, owner):
    from agentrader.bot.history import conditional_child
    from agentrader.bot.plans import PlanService
    from agentrader.bot.execution_runner import ALGO_TERMINAL
    from agentrader.bot.single_runner import SingleRunner

    runner = SingleRunner(PlanService(store, owner), exchange, None)
    recovery = []
    for session in store.sessions():
        transitions = session.get('stop_transitions', [])
        if session.get('engine') != 'v2' or not transitions:
            continue
        runner._scope(session)
        transition = transitions[-1]
        if transition['state'] not in ('APPLIED', 'PROTECTION_LOST') or transition.get('previous_retained'):
            raise ValueError('RESTORE_STOP_TRANSITION_UNRECONCILED')
        proposal = transition['proposal']
        actual = runner._read_order(proposal['path'], {'clientAlgoId': proposal['params']['clientAlgoId']})
        if actual.get('algoStatus') in ALGO_TERMINAL:
            runner._verified_restore_terminal(proposal, actual)
            conditional_child(runner, actual, terminal=True)
            recovery.append(session['id'])
        elif transition['state'] == 'APPLIED':
            runner._verify_active_quantity_stop(proposal, actual)
        else:
            raise ValueError('RESTORE_STOP_TRANSITION_UNRECONCILED')
    return recovery


def begin_restore_handover(settings, exchange, *, expected_account_ref):
    """Transfer write authority for recovery while retaining the target fence."""
    with restore_stores(settings, exchange, expected_account_ref) as (store, prior, authority, account_ref):
        if prior is not None:
            # A protection handover requires an exact source snapshot.
            if (unresolved_delivery(prior) or account_binding_mismatch(prior, account_ref)
                    or account_binding_mismatch(store, account_ref)):
                raise ValueError('RESTORE_SOURCE_RECONCILIATION_REQUIRED')
            compare_source_evidence(prior, store)
        recovery = moved_stop_recovery(store, exchange, settings.owner)
        if prior is not None:
            transfer_owner(authority, prior.path, store.path)
    if recovery:
        return {'status':'RESTORE_HANDOVER_RECOVERY_REQUIRED','new_risk_authorized':False,
                'protection_recovery_sessions':recovery}
    return {'status':'RESTORE_HANDOVER_COMPLETED','new_risk_authorized':False}


def complete_restore_review(settings, exchange, *, expected_account_ref):
    """Release a fully reconciled flat restore under both stores and host authority."""
    with restore_stores(settings, exchange, expected_account_ref) as (store, prior, authority, account_ref):
        if prior is not None and local_blockers(prior, account_ref, settings.owner):
            raise ValueError('RESTORE_SOURCE_RECONCILIATION_REQUIRED')
        with transaction(store) as db:
            db.execute('INSERT OR REPLACE INTO control VALUES (?,?)', (REVIEW_KEY, 'required'))
            retire_execution_authority(db)
        if local_blockers(store, account_ref, settings.owner):
            raise ValueError('RESTORE_LOCAL_RECONCILIATION_REQUIRED')
        if prior is not None:
            compare_source_evidence(prior, store)
        observed = verify_flat_account(exchange)
        with closing(sqlite3.connect(settings.application_database.as_uri() + '?mode=rw', uri=True)) as app, app:
            retire_application_authority(app)
            if confirmation_blocked(app, store, settings.owner, account_ref):
                raise ValueError('RESTORE_APPLICATION_RECONCILIATION_REQUIRED')
        with transaction(store) as db:
            if time.monotonic() - observed > 15 or local_blockers(store, account_ref, settings.owner):
                raise ValueError('RESTORE_EVIDENCE_EXPIRED_OR_CHANGED')
            # Commit authority first. If interrupted before the target commit,
            # the old source is fenced and the target stays in restore review.
            if prior is not None:
                transfer_owner(authority, prior.path, store.path)
            (store.path.parent / MARKER).unlink(missing_ok=True)
            db.execute('DELETE FROM control WHERE name=?', (REVIEW_KEY,))
            db.execute('INSERT INTO events(event,payload) VALUES (?,?)',
                       ('restore_review_completed', '{"verified_flat":true,"open_orders":false}'))
    return dict(status='RESTORE_REVIEW_COMPLETED', old_authority_retired=True,
                automatic_worker_start=False, financial_execution_authorized=False)



def validate_interrupted_dispatch(authority, store):
    """Accept only terminal evidence for the exact interrupted broker request."""
    from agentrader.shared.records import digest

    def verify_post(route, params):
        cid = params.get('newClientOrderId') or params.get('clientAlgoId')
        intent = store.intent(cid) if cid else None
        if intent is None or intent['path'] != route or json.loads(intent['params']) != params:
            return False
        if intent['state'] in ('FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH','FINISHED'):
            return True
        response = json.loads(intent['response'] or 'null') or {}
        return intent['state'] == 'REJECTED' and response.get('delivery_status') in ('NOT_SENT','REJECTED')

    for _, method, route, raw in authority.execute(
            'SELECT id,method,endpoint,params FROM interrupted_dispatch WHERE path=?', (str(store.path),)):
        params = json.loads(raw)
        verified = method == 'POST' and route in ('/fapi/v1/order','/fapi/v1/algoOrder') and verify_post(route, params)
        if method == 'POST' and route == '/fapi/v1/batchOrders':
            members = json.loads(params['batchOrders'])
            verified = bool(members) and all(verify_post('/fapi/v1/order', item) for item in members)
        if method == 'DELETE' and 'v2_cancellations' in tables(store.db):
            body = json.dumps([route, params], sort_keys=True)
            verified = store.db.execute("""SELECT 1 FROM v2_cancellations WHERE command_id=?
                AND body=? AND state='TERMINAL_OBSERVED'""", (digest(body),body)).fetchone() is not None
        if not verified:
            raise ValueError('RESTORE_INTERRUPTED_DISPATCH_UNRECONCILED')
