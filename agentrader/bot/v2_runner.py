"""Authorized, restartable v2 SINGLE market entry and exchange-held protection.

Supports bounded SINGLE market/limit entries, staged targets and break-even stops.
Every POST identity is reserved before delivery. Lost responses are queried only.
Caller holds execution_lock. Nothing in this module enables live trading.
"""
from agentrader.bot.history import (TERMINAL_ORDER_STATES, checked_session_trades, conditional_child, native_child_identity_pending,
                                   record_closed_trade_proof, save_trade_checkpoints)
import hashlib
import json
import time
from contextlib import contextmanager, nullcontext

from agentrader.shared.exchange import ExchangeError
from agentrader.shared.errors import MarketDataDeferred
from agentrader.bot.strategy_market import EntryPriceDeferred, StrategyMark, record_mark
from agentrader.bot.order_journal import OrderJournal
from agentrader.bot.order_revisions import effective_params
from agentrader.bot.order_rules import validate_order
from agentrader.bot.order_send_guard import validate_before_send
from agentrader.bot.plans import digest, timestamp, transaction
from agentrader.bot.risk import number
from agentrader.bot.portfolio import Exposure
from agentrader.bot.reservations import ReservationBook
from agentrader.bot.management import split_targets
from agentrader.bot.lot_rules import market_close_quantity, order_lots, round_price
from agentrader.bot.v2_preflight import collect_flat_snapshot, prepare_single, fresh,read_many
from agentrader.integration.chart_execution import guard_chart_entry
from agentrader.bot.recovery_guardian import require_guardian
from agentrader.bot.entry_options import apply_options,price_in_scope
from agentrader.bot.single_recovery import (OrderEvidence, ProtectionBudgetDeferred, broker_id, raw_order, definitely_unsent, intent_for, refresh_normal_views,
                                            refresh_protection_views, require_absent, verify_normal_views,
                                            verify_protection_views)

NORMAL_TERMINAL = TERMINAL_ORDER_STATES
ALGO_ACTIVE = {'NEW'}
ALGO_TERMINAL = {'CANCELED', 'FINISHED', 'REJECTED', 'EXPIRED'}


