"""Bind one SINGLE management request to the committed evidence and execution owner."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from decimal import Decimal
from hashlib import sha256
import json
import sqlite3

from agentrader.shared.records import canonical, digest
from agentrader.bot.single_evidence import (
    TERMINAL, SingleProtectionEvidence, declared_protections, has_timed_coverage, read_session_evidence,
    timed_observation, settled_protection,
)
from agentrader.bot.single_recovery import confirmed_sl_rejection, intent_for
from agentrader.shared.errors import ExchangeError
from agentrader.shared.locking import mutation_lock
from agentrader.shared.mutation_deadline import MutationDeadline, first_write_check
from agentrader.shared.restore_fence import review_required

ORDER = '/fapi/v1/order'
ALGO = '/fapi/v1/algoOrder'
_request = ContextVar('single_action_request', default=None)


class SingleActionDenied(ValueError, ExchangeError):
    def __init__(self, reason):
        ExchangeError.__init__(self, reason, delivery_status='NOT_SENT')


def _subject(db, method, path, params):
    """Recognize managed requests even when their caller supplies no decision."""
    if path not in (ORDER, ALGO) or method not in ('POST', 'DELETE'):
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='managed_sessions'").fetchone():
        return None
    if path == ALGO:
        cid = params.get('clientAlgoId')
        broker_key = 'algoId'
    else:
        cid = params.get('newClientOrderId' if method == 'POST' else 'origClientOrderId')
        broker_key = 'orderId'
    for (raw,) in db.execute('SELECT body FROM managed_sessions WHERE active=1'):
        session = json.loads(raw)
        if session.get('engine') != 'v2':
            continue
        if params.get('symbol', session['symbol']) != session['symbol']:
            continue
        proposals = (list(declared_protections(session)) if path == ALGO else session.get('exits', ()))
        candidates = {p['params'].get('clientAlgoId' if path == ALGO else 'newClientOrderId') for p in proposals}
        if path == ORDER and method == 'DELETE':
            candidates.add(session['entry_id'])
        if cid is not None and cid in candidates:
            return session['id']
        if broker_key in params:
            for candidate in candidates:
                row = db.execute('SELECT response FROM intents WHERE client_id=?', (candidate,)).fetchone()
                response = json.loads(row[0] or 'null') or {} if row else {}
                if str(response.get(broker_key)) == str(params[broker_key]):
                    return session['id']
            proof = read_session_evidence(db, session['id'])
            if proof and path == ALGO and any(
                str(order['algo_id']) == str(params[broker_key]) for order in proof[1]['orders'].values()
            ):
                return session['id']
            if proof and path == ORDER and any(
                str(order['child_id']) == str(params[broker_key]) for order in proof[1]['orders'].values()
            ):
                return session['id']
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='exchange_commands'").fetchone():
            commands = db.execute('SELECT body FROM exchange_commands WHERE account_ref=?',
                                  (session['account_ref'],))
            for (action,) in commands:
                command = json.loads(action)
                native = command.get('native') or {}
                if native.get('session_id') != session['id']:
                    continue
                native_cid = (native.get('params') or {}).get('clientAlgoId')
                if path == ALGO and cid == native_cid and cid is not None:
                    return session['id']
                if path == ALGO and broker_key in params and native_cid is not None:
                    saved = db.execute('SELECT response FROM intents WHERE client_id=?', (native_cid,)).fetchone()
                    response = json.loads(saved[0] or 'null') or {} if saved else {}
                    if str(response.get(broker_key)) == str(params[broker_key]):
                        return session['id']
        if method == 'POST' and params.get('symbol') == session['symbol']:
            exit_side = 'SELL' if session['plan']['direction'] == 'LONG' else 'BUY'
            if path == ALGO or params.get('side') == exit_side:
                return session['id']
    return None


def submission_reason(store, session, proposal, *, k3=False):
    proof = SingleProtectionEvidence(store, session).read()[1]
    if any(order['unresolved'] or order.get('child_pending') or order.get('pending_detail')
           or order.get('verified') and not timed_observation(order)
           for order in proof['orders'].values()):
        raise SingleActionDenied('SINGLE kapsamındaki broker çelişkisi çözülmedi.')
    if session['plan'].get('stop', '') is None:
        if k3:
            raise SingleActionDenied('K-3 için planın özgün stopu gerekli.')
        restoring = review_required(store.path, store.db)
        if proposal in session['protections'] and proposal['params']['type'] == 'TAKE_PROFIT_MARKET':
            cid = proposal['params']['clientAlgoId']
            if cid not in proof['orders']:
                return 'restore' if restoring else 'initial'
            if restoring and proof['orders'][cid].get('ever_active'):
                return 'restore'
        if proposal in session['exits']:
            return 'restore' if restoring else 'initial'
        raise SingleActionDenied('SINGLE önerisi stopsuz plan kapsamıyla uyuşmuyor.')
    base = session['protections'][0]
    cid = base['params']['clientAlgoId']
    base_intent = store.intent(cid)
    observed = proof['orders'].get(cid, {})
    if k3:
        original = session.get('sl_repair', base)
        intent = intent_for(store, original, observe_conflict=True)
        receipt = json.loads(intent['response'] or 'null') or {} if intent else {}
        if (not intent or intent['state'] != 'REJECTED' or not receipt.get('broker_rejected_sync')
                or receipt.get('broker_observed') or confirmed_sl_rejection(original, receipt) is None
                or SingleProtectionEvidence(store, session).order(original['params']['clientAlgoId']).get(
                    'absence_clock', (None, 0))[1] < 2):
            raise SingleActionDenied('SINGLE K-3 özgün ret yetkisi eksik.')
        if proposal.get('sl_recovery') is True and proposal in session['exits']:
            return 'k3-exit'
        if proposal == base and session.get('sl_repair'):
            return 'k3-repair'
        raise SingleActionDenied('SINGLE K-3 eylemi kalıcı öneriyle uyuşmuyor.')
    restoring = review_required(store.path, store.db)
    if proposal.get('sl_recovery') or (session.get('sl_repair') and proposal == base):
        raise SingleActionDenied('SINGLE K-3 önerisi olağan gönderimden yürütülemez.')
    if base_intent is not None and base_intent['state'] in ('UNKNOWN', 'SUBMITTING') and proposal != base:
        raise SingleActionDenied('SINGLE özgün SL teslimatı uzlaştırılmalı.')
    if proof['status'] == 'PROTECTED':
        if not has_timed_coverage(proof):
            raise SingleActionDenied('SINGLE koruma zaman kanıtı eksik.')
        return 'restore' if restoring else 'normal'
    if (not restoring and settled_protection(observed) and proposal in session['exits']
            and base_intent and not session.get('sl_repair')):
        return 'normal'
    if (observed.get('ever_active') and observed.get('verified') in TERMINAL
            and (proposal in session.get('exits', ()) or restoring)):
        return 'restore' if restoring else 'normal'
    if any(order['ever_active'] and order['role'] == 'quantity-sl'
           for order in proof['orders'].values()):
        if restoring or proposal in [t['proposal'] for t in session.get('stop_transitions', ())]:
            return 'restore' if restoring else 'normal'
    new_base = proposal == base and base_intent is not None and base_intent['state'] == 'SUBMITTING'
    if (base_intent is None or new_base) and not observed and not session.get('sl_repair') and (
            proposal == base or not restoring and proposal in session.get('exits', ())):
        return 'restore' if restoring else 'initial'
    if restoring and (proposal in session['protections'] or proposal in session['exits']):
        # The restore caller binds terminal/child or separately established absence.
        if not observed or observed.get('ever_active'):
            return 'restore'
    raise SingleActionDenied('SINGLE etkin koruma veya yetkili recovery kanıtı eksik.')

class SingleAction:
    def __init__(self, store, session, method, path, params, reason, amount, limits, *, deadline=None, mark=None, command_id=None):
        self.store = store
        self.session = session['id']
        self.account = session['account_ref']
        self.request = method, path, canonical(params)
        self.reason = reason
        self.mark = mark
        self.command_id = command_id
        self.amount = amount
        self.evidence_age = limits.max_age_seconds if limits is not None else 0
        self.deadline = deadline or MutationDeadline.from_duration(limits.max_age_seconds)
        self.restoring = review_required(store.path, store.db)
        self.revision, self.proof = SingleProtectionEvidence(store, session).read()
        self.session_digest = digest(session)
        self.generation = None
        self.entered = False
        self.dispatched = False
        self.started = False

    def _check_operator(self, method, path, params):
        row = self.store.db.execute(
            "SELECT account_ref,body,digest FROM exchange_commands WHERE command_id=? AND state='SUBMITTING'",
            (self.command_id,),
        ).fetchone()
        if row is None or row['account_ref'] != self.account:
            raise SingleActionDenied('SINGLE operatör eyleminin onaylı komutu eksik.')
        body = json.loads(row['body'])
        if digest(body) != row['digest']:
            raise SingleActionDenied('SINGLE operatör komut özeti değişti.')
        operation = body['request']['operation']
        native = body.get('native') or {}
        position = body.get('position') or {}
        if method == 'POST' and path == ALGO:
            if native.get('session_id') == self.session and native.get('params') == params:
                return
        elif method == 'POST' and position.get('session_id') == self.session:
            record = self.store.db.execute(
                'SELECT body,digest FROM position_actions WHERE command_id=?', (self.command_id,),
            ).fetchone()
            if record:
                data = json.loads(record['body'])
                if (digest(data) == record['digest'] and data['command_digest'] == row['digest']
                        and any(child['proposal']['params'] == params
                                for child in [data, *data.get('continuations', ())])):
                    return
        elif method == 'DELETE' and position.get('session_id') == self.session:
            session = self.store.active_session(self.session)
            if path == ORDER and params == {'symbol': session['symbol'], 'origClientOrderId': session['entry_id']}:
                return
            record = self.store.db.execute(
                'SELECT body,digest FROM position_actions WHERE command_id=?', (self.command_id,),
            ).fetchone()
            if record:
                data = json.loads(record['body'])
                children = (child['proposal']['params']['newClientOrderId']
                            for child in [data, *data.get('continuations', ())])
                if digest(data) == record['digest'] and any(
                    path == ORDER and params == {'symbol': session['symbol'], 'origClientOrderId': cid}
                    for cid in children
                ):
                    return
        elif method == 'DELETE' and operation in (
            'CANCEL_SELECTED_ORDERS', 'CANCEL_SYMBOL_ORDERS', 'CANCEL_ACCOUNT_ORDERS'
        ):
            from agentrader.bot.cancel_commands import _params
            if any(target['session_id'] == self.session and _params(target) == (path, params)
                   for target in body['cancellation']['targets']):
                return
        elif method == 'DELETE' and operation == 'CANCEL_NATIVE_TRAILING':
            creation = self.store.db.execute('SELECT body FROM exchange_commands WHERE command_id=?',
                                            (native.get('create_command_id'),)).fetchone()
            source = json.loads(creation[0]).get('native', {}) if creation else {}
            if (path == ALGO and source.get('session_id') == self.session
                    and params == {'clientAlgoId': source.get('params', {}).get('clientAlgoId')}):
                return
        raise SingleActionDenied('SINGLE operatör eylemi kalıcı komutla uyuşmuyor.')

    def _check_cancellation(self, path, params):
        if self.reason == 'operator':
            return
        target = params.get('clientAlgoId')
        coverage = self.proof['coverage'] or {}
        if self.reason == 'retire-target':
            from agentrader.bot.target_revision import verify
            session = self.store.active_session(self.session)
            verify(self.store,session)
            pending = session['pending_target']
            params_new = pending['proposal']['params']
            observed = self.proof['orders'].get(params_new['clientAlgoId'])
            if (path==ALGO and target==pending['previous'] and has_timed_coverage(self.proof)
                    and coverage['amount']==pending['amount'] and observed and observed['params']==params_new
                    and observed.get('verified')=='NEW' and not observed['unresolved'] and timed_observation(observed)):
                return
        elif self.reason == 'retire-stop':
            session = self.store.active_session(self.session)
            transition = session.get('stop_transitions', [])[-1]
            if (path == ALGO and transition['state'] == 'VERIFIED' and transition['previous'] == target
                    and has_timed_coverage(self.proof)
                    and transition['proposal']['params']['clientAlgoId'] in coverage.get('cids', ())):
                return
        elif path == ALGO and coverage.get('amount') == '0':
            known = self.proof['orders'].get(target)
            if known and timed_observation(known) and not known['unresolved']:
                return
        elif path == ORDER:
            if _subject(self.store.db, 'DELETE', path, params) == self.session or coverage.get('amount') == '0':
                return
        raise SingleActionDenied('SINGLE iptal eyleminin güvenli kapsamı doğrulanamadı.')

    def check(self):
        self.deadline.check()
        if self.mark is not None:
            self.mark.check()
        if self.restoring != review_required(self.store.path, self.store.db):
            raise SingleActionDenied('SINGLE koruma eyleminin restore yetkisi değişti.')
        session = self.store.active_session(self.session)
        if session is None or digest(session) != self.session_digest:
            raise SingleActionDenied('SINGLE koruma eyleminin kalıcı kapsamı değişti.')
        current = read_session_evidence(self.store.db, self.session)
        if (current[0] if current else 0) != self.revision:
            raise SingleActionDenied('SINGLE koruma eyleminin kanıtı değişti.')
        method, path, raw = self.request
        params = json.loads(raw)
        if self.reason == 'operator':
            self._check_operator(method, path, params)
        if method == 'POST':
            cid = params.get('clientAlgoId', params.get('newClientOrderId'))
            intent = self.store.intent(cid)
            if (self.store.db.in_transaction or not intent or intent['state'] != 'SUBMITTING'
                    or intent['path'] != path or canonical(json.loads(intent['params'])) != raw):
                raise SingleActionDenied('SINGLE eylemi commit edilmiş SUBMITTING ile eşleşmiyor.')
            if self.reason.startswith('k3-'):
                from agentrader.bot.strategy_market import StrategyMark
                from agentrader.shared.mutation_deadline import sample_authority_clock

                stop = session['protections'][0]
                original = session.get('sl_repair', stop)
                record = self.proof['orders'].get(original['params']['clientAlgoId'], {})
                current_clock = sample_authority_clock()
                observed_clock = record.get('absence_last')
                if (not isinstance(self.mark, StrategyMark) or self.mark.data['symbol'] != session['symbol']
                        or observed_clock is None or current_clock is None
                        or observed_clock[0] != current_clock[0]
                        or not 0 <= current_clock[1] - observed_clock[1] <= self.evidence_age):
                    raise SingleActionDenied('SINGLE K-3 son yokluk ve mark kanıtı geçersiz.')
                sign = 1 if session['plan']['direction'] == 'LONG' else -1
                crossed = sign * (self.mark.price - Decimal(stop['params']['triggerPrice'])) <= 0
                if crossed != (self.reason == 'k3-exit'):
                    raise SingleActionDenied('SINGLE K-3 etkin stop koşulu değişti.')
            if self.reason != 'operator':
                proposals = list(declared_protections(session)) + session['exits']
                proposal = next((item for item in proposals
                                 if item['path'] == path and item['params'] == params), None)
                if proposal is None or submission_reason(
                    self.store, session, proposal, k3=self.reason.startswith('k3-')
                ) != self.reason:
                    raise SingleActionDenied('SINGLE eylem kararı kalıcı yetkiyle uyuşmuyor.')
            expected = 'SELL' if session['plan']['direction'] == 'LONG' else 'BUY'
            if self.reason != 'operator' and (params.get('side') != expected
                    or params.get('positionSide') != self.proof['scope']['position_side']
                    or params.get('symbol') != session['symbol']):
                raise SingleActionDenied('SINGLE eyleminin sahipli tarafı değişti.')
            if 'quantity' in params and (
                    self.amount is None or not 0 < Decimal(params['quantity']) <= abs(self.amount)):
                raise SingleActionDenied('SINGLE eylemi sahipli miktarı aşıyor.')
        else:
            self._check_cancellation(path, params)
            key = digest(json.dumps([path, params], sort_keys=True))
            row = self.store.db.execute(
                'SELECT state FROM v2_cancellations WHERE command_id=?', (key,)).fetchone()
            if self.store.db.in_transaction or row is None or row[0] != 'SUBMITTING':
                raise SingleActionDenied('SINGLE iptal eyleminin commit edilmiş niyeti eksik.')

    def match(self, store, account, method, path, params):
        if (store.path != self.store.path or account != self.account
                or self.request != (method, path, canonical(params or {}))):
            raise SingleActionDenied('SINGLE finansal eylem isteği değişti.')
        self.check()

    def send(self, exchange, method, path, params):
        if self.dispatched or self.started:
            raise SingleActionDenied('SINGLE finansal eylem kararı kullanıldı.')
        from agentrader.shared.exchange import DemoExchange
        from agentrader.shared.execution_owner import current_grant, execution_owner
        from agentrader.shared.mutation_deadline import send_mutation

        with mutation_lock(self.store.path):
            self.match(self.store, self.account, method, path, params)
            venue = getattr(exchange, '_exchange', exchange)
            if isinstance(venue, DemoExchange):
                with execution_owner(self.store.path) as authority:
                    self.generation = current_grant(authority)
            token = _request.set(self)
            try:
                return send_mutation(exchange, method, path, params, self.deadline)
            finally:
                self.dispatched = True
                _request.reset(token)


@contextmanager
def managed_dispatch(database, db, authority, config, method, path, params):
    from agentrader.shared.execution_owner import current_grant, require_owner
    action = _request.get()
    account = sha256(config.api_key.encode()).hexdigest()
    params = dict(params or {})
    if db is None and database.is_file() and path in (ORDER, ALGO):
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as connection:
            subject = _subject(connection, method, path, params)
    else:
        subject = _subject(db, method, path, params) if db is not None else None
    if action is None:
        if subject is not None:
            raise SingleActionDenied('SINGLE finansal eylem kararı gerekli.')
        yield
        return
    if action.dispatched or action.started or action.entered or (
        subject is not None and action.session != subject
    ):
        raise SingleActionDenied('SINGLE finansal eylem kararı başka bir gönderime bağlı.')
    if database != action.store.path:
        raise SingleActionDenied('SINGLE finansal eyleminin execution deposu değişti.')
    action.match(action.store, account, method, path, params)
    generation = current_grant(authority)
    if action.generation is not None and action.generation != generation:
        raise SingleActionDenied('SINGLE finansal eyleminin owner nesli değişti.')
    action.generation = generation
    action.entered = True

    def first_write():
        require_owner(authority, database)
        if current_grant(authority) != generation or action.started:
            raise SingleActionDenied('SINGLE finansal eyleminin owner nesli değişti.')
        action.match(action.store, account, method, path, params)
        action.started = True

    token = first_write_check.set(first_write)
    try:
        yield
    finally:
        first_write_check.reset(token)


def guardian_dispatch(store, account, method, path, params):
    action = _request.get()
    if action is None:
        raise SingleActionDenied('SINGLE guardian finansal eylem kararı gerekli.')
    action.match(store, account, method, path, params)
