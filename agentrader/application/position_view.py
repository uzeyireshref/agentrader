"""Display evidence only. Never used to authorize an exchange command."""
import json

from agentrader.bot.close_status import protection_status
from agentrader.bot.risk import number
from agentrader.bot.single_evidence import read_session_evidence
from agentrader.bot.single_recovery import bind_protection, ProtectionEvidenceError
from agentrader.shared.monitor_health import monitor_health
from agentrader.shared.errors import ExchangeError


def _orders(store, owner, session, side, health, opened):
    if session['engine'] == 'v2':
        proof = read_session_evidence(store.db, session['id'])
        scope = dict(account=session['account_ref'], symbol=session['symbol'],
                     direction=session['plan']['direction'], position_side=side)
        if not proof or proof[0] != health.get('protection_revision') or proof[1]['scope'] != scope:
            return []
        details = {cid: row['last'] for cid, row in proof[1]['orders'].items() if row['verified'] == 'NEW'}
        verified, _ = protection_status(store, session, side, details, opened, owner=owner)
        return [dict(type=row['type'], trigger=details[row['client_algo_id']]['triggerPrice'], source='PAIRED')
                for row in verified if row['state'] == 'NEW' and row['type'] in ('STOP_MARKET', 'TAKE_PROFIT_MARKET')]

    # A grid listing binds to the saved intent but does not establish a paired detail observation.
    result = []
    for proposal in session.get('protections', []):
        params = proposal['params']
        if params['positionSide'] != side or params['symbol'] != session['symbol'] or proposal.get('retired_flat'):
            continue
        cid = params['clientAlgoId']
        intent = store.intent(cid)
        if not intent or intent['path'] != '/fapi/v1/algoOrder' or json.loads(intent['params']) != params:
            continue
        prior = json.loads(intent['response'] or 'null') or {}
        if type(prior.get('algoId')) is not int or prior['algoId'] <= 0:
            continue
        matches = [row for row in opened if row.get('clientAlgoId') == cid or
                   (row.get('symbol') == session['symbol'] and row.get('algoId') == prior['algoId'])]
        if len(matches) != 1:
            continue
        try:
            order = bind_protection(matches[0], params, prior, source='OPEN_LIST')
        except ProtectionEvidenceError:
            continue
        if order['algoStatus'] == 'NEW':
            result.append(dict(type=params['type'], trigger=params['triggerPrice'], source='OPEN_LIST'))
    return result


def attach_management(store, owner, account, positions, sessions, bindings, opened, started, read_symbols):
    symbols = None
    for position in positions:
        symbol, side = position['symbol'], position.get('positionSide')
        amount = number(position['positionAmt'])
        if not amount or side not in ('BOTH', 'LONG', 'SHORT'):
            continue
        if sum(p['symbol'] == symbol and p.get('positionSide') == side for p in positions) != 1:
            continue
        candidates = [s for s in sessions if s['symbol'] == symbol]
        if len(candidates) != 1:
            continue
        view, = candidates
        session = bindings.get(view['session_id'])
        health = view.get('runtime_health') or {}
        if (not session or session.get('account_ref') != account or view['monitor_paused']
                or session['symbol'] != symbol or session.get('engine') != view['engine']
                or health.get('session_id') != session['id'] or 'observed_at' not in health
                or health.get('last_success_at') != health.get('observed_at') or health.get('protection_conflicts')
                or monitor_health(health, started, max_age=30) != 'FRESH'):
            continue
        plan = view['plan']
        direction = 'LONG' if amount > 0 else 'SHORT'
        expected = {'v2': ('SINGLE', ('MANAGING',), health.get('net_position_amount')),
                    'grid-v2': ('GRID', ('GRID_RUNNING', 'GRID_DRAINING'), health.get('grid_position')),
                    'neutral-v2': ('NEUTRAL_GRID', ('NEUTRAL_RUNNING', 'NEUTRAL_DRAINING'),
                                   (health.get('grid_positions') or {}).get(side))}
        if view['engine'] not in expected:
            continue
        strategy, states, observed = expected[view['engine']]
        if (health['state'] not in states or plan['execution']['strategy'] != strategy
                or plan.get('product') != 'USD-M' or plan.get('environment') != 'demo'
                or plan.get('exchange') != 'binance' or plan['symbol'] != symbol
                or plan['direction'] != ('NEUTRAL' if strategy == 'NEUTRAL_GRID' else direction)
                or plan['position_mode'] != ('one-way' if side == 'BOTH' else 'hedge')
                or position.get('settings', {}).get('positionMode', plan['position_mode']) != plan['position_mode']
                or side not in ('BOTH', direction) or not isinstance(observed, str) or number(observed) != amount):
            continue
        stop = plan['stop']
        targets = [target['price'] for target in plan['targets']]
        if strategy == 'NEUTRAL_GRID':
            stop, targets = ((stop['lower'], [stop['upper']]) if direction == 'LONG'
                             else (stop['upper'], [stop['lower']]))
        position['management'] = dict(session_id=session['id'], observed_at=health['observed_at'],
                                      planned_stop=stop, planned_targets=targets,
                                      protections=_orders(store, owner, session, side, health, opened))
        if strategy=='SINGLE':
            from agentrader.bot.target_revision import verify, policy
            verify(store,session)
            position['management'].update(stop_policy=policy(session),policy_revision=len(session.get('stop_policies',())))
        if strategy=='SINGLE' and session.get('target_revision'):
            revision=session['target_revision']
            position['management'].update(active_targets=revision['targets'],target_revision=revision['number'],
                                          planned_targets=[t['price'] for t in revision['targets']])
        if strategy=='SINGLE' and session.get('exits'):
            from agentrader.bot.target_revision import remaining
            management = position['management']
            management['exit_pending'] = True
            if any('stage_index' not in order for order in session['exits']):
                continue
            try:
                if symbols is None:
                    symbols = read_symbols()
                info, = [i for i in symbols if i['symbol']==symbol]
                filled = view['entry_observation']['filled']
                progress = remaining(store, session, filled, info)
                if number(filled)-number(progress['closed_quantity']) == abs(amount):
                    management.update(progress, exit_pending=False)
            except (KeyError, TypeError, ValueError, ArithmeticError, ExchangeError):
                continue
