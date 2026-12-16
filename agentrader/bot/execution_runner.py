"""Shared execution, deadlines and monitoring for SINGLE, GRID and NEUTRAL.

Subclasses supply the strategy-specific session, scope and management decisions.
"""
from agentrader.bot.history import TERMINAL_ORDER_STATES, conditional_child, trading_income_usdt
from datetime import datetime, timezone
from functools import partial
import hashlib
import json
import time
from contextlib import contextmanager

from agentrader.shared.errors import ExchangeError, LocalRateLimit, MarketDataDeferred
from agentrader.bot.cancellation_schema import V2_CANCELLATIONS_DDL
from agentrader.bot.strategy_market import EntryPriceDeferred, StrategyMark, record_mark
from agentrader.bot.order_journal import OrderJournal
from agentrader.bot.order_send_guard import validate_before_send
from agentrader.shared.records import digest, transaction
from agentrader.bot.risk import number
from agentrader.bot.portfolio import Exposure
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.bot.reservations import ReservationBook
from agentrader.bot.v2_preflight import collect_flat_snapshot as account_snapshot, prepare_single, fresh
from agentrader.integration.chart_execution import guard_chart_entry
from agentrader.bot.recovery_guardian import GuardianDeadline, guardian_required, require_guardian
from agentrader.bot.entry_options import price_in_scope
from agentrader.bot.single_recovery import (
    ProtectionBudgetDeferred, ProtectionEvidenceError, confirmed_sl_rejection, ObservationChanged,
    definitely_unsent, intent_for, raw_order, refresh_normal_views, refresh_protection_views,
    require_absent
)

NORMAL_TERMINAL = TERMINAL_ORDER_STATES
ALGO_ACTIVE = {'NEW'}
ALGO_TERMINAL = {'CANCELED', 'FINISHED', 'REJECTED', 'EXPIRED'}


from agentrader.bot.single_action import SingleAction, SingleActionDenied, submission_reason
from agentrader.bot.single_evidence import SingleProtectionEvidence, declared_protections
from agentrader.shared.locking import mutation_lock
from agentrader.shared.restore_fence import review_required


# Entry decisions need income only for an active daily limit. Full account reviews still request it.
collect_flat_snapshot = partial(account_snapshot, full_history=False)


