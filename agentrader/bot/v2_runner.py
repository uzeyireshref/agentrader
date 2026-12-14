"""Authorized, restartable v2 SINGLE market entry and exchange-held protection.

Supports bounded SINGLE market/limit entries, staged targets and break-even stops.
Every POST identity is reserved before delivery. Lost responses are queried only.
Caller holds execution_lock. Nothing in this module enables live trading.
"""
from agentrader.bot.history import (PendingTradeHistory, TERMINAL_ORDER_STATES, checked_trades_after_protections, conditional_child, native_child_identity_pending,
                                   record_closed_trade_proof, save_trade_checkpoints)
import hashlib
import json
import time
from contextlib import contextmanager, nullcontext

from agentrader.shared.exchange import ExchangeError, sync_for_reads
from agentrader.shared.errors import LocalRateLimit, MarketDataDeferred
from agentrader.bot.cancellation_schema import V2_CANCELLATIONS_DDL
from agentrader.bot.strategy_market import EntryPriceDeferred, StrategyMark, record_mark
from agentrader.bot.order_journal import OrderJournal
from agentrader.bot.order_revisions import effective_params
from agentrader.bot.order_rules import validate_order
from agentrader.bot.order_send_guard import validate_before_send
from agentrader.bot.plans import digest, timestamp, transaction
from agentrader.bot.risk import number
from agentrader.bot.portfolio import Exposure
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.bot.reservations import ReservationBook
from agentrader.bot.management import split_targets
from agentrader.bot.single_exposure import SingleExposure
from agentrader.bot.lot_rules import market_close_quantity, order_lots, round_price
from agentrader.bot.v2_preflight import account_inventory, collect_flat_snapshot, prepare_single, fresh, read_many, single_details
from agentrader.integration.chart_execution import guard_chart_entry
from agentrader.bot.recovery_guardian import GuardianDeadline, guardian_required, require_guardian
from agentrader.bot.entry_options import apply_options,price_in_scope
from agentrader.bot.single_recovery import (OrderEvidence, ProtectionBudgetDeferred, ProtectionEvidenceError,
                                            broker_id, confirmed_sl_rejection,
                                            ObservationChanged, definitely_unsent, intent_for, raw_order,
                                            refresh_normal_views, refresh_protection_views, require_absent,
                                            require_absent_after_sync_reject, verify_normal_views,
                                            verify_protection_views)

NORMAL_TERMINAL = TERMINAL_ORDER_STATES
ALGO_ACTIVE = {'NEW'}
ALGO_TERMINAL = {'CANCELED', 'FINISHED', 'REJECTED', 'EXPIRED'}


from agentrader.bot.single_action import SingleAction, SingleActionDenied, submission_reason
from agentrader.bot.single_evidence import SingleProtectionEvidence, declared_protections, settled_protection
from agentrader.shared.locking import mutation_lock
from agentrader.shared.restore_fence import review_required


class ExitObservationPending(ValueError):
    """A persisted exit has no usable broker detail yet. Never resend it."""


