"""Read-only lot and ownership evidence for an existing MARKET close path."""
import json

from agentrader.bot.lot_rules import order_lots
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.bot.risk import number
from agentrader.bot.single_recovery import (
    ProtectionEvidenceError, bind_protection, broker_id, corroborate_protection, read_protection_conflicts,
)
from agentrader.shared.exchange import ExchangeError


def _protection_intents(store, session, owner):
    proposals = [*session.get('protections',[]),
                 *(row['proposal'] for row in session.get('stop_transitions',[])),
                 *(row['proposal'] for row in session.get('restore_retired_protections',[]))]
    if session.get('engine')=='v2' and owner is not None:
        if session.get('pending_target'):
            proposals.append(session['pending_target']['proposal'])
        from agentrader.bot.native_trailing import session_proposals
        proposals.extend(session_proposals(store,session,session['account_ref'],owner,include_rejected=True))
    declared={p['params']['clientAlgoId']:p['params'] for p in proposals}
    for cid,expected in declared.items():
        intent=store.intent(cid)
        if intent is None or intent['path']!='/fapi/v1/algoOrder':
            continue
        params=json.loads(intent['params'])
        if params.get('clientAlgoId')!=cid or params.get('symbol')!=session['symbol']:
            continue
        prior=json.loads(intent['response'] or 'null') or {}
        yield cid,params,intent['state'],prior,expected==params


def protection_status(store,session,position_side,observed,open_algos,*,owner=None,failure=None):
    broker=[]
    local=[]
    conflicts=read_protection_conflicts(store,session['id']) if observed else {}
    from agentrader.bot.single_evidence import read_session_evidence, timed_observation
    proof = read_session_evidence(store.db, session['id']) if session.get('engine') == 'v2' else None
    canonical = proof[1]['orders'] if proof else {}
    for cid,params,state,prior,scope_matches in _protection_intents(store,session,owner):
        if params.get('positionSide')!=position_side:
            continue
        kind=params['type']
        evidence = canonical.get(cid)
        if evidence:
            delivery = prior.get('delivery_status', evidence['delivery'])
            prior = evidence['last'] | {key: prior[key] for key in ('delivery_status', 'code') if key in prior}
            if delivery is not None:
                prior['delivery_status'] = delivery
        previous=({'algo_id':prior['algoId'],'state':prior.get('algoStatus')}
                  if scope_matches and type(prior.get('algoId')) is int and prior['algoId']>0 else None)
        record={'client_algo_id':cid,'type':kind,'intent_state':state,
                      'delivery_status':prior.get('delivery_status'),
                      'response_code':prior.get('code') if type(prior.get('code')) is int else None,
                      'last_broker_record':previous,'evidence_status':'MISSING'}
        local.append(record)
        if evidence and (evidence['unresolved'] or evidence.get('pending_detail') or evidence.get('child_pending')):
            record.update(evidence['failure'] or {'evidence_status':'UNVERIFIED'})
            continue
        if scope_matches and failure is not None and cid == failure.client_id:
            record.update(failure.status_fields())
            continue
        row=observed.get(cid)
        if row is None or 'algoId' not in row:
            if prior.get('delivery_status')=='NOT_SENT':
                record['evidence_status']='NOT_SENT'
            continue
        if session.get('engine') == 'v2' and not (evidence and timed_observation(evidence)):
            continue
        try:
            record['observed_broker_record']={'algo_id':broker_id(row,'algoId'),'state':row.get('algoStatus')}
            if not scope_matches:
                raise ValueError('Koruma niyeti oturum kapsamıyla uyuşmuyor.')
            detail=bind_protection(row,params,prior)
            if open_algos is None:
                continue
            if evidence and (detail.get('updateTime') != evidence['detail_ms']
                    or detail['algoStatus'] == 'NEW' and not any(
                        entry.get('clientAlgoId') == cid and entry.get('updateTime') == evidence['list_ms']
                        for entry in open_algos if isinstance(entry, dict))):
                continue
            corroborate_protection(detail,open_algos,params,prior,conflict=conflicts.get(cid))
        except ProtectionEvidenceError as error:
            record.update(error.status_fields())
            continue
        except (ValueError,KeyError):
            record['evidence_status']='UNVERIFIED'
            continue
        record['evidence_status']='VERIFIED'
        broker.append({'client_algo_id':cid,'type':kind,'state':detail['algoStatus'],'broker_algo_id':detail['algoId']})
    return broker,local