class ExecutionRunner:
    def __init__(self, service, exchange, limits, *, decision_only=False):
        self.decision_only = decision_only
        self.monitor_entries = None
        self.focused_monitor = False
        self.service, self.x, self.limits = service, exchange, limits
        self.store = service.store
        self.journal = OrderJournal(self.store)
        self.account_ref = hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
        self.book=ReservationBook(self.store,self.account_ref)
        self.store.db.execute(V2_CANCELLATIONS_DDL)

    def _save(self, session):
        self.store.save_session(session)

    @contextmanager
    def _claim_opening(self, row, sid, prepared, snapshot, *, authorize=None):
        """Commit web consent, reservation, claim and initial session together."""
        plan_id, version = row['plan_id'], row['version']
        # Preserve plan expiry synchronization even if the opening attempt rolls back.
        self.service.show(plan_id, version)

        def verify_plan(_db, claimed, _entry_id):
            if claimed['digest'] != row['digest'] or claimed['owner'] != self.service.owner:
                raise ValueError('Açılış öncesi plan kimliği değişti.')

        with transaction(self.store) as db:
            self.book.reserve(sid, self.service.owner, row['digest'],
                              [Exposure(**e) for e in prepared['exposures']], snapshot, self.limits, _db=db)
            if authorize is not None:
                authorize(db)
            entry_id = self.service.claim(plan_id, version, sid, _db=db, _on_claim=verify_plan)
            yield db, entry_id

    def _id(self, session, role):
        return 'agt-v2-' + digest([session['id'], role])[:27]

    def _read_strategy_mark(self, session):
        return self._strategy_mark(session, self.x.get('/fapi/v1/premiumIndex', {'symbol': session['symbol']}))

    def _strategy_mark(self, session, data):
        mark = StrategyMark(data, session['symbol'], getattr(self.x, 'offset_ms', 0), self.limits.max_age_seconds)
        record_mark(self.store, session['id'], mark)
        return mark

    def _daily_loss(self, account):
        if self.limits.max_daily_loss is None:
            return None
        assets = [a for a in account['assets'] if a['asset'] == 'USDT']
        if len(assets) != 1 or 'unrealizedProfit' not in assets[0]:
            raise ValueError('Günlük risk için USDT gerçekleşmemiş sonuç gerekli.')
        offset = getattr(self.x, 'offset_ms', 0)
        end = int(time.time()*1000) + offset
        midnight = datetime.fromtimestamp(end/1000, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        pnl = trading_income_usdt(self.x, int(midnight.timestamp()*1000), end)
        if datetime.fromtimestamp(time.time()+offset/1000, timezone.utc).date() != midnight.date():
            raise PreflightRejection('SNAPSHOT_STALE','Gün değişti; günlük kayıp görünümü yenilenmeli.')
        return max(-pnl - min(number(assets[0]['unrealizedProfit']), number(0)), number(0))

    def _snapshot(self,symbol,exclude_session=None,*,preview=False):
        from agentrader.bot.account_ownership import AccountOwnership
        options = {'decision_only': True} if self.decision_only else {}
        if any(s['id'] != exclude_session for s in self.store.sessions()):
            options.update(ownership=AccountOwnership(self,exclude_session),
                           portfolio_brackets=preview or (self.decision_only and exclude_session is not None))
        try:
            return collect_flat_snapshot(self.x,symbol,self.limits,**options)
        except ProtectionEvidenceError as error:
            if not self.decision_only:
                raise
            raise PreflightRejection('SESSION_PROTECTION_UNVERIFIED', str(error)) from error

    def _preview_risk(self, snapshot, prepared):
        if prepared['state']=='READY':
            prepared['portfolio_risk']=self.book.evaluate(snapshot,self.limits,exchange=self.x,
                extra_exposures=[Exposure(**e) for e in prepared['exposures']])

    def _guardian_deadline(self, plan, deadline):
        if guardian_required(self.store.path, plan):
            return GuardianDeadline(deadline, lambda: require_guardian(self.store.path, self.service.owner, self.x, self.limits))
        return deadline

    def _protection_journal(self, session):
        return SingleProtectionEvidence(self.store, session)

    def _require_absent(self, session, proposal, *, symbol_scoped=False, opened=None):
        journal = None
        if session.get('engine') == 'v2' and proposal['path'] == '/fapi/v1/algoOrder':
            journal = self._protection_journal(session)
        with mutation_lock(self.store.path):
            require_absent(self.store, self.x, proposal, journal=journal, symbol_scoped=symbol_scoped, opened=opened)

    def _review_protection(self, session, proposal, detail, listing=None):
        from agentrader.bot.history import account_trades, verify_order_trades
        from agentrader.bot.single_recovery import bind_protection

        def read_listing():
            return self.x.get('/fapi/v1/openAlgoOrders', {'symbol': session['symbol']})

        child_observation = {}
        def child_check(parent):
            if 'child' not in child_observation:
                child_observation['child'] = conditional_child(self, parent, terminal=parent['algoStatus'] in ALGO_TERMINAL)
            return child_observation['child']

        def terminal_check(parent):
            symbol = session['symbol']
            stamp = parent['updateTime']
            trigger = parent.get('triggerTime')
            if not (type(trigger) is int and session['started_ms'] <= trigger <= stamp
                    and number(parent.get('quantity')) == number(parent.get('actualQty')) > 0):
                raise ValueError('Terminal gerçekleşme miktarı veya zaman aralığı uyuşmuyor.')
            history = self.x.get('/fapi/v1/allAlgoOrders', dict(symbol=symbol, startTime=session['started_ms'],
                                                               endTime=stamp, limit=100))
            rows = [r for r in history if str(r.get('algoId')) == str(parent['algoId'])]
            if len(rows) != 1:
                raise ValueError('Terminal geçmişte özgün koruma bulunamadı.')
            order = bind_protection(rows[0], proposal['params'], parent)
            fields = ('algoId','clientAlgoId','symbol','side','positionSide','type','algoStatus','closePosition',
                      'triggerTime','updateTime','actualOrderId','quantity','actualPrice','actualQty','triggerPrice')
            if any(parent[k] != order[k] for k in fields):
                raise ValueError('Terminal geçmiş ve ayrıntı uyuşmuyor.')
            child = child_check(parent)
            if (child['status'] != 'FILLED' or number(child['avgPrice']) != number(parent['actualPrice'])
                    or not trigger <= child['updateTime'] <= stamp):
                raise ValueError('Terminal alt emir fiyatı veya zamanı uyuşmuyor.')
            trades = [t for t in account_trades(self.x, symbol, trigger, stamp)
                      if str(t['orderId']) == str(child['orderId'])]
            verify_order_trades([child], trades)
            return dict(algo_id=parent['algoId'], order_id=child['orderId'], stamp=stamp,
                        fills=[t['id'] for t in trades], history_digest=digest(rows[0]))

        verify_child = None if proposal['params']['type'] == 'TRAILING_STOP_MARKET' else child_check
        return self._protection_journal(session).observe(
            proposal, detail, read_listing if listing is None else listing, child_check=verify_child,
            terminal_check=terminal_check if verify_child else None)

    def _protection_detail(self, session, cid, *, allow_broker_id, details=None, initial=False):
        path = '/fapi/v1/algoOrder'

        def missing(exc):
            return exc.code == -2013 and exc.http_status == 400 and exc.delivery_status == 'READ_FAILED'

        try:
            detail = details[cid]() if details and cid in details else self.x.get(path, {'clientAlgoId': cid})
        except ExchangeError as exc:
            if not allow_broker_id or not missing(exc):
                raise
            order = self._protection_journal(session).order(cid)
            # A partial LIMIT may withdraw its remainder before the first stop read.
            if (order.get('delivery') != 'ACKNOWLEDGED' or not order.get('algo_id')
                    or order.get('unresolved') or order.get('verified') != ('NEW' if order.get('ever_active') else None)):
                raise
            # Journal and open-list checks still apply to the alternate detail.
            try:
                detail = self.x.get(path, {'algoId': order['algo_id']})
            except ExchangeError as alternate:
                # Only a newly acknowledged order can wait for the worker's next
                # observation. Monitoring an existing intent never defers here.
                if (initial and missing(alternate) and not order['ever_active']
                        and order['params']['type'] in ('STOP_MARKET', 'TAKE_PROFIT_MARKET')
                        and order['last'].get('algoStatus') == 'NEW'):
                    return None
                raise
        if not isinstance(detail, dict):
            raise ValueError('Koruma emri ayrıntısı geçersiz.')
        return detail

    def _refresh_managed_protections(self, session, prior, opened=None):
        from functools import cache

        proposals = list(declared_protections(session))
        from agentrader.bot.native_trailing import session_proposals
        proposals.extend(session_proposals(self.store, session, self.account_ref, self.service.owner))

        @cache
        def listing():
            return (opened if opened is not None else
                    self.x.get('/fapi/v1/openAlgoOrders', {'symbol': session['symbol']}))

        for proposal in proposals:
            cid = proposal['params']['clientAlgoId']
            if cid not in prior:
                continue
            active = (proposal['params']['type'] != 'TRAILING_STOP_MARKET'
                      and prior[cid].get('algoStatus') in ALGO_ACTIVE)
            try:
                raw = self._protection_detail(session, cid, allow_broker_id=active)
            except ExchangeError as exc:
                if exc.code != -2013:
                    raise
                raw = None
            checked = self._review_protection(session, proposal, raw, listing)
            if checked is None or checked.get('algoStatus') != prior[cid].get('algoStatus'):
                raise SingleActionDenied('SINGLE koruma kanıtı son denetimde değişti.')

    def _post(self, session, proposal, *, entry=False, deadline=None, recovery_amount=None, absent=(), exit_check=None,
              protection_evidence=None, normal_evidence=None, defer_budget=False, market_guard=None,
              sl_recovery_check=None, owned_amount=None, initial_protection=False, reduction_limit=None,
              draft_exit=False):
        from agentrader.shared.mutation_deadline import MutationDeadlineExpired, send_mutation
        from agentrader.shared.transport import PreDispatchBudgetExpired, RequestBudgetExpired

        params, path = proposal['params'], proposal['path']
        cid = params.get('newClientOrderId', params.get('clientAlgoId'))
        journal = (self._protection_journal(session) if not entry and session.get('engine') == 'v2'
                   and path == '/fapi/v1/algoOrder' else None)

        def record(state, response=None):
            if journal is not None:
                journal.record_delivery(proposal, state, response)
            else:
                self.store.update(cid, state, response)

        row = self._scope(session, entry=entry)
        if entry:
            deadline = self.service.entry_deadline(row)
            guard_chart_entry(self.service, self.x, self.limits, session['plan'])
            if guardian_required(self.store.path, session['plan']):
                require_guardian(self.store.path,self.service.owner,self.x,self.limits)
        existing = self.store.intent(cid)
        if draft_exit and existing:
            raise ValueError('Yeni çıkış kimliği daha önce kullanılmış.')
        if existing:
            if existing['path'] != path or json.loads(existing['params']) != params:
                raise ValueError('V2 emir kimliği farklı parametreyle kullanılamaz.')
            if existing['state'] == 'REJECTED':
                raise ValueError('Reddedilen V2 emri aynı kimlikle tekrar gönderilmez.')
            query = {'clientAlgoId': cid} if path.endswith('algoOrder') else {
                'symbol': session['symbol'], 'origClientOrderId': cid}
            result = self.x.get(path, query)
            if not entry and session.get('engine') == 'v2' and path == '/fapi/v1/algoOrder':
                result = raw_order(self._review_protection(session, proposal, result))
        else:
            # Read-only deferrals leave the prepared protection usable until reservation.
            open_entry = (normal_evidence or {}).get(session.get('entry_id'))
            entry_can_fill = open_entry is not None and open_entry['status'] not in NORMAL_TERMINAL
            reserve_after_checks = (
                draft_exit or initial_protection and (params['type'] == 'TAKE_PROFIT_MARKET' or entry_can_fill)
                or normal_evidence is not None and recovery_amount is None
                and params['type'] == 'STOP_MARKET' and 'quantity' in params)
            if not reserve_after_checks and not self.store.reserve(cid, path, params):
                raise ValueError('V2 emir kimliği başka yürütücüde ayrılmış.')
            reserved = not reserve_after_checks
            delivery_started = False
            decision = None
            try:
                if entry:
                    current = self._scope(session, entry=True)
                    snapshot = self._snapshot(session['symbol'], session['id'])
                    from agentrader.shared.error_records import current_attempt

                    attempt = current_attempt()
                    mark = snapshot.get('mark')
                    observation = {'price': mark.get('markPrice') if isinstance(mark, dict) else None} if attempt is not None else None
                    try:
                        prepared = prepare_single(current['plan'], snapshot, self.limits, observation=observation)
                    finally:
                        if attempt is not None:
                            attempt.input(observation, 'second_preflight')
                    if (prepared['state'] != 'READY'
                            or number(params['quantity']) > number(prepared['quantity'])):
                        raise EntryPriceDeferred('Gönderim öncesi koşul veya bütçe değişti.')
                    self._scope(session, entry=True)
                    self.book.evaluate(snapshot,self.limits,exchange=self.x)
                    if guard_chart_entry(self.service, self.x, self.limits, current['plan']):
                        # The loopback evidence read must not age out the account
                        # snapshot or the authorization before the first delivery.
                        self._scope(session, entry=True)
                        prepare_single(current['plan'], snapshot, self.limits)
                        require_guardian(self.store.path,self.service.owner,self.x,self.limits)
                send_args = (self.x, [proposal], session['plan']['position_mode'], self.limits.max_age_seconds)
                if initial_protection:
                    retired = [row['proposal'] for row in session.get('restore_retired_protections', ())]
                    prior_algos = [prior for prior in (*absent, *retired) if prior['path'] == path
                                   and definitely_unsent(intent_for(self.store, prior))]
                    check_details = [prior for prior in absent if prior['path'] == path and prior not in prior_algos]
                    absent = [prior for prior in absent if prior['path'] != path]
                    journal = self._protection_journal(session)

                    def check_open_algos(opened):
                        journal.inspect_listing(prior_algos, opened)
                        for prior in check_details:
                            self._require_absent(session, prior, symbol_scoped=True, opened=opened)
                        if protection_evidence:
                            self._refresh_managed_protections(session, protection_evidence, opened)

                    market_mark = validate_before_send(
                        *send_args, normal_evidence=normal_evidence,
                        market_guard=lambda mark: self._strategy_mark(session, mark),
                        check_open_algos=check_open_algos)
                elif market_guard is not None:
                    market_mark = validate_before_send(*send_args, market_guard=market_guard)
                else:
                    market_mark = validate_before_send(*send_args, prior_metadata=snapshot.get('symbol_info') if entry else None)
                self._scope(session,entry=entry)
                if entry:
                    self.book.mark_submitted(session['id'])
                if normal_evidence is not None and not initial_protection:
                    refresh_normal_views(self.x, normal_evidence,
                                         symbol=session['symbol'] if reduction_limit is not None else None)
                    if session.get('engine') == 'v2':
                        self._refresh_managed_protections(session, protection_evidence)
                    else:
                        refresh_protection_views(self.x, protection_evidence)
                if recovery_amount is not None:
                    for attempt in session.get('stop_transitions', []):
                        if attempt['state'] == 'NOT_SENT' or self._stop_repair_not_sent(attempt):
                            self._require_absent(session, attempt['proposal'])
                    for prior in absent:
                        self._require_absent(session, prior, symbol_scoped=initial_protection)
                    self._check_recovery_position(session, recovery_amount)
                if exit_check is not None:
                    entry_order, stop = exit_check
                    mark = self.x.get('/fapi/v1/premiumIndex', {'symbol': session['symbol']})
                    fresh(mark, session['symbol'], int(time.time()*1000)+getattr(self.x, 'offset_ms', 0),
                          self.limits.max_age_seconds)
                    if not self._exit_crossed(session, entry_order, stop, number(mark['markPrice'])):
                        if draft_exit:
                            raise MarketDataDeferred()
                        raise ValueError('SINGLE azaltıcı çıkış koşulu gönderim öncesinde değişti.')
                if (session.get('engine') == 'v2' and not entry and recovery_amount is None
                        and owned_amount is not None):
                    self._check_recovery_position(session, owned_amount)
                if sl_recovery_check is not None:
                    market_mark = sl_recovery_check()
                if reserve_after_checks:
                    from agentrader.shared.transport import remaining_budget
                    if remaining_budget(1) <= 0:
                        raise PreDispatchBudgetExpired('POST')
                    if draft_exit:
                        # A stale calculation is not an order. Persist only the
                        # validated proposal, still before reserve and dispatch.
                        session['exits'].append(proposal)
                        self._save(session)
                    reserved = self.store.reserve(cid, path, params)
                    if not reserved:
                        raise ValueError('V2 emir kimliği başka yürütücüde ayrılmış.')
                if entry:
                    plan = session['plan']
                    if plan.get('analysis_ref', '').startswith('shadow-event:'):
                        require_guardian(self.store.path, self.service.owner, self.x, self.limits)
                    else:
                        deadline = self._guardian_deadline(plan, deadline)
                elif session.get('engine') == 'v2':
                    reason = submission_reason(self.store, session, proposal, k3=sl_recovery_check is not None)
                    amount = recovery_amount if recovery_amount is not None else owned_amount
                    if reduction_limit is not None:
                        amount = min(abs(amount), reduction_limit)
                    decision = SingleAction(self.store, session, 'POST', path, params, reason,
                                            amount, self.limits, deadline=deadline, mark=market_mark)
                delivery_started=True
                if decision is not None:
                    result = decision.send(self.x, 'POST', path, params)
                else:
                    result = (send_mutation(self.x, 'POST', path, params, deadline, market_mark=market_mark)
                              if deadline is not None or market_mark is not None else self.x.request('POST', path, params))
            except ValueError as exc:
                if not reserved:
                    raise
                if entry and not delivery_started and isinstance(exc, (EntryPriceDeferred, PreflightRejection)):
                    record('REJECTED', {'delivery_status': 'NOT_SENT', 'reason': exc.reason})
                    raise
                not_sent = (isinstance(exc, SingleActionDenied) or ((normal_evidence is not None or market_guard is not None) and not delivery_started) or
                            recovery_amount is not None and isinstance(exc, ExchangeError)
                            and exc.delivery_status == 'NOT_SENT')
                state = ('UNKNOWN' if (decision is not None or recovery_amount is not None)
                         and delivery_started and not not_sent else 'REJECTED')
                evidence = {'delivery_status': 'NOT_SENT'} if not_sent else None
                if market_guard is not None and not delivery_started and isinstance(exc, EntryPriceDeferred):
                    evidence['reason'] = exc.reason
                record(state, evidence)
                raise
            except ExchangeError as exc:
                from agentrader.shared.error_records import capture_exception
                capture_exception(exc, 'ORDER_EXECUTION_FAILED')
                if decision is not None and decision.started and exc.delivery_status == 'NOT_SENT':
                    record('UNKNOWN', {'delivery_status': 'UNKNOWN', 'code': exc.code})
                    self.store.halt('SINGLE yazım kanıtı ile gönderilmeme sonucu çelişiyor.')
                    raise ExchangeError('SINGLE teslimatı uzlaştırılmalı.', delivery_status='UNKNOWN') from exc
                temporary_read = not delivery_started and exc.delivery_status == 'READ_FAILED' and exc.retryable
                if not reserved:
                    if defer_budget and (temporary_read or isinstance(exc, (LocalRateLimit, RequestBudgetExpired))):
                        raise ProtectionBudgetDeferred(exc) from exc
                    raise
                rejected = not delivery_started or exc.delivery_status in ('NOT_SENT', 'REJECTED')
                evidence = {'code': exc.code, 'delivery_status': exc.delivery_status if delivery_started else 'NOT_SENT'}
                if not entry and session.get('engine') == 'v2' and proposal['params']['type'] == 'STOP_MARKET' and proposal in session.get('protections', ()):
                    broker_evidence = evidence | {'http_status': exc.http_status}
                    if confirmed_sl_rejection(proposal, broker_evidence) is not None:
                        evidence = broker_evidence | {'broker_rejected_sync': True}
                if isinstance(exc, (MutationDeadlineExpired, MarketDataDeferred)):
                    record('REJECTED', evidence | {'reason': exc.reason})
                    raise
                if entry and isinstance(exc, (RequestBudgetExpired, LocalRateLimit)) and rejected:
                    reason = LocalRateLimit.reason if isinstance(exc, LocalRateLimit) else 'REQUEST_BUDGET_PRE_DISPATCH'
                    record('REJECTED', evidence | {'reason': reason})
                    raise
                if entry and not delivery_started and exc.delivery_status == 'READ_FAILED':
                    record('REJECTED', evidence | {'reason': 'ENTRY_PREFLIGHT_READ_FAILED'})
                    raise
                if (session.get('engine') == 'grid-v2' and not delivery_started
                        and cid == session['entry_id'] and exc.delivery_status == 'READ_FAILED'):
                    record('REJECTED', evidence | {'reason': 'ENTRY_PREFLIGHT_READ_FAILED'})
                    raise
                temporary_connect = delivery_started and exc.delivery_status == 'NOT_SENT' and exc.retryable
                if defer_budget and not entry and (temporary_read or temporary_connect or isinstance(exc, (LocalRateLimit, PreDispatchBudgetExpired))
                        or not delivery_started and isinstance(exc, RequestBudgetExpired)):
                    if isinstance(exc, LocalRateLimit):
                        reason = LocalRateLimit.reason
                    elif temporary_connect:
                        reason = 'PROTECTION_CONNECTION_NOT_SENT'
                    elif isinstance(exc, RequestBudgetExpired):
                        reason = 'REQUEST_BUDGET_PRE_DISPATCH'
                    else:
                        reason = 'PROTECTION_PREFLIGHT_READ_FAILED'
                    record('REJECTED', evidence | {'reason': reason})
                    raise ProtectionBudgetDeferred(exc) from exc
                record('REJECTED' if rejected else 'UNKNOWN', evidence)
                if not (recovery_amount is not None and temporary_read):
                    self.store.halt('V2 emir yanıtı doğrulanmalı; otomatik tekrar yok.')
                raise
        state = result.get('status', result.get('algoStatus', 'UNKNOWN'))
        if existing or journal is None:
            self.store.update(cid, state, result)
        else:
            record(state, result)
        return result

    def _cancel(self, path, params, *, deadline=None, _on_state=None, session=None, reason="safe-cancel", command_id=None, entry_reason=None):
        from agentrader.shared.mutation_deadline import MutationDeadlineExpired, send_mutation
        from agentrader.bot.uncertainty import pending_entry_cancel
        # HALT uses orderId, whereas management and operator commands use
        # origClientOrderId. They must share the same no-replay boundary.
        if session and path == '/fapi/v1/order' and pending_entry_cancel(
                self.store, session, self.account_ref, target=params):
            return
        body = json.dumps([path, params], sort_keys=True)
        cid = digest(body)
        with self.store.db:
            binding=self.store.db.execute('SELECT value FROM control WHERE name=?',('cancel_account:'+cid,)).fetchone()
            if binding and binding['value']!=self.account_ref:
                raise ValueError('İptal günlüğü farklı API anahtarına bağlı.')
            old = self.store.db.execute('SELECT * FROM v2_cancellations WHERE command_id=?', (cid,)).fetchone()
            if old and old['state'] != 'NOT_SENT':
                return  # The caller always queries terminal state after cancellation.
            if old:
                self.store.db.execute("UPDATE v2_cancellations SET state='SUBMITTING' WHERE command_id=?", (cid,))
            else:
                self.store.db.execute('INSERT INTO v2_cancellations VALUES (?,?,?)', (cid, body, 'SUBMITTING'))
            self.store.db.execute('INSERT OR IGNORE INTO control VALUES (?,?)',
                                  ('cancel_account:'+cid,self.account_ref))
            if entry_reason and session and params.get('origClientOrderId') == session['entry_id']:
                self.store.db.execute('INSERT OR REPLACE INTO control VALUES (?,?)',
                                      ('entry_cancel_reason:'+session['entry_id'], entry_reason))
            if _on_state is not None:
                _on_state(self.store.db, cid, 'SUBMITTING')
        try:
            if session is not None:
                decision = SingleAction(self.store, session, 'DELETE', path, params, reason,
                                        None, self.limits, deadline=deadline, command_id=command_id)
                decision.send(self.x, 'DELETE', path, params)
            elif deadline is None:
                self.x.request('DELETE', path, params)
            else:
                send_mutation(self.x, 'DELETE', path, params, deadline)
        except ExchangeError as exc:
            from agentrader.shared.transport import PreDispatchBudgetExpired
            state = 'NOT_SENT' if isinstance(exc, (MutationDeadlineExpired, SingleActionDenied)) else 'UNKNOWN'
            entry_cancel = (session is not None and session.get('engine') == 'v2'
                            and params.get('origClientOrderId') == session['entry_id'])
            if exc.delivery_status == 'NOT_SENT' and (entry_cancel or isinstance(exc,(PreDispatchBudgetExpired,LocalRateLimit))):
                state = 'NOT_SENT'
            if _on_state is not None and exc.delivery_status in ('NOT_SENT', 'REJECTED'):
                state = exc.delivery_status
            with self.store.db:
                self.store.db.execute('UPDATE v2_cancellations SET state=? WHERE command_id=?', (state, cid))
                if _on_state is not None:
                    _on_state(self.store.db, cid, state)
            raise
        with self.store.db:
            self.store.db.execute("UPDATE v2_cancellations SET state='ACKNOWLEDGED' WHERE command_id=?", (cid,))
            if _on_state is not None:
                _on_state(self.store.db, cid, 'ACKNOWLEDGED')

    def _check_recovery_position(self, session, amount):
        ps = session['prepared']['entry']['params']['positionSide']
        positions = self.x.get('/fapi/v3/positionRisk')
        matching = [number(p['positionAmt']) for p in positions
                    if p['symbol'] == session['symbol'] and p['positionSide'] == ps]
        if matching != [amount] or not amount or any(
                p['symbol'] == session['symbol'] and p['positionSide'] != ps and number(p['positionAmt'])
                for p in positions):
            raise ObservationChanged('SINGLE kurtarma pozisyon miktarı veya tarafı gönderim öncesinde değişti.')

    def _exit_crossed(self, session, entry, stop, price):
        plan = session['plan']
        sign = 1 if plan['direction'] == 'LONG' else -1
        if (stop is not None and sign*(price-number(stop)) <= 0 or
                plan['targets'] and sign*(price-number(plan['targets'][-1]['price'])) >= 0):
            return True
        return ('priceMatch' in session['prepared']['entry']['params']
                and (not price_in_scope(plan, entry['price']) or not price_in_scope(plan, entry.get('avgPrice', 0))))

    def _sl_watch(self, session, *, delivery=None, amount=None, crossed=None):
        # A write attempt may already have committed a newer proposal this turn.
        self._protection_journal(session).classify(None)
        current = self.store.active_session(session['id'])
        if current is not None and current['status'] != 'CRITICAL_UNPROTECTED':
            current['status'] = 'CRITICAL_UNPROTECTED'
            self._save(current)
        session['status'] = 'CRITICAL_UNPROTECTED'
        return dict(state='CRITICAL_UNPROTECTED', session_id=session['id'], executed=False,
                    reconciliation_pending=True, operator_required=True, automatic_resend=False,
                    sl_delivery=delivery, quantity=None if amount is None else str(abs(amount)),
                    stop_crossed=crossed)

    def _watching_sl_delivery(self, session):
        if not session or session.get('engine') != 'v2':
            return False
        if session['status'] == 'CRITICAL_UNPROTECTED' or any(p.get('sl_recovery') for p in session.get('exits', ())):
            return True
        if session['plan']['stop'] is None:
            return False
        proposal = session['protections'][0]
        intent = intent_for(self.store, proposal, observe_conflict=True)
        return (session.get('sl_repair') is not None and intent is None
                or intent is not None and (intent['state'] in ('UNKNOWN', 'SUBMITTING')
                    or intent['state'] == 'REJECTED' and not definitely_unsent(intent)))

    def manage(self, sid, execute=False):
        from agentrader.shared.execution_owner import ExecutionAuthorityDenied
        from agentrader.shared.restore_fence import RestoreReviewRequired, review_required

        before=getattr(self.x,'mutation_sequence',None)
        session = self.store.active_session(sid)
        watching_sl = False
        try:
            watching_sl = self._watching_sl_delivery(session)
            with mutation_lock(self.store.path):
                result = self._manage(sid, execute)
                if session and session.get('engine') == 'v2':
                    result['protection_revision'] = self._protection_journal(session).read()[0]
                return result
        except (ExecutionAuthorityDenied, RestoreReviewRequired):
            raise
        except (ValueError, ExchangeError) as exc:
            # A proven GET-only transient failure is retried through the
            # worker's read-only barrier, without poisoning other sessions.
            from agentrader.bot.uncertainty import uncertain_financial
            from agentrader.shared.transport import RequestBudgetExpired
            from agentrader.shared.error_records import capture_exception
            capture_exception(exc.__cause__ if isinstance(exc, ProtectionBudgetDeferred) and exc.__cause__ else exc,
                              'MONITOR_FAILED')
            after = getattr(self.x, 'mutation_sequence', None)
            # A locally blocked read cannot resolve a pending command or justify
            # pausing its peers. Leave the existing uncertainty barrier intact.
            blocked_read = (isinstance(exc, LocalRateLimit) and exc.delivery_status=='NOT_SENT'
                            or isinstance(exc, RequestBudgetExpired) and exc.delivery_status=='READ_FAILED')
            if (blocked_read and before is not None and before==after
                    or isinstance(exc, (MarketDataDeferred, LocalRateLimit)) and not uncertain_financial(self.store)):
                return {'state': exc.reason if isinstance(exc, MarketDataDeferred) else 'MONITOR_BUDGET_DEFERRED',
                        'session_id': sid, 'executed': False, 'automatic_resend': False}
            if isinstance(exc, ProtectionBudgetDeferred):
                if execute and before is not None and after in (before, before + 1) and not uncertain_financial(self.store):
                    raise
                # A second mutation in this turn or an unresolved delivery must
                # keep the existing review barrier.
                if not self.store.halt_reason():
                    self.store.halt('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.')
                raise exc.__cause__ from None
            read_only=(not execute or before is not None and before==after)
            safe_read=(isinstance(exc,ExchangeError) and exc.delivery_status=='READ_FAILED' and exc.retryable
                       and read_only and not uncertain_financial(self.store))
            if (session and session.get('engine') == 'v2' and isinstance(exc, ExchangeError)
                    and exc.delivery_status == 'READ_FAILED'):
                self._protection_journal(session).classify(None)
            if not safe_read and not self.store.halt_reason():
                self.store.halt('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.')
            permanent_read = (isinstance(exc, ExchangeError) and exc.delivery_status == 'READ_FAILED'
                              and (not exc.retryable or before is not None and before != after))
            core_failure = (isinstance(exc, ProtectionEvidenceError) and session
                            and session.get('engine') == 'v2'
                            and session['plan']['stop'] is not None
                            and session['protections'][0]['params']['clientAlgoId'] == exc.client_id
                            and not any(view['state'] in ('TRIGGERING', 'TRIGGERED')
                                        for view in exc.observations))
            if core_failure and not watching_sl and self.store.active_session(sid).get('stop_transitions'):
                raise
            if (watching_sl or core_failure) and not permanent_read and not review_required(self.store.path, self.store.db):
                self._scope(session)
                return self._sl_watch(session)
            raise

    def _stop_repair_not_sent(self, transition):
        if not transition.get('restore_nonce') or transition['state'] not in ('PREPARED', 'NOT_SENT'):
            return False
        return definitely_unsent(intent_for(self.store, transition['proposal'], observe_conflict=True))
