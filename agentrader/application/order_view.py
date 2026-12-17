"""Read-only links from the account's open orders to already bound terminal sessions."""
import json
from collections import Counter, defaultdict

from agentrader.bot.cancel_commands import normalize, session_orders, verify_owned_terms
from agentrader.bot.native_trailing import session_proposals
from agentrader.bot.risk import number
from agentrader.bot.single_recovery import bind_protection


def _amend(session, role, params, observed):
    if (params['type'] != 'LIMIT' or 'priceMatch' in params or
            params.get('timeInForce') not in ('GTC', 'GTX', 'GTD') or
            number(observed['filled_quantity']) >= number(params['quantity'])):
        return None
    if session['engine'] == 'v2' and role == 'ENTRY':
        if session['plan']['stop'] is not None and session['plan']['targets']:
            return 'PRICE_QUANTITY'
    if session['engine'] == 'grid-v2' and session['phase'] != 'STOPPING':
        if role == 'REDUCE' or (role == 'OPEN' and session['phase'] == 'ACTIVE'):
            return 'QUANTITY'
    return None


def _link(store, row, namespace, session, role, params, paused):
    target, obs = normalize(row, namespace)
    if obs['status'] not in ('NEW', 'PARTIALLY_FILLED'):
        return
    cid = target['client_id']
    amend = None
    if namespace == 'NORMAL':
        expected, prior = verify_owned_terms(store, target, row)
        if (prior.get('orderId') != target['broker_id'] or expected.get('newClientOrderId') != cid or
                any(expected.get(k) != params.get(k) for k in ('symbol', 'side', 'positionSide', 'type'))):
            return
        if expected['type'] == 'LIMIT' and 'priceMatch' not in expected:
            if number(expected['price']) != number(target['price']) or target['tif'] != expected['timeInForce']:
                return
        if not paused:
            amend = _amend(session, role, expected, obs)
    else:
        intent = store.intent(cid)
        if not intent or intent['path'] != '/fapi/v1/algoOrder' or json.loads(intent['params']) != params:
            return
        prior = json.loads(intent['response'] or 'null') or {}
        if prior.get('algoId') != target['broker_id']:
            return
        bind_protection(row, params, prior, source='OPEN_LIST')
    row['management'] = dict(session_id=session['id'], role=role, amend=amend,
                             cancel=role != 'CORE_PROTECTION' and not paused)


def attach_order_management(store, owner, bindings, sessions, orders, algos):
    paused = {s['session_id'] for s in sessions if s['monitor_paused']}
    claims = defaultdict(list)
    for s in bindings.values():
        if s.get('engine') not in ('v2', 'grid-v2', 'neutral-v2'):
            continue
        for params, role in session_orders(s):
            claims[s['symbol'], 'NORMAL', params['newClientOrderId']].append((s, role, params))
        if algos:
            pending = [s['pending_target']['proposal']] if s.get('pending_target') else []
            for proposal in s['protections'] + pending + [t['proposal'] for t in s.get('stop_transitions', [])]:
                p = proposal['params']
                claims[s['symbol'], 'ALGO', p['clientAlgoId']].append((s, 'CORE_PROTECTION', p))
            for proposal in session_proposals(store, s, s['account_ref'], owner):
                p = proposal['params']
                claims[s['symbol'], 'ALGO', p['clientAlgoId']].append((s, 'OPTIONAL_TRAILING', p))
    for namespace, rows, client, broker in (('NORMAL', orders, 'clientOrderId', 'orderId'),
                                            ('ALGO', algos, 'clientAlgoId', 'algoId')):
        clients = Counter((r['symbol'], r.get(client)) for r in rows)
        ids = Counter((r['symbol'], r.get(broker)) for r in rows)
        for row in rows:
            symbol, cid = row['symbol'], row.get(client)
            candidates = claims.get((symbol, namespace, cid), ())
            if len(candidates) != 1 or clients[symbol, cid] != 1 or ids[symbol, row.get(broker)] != 1:
                continue
            session, role, params = candidates[0]
            try:
                _link(store, row, namespace, session, role, params, session['id'] in paused)
            except (KeyError, TypeError, ValueError):
                # A partial open-list response is readable but cannot authorize row actions.
                continue