def read_open_protections(exchange, algos, *, symbol=None):
    if algos:
        try:
            opened=exchange.get('/fapi/v1/openAlgoOrders', {'symbol':symbol} if symbol else None)
            if isinstance(opened,list):
                return opened
        except ExchangeError:
            pass  # Missing corroboration must not be presented as broker verification.
    return None


def close_status(session, position_side, amount, info, algos, reserve, pending=(), *, store, open_algos, owner,
                 failure=None, exposure=None):
    filters = {row['filterType']: row for row in info['filters']}
    market = filters.get('MARKET_LOT_SIZE')
    quantity = exposure.available if exposure is not None else abs(amount)
    chunk = number(0)
    reason = None
    effective = None
    try:
        lots = order_lots(filters, market=True)
        effective = {'min_qty': str(lots.decimal(lots.first)), 'max_qty': str(lots.decimal(lots.last)),
                     'step_size': str(lots.decimal(lots.step))}
        if quantity:
            if quantity < lots.decimal(lots.first):
                reason = 'BELOW_MARKET_MINIMUM'
            else:
                chunk = lots.close_chunk(quantity)
                if not chunk:
                    reason = 'MARKET_LOT_PARTITION_UNAVAILABLE'
    except PreflightRejection:
        reason = 'MARKET_LOT_FILTERS_INCOMPATIBLE'
    orders = list(pending)
    blocked = bool(orders) if exposure is None else bool(exposure.reduction_blocker or
                                                         exposure.reserved and not quantity)
    protections,local=protection_status(store,session,position_side,algos,open_algos,owner=owner,failure=failure)
    return {
        'session_id': session['id'], 'symbol': session['symbol'], 'position_side': position_side,
        'direction': 'LONG' if amount > 0 else 'SHORT' if amount < 0 else None,
        'broker_verified': {'position_amount': str(amount), 'protections': protections,
                            'market_lot': ({'min_qty': str(market['minQty']), 'max_qty': str(market['maxQty']),
                                            'step_size': str(market['stepSize'])} if market is not None else None)},
        'effective_lot': effective, 'next_quantity': str(chunk if not blocked else 0),
        'blocker': 'CLOSE_ORDER_PENDING' if blocked else reason,
        **({'pending_plan_exit': dict(remaining=str(exposure.reserved), outside_order=str(quantity))}
           if exposure and exposure.reserved and not exposure.reduction_blocker else {}),
        'lot_blocker': reason, 'pending_orders': orders, 'reservation_state': reserve,
        'local_protections':local,
    }


def pending_close_order(store, client_id, broker_status=None):
    intent = store.intent(client_id)
    return {'client_order_id': client_id, 'intent_state': intent['state'] if intent else None,
            'broker_status': broker_status}


def unresolved_closes(store, session, account_ref, owner, *, failure=None):
    """Local journal evidence for a turn that could not verify the broker view."""
    from agentrader.bot.position_commands import CLOSE, REDUCE, REVERSE, session_actions

    if session.get('account_ref')!=account_ref:
        return []
    proposals = [*session.get('exits', []),
                 *(row['proposal'] for row in session.get('orders', []) if row['kind']=='CLOSE')]
    if session.get('engine')=='v2':
        proposals.extend(row['proposal'] for row in session_actions(store,session,account_ref,owner)
                         if row['operation'] in (CLOSE,REDUCE,REVERSE))
    by_side = {}
    for proposal in proposals:
        params = proposal['params']
        order = pending_close_order(store,params['newClientOrderId'])
        if order['intent_state'] in ('SUBMITTING','UNKNOWN','NEW','PARTIALLY_FILLED','PENDING_CANCEL'):
            by_side.setdefault(params['positionSide'],[]).append(order)
    for cid,params,state,_,scope_matches in _protection_intents(store,session,owner):
        if (state in ('SUBMITTING','UNKNOWN','REJECTED')
                or scope_matches and failure is not None and cid == failure.client_id):
            by_side.setdefault(params['positionSide'],[])
    reserve = store.db.execute('SELECT state FROM risk_reservations WHERE reservation_id=? AND account_ref=?',
                               (session['id'],account_ref)).fetchone() if by_side else None
    return [{'session_id':session['id'],'symbol':session['symbol'],'position_side':side,'direction':None,
             'broker_verified':None,'effective_lot':None,'next_quantity':'0',
             'blocker':'CLOSE_ORDER_UNRESOLVED' if orders else 'PROTECTION_UNRESOLVED',
             'lot_blocker':None,'pending_orders':orders,
             'local_protections':protection_status(store,session,side,{},None,owner=owner,failure=failure)[1],
             'reservation_state':reserve['state'] if reserve else None} for side,orders in by_side.items()]
