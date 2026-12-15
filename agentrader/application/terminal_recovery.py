"""Review and reconcile deliveries for closed sessions without accepting a new entry."""
import json
import time

from .bot_inbox import BotError
from agentrader.bot.account_runtime import runner_for
from agentrader.bot.risk import number
from agentrader.shared.records import digest, transaction


def closed_grid_deliveries(engine,s):
    from agentrader.bot.single_recovery import intent_for

    rows = {}
    plan=engine.plans.show(s['plan_ref']['plan_id'],s['plan_ref']['version'])
    if (plan['session_id']!=s['id'] or plan['action_id']!=s['entry_id'] or digest(s['plan'])!=plan['digest']
            or s['symbol']!=s['plan']['symbol']):
        raise BotError('SESSION_OWNERSHIP_UNVERIFIED')
    runner_for(engine.plans,engine.x,engine.limits,s)._check_grid_proposals(s)
    for proposal in s['protections']:
        intent = intent_for(engine.store,proposal)
        if intent and intent['state']=='NEW':
            ack = json.loads(intent['response'] or '{}')
            cid = proposal['params']['clientAlgoId']
            if ack.get('clientAlgoId')!=cid or type(ack.get('algoId')) is not int or ack['algoId']<=0:
                raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
            rows[cid] = ack['algoId']
    if not rows:
        raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
    return rows


def reconcile_closed_grid(engine,s,reviewed,deadline):
    from agentrader.shared.locking import mutation_lock
    from agentrader.bot.single_recovery import raw_order, bind_protection
    from agentrader.bot.v2_preflight import read_many
    from decimal import Decimal

    with mutation_lock(engine.store.path):
        deadline.check()
        if closed_grid_deliveries(engine, s)!=reviewed or engine.store.sessions() or not s.get('closed_trade_proof'):
            raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
        runner=runner_for(engine.plans,engine.x,engine.limits,s)
        if runner.book.state(s['id'])!='RELEASED':
            raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
        algos=runner._algos(s)
        proved={}
        for proposal in s['protections']:
            cid=proposal['params']['clientAlgoId']
            if cid not in reviewed:
                continue
            actual=raw_order(algos[cid])
            ack=json.loads(engine.store.intent(cid)['response'])
            bind_protection(actual,proposal['params'],ack)
            if (actual.get('algoId')!=reviewed[cid] or actual.get('algoStatus') not in ('EXPIRED','CANCELED')
                    or actual.get('actualOrderId') not in (None,'',0,'0') or Decimal(str(actual.get('triggerTime') or 0))):
                raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
            proved[cid]=actual
        positions,orders,opened=read_many(engine.x,(('/fapi/v3/positionRisk',None),('/fapi/v1/openOrders',None),
                                                  ('/fapi/v1/openAlgoOrders',None)))
        if (not all(isinstance(x,list) for x in (positions,orders,opened)) or orders or opened
                or any(Decimal(str(p['positionAmt'])) for p in positions)):
            raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
        with transaction(engine.store) as db:
            deadline.check()
            if not engine.store.halt_reason():
                raise BotError('REVIEW_SCOPE_CHANGED',409)
            for cid,actual in proved.items():
                current=engine.store.intent(cid)
                if current['state']!='NEW' or json.loads(current['response']).get('algoId')!=reviewed[cid]:
                    raise BotError('REVIEW_SCOPE_CHANGED',409)
                engine.store.update(cid,actual['algoStatus'],actual,transaction=db)
            deadline.check()
    return dict(state='GRID_DELIVERIES_RECONCILED',session_id=s['id'],order_sent=False,entry_halt_cleared=False)