class V2Runner:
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

    def _snapshot(self,symbol,exclude_session=None):
        from agentrader.bot.account_ownership import AccountOwnership
        options = {'decision_only': True} if self.decision_only else {}
        if any(s['id'] != exclude_session for s in self.store.sessions()):
            options.update(ownership=AccountOwnership(self,exclude_session),
                           portfolio_brackets=self.decision_only and exclude_session is not None)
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

    def _scope(self, session, entry=False):
        row = self.service.show(session['plan_ref']['plan_id'], session['plan_ref']['version'])
        if (row['digest'] != session['plan_ref']['digest'] or row['session_id'] != session['id']
                or row['action_id'] != session['entry_id'] or session['account_ref'] != self.account_ref
                or row['state'] not in ('EXECUTING', 'MANAGING', 'NEEDS_REVIEW')):
            raise ValueError('V2 oturum/plan/hesap sahipliği uyuşmuyor.')
        if digest(session['plan']) != row['digest'] or session['prepared']['plan_digest'] != row['digest']:
            raise ValueError('V2 oturum içeriği onaylanan planla uyuşmuyor.')
        if session['prepared'].get('exposures'):
            self.book.assert_binding(session['id'],self.service.owner,row['digest'],session['prepared']['exposures'])
        elif self.store.db.execute('SELECT 1 FROM risk_reservations WHERE reservation_id=?',(session['id'],)).fetchone():
            raise ValueError('Risk rezervli SINGLE oturumun maruziyet kaydı eksik.')
        plan = row['plan']
        side = 'BUY' if plan['direction'] == 'LONG' else 'SELL'
        ps = 'BOTH' if plan['position_mode'] == 'one-way' else plan['direction']
        params = session['prepared']['entry']['params']
        expected = {'symbol': plan['symbol'], 'side': side, 'positionSide': ps,
                    'type': 'LIMIT' if plan['entry']['condition'] == 'LIMIT' else 'MARKET',
                    'quantity': session['prepared']['quantity'],
                    'newClientOrderId': session['entry_id']}
        if expected['type'] == 'LIMIT':
            expected.update(price=str(number(plan['entry']['trigger_price'])), timeInForce='GTC')
        expected=apply_options(expected,plan['entry'])
        if params != expected or number(params['quantity']) <= 0:
            raise ValueError('V2 kayıtlı giriş kapsamı uyuşmuyor.')
        from agentrader.bot.plan_v2 import single_protection_levels
        levels = list(single_protection_levels(plan))
        if len(session['protections']) != len(levels):
            raise ValueError('V2 koruma paketi eksik.')
        restore_ids = session.get('restore_protection_ids', {})
        if (not isinstance(restore_ids, dict) or not set(restore_ids) <= {'0', '1'}
                or any(not isinstance(nonce, str) or len(nonce) != 32
                       or any(c not in '0123456789abcdef' for c in nonce) for nonce in restore_ids.values())):
            raise ValueError('RESTORE_PROTECTION_ID_INVALID')
        if set(restore_ids) - {str(index) for index in range(len(levels))}:
            raise ValueError('RESTORE_PROTECTION_ID_INVALID')
        for index, (kind, trigger) in enumerate(levels):
            nonce = restore_ids.get(str(index))
            role = ['restore-protection', index, nonce] if nonce else 'protection-'+str(index)
            expected = {'symbol': plan['symbol'], 'side': 'SELL' if side == 'BUY' else 'BUY',
                        'positionSide': ps, 'type': kind, 'closePosition': 'true',
                        'triggerPrice': str(number(trigger)), 'workingType': 'MARK_PRICE',
                        'algoType': 'CONDITIONAL', 'clientAlgoId': self._id(session, role)}
            proposal = session['protections'][index]
            if kind == 'STOP_MARKET' and (repair := session.get('sl_repair')) is not None:
                original_cid = self._id(session, 'protection-0')
                original = dict(proposal, params=dict(expected, clientAlgoId=original_cid))
                if repair != original:
                    raise ValueError('SINGLE stop onarım kaydı uyuşmuyor.')
                if nonce is None:
                    expected['clientAlgoId'] = self._id(session, ['sl-repair', original_cid])
            if proposal['path'] != '/fapi/v1/algoOrder' or proposal['params'] != expected:
                raise ValueError('V2 kayıtlı koruma onaylanan seviyelerle uyuşmuyor.')
        retired_ids = set()
        for retired in session.get('restore_retired_protections', []):
            index, nonce, proposal = retired['index'], retired['nonce'], retired['proposal']
            if type(index) is not int or not 0 <= index < len(levels):
                raise ValueError('RESTORE_PROTECTION_HISTORY_INVALID')
            current = session['protections'][index]
            role = ['restore-protection', index, nonce] if nonce else 'protection-'+str(index)
            if current['params']['type'] == 'STOP_MARKET' and nonce is None and session.get('sl_repair') is not None:
                role = ['sl-repair', self._id(session, 'protection-0')]
            cid = self._id(session, role)
            if (proposal != dict(current, params=dict(current['params'], clientAlgoId=cid)) or
                    cid in retired_ids or cid == current['params']['clientAlgoId']):
                raise ValueError('RESTORE_PROTECTION_HISTORY_INVALID')
            retired_ids.add(cid)
        transitions=session.get('stop_transitions',[])
        if plan['stop'] is None and (transitions or session.get('sl_repair')):
            raise ValueError('SINGLE stop kaydı planla uyuşmuyor.')
        if transitions:
            previous = session['protections'][0]['params']['clientAlgoId']
            previous_trigger = number(plan['stop'])
            previous_quantity = number(session['prepared']['quantity'])
        for index,transition in enumerate(transitions):
            reason=transition.get('reason','break-even')
            if (reason not in ('break-even','trailing') or
                    (reason=='trailing' and plan['management'].get('trailing') is None) or
                    (reason=='break-even' and plan['management']['break_even_after_target'] is None)):
                raise ValueError('Stop geçişi onaylanan yönetim politikasıyla uyuşmuyor.')
            p=transition['proposal']['params'];q=number(p.get('quantity',0));trigger=number(p.get('triggerPrice',0))
            nonce = transition.get('restore_nonce')
            role = [reason, index]
            if nonce is not None:
                if (not isinstance(nonce, str) or len(nonce) != 32 or
                        any(c not in '0123456789abcdef' for c in nonce)):
                    raise ValueError('RESTORE_PROTECTION_HISTORY_INVALID')
                role += [nonce]
            expected={'symbol':plan['symbol'],'side':'SELL' if side=='BUY' else 'BUY','positionSide':ps,
                      'type':'STOP_MARKET','quantity':str(q),'triggerPrice':str(trigger),'workingType':'MARK_PRICE',
                      'algoType':'CONDITIONAL','clientAlgoId':self._id(session,role)}
            if ps=='BOTH':expected['reduceOnly']='true'
            sign=1 if plan['direction']=='LONG' else -1
            prior = transitions[index-1] if index else {}
            retry_of = prior['proposal']['params']['clientAlgoId'] if prior.get('state') == 'NOT_SENT' else None
            if (transition['proposal']['path']!='/fapi/v1/algoOrder' or p!=expected or
                    not 0<q<=previous_quantity or trigger<=0 or sign*(trigger-previous_trigger)<0 or
                    transition.get('previous')!=previous or
                    transition.get('state') not in ('PREPARED','VERIFIED','APPLIED','PROTECTION_LOST','NOT_SENT') or
                    (index<len(transitions)-1 and transition['state'] not in ('APPLIED','PROTECTION_LOST','NOT_SENT')) or
                    transition.get('retry_of') != retry_of or
                    (retry_of is not None and (nonce is None or reason != prior['reason'] or trigger != previous_trigger)) or
                    (transition['state']=='NOT_SENT' and
                     (index==len(transitions)-1 or not self._stop_repair_not_sent(transition))) or
                    ('previous_retained' in transition and
                     (transition['previous_retained'] is not True or transition['state']!='PROTECTION_LOST'))):
                raise ValueError('Stop geçiş zincirinin yön/miktar/fiyat/sahiplik kapsamı uyuşmuyor.')
            if transition['state'] != 'NOT_SENT' and not transition.get('previous_retained'):
                previous = p['clientAlgoId']
            previous_trigger,previous_quantity=trigger,q
        if entry:
            if (row['state'] != 'EXECUTING'
                    or time.time() >= min(row['approval_until'], timestamp(row['plan']['expires_at']))):
                raise ValueError('V2 giriş yetkisi sona erdi veya kullanıldı.')
            if self.store.halt_reason() or self.store.unresolved_account_command():
                raise ValueError('Yeni girişler durdurulmuş veya hesap ayarı belirsiz.')
            if self.store.db.execute('SELECT 1 FROM control WHERE name=?',
                                     ('entry_revoked:'+session['entry_id'],)).fetchone():
                raise ValueError('V2 giriş yetkisi iptal edildi.')
        return row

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
            try:
                raw = self.x.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
            except ExchangeError as exc:
                if exc.code != -2013:
                    raise
                raw = None
            checked = self._review_protection(session, proposal, raw, listing)
            if checked is None or checked.get('algoStatus') != prior[cid].get('algoStatus'):
                raise SingleActionDenied('SINGLE koruma kanıtı son denetimde değişti.')

    def _close_protection_listing(self, session, algos):
        from agentrader.bot.close_status import read_open_protections
        from agentrader.bot.native_trailing import session_proposals

        listed = read_open_protections(self.x, algos, symbol=session['symbol'])
        if listed is None:
            return None
        journal = self._protection_journal(session)
        proposals = list(declared_protections(session))
        proposals.extend(session_proposals(self.store, session, self.account_ref, self.service.owner))
        journal.inspect_listing((p for p in proposals if p['params']['clientAlgoId'] not in algos), listed)
        failure = None
        for proposal in proposals:
            cid = proposal['params']['clientAlgoId']
            if cid in algos:
                try:
                    journal.observe(proposal, algos[cid], listed)
                except ProtectionEvidenceError as error:
                    failure = failure or error
        if failure is not None:
            raise failure
        return listed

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

    def open(self, plan_id, version, execute=False, *, expected_preflight=None, entry_deadline=None, _authorize=None,
             defer_entry_management=False, confirmation_id=None):
        if execute:
            from agentrader.shared.restore_fence import require_reviewed
            require_reviewed(self.store)
        from agentrader.shared.mutation_deadline import MutationDeadlineExpired, execution_authority
        from agentrader.shared.transport import RequestBudgetExpired
        row = self.service.show(plan_id, version)
        plan = row['plan']
        if execute:
            from agentrader.bot.cancel_timers import assert_entry_allowed
            assert_entry_allowed(self.store,plan['symbol'],self.account_ref)
        required_state = 'AUTHORIZED'
        if _authorize is not None:
            if not execute or expected_preflight is None or entry_deadline is None:
                raise ValueError('Terminal onayı için incelenmiş plan ve aktif süre gerekli.')
            required_state = 'PENDING_APPROVAL'
        if row['state'] != required_state:
            raise ValueError('V2 planı yetkili değil veya giriş hakkı kullanıldı.')
        if plan['schema_version'] != 2 or plan['execution']['strategy'] != 'SINGLE':
            raise ValueError('V2 yürütücüsü SINGLE girişini destekler.')
        if self.store.halt_reason() or self.store.unresolved_account_command():
            raise ValueError('Aktif oturum veya çözülmemiş durdurma/hesap ayarı var.')
        guard_chart_entry(self.service, self.x, self.limits, plan)
        if execute and guardian_required(self.store.path, plan):
            require_guardian(self.store.path,self.service.owner,self.x,self.limits)
        try:
            snapshot = self._snapshot(plan['symbol'])
            prepared = prepare_single(plan, snapshot, self.limits)
        except PreflightRejection as error:
            if _authorize is None:
                raise
            return {'state':'NOT_SENT', 'executed':False, 'delivery_status':'NOT_SENT',
                    'reason':error.reason, 'automatic_resend':False}
        if execute and expected_preflight is not None:
            from agentrader.bot.preflight_identity import preflight_fingerprint, PreflightChanged
            if prepared['state']!='READY' or preflight_fingerprint(prepared)!=expected_preflight:
                raise PreflightChanged('Reviewed order changed before reservation')
        if not execute or prepared['state'] != 'READY':
            self._preview_risk(snapshot,prepared)
            return prepared | {'executed': False}
        sid = 'v2-' + digest([plan_id, version, row['digest']])[:28]
        with self._claim_opening(row, sid, prepared, snapshot, authorize=_authorize) as (db, entry_id):
            deadline = self.service.entry_deadline(self.service.row(db, plan_id, version))
            proposal = prepared['entry']
            proposal['params']['newClientOrderId'] = entry_id
            session = {'id': sid, 'engine': 'v2', 'symbol': plan['symbol'], 'active': True,
                       'status': 'OPENING', 'entry_id': entry_id, 'account_ref': self.account_ref,
                       'started_ms': int(time.time()*1000)+getattr(self.x,'offset_ms',0), 'plan': plan,
                       'plan_ref': {'plan_id': plan_id, 'version': version, 'digest': row['digest']},
                       'prepared': prepared, 'protections': [], 'exits': []}
            if _authorize is not None and confirmation_id:
                session['confirmation_id'] = confirmation_id
            for index, protection in enumerate(prepared['protections']):
                protection['params']['clientAlgoId'] = self._id(session, 'protection-'+str(index))
                session['protections'].append(protection)
            self.store.create_session(session, _db=db)
        entry_sent = False
        try:
            self.journal.register(entry_id, sid, plan['symbol'], proposal['params']['side'], prepared['quantity'])
            with execution_authority(deadline, entry_deadline):
                entry = self._post(session, proposal, entry=True)
            entry_sent = True
            if (defer_entry_management and _authorize is not None and proposal['params']['type'] in ('MARKET', 'LIMIT')
                    and entry.get('status') in ('NEW', 'PARTIALLY_FILLED', 'FILLED')):
                # The worker protects the persisted session in its next monitor phase.
                return {'state': 'ENTRY_SUBMITTED', 'session_id': sid, 'executed': True}
            return self.manage(sid, execute=True)
        except Exception as error:
            if entry_sent and isinstance(error, (ProtectionBudgetDeferred, RequestBudgetExpired)):
                from agentrader.bot.uncertainty import uncertain_financial
                if not self.store.halt_reason() and not uncertain_financial(self.store):
                    return {'state':'MONITOR_BUDGET_DEFERRED','session_id':sid,'executed':True,
                            'automatic_resend':False}
            intent = self.store.intent(entry_id) if not entry_sent else None
            evidence = json.loads(intent['response']) if intent and intent['response'] else None
            if not isinstance(evidence, dict):
                evidence = {}
            rejected_before_send = (
                isinstance(error, (EntryPriceDeferred, PreflightRejection, LocalRateLimit))
                and evidence.get('reason') == error.reason
                or isinstance(error, RequestBudgetExpired)
                and evidence.get('reason') == 'REQUEST_BUDGET_PRE_DISPATCH'
                or isinstance(error, ExchangeError) and evidence.get('reason') == 'ENTRY_PREFLIGHT_READ_FAILED')
            if (rejected_before_send and intent is not None and intent['state'] == 'REJECTED'
                    and evidence.get('delivery_status') == 'NOT_SENT'):
                # The monitor still verifies flatness before releasing the reservation.
                self.service.outcome(plan_id, version, 'NEEDS_REVIEW')
                if _authorize is not None:
                    return {'state': 'NOT_SENT', 'session_id': sid, 'executed': False,
                            'delivery_status': 'NOT_SENT', 'reason': evidence['reason'], 'automatic_resend': False}
                raise
            if isinstance(error, MutationDeadlineExpired):
                if intent and intent['state'] == 'REJECTED' and evidence.get('reason') == error.reason:
                    try:
                        retired = self.manage(sid, execute=False)
                    except (ValueError, ExchangeError):
                        pass  # Preserve the session and reservation if flatness cannot be proved.
                    else:
                        if retired['state'] == 'CLOSED':
                            raise
            self.service.outcome(plan_id, version, 'NEEDS_REVIEW')
            self.store.halt('V2 oturum devralınmalı; yeni giriş gönderilmeyecek.')
            raise

    def _session(self, sid):
        matches = [s for s in self.store.sessions() if s['id'] == sid and s.get('engine') == 'v2']
        if len(matches) != 1:
            raise ValueError('Etkin V2 oturumu bulunamadı.')
        self._scope(matches[0])
        return matches[0]

    def _read_order(self, path, params):
        raw = self.x.get(path, params)
        return OrderEvidence(raw, algo=path == '/fapi/v1/algoOrder')

    def observe_uncertain_entry(self, session):
        """Read back an uncertain entry or its current replacement protection, without dispatch."""
        from agentrader.bot.uncertainty import pending_entry_cancel
        self._scope(session)
        intent = intent_for(self.store, session['prepared']['entry'])
        if not intent:
            return None
        if intent['state'] not in ('SUBMITTING', 'UNKNOWN') and not pending_entry_cancel(
                self.store, session, self.account_ref):
            # A confirmed entry can still have a lost renewal response. The
            # paused worker cannot enter manage until this delivery is known.
            for index, proposal in enumerate(session['protections']):
                if str(index) not in session.get('restore_protection_ids', {}):
                    continue
                saved = intent_for(self.store, proposal)
                if not saved or saved['state'] not in ('SUBMITTING', 'UNKNOWN'):
                    continue
                self.x.sync_time()
                cid = proposal['params']['clientAlgoId']
                raw = self.x.get(proposal['path'], {'clientAlgoId':cid})
                observed = self._review_protection(session, proposal, raw)
                if observed is None:
                    continue
                self._verify_current_protection(proposal, observed)
                self._protection_journal(session).reconcile_delivery(proposal, observed, only_pending=True)
            return None
        self.x.sync_time()
        return self._entry(session)

    def _entry(self, s, details=None):
        if details is None:
            result = self._read_order('/fapi/v1/order', {'symbol': s['symbol'], 'origClientOrderId': s['entry_id']})
        else:
            ids = [p['params']['clientAlgoId'] for p in s['protections'] if self.store.intent(p['params']['clientAlgoId'])]
            pending = single_details(self.x,[(s,ids)],entries=self.monitor_entries)
            details.update((cid,pending[s['id'],cid]) for cid in ids)
            result = OrderEvidence(pending[s['id'],None](), algo=False)
        expected = effective_params(self.store,s['entry_id'])
        if (result.get('clientOrderId') != s['entry_id'] or result.get('symbol') != s['symbol']
                or result.get('side') != expected['side']
                or result.get('positionSide') != expected['positionSide']
                or result.get('type')!=expected['type']or number(result['origQty']) != number(expected['quantity'])
                or(expected['type']=='LIMIT'and 'price' in expected and number(result['price'])!=number(expected['price']))):
            raise ValueError('Borsa giriş emri kayıtlı niyetle uyuşmuyor.')
        for field in ('timeInForce','priceMatch','selfTradePreventionMode','goodTillDate'):
            if 'order_options' in s['plan']['entry'] and field in expected and result.get(field)!=expected[field]:
                raise ValueError('Borsa giriş seçenekleri kayıtlı talimatla uyuşmuyor.')
        if 'priceMatch' in expected and number(result.get('price',0))<=0:
            raise ValueError('Borsanın eşlediği pozitif fiyat gerekli.')
        saved=self.store.intent(s['entry_id']);previous=json.loads(saved['response'])if saved and saved['response']else{}
        if previous.get('orderId')is not None and broker_id(previous, 'orderId')!=result['orderId']:
            raise ValueError('Giriş istemci kimliği başka borsa emri için yeniden kullanılmış.')
        status = result['status']
        self._journal_entry(s, result)
        self.store.update(s['entry_id'], status, raw_order(result))
        if status in NORMAL_TERMINAL:
            self._observe_terminal_cancel(s, s['entry_id'], result)
        return result

    def _journal_entry(self, s, result):
        status = result['status']
        self.journal.observe(s['entry_id'], digest(raw_order(result)),
                             status='EXPIRED' if status == 'EXPIRED_IN_MATCH' else status,
                             cumulative_filled=result['executedQty'],
                             observed_ms=int(result.get('updateTime', time.time()*1000)))

    def _observe_terminal_cancel(self, s, cid, result):
        # Only after validating the immutable order identity and terminal fill.
        for identity in ({'origClientOrderId': cid}, {'orderId': result['orderId']}):
            target = {'symbol': s['symbol'], **identity}
            body = json.dumps(['/fapi/v1/order', target], sort_keys=True)
            cancellation = digest(body)
            pending = self.store.db.execute("""SELECT 1 FROM v2_cancellations
                  WHERE command_id=? AND state IN ('SUBMITTING','UNKNOWN','ACKNOWLEDGED')""",
                (cancellation,)).fetchone()
            if not pending:
                continue
            with self.store.db:
                self.store.db.execute("""UPDATE v2_cancellations SET state='TERMINAL_OBSERVED'
                      WHERE command_id=? AND body=? AND state IN ('SUBMITTING','UNKNOWN','ACKNOWLEDGED')
                      AND EXISTS(SELECT 1 FROM control WHERE name=? AND value=?)""",
                    (cancellation, body, 'cancel_account:'+cancellation, self.account_ref))

    def _exit_orders(self, s, sl_blocked=None):
        orders, absent = {}, []
        identities = set()
        position_side = s['prepared']['entry']['params']['positionSide']
        side = 'SELL' if s['plan']['direction'] == 'LONG' else 'BUY'
        for index, proposal in enumerate(s['exits']):
            params = proposal['params']
            cid = params['newClientOrderId']
            if (cid in identities or proposal['path'] != '/fapi/v1/order'
                    or params['symbol'] != s['symbol'] or params['side'] != side
                    or params['positionSide'] != position_side or params['type'] != 'MARKET'
                    or number(params['quantity']) <= 0
                    or (position_side == 'BOTH' and params.get('reduceOnly') != 'true')
                    or (position_side != 'BOTH' and 'reduceOnly' in params)):
                raise ValueError('SINGLE çıkış niyeti azaltıcı oturum kapsamıyla uyuşmuyor.')
            identities.add(cid)
            saved = intent_for(self.store, proposal)
            sl_exit = proposal.get('sl_recovery') is True and sl_blocked is not None
            if proposal.get('sl_recovery') is True and cid != self._id(s, ['sl-exit', index]):
                raise ValueError('SINGLE stop çıkışı kimliği uyuşmuyor.')
            previous = (json.loads(saved['response'] or 'null') or {}) if saved else {}
            if saved is None or (not sl_exit and definitely_unsent(saved)):
                # The proposal is persisted before reserve(), which precedes POST.
                self._require_absent(s, proposal)
                absent.append(proposal)
                continue
            rejected = saved['state'] == 'REJECTED' and 'orderId' not in previous
            if rejected and not sl_exit:
                raise ValueError('SINGLE çıkış teslimatı doğrulanamadı.')
            try:
                result = self._read_order('/fapi/v1/order', {'symbol': s['symbol'], 'origClientOrderId': cid})
            except ExchangeError as exc:
                if (not sl_exit and saved['state'] in ('SUBMITTING','UNKNOWN')
                        and (exc.code == -2013 or exc.delivery_status == 'READ_FAILED' and exc.retryable)
                        and not review_required(self.store.path, self.store.db)):
                    raise ExitObservationPending(cid) from exc
                if not sl_exit or exc.code != -2013:
                    raise
                sl_blocked.append('REJECTED' if rejected else 'UNKNOWN')
                continue
            if rejected:
                self.store.update(cid, 'UNKNOWN', previous | {'broker_observed': True})
                saved = self.store.intent(cid)
            params = effective_params(self.store, cid)
            status = result['status']
            filled = number(result['executedQty'])
            if (result.get('clientOrderId') != cid or result.get('symbol') != s['symbol']
                    or any(result.get(field) != params[field] for field in ('side', 'positionSide', 'type'))
                    or str(result.get('reduceOnly', False)).lower() != str(params.get('reduceOnly', False)).lower()
                    or type(result.get('orderId')) is not int or result['orderId'] <= 0
                    or ('orderId' in previous and broker_id(previous, 'orderId') != result['orderId'])
                    or number(result['origQty']) != number(params['quantity'])
                    or status not in NORMAL_TERMINAL | {'NEW', 'PARTIALLY_FILLED', 'PENDING_CANCEL'}
                    or not number(previous.get('executedQty', 0)) <= filled <= number(params['quantity'])
                    or (status == 'FILLED' and filled != number(params['quantity']))
                    or (status == 'PARTIALLY_FILLED' and not 0 < filled < number(params['quantity']))
                    or (status in ('NEW', 'REJECTED') and filled != 0)
                    or (saved['state'] in NORMAL_TERMINAL and status != saved['state'])):
                raise ValueError('V2 kapanış emri kayıtlı niyetle uyuşmuyor.')
            if status in NORMAL_TERMINAL:
                self._observe_terminal_cancel(s, cid, result)
            orders[cid] = result
            if sl_exit and (status not in NORMAL_TERMINAL or not filled):
                sl_blocked.append(status)
        return orders, absent

    def _recovery_owned(self, session, algos):
        from agentrader.shared.restore_fence import RestoreReviewRequired
        entry = self._entry(session)
        orders, _ = self._exit_orders(session)
        if entry['status'] not in NORMAL_TERMINAL or any(
                order['status'] not in NORMAL_TERMINAL for order in orders.values()):
            raise RestoreReviewRequired()
        evidence = {}
        amount = self._owned(session, entry, algos, exit_orders=orders, recovering=True, normal_evidence=evidence)
        return amount, evidence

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

    def _sl_crossed(self, session, price):
        sign = 1 if session['plan']['direction'] == 'LONG' else -1
        return sign * (price - number(session['protections'][0]['params']['triggerPrice'])) <= 0

    def _sl_recovery_action(self, s, amount, mark, algos, normal, failed_sl, absent_exits, execute):
        from agentrader.bot.uncertainty import uncertain_financial
        from agentrader.shared.mutation_deadline import MutationDeadline
        from agentrader.shared.restore_fence import review_required

        crossed = self._sl_crossed(s, mark.price)
        intent = intent_for(self.store, failed_sl, observe_conflict=True)
        evidence = (json.loads(intent['response'] or 'null') or {}) if intent else {}
        watch = self._sl_watch(s, delivery=evidence.get('delivery_status'), amount=amount, crossed=crossed)
        original = s.get('sl_repair', s['protections'][0])
        original_intent = intent_for(self.store, original, observe_conflict=True)
        rejection = (json.loads(original_intent['response'] or 'null') or {}) if original_intent else {}
        delay = confirmed_sl_rejection(original, rejection)
        if (delay is None or original_intent['state'] != 'REJECTED'
                or not rejection.get('broker_rejected_sync') or rejection.get('broker_observed') or not amount
                or s['plan']['position_mode'] != 'one-way' or s.get('stop_transitions')
                or s.get('restore_protection_ids', {}).get('0') or review_required(self.store.path, self.store.db)
                or self.store.unresolved_account_command() or uncertain_financial(self.store)
                or any(row['status'] not in NORMAL_TERMINAL for row in normal.values())):
            return watch
        repair_attempted = s.get('sl_repair') and intent is not None
        if repair_attempted and (intent['state'] != 'REJECTED' or not crossed):
            return watch
        if not crossed and s['exits']:
            return watch
        if any(p.get('sl_recovery') is not True for p in absent_exits):
            return watch
        journal = self._protection_journal(s)

        def verify_absence(*, final=False):
            elapsed = require_absent_after_sync_reject(journal, self.x, original)
            if final and elapsed < delay:
                raise SingleActionDenied('SINGLE yokluk gözlemi süresi tamamlanmadı.')
            if repair_attempted:
                if definitely_unsent(intent):
                    self._require_absent(s, failed_sl)
                else:
                    require_absent_after_sync_reject(journal, self.x, failed_sl)
            return elapsed

        elapsed = verify_absence()
        if not execute:
            return dict(state='EXIT_REQUIRED' if crossed else 'PROTECTION_REQUIRED',
                        session_id=s['id'], executed=False, quantity=str(abs(amount)))
        if elapsed < delay:
            return watch

        if crossed:
            info = next(row for row in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if row['symbol'] == s['symbol'])
            params = dict(symbol=s['symbol'], side='SELL' if amount > 0 else 'BUY', positionSide='BOTH',
                          type='MARKET', reduceOnly='true', quantity=str(market_close_quantity(abs(amount), info)),
                          newClientOrderId=self._id(s, ['sl-exit', len(s['exits']) - len(absent_exits)]))
            if absent_exits:
                proposal = absent_exits[0]
                if len(absent_exits) != 1 or params != proposal['params']:
                    return watch
            else:
                proposal = validate_order(params, info, 'one-way', 'REDUCE', mark.data['markPrice'],
                                          int(time.time() * 1000) + getattr(self.x, 'offset_ms', 0))
                proposal['sl_recovery'] = True
                s['exits'].append(proposal)
                self._save(s)
        elif s.get('sl_repair'):
            proposal = failed_sl  # The durable proposal predates its first intent.
        else:
            cid = original['params']['clientAlgoId']
            proposal = dict(original, params=dict(original['params'], clientAlgoId=self._id(s, ['sl-repair', cid])))
            s['sl_repair'] = original
            s['protections'][0] = proposal
            self._save(s)  # This single durable record consumes N=1.
        self._require_absent(s, proposal)

        def final_check():
            verify_absence(final=True)
            fresh_mark = self._read_strategy_mark(s)
            if fresh_mark.data['time'] <= mark.data['time']:
                raise ValueError('SINGLE stop gönderimi için daha yeni mark gerekli.')
            if self._sl_crossed(s, fresh_mark.price) != crossed:
                raise ValueError('SINGLE stop koşulu gönderim öncesinde değişti.')
            self._check_recovery_position(s, amount)
            return fresh_mark

        self._post(s, proposal, deadline=MutationDeadline(time.time() + self.limits.max_age_seconds),
                   recovery_amount=amount, normal_evidence=normal, protection_evidence=algos,
                   sl_recovery_check=final_check)
        return dict(state='EXIT_SUBMITTED' if crossed else 'PROTECTION_PENDING',
                    session_id=s['id'], executed=True)

    def _exposure(self, session, entry, algos, evidence, **checks):
        """Build a reduction decision only from this turn's ownership proof."""
        amount = self._owned(session, entry, algos, normal_evidence=evidence, **checks)
        return SingleExposure.observed(amount, entry, evidence, algos)

    def _owned(self, s, entry, algos, *, verified_trades=None, exit_orders=None, recovering=False,
               normal_evidence=None, native_listing=None, native_failures=None, strategy_marks=None, focused=False):
        observed=time.time()
        from agentrader.bot.native_trailing import session_proposals,read as read_native
        native={}
        native_proposals = session_proposals(self.store, s, self.account_ref, self.service.owner)
        evidence_journal = self._protection_journal(s)
        for proposal in native_proposals:
            cid = proposal['params']['clientAlgoId']
            native[cid] = (algos[cid] if native_listing is not None and cid in algos
                           else read_native(self.x, self.store, proposal['params'], journal=evidence_journal,
                                            observe_listing=False))
        algos = dict(algos) | native
        sessions = self.store.sessions()
        multi = len(sessions) > 1
        symbols = [row['symbol'] for row in sessions] if focused else []

        def listing(path):
            if not symbols:
                return self.x.get(path)
            rows = []
            pages = read_many(self.x, [(path, {'symbol':symbol}) for symbol in symbols])
            for symbol, page in zip(symbols, pages, strict=True):
                if not isinstance(page,list) or any(not isinstance(o,dict) or o.get('symbol')!=symbol for o in page):
                    raise ValueError('İzlenen sembolün emir listesi doğrulanamadı.')
                rows.extend(page)
            return rows
        algo_orders = listing('/fapi/v1/openAlgoOrders')
        if not isinstance(algo_orders, list) or any(not isinstance(row, dict) for row in algo_orders):
            raise ValueError('SINGLE açık koşullu emir listesi doğrulanamadı.')
        proposals = [*declared_protections(s), *native_proposals]
        evidence_journal.inspect_listing((p for p in proposals if p['params']['clientAlgoId'] not in algos),
                                         algo_orders)
        children = []

        def check_child(algo):
            child = conditional_child(self, algo, terminal=verified_trades is not None)
            if child is not None:
                children.append(child)
            return child

        for proposal in proposals:
            cid = proposal['params']['clientAlgoId']
            if cid in algos:
                detail = algos[cid]
                if (cid not in native and detail.get('algoStatus') == 'NEW'
                        and type(detail.get('updateTime')) is int
                        and not any(row.get('clientAlgoId') == cid or row.get('algoId') == detail.get('algoId')
                                    for row in algo_orders)):
                    # The open list is sampled after the detail. Only a newer,
                    # bound terminal observation can explain disappearance.
                    try:
                        fresh_detail = self.x.get(proposal['path'], {'clientAlgoId': cid})
                    except ExchangeError:
                        fresh_detail = None
                    if (isinstance(fresh_detail, dict) and fresh_detail.get('algoStatus') in ALGO_TERMINAL
                            and fresh_detail.get('algoId') == detail.get('algoId')
                            and type(fresh_detail.get('updateTime')) is int
                            and fresh_detail['updateTime'] > detail['updateTime']):
                        evidence_journal.observe(proposal, fresh_detail, algo_orders, child_check=check_child)
                        raise MarketDataDeferred()
                check = None if cid in native else check_child
                try:
                    evidence_journal.observe(proposal, algos[cid], algo_orders, child_check=check)
                except ProtectionEvidenceError as error:
                    if native_failures is None or cid not in native:
                        raise
                    native_failures.append(error)
        conditional_orders = {order['clientOrderId']: order for order in children}
        for actual in native.values():
            child = actual['child']
            if child is None and verified_trades is not None:
                conditional_child(self, actual, terminal=True)
            elif child is not None:
                if verified_trades is not None and child['status'] not in NORMAL_TERMINAL:
                    raise ValueError('Trailing alt emir terminal değil; kapanış kanıtı oluşturulamaz.')
                children.append(child)
        known = {str(entry['orderId'])}
        from agentrader.bot.position_commands import session_actions,read_order,INCREASE
        changes=session_actions(self.store,s,self.account_ref,self.service.owner)
        changed_orders={a['proposal']['params']['newClientOrderId']:read_order(self.x,self.store,a['proposal']['params'],s['id']) for a in changes}
        for cid, actual in changed_orders.items():
            if actual['status'] in NORMAL_TERMINAL:
                self._observe_terminal_cancel(s, cid, actual)
        if recovering and (self.store.unresolved_account_command() or any(
                order['status'] not in NORMAL_TERMINAL for order in changed_orders.values())):
            raise ValueError('SINGLE kurtarması için pozisyon işlemleri terminal olmalı.')
        normal_orders=[entry,*changed_orders.values()]
        known.update(str(o['orderId']) for o in changed_orders.values())
        increase_filled=sum((number(changed_orders[a['proposal']['params']['newClientOrderId']]['executedQty']) for a in changes if a['operation']==INCREASE),number(0))
        known.update(str(o['orderId']) for o in children)
        if exit_orders is None:
            exit_orders, _ = self._exit_orders(s)
        for result in exit_orders.values():
            known.add(str(result['orderId']))
            normal_orders.append(result)
        normal_details = conditional_orders | {order['clientOrderId']: order for order in normal_orders}
        if normal_evidence is not None:
            normal_evidence.update(normal_details)
        # Terminal orders fix the candidate amount. AccountOwnership must still
        # prove it from fresh fills, including after cancellation.
        if (multi and s['status'] in ('OPENING','PROTECTED','MANAGING_WITHOUT_STOP')
                and entry['status'] in NORMAL_TERMINAL and number(entry['executedQty'])>0
                and not exit_orders and not children and not recovering
                and all(o['status']=='FILLED' for o in changed_orders.values())
                and all(a['algoStatus'] in ('NEW','CANCELED','EXPIRED') for a in algos.values())):
            expected = sum(number(o['executedQty']) * (1 if o['side']=='BUY' else -1) for o in normal_orders)
        else:
            trades, checkpoint = checked_trades_after_protections(self,s,normal_orders + children,algos)
            expected = sum((number(t['qty'])*(1 if t['side'] == 'BUY' else -1) for t in trades), number(0))
        ps = s['prepared']['entry']['params']['positionSide']
        reads = [('/fapi/v1/accountConfig', None), ('/fapi/v3/positionRisk', None),
                 ('/fapi/v1/symbolConfig', None if multi else {'symbol':s['symbol']})]
        if not multi:
            reads.append(('/fapi/v1/openOrders', {'symbol':s['symbol']} if focused else None))
        mode_data, positions, settings, *others = read_many(self.x, reads)
        mode = mode_data.get('dualSidePosition')
        if mode is not (s['plan']['position_mode'] == 'hedge'):
            raise ValueError('V2 hesap modu değişti.')
        from agentrader.bot.account_ownership import AccountOwnership, session_setting
        if not multi:
            session_setting(s,settings)
        if not multi and any(number(p['positionAmt']) and (p['symbol'] != s['symbol'] or p['positionSide'] != ps) for p in positions):
            raise ValueError('V2 oturumu dışında pozisyon var.')
        amount = sum((number(p['positionAmt']) for p in positions if p['symbol'] == s['symbol'] and p['positionSide'] == ps), number(0))
        if amount == 0 and expected != 0 and abs(expected) <= number(entry['executedQty']) + increase_filled:
            # A native close can fill between the trade-history and position reads.
            # Defer only when one newly observed owned child accounts for the entire difference.
            for proposal in s['protections']:
                params = proposal['params']
                cid = params['clientAlgoId']
                prior = algos.get(cid)
                if not prior or prior.get('algoStatus') != 'NEW' or not prior.get('algoId'):
                    continue
                fresh = self.x.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
                if fresh.get('algoStatus') != 'FINISHED' or not fresh.get('actualOrderId'):
                    continue
                if str(fresh['actualOrderId']) in known:
                    continue
                parent = self._review_protection(s, proposal, fresh)
                child = conditional_child(self, parent, terminal=True)
                if (child['status'] == 'FILLED' and child['positionSide'] == ps
                        and child['side'] == ('SELL' if expected > 0 else 'BUY')
                        and number(child['executedQty']) == abs(expected)):
                    raise MarketDataDeferred()
        if amount != expected or abs(amount) > number(entry['executedQty'])+increase_filled:
            raise ValueError('V2 pozisyon miktarı sahip olunan gerçekleşmelerle uyuşmuyor.')
        direction = 1 if s['plan']['direction'] == 'LONG' else -1
        if amount*direction < 0:
            raise ValueError('V2 pozisyon yönü değişti.')
        own_normal = {s['entry_id'], *exit_orders, *conditional_orders}
        own_normal.update(changed_orders)
        own_algo = set(algos)
        if multi:
            fills = {} if verified_trades is not None else None
            AccountOwnership(self).verify(positions=positions, algos=algo_orders, snapshot_mode=mode,
                                          read_normal=listing if focused else None,
                                          snapshot_settings=settings, filled_entry=(s['id'],entry), protection_details=algos,
                                          strategy_marks=strategy_marks if amount else None, action_details=changed_orders,
                                          verified_trades=fills)
            if native and native_listing is not None:
                native_listing.extend(algo_orders)
            if not 0<=time.time()-observed<=self.limits.max_age_seconds:
                raise ValueError('Çoklu SINGLE sahiplik görünümü eskidi.')
            if verified_trades is not None:verified_trades.extend(fills[s['id']])
            return amount
        normal_orders, = others
        verify_normal_views(normal_details, normal_orders)
        if any(o.get('symbol')!=s['symbol'] or (o['clientOrderId'] not in own_normal and str(o.get('orderId')) not in known)
               for o in normal_orders):
            raise ValueError('Yabancı açık normal emir var.')
        if any(o.get('symbol')!=s['symbol'] or o['clientAlgoId'] not in own_algo for o in algo_orders):
            raise ValueError('Yabancı açık koşullu emir var.')
        verify_protection_views({cid: row for cid, row in algos.items() if cid not in native}, algo_orders)
        if native and native_listing is not None:
            native_listing.extend(algo_orders)
        if not 0<=time.time()-observed<=self.limits.max_age_seconds:
            raise ValueError('SINGLE sahiplik görünümü eskidi.')
        save_trade_checkpoints(self.store.db, [checkpoint])
        if verified_trades is not None:verified_trades.extend(trades)
        return amount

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

    def stop(self, sid, *, close_position=False, execute=False):
        """Revoke only the remaining entry, reconcile fills and retain protections."""
        if close_position:
            raise ValueError('SINGLE giriş durdurma pozisyon kapatma yetkisi değildir.')
        session = self._session(sid)
        if not execute:
            return {'state': 'ENTRY_STOP_REQUIRED', 'session_id': sid, 'executed': False}
        self.service.cancel(session['plan_ref']['plan_id'], session['plan_ref']['version'], self.service.owner)
        return self.manage(sid, execute=True)

    def _manage_targets(self, s, entry, mark, algos, execute, source, evidence):
        if len(s['plan']['targets']) <= 1:
            return self._trailing(s, entry, source.amount, mark, algos, execute)
        info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
        filters = {f['filterType']: f for f in info['filters']}
        rules = {'lot': filters['LOT_SIZE'], 'market': filters.get('MARKET_LOT_SIZE', filters['LOT_SIZE'])}
        stages = split_targets(entry['executedQty'], s['plan']['targets'], rules, native_final_only=True)
        after = s['plan']['management']['break_even_after_target']

        def progress(stage):
            attempts = [p for p in s['exits'] if p.get('stage_index') == stage['index']]
            results = [evidence[cid] for p in attempts if (cid := p['params']['newClientOrderId']) in evidence]
            if any(r['status'] not in NORMAL_TERMINAL for r in results):
                return len(attempts), bool(results), None
            filled = sum((number(r['executedQty']) for r in results), number(0))
            return len(attempts), bool(results), number(stage['quantity']) - filled

        if stages and after is not None and all(progress(stage)[2] == 0 for stage in stages[:after]):
            average = number(entry.get('avgPrice', 0))
            if average <= 0:
                raise ValueError('Girişe stop için gerçek ortalama gerçekleşme fiyatı gerekli.')
            trigger = round_price(average, filters['PRICE_FILTER'], up=s['plan']['direction'] == 'LONG')
            moved = self._move_quantity_stop(s, entry, source.amount, mark, algos, execute, trigger, info, 'break-even')
            if moved is not None:
                return moved
        trailed = self._trailing(s, entry, source.amount, mark, algos, execute, info)
        if trailed is not None or not stages:
            return trailed
        lots = order_lots(filters, market=True)
        sign = 1 if s['plan']['direction'] == 'LONG' else -1
        for stage in stages[:-1]:
            attempts, started, required = progress(stage)
            if required is None:
                return None
            if required < 0:
                raise ValueError('Hedef gerçekleşmesi onaylanan payı aşıyor.')
            if required == 0:
                continue
            if not lots.allows(required):
                return None  # The exchange-held final target and stop still cover the remainder.
            if not started and sign*(
                    number(mark['markPrice'])-number(stage['price'])) < 0:
                return None
            if not execute:
                return {'state': 'TARGET_EXIT_REQUIRED', 'stage': stage['index'], 'session_id': s['id'], 'executed': False}
            owned = source.amount
            if required > abs(owned):
                raise ValueError('Hedef miktarı sahip olunan kalan pozisyonu aşıyor.')
            if required > source.available:
                return {'state':'TARGET_EXIT_REQUIRED', 'stage':stage['index'], 'session_id':s['id'], 'executed':False}
            params = {'symbol': s['symbol'], 'side': 'SELL' if sign == 1 else 'BUY',
                      'positionSide': s['prepared']['entry']['params']['positionSide'],
                      'type': 'MARKET', 'quantity': str(required),
                      'newClientOrderId': self._id(s, ['target', stage['index'], attempts])}
            if s['plan']['position_mode'] == 'one-way':
                params['reduceOnly'] = 'true'
            proposal = validate_order(params, info, s['plan']['position_mode'], 'REDUCE',
                                      mark['markPrice'], int(time.time()*1000)+getattr(self.x, 'offset_ms', 0))
            proposal['stage_index'] = stage['index']
            s['exits'].append(proposal)
            self._save(s)
            self._post(s, proposal, normal_evidence=evidence, protection_evidence=algos, owned_amount=owned,
                       reduction_limit=source.available)
            return {'state': 'TARGET_EXIT_SUBMITTED', 'stage': stage['index'], 'session_id': s['id'], 'executed': True}
        return None

    def _move_quantity_stop(self, s, entry, amount, mark, algos, execute, trigger, info, reason):
        transitions = s.setdefault('stop_transitions', [])
        sign = 1 if s['plan']['direction'] == 'LONG' else -1
        if transitions and transitions[-1]['state'] in ('VERIFIED', 'APPLIED', 'PROTECTION_LOST'):
            current = number(transitions[-1]['proposal']['params']['triggerPrice'])
        else:
            current = number(s['plan']['stop'])
        trigger = max(current, trigger) if sign == 1 else min(current, trigger)
        if transitions and transitions[-1]['state'] == 'APPLIED' and number(transitions[-1]['proposal']['params']['quantity']) == abs(amount):
            if number(transitions[-1]['proposal']['params']['triggerPrice']) == trigger:
                return None
        crossed = sign*(number(mark['markPrice'])-trigger) <= 0
        if not execute and not crossed:
            return {'state': 'STOP_MOVE_REQUIRED', 'session_id': s['id'], 'executed': False}
        if execute:
            self._scope(s)
        evidence = {}
        source = self._exposure(s, self._entry(s), algos, evidence)
        owned = source.amount
        if owned != amount:
            raise ValueError('Stop geçişi sırasında kalan pozisyon değişti.')
        if not crossed and (source.reserved or source.reduction_blocker):
            return {'state':'STOP_MOVE_REQUIRED','session_id':s['id'],'executed':False}
        if crossed:
            from agentrader.bot.close_status import close_status, pending_close_order
            pending = [pending_close_order(self.store,cid,row['status']) for cid,row in evidence.items()
                       if row['status'] not in NORMAL_TERMINAL]
            status = close_status(s,s['prepared']['entry']['params']['positionSide'],owned,info,
                                  algos,self.book.state(s['id']),pending,store=self.store,
                                  open_algos=self._close_protection_listing(s,algos),owner=self.service.owner,
                                  exposure=source)
            if not execute or status['blocker']:
                return {'state':'STOP_MOVE_REQUIRED','session_id':s['id'],'executed':False,'close_status':[status]}
            params = {'symbol': s['symbol'], 'side': 'SELL' if sign == 1 else 'BUY',
                      'positionSide': s['prepared']['entry']['params']['positionSide'],
                      'type': 'MARKET', 'quantity': status['next_quantity'],
                      'newClientOrderId': self._id(s, [reason+'-close', len(s['exits'])])}
            if s['plan']['position_mode'] == 'one-way':params['reduceOnly']='true'
            proposal = validate_order(params, info, s['plan']['position_mode'], 'REDUCE', mark['markPrice'], int(time.time()*1000))
            s['exits'].append(proposal);self._save(s)
            self._post(s, proposal, normal_evidence=evidence, protection_evidence=algos, owned_amount=owned,
                       reduction_limit=source.available)
            return {'state': 'EXIT_SUBMITTED', 'session_id': s['id'], 'executed': True}
        if transitions and transitions[-1].get('previous_retained'):
            previous = transitions[-1]['previous']
        else:
            previous = transitions[-1]['proposal']['params']['clientAlgoId'] if transitions else s['protections'][0]['params']['clientAlgoId']
        if not transitions or transitions[-1]['state'] in ('APPLIED', 'PROTECTION_LOST'):
            params = {'symbol': s['symbol'], 'side': 'SELL' if sign == 1 else 'BUY',
                      'positionSide': s['prepared']['entry']['params']['positionSide'],
                      'type': 'STOP_MARKET', 'quantity': str(abs(amount)), 'triggerPrice': str(trigger),
                      'workingType': 'MARK_PRICE', 'clientAlgoId': self._id(s, [reason, len(transitions)])}
            if s['plan']['position_mode'] == 'one-way':params['reduceOnly']='true'
            proposal = validate_order(params, info, s['plan']['position_mode'], 'REDUCE', mark['markPrice'], int(time.time()*1000))
            transitions.append({'proposal': proposal, 'previous': previous, 'state': 'PREPARED', 'reason': reason})
            self._save(s)
        transition = transitions[-1]
        params = transition['proposal']['params']
        if number(params['triggerPrice']) != trigger or number(params['quantity']) != abs(amount):
            raise ValueError('Bekleyen stop geçişi güncel fiyat/miktarla uyuşmuyor.')
        if transition['state'] == 'PREPARED' and self.store.intent(params['clientAlgoId']) is None:
            self._post(s, transition['proposal'], normal_evidence=evidence, protection_evidence=algos, owned_amount=owned)
        actual = self._review_protection(s, transition['proposal'],
                                         self.x.get('/fapi/v1/algoOrder', {'clientAlgoId': params['clientAlgoId']}))
        algos[params['clientAlgoId']] = actual
        proposal = self._previous_stop(s, transition)
        if actual.get('algoStatus') in ALGO_TERMINAL:
            previous = self._read_order(proposal['path'], {'clientAlgoId': transition['previous']})
            return self._finish_quantity_transition(s, transition, proposal, previous, actual, algos, amount)
        self._verify_active_quantity_stop(transition['proposal'], actual)
        if self._owned(s, self._entry(s), algos) != amount:
            raise ValueError('Yeni stop doğrulanırken pozisyon değişti; eski stop korunuyor.')
        self.store.update(params['clientAlgoId'], actual['algoStatus'], raw_order(actual))
        transition['state'] = 'VERIFIED'
        s['status'] = 'PROTECTION_UNVERIFIED'
        self._save(s)
        self._protection_journal(s).classify(owned, algos)
        # New stop is proven active before retiring the previous stop.
        self._cancel('/fapi/v1/algoOrder', {'clientAlgoId': transition['previous']}, session=s, reason='retire-stop')
        previous = self._read_order('/fapi/v1/algoOrder', {'clientAlgoId': transition['previous']})
        self._protection_journal(s).observe(proposal, previous, None)
        if previous.get('algoId') != algos[transition['previous']].get('algoId'):
            raise ValueError('Önceki stop iptali borsa kimliğiyle uyuşmuyor.')
        self._verified_restore_terminal(proposal, previous)
        actual = self._read_order('/fapi/v1/algoOrder', {'clientAlgoId': params['clientAlgoId']})
        return self._finish_quantity_transition(s, transition, proposal, previous, actual, algos, amount)

    def _finish_quantity_transition(self, s, transition, proposal, previous, actual, algos, amount):
        candidate = transition['proposal']
        params = candidate['params']
        journal = self._protection_journal(s)
        journal.observe(candidate, actual, None)
        journal.observe(proposal, previous, None)
        lost = actual.get('algoStatus') in ALGO_TERMINAL
        retired = previous.get('algoStatus') in ALGO_TERMINAL
        if lost:
            self._verified_restore_terminal(candidate, actual)
            conditional_child(self, actual, terminal=True)
        else:
            self._verify_active_quantity_stop(candidate, actual)
        if retired:
            self._verified_restore_terminal(proposal, previous)
            conditional_child(self, previous, terminal=True)
        elif lost:
            old = algos[transition['previous']]
            if (previous.get('algoStatus') not in ALGO_ACTIVE
                    or any(previous.get(k) != old.get(k) for k in ('algoId', 'clientAlgoId', 'symbol', 'side', 'positionSide'))):
                raise ValueError('Önceki stop etkinliği doğrulanamadı.')
            transition['previous_retained'] = True
        else:
            raise ValueError('Önceki stop terminal değil.')
        algos[params['clientAlgoId']] = actual
        algos[transition['previous']] = previous
        remaining = self._owned(s, self._entry(s), algos)
        if not lost:
            actual = self._read_order(candidate['path'], {'clientAlgoId': params['clientAlgoId']})
            journal.observe(candidate, actual, None)
            lost = actual.get('algoStatus') in ALGO_TERMINAL
            if lost:
                self._verified_restore_terminal(candidate, actual)
                conditional_child(self, actual, terminal=True)
                algos[params['clientAlgoId']] = actual
                remaining = self._owned(s, self._entry(s), algos)
            else:
                self._verify_active_quantity_stop(candidate, actual)
        if not lost and remaining != amount:
            raise ValueError('Stop iptali sırasında pozisyon değişti.')
        transition['state'] = 'PROTECTION_LOST' if lost else 'APPLIED'
        self._review_protection(s, candidate, actual)
        self._review_protection(s, proposal, previous)
        protected = self._protection_journal(s).classify(remaining, algos)
        s['status'] = 'PROTECTION_REQUIRED' if lost else protected
        with transaction(self.store) as db:
            key = digest(json.dumps([proposal['path'], {'clientAlgoId': transition['previous']}], sort_keys=True))
            if retired:
                has_cancellation = db.execute('SELECT 1 FROM v2_cancellations WHERE command_id=?', (key,)).fetchone()
                if has_cancellation or (not lost and not transition.get('restore_nonce')):
                    self._record_stop_cancellation(db, proposal, previous)
                else:
                    db.execute('UPDATE intents SET state=?,response=? WHERE client_id=?',
                               (previous['algoStatus'], json.dumps(raw_order(previous)), transition['previous']))
            if lost or transition.get('restore_nonce'):
                db.execute('UPDATE intents SET state=?,response=? WHERE client_id=?',
                           (actual['algoStatus'], json.dumps(raw_order(actual)), params['clientAlgoId']))
            db.execute('UPDATE managed_sessions SET body=? WHERE session_id=? AND active=1',
                       (json.dumps(s), s['id']))
        state = ('PROTECTION_REQUIRED' if remaining else 'CLEANUP_REQUIRED') if lost else 'STOP_MOVED'
        return {'state': state, 'session_id': s['id'], 'executed': True, 'trigger_price': params['triggerPrice']}

    def _previous_stop(self, session, transition):
        previous = transition['previous']
        proposals = session['protections'] + [item['proposal'] for item in session['stop_transitions']]
        matches = [proposal for proposal in proposals if proposal['params']['clientAlgoId'] == previous]
        if len(matches) != 1:
            raise ValueError('Önceki stop kimliği doğrulanamadı.')
        return matches[0]

    def _record_stop_cancellation(self, db, proposal, actual):
        cid = proposal['params']['clientAlgoId']
        body = json.dumps([proposal['path'], {'clientAlgoId': cid}], sort_keys=True)
        key = digest(body)
        updated = db.execute("""UPDATE v2_cancellations SET state='TERMINAL_OBSERVED'
            WHERE command_id=? AND body=? AND state IN ('ACKNOWLEDGED','UNKNOWN','SUBMITTING','TERMINAL_OBSERVED')
            AND EXISTS (SELECT 1 FROM control WHERE name=? AND value=?)""",
            (key, body, 'cancel_account:'+key, self.account_ref))
        if updated.rowcount != 1:
            raise ValueError('Önceki stop iptali kalıcı kapsamla uyuşmuyor.')
        db.execute('UPDATE intents SET state=?,response=? WHERE client_id=?',
                   (actual['algoStatus'], json.dumps(raw_order(actual)), cid))

    def _reconcile_applied_stop_cancellations(self, session, algos):
        for transition in session.get('stop_transitions', []):
            if transition['state'] != 'APPLIED' or transition.get('restore_nonce'):
                continue
            proposal = self._previous_stop(session, transition)
            cid = proposal['params']['clientAlgoId']
            body = json.dumps([proposal['path'], {'clientAlgoId': cid}], sort_keys=True)
            row = self.store.db.execute('SELECT state FROM v2_cancellations WHERE command_id=?',
                                        (digest(body),)).fetchone()
            if row is None or row['state'] != 'ACKNOWLEDGED':
                continue
            previous = algos[cid]
            self._verified_restore_terminal(proposal, previous)
            saved = self.store.intent(cid)
            original = json.loads(saved['response'] or 'null') or {}
            if broker_id(original, 'algoId') != previous['algoId']:
                raise ValueError('Önceki stop iptali kayıtlı borsa kimliğiyle uyuşmuyor.')
            conditional_child(self, previous, terminal=True)
            with transaction(self.store) as db:
                self._record_stop_cancellation(db, proposal, previous)

    def _trailing(self, s, entry, amount, mark, algos, execute, info=None):
        policy = s['plan']['management'].get('trailing')
        if policy is None:
            return None
        from agentrader.bot.trailing import advance_trailing
        if info is None:
            info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
        price_rule = next(f for f in info['filters'] if f['filterType'] == 'PRICE_FILTER')
        transitions = s.get('stop_transitions', [])
        current = number(transitions[-1]['proposal']['params']['triggerPrice']) if transitions else number(s['plan']['stop'])
        state, trigger = advance_trailing(policy, s['plan']['direction'], mark['markPrice'], price_rule['tickSize'],
                                          current, s.get('trailing_state'), minimum_price=price_rule['minPrice'])
        s['trailing_state'] = state
        self._save(s)
        resize = transitions and number(transitions[-1]['proposal']['params']['quantity']) != abs(amount)
        if trigger is None and not resize:
            return None
        return self._move_quantity_stop(s, entry, amount, mark, algos, execute,
                                         current if trigger is None else trigger, info, 'trailing')

    def _verify_quantity_stop(self, params, result):
        if (result.get('algoStatus') not in ALGO_ACTIVE
                or any(result.get(k) != params[k] for k in ('clientAlgoId', 'symbol', 'side', 'positionSide', 'workingType'))
                or result.get('orderType', result.get('type')) != 'STOP_MARKET'
                or number(result.get('triggerPrice', 0)) != number(params['triggerPrice'])
                or number(result.get('quantity', 0)) != number(params['quantity'])
                or str(result.get('closePosition', False)).lower() != 'false'
                or ('reduceOnly' in params and str(result.get('reduceOnly')).lower() != 'true')):
            raise ValueError('Miktarlı girişe stop borsada doğrulanamadı.')

    def _verify_active_quantity_stop(self, proposal, actual):
        params = proposal['params']
        self._verify_quantity_stop(params, actual)
        record = self.store.intent(params['clientAlgoId'])
        saved = (json.loads(record['response']) or {}) if record and record['response'] else {}
        if (record is None or record['path'] != proposal['path'] or json.loads(record['params']) != params
                or record['state'] in ALGO_TERMINAL
                or type(actual.get('algoId')) is not int or actual['algoId'] <= 0
                or ('algoId' in saved and broker_id(saved, 'algoId') != actual['algoId'])):
            raise ValueError('Miktarlı stop borsa kimliğiyle uyuşmuyor.')

    def _verify_current_protection(self, proposal, result, *, retired=False):
        if result.get('algoStatus') in ALGO_TERMINAL:
            self._verified_restore_terminal(proposal, result)
            conditional_child(self, result, terminal=True)
        elif retired:
            from agentrader.shared.restore_fence import RestoreReviewRequired
            raise RestoreReviewRequired()
        else:
            self._verify_close_protection(proposal, result, observe_conflict=True)

    def _verify_close_protection(self, proposal, result, *, observe_conflict=False):
        params = proposal['params']
        saved = intent_for(self.store, proposal, observe_conflict=observe_conflict)
        previous = (json.loads(saved['response'] or 'null') or {}) if saved else {}
        if (result.get('algoStatus') not in ALGO_ACTIVE
                or any(result.get(key) != params[key] for key in
                       ('clientAlgoId', 'symbol', 'side', 'positionSide', 'workingType'))
                or result.get('orderType', result.get('type')) != params['type']
                or str(result.get('closePosition')).lower() != 'true'
                or number(result.get('triggerPrice', 0)) != number(params['triggerPrice'])
                or saved is None or saved['state'] in ALGO_TERMINAL
                or type(result.get('algoId')) is not int or result['algoId'] <= 0
                or ('algoId' in previous and broker_id(previous, 'algoId') != result['algoId'])
                or result.get('actualOrderId') not in (None, '', 0, '0')):
            raise ValueError('V2 koruma etkin veya planla eşleşir durumda değil.')

    def _record_reconciled_intent(self, cid, actual):
        # Keep identity and fill monotonic across restarts, without releasing
        # uncertainty on a live order. Called after ownership reconciliation.
        intent = self.store.intent(cid)
        state = actual['status']
        if state not in NORMAL_TERMINAL and intent['state'] in ('SUBMITTING','UNKNOWN'):
            state = intent['state']
        previous = json.loads(intent['response'] or 'null') or {}
        if (intent['state'] != state or 'orderId' not in previous
                or number(actual['executedQty']) > number(previous.get('executedQty', 0))):
            self.store.update(cid, state, raw_order(actual))

    def _fresh_restore_protection(self, session, index, proposal, terminal=None, *, absence_verified=False):
        """Atomically retain the prior identity and bind its successor before dispatch."""
        from uuid import uuid4
        from agentrader.shared.restore_fence import RestoreReviewRequired
        cid = proposal['params']['clientAlgoId']
        intent = intent_for(self.store, proposal)
        if terminal is None:
            if not absence_verified:
                self._require_absent(session, proposal)
            if intent is None and str(index) in session.get('restore_protection_ids', {}):
                return proposal
        else:
            self._verified_restore_terminal(proposal, terminal)
            conditional_child(self, terminal, terminal=True)
        if index == 0 and session.get('stop_transitions'):
            raise RestoreReviewRequired()
        nonce = uuid4().hex
        params = dict(proposal['params'], clientAlgoId=self._id(session, ['restore-protection', index, nonce]))
        replacement = dict(proposal, params=params)
        generations = session.setdefault('restore_protection_ids', {})
        session.setdefault('restore_retired_protections', []).append(
            dict(index=index, nonce=generations.get(str(index)), proposal=proposal))
        generations[str(index)] = nonce
        session['protections'][index] = replacement
        session['status'] = 'PROTECTION_REQUIRED'
        with transaction(self.store) as db:
            if terminal is not None:
                db.execute('UPDATE intents SET state=?,response=? WHERE client_id=?',
                           (terminal['algoStatus'], json.dumps(raw_order(terminal)), cid))
            db.execute('UPDATE managed_sessions SET body=? WHERE session_id=? AND active=1',
                       (json.dumps(session), session['id']))
        return replacement

    def _verified_restore_terminal(self, proposal, actual):
        from agentrader.shared.restore_fence import RestoreReviewRequired
        params = proposal['params']
        record = self.store.intent(params['clientAlgoId'])
        previous = (json.loads(record['response']) or {}) if record and record['response'] else {}
        if (record is None or record['path'] != proposal['path'] or json.loads(record['params']) != params or
                actual.get('algoStatus') not in ALGO_TERMINAL or
                type(actual.get('algoId')) is not int or actual['algoId'] <= 0 or
                ('algoId' in previous and broker_id(previous, 'algoId') != actual['algoId']) or
                any(actual.get(key) != params[key] for key in ('clientAlgoId','symbol','side','positionSide','workingType')) or
                actual.get('orderType', actual.get('type')) != params['type'] or
                number(actual.get('triggerPrice', 0)) != number(params['triggerPrice']) or
                str(actual.get('closePosition', False)).lower() != str(params.get('closePosition', False)).lower() or
                ('quantity' in params and number(actual.get('quantity', 0)) != number(params['quantity'])) or
                ('reduceOnly' in params and str(actual.get('reduceOnly')).lower() != params['reduceOnly'])):
            raise RestoreReviewRequired()

    def _stop_repair_not_sent(self, transition):
        if not transition.get('restore_nonce') or transition['state'] not in ('PREPARED', 'NOT_SENT'):
            return False
        return definitely_unsent(intent_for(self.store, transition['proposal'], observe_conflict=True))

    def _retire_unsubmitted_stop(self, session, proposal):
        self._require_absent(session, proposal)
        with transaction(self.store) as db:
            db.execute('INSERT INTO intents(client_id,path,params,state,response) VALUES (?,?,?,?,?)',
                       (proposal['params']['clientAlgoId'], proposal['path'], json.dumps(proposal['params']),
                        'REJECTED', json.dumps({'delivery_status': 'NOT_SENT', 'reason': 'PREPARED_WITHOUT_INTENT'})))

    def _restore_quantity_stop(self, s, amount, mark, algos, execute, *, retry=False, absent=()):
        from uuid import uuid4
        from agentrader.shared.mutation_deadline import MutationDeadline
        from agentrader.shared.restore_fence import RestoreReviewRequired, verified_recovery_request

        transitions = s['stop_transitions']
        current = transitions[-1]
        proposal = current['proposal']
        params = proposal['params']
        actual = algos.get(params['clientAlgoId'])
        if current['state'] in ('APPLIED', 'PROTECTION_LOST'):
            if current.get('previous_retained') or actual is None or actual.get('algoStatus') not in ALGO_TERMINAL:
                return None
            previous = actual
            previous_proposal = proposal
        elif current.get('restore_nonce') and current['state'] == 'PREPARED':
            previous_proposal = self._previous_stop(s, current)
            previous = algos[previous_proposal['params']['clientAlgoId']]
        else:
            raise RestoreReviewRequired()

        self._verified_restore_terminal(previous_proposal, previous)
        conditional_child(self, previous, terminal=True)
        if current['state'] == 'APPLIED':
            prior_intent = self.store.intent(previous['clientAlgoId'])
            if (s['status'] != 'PROTECTION_REQUIRED'
                    or prior_intent['state'] != previous['algoStatus']
                    or json.loads(prior_intent['response'] or 'null') != previous):
                s['status'] = 'PROTECTION_REQUIRED'
                with transaction(self.store) as db:
                    db.execute('UPDATE intents SET state=?,response=? WHERE client_id=?',
                               (previous['algoStatus'], json.dumps(raw_order(previous)), previous['clientAlgoId']))
                    db.execute('UPDATE managed_sessions SET body=? WHERE session_id=? AND active=1',
                               (json.dumps(s), s['id']))
        if not execute:
            return {'state':'PROTECTION_REQUIRED', 'session_id':s['id'], 'executed':False}
        self._scope(s)
        deadline = MutationDeadline(time.time() + self.limits.max_age_seconds)
        owned, normal_evidence = self._recovery_owned(s, algos)
        if not owned or owned != amount or number(params['quantity']) < abs(owned):
            raise RestoreReviewRequired()
        if (current['state'] == 'PREPARED' and not retry and number(params['quantity']) != abs(owned)
                and self.store.intent(params['clientAlgoId']) is None):
            self._retire_unsubmitted_stop(s, proposal)
            retry = True
        if retry or current['state'] in ('APPLIED', 'PROTECTION_LOST'):
            nonce = uuid4().hex
            replacement = dict(params, quantity=str(abs(owned)),
                               clientAlgoId=self._id(s, [current['reason'], len(transitions), nonce]))
            info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
            proposal = validate_order(replacement, info, s['plan']['position_mode'], 'REDUCE',
                                      mark['markPrice'], int(time.time()*1000) + getattr(self.x,'offset_ms',0))
            successor = dict(proposal=proposal, previous=previous_proposal['params']['clientAlgoId'],
                             state='PREPARED', reason=current['reason'], restore_nonce=nonce)
            if retry:
                current['state'] = 'NOT_SENT'
                successor['retry_of'] = params['clientAlgoId']
            current = successor
            transitions.append(current)
            self._save(s)
            params = proposal['params']
            actual = None
        if number(params['quantity']) != abs(owned):
            raise RestoreReviewRequired()
        with verified_recovery_request(self.store, 'POST', proposal['path'], params):
            if actual is None and self.store.intent(params['clientAlgoId']) is None:
                self._require_absent(s, proposal)
                self._post(s, proposal, deadline=deadline, recovery_amount=owned, absent=absent,
                           protection_evidence=algos, normal_evidence=normal_evidence, defer_budget=True)
            actual = self._read_order(proposal['path'], {'clientAlgoId':params['clientAlgoId']})
        return self._finish_quantity_transition(s, current, previous_proposal, previous, actual, algos, owned)

    def _cover_partial_entry(self, s, entry):
        """Secure the first owned fill before withdrawing an open LIMIT.

        A plan's close-all stop can cover subsequent fills too. Never wait
        for its acknowledgement to settle before withdrawing the entry.
        The ordinary reconciliation pass reads both identities afterwards.
        """
        if (entry['type'] != 'LIMIT' or not number(entry['executedQty'])
                or s['plan']['stop'] is None or s['status'] not in ('OPENING','PROTECTION_REQUIRED')
                or s['exits'] or s.get('stop_transitions') or s.get('sl_repair')
                or s.get('restore_protection_ids') or self.store.unresolved_account_command()):
            return
        stop = s['protections'][0]
        params = stop['params']
        if (params['type'] != 'STOP_MARKET' or str(params.get('closePosition')).lower() != 'true'
                or any(intent_for(self.store, p) is not None for p in s['protections'])
                or self._protection_journal(s).order(params['clientAlgoId'])):
            return
        normal = {}
        exposure = self._exposure(s, entry, {}, normal)
        if not exposure.available or exposure.reserved:
            return
        mark = self._read_strategy_mark(s)
        if self._exit_crossed(s, entry, s['plan']['stop'], mark.price):
            return
        self._protection_journal(s).classify(exposure.amount, {})
        try:
            self._post(s, stop, normal_evidence=normal, protection_evidence={},
                       defer_budget=True, owned_amount=exposure.amount, initial_protection=True)
        except ObservationChanged:
            current = self._entry(s)
            if (self.store.intent(params['clientAlgoId']) is not None
                    or number(current['executedQty']) <= number(entry['executedQty'])):
                raise
            # No dispatch. Continue with fresh entry, trades and position.
            return current
        except PreflightRejection as error:
            if error.reason != 'TRIGGER_WOULD_FIRE':
                raise
        except ExchangeError as error:
            # A lost stop reply is not evidence of absence. Continue only
            # through the existing identity-based observation path.
            saved = self.store.intent(params['clientAlgoId'])
            if error.delivery_status != 'UNKNOWN' or not saved or saved['state'] != 'UNKNOWN':
                raise

    def _request_withdrawal(self, s, path, params, *, allow_unsent=False, observe_unknown=True, entry_reason=None):
        """An ambiguous cancel never releases quantity. Callers must reobserve."""
        from agentrader.shared.mutation_deadline import MutationDeadlineExpired
        try:
            self._cancel(path, params, session=s, entry_reason=entry_reason)
        except ExchangeError as error:
            if isinstance(error, (SingleActionDenied, MutationDeadlineExpired)):
                raise
            if not ((observe_unknown and error.delivery_status == 'UNKNOWN')
                    or (allow_unsent and error.delivery_status == 'NOT_SENT')
                    or (error.code == -2011 and error.delivery_status == 'REJECTED')):
                raise

    def _manage(self, sid, execute=False, *, protection_only=False):
        from agentrader.shared.restore_fence import RestoreReviewRequired, review_required, verified_recovery_request
        from agentrader.shared.mutation_deadline import MutationDeadline
        restoring = review_required(self.store.path, self.store.db)
        s = self._session(sid)
        sync_for_reads(self.x)
        if not restoring and (original := s.get('sl_repair')) is not None:
            prior = intent_for(self.store, original, observe_conflict=True)
            if prior is not None and prior['state'] == 'UNKNOWN':
                self._sl_watch(s, delivery='UNKNOWN')
                params = original['params']
                try:
                    raw = self.x.get(original['path'], {'clientAlgoId': params['clientAlgoId']})
                except ExchangeError as error:
                    if error.code != -2013:
                        raise
                    raw = None
                observed = self._review_protection(s, original, raw)
                if observed is not None:
                    conditional_child(self, observed, terminal=observed['algoStatus'] in ALGO_TERMINAL)
                    self._protection_journal(s).reconcile_delivery(original, observed, only_pending=True)
                return self._sl_watch(s, delivery='UNKNOWN' if observed is None else None)
        saved_entry = self.store.intent(s['entry_id'])
        if saved_entry is None or saved_entry['state'] == 'REJECTED':
            if restoring:
                raise RestoreReviewRequired()
            if definitely_unsent(saved_entry):
                # Only this symbol's unused reservation is being released.
                start = time.monotonic()
                intent_for(self.store, s['prepared']['entry'])
                account_inventory(self.x, s['plan']['symbol'])
                if time.monotonic()-start > self.limits.max_age_seconds:
                    raise PreflightRejection('SNAPSHOT_STALE','Sembolün boş olduğu bilgisi eskidi.')
            else:
                self._snapshot(s['symbol'],s['id'])
            self.journal.register(s['entry_id'], sid, s['symbol'],
                                  s['prepared']['entry']['params']['side'], s['prepared']['quantity'])
            self.journal.observe(s['entry_id'], 'definitely-unsent', status='REJECTED',
                                 cumulative_filled='0', observed_ms=int(time.time()*1000))
            s.update(status='CLOSED', active=False)
            if s['prepared'].get('exposures'):
                self.book.close_session(s,flat_verified=True,orders_terminal=True)
            else:self._save(s)
            return {'state': self.service.show(s['plan_ref']['plan_id'], s['plan_ref']['version'])['state'],
                    'session_id': sid, 'executed': False, 'entry_rejected': True}
        details = {} if (not restoring and s['status'] in ('PROTECTED','MANAGING_WITHOUT_STOP')
                         and saved_entry['state'] in NORMAL_TERMINAL) else None
        entry = self._entry(s, details)
        if restoring and entry['status'] not in NORMAL_TERMINAL:
            recovery_deadline = MutationDeadline(time.time() + self.limits.max_age_seconds)
            self._owned(s, entry, {})
            if not execute:
                return {'state': 'ENTRY_CANCEL_REQUIRED', 'session_id': sid, 'executed': False}
            path = '/fapi/v1/order'
            if type(entry.get('orderId')) is not int or entry['orderId'] <= 0:
                raise RestoreReviewRequired()
            params = {'symbol': s['symbol'], 'orderId': entry['orderId']}
            with verified_recovery_request(self.store, 'DELETE', path, params):
                self._cancel(path, params, deadline=recovery_deadline, session=s)
            entry = self._entry(s)
            if entry['status'] not in NORMAL_TERMINAL or entry['orderId'] != params['orderId']:
                raise RestoreReviewRequired()
        if entry['status'] not in NORMAL_TERMINAL:
            from agentrader.bot.uncertainty import pending_entry_cancel
            pending_cancel = pending_entry_cancel(self.store, s, self.account_ref)
            if pending_cancel and not number(entry['executedQty']):
                return dict(state='ENTRY_CANCEL_PENDING', session_id=sid, executed=False)
            entry_reason = 'PARTIAL' if number(entry['executedQty']) else None
            gradual = (entry['status'] == 'PARTIALLY_FILLED' and not pending_cancel
                       and s['plan']['entry'].get('partial_fill') == 'KEEP'
                       and not (protection_only or s['exits'] or s.get('stop_transitions')
                                or s.get('sl_repair') or self.store.halt_reason()
                                or self.store.unresolved_account_command()))
            if entry_reason and not gradual and s['plan']['entry'].get('partial_fill') == 'KEEP':
                entry_reason = 'SAFETY'
            if entry['type'] == 'LIMIT' and (not number(entry['executedQty']) or gradual):
                row = self._scope(s)
                observed_mark = self._read_strategy_mark(s)
                mark, price = observed_mark.data, observed_mark.price
                sign = 1 if s['plan']['direction'] == 'LONG' else -1
                stop = s['plan']['stop']
                targets = s['plan']['targets']
                in_range = ((stop is None or sign*(price-number(stop)) > 0)
                            and (not targets or sign*(number(targets[-1]['price'])-price) > 0)
                            and not (gradual and self._growth_exit_due(s['plan'], price)))
                params=s['prepared']['entry']['params']
                if 'priceMatch' in params:in_range=in_range and price_in_scope(s['plan'],entry['price'])
                if params.get('timeInForce')=='GTD':
                    in_range=in_range and int(time.time()*1000)+getattr(self.x,'offset_ms',0)<params['goodTillDate']
                revoked = self.store.db.execute('SELECT 1 FROM control WHERE name=?',
                                                ('entry_revoked:'+s['entry_id'],)).fetchone()
                if not revoked:
                    try:
                        if guard_chart_entry(self.service, self.x, self.limits, s['plan']):
                            require_guardian(self.store.path,self.service.owner,self.x,self.limits)
                            fresh(mark, s['symbol'], int(time.time()*1000)+getattr(self.x, 'offset_ms', 0),
                                  self.limits.max_age_seconds)
                    except ValueError:
                        revoked = True
                        if execute:
                            with self.store.db:
                                self.store.db.execute('INSERT OR REPLACE INTO control VALUES (?,?)',
                                                      ('entry_revoked:'+s['entry_id'], 'true'))
                            self.store.event('chart_entry_source_revoked', {'session_id': sid})
                # The broker already owns this order. Only the plan window governs
                # its remaining lifetime. Initial submission still needs both proofs.
                if in_range and not revoked and self.service.entry_deadline(row, first=False).remaining() > 0:
                    if gradual:
                        return self._manage_growing_entry(s, entry, execute)
                    # Persisted entry owns the reserved budget; never place another entry.
                    self._owned(s, entry, {})
                    return {'state': 'ENTRY_PENDING', 'executed': execute, 'session_id': sid}
                entry_reason = 'OUT_OF_RANGE' if not in_range else 'REVOKED' if revoked else 'DEADLINE'
            if not execute:
                return {'state': 'ENTRY_CANCEL_REQUIRED', 'executed': False, 'session_id': sid}
            if not pending_cancel:
                limit = entry['type'] == 'LIMIT'
                try:
                    if not protection_only:
                        entry = self._cover_partial_entry(s, entry) or entry
                except (ValueError, ExchangeError):
                    # Never cancel a different broker order after a failed
                    # identity check. A terminal fill requires no withdrawal.
                    if limit and self._entry(s)['status'] not in NORMAL_TERMINAL:
                        self._request_withdrawal(s, '/fapi/v1/order',
                            {'symbol': s['symbol'], 'origClientOrderId': s['entry_id']}, allow_unsent=True)
                    raise
                if entry['status'] not in NORMAL_TERMINAL:
                    self._request_withdrawal(s, '/fapi/v1/order',
                        {'symbol': s['symbol'], 'origClientOrderId': s['entry_id']},
                        allow_unsent=limit, observe_unknown=limit, entry_reason=entry_reason)
                # A lost DELETE reply says nothing about the position. Re-read
                # the bound original order before deciding what needs protection.
                entry = self._entry(s)
            if entry['status'] not in NORMAL_TERMINAL:
                if s['prepared']['entry']['params']['type'] != 'LIMIT':
                    raise ValueError('V2 giriş kalanı terminal iptal bekliyor.')
                if not number(entry['executedQty']):
                    return dict(state='ENTRY_CANCEL_PENDING', session_id=sid, executed=False)
        return self._manage_exposure(s, entry, execute, restoring, protection_only,
                                     details=details if entry['status']=='FILLED' else None)

    @staticmethod
    def _growth_exit_due(plan, price):
        # A staged reduction or moving stop needs a stable entry quantity.
        sign = 1 if plan['direction'] == 'LONG' else -1
        trailing = plan['management'].get('trailing')
        if trailing and sign * (price - number(trailing['activation_price'])) >= 0:
            return True
        return bool(plan['targets'] and sign * (price - number(plan['targets'][0]['price'])) >= 0)

    def _withdraw_remainder(self, s, reason):
        self._request_withdrawal(s, '/fapi/v1/order',
            {'symbol': s['symbol'], 'origClientOrderId': s['entry_id']},
            allow_unsent=True, entry_reason=reason)

    def _manage_growing_entry(self, s, entry, execute):
        # Reconcile the full cumulative lot on every turn. The existing close-all
        # protections follow exposure without placing a new stop on every fill.
        from agentrader.shared.execution_owner import ExecutionAuthorityDenied
        from agentrader.shared.restore_fence import RestoreReviewRequired
        try:
            try:
                result = self._manage_exposure(s, entry, execute, False, False, growing=True)
            except (ObservationChanged, MarketDataDeferred):
                # A fill can advance between checking the lot and sending a stop.
                # Rebuild evidence once, never replay a protection POST directly.
                current = self._entry(s)
                if number(current['executedQty']) <= number(entry['executedQty']):
                    raise
                if current['status'] not in NORMAL_TERMINAL | {'PARTIALLY_FILLED'}:
                    raise
                result = self._manage_exposure(s, current, execute, False, False,
                                                growing=current['status'] == 'PARTIALLY_FILLED')
        except (ExecutionAuthorityDenied, RestoreReviewRequired, SingleActionDenied):
            raise
        except (ValueError, ExchangeError):
            if execute and self._entry(s)['status'] == 'PARTIALLY_FILLED':
                self._withdraw_remainder(s, 'SAFETY')
            raise
        if (execute and result['state'] not in ('MANAGING', 'ENTRY_CANCEL_PENDING')
                and self._entry(s)['status'] == 'PARTIALLY_FILLED'):
            self._withdraw_remainder(s, 'SAFETY')
        return result

    def _manage_exposure(self, s, entry, execute, restoring, protection_only, *, growing=False, details=None):
        from agentrader.shared.restore_fence import RestoreReviewRequired, verified_recovery_request
        from agentrader.shared.mutation_deadline import MutationDeadline, MutationDeadlineExpired
        from agentrader.shared.transport import RequestBudgetExpired
        sid = s['id']
        algos = {}
        transitions = s.get('stop_transitions', [])
        unsent_repairs = set()
        for transition in transitions:
            if self._stop_repair_not_sent(transition):
                proposal = transition['proposal']
                self._require_absent(s, proposal)
                unsent_repairs.add(proposal['params']['clientAlgoId'])
            elif transition['state'] == 'NOT_SENT':
                raise RestoreReviewRequired()
        retired = [item['proposal'] for item in s.get('restore_retired_protections', [])]
        all_protections = s['protections'] + retired + [t['proposal'] for t in transitions]
        restore_protections = s['protections'] + retired
        absent_protections = []
        failed_sl = None
        from agentrader.bot.native_trailing import session_proposals,read as read_native
        all_protections+=session_proposals(self.store,s,self.account_ref,self.service.owner)
        for proposal in all_protections:
            cid = proposal['params']['clientAlgoId']
            if cid in unsent_repairs:
                continue
            base_sl = proposal['params']['type'] == 'STOP_MARKET' and proposal in s['protections']
            observe_sl = base_sl and not restoring
            saved = intent_for(self.store, proposal, observe_conflict=True)
            if base_sl and s.get('sl_repair') and (saved is None or definitely_unsent(saved)):
                failed_sl = proposal
                continue
            if proposal in restore_protections:
                if definitely_unsent(saved):
                    if restoring or proposal not in retired:
                        self._require_absent(s, proposal, symbol_scoped=not restoring)
                        absent_protections.append(proposal)
                    # Retired no-send identities remain checked in the fresh account
                    # listing by _owned and the scoped listing at first dispatch.
                    continue
                if saved is None and self._protection_journal(s).order(cid):
                    if restoring:
                        raise RestoreReviewRequired()
                    return self._sl_watch(s, delivery='UNKNOWN')
                replaced = s.get('restore_protection_ids', {})
                replacement = any(proposal is base and str(index) in replaced
                                  for index, base in enumerate(s['protections']))
                if saved is None and (restoring or proposal in retired or replacement):
                    self._require_absent(s, proposal, symbol_scoped=not restoring)
                    absent_protections.append(proposal)
            if saved:
                before = json.loads(saved['response'] or 'null') or {}
                rejected = saved['state'] == 'REJECTED' and 'algoId' not in before
                pending_sl = observe_sl and (s['status'] == 'CRITICAL_UNPROTECTED'
                                             or saved['state'] in ('REJECTED', 'UNKNOWN', 'SUBMITTING'))
                if rejected and not base_sl:
                    raise ValueError('V2 koruma reddedilmiş; otomatik yeniden gönderilmez.')
                try:
                    if proposal['params']['type'] == 'TRAILING_STOP_MARKET':
                        journal = self._protection_journal(s)
                        algos[cid] = read_native(self.x, self.store, proposal['params'], journal=journal,
                                                 observe_listing=journal.order(cid).get('child_pending', False))
                    else:
                        algos[cid] = (details[cid]() if details and cid in details else
                                      self.x.get('/fapi/v1/algoOrder', {'clientAlgoId': cid}))
                except ExchangeError as exc:
                    if exc.code != -2013:
                        raise
                    try:
                        self._review_protection(s, proposal, None)
                    except ValueError as conflict:
                        if restoring:
                            raise exc from conflict
                        raise
                    if not pending_sl:
                        raise
                    failed_sl = proposal
                    self._sl_watch(s)
                    continue
                if proposal['params']['type']=='TRAILING_STOP_MARKET':
                    from agentrader.bot.native_trailing import observe_child
                    observe_child(self.store,s['id'],algos[cid])
                params = proposal['params']
                result = algos[cid]
                if params['type'] != 'TRAILING_STOP_MARKET':
                    if (not restoring and saved['state'] in ALGO_ACTIVE
                            and result.get('algoStatus') in ALGO_ACTIVE and not pending_sl
                            and proposal not in retired):
                        # _owned pairs each active detail with the same account listing.
                        result = self._protection_journal(s).observe(proposal, result, None)
                    else:
                        result = self._review_protection(s, proposal, result)
                    algos[cid] = result
                if (base_sl and restoring and result.get('algoStatus') not in ALGO_ACTIVE
                        and (rejected or s['status'] == 'CRITICAL_UNPROTECTED' or s.get('sl_repair'))):
                    self._sl_watch(s)
                    raise RestoreReviewRequired()
                if rejected:
                    self.store.update(cid, 'UNKNOWN', before | {'broker_observed': True})
                    saved = self.store.intent(cid)
                if (observe_sl and (s.get('sl_repair') or not settled_protection(self._protection_journal(s).order(cid) or {}))
                        and (result.get('algoStatus') == 'REJECTED'
                        or (pending_sl or s.get('sl_repair')) and result.get('algoStatus') not in ALGO_ACTIVE)):
                    self._sl_watch(s)
                    failed_sl = proposal
                if proposal in restore_protections and (
                        restoring or proposal in retired or pending_sl or saved['state'] in ('SUBMITTING', 'UNKNOWN')):
                    self._verify_current_protection(proposal, result, retired=proposal in retired)
        if transitions and transitions[-1].get('restore_nonce'):
            proposal = transitions[-1]['proposal']
            cid = proposal['params']['clientAlgoId']
            if self.store.intent(cid) is None:
                self._require_absent(s, proposal)
                absent_protections.append(proposal)
        if transitions:
            transition = transitions[-1]
            watched = [transition['proposal']]
            if transition['state'] in ('PREPARED', 'VERIFIED'):
                watched.append(self._previous_stop(s, transition))
            for proposal in watched:
                actual = algos.get(proposal['params']['clientAlgoId'])
                if actual is None:
                    continue
                if actual.get('algoStatus') in ALGO_TERMINAL:
                    self._verified_restore_terminal(proposal, actual)
                    conditional_child(self, actual, terminal=True)
                elif actual.get('algoStatus') not in ALGO_ACTIVE:
                    raise ValueError('Bekleyen stop tetiklenmesi veya teslimatı henüz uzlaştırılmadı.')
                elif proposal == transition['proposal']:
                    self._verify_active_quantity_stop(proposal, actual)
        sl_blocked = []
        def waiting_for_exit():
            self._protection_journal(s).classify(None)
            return dict(state='EXIT_DELIVERY_PENDING', session_id=sid, executed=False,
                        reconciliation_pending=True, automatic_resend=False)

        try:
            exit_orders, absent_exits = self._exit_orders(s, sl_blocked)
        except ExitObservationPending:
            return waiting_for_exit()
        observed_orders = {}
        native_listing = []
        native_failures = [] if not execute and not restoring else None
        strategy_marks = [] if not restoring and entry['status']=='FILLED' else None
        exposure = self._exposure(s, entry, algos, observed_orders, exit_orders=exit_orders,
                                  focused=self.focused_monitor and not (restoring or growing or protection_only),
                                  recovering=restoring, native_listing=native_listing,
                                  native_failures=native_failures, strategy_marks=strategy_marks)
        amount = exposure.amount

        def stop_growth(reason):
            if execute:
                self._withdraw_remainder(s, reason)
            return dict(state='ENTRY_CANCEL_PENDING' if execute else 'ENTRY_CANCEL_REQUIRED',
                        session_id=sid, executed=False, net_position_amount=str(amount))

        if growing and (abs(amount) != number(entry['executedQty']) or exposure.reserved
                        or exposure.reduction_blocker or failed_sl is not None
                        or any(a['algoStatus'] not in ALGO_ACTIVE for a in algos.values())):
            return stop_growth('SAFETY')

        def closing_status(current, info=None, *, failure=None):
            from agentrader.bot.close_status import close_status, pending_close_order

            if info is None:
                info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
            orders = [pending_close_order(self.store,cid,order['status']) for cid,order in observed_orders.items()
                      if cid != s['entry_id'] and order['status'] not in NORMAL_TERMINAL]
            listed = native_listing
            if failure is None:
                try:
                    listed = self._close_protection_listing(s, algos)
                except ProtectionEvidenceError as error:
                    if execute:
                        raise
                    failure = error
                    listed = None
            status = close_status(s,s['prepared']['entry']['params']['positionSide'],current,info,
                                  algos,self.book.state(sid),orders,store=self.store,
                                  open_algos=listed, owner=self.service.owner, failure=failure,
                                  exposure=exposure)
            report = {'state':'EXIT_REQUIRED','session_id':sid,'executed':False,'close_status':[status],
                      'net_position_amount':str(current), 'reconciliation_pending':native_child_identity_pending(algos)}
            if failure:
                report['service_stopped'] = True
            return report

        if native_failures:
            protection_failure = native_failures[0]
            if not amount:
                raise protection_failure
            mark = self.x.get('/fapi/v1/premiumIndex', {'symbol': s['symbol']})
            fresh(mark, s['symbol'], int(time.time()*1000)+getattr(self.x,'offset_ms',0), self.limits.max_age_seconds)
            stop = next((t['proposal']['params']['triggerPrice'] for t in reversed(transitions)
                         if t['state'] in ('VERIFIED', 'APPLIED', 'PROTECTION_LOST')), s['plan']['stop'])
            if self._exit_crossed(s, entry, stop, number(mark['markPrice'])):
                return closing_status(amount, failure=protection_failure)
            raise protection_failure
        for cid, actual in exit_orders.items():
            if restoring and actual['status'] not in NORMAL_TERMINAL:
                raise RestoreReviewRequired()
            self._record_reconciled_intent(cid, actual)
        for proposal in restore_protections:
            cid = proposal['params']['clientAlgoId']
            if cid in algos:
                self._protection_journal(s).reconcile_delivery(proposal, algos[cid], only_pending=True)
        if sl_blocked and (amount or any(status in ('NEW', 'PARTIALLY_FILLED', 'PENDING_CANCEL', 'UNKNOWN')
                                        for status in sl_blocked)):
            return self._sl_watch(s, amount=amount)
        if s.get('sl_repair') and failed_sl is None:
            require_absent_after_sync_reject(self._protection_journal(s), self.x, s['sl_repair'])
        if failed_sl is not None and not amount and failed_sl['params']['clientAlgoId'] not in algos:
            try:
                require_absent_after_sync_reject(self._protection_journal(s), self.x, s.get('sl_repair', failed_sl))
            except (ValueError, ExchangeError):
                return self._sl_watch(s, amount=amount)
        self._protection_journal(s).classify(amount, algos)
        if not restoring:
            self._reconcile_applied_stop_cancellations(s, algos)
        if exposure.awaiting_entry:
            return dict(state='ENTRY_CANCEL_PENDING', session_id=sid, executed=False, net_position_amount='0')
        if amount == 0:
            def cleanup_pending():
                return dict(state='CLEANUP_REQUIRED', session_id=sid, executed=False,
                            net_position_amount='0', reconciliation_pending=True, automatic_resend=False)

            pending_orders = [cid for cid, actual in observed_orders.items() if actual['status'] not in NORMAL_TERMINAL]
            if not pending_orders and transitions and transitions[-1]['state'] in ('PREPARED', 'VERIFIED') and execute and not restoring:
                pending = transitions[-1]
                predecessor = self._previous_stop(s, pending)
                previous = algos.get(pending['previous'], {})
                actual = algos.get(pending['proposal']['params']['clientAlgoId'], {})
                if previous.get('algoStatus') in ALGO_TERMINAL and actual.get('algoStatus') in ALGO_TERMINAL:
                    return self._finish_quantity_transition(s, pending, predecessor, previous, actual, algos, amount)
            if restoring:
                execute = False  # No cancellation of a restored protective order.
            for proposal in all_protections:
                params = proposal['params']
                algo = algos.get(params['clientAlgoId'])
                if algo is not None and params['type'] != 'TRAILING_STOP_MARKET':
                    conditional_child(self, algo, terminal=True)
            for cid in pending_orders:
                intent = self.store.intent(cid)
                if execute and intent and intent['state'] not in ('UNKNOWN','SUBMITTING'):
                    self._request_withdrawal(s, '/fapi/v1/order', {'symbol':s['symbol'],'origClientOrderId':cid})
            if pending_orders:
                # Only a new, fully bound observation can release the lot.
                return cleanup_pending()
            for cid, algo in algos.items():
                if algo.get('algoStatus') not in ALGO_TERMINAL:
                    if not execute:
                        return {'state': 'CLEANUP_REQUIRED', 'executed': False, 'session_id': sid}
                    try:
                        self._request_withdrawal(s, '/fapi/v1/algoOrder', {'clientAlgoId': cid})
                        current = self.x.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
                    except (RequestBudgetExpired, LocalRateLimit, MutationDeadlineExpired) as error:
                        if error.delivery_status not in ('NOT_SENT','READ_FAILED'):raise
                        return cleanup_pending()
                    proposal = next(p for p in all_protections if p['params']['clientAlgoId'] == cid)
                    self._protection_journal(s).observe(proposal, current, None)
                    if isinstance(algo, OrderEvidence):
                        current = OrderEvidence(current, algo=True)
                    if current.get('algoStatus') not in ALGO_TERMINAL:
                        return cleanup_pending()
                    if any(current.get(k) != algo.get(k) for k in ('clientAlgoId', 'algoId', 'symbol', 'side', 'positionSide')):
                        raise ValueError('V2 koruma iptali emir kimliğiyle uyuşmuyor.')
                    algos[cid] = current
            for proposal in all_protections:
                if proposal['params']['type']!='TRAILING_STOP_MARKET':continue
                current=read_native(self.x,self.store,proposal['params'], journal=self._protection_journal(s))
                child=current['child']
                if child is not None and child['status'] not in NORMAL_TERMINAL:
                    if not execute:return {'state':'CLEANUP_REQUIRED','session_id':sid,'executed':False}
                    self._cancel('/fapi/v1/order',{'symbol':s['symbol'],'orderId':child['orderId']}, session=s)
                    current=read_native(self.x,self.store,proposal['params'], journal=self._protection_journal(s))
                    if current['child']['status'] not in NORMAL_TERMINAL:
                        raise ValueError('Trailing alt emir terminal değil; risk rezervi korunuyor.')
                if current['algoStatus'] not in ALGO_TERMINAL:raise ValueError('Trailing parent terminal değil.')
            # Re-read after cancellations to detect late fills before closing state.
            verified_trades=[]
            try:
                remaining = self._owned(s, self._entry(s), algos, verified_trades=verified_trades)
            except (RequestBudgetExpired, LocalRateLimit) as error:
                if error.delivery_status not in ('READ_FAILED','NOT_SENT'):raise
                return cleanup_pending()
            if remaining != 0:
                raise ValueError('V2 temizleme sırasında pozisyon değişti.')
            if any(order.get('child_pending') for order in self._protection_journal(s).read()[1]['orders'].values()):
                raise PendingTradeHistory('Koşullu alt emir henüz uzlaştırılmadı; risk rezervi korunuyor.')
            record_closed_trade_proof(s,verified_trades)
            s.update(status='CLOSED', active=False)
            if s['prepared'].get('exposures'):
                with transaction(self.store) as db:
                    for proposal in all_protections:
                        cid = proposal['params']['clientAlgoId']
                        actual = algos.get(cid)
                        if actual is not None and actual['algoStatus'] in ALGO_TERMINAL:
                            intent = intent_for(self.store, proposal)
                            body = json.dumps([proposal['path'], {'clientAlgoId': cid}], sort_keys=True)
                            if db.execute("""SELECT 1 FROM v2_cancellations WHERE command_id=?
                                          AND state IN ('ACKNOWLEDGED','UNKNOWN','SUBMITTING')""",
                                          (digest(body),)).fetchone():
                                self._record_stop_cancellation(db, proposal, actual)
                            elif intent and intent['state'] == 'NEW':
                                self.store.update(cid, actual['algoStatus'], raw_order(actual), transaction=db)
                    self.book.close_session(s,flat_verified=True,orders_terminal=True,_db=db)
            else:self._save(s)
            state = self.service.show(s['plan_ref']['plan_id'], s['plan_ref']['version'])['state']
            return {'state': state, 'executed': execute, 'session_id': sid}
        observed_mark = self._strategy_mark(s, strategy_marks[0]()) if strategy_marks else self._read_strategy_mark(s)
        if failed_sl is not None:
            return self._sl_recovery_action(s, amount, observed_mark, algos, observed_orders,
                                            failed_sl, absent_exits, execute)
        mark, price = observed_mark.data, observed_mark.price
        now_ms = int(time.time()*1000)+getattr(self.x, 'offset_ms', 0)
        sign = 1 if s['plan']['direction'] == 'LONG' else -1
        applied = [t for t in transitions if t['state'] in ('VERIFIED', 'APPLIED', 'PROTECTION_LOST')]
        pending = transitions[-1] if transitions else None
        retry_stop = pending is not None and pending['proposal']['params']['clientAlgoId'] in unsent_repairs
        effective_stop = applied[-1]['proposal']['params']['triggerPrice'] if applied else s['plan']['stop']
        if growing and (self._exit_crossed(s, entry, effective_stop, price)
                        or self._growth_exit_due(s['plan'], price)):
            return stop_growth('OUT_OF_RANGE')
        if self._exit_crossed(s, entry, effective_stop, price):
            if self.store.unresolved_account_command() or exposure.reduction_blocker:
                return closing_status(amount)
            if restoring:
                if (execute and s['plan']['position_mode'] == 'one-way' and pending
                        and pending.get('restore_nonce') and pending['state'] == 'PREPARED' and not retry_stop):
                    candidate = pending['proposal']
                    cid = candidate['params']['clientAlgoId']
                    predecessor = self._previous_stop(s, pending)
                    previous = algos[predecessor['params']['clientAlgoId']]
                    self._verified_restore_terminal(predecessor, previous)
                    conditional_child(self, previous, terminal=True)
                    if self.store.intent(cid) is None:
                        self._retire_unsubmitted_stop(s, candidate)
                        retry_stop = True
                    else:
                        actual = algos[cid]
                        if actual['algoStatus'] not in ALGO_TERMINAL:
                            return closing_status(amount)
                        self._finish_quantity_transition(s, pending, predecessor, previous, actual, algos, amount)
                # An already filled staged target must not prevent an owned
                # reduce-only exit after a moved stop has been lost.
                observed_exits = [p for p in s['exits'] if p['params']['newClientOrderId'] in exit_orders]
                eligible = not observed_exits or any('stage_index' not in p for p in observed_exits)
                if (not eligible and transitions
                        and (pending['state'] in ('APPLIED', 'PROTECTION_LOST') or retry_stop)):
                    stop = self._previous_stop(s, pending) if retry_stop else pending['proposal']
                    actual = algos.get(stop['params']['clientAlgoId'], {})
                    if actual.get('algoStatus') in ALGO_TERMINAL:
                        self._verified_restore_terminal(stop, actual)
                        conditional_child(self, actual, terminal=True)
                        eligible = True
                if s['plan']['position_mode'] != 'one-way' or not eligible:
                    return closing_status(amount)
            if not execute:
                return closing_status(amount)
            # Live reductions already serve this exit. Keep their remaining
            # quantity reserved and withdraw them only during flat cleanup.
            recovering_exit = restoring or retry_stop or bool(absent_exits)
            recovery_deadline = (MutationDeadline(time.time() + self.limits.max_age_seconds)
                                 if recovering_exit else None)
            if recovering_exit:
                amount, observed_orders = self._recovery_owned(s, algos)
                exposure = SingleExposure.observed(amount, entry, observed_orders, algos)
            if amount == 0:
                return {'state': 'CLEANUP_REQUIRED', 'session_id': sid, 'executed': True}
            info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
            report = closing_status(amount,info)
            lot = report['close_status'][0]
            if lot['blocker']:
                return report
            params = {'symbol': s['symbol'], 'side': 'SELL' if sign == 1 else 'BUY',
                      'positionSide': s['prepared']['entry']['params']['positionSide'],
                      'type': 'MARKET', 'quantity': lot['next_quantity'],
                      'newClientOrderId': self._id(s, 'close-'+str(len(s['exits'])))}
            if s['plan']['position_mode'] == 'one-way':
                params['reduceOnly'] = 'true'
            if restoring:
                from uuid import uuid4
                params['newClientOrderId'] = self._id(s, ['restore-close', uuid4().hex])
            proposal = validate_order(params, info, s['plan']['position_mode'], 'REDUCE', price, now_ms)
            if restoring and pending:
                proposal['stop_client_id'] = pending['proposal']['params']['clientAlgoId']
            if recovering_exit:
                s['exits'].append(proposal)
                if restoring and not any(order.get('algoStatus') in ALGO_ACTIVE
                        and order.get('orderType', order.get('type')) == 'STOP_MARKET' for order in algos.values()):
                    s['status'] = 'PROTECTION_REQUIRED'
                self._save(s)
            permission = (verified_recovery_request(self.store, 'POST', proposal['path'], proposal['params'])
                          if restoring else nullcontext())
            with permission:
                if recovering_exit:
                    self._require_absent(s, proposal)
                try:
                    self._post(s, proposal, deadline=recovery_deadline, draft_exit=not recovering_exit,
                               protection_evidence=algos, normal_evidence=observed_orders,
                               recovery_amount=amount if recovering_exit else None,
                               absent=absent_exits + absent_protections,
                               exit_check=(entry, effective_stop) if recovering_exit or exposure.entry_open or exposure.reserved else None,
                               defer_budget=True, owned_amount=amount, reduction_limit=exposure.available)
                except ObservationChanged:
                    if recovering_exit or proposal in s['exits']:
                        raise
                    # Only a fresh, bound fill can explain a changed snapshot.
                    fresh_orders = {}
                    current = self._exposure(s, self._entry(s), algos, fresh_orders)
                    if not any(number(fresh_orders[cid]['executedQty']) > number(row['executedQty'])
                               for cid, row in observed_orders.items() if cid in fresh_orders):
                        raise
                    exposure, observed_orders = current, fresh_orders
                    return closing_status(current.amount)
                except ExchangeError as error:
                    if isinstance(error, MarketDataDeferred) and not recovering_exit and proposal not in s['exits']:
                        return dict(state=error.reason, session_id=sid, executed=False, automatic_resend=False)
                    if (restoring or error.delivery_status != 'UNKNOWN' or
                            (self.store.intent(params['newClientOrderId']) or {}).get('state') != 'UNKNOWN'):
                        raise
                    return waiting_for_exit()
            return {'state': 'EXIT_SUBMITTED', 'session_id': sid, 'executed': True}
        missing = []
        renewals = []
        for index, proposal in enumerate(s['protections']):
            if proposal['params']['type'] == 'STOP_MARKET' and applied:
                if pending['state'] in ('APPLIED', 'PROTECTION_LOST') or pending.get('restore_nonce'):
                    repair_absent = absent_exits + [p for p in absent_protections if p != pending['proposal']]
                    repaired = self._restore_quantity_stop(s, amount, mark, algos, execute,
                                                           retry=retry_stop, absent=repair_absent)
                    if repaired is not None:
                        return repaired
                if pending['state'] == 'APPLIED':
                    self._verify_active_quantity_stop(pending['proposal'], algos[pending['proposal']['params']['clientAlgoId']])
                elif restoring:
                    raise RestoreReviewRequired()
                else:
                    info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
                    return self._move_quantity_stop(s, entry, amount, mark, algos, execute,
                            number(pending['proposal']['params']['triggerPrice']), info, pending.get('reason', 'break-even'))
                continue
            cid = proposal['params']['clientAlgoId']
            result = algos.get(cid)
            # Fixed sales reserve exit capacity, never close-all coverage.
            terminal = None
            if result is not None and result.get('algoStatus') in ALGO_TERMINAL:
                if restoring or (not exposure.reduction_blocker and not s.get('sl_repair')
                                 and settled_protection(self._protection_journal(s).order(cid) or {})):
                    terminal = result
            if result is None or terminal is not None:
                if execute:
                    recovering_protection = restoring or terminal is not None or proposal in absent_protections
                    if recovering_protection:
                        recovery_deadline = MutationDeadline(time.time() + self.limits.max_age_seconds)
                        absence_verified = proposal in absent_protections
                        if not restoring:
                            # Use the ownership views from this turn; _post refreshes
                            # order evidence and rechecks the amount before submission.
                            if self.store.unresolved_account_command() or exposure.reduction_blocker:
                                raise RestoreReviewRequired()
                            normal_evidence = observed_orders
                        else:
                            owned, normal_evidence = self._recovery_owned(s, algos)
                            if owned != amount:
                                raise RestoreReviewRequired()
                        prior = proposal
                        proposal = self._fresh_restore_protection(s, index, prior, terminal, absence_verified=absence_verified)
                        params = proposal['params']
                        cid = params['clientAlgoId']
                        if prior == proposal and prior in absent_protections:
                            absent_protections.remove(prior)
                        permission = (verified_recovery_request(self.store, 'POST', proposal['path'], params)
                                      if restoring else nullcontext())
                        with permission:
                            absent = absent_exits + absent_protections
                            if not absence_verified or proposal != prior:
                                if not restoring and params['type'] == 'TAKE_PROFIT_MARKET':
                                    absent.append(proposal)
                                else:
                                    self._require_absent(s, proposal, symbol_scoped=not restoring)
                            self._post(s, proposal, deadline=recovery_deadline, recovery_amount=amount,
                                       protection_evidence=algos, normal_evidence=normal_evidence,
                                       absent=absent, defer_budget=True, initial_protection=not restoring)
                    else:
                        # Reuse this turn's ownership evidence. _post rechecks the
                        # orders (including a newly verified SL) and current position.
                        try:
                            self._post(s, proposal, normal_evidence=observed_orders, protection_evidence=algos,
                                       defer_budget=True, owned_amount=amount, initial_protection=True)
                        except ProtectionBudgetDeferred:
                            from agentrader.bot.uncertainty import uncertain_financial

                            if proposal['params']['type']=='STOP_MARKET' or uncertain_financial(self.store):
                                raise
                            # SL is verified and this TP definitely did not dispatch.
                            return {'state': 'MONITOR_BUDGET_DEFERRED', 'session_id': sid,
                                    'executed': True, 'automatic_resend': False}
                    # A successful HTTP POST is not proof of an active protection.
                    try:
                        try:
                            observed = self.x.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
                        except ExchangeError as exc:
                            if (exc.code != -2013 or exc.http_status != 400
                                    or exc.delivery_status != 'READ_FAILED'):
                                raise
                            order = self._protection_journal(s).order(cid)
                            if (order.get('delivery') != 'ACKNOWLEDGED' or not order.get('algo_id')
                                    or order.get('ever_active') or order.get('unresolved')):
                                raise
                            # The exchange acknowledged this identity before its first
                            # detail became visible. Only repeat the read, once.
                            observed = self.x.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
                        result = self._review_protection(s, proposal, observed)
                    except RequestBudgetExpired:
                        # The POST outcome is saved. The next turn queries this identity.
                        return {'state': 'MONITOR_BUDGET_DEFERRED', 'session_id': sid,
                                'executed': True, 'automatic_resend': False}
                    algos[cid] = result
                    self._protection_journal(s).classify(amount, algos)
                else:
                    if terminal is not None and not restoring:
                        renewals.append(cid)
                    else:
                        missing.append(cid)
                    continue
            self._verify_close_protection(proposal, result)
        if missing or renewals:
            # A paused session may resume monitoring only for reconciled predecessors.
            state = 'PROTECTION_REQUIRED' if missing else 'PROTECTION_RENEWAL_REQUIRED'
            return dict(state=state, missing=missing + renewals, executed=False, session_id=sid)
        status = self._protection_journal(s).classify(amount, algos)
        expected = 'PROTECTED' if s['plan']['stop'] is not None else 'MANAGING_WITHOUT_STOP'
        if status != expected:
            if s['plan']['stop'] is None:
                raise ValueError('SINGLE koruma veya alt emir teslimatı uzlaştırılmalı.')
            return self._sl_watch(s, amount=amount)
        s['status'] = status
        label = 'protected' if status == 'PROTECTED' else 'without_stop'
        self._save(s)

        def managing():
            report = {'state': 'MANAGING', 'status': label, 'executed': execute, 'session_id': sid,
                      'quantity': str(abs(amount)), 'net_position_amount': str(amount),
                      'protections_verified': len(s['protections'])}
            if exposure.reserved:
                report['close_status'] = closing_status(amount)['close_status']
            return report

        if restoring or protection_only or exposure.entry_open:
            return managing()
        if (status == 'PROTECTED' and entry['type'] == 'LIMIT' and s['prepared'].get('exposures')
                and entry['status'] in ('CANCELED','EXPIRED','EXPIRED_IN_MATCH')
                and 0 < number(entry['executedQty']) < number(entry['origQty']) == number(s['prepared']['quantity'])):
            self.book.cap_single_terminal(s,entry)
        self.service.outcome(s['plan_ref']['plan_id'], s['plan_ref']['version'], 'MANAGING')
        if transitions and transitions[-1]['state'] != 'APPLIED':
            pending = transitions[-1]
            info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
            return self._move_quantity_stop(s, entry, amount, mark, algos, execute,
                    number(pending['proposal']['params']['triggerPrice']), info, pending.get('reason', 'break-even'))
        return self._manage_targets(s, entry, mark, algos, execute, exposure, observed_orders) or managing()
