"""Terminal adapter for the existing demo plan/command engines; one OS writer lock."""
import hashlib
import json
import secrets
import re
import sqlite3
import time
from contextlib import closing, nullcontext
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .bot_inbox import BotError,checksum,encoded
from agentrader.bot.plans import PlanService,digest,transaction
from agentrader.bot.risk import RiskLimits,number
from agentrader.bot.exchange_commands import ExchangeCommands,OPERATIONS
from agentrader.bot.account_runtime import plan_runner,compile_plan,monitor_account,runner_for
from agentrader.shared.state import StateStore
from agentrader.shared.product_registry import EXECUTION_CONTEXT
from agentrader.shared.mutation_deadline import (MutationDeadlineExpired, capture_authority,
    command_deadline, execution_authority, sample_authority_clock)


def verified_store(path):
    try:
        return StateStore(path)
    except ValueError as exc:
        # StateStore's shared context gate runs before schema/namespace writes.
        raise BotError(str(exc), 409) from None


def make_plan(draft,identity,now):
    from agentrader.bot.plan_v2 import validate_v2
    if not isinstance(draft,dict) or set(draft)-set('symbol side kind entry stop target amount grid options entryWindowMinutes execution orderType sizing targets breakEven response trailing source stopEnabled targetEnabled keepRemainder'.split()):raise BotError('INVALID_TERMINAL_DRAFT')
    entry_minutes = draft.get('entryWindowMinutes', 5)
    if type(entry_minutes) is not int or entry_minutes not in (5, 60):
        raise BotError('INVALID_ENTRY_WINDOW')
    kind = draft.get('kind')
    if not isinstance(kind, str):
        raise BotError('INVALID_PLAN_KIND')
    strategy={'SINGLE':'SINGLE','GRID':'GRID','NEUTRAL':'NEUTRAL_GRID'}.get(kind)
    if not strategy:raise BotError('INVALID_PLAN_KIND')
    e=draft.get('execution') or dict(leverage='3',margin='ISOLATED',positionMode='hedge',condition='IMMEDIATE',trigger='90000',driftBps='50')
    if not isinstance(e,dict):raise BotError('INVALID_EXECUTION')
    if not isinstance(e.get('leverage'),str) or not re.fullmatch('[0-9]+',e['leverage']):raise BotError('INVALID_LEVERAGE')
    single=strategy=='SINGLE';neutral=strategy=='NEUTRAL_GRID'
    order=draft.get('orderType','LIMIT')
    if order not in ('MARKET','LIMIT'):raise BotError('INVALID_ORDER_TYPE')
    condition='LIMIT' if single and order=='LIMIT' else e['condition']
    entry=dict(condition=condition,reference_price=draft['entry'],trigger_price=draft['entry'] if condition=='LIMIT' else None if condition=='IMMEDIATE' else e['trigger'],max_drift_bps=e['driftBps'])
    if 'keepRemainder' in draft:
        if not single or condition != 'LIMIT' or type(draft['keepRemainder']) is not bool:
            raise BotError('INVALID_TERMINAL_DRAFT')
        if draft['keepRemainder']:
            entry['partial_fill'] = 'KEEP'
    if single and draft.get('response'):entry['order_response_type']=draft['response']
    if single and condition=='LIMIT' and draft.get('options'):
        o = draft['options']
        if not isinstance(o, dict):
            raise BotError('INVALID_TERMINAL_DRAFT')
        opts={'time_in_force':o['tif']}
        if o.get('stp'):opts['self_trade_prevention_mode']=o['stp']
        if o.get('priceMatch'):opts['price_match']=o['priceMatch']
        if o['tif']=='GTD':
            # Browser sends an unambiguous UTC epoch, never a server-local datetime.
            if type(o.get('expires_ms')) is not int:raise BotError('GTD_UTC_REQUIRED')
            opts['good_till_date']=o['expires_ms']
        entry['order_options']=opts
        if o['tif']=='GTX' and not o.get('priceMatch'):
            entry['resting_price'] = True
    elif single and order=='MARKET' and draft.get('options'):raise BotError('MARKET_LIMIT_OPTIONS_FORBIDDEN')
    g=draft.get('grid') or {}
    if not single and not isinstance(g, dict):
        raise BotError('INVALID_GRID_INTERVALS')
    if any(type(draft[key]) is not bool for key in ('stopEnabled','targetEnabled') if key in draft):
        raise BotError('INVALID_TERMINAL_DRAFT')
    stop_enabled = not single or draft.get('stopEnabled', True)
    target_enabled = not single or draft.get('targetEnabled', True)
    if single and target_enabled and (draft_targets := draft.get('targets')):
        if not isinstance(draft_targets, list) or any(not isinstance(target, dict) for target in draft_targets):
            raise BotError('INVALID_TERMINAL_DRAFT')
    targets=[] if neutral or not target_enabled else [{'price':t['price'],'fraction':str(number(t['percent'])/100)} for t in (draft.get('targets') or [dict(price=draft['target'],percent='100')])] if single else [dict(price=draft['target'],fraction='1')]
    break_even = draft.get('breakEven') if single and target_enabled else None
    if break_even and (not isinstance(break_even,str) or not re.fullmatch('[0-9]+',break_even)):
        raise BotError('INVALID_BREAK_EVEN')
    if not single and (not isinstance(g.get('intervals'),str) or not re.fullmatch('[0-9]+',g['intervals'])):raise BotError('INVALID_GRID_INTERVALS')
    management=dict(break_even_after_target=int(break_even) if break_even else None,
                    allow_scale_in=not single,allow_reverse=False,allow_reentry=not single)
    if draft.get('trailing'):
        t = draft['trailing']
        if not isinstance(t, dict):
            raise BotError('INVALID_TERMINAL_DRAFT')
        management['trailing']=dict(activation_price=t['activation'],distance_bps=t['distance'],min_step_bps=t['step'])
        if not single:management['trailing']['native_stop']=t.get('nativeStop',False)
        elif t.get('nativeStop'):raise BotError('NATIVE_GRID_STOP_ONLY')
    # datetime rounds fractional timestamps to microseconds. On a coarse clock
    # that can put created_at just ahead of the next unchanged time.time read.
    def stamp(t):return datetime.fromtimestamp(int(t),timezone.utc).isoformat()
    plan=dict(schema_version=2,plan_id='web-'+checksum(identity)[:28],version=1,environment='demo',exchange='binance',product='USD-M',
              symbol=draft['symbol'],position_mode=e['positionMode'],direction='NEUTRAL' if neutral else {'Long':'LONG','Short':'SHORT'}[draft['side']],
              mode='A',created_at=stamp(now),expires_at=stamp(now+entry_minutes*60),entry=entry,
              sizing=dict(kind=draft.get('sizing','NOTIONAL') if single else g['sizing'],amount=draft['amount'] if single else g['budget'],currency='USDT'),
              stop=dict(lower=draft['stop'],upper=g['upperStop']) if neutral else draft['stop'] if stop_enabled else None,targets=targets,management=management,max_runs=1,
              analysis_ref='web-terminal:'+checksum(identity)[:28],rationale='Authenticated manual terminal plan',
              execution=dict(strategy=strategy,leverage=int(e['leverage']),margin_mode=e['margin']))
    if not single:
        plan['grid']=dict(lower=g['lower'],upper=g['upper'],intervals=int(g['intervals']),spacing=g['spacing'])
        if neutral:plan['grid'].update(anchor_price=draft['entry'],long_fraction=str(number(g['longPercent'])/100),short_fraction=str(1-number(g['longPercent'])/100))
    return validate_v2(plan)