def closed_grid_entry_halt(engine, s, reviewed=None, deadline=None):
    from agentrader.bot.grid_runner import GRID_OPEN_HALT
    from agentrader.bot.single_recovery import definitely_unsent
    from agentrader.shared.exchange import ExchangeError
    from agentrader.bot.history import _trade_binding
    from agentrader.bot.execution_runner import ALGO_TERMINAL
    from agentrader.bot.execution import TERMINAL
    from agentrader.bot.single_recovery import bind_protection, intent_for, read_bound_algo
    from agentrader.bot.uncertainty import uncertain_financial
    from agentrader.bot.v2_preflight import read_many
    from agentrader.shared.locking import mutation_lock
    from agentrader.shared.restore_fence import review_required

    sid = s['id']
    invalid = BotError('MONITOR_RECONCILIATION_REQUIRED',409)
    reason = engine.store.halt_reason()
    opening_halt = reason in (GRID_OPEN_HALT, GRID_OPEN_HALT + ' ' + sid)
    if not opening_halt and reason != 'V2 yönetim kontrolü başarısız; oturum uzlaştırılmalı.':
        raise invalid

    def local(db):
        row = db.execute("SELECT rowid FROM control WHERE name='halt' AND value=?",
            (reason,)).fetchone()
        if (not row or engine.store.sessions() or uncertain_financial(engine.store)
                or review_required(engine.store.path,db)
                or db.execute("SELECT 1 FROM control WHERE name LIKE 'stream_pending:%'").fetchone()
                or db.execute("SELECT 1 FROM risk_reservations WHERE state!='RELEASED'").fetchone()
                or any(r[0] not in TERMINAL for r in db.execute("SELECT DISTINCT state FROM intents"))):
            raise invalid
        return row[0]

    with mutation_lock(engine.store.path):
        halt = local(engine.store.db)
        if s.get('status')!='CLOSED' or s.get('engine')!='grid-v2' or s.get('active') is not False:
            raise invalid
        plan=engine.plans.show(s['plan_ref']['plan_id'],s['plan_ref']['version'])
        proof=s.get('closed_trade_proof') or {}
        if (plan['session_id']!=sid or plan['action_id']!=s['entry_id'] or plan['state']!='CLOSED'
                or plan['digest']!=digest(s['plan'])):
            raise invalid
        runner=runner_for(engine.plans,engine.x,engine.limits,s)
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
            intent = intent_for(engine.store, proposal)
            projection = runner.journal.get(s['entry_id'])
            if (not intent or intent['state'] != 'REJECTED' or projection['owner'] != sid
                    or projection['status'] != 'REJECTED' or number(projection['filled']) != 0):
                raise invalid
            if reason == GRID_OPEN_HALT:
                # Older releases stored a generic opening reason. Only the latest
                # committed entry claim can explain it while all entries are halted.
                latest = engine.store.db.execute("""SELECT payload FROM events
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
                now = int(time.time()*1000) + getattr(engine.x, 'offset_ms', 0)
                start = s['started_ms']
                if (reason != GRID_OPEN_HALT or json.loads(intent['response'] or 'null') != legacy
                        or not 0 <= now-start <= 86400000):
                    raise invalid
                try:
                    engine.x.get(proposal['path'], dict(symbol=s['symbol'], origClientOrderId=s['entry_id']))
                except ExchangeError as exc:
                    if exc.code != -2013:
                        raise
                else:
                    engine.store.update(s['entry_id'], 'REJECTED', legacy | {'broker_observed':True})
                    raise invalid
                window = dict(symbol=s['symbol'], startTime=start, endTime=now, limit=100)
                history = read_many(engine.x, (('/fapi/v1/allOrders',window),('/fapi/v1/userTrades',window)))
                if any(rows != [] for rows in history):
                    raise invalid
                deliveries[s['entry_id']] = 'LEGACY_REJECTED_NO_BROKER_ACTIVITY'
        elif (not proof.get('trades')
                or digest({k:v for k,v in proof.items() if k!='digest'})!=proof.get('digest')
                or any(proof.get(k)!=v for k,v in _trade_binding(s).items())):
            raise invalid
        for p in runner._grid_algos(s):
            intent=intent_for(engine.store,p)
            if not intent or intent['state'] not in ALGO_TERMINAL:
                raise invalid
            ack=json.loads(intent['response'])
            actual=read_bound_algo(engine.x,p['params'],ack)
            bind_protection(actual,p['params'],ack)
            if actual['algoStatus']!=intent['state'] or not ack.get('algoId'):
                raise invalid
            deliveries[p['params']['clientAlgoId']]=[ack['algoId'],actual['algoStatus']]
        data=dict(halt_row=halt,session_id=sid,trade_digest=proof.get('digest'),deliveries=deliveries)
        if reviewed is not None and reviewed!=data:
            raise BotError('REVIEW_SCOPE_CHANGED',409)
        started=time.monotonic()
        positions,orders,algos=read_many(engine.x,(('/fapi/v3/positionRisk',None),
            ('/fapi/v1/openOrders',None),('/fapi/v1/openAlgoOrders',None)))
        if (not all(isinstance(v,list) for v in (positions,orders,algos)) or orders or algos
                or any(number(p['positionAmt']) for p in positions)):
            raise invalid
        if deadline is None:
            return data
        with transaction(engine.store) as db:
            deadline.check()
            if local(db)!=halt or time.monotonic()-started>engine.limits.max_age_seconds:
                raise invalid
            if db.execute("DELETE FROM control WHERE name='halt' AND rowid=?",(halt,)).rowcount!=1:
                raise invalid
            deadline.check()
        return dict(state='ENTRY_HALT_CLEARED',session_id=sid,halt_row=halt,order_sent=False)


def closed_single_deliveries(engine, s):
    from agentrader.bot.history import _trade_binding
    from agentrader.bot.single_evidence import declared_protections, read_session_evidence
    from agentrader.bot.single_recovery import intent_for

    proof = s.get('closed_trade_proof') or {}
    plan = engine.plans.show(s['plan_ref']['plan_id'], s['plan_ref']['version'])
    evidence = read_session_evidence(engine.store.db, s['id'])
    if (s['status'] != 'CLOSED' or s['active'] or not evidence or plan['state'] != 'CLOSED'
            or plan['session_id'] != s['id'] or plan['action_id'] != s['entry_id']
            or digest(s['plan']) != plan['digest'] or not proof.get('trades')
            or proof.get('digest') != digest({k:v for k,v in proof.items() if k!='digest'})
            or any(proof.get(k) != v for k,v in _trade_binding(s).items())
            or not engine.store.db.execute("SELECT 1 FROM risk_reservations WHERE reservation_id=? AND account_ref=? AND state='RELEASED'",
                                         (s['id'],engine.account_ref)).fetchone()):
        raise BotError('MONITOR_RECONCILIATION_REQUIRED',409)
    deliveries = {}
    for proposal in declared_protections(s):
        intent = intent_for(engine.store, proposal)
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