class V2Runner:
    def __init__(self, service, exchange, limits):
        self.service, self.x, self.limits = service, exchange, limits
        self.store = service.store
        self.journal = OrderJournal(self.store)
        self.account_ref = hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
        self.book=ReservationBook(self.store,self.account_ref)
        self.store.db.execute('''CREATE TABLE IF NOT EXISTS v2_cancellations (
            command_id TEXT PRIMARY KEY, body TEXT NOT NULL, state TEXT NOT NULL)''')

    def _save(self, session):
        self.store.save_session(session)

    @contextmanager
    def _claim_opening(self, row, sid, prepared, snapshot):
        """Reserve and claim in the same transaction as the initial session."""
        plan_id, version = row['plan_id'], row['version']
        # Preserve plan expiry synchronization even if the opening attempt rolls back.
        self.service.show(plan_id, version)

        def verify_plan(_db, claimed, _entry_id):
            if claimed['digest'] != row['digest'] or claimed['owner'] != self.service.owner:
                raise ValueError('Açılış öncesi plan kimliği değişti.')

        with transaction(self.store) as db:
            self.book.reserve(sid, self.service.owner, row['digest'],
                              [Exposure(**e) for e in prepared['exposures']], snapshot, self.limits, _db=db)
            entry_id = self.service.claim(plan_id, version, sid, _db=db, _on_claim=verify_plan)
            yield db, entry_id

    def _id(self, session, role):
        return 'agt-v2-' + digest([session['id'], role])[:27]

    def _collect_snapshot(self,symbol,**options):
        return collect_flat_snapshot(self.x,symbol,self.limits,**options)

    def _read_strategy_mark(self, session):
        return self._strategy_mark(session, self.x.get('/fapi/v1/premiumIndex', {'symbol': session['symbol']}))

    def _strategy_mark(self, session, data):
        mark = StrategyMark(data, session['symbol'], getattr(self.x, 'offset_ms', 0), self.limits.max_age_seconds)
        record_mark(self.store, session['id'], mark)
        return mark

    def _snapshot(self,symbol,exclude_session=None):
        from agentrader.bot.account_ownership import AccountOwnership
        peers=[s for s in self.store.sessions() if s['id']!=exclude_session]
        if peers:
            return self._collect_snapshot(symbol,ownership=AccountOwnership(self,exclude_session))
        return self._collect_snapshot(symbol)

    def _joint_risk(self,snapshot,extra_exposures=()):
        count=self.store.db.execute("SELECT COUNT(*) FROM risk_reservations WHERE account_ref=? AND state!='RELEASED'",
                                    (self.account_ref,)).fetchone()[0]
        return self.book.evaluate(snapshot,self.limits,extra_exposures=extra_exposures,
                                  exchange=self.x if count+bool(extra_exposures)>1 else None)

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
        if len(session['protections']) != 2:
            raise ValueError('V2 koruma paketi eksik.')
        restore_ids = session.get('restore_protection_ids', {})
        if (not isinstance(restore_ids, dict) or not set(restore_ids) <= {'0', '1'}
                or any(not isinstance(nonce, str) or len(nonce) != 32
                       or any(c not in '0123456789abcdef' for c in nonce) for nonce in restore_ids.values())):
            raise ValueError('RESTORE_PROTECTION_ID_INVALID')
        for index, (kind, trigger) in enumerate((('STOP_MARKET', plan['stop']),
                                                ('TAKE_PROFIT_MARKET', plan['targets'][-1]['price']))):
            nonce = restore_ids.get(str(index))
            role = ['restore-protection', index, nonce] if nonce else 'protection-'+str(index)
            expected = {'symbol': plan['symbol'], 'side': 'SELL' if side == 'BUY' else 'BUY',
                        'positionSide': ps, 'type': kind, 'closePosition': 'true',
                        'triggerPrice': str(number(trigger)), 'workingType': 'MARK_PRICE',
                        'algoType': 'CONDITIONAL', 'clientAlgoId': self._id(session, role)}
            proposal = session['protections'][index]
            if proposal['path'] != '/fapi/v1/algoOrder' or proposal['params'] != expected:
                raise ValueError('V2 kayıtlı koruma onaylanan seviyelerle uyuşmuyor.')
        retired_ids = set()
        for retired in session.get('restore_retired_protections', []):
            index, nonce, proposal = retired['index'], retired['nonce'], retired['proposal']
            if type(index) is not int or index not in (0, 1):
                raise ValueError('RESTORE_PROTECTION_HISTORY_INVALID')
            current = session['protections'][index]
            role = ['restore-protection', index, nonce] if nonce else 'protection-'+str(index)
            cid = self._id(session, role)
            if (proposal != dict(current, params=dict(current['params'], clientAlgoId=cid)) or
                    cid in retired_ids or cid == current['params']['clientAlgoId']):
                raise ValueError('RESTORE_PROTECTION_HISTORY_INVALID')
            retired_ids.add(cid)
        previous=session['protections'][0]['params']['clientAlgoId']
        previous_trigger=number(plan['stop']);previous_quantity=number(session['prepared']['quantity'])
        transitions=session.get('stop_transitions',[])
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

    def _post(self, session, proposal, *, entry=False, deadline=None, recovery_amount=None, absent=(), exit_check=None,
              protection_evidence=None, normal_evidence=None, defer_budget=False, market_guard=None):
        from agentrader.shared.mutation_deadline import MutationDeadlineExpired, send_mutation
        from agentrader.shared.transport import PreDispatchBudgetExpired

        params, path = proposal['params'], proposal['path']
        cid = params.get('newClientOrderId', params.get('clientAlgoId'))
        row = self._scope(session, entry=entry)
        if entry:
            deadline = self.service.entry_deadline(row)
            guard_chart_entry(self.service, self.x, self.limits, session['plan'])
            if session['plan'].get('analysis_ref','').startswith('shadow-event:'):
                require_guardian(self.store.path,self.service.owner,self.x,self.limits)
        existing = self.store.intent(cid)
        if existing:
            if existing['path'] != path or json.loads(existing['params']) != params:
                raise ValueError('V2 emir kimliği farklı parametreyle kullanılamaz.')
            if existing['state'] == 'REJECTED':
                raise ValueError('Reddedilen V2 emri aynı kimlikle tekrar gönderilmez.')
            query = {'clientAlgoId': cid} if path.endswith('algoOrder') else {
                'symbol': session['symbol'], 'origClientOrderId': cid}
            result = self.x.get(path, query)
        else:
            # A prepared ordinary stop can resume with this ID until it acquires
            # an intent. Keep that boundary after its final read-only checks.
            prepared_stop = (normal_evidence is not None and recovery_amount is None
                             and params['type'] == 'STOP_MARKET' and 'quantity' in params)
            if not prepared_stop and not self.store.reserve(cid, path, params):
                raise ValueError('V2 emir kimliği başka yürütücüde ayrılmış.')
            reserved = not prepared_stop
            delivery_started=False
            try:
                if entry:
                    current = self._scope(session, entry=True)
                    snapshot = self._snapshot(session['symbol'],session['id'])
                    prepared = prepare_single(current['plan'], snapshot, self.limits)
                    if (prepared['state'] != 'READY'
                            or number(params['quantity']) > number(prepared['quantity'])):
                        raise ValueError('Gönderim öncesi koşul veya bütçe değişti.')
                    self._scope(session, entry=True)
                    self._joint_risk(snapshot)
                    if guard_chart_entry(self.service, self.x, self.limits, current['plan']):
                        # The loopback evidence read must not age out the account
                        # snapshot or the authorization before the first delivery.
                        self._scope(session, entry=True)
                        prepare_single(current['plan'], snapshot, self.limits)
                        require_guardian(self.store.path,self.service.owner,self.x,self.limits)
                send_args = (self.x, [proposal], session['plan']['position_mode'], self.limits.max_age_seconds)
                market_mark = (validate_before_send(*send_args, market_guard=market_guard) if market_guard is not None
                               else validate_before_send(*send_args))
                self._scope(session,entry=entry)
                if entry:
                    if session['plan'].get('analysis_ref','').startswith('shadow-event:'):
                        require_guardian(self.store.path,self.service.owner,self.x,self.limits)
                    self.book.mark_submitted(session['id'])
                if normal_evidence is not None:
                    refresh_normal_views(self.x, normal_evidence)
                    refresh_protection_views(self.x, protection_evidence)
                if recovery_amount is not None:
                    for attempt in session.get('stop_transitions', []):
                        if attempt['state'] == 'NOT_SENT' or self._stop_repair_not_sent(attempt):
                            require_absent(self.store, self.x, attempt['proposal'])
                    for prior in absent:
                        require_absent(self.store, self.x, prior)
                    self._check_recovery_position(session, recovery_amount)
                    if exit_check is not None:
                        entry_order, stop = exit_check
                        mark = self.x.get('/fapi/v1/premiumIndex', {'symbol': session['symbol']})
                        fresh(mark, session['symbol'], int(time.time()*1000)+getattr(self.x, 'offset_ms', 0),
                              self.limits.max_age_seconds)
                        if not self._exit_crossed(session, entry_order, stop, number(mark['markPrice'])):
                            raise ValueError('SINGLE azaltıcı çıkış koşulu gönderim öncesinde değişti.')
                if prepared_stop:
                    reserved = self.store.reserve(cid, path, params)
                    if not reserved:
                        raise ValueError('V2 emir kimliği başka yürütücüde ayrılmış.')
                delivery_started=True
                result = (send_mutation(self.x, 'POST', path, params, deadline, market_mark=market_mark)
                          if deadline is not None or market_mark is not None else self.x.request('POST', path, params))
            except ValueError as exc:
                if not reserved:
                    raise
                if isinstance(exc, EntryPriceDeferred):
                    self.store.update(cid, 'REJECTED', {'delivery_status': 'NOT_SENT', 'reason': exc.reason})
                    raise
                not_sent = (((normal_evidence is not None or market_guard is not None) and not delivery_started) or
                            recovery_amount is not None and isinstance(exc, ExchangeError)
                            and exc.delivery_status == 'NOT_SENT')
                state = 'UNKNOWN' if recovery_amount is not None and delivery_started and not not_sent else 'REJECTED'
                self.store.update(cid, state, {'delivery_status': 'NOT_SENT'} if not_sent else None)
                raise
            except ExchangeError as exc:
                if not reserved:
                    raise
                rejected = not delivery_started or exc.delivery_status in ('NOT_SENT', 'REJECTED')
                evidence = {'code': exc.code, 'delivery_status': exc.delivery_status if delivery_started else 'NOT_SENT'}
                if isinstance(exc, (MutationDeadlineExpired, MarketDataDeferred)):
                    self.store.update(cid, 'REJECTED', evidence | {'reason': exc.reason})
                    raise
                if defer_budget and not entry and delivery_started and isinstance(exc, PreDispatchBudgetExpired):
                    self.store.update(cid, 'REJECTED', evidence | {'reason': 'REQUEST_BUDGET_PRE_DISPATCH'})
                    raise ProtectionBudgetDeferred(exc) from exc
                self.store.update(cid, 'REJECTED' if rejected else 'UNKNOWN', evidence)
                if not (recovery_amount is not None and not delivery_started
                        and exc.delivery_status == 'READ_FAILED' and exc.retryable):
                    self.store.halt('V2 emir yanıtı doğrulanmalı; otomatik tekrar yok.')
                raise
        self.store.update(cid, result.get('status', result.get('algoStatus', 'UNKNOWN')), result)
        return result

    def _cancel(self, path, params, *, deadline=None, _on_state=None):
        from agentrader.shared.mutation_deadline import MutationDeadlineExpired, send_mutation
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
            if _on_state is not None:
                _on_state(self.store.db, cid, 'SUBMITTING')
        try:
            if deadline is None:
                self.x.request('DELETE', path, params)
            else:
                send_mutation(self.x, 'DELETE', path, params, deadline)
        except ExchangeError as exc:
            state = 'NOT_SENT' if isinstance(exc, MutationDeadlineExpired) else 'UNKNOWN'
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

    def open(self, plan_id, version, execute=False, *, expected_preflight=None, entry_deadline=None):
        if execute:
            from agentrader.shared.restore_fence import require_reviewed
            require_reviewed(self.store)
        from agentrader.shared.mutation_deadline import MutationDeadlineExpired, execution_authority
        row = self.service.show(plan_id, version)
        plan = row['plan']
        if execute:
            from agentrader.bot.cancel_timers import assert_entry_allowed
            assert_entry_allowed(self.store,plan['symbol'],self.account_ref)
        if row['state'] != 'AUTHORIZED':
            raise ValueError('V2 planı yetkili değil veya giriş hakkı kullanıldı.')
        if plan['schema_version'] != 2 or plan['execution']['strategy'] != 'SINGLE':
            raise ValueError('V2 yürütücüsü SINGLE girişini destekler.')
        if self.store.halt_reason() or self.store.unresolved_account_command():
            raise ValueError('Aktif oturum veya çözülmemiş durdurma/hesap ayarı var.')
        deadline = self.service.entry_deadline(row)
        guard_chart_entry(self.service, self.x, self.limits, plan)
        if execute and plan.get('analysis_ref','').startswith('shadow-event:'):
            require_guardian(self.store.path,self.service.owner,self.x,self.limits)
        snapshot = self._snapshot(plan['symbol'])
        prepared = prepare_single(plan, snapshot, self.limits)
        if execute and expected_preflight is not None:
            from agentrader.bot.preflight_identity import preflight_fingerprint, PreflightChanged
            if prepared['state']!='READY' or preflight_fingerprint(prepared)!=expected_preflight:
                raise PreflightChanged('Reviewed order changed before reservation')
        if not execute or prepared['state'] != 'READY':
            if prepared['state']=='READY':
                prepared['portfolio_risk']=self._joint_risk(snapshot,[Exposure(**e) for e in prepared['exposures']])
            return prepared | {'executed': False}
        sid = 'v2-' + digest([plan_id, version, row['digest']])[:28]
        with self._claim_opening(row, sid, prepared, snapshot) as (db, entry_id):
            proposal = prepared['entry']
            proposal['params']['newClientOrderId'] = entry_id
            session = {'id': sid, 'engine': 'v2', 'symbol': plan['symbol'], 'active': True,
                       'status': 'OPENING', 'entry_id': entry_id, 'account_ref': self.account_ref,
                       'started_ms': int(time.time()*1000)+getattr(self.x,'offset_ms',0), 'plan': plan,
                       'plan_ref': {'plan_id': plan_id, 'version': version, 'digest': row['digest']},
                       'prepared': prepared, 'protections': [], 'exits': []}
            for index, protection in enumerate(prepared['protections']):
                protection['params']['clientAlgoId'] = self._id(session, 'protection-'+str(index))
                session['protections'].append(protection)
            self.store.create_session(session, _db=db)
        try:
            self.journal.register(entry_id, sid, plan['symbol'], proposal['params']['side'], prepared['quantity'])
            with execution_authority(deadline, entry_deadline):
                self._post(session, proposal, entry=True)
            return self.manage(sid, execute=True)
        except Exception as error:
            if isinstance(error, MutationDeadlineExpired):
                intent = self.store.intent(entry_id)
                evidence = json.loads(intent['response']) if intent and intent['response'] else {}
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

    def _entry(self, s):
        result = self._read_order('/fapi/v1/order', {'symbol': s['symbol'], 'origClientOrderId': s['entry_id']})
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
        normalized = 'EXPIRED' if status == 'EXPIRED_IN_MATCH' else status
        self.journal.observe(s['entry_id'], digest(raw_order(result)), status=normalized,
                             cumulative_filled=result['executedQty'],
                             observed_ms=int(result.get('updateTime', time.time()*1000)))
        self.store.update(s['entry_id'], status, raw_order(result))
        return result

    def _exit_orders(self, s):
        orders, absent = {}, []
        identities = set()
        position_side = s['prepared']['entry']['params']['positionSide']
        side = 'SELL' if s['plan']['direction'] == 'LONG' else 'BUY'
        for proposal in s['exits']:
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
            if saved is None or definitely_unsent(saved):
                # The proposal is persisted before reserve(), which precedes POST.
                require_absent(self.store, self.x, proposal)
                absent.append(proposal)
                continue
            previous = json.loads(saved['response'] or 'null') or {}
            if saved['state'] == 'REJECTED' and 'orderId' not in previous:
                raise ValueError('SINGLE çıkış teslimatı doğrulanamadı.')
            result = self._read_order('/fapi/v1/order', {'symbol': s['symbol'], 'origClientOrderId': cid})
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
            orders[cid] = result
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
            raise ValueError('SINGLE kurtarma pozisyon miktarı veya tarafı gönderim öncesinde değişti.')

    def _exit_crossed(self, session, entry, stop, price):
        plan = session['plan']
        sign = 1 if plan['direction'] == 'LONG' else -1
        if sign*(price-number(stop)) <= 0 or sign*(price-number(plan['targets'][-1]['price'])) >= 0:
            return True
        return ('priceMatch' in session['prepared']['entry']['params']
                and (not price_in_scope(plan, entry['price']) or not price_in_scope(plan, entry.get('avgPrice', 0))))

    def _owned(self, s, entry, algos, *, verified_trades=None, exit_orders=None, recovering=False,
               normal_evidence=None, native_listing=None):
        observed=time.time()
        from agentrader.bot.native_trailing import session_proposals,read as read_native
        native={}
        for proposal in session_proposals(self.store,s,self.account_ref,self.service.owner):
            cid = proposal['params']['clientAlgoId']
            native[cid] = (algos[cid] if native_listing is not None and cid in algos
                           else read_native(self.x,self.store,proposal['params']))
        algos = {cid: row if cid in native or isinstance(row, OrderEvidence) else OrderEvidence(row, algo=True)
                 for cid, row in algos.items()}
        children = [child for cid, algo in algos.items() if cid not in native
                    if (child := conditional_child(self, algo, terminal=verified_trades is not None)) is not None]
        conditional_orders = {order['clientOrderId']: order for order in children}
        for actual in native.values():
            child = actual['child']
            if child is None and verified_trades is not None:
                conditional_child(self, actual, terminal=True)
            elif child is not None:
                if verified_trades is not None and child['status'] not in NORMAL_TERMINAL:
                    raise ValueError('Trailing alt emir terminal değil; kapanış kanıtı oluşturulamaz.')
                children.append(child)
        algos=dict(algos)|native
        mode_data,settings=read_many(self.x,(('/fapi/v1/positionSide/dual',None),('/fapi/v1/symbolConfig',{'symbol':s['symbol']})))
        mode = mode_data['dualSidePosition']
        if mode != (s['plan']['position_mode'] == 'hedge'):
            raise ValueError('V2 hesap modu değişti.')
        setting = next((r for r in settings if r['symbol'] == s['symbol']), None)
        if (setting is None or int(setting['leverage']) != s['plan']['execution']['leverage']
                or setting['marginType'] != s['plan']['execution']['margin_mode']):
            raise ValueError('V2 kaldıraç veya teminat modu değişti.')
        known = {str(entry['orderId'])}
        from agentrader.bot.position_commands import session_actions,read_order,INCREASE
        changes=session_actions(self.store,s,self.account_ref,self.service.owner)
        changed_orders={a['proposal']['params']['newClientOrderId']:read_order(self.x,self.store,a['proposal']['params'],s['id']) for a in changes}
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
        trades, checkpoint = checked_session_trades(self,s,normal_orders + children)
        expected = sum((number(t['qty'])*(1 if t['side'] == 'BUY' else -1) for t in trades), number(0))
        ps = s['prepared']['entry']['params']['positionSide']
        positions = self.x.get('/fapi/v3/positionRisk')
        multi=len(self.store.sessions())>1
        if not multi and any(number(p['positionAmt']) and (p['symbol'] != s['symbol'] or p['positionSide'] != ps) for p in positions):
            raise ValueError('V2 oturumu dışında pozisyon var.')
        amount = sum((number(p['positionAmt']) for p in positions if p['symbol'] == s['symbol'] and p['positionSide'] == ps), number(0))
        if amount != expected or abs(amount) > number(entry['executedQty'])+increase_filled:
            raise ValueError('V2 pozisyon miktarı sahip olunan gerçekleşmelerle uyuşmuyor.')
        direction = 1 if s['plan']['direction'] == 'LONG' else -1
        if amount*direction < 0:
            raise ValueError('V2 pozisyon yönü değişti.')
        own_normal = {s['entry_id'], *exit_orders, *conditional_orders}
        own_normal.update(changed_orders)
        own_algo = set(algos)
        if multi:
            from agentrader.bot.account_ownership import AccountOwnership
            listing = self.x.get('/fapi/v1/openAlgoOrders') if native and native_listing is not None else None
            AccountOwnership(self).verify(positions=positions, algos=listing)
            if listing is not None:
                native_listing.extend(listing)
            if not 0<=time.time()-observed<=self.limits.max_age_seconds:
                raise ValueError('Çoklu SINGLE sahiplik görünümü eskidi.')
            if verified_trades is not None:verified_trades.extend(trades)
            return amount
        normal_orders,algo_orders=read_many(self.x,(('/fapi/v1/openOrders',None),('/fapi/v1/openAlgoOrders',None)))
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

    def manage(self, sid, execute=False):
        before=getattr(self.x,'mutation_sequence',None)
        try:
            return self._manage(sid, execute)
        except (ValueError, ExchangeError) as exc:
            # A proven GET-only transient failure is retried through the
            # worker's read-only barrier, without poisoning other sessions.
            from agentrader.bot.uncertainty import uncertain_financial
            after = getattr(self.x, 'mutation_sequence', None)
            if isinstance(exc, MarketDataDeferred) and not uncertain_financial(self.store):
                return {'state': exc.reason, 'session_id': sid, 'executed': False, 'automatic_resend': False}
            if isinstance(exc, ProtectionBudgetDeferred):
                if execute and before is not None and after == before + 1 and not uncertain_financial(self.store):
                    raise
                # A second mutation in this turn or an unresolved delivery must
                # keep the existing review barrier.
                if not self.store.halt_reason():
                    self.store.halt('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.')
                raise exc.__cause__ from None
            read_only=(not execute or before is not None and before==after)
            safe_read=(isinstance(exc,ExchangeError) and exc.delivery_status=='READ_FAILED' and exc.retryable
                       and read_only and not uncertain_financial(self.store))
            if not safe_read and not self.store.halt_reason():
                self.store.halt('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.')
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

    def _staged_target(self, s, entry, amount, mark, algos, execute):
        if len(s['plan']['targets']) == 1:
            return None
        info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
        filters = {f['filterType']: f for f in info['filters']}
        rules = {'lot': filters['LOT_SIZE'], 'market': filters.get('MARKET_LOT_SIZE', filters['LOT_SIZE'])}
        stages = split_targets(entry['executedQty'], s['plan']['targets'], rules, native_final_only=True)
        if not stages:
            return None
        lots = order_lots(filters, market=True)
        orders, _ = self._exit_orders(s)
        sign = 1 if s['plan']['direction'] == 'LONG' else -1
        for stage in stages[:-1]:
            attempts = [p for p in s['exits'] if p.get('stage_index') == stage['index']]
            filled = number(0)
            for previous in attempts:
                cid = previous['params']['newClientOrderId']
                result = orders.get(cid)
                if result is None:
                    continue
                if result['status'] not in NORMAL_TERMINAL:
                    if not execute:
                        return {'state': 'TARGET_CANCEL_REQUIRED', 'stage': stage['index'], 'session_id': s['id'], 'executed': False}
                    self._cancel('/fapi/v1/order', {'symbol': s['symbol'], 'origClientOrderId': cid})
                    result = self._read_order('/fapi/v1/order', {'symbol': s['symbol'], 'origClientOrderId': cid})
                    if result['status'] not in NORMAL_TERMINAL:
                        raise ValueError('Kademeli hedef kalanı terminal iptal bekliyor.')
                filled += number(result['executedQty'])
            required = number(stage['quantity'])-filled
            if required < 0:
                raise ValueError('Hedef gerçekleşmesi onaylanan payı aşıyor.')
            if required == 0:
                continue
            if not lots.allows(required):
                return None  # The exchange-held final target and stop still cover the remainder.
            if not any(p['params']['newClientOrderId'] in orders for p in attempts) and sign*(
                    number(mark['markPrice'])-number(stage['price'])) < 0:
                return None
            if not execute:
                return {'state': 'TARGET_EXIT_REQUIRED', 'stage': stage['index'], 'session_id': s['id'], 'executed': False}
            evidence = {}
            owned = self._owned(s, self._entry(s), algos, normal_evidence=evidence)
            if required > abs(owned):
                raise ValueError('Hedef miktarı sahip olunan kalan pozisyonu aşıyor.')
            params = {'symbol': s['symbol'], 'side': 'SELL' if sign == 1 else 'BUY',
                      'positionSide': s['prepared']['entry']['params']['positionSide'],
                      'type': 'MARKET', 'quantity': str(required),
                      'newClientOrderId': self._id(s, ['target', stage['index'], len(attempts)])}
            if s['plan']['position_mode'] == 'one-way':
                params['reduceOnly'] = 'true'
            proposal = validate_order(params, info, s['plan']['position_mode'], 'REDUCE',
                                      mark['markPrice'], int(time.time()*1000)+getattr(self.x, 'offset_ms', 0))
            proposal['stage_index'] = stage['index']
            s['exits'].append(proposal)
            self._save(s)
            self._post(s, proposal, normal_evidence=evidence, protection_evidence=algos)
            return {'state': 'TARGET_EXIT_SUBMITTED', 'stage': stage['index'], 'session_id': s['id'], 'executed': True}
        return None

    def _break_even(self, s, entry, amount, mark, algos, execute):
        after = s['plan']['management']['break_even_after_target']
        if after is None:
            return None
        info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
        filters = {f['filterType']: f for f in info['filters']}
        stages = split_targets(entry['executedQty'], s['plan']['targets'],
                               {'lot': filters['LOT_SIZE'], 'market': filters.get('MARKET_LOT_SIZE', filters['LOT_SIZE'])},
                               native_final_only=True)
        if not stages:
            return None
        orders, _ = self._exit_orders(s)
        for stage in stages[:after]:
            results = [orders[cid] for p in s['exits'] if p.get('stage_index') == stage['index']
                       and (cid := p['params']['newClientOrderId']) in orders]
            if any(r['status'] not in NORMAL_TERMINAL for r in results):
                return None
            if sum((number(r['executedQty']) for r in results), number(0)) != number(stage['quantity']):
                return None
        average = number(entry.get('avgPrice', 0))
        if average <= 0:
            raise ValueError('Girişe stop için gerçek ortalama gerçekleşme fiyatı gerekli.')
        trigger = round_price(average, filters['PRICE_FILTER'], up=s['plan']['direction'] == 'LONG')
        return self._move_quantity_stop(s, entry, amount, mark, algos, execute, trigger, info, 'break-even')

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
        owned = self._owned(s, self._entry(s), algos, normal_evidence=evidence)
        if owned != amount:
            raise ValueError('Stop geçişi sırasında kalan pozisyon değişti.')
        if crossed:
            from agentrader.bot.close_status import close_status, pending_close_order, read_open_protections
            pending = [pending_close_order(self.store,cid,row['status']) for cid,row in evidence.items()
                       if row['status'] not in NORMAL_TERMINAL]
            status = close_status(s,s['prepared']['entry']['params']['positionSide'],owned,info,
                                  algos,self.book.state(s['id']),pending,store=self.store,
                                  open_algos=read_open_protections(self.x,algos),owner=self.service.owner)
            if not execute or status['blocker']:
                return {'state':'STOP_MOVE_REQUIRED','session_id':s['id'],'executed':False,'close_status':[status]}
            params = {'symbol': s['symbol'], 'side': 'SELL' if sign == 1 else 'BUY',
                      'positionSide': s['prepared']['entry']['params']['positionSide'],
                      'type': 'MARKET', 'quantity': status['next_quantity'],
                      'newClientOrderId': self._id(s, [reason+'-close', len(s['exits'])])}
            if s['plan']['position_mode'] == 'one-way':params['reduceOnly']='true'
            proposal = validate_order(params, info, s['plan']['position_mode'], 'REDUCE', mark['markPrice'], int(time.time()*1000))
            s['exits'].append(proposal);self._save(s)
            self._post(s, proposal, normal_evidence=evidence, protection_evidence=algos)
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
            self._post(s, transition['proposal'], normal_evidence=evidence, protection_evidence=algos)
        actual = self._read_order('/fapi/v1/algoOrder', {'clientAlgoId': params['clientAlgoId']})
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
        # New stop is proven active before retiring the previous stop.
        self._cancel('/fapi/v1/algoOrder', {'clientAlgoId': transition['previous']})
        previous = self._read_order('/fapi/v1/algoOrder', {'clientAlgoId': transition['previous']})
        if previous.get('algoId') != algos[transition['previous']].get('algoId'):
            raise ValueError('Önceki stop iptali borsa kimliğiyle uyuşmuyor.')
        self._verified_restore_terminal(proposal, previous)
        actual = self._read_order('/fapi/v1/algoOrder', {'clientAlgoId': params['clientAlgoId']})
        return self._finish_quantity_transition(s, transition, proposal, previous, actual, algos, amount)

    def _finish_quantity_transition(self, s, transition, proposal, previous, actual, algos, amount):
        candidate = transition['proposal']
        params = candidate['params']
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
        s['status'] = 'PROTECTION_REQUIRED' if lost else 'PROTECTED'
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

    def _trailing(self, s, entry, amount, mark, algos, execute):
        policy = s['plan']['management'].get('trailing')
        if policy is None:
            return None
        from agentrader.bot.trailing import advance_trailing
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

    def _verify_close_protection(self, proposal, result):
        params = proposal['params']
        saved = intent_for(self.store, proposal)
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

    def _record_reconciled_intent(self, cid, state, actual):
        intent = self.store.intent(cid)
        if intent['state'] in ('SUBMITTING', 'UNKNOWN'):
            self.store.update(cid, state, raw_order(actual))

    def _fresh_restore_protection(self, session, index, proposal, terminal=None):
        from uuid import uuid4
        from agentrader.shared.restore_fence import RestoreReviewRequired
        cid = proposal['params']['clientAlgoId']
        intent = intent_for(self.store, proposal)
        if terminal is None:
            require_absent(self.store, self.x, proposal)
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
        return definitely_unsent(intent_for(self.store, transition['proposal']))

    def _retire_unsubmitted_stop(self, proposal):
        require_absent(self.store, self.x, proposal)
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
            self._retire_unsubmitted_stop(proposal)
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
                require_absent(self.store, self.x, proposal)
                self._post(s, proposal, deadline=deadline, recovery_amount=owned, absent=absent,
                           protection_evidence=algos, normal_evidence=normal_evidence, defer_budget=True)
            actual = self._read_order(proposal['path'], {'clientAlgoId':params['clientAlgoId']})
        return self._finish_quantity_transition(s, current, previous_proposal, previous, actual, algos, owned)

    def _manage(self, sid, execute=False):
        from agentrader.shared.restore_fence import RestoreReviewRequired, review_required, verified_recovery_request
        from agentrader.shared.mutation_deadline import MutationDeadline
        restoring = review_required(self.store.path, self.store.db)
        s = self._session(sid)
        self.x.sync_time()
        saved_entry = self.store.intent(s['entry_id'])
        if saved_entry is None or saved_entry['state'] == 'REJECTED':
            if restoring:
                raise RestoreReviewRequired()
            # A definite local rejection/no-send can be retired only after a new
            # independently read flat account snapshot. UNKNOWN is never treated so.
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
        entry = self._entry(s)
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
                self._cancel(path, params, deadline=recovery_deadline)
            entry = self._entry(s)
            if entry['status'] not in NORMAL_TERMINAL or entry['orderId'] != params['orderId']:
                raise RestoreReviewRequired()
        if restoring and entry['status'] in NORMAL_TERMINAL and type(entry.get('orderId')) is int:
            target = {'symbol': s['symbol'], 'orderId': entry['orderId']}
            cancellation = digest(json.dumps(['/fapi/v1/order', target], sort_keys=True))
            with self.store.db:
                self.store.db.execute("""UPDATE v2_cancellations SET state='TERMINAL_OBSERVED'
                    WHERE command_id=? AND EXISTS(SELECT 1 FROM control WHERE name=? AND value=?)""",
                    (cancellation, 'cancel_account:'+cancellation, self.account_ref))
        if entry['status'] not in NORMAL_TERMINAL:
            if s['prepared']['entry']['params']['type'] == 'LIMIT' and number(entry['executedQty']) == 0:
                row = self._scope(s)
                observed_mark = self._read_strategy_mark(s)
                mark, price = observed_mark.data, observed_mark.price
                sign = 1 if s['plan']['direction'] == 'LONG' else -1
                in_range = (sign*(price-number(s['plan']['stop'])) > 0
                            and sign*(number(s['plan']['targets'][-1]['price'])-price) > 0)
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
                if in_range and not revoked and self.service.entry_deadline(row).remaining() > 0:
                    # Persisted entry owns the reserved budget; never place another entry.
                    self._owned(s, entry, {})
                    return {'state': 'ENTRY_PENDING', 'executed': execute, 'session_id': sid}
            if not execute:
                return {'state': 'ENTRY_CANCEL_REQUIRED', 'executed': False, 'session_id': sid}
            self._cancel('/fapi/v1/order', {'symbol': s['symbol'], 'origClientOrderId': s['entry_id']})
            entry = self._entry(s)
            if entry['status'] not in NORMAL_TERMINAL:
                raise ValueError('V2 giriş kalanı terminal iptal bekliyor.')
        algos = {}
        transitions = s.get('stop_transitions', [])
        unsent_repairs = set()
        for transition in transitions:
            if self._stop_repair_not_sent(transition):
                proposal = transition['proposal']
                require_absent(self.store, self.x, proposal)
                unsent_repairs.add(proposal['params']['clientAlgoId'])
            elif transition['state'] == 'NOT_SENT':
                raise RestoreReviewRequired()
        retired = [item['proposal'] for item in s.get('restore_retired_protections', [])]
        all_protections = s['protections'] + retired + [t['proposal'] for t in transitions]
        restore_protections = s['protections'] + retired
        absent_protections = []
        from agentrader.bot.native_trailing import session_proposals,read as read_native
        all_protections+=session_proposals(self.store,s,self.account_ref,self.service.owner)
        for proposal in all_protections:
            cid = proposal['params']['clientAlgoId']
            if cid in unsent_repairs:
                continue
            saved = intent_for(self.store, proposal)
            if proposal in restore_protections:
                if definitely_unsent(saved):
                    require_absent(self.store, self.x, proposal)
                    absent_protections.append(proposal)
                    continue
                if saved is None and (restoring or proposal in retired or s.get('restore_protection_ids')):
                    require_absent(self.store, self.x, proposal)
                    absent_protections.append(proposal)
            if saved:
                if saved['state'] == 'REJECTED' and 'algoId' not in (json.loads(saved['response'] or 'null') or {}):
                    raise ValueError('V2 koruma reddedilmiş; otomatik yeniden gönderilmez.')
                algos[cid] = (read_native(self.x,self.store,proposal['params']) if proposal['params']['type']=='TRAILING_STOP_MARKET'
                              else self._read_order('/fapi/v1/algoOrder', {'clientAlgoId': cid}))
                if proposal['params']['type']=='TRAILING_STOP_MARKET':
                    from agentrader.bot.native_trailing import observe_child
                    observe_child(self.store,s['id'],algos[cid])
                params = proposal['params']
                result = algos[cid]
                if any(result.get(key) != params[key] for key in ('clientAlgoId', 'symbol', 'side', 'positionSide')):
                    raise ValueError('V2 koşullu emir kimliği kayıtlı niyetle uyuşmuyor.')
                if proposal in restore_protections and (
                        restoring or proposal in retired or saved['state'] in ('SUBMITTING', 'UNKNOWN')):
                    if result.get('algoStatus') in ALGO_TERMINAL:
                        self._verified_restore_terminal(proposal, result)
                        conditional_child(self, result, terminal=True)
                    else:
                        if proposal in retired:
                            raise RestoreReviewRequired()
                        self._verify_close_protection(proposal, result)
        if transitions and transitions[-1].get('restore_nonce'):
            proposal = transitions[-1]['proposal']
            cid = proposal['params']['clientAlgoId']
            if self.store.intent(cid) is None:
                require_absent(self.store, self.x, proposal)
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
        exit_orders, absent_exits = self._exit_orders(s)
        observed_orders = {}
        native_listing = []
        amount = self._owned(s, entry, algos, exit_orders=exit_orders, recovering=restoring,
                             normal_evidence=observed_orders, native_listing=native_listing)
        from agentrader.bot.single_recovery import ProtectionEvidenceError, corroborate_protection, read_protection_conflicts

        def closing_status(current, info=None, *, failure=None):
            from agentrader.bot.close_status import close_status, pending_close_order, read_open_protections

            if info is None:
                info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
            orders = [pending_close_order(self.store,cid,order['status']) for cid,order in observed_orders.items()
                      if cid != s['entry_id'] and order['status'] not in NORMAL_TERMINAL]
            status = close_status(s,s['prepared']['entry']['params']['positionSide'],current,info,
                                  algos,self.book.state(sid),orders,store=self.store,
                                  open_algos=native_listing if failure else read_open_protections(self.x,algos),
                                  owner=self.service.owner,failure=failure)
            report = {'state':'EXIT_REQUIRED','session_id':sid,'executed':False,'close_status':[status],
                      'reconciliation_pending':native_child_identity_pending(algos)}
            if failure:
                report['service_stopped'] = True
            return report

        protection_failure = None
        conflicts = None
        for proposal in all_protections:
            params = proposal['params']
            cid = params['clientAlgoId']
            if params['type'] != 'TRAILING_STOP_MARKET' or cid not in algos:
                continue
            if conflicts is None:
                conflicts = read_protection_conflicts(self.store, sid)
            prior = json.loads(self.store.intent(cid)['response'] or 'null') or {}
            try:
                corroborate_protection(algos[cid], native_listing, params, prior, conflict=conflicts.get(cid))
            except ProtectionEvidenceError as error:
                if execute or not amount:
                    raise
                protection_failure = error  # A dry close can still display the retained observation.
                break
        if protection_failure:
            mark = self.x.get('/fapi/v1/premiumIndex', {'symbol': s['symbol']})
            fresh(mark, s['symbol'], int(time.time()*1000)+getattr(self.x,'offset_ms',0), self.limits.max_age_seconds)
            stop = next((t['proposal']['params']['triggerPrice'] for t in reversed(transitions)
                         if t['state'] in ('VERIFIED', 'APPLIED', 'PROTECTION_LOST')), s['plan']['stop'])
            if self._exit_crossed(s, entry, stop, number(mark['markPrice'])):
                return closing_status(amount, failure=protection_failure)
            raise protection_failure
        for cid, actual in exit_orders.items():
            if actual['status'] not in NORMAL_TERMINAL:
                if restoring or self.store.intent(cid)['state'] in ('UNKNOWN', 'SUBMITTING'):
                    raise RestoreReviewRequired()
            else:
                self._record_reconciled_intent(cid, actual['status'], actual)
        for proposal in restore_protections:
            cid = proposal['params']['clientAlgoId']
            if cid in algos:
                self._record_reconciled_intent(cid, algos[cid]['algoStatus'], algos[cid])
        if not restoring:
            self._reconcile_applied_stop_cancellations(s, algos)
        if amount == 0:
            if transitions and transitions[-1]['state'] in ('PREPARED', 'VERIFIED') and execute and not restoring:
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
            from agentrader.bot.position_commands import session_actions
            changed=session_actions(self.store,s,self.account_ref,self.service.owner)
            closing_orders = dict(exit_orders)
            for action in changed:
                cid = action['proposal']['params']['newClientOrderId']
                closing_orders[cid] = self._read_order('/fapi/v1/order', {'symbol': s['symbol'], 'origClientOrderId': cid})
            for cid, actual in closing_orders.items():
                if actual['status'] not in NORMAL_TERMINAL:
                    if not execute:return {'state':'CLEANUP_REQUIRED','session_id':sid,'executed':False}
                    self._cancel('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':cid})
                    if self._read_order('/fapi/v1/order',{'symbol':s['symbol'],'origClientOrderId':cid})['status'] not in NORMAL_TERMINAL:
                        raise ValueError('SINGLE kapanış emri kalanı terminal değil; rezerv korunuyor.')
            for cid, algo in algos.items():
                if algo.get('algoStatus') not in ALGO_TERMINAL:
                    if not execute:
                        return {'state': 'CLEANUP_REQUIRED', 'executed': False, 'session_id': sid}
                    self._cancel('/fapi/v1/algoOrder', {'clientAlgoId': cid})
                    current = self.x.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
                    if isinstance(algo, OrderEvidence):
                        current = OrderEvidence(current, algo=True)
                    if current.get('algoStatus') not in ALGO_TERMINAL:
                        raise ValueError('V2 koruma iptali terminal değil.')
                    if any(current.get(k) != algo.get(k) for k in ('clientAlgoId', 'algoId', 'symbol', 'side', 'positionSide')):
                        raise ValueError('V2 koruma iptali emir kimliğiyle uyuşmuyor.')
                    algos[cid] = current
            for proposal in all_protections:
                if proposal['params']['type']!='TRAILING_STOP_MARKET':continue
                current=read_native(self.x,self.store,proposal['params'])
                child=current['child']
                if child is not None and child['status'] not in NORMAL_TERMINAL:
                    if not execute:return {'state':'CLEANUP_REQUIRED','session_id':sid,'executed':False}
                    self._cancel('/fapi/v1/order',{'symbol':s['symbol'],'orderId':child['orderId']})
                    current=read_native(self.x,self.store,proposal['params'])
                    if current['child']['status'] not in NORMAL_TERMINAL:
                        raise ValueError('Trailing alt emir terminal değil; risk rezervi korunuyor.')
                if current['algoStatus'] not in ALGO_TERMINAL:raise ValueError('Trailing parent terminal değil.')
            # Re-read after cancellations to detect late fills before closing state.
            verified_trades=[]
            if self._owned(s, self._entry(s), algos, verified_trades=verified_trades) != 0:
                raise ValueError('V2 temizleme sırasında pozisyon değişti.')
            record_closed_trade_proof(s,verified_trades)
            s.update(status='CLOSED', active=False)
            if s['prepared'].get('exposures'):
                self.book.close_session(s,flat_verified=True,orders_terminal=True)
            else:self._save(s)
            state = self.service.show(s['plan_ref']['plan_id'], s['plan_ref']['version'])['state']
            return {'state': state, 'executed': execute, 'session_id': sid}
        observed_mark = self._read_strategy_mark(s)
        mark, price = observed_mark.data, observed_mark.price
        now_ms = int(time.time()*1000)+getattr(self.x, 'offset_ms', 0)
        sign = 1 if s['plan']['direction'] == 'LONG' else -1
        applied = [t for t in transitions if t['state'] in ('VERIFIED', 'APPLIED', 'PROTECTION_LOST')]
        pending = transitions[-1] if transitions else None
        retry_stop = pending is not None and pending['proposal']['params']['clientAlgoId'] in unsent_repairs
        effective_stop = applied[-1]['proposal']['params']['triggerPrice'] if applied else s['plan']['stop']
        if self._exit_crossed(s, entry, effective_stop, price):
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
                        self._retire_unsubmitted_stop(candidate)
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
            if any(cid not in exit_orders and cid!=s['entry_id'] and order['status'] not in NORMAL_TERMINAL
                   for cid,order in observed_orders.items()):
                return closing_status(amount)
            for cid, result in exit_orders.items():
                if result['status'] not in NORMAL_TERMINAL:
                    if restoring:
                        raise RestoreReviewRequired()
                    self._cancel('/fapi/v1/order', {'symbol': s['symbol'], 'origClientOrderId': cid})
                    if self._read_order('/fapi/v1/order', {'symbol': s['symbol'], 'origClientOrderId': cid})['status'] not in NORMAL_TERMINAL:
                        raise ValueError('V2 önceki kapanış kalanı iptal bekliyor.')
            recovering_exit = restoring or retry_stop or bool(absent_exits)
            recovery_deadline = (MutationDeadline(time.time() + self.limits.max_age_seconds)
                                 if recovering_exit else None)
            if recovering_exit:
                amount, normal_evidence = self._recovery_owned(s, algos)
            else:
                normal_evidence = {}
                amount = self._owned(s, self._entry(s), algos, normal_evidence=normal_evidence)
            if amount == 0:
                return {'state': 'CLEANUP_REQUIRED', 'session_id': sid, 'executed': True}
            info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
            report = closing_status(amount,info)
            lot = report['close_status'][0]
            if lot['lot_blocker']:
                return report
            params = {'symbol': s['symbol'], 'side': 'SELL' if sign == 1 else 'BUY',
                      'positionSide': s['prepared']['entry']['params']['positionSide'],
                      'type': 'MARKET', 'quantity': str(market_close_quantity(abs(amount), info)),
                      'newClientOrderId': self._id(s, 'close-'+str(len(s['exits'])))}
            if s['plan']['position_mode'] == 'one-way':
                params['reduceOnly'] = 'true'
            if restoring:
                from uuid import uuid4
                params['newClientOrderId'] = self._id(s, ['restore-close', uuid4().hex])
            proposal = validate_order(params, info, s['plan']['position_mode'], 'REDUCE', price, now_ms)
            if restoring and pending:
                proposal['stop_client_id'] = pending['proposal']['params']['clientAlgoId']
            s['exits'].append(proposal)
            if restoring and not any(order.get('algoStatus') in ALGO_ACTIVE
                    and order.get('orderType', order.get('type')) == 'STOP_MARKET' for order in algos.values()):
                s['status'] = 'PROTECTION_REQUIRED'
            self._save(s)
            permission = (verified_recovery_request(self.store, 'POST', proposal['path'], proposal['params'])
                          if restoring else nullcontext())
            with permission:
                if recovering_exit:
                    require_absent(self.store, self.x, proposal)
                self._post(s, proposal, deadline=recovery_deadline,
                           protection_evidence=algos, normal_evidence=normal_evidence,
                           recovery_amount=amount if recovering_exit else None,
                           absent=absent_exits + absent_protections,
                           exit_check=(entry, effective_stop) if recovering_exit else None, defer_budget=True)
            return {'state': 'EXIT_SUBMITTED', 'session_id': sid, 'executed': True}
        missing = []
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
            terminal = result if restoring and result is not None and result.get('algoStatus') in ALGO_TERMINAL else None
            if result is None or terminal is not None:
                if execute:
                    recovering_protection = restoring or proposal in absent_protections
                    if recovering_protection:
                        recovery_deadline = MutationDeadline(time.time() + self.limits.max_age_seconds)
                        owned, normal_evidence = self._recovery_owned(s, algos)
                        if owned != amount:
                            raise RestoreReviewRequired()
                        prior = proposal
                        proposal = self._fresh_restore_protection(s, index, prior, terminal)
                        params = proposal['params']
                        cid = params['clientAlgoId']
                        if prior == proposal and prior in absent_protections:
                            absent_protections.remove(prior)
                        permission = (verified_recovery_request(self.store, 'POST', proposal['path'], params)
                                      if restoring else nullcontext())
                        with permission:
                            require_absent(self.store, self.x, proposal)
                            self._post(s, proposal, deadline=recovery_deadline, recovery_amount=amount,
                                       protection_evidence=algos, normal_evidence=normal_evidence,
                                       absent=absent_exits + absent_protections, defer_budget=True)
                    else:
                        normal_evidence = {}
                        self._owned(s, self._entry(s), algos, normal_evidence=normal_evidence)
                        self._post(s, proposal, normal_evidence=normal_evidence, protection_evidence=algos,
                                   defer_budget=True)
                    # A successful HTTP POST is not proof of an active protection.
                    result = self._read_order('/fapi/v1/algoOrder', {'clientAlgoId': cid})
                    algos[cid] = result
                else:
                    missing.append(cid)
                    continue
            self._verify_close_protection(proposal, result)
        if missing:
            return {'state': 'PROTECTION_REQUIRED', 'missing': missing, 'executed': False, 'session_id': sid}
        s['status'] = 'PROTECTED'
        self._save(s)
        if restoring:
            return {'state': 'MANAGING', 'status': 'protected', 'executed': execute, 'session_id': sid,
                    'quantity': str(abs(amount)), 'protections_verified': len(s['protections'])}
        if (s['plan']['entry'].get('order_options') is not None and entry['status'] in NORMAL_TERMINAL and
                s['prepared'].get('exposures')):
            self.book.cap_single_terminal(s,entry)
        self.service.outcome(s['plan_ref']['plan_id'], s['plan_ref']['version'], 'MANAGING')
        if transitions and transitions[-1]['state'] != 'APPLIED':
            pending = transitions[-1]
            info = next(i for i in self.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol'] == s['symbol'])
            return self._move_quantity_stop(s, entry, amount, mark, algos, execute,
                    number(pending['proposal']['params']['triggerPrice']), info, pending.get('reason', 'break-even'))
        moved = self._break_even(s, entry, amount, mark, algos, execute)
        if moved is not None:
            return moved
        trailed = self._trailing(s, entry, amount, mark, algos, execute)
        if trailed is not None:
            return trailed
        stage = self._staged_target(s, entry, amount, mark, algos, execute)
        if stage is not None:
            return stage
        return {'state': 'MANAGING', 'status': 'protected', 'executed': execute, 'session_id': sid,
                'quantity': str(abs(amount)), 'protections_verified': len(s['protections'])}