def fingerprint(compiled):
    from agentrader.bot.preflight_identity import preflight_fingerprint
    return preflight_fingerprint(compiled)


class BotEngine:
    def __init__(self,settings,exchange,store,limits,clock=time.time):
        self.settings,self.x,self.store,self.limits,self.clock=settings,exchange,store,limits,clock
        if not exchange.config.api_key or not exchange.config.api_secret:raise BotError('DEMO_CREDENTIALS_REQUIRED',503)
        self.plans=PlanService(store,settings.owner);self.commands=ExchangeCommands(exchange,store,settings.owner)
        self.account_ref=self.commands.account_ref

    def risk(self):return json.loads(encoded(asdict(self.limits)))

    def check_source(self,draft):
        if not isinstance(draft, dict):
            raise BotError('INVALID_TERMINAL_DRAFT')
        source=draft.get('source')
        if not source:return
        if not isinstance(source, dict):
            raise BotError('INVALID_TERMINAL_DRAFT')
        from agentrader.chart.drawings.service import DrawingService
        item=DrawingService(self.settings.application_database,self.settings.owner).show(source['drawingId'])
        g=item['geometry']
        if (item['deleted'] or item['revision']!=source['revision'] or item['workspace_id']!=source['workspace'] or g['symbol']!=draft['symbol'] or
            g.get('schema')!='chart-position/1' or g['kind']!=('long_plan' if draft['side']=='Long' else 'short_plan') or
            [a['price'] for a in g['anchors']]!=[draft['entry'],draft['stop'],draft['target']]):raise BotError('CHART_SOURCE_CHANGED',409)

    def read(self,name,symbol=None):
        from agentrader.shared.query_routes import QUERIES,arguments
        from agentrader.bot.query_commands import _snapshot
        spec=QUERIES[name];scope={'symbol':symbol} if symbol else {'account_wide':True}
        params=arguments(spec,scope,{})
        return _snapshot(spec,self.x.get(spec['path'],params),scope,name,params)

    def snapshot(self,symbol):
        started=self.clock()
        self.x.sync_time()
        from agentrader.bot.v2_preflight import read_many
        from agentrader.shared.query_routes import QUERIES,arguments
        from agentrader.bot.query_commands import _snapshot
        reads=[]
        for name in ('ACCOUNT_V3','POSITIONS_V3','OPEN_ORDERS','OPEN_ALGO_ORDERS'):
            spec=QUERIES[name];scope={'account_wide':True};params=arguments(spec,scope,{})
            reads.append((name,spec,scope,params))
        values=read_many(self.x,tuple((spec['path'],params) for _,spec,_,params in reads))
        account,positions,orders,algos=(_snapshot(spec,value,scope,name,params)
            for (name,spec,scope,params),value in zip(reads,values))
        from .bot_analytics import position_metrics
        positions=[dict(p,analytics=position_metrics(p)) for p in positions]
        mark=None
        try:
            from agentrader.bot.v2_preflight import fresh
            from agentrader.shared.exchange import ExchangeError
            quote = self.read('MARK_PRICE', symbol)
            observed = self.clock()
            offset = getattr(self.x, 'offset_ms', 0)
            fresh(quote, symbol, int(observed*1000)+offset, 15)
            if number(quote['markPrice']) <= 0:
                raise ValueError('Invalid mark')
            mark = dict(symbol=symbol, price=quote['markPrice'], time=quote['time'],
                        observed_at=min(observed, (quote['time']-offset)/1000))
        except (ValueError,KeyError,TypeError,ExchangeError):pass
        settings = None
        try:
            configs, mode = read_many(self.x, (
                ('/fapi/v1/symbolConfig', {'symbol': symbol}), ('/fapi/v1/accountConfig', None)))
            selected = [row for row in configs if row['symbol'] == symbol]
            if (len(selected) == 1 and type(selected[0]['leverage']) is int and selected[0]['leverage'] > 0
                    and selected[0]['marginType'] in ('ISOLATED', 'CROSSED')
                    and type(mode['dualSidePosition']) is bool):
                settings = dict(leverage=selected[0]['leverage'], margin=selected[0]['marginType'],
                                positionMode='hedge' if mode['dualSidePosition'] else 'one-way')
        except (ValueError, KeyError, TypeError, ExchangeError):
            pass
        if not 0<=self.clock()-started<=15:raise BotError('ACCOUNT_SNAPSHOT_STALE')
        from agentrader.bot.single_evidence import projected_status, read_session_evidence
        from agentrader.bot.uncertainty import pending_entry_cancel
        has_projection = self.store.db.execute("SELECT 1 FROM sqlite_schema WHERE name='order_projection'").fetchone()
        sessions=[]
        for s in self.store.sessions():
            ref=s.get('plan_ref',{});row=self.plans.show(ref['plan_id'],ref['version'])
            if row['owner']!=self.settings.owner or s.get('account_ref')!=self.account_ref or row['digest']!=ref.get('digest'):raise BotError('SESSION_OWNERSHIP_UNVERIFIED')
            health=self.store.db.execute('SELECT value FROM control WHERE name=?',('runtime_health:'+s['id'],)).fetchone()
            pause=self.store.db.execute('SELECT value FROM control WHERE name=?',('bot_monitor_paused:'+s['id'],)).fetchone()
            pause_data=json.loads(pause[0]) if pause else None
            pause_data={k:v for k,v in pause_data.items() if k in ('reason','observed_at','diagnostic')} if isinstance(pause_data,dict) else None
            sessions.append(dict(session_id=s['id'],symbol=s['symbol'],engine=s.get('engine'),state=projected_status(self.store.db,s),plan_ref=ref,plan=row['plan'],monitor_paused=bool(pause),monitor_pause=pause_data,runtime_health=json.loads(health[0]) if health else None))
            if s.get('engine') == 'v2' and has_projection and row['session_id'] == s['id'] and row['action_id'] == s.get('entry_id'):
                if s.get('confirmation_id'):
                    sessions[-1]['confirmation_id'] = s['confirmation_id']
                entry = self.store.db.execute("""
                    SELECT status, quantity, filled, observed_ms,
                           (SELECT value FROM control WHERE name='entry_cancel_reason:' || client_id) AS cancel_reason
                    FROM order_projection
                    WHERE owner=? AND symbol=? AND client_id=?
                """, (s['id'], s['symbol'], s.get('entry_id'))).fetchone()
                if entry:
                    remaining = number(entry['quantity']) - number(entry['filled'])
                    if 0 <= remaining <= number(entry['quantity']):
                        sessions[-1]['entry_observation'] = dict(entry, unfilled=str(remaining),
                            cancel_pending=bool(pending_entry_cancel(self.store, s, self.account_ref)))
        plans=self.plans.recent()
        closed = [plan for plan in plans if plan['state'] == 'CLOSED' and plan.get('session_id')
                  and plan['plan'].get('execution', {}).get('strategy') == 'SINGLE']
        if closed and self.store.db.execute("SELECT 1 FROM sqlite_schema WHERE name='risk_reservations'").fetchone():
            from agentrader.bot.native_trailing import bound_session
            for plan in closed:
                sid = plan['session_id']
                released = self.store.db.execute("""
                    SELECT 1 FROM risk_reservations r JOIN managed_sessions s ON s.session_id=r.reservation_id
                    WHERE r.reservation_id=? AND r.account_ref=? AND r.state='RELEASED' AND s.active=0
                """, (sid, self.account_ref)).fetchone()
                if released:
                    session = bound_session(self.store, sid, self.account_ref, self.settings.owner)
                    if session['status'] == 'CLOSED' and session['plan_ref']['digest'] == plan['digest']:
                        plan['released_session_id'] = sid
                        if session.get('confirmation_id'):
                            plan['confirmation_id'] = session['confirmation_id']
                        if has_projection and session.get('entry_id') and session['entry_id'] == plan.get('action_id'):
                            canceled = self.store.db.execute("""
                                SELECT quantity, filled, observed_ms FROM order_projection
                                WHERE owner=? AND symbol=? AND client_id=? AND status='CANCELED'
                            """, (sid, session['symbol'], session['entry_id'])).fetchone()
                            if canceled and 0 <= number(canceled['filled']) < number(canceled['quantity']):
                                reason = self.store.db.execute('SELECT value FROM control WHERE name=?',
                                    ('entry_cancel_reason:'+session['entry_id'],)).fetchone()
                                plan['canceled_entry'] = dict(canceled, reason=reason[0] if reason else None)
                        evidence = read_session_evidence(self.store.db, sid)
                        if evidence:
                            for order in evidence[1]['orders'].values():
                                if (order['params']['type'] != 'STOP_MARKET' or order['verified'] != 'FINISHED'
                                        or not order.get('child_id') or order.get('child_pending') or order['unresolved']):
                                    continue
                                plan['stop_triggered'] = True
                                child = order.get('terminal_child', {})
                                if str(child.get('id')) == str(order['child_id']):
                                    if child.get('filled') is False:
                                        plan['stop_without_fill'] = True
                                    elif child.get('filled') is True:
                                        plan['stop_with_fill'] = True
        commands = [self._web_command(command) for command in self.commands.list(summary=True)['commands']]
        return dict(environment='demo',product='USD-M',account_ref=self.account_ref,observed_at=started,finished_at=self.clock(),atomic_snapshot=False,symbol=symbol,
                    account=account,positions=positions,orders=orders,algo_orders=algos,sessions=sessions,plans=plans,mark=mark,settings=settings,
                    commands=commands,entry_halted=bool(self.store.halt_reason()),risk_limits=self.risk())

    def _web_command(self, command):
        from .bot_inbox import BotInbox
        request = command['request']
        review_id = request.get('client_command_id')
        if request['operation'] in ('CLOSE_POSITION','REDUCE_POSITION') and re.fullmatch('job-[a-f0-9]{40}', review_id or ''):
            command['confirmation_id'] = BotInbox(self.settings).confirmation_id(review_id)
        return command

    def review(self,kind,payload,data,job_id):
        sample=sample_authority_clock()
        now=self.clock()
        result=dict(kind=kind,account_ref=self.account_ref,expires_at=now+60,payload=payload,data=data,
                    risk_limits=self.risk(),authority_clock=capture_authority(sample,now,now+60))
        review_digest = checksum(result)
        with transaction(self.store) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS terminal_review_receipts (
                job_id TEXT PRIMARY KEY, digest TEXT NOT NULL, expires_at REAL NOT NULL)''')
            db.execute('DELETE FROM terminal_review_receipts WHERE expires_at <= ?', (now,))
            db.execute('INSERT INTO terminal_review_receipts VALUES(?,?,?)',
                       (job_id, review_digest, now+60))
        return result|{'review_digest':review_digest}

    def save_plan(self,draft,jid):
        self.check_source(draft);plan=make_plan(draft,jid,self.clock())
        self.plans.create(plan,self.settings.owner)
        return self.plans.show(plan['plan_id'],plan['version'])

    def prepare_plan(self,draft,jid,authorize_only=False):
        self.check_source(draft);plan=make_plan(draft,jid,self.clock())
        runner = plan_runner(self.plans, self.x, self.limits, plan, decision_only=True)
        snapshot = runner._snapshot(plan['symbol'])
        compiled = compile_plan(plan, snapshot, self.limits)
        if (plan['execution']['strategy'] == 'SINGLE' and compiled['state'] == 'READY'
                and snapshot.get('ownership_verified')):
            # Fail before consent if known peers already consume the budget.
            # The atomic reservation and final check still handle concurrent changes.
            from agentrader.bot.portfolio import Exposure
            runner.book.evaluate(snapshot, self.limits,
                                 extra_exposures=[Exposure(**e) for e in compiled['exposures']])
        data = dict(plan=plan, preflight=compiled, fingerprint=fingerprint(compiled))
        if plan['execution']['strategy'] == 'SINGLE':
            data['preflight_mark'] = snapshot['mark']['markPrice']
        self.plans.create(plan,self.settings.owner)  # plaintext local approval token is intentionally discarded
        return self.review('PLAN',dict(plan_id=plan['plan_id'],version=1,plan_digest=digest(plan),draft=draft,authorize_only=authorize_only),data,jid)

    def analyze_plan(self,draft,jid):
        from .bot_analytics import scenario,collect_snapshot
        self.check_source(draft)
        plan=make_plan(draft,jid,self.clock())
        snapshot=collect_snapshot(self.x,plan['symbol'],self.limits,self.clock)
        return scenario(plan,snapshot,self.limits)

    def prepare_command(self,p,jid):
        op=p['operation']
        if op not in OPERATIONS or op in ('EXECUTE_V1_PLAN','RUN_SINGLE_PLAN'):raise BotError('UNSUPPORTED_WEB_OPERATION')
        params=dict(p['parameters'])
        if op in ('INCREASE_POSITION','REVERSE_POSITION','BATCH_CREATE_ORDERS'):params['risk_limits']=self.risk()
        if op=='BATCH_CREATE_ORDERS':
            refs=[]
            for ref in params['plans']:
                row=self.plans.show(ref['plan_id'],ref['version'])
                if row['digest']!=ref['plan_digest']:raise BotError('PLAN_REFERENCE_CHANGED')
                refs.append(dict(ref,entry_options=row['plan']['entry'].get('order_options',{})))
            params['plans']=refs
        request=dict(schema_version=1,client_command_id=jid,environment='demo',exchange='binance',product='USD-M',account_ref=self.account_ref,operation=op,scope=p['scope'],parameters=params)
        if op in ('SET_POSITION_MODE', 'SET_LEVERAGE', 'SET_MARGIN_TYPE'):
            from agentrader.bot.exchange_commands import SETTINGS, validate_command
            from agentrader.bot.account_commands import AccountCommands
            from agentrader.bot.preflight_errors import PreflightRejection
            validate_command(request)
            if self.store.sessions():
                raise PreflightRejection('SETTING_ACTIVE_SESSION', 'Aktif oturum hesap ayarını kullanıyor.')
            manager = AccountCommands(self.x, self.store, self.settings.owner)
            symbol = request['scope'].get('symbol')
            manager.check_setting_scope(SETTINGS[op][0], symbol)
            if op == 'SET_LEVERAGE':
                from agentrader.bot.brackets import leverage_constraints
                ladder = self.x.get('/fapi/v1/leverageBracket', {'symbol':symbol})
                leverage_constraints(ladder, symbol, params['leverage'])
        return self.commands.prepare(request,ttl=120)

    def owned_session(self,sid,*,terminal_recovery=False):
        s = self.store.active_session(sid)
        if s is None and terminal_recovery:
            row = self.store.db.execute("""SELECT body FROM managed_sessions WHERE session_id=? AND active=0
                AND (EXISTS(SELECT 1 FROM control WHERE name=?) OR
                     (json_extract(body,'$.engine')='grid-v2' AND EXISTS(SELECT 1 FROM control WHERE name='halt')) OR
                     (json_extract(body,'$.engine')='v2' AND EXISTS(
                        SELECT 1 FROM json_each(managed_sessions.body,'$.protections') p JOIN intents i
                        ON i.client_id=json_extract(p.value,'$.params.clientAlgoId') WHERE i.state='NEW')))""",
                (sid,'terminal_recovery_halt:'+sid)).fetchone()
            if row:
                s=json.loads(row[0])
                if s.get('status')!='CLOSED' or s.get('engine') not in ('v2','grid-v2'):raise BotError('SESSION_NOT_ACTIVE')
        if s is None:raise BotError('SESSION_NOT_ACTIVE')
        if s.get('id') != sid:raise BotError('SESSION_OWNERSHIP_UNVERIFIED')
        ref=s['plan_ref'];row=self.plans.show(ref['plan_id'],ref['version'])
        if row['digest']!=ref['digest'] or s.get('account_ref')!=self.account_ref:raise BotError('SESSION_OWNERSHIP_UNVERIFIED')
        return s

    def _closed_grid_deliveries(self,s):
        from agentrader.bot.single_recovery import intent_for

        rows = {}
        plan=self.plans.show(s['plan_ref']['plan_id'],s['plan_ref']['version'])
        if (plan['session_id']!=s['id'] or plan['action_id']!=s['entry_id'] or digest(s['plan'])!=plan['digest']
                or s['symbol']!=s['plan']['symbol']):
            raise BotError('SESSION_OWNERSHIP_UNVERIFIED')
        runner_for(self.plans,self.x,self.limits,s)._check_grid_proposals(s)
        for proposal in s['protections']:
            intent = intent_for(self.store,proposal)
            if intent and intent['state']=='NEW':
                ack = json.loads(intent['response'] or '{}')
                cid = proposal['params']['clientAlgoId']
                if ack.get('clientAlgoId')!=cid or type(ack.get('algoId')) is not int or ack['algoId']<=0:
                    raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
                rows[cid] = ack['algoId']
        if not rows:
            raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
        return rows

    def _reconcile_closed_grid(self,s,reviewed,deadline):
        from agentrader.shared.locking import mutation_lock
        from agentrader.bot.single_recovery import raw_order, bind_protection
        from agentrader.bot.v2_preflight import read_many
        from decimal import Decimal

        with mutation_lock(self.store.path):
            deadline.check()
            if self._closed_grid_deliveries(s)!=reviewed or self.store.sessions() or not s.get('closed_trade_proof'):
                raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
            runner=runner_for(self.plans,self.x,self.limits,s)
            if runner.book.state(s['id'])!='RELEASED':
                raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
            algos=runner._algos(s)
            proved={}
            for proposal in s['protections']:
                cid=proposal['params']['clientAlgoId']
                if cid not in reviewed:
                    continue
                actual=raw_order(algos[cid])
                ack=json.loads(self.store.intent(cid)['response'])
                bind_protection(actual,proposal['params'],ack)
                if (actual.get('algoId')!=reviewed[cid] or actual.get('algoStatus') not in ('EXPIRED','CANCELED')
                        or actual.get('actualOrderId') not in (None,'',0,'0') or Decimal(str(actual.get('triggerTime') or 0))):
                    raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
                proved[cid]=actual
            positions,orders,opened=read_many(self.x,(('/fapi/v3/positionRisk',None),('/fapi/v1/openOrders',None),
                                                      ('/fapi/v1/openAlgoOrders',None)))
            if (not all(isinstance(x,list) for x in (positions,orders,opened)) or orders or opened
                    or any(Decimal(str(p['positionAmt'])) for p in positions)):
                raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
            with transaction(self.store) as db:
                deadline.check()
                if not self.store.halt_reason():
                    raise BotError('REVIEW_SCOPE_CHANGED',409)
                for cid,actual in proved.items():
                    current=self.store.intent(cid)
                    if current['state']!='NEW' or json.loads(current['response']).get('algoId')!=reviewed[cid]:
                        raise BotError('REVIEW_SCOPE_CHANGED',409)
                    self.store.update(cid,actual['algoStatus'],actual,transaction=db)
                deadline.check()
        return dict(state='GRID_DELIVERIES_RECONCILED',session_id=s['id'],order_sent=False,entry_halt_cleared=False)

    def _closed_grid_entry_halt(self, s, reviewed=None, deadline=None):
        from agentrader.bot.grid_runner import GRID_OPEN_HALT
        from agentrader.bot.single_recovery import definitely_unsent
        from agentrader.shared.exchange import ExchangeError
        from agentrader.bot.history import _trade_binding
        from agentrader.bot.v2_runner import ALGO_TERMINAL
        from agentrader.bot.execution import TERMINAL
        from agentrader.bot.single_recovery import bind_protection, intent_for, read_bound_algo
        from agentrader.bot.uncertainty import uncertain_financial
        from agentrader.bot.v2_preflight import read_many
        from agentrader.shared.locking import mutation_lock
        from agentrader.shared.restore_fence import review_required

        sid = s['id']
        invalid = BotError('MONITOR_RECONCILIATION_REQUIRED',409)
        reason = self.store.halt_reason()
        opening_halt = reason in (GRID_OPEN_HALT, GRID_OPEN_HALT + ' ' + sid)
        if not opening_halt and reason != 'V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.':
            raise invalid

        def local(db):
            row = db.execute("SELECT rowid FROM control WHERE name='halt' AND value=?",
                (reason,)).fetchone()
            if (not row or self.store.sessions() or uncertain_financial(self.store)
                    or review_required(self.store.path,db)
                    or db.execute("SELECT 1 FROM control WHERE name LIKE 'stream_pending:%'").fetchone()
                    or db.execute("SELECT 1 FROM risk_reservations WHERE state!='RELEASED'").fetchone()
                    or any(r[0] not in TERMINAL for r in db.execute("SELECT DISTINCT state FROM intents"))):
                raise invalid
            return row[0]

        with mutation_lock(self.store.path):
            halt = local(self.store.db)
            if s.get('status')!='CLOSED' or s.get('engine')!='grid-v2' or s.get('active') is not False:
                raise invalid
            plan=self.plans.show(s['plan_ref']['plan_id'],s['plan_ref']['version'])
            proof=s.get('closed_trade_proof') or {}
            if (plan['session_id']!=sid or plan['action_id']!=s['entry_id'] or plan['state']!='CLOSED'
                    or plan['digest']!=digest(s['plan'])):
                raise invalid
            runner=runner_for(self.plans,self.x,self.limits,s)
            runner._check_grid_proposals(s)
            if runner.book.state(sid)!='RELEASED':
                raise invalid
            deliveries={}
            if opening_halt:
                if proof or runner._grid_algos(s) or len(s['orders']) != 1:
                    raise invalid
                order = s['orders'][0]
                proposal = order['proposal']
                params = proposal['params']
                if (order['kind'] != 'SEED' or proposal['path'] != '/fapi/v1/order'
                        or params.get('newClientOrderId') != s['entry_id'] or params['symbol'] != s['symbol']):
                    raise invalid
                intent = intent_for(self.store, proposal)
                projection = runner.journal.get(s['entry_id'])
                if (not intent or intent['state'] != 'REJECTED' or projection['owner'] != sid
                        or projection['status'] != 'REJECTED' or number(projection['filled']) != 0):
                    raise invalid
                if reason == GRID_OPEN_HALT:
                    # Older releases stored a generic opening reason. Only the latest
                    # committed entry claim can explain it while all entries are halted.
                    latest = self.store.db.execute("""SELECT payload FROM events
                        WHERE event='plan_entry_claimed' ORDER BY rowid DESC LIMIT 1""").fetchone()
                    if not latest or json.loads(latest[0]).get('session_id') != sid:
                        raise invalid
                if definitely_unsent(intent):
                    runner._require_absent(s, proposal)
                    deliveries[s['entry_id']] = 'NOT_SENT'
                else:
                    # Prior GRID versions persisted the cell projection over the rejection.
                    # Review its terminal account effects without upgrading its delivery status.
                    legacy = params | dict(clientOrderId=s['entry_id'], origQty=params['quantity'],
                                           executedQty='0', status='REJECTED')
                    now = int(time.time()*1000) + getattr(self.x, 'offset_ms', 0)
                    start = s['started_ms']
                    if (reason != GRID_OPEN_HALT or json.loads(intent['response'] or 'null') != legacy
                            or not 0 <= now-start <= 86400000):
                        raise invalid
                    try:
                        self.x.get(proposal['path'], dict(symbol=s['symbol'], origClientOrderId=s['entry_id']))
                    except ExchangeError as exc:
                        if exc.code != -2013:
                            raise
                    else:
                        self.store.update(s['entry_id'], 'REJECTED', legacy | {'broker_observed':True})
                        raise invalid
                    window = dict(symbol=s['symbol'], startTime=start, endTime=now, limit=100)
                    history = read_many(self.x, (('/fapi/v1/allOrders',window),('/fapi/v1/userTrades',window)))
                    if any(rows != [] for rows in history):
                        raise invalid
                    deliveries[s['entry_id']] = 'LEGACY_REJECTED_NO_BROKER_ACTIVITY'
            elif (not proof.get('trades')
                    or digest({k:v for k,v in proof.items() if k!='digest'})!=proof.get('digest')
                    or any(proof.get(k)!=v for k,v in _trade_binding(s).items())):
                raise invalid
            for p in runner._grid_algos(s):
                intent=intent_for(self.store,p)
                if not intent or intent['state'] not in ALGO_TERMINAL:
                    raise invalid
                ack=json.loads(intent['response'])
                actual=read_bound_algo(self.x,p['params'],ack)
                bind_protection(actual,p['params'],ack)
                if actual['algoStatus']!=intent['state'] or not ack.get('algoId'):
                    raise invalid
                deliveries[p['params']['clientAlgoId']]=[ack['algoId'],actual['algoStatus']]
            data=dict(halt_row=halt,session_id=sid,trade_digest=proof.get('digest'),deliveries=deliveries)
            if reviewed is not None and reviewed!=data:
                raise BotError('REVIEW_SCOPE_CHANGED',409)
            started=time.monotonic()
            positions,orders,algos=read_many(self.x,(('/fapi/v3/positionRisk',None),
                ('/fapi/v1/openOrders',None),('/fapi/v1/openAlgoOrders',None)))
            if (not all(isinstance(v,list) for v in (positions,orders,algos)) or orders or algos
                    or any(number(p['positionAmt']) for p in positions)):
                raise invalid
            if deadline is None:
                return data
            with transaction(self.store) as db:
                deadline.check()
                if local(db)!=halt or time.monotonic()-started>self.limits.max_age_seconds:
                    raise invalid
                if db.execute("DELETE FROM control WHERE name='halt' AND rowid=?",(halt,)).rowcount!=1:
                    raise invalid
                deadline.check()
            return dict(state='ENTRY_HALT_CLEARED',session_id=sid,halt_row=halt,order_sent=False)

    def _closed_single_deliveries(self, s):
        from agentrader.bot.history import _trade_binding
        from agentrader.bot.single_evidence import declared_protections, read_session_evidence
        from agentrader.bot.single_recovery import intent_for

        proof = s.get('closed_trade_proof') or {}
        plan = self.plans.show(s['plan_ref']['plan_id'], s['plan_ref']['version'])
        evidence = read_session_evidence(self.store.db, s['id'])
        if (s['status'] != 'CLOSED' or s['active'] or not evidence or plan['state'] != 'CLOSED'
                or plan['session_id'] != s['id'] or plan['action_id'] != s['entry_id']
                or digest(s['plan']) != plan['digest'] or not proof.get('trades')
                or proof.get('digest') != digest({k:v for k,v in proof.items() if k!='digest'})
                or any(proof.get(k) != v for k,v in _trade_binding(s).items())
                or not self.store.db.execute("SELECT 1 FROM risk_reservations WHERE reservation_id=? AND account_ref=? AND state='RELEASED'",
                                             (s['id'],self.account_ref)).fetchone()):
            raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
        deliveries = {}
        for proposal in declared_protections(s):
            intent = intent_for(self.store, proposal)
            if not intent or intent['state'] != 'NEW':
                continue
            cid = proposal['params']['clientAlgoId']
            prior = evidence[1]['orders'].get(cid, {})
            if (prior.get('verified') not in ('EXPIRED','FINISHED','CANCELED')
                    or prior.get('unresolved') or prior.get('child_pending') or not prior.get('algo_id')
                    or json.loads(intent['response'] or '{}').get('algoId') != prior['algo_id']):
                raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
            deliveries[cid] = [prior['algo_id'], prior['verified']]
        if not deliveries:
            raise BotError('REVIEW_SCOPE_CHANGED',409)
        return dict(proof=proof['digest'], deliveries=deliveries)

    def _resume_after_terminal_recovery(self,s,deadline,*,deliveries_only=None):
        from decimal import Decimal
        from agentrader.bot.uncertainty import uncertain_financial
        from agentrader.bot.v2_preflight import read_many
        from agentrader.shared.locking import mutation_lock
        from agentrader.shared.restore_fence import review_required

        sid=s['id']
        marker='terminal_recovery_halt:'+sid
        with mutation_lock(self.store.path):
            deadline.check()
            started=time.monotonic()
            from agentrader.bot.single_evidence import declared_protections
            from agentrader.bot.single_recovery import intent_for
            runner=runner_for(self.plans,self.x,self.limits,s)
            journal=runner._protection_journal(s)
            verified = {}
            if deliveries_only is not None and self._closed_single_deliveries(s) != deliveries_only:
                raise BotError('REVIEW_SCOPE_CHANGED',409)
            for proposal in declared_protections(s):
                cid=proposal['params']['clientAlgoId']
                intent=intent_for(self.store,proposal)
                if not intent or intent['state']!='NEW':
                    continue
                prior=journal.order(cid)
                if (prior.get('verified') not in ('EXPIRED','FINISHED','CANCELED') or prior.get('unresolved')
                        or prior.get('child_pending') or not prior.get('algo_id')):
                    raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
                detail=self.x.get('/fapi/v1/algoOrder',{'clientAlgoId':cid})
                actual=runner._review_protection(s,proposal,detail)
                if actual['algoStatus']!=prior['verified'] or actual['algoId']!=prior['algo_id']:
                    raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
                if deliveries_only is None:
                    journal.reconcile_delivery(proposal,actual)
                else:
                    verified[cid] = actual
            if deliveries_only is not None:
                from agentrader.bot.single_recovery import raw_order
                with transaction(self.store) as db:
                    deadline.check()
                    session = db.execute('SELECT body FROM managed_sessions WHERE session_id=? AND active=0',
                                         (sid,)).fetchone()
                    if (not session or json.loads(session[0]) != s
                            or verified.keys() != deliveries_only['deliveries'].keys()):
                        raise BotError('REVIEW_SCOPE_CHANGED',409)
                    for cid, actual in verified.items():
                        current = self.store.intent(cid)
                        if (not current or current['state'] != 'NEW'
                                or json.loads(current['response'] or '{}').get('algoId') != actual['algoId']):
                            raise BotError('REVIEW_SCOPE_CHANGED',409)
                        self.store.update(cid, actual['algoStatus'], raw_order(actual), transaction=db)
                    deadline.check()
                return dict(state='SINGLE_DELIVERIES_RECONCILED',session_id=sid,order_sent=False,
                            entry_halt_cleared=False)
            started=time.monotonic()
            positions,orders,algos=read_many(self.x,(('/fapi/v3/positionRisk',None),
                                              ('/fapi/v1/openOrders',None),('/fapi/v1/openAlgoOrders',None)))
            if (not all(isinstance(rows,list) for rows in (positions,orders,algos)) or orders or algos
                    or any(Decimal(str(row['positionAmt']))!=0 for row in positions)):
                raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
            with transaction(self.store) as db:
                deadline.check()
                saved=db.execute('SELECT value FROM control WHERE name=?',(marker,)).fetchone()
                halt=db.execute("SELECT rowid FROM control WHERE name='halt' AND value=?",
                                ('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.',)).fetchone()
                reservation=db.execute('SELECT state FROM risk_reservations WHERE reservation_id=? AND account_ref=?',
                                       (sid,self.account_ref)).fetchone()
                if (not saved or not halt or saved[0]!=str(halt[0]) or not reservation or reservation[0]!='RELEASED'
                        or self.store.sessions() or uncertain_financial(self.store) or review_required(self.store.path,db)
                        or db.execute("SELECT 1 FROM control WHERE name LIKE 'stream_pending:%'").fetchone()
                        or db.execute("SELECT 1 FROM risk_reservations WHERE state IN ('RESERVED','COMMITTED')").fetchone()
                        or db.execute("SELECT 1 FROM intents WHERE state IN ('NEW','PARTIALLY_FILLED','PREPARED')").fetchone()
                        or time.monotonic()-started>self.limits.max_age_seconds):
                    raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
                db.execute("DELETE FROM control WHERE name IN ('halt',?,?,?)",
                           (marker,'bot_monitor_paused:'+sid,'bot_monitor_retry:'+sid))
                deadline.check()
        return dict(state='MONITOR_RESUMED',session_id=sid,reconciled_state='CLOSED',order_sent=False,entry_halt_cleared=True)

    def _confirm_control(self,payload,deadline):
        s=(self.owned_session(payload['session_id'],terminal_recovery=True) if payload['kind']=='RESUME_MONITOR'
           else self.owned_session(payload['session_id']))
        if payload['kind']=='RESUME_MONITOR':
            if s.get('status')=='CLOSED':
                return self._resume_after_terminal_recovery(s,deadline)
            from agentrader.bot.uncertainty import uncertain_financial
            from agentrader.bot.strategy_market import capture_strategy_marks
            from agentrader.shared.errors import MarketDataDeferred
            from agentrader.bot.single_recovery import ProtectionEvidenceError
            from agentrader.bot.close_status import unresolved_closes
            if s.get('engine') == 'v2' and uncertain_financial(self.store):
                runner_for(self.plans, self.x, self.limits, s).observe_uncertain_entry(s)
            if uncertain_financial(self.store):raise BotError('MONITOR_UNCERTAIN_MUTATION',409)
            pause_key = 'bot_monitor_paused:'+s['id']
            health_key = 'runtime_health:'+s['id']
            mark_key = 'strategy_mark_time:'+s['id']

            def monitor_state(db):
                return dict(db.execute("SELECT name,value FROM control WHERE name IN (?,?,?,'halt')",
                                       (pause_key, health_key, 'service_stop:'+s['id'])))

            before = monitor_state(self.store.db)
            management_halt = self.store.db.execute("SELECT rowid FROM control WHERE name='halt' AND value=?",
                ('V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.',)).fetchone()
            sole_session = [row['id'] for row in self.store.sessions()] == [s['id']]
            started = time.monotonic()
            self.x.sync_time()
            runner=runner_for(self.plans,self.x,self.limits,s)
            from agentrader.shared.runtime import monitor_baseline_reconciled, monitor_session
            try:
                with capture_strategy_marks(self.store, s['id']) as marks:
                    baseline=next(monitor_session(runner,s['id'],execute=False,iterations=1))
            except ProtectionEvidenceError as error:
                if pause_key in before and not error.temporal:
                    observed = time.time()
                    closing = unresolved_closes(self.store,s,runner.account_ref,runner.service.owner,failure=error)
                    diagnostic = {'category':'PROTECTION_EVIDENCE'}
                    self.store.runtime_health(s['id'],dict(state='SESSION_REVIEW_REQUIRED',
                        service_stopped=True,diagnostic=diagnostic,close_status=closing),observed)
                raise
            closing = baseline.get('close_status', [])
            if (baseline.get('state')=='CLOSED' and baseline.get('session_id')==s['id'] and s.get('engine')=='v2'
                    and not baseline.get('executed')):
                with transaction(self.store) as db:
                    deadline.check()
                    released=db.execute("SELECT 1 FROM risk_reservations WHERE reservation_id=? AND account_ref=? AND state='RELEASED'",
                                        (s['id'],self.account_ref)).fetchone()
                    if (released and management_halt and sole_session and pause_key in before
                            and not self.store.sessions() and not uncertain_financial(self.store)):
                        db.execute("""INSERT OR IGNORE INTO control(name,value)
                            SELECT ?,CAST(rowid AS TEXT) FROM control WHERE name='halt' AND rowid=? AND value=?""",
                            ('terminal_recovery_halt:'+s['id'],management_halt[0],before.get('halt')))
                return dict(state='SESSION_CLOSED',session_id=s['id'],reconciled_state='CLOSED',
                            order_sent=False,entry_halt_cleared=False)
            temporal_rejection = any(order.get('temporal_rejection') for leg in closing
                                     for order in leg.get('local_protections', []))
            if (baseline.get('service_stopped') or temporal_rejection
                    or not monitor_baseline_reconciled(baseline, s['id'])):
                if pause_key in before and closing:
                    self.store.runtime_health(s['id'],dict(state='SESSION_REVIEW_REQUIRED',
                        service_stopped=True,diagnostic={'category':'PROTECTION_EVIDENCE'},
                        close_status=closing),time.time())
                raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
            mark = marks[-1] if marks else None
            from agentrader.bot.single_evidence import read_session_evidence
            verified = baseline.get('status')=='protected' and baseline.get('protections_verified',0)>=2
            if (management_halt and sole_session and s['engine']=='v2' and not closing
                    and 'service_stop:'+s['id'] not in before and s['status']=='MANAGING_WITHOUT_STOP'
                    and baseline.get('status')=='without_stop' and s['plan']['stop'] is None):
                from agentrader.bot.account_ownership import AccountOwnership
                account = self.x.get('/fapi/v3/account')
                if not isinstance(account,dict) or not isinstance(account.get('positions'),list):
                    raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
                legs = AccountOwnership(runner).verify(account_positions=account['positions'])['sessions']
                verified = (len(legs)==1 and legs[0]['session_id']==s['id']
                            and legs[0].get('stop_disabled') and legs[0].get('isolated_risk_reserved'))
            with transaction(self.store) as db:
                deadline.check()
                evidence = read_session_evidence(db, s['id'])
                if (evidence[0] if evidence else 0) != baseline.get('protection_revision', 0):
                    raise BotError('MONITOR_RECONCILIATION_REQUIRED', 409)
                if uncertain_financial(self.store):
                    raise BotError('MONITOR_UNCERTAIN_MUTATION', 409)
                current_mark = db.execute('SELECT value FROM control WHERE name=?', (mark_key,)).fetchone()
                if (monitor_state(db) != before or mark is None or current_mark is None
                        or current_mark[0] != str(mark.timestamp)
                        or not 0 <= time.monotonic() - started <= self.limits.max_age_seconds):
                    raise BotError('MONITOR_RECONCILIATION_REQUIRED', 409)
                try:
                    mark.check()
                except MarketDataDeferred:
                    raise BotError('MONITOR_RECONCILIATION_REQUIRED', 409) from None
                db.execute('DELETE FROM control WHERE name IN (?,?)',(pause_key,'bot_monitor_retry:'+s['id']))
                active=self.store.sessions()
                cleared=False
                if management_halt and sole_session and verified and len(active)==1 and active[0]['id']==s['id']:
                    cleared=db.execute("DELETE FROM control WHERE name='halt' AND rowid=? AND value=?",
                        (management_halt[0],before['halt'])).rowcount==1
                deadline.check()
            return dict(state='MONITOR_RESUMED',session_id=s['id'],reconciled_state=baseline['state'],order_sent=False,entry_halt_cleared=cleared)
        if payload['kind']=='HALT_ENTRY':
            return self.plans.cancel(s['plan_ref']['plan_id'],s['plan_ref']['version'],self.settings.owner,deadline=deadline)
        report = runner_for(self.plans,self.x,self.limits,s).stop(
            s['id'],close_position=payload['close_position'],execute=True,deadline=deadline)
        handoff = (s.get('engine') == 'grid-v2' and report['state'] == 'GRID_CLOSE_SUBMITTED' or
                   s.get('engine') == 'neutral-v2' and report['state'] in ('NEUTRAL_CLOSE_SUBMITTED','MONITOR_BUDGET_DEFERRED'))
        if handoff and payload['close_position']:
            # The reviewed close entered STOPPING. Hand terminal reconciliation
            # back to the worker even if the earlier entry turn was paused.
            from agentrader.bot.uncertainty import uncertain_financial
            with transaction(self.store) as db:
                current = self.store.active_session(s['id'])
                if current and current['phase']=='STOPPING' and not uncertain_financial(self.store):
                    db.execute('DELETE FROM control WHERE name=?', ('bot_monitor_paused:'+s['id'],))
        return report

    def confirm(self,inbox,p,execute):
        from agentrader.shared.restore_fence import REQUIRED, review_required
        if review_required(self.store.path, self.store.db):raise BotError(REQUIRED,409)
        if not execute:raise BotError('BOT_WORKER_READ_ONLY',409)
        job=inbox.row(p['review_id']);r=json.loads(job['result']) if job['result'] else None
        if job['state']!='SUCCEEDED' or job['action'] not in ('PREVIEW_PLAN','PREVIEW_PLAN_AUTHORIZATION','PREVIEW_COMMAND','PREVIEW_CONTROL') or not r:raise BotError('REVIEW_NOT_READY')
        core={k:v for k,v in r.items() if k!='review_digest'}
        if r['review_digest']!=checksum(core) or p['review_digest']!=r['review_digest'] or p['account_ref']!=self.account_ref or r['account_ref']!=self.account_ref:raise BotError('REVIEW_SCOPE_CHANGED',409)
        from agentrader.shared.error_records import current_attempt
        if (attempt := current_attempt()) is not None:
            body = r.get('payload')
            attempt.input(body, 'review_input')
            if type(body) is dict:
                attempt.correlate(command_id=body.get('command_id'))
            data = r.get('data')
            command = data.get('request') if type(data) is dict else None
            if type(command) is dict:
                attempt.input(command, 'review_input')
                operation = command.get('operation')
                if type(operation) is str and operation in OPERATIONS:
                    attempt.record['operation'] = operation
        deadline = command_deadline(r, self.clock)
        if deadline.remaining()<=0 or r['risk_limits']!=self.risk():raise BotError('REVIEW_EXPIRED_OR_RISK_CHANGED',409)
        # Keep the reviewed consent window separate from this worker turn.
        from copy import copy
        reviewed_deadline = copy(deadline)
        review_gate = getattr(self, 'review_gate', None)
        if review_gate is not None:
            bound = review_gate(r)
            if bound is not None:
                deadline.monotonic_until=min(deadline.monotonic_until,bound.monotonic_until)
                deadline.expires_at=min(deadline.expires_at,bound.expires_at)
        # Consume the worker's receipt before any action. Losing this transaction's
        # subsequent result requires a fresh preview; replay cannot authorize it.
        with transaction(self.store) as db:
            if (not db.execute("SELECT 1 FROM sqlite_schema WHERE name='terminal_review_receipts'").fetchone()
                    or db.execute('DELETE FROM terminal_review_receipts WHERE job_id=? AND digest=?',
                                  (p['review_id'], r['review_digest'])).rowcount != 1):
                raise BotError('REVIEW_NOT_OUTSTANDING',409)
        payload=r['payload']
        if r['kind']=='COMMAND':
            with execution_authority(deadline):
                return self.commands.apply(payload['command_id'],payload['digest'],execute=True,
                                           defer_close_cleanup=review_gate is not None)
        if r['kind']=='CONTROL':
            from agentrader.bot.history import IncompleteHistory
            from agentrader.bot.single_recovery import ProtectionEvidenceError

            try:
                if payload['kind']=='REVIEW_ENTRY_HALT':
                    current=self.owned_session(payload['session_id'],terminal_recovery=True)
                    return self._closed_grid_entry_halt(current,r['data']['recovery'],deadline)
                if payload['kind']=='RESUME_MONITOR':
                    current=self.owned_session(payload['session_id'],terminal_recovery=True)
                    if current.get('status')=='CLOSED' and r['data'].get('state')!='CLOSED':
                        raise BotError('REVIEW_SCOPE_CHANGED',409)
                    if 'single_deliveries' in r['data']:
                        return self._resume_after_terminal_recovery(current, deadline,
                            deliveries_only=r['data']['single_deliveries'])
                    if current.get('status')=='CLOSED' and current.get('engine')=='grid-v2':
                        return self._reconcile_closed_grid(current,r['data'].get('deliveries'),deadline)
                return self._confirm_control(payload,deadline)
            except (IncompleteHistory, ProtectionEvidenceError):
                if payload['kind'] == 'RESUME_MONITOR':
                    # Resume's baseline is read-only and has no broker send right.
                    raise BotError('BOT_VALIDATION_OR_PREFLIGHT_REJECTED') from None
                raise
            except MutationDeadlineExpired:
                raise BotError('REVIEW_EXPIRED_OR_RISK_CHANGED',409) from None
        self.check_source(payload['draft'])
        row=self.plans.show(payload['plan_id'],payload['version']);plan=row['plan']
        if row['digest']!=payload['plan_digest'] or row['state']!='PENDING_APPROVAL':raise BotError('PLAN_AUTHORITY_CHANGED',409)
        from agentrader.bot.preflight_identity import PreflightChanged
        runner=plan_runner(self.plans,self.x,self.limits,plan,decision_only=True)

        def authorize(_db=None):
            token=secrets.token_urlsafe(32)
            try:
                with (transaction(self.store) if _db is None else nullcontext(_db)) as db:
                    deadline.check()
                    current=self.plans.row(db,plan['plan_id'],plan['version'])
                    if current['state']!='PENDING_APPROVAL' or current['digest']!=row['digest']:raise BotError('PLAN_AUTHORITY_CHANGED',409)
                    db.execute('UPDATE plan_versions SET token_hash=? WHERE plan_id=? AND version=?',(hashlib.sha256(token.encode()).hexdigest(),plan['plan_id'],plan['version']))
                    self.plans.event(db,'authenticated_terminal_consent',dict(review_id=p['review_id'],review_digest=p['review_digest'],account_ref=self.account_ref))
                    deferred_neutral = (review_gate is not None and not payload.get('authorize_only')
                                       and plan['execution']['strategy'] == 'NEUTRAL_GRID')
                    approval_deadline = reviewed_deadline if deferred_neutral else deadline
                    result = self.plans.authorize(plan['plan_id'],plan['version'],token,'approve',self.settings.owner,
                                                  ttl=60, deadline=approval_deadline, _db=db)
                    deadline.check()
                self.confirmed_plan = (plan['plan_id'], plan['version'], row['digest'])
                return result
            except MutationDeadlineExpired:
                raise BotError('REVIEW_EXPIRED_OR_RISK_CHANGED',409) from None

        if plan['execution']['strategy']=='SINGLE' and not payload.get('authorize_only'):
            if attempt is not None:
                data = r['data']
                attempt.input({'price': data.get('preflight_mark'),
                               'reference_price': plan['entry']['reference_price'],
                               'quantity': data['preflight'].get('quantity')}, 'approved_preflight')
            try:
                return runner.open(plan['plan_id'],plan['version'],execute=True,
                                   expected_preflight=r['data']['fingerprint'],entry_deadline=deadline,_authorize=authorize,
                                   defer_entry_management=review_gate is not None, confirmation_id=inbox.confirmation_id(p['review_id']))
            except PreflightChanged:
                raise BotError('PLAN_PREFLIGHT_CHANGED',409) from None

        if plan['execution']['strategy'] in ('GRID', 'NEUTRAL_GRID') and not payload.get('authorize_only'):
            handoff = ('defer_seed_management' if plan['execution']['strategy']=='GRID' else 'defer_management')
            try:
                return runner.open(plan['plan_id'], plan['version'], execute=True,
                                   expected_preflight=r['data']['fingerprint'], entry_deadline=deadline,
                                   _authorize=authorize, **{handoff: review_gate is not None})
            except PreflightChanged:
                raise BotError('PLAN_PREFLIGHT_CHANGED',409) from None
        compiled=compile_plan(plan,runner._snapshot(plan['symbol']),self.limits)
        if compiled['state']!='READY' or fingerprint(compiled)!=r['data']['fingerprint']:raise BotError('PLAN_PREFLIGHT_CHANGED',409)
        authorization=authorize()
        if payload.get('authorize_only'):return authorization|{'plan_id':plan['plan_id'],'version':plan['version'],'order_sent':False}
        try:
            return runner.open(plan['plan_id'],plan['version'],execute=True,
                               expected_preflight=r['data']['fingerprint'], entry_deadline=deadline)
        except PreflightChanged:
            # This exception is guaranteed before reserve/claim/POST. Revoke
            # the unused authority so a fresh preview is not blocked by its slot.
            self.plans.cancel(plan['plan_id'],plan['version'],self.settings.owner)
            raise BotError('PLAN_PREFLIGHT_CHANGED',409) from None

    def perform(self,inbox,job,execute=False):
        p=json.loads(job['payload']);action=job['action']
        if action=='CONTEXT':
            return dict(account_ref=self.account_ref,environment='demo',product='USD-M',risk_limits=self.risk(),operations=[op for op in OPERATIONS if op not in ('EXECUTE_V1_PLAN','RUN_SINGLE_PLAN')])
        if action=='SNAPSHOT':return self.snapshot(p['symbol'])
        if action=='COMMAND_DETAIL':return self._web_command(self.commands.show(p['command_id']))
        if action=='ANALYZE_PLAN':return self.analyze_plan(p['draft'],job['job_id'])
        if action=='SAVE_PLAN':return self.save_plan(p['draft'],job['job_id'])
        if action=='PREVIEW_PLAN_AUTHORIZATION':return self.prepare_plan(p['draft'],job['job_id'],authorize_only=True)
        if action=='PREVIEW_PLAN':return self.prepare_plan(p['draft'],job['job_id'])
        if action=='PREVIEW_COMMAND':
            prepared=self.prepare_command(p,job['job_id'])
            return self.review('COMMAND',dict(command_id=prepared['command_id'],digest=prepared['digest']),prepared,job['job_id'])
        if action=='READ_COMMAND':
            if p['operation'] not in OPERATIONS or OPERATIONS[p['operation']]['mutates']:raise BotError('READ_ONLY_OPERATION_REQUIRED')
            r=self.prepare_command(p,job['job_id'])
            return self.commands.apply(r['command_id'],r['digest'],execute=False)
        if action=='CONFIRM':return self.confirm(inbox,p,execute)
        if action=='RECONCILE':return self.commands.reconcile(p['command_id'])
        if action=='PREVIEW_CONTROL':
            if p['kind'] not in ('HALT_ENTRY','STOP_GRID','RESUME_MONITOR','REVIEW_ENTRY_HALT') or type(p['close_position']) is not bool:raise BotError('INVALID_CONTROL')
            s=self.owned_session(p['session_id'],terminal_recovery=p['kind'] in ('RESUME_MONITOR','REVIEW_ENTRY_HALT'))
            if p['kind']=='STOP_GRID' and s.get('engine') not in ('grid-v2','neutral-v2'):raise BotError('GRID_SESSION_REQUIRED')
            data=dict(session_id=s['id'],symbol=s['symbol'],engine=s.get('engine'),state=s.get('status'))
            if p['kind']=='REVIEW_ENTRY_HALT':
                if p['close_position']:raise BotError('INVALID_CONTROL')
                data['recovery']=self._closed_grid_entry_halt(s)
            if (p['kind']=='RESUME_MONITOR' and s.get('status')=='CLOSED' and s.get('engine')=='v2'
                    and not self.store.db.execute('SELECT 1 FROM control WHERE name=?',
                                                  ('terminal_recovery_halt:'+s['id'],)).fetchone()):
                if p['close_position']:raise BotError('INVALID_CONTROL')
                data['single_deliveries']=self._closed_single_deliveries(s)
            if p['kind']=='RESUME_MONITOR' and s.get('status')=='CLOSED' and s.get('engine')=='grid-v2':
                if p['close_position']:raise BotError('INVALID_CONTROL')
                data['deliveries']=self._closed_grid_deliveries(s)
            return self.review('CONTROL',p,data,job['job_id'])
        raise BotError('INVALID_BOT_JOB')
