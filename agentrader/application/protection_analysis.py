"""Read-only protection comparisons and separately authorized SINGLE changes."""
from decimal import localcontext

from agentrader.bot.lot_rules import price_allowed, round_price
from agentrader.bot.management import split_targets
from agentrader.bot.order_rules import symbol_filters
from agentrader.bot.plan_v2 import validate_v2
from agentrader.bot.risk import number
from agentrader.bot import target_revision
from agentrader.shared.records import digest
from agentrader.shared.validation import exact_fields


def protection_control(engine, payload, *, review=None, deadline=None):
    from agentrader.bot.position_commands import _protections
    from agentrader.bot.single_runner import SingleRunner
    from agentrader.bot.uncertainty import uncertain_financial
    from agentrader.shared.validation import positive

    if payload['close_position'] is not False or not isinstance(payload['session_id'], str):
        raise ValueError('Koruma düzenlemesi pozisyon kapatamaz.')
    editing_targets = payload['kind']=='CHANGE_TARGETS'
    editing_policy = payload['kind']=='CHANGE_STOP_POLICY'
    immediate = payload['kind']=='MOVE_TO_ENTRY'
    s = engine.owned_session(payload['session_id'])
    if s.get('engine') != 'v2':
        raise ValueError('SINGLE oturumu gerekli.')
    plan = s['plan']
    policy = target_revision.policy(s)
    current = target_revision.targets(s)
    runner = SingleRunner(engine.plans, engine.x, engine.limits)
    runner._scope(s)
    progress = None
    if s['exits']:
        for index, proposal in enumerate(s['exits'],1):
            if proposal['params']['newClientOrderId'] != runner._id(s,['target',index,0]):
                raise ValueError('Hedef emrinin kimliği uyuşmuyor.')
        info, = [i for i in engine.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol']==s['symbol']]
        progress = target_revision.remaining(engine.store,s,runner._entry(s)['executedQty'],info)
        current,policy = progress['active_targets'],progress['stop_policy']
    if (not current or not plan['stop'] or s.get('pending_target')
            or (payload['kind']=='TIGHTEN_STOP' and len(current)!=1 and not progress)
            or (not editing_policy and not immediate and any(policy.values()) and
                (not progress or (editing_targets and policy['break_even_after_target'])))
            or (editing_targets and s.get('restore_protection_ids'))
            or s.get('sl_repair')
            or any(t['state'] != 'APPLIED' for t in s.get('stop_transitions', ()))
            or uncertain_financial(engine.store)):
        raise ValueError('Uygun ve tam dolmuş SINGLE koruması gerekli.')
    previous = (s['stop_transitions'][-1]['proposal'] if s.get('stop_transitions') else s['protections'][0])
    stop = payload['stop'] if payload['kind']=='TIGHTEN_STOP' else previous['params']['triggerPrice']
    if immediate:
        stop='ENTRY'
    elif payload['kind']=='TIGHTEN_STOP':
        positive(stop,'Stop')
    requested = payload['targets'] if editing_targets else current
    new_policy = ({k:payload[k] for k in policy} if editing_policy else policy)
    draft = dict(stop=stop, targets=requested, **new_policy)
    analysis = analyze(engine, dict(symbol=s['symbol'], basis=payload['basis'], draft=draft))
    sign = 1 if plan['direction']=='LONG' else -1
    if ('error' in analysis or analysis['session_id'] != s['id'] or
            sign*(number(current[0]['price'])-number(analysis['mark']))<=0):
        raise ValueError('Koruma değişikliği doğrulanamadı.')
    trigger=number(analysis['new_stop'])
    after=target_revision.policy(s)['break_even_after_target']
    if progress and after and after<=len(s['exits']) and sign*(number(analysis['old_stop'])-number(analysis['entry_stop']))<0:
        raise ValueError('Önce hedef sonrası giriş stopunun doğrulanmasını bekleyin.')
    if editing_policy:
        prior, requested_trail = policy['trailing'], new_policy['trailing']
        if prior and requested_trail and all(number(prior[k]) == number(requested_trail[k]) for k in prior):
            # Preserve the high/low watermark when only the target rule changes.
            new_policy['trailing'] = prior
        if new_policy == policy:
            raise ValueError('Stop ayarları değişmedi.')
    if not (editing_targets or editing_policy) and sign*(trigger-number(analysis['old_stop']))<=0:
        raise ValueError('Mevcut stop zaten bu seviyede veya daha sıkı.')
    if editing_targets and len(requested)==len(current) and all(
            number(a[k])==number(b[k]) for a,b in zip(requested,current) for k in ('price','fraction')):
        raise ValueError('Hedefler değişmedi.')
    data = dict(session_id=s['id'],symbol=s['symbol'],engine='v2',state=s['status'],plan_ref=s['plan_ref'],
                old_stop=analysis['old_stop'],old_pnl=analysis['old_pnl'],new_pnl=analysis['new_pnl'],
                quantity=analysis['quantity'],target=current[-1]['price'])
    if progress:
        data.update(completed_targets=progress['completed_targets'],closed_quantity=progress['closed_quantity'])
    if editing_targets:
        data.update(old_targets=current,stages=analysis['targets'])
    if immediate or editing_policy:
        data.update(new_stop=analysis['new_stop'],old_policy=policy,entry_stop=analysis['entry_stop'],
                    levels=current,stages=analysis['targets'])
    if review is None:
        return data
    if review['data'] != data:
        raise ValueError('Stop ön kontrolü değişti.')
    entry = runner._entry(s)
    algos = _protections(runner,s,include_native=True)
    evidence = {}
    amount = runner._owned(s,entry,algos,normal_evidence=evidence)
    for proposal in (previous,s['protections'][1]):
        actual = algos[proposal['params']['clientAlgoId']]
        if actual['algoStatus'] != 'NEW':
            raise ValueError('Etkin koruma değişti.')
        runner._review_protection(s,proposal,actual)
    if (amount != sign*number(data['quantity']) or entry['status'] != 'FILLED'
            or number(previous['params']['triggerPrice']) != number(data['old_stop'])):
        raise ValueError('Pozisyon veya koruma değişti.')
    info, = [i for i in engine.x.get('/fapi/v1/exchangeInfo')['symbols'] if i['symbol']==s['symbol']]
    mark = runner._read_strategy_mark(s)
    deadline.check()
    if progress:
        if (number(entry['executedQty'])-number(progress['closed_quantity'])!=abs(amount)
                or target_revision.remaining(engine.store,s,entry['executedQty'],info)!=progress
                or any(evidence[p['params']['newClientOrderId']]['status']!='FILLED' for p in s['exits'])
                or sign*(number(current[0]['price'])-mark.price)<=0):
            raise ValueError('Kalan pozisyon veya hedefler değişti.')
    if immediate and number(analysis['entry_stop']) != round_price(number(entry['avgPrice']),symbol_filters(info,'REDUCE')['PRICE_FILTER'],up=sign==1):
        raise ValueError('Giriş ortalaması değişti.')
    if editing_targets or editing_policy:
        if info.get('status')!='TRADING':
            raise ValueError('Sembol durumu değişti.')
        # Bind the last lot allocation and all target ticks to the reviewed values.
        latest = _allocate(draft,amount,symbol_filters(info,'REDUCE'))
        if [number(t['quantity']) for t in latest]!=[number(t['quantity']) for t in data['stages']]:
            raise ValueError('Hedef miktarları değişti.')
        if editing_policy:
            source=runner._exposure(s,runner._entry(s),algos,{})
            if (source.amount!=amount or source.reserved or source.reduction_blocker or
                    sign*(number(current[0]['price'])-mark.price)<=0 or sign*(mark.price-trigger)<=0):
                raise ValueError('Pozisyon veya koruma değişti.')
            mark.check()
            return target_revision.set_policy(runner,s,new_policy,review['review_digest'],deadline)
        return target_revision.change(runner,s,requested,amount,mark,info,algos,review['review_digest'],deadline,current)
    return runner._move_quantity_stop(s,entry,amount,mark.data,algos,True,trigger,info,'manual',
                                      consent=review['review_digest'])


def attach_basis(positions, sessions, orders, algos, account):
    for p in positions:
        view = p.get('management')
        if not view or not p.get('entryPrice') or number(p['entryPrice']) <= 0:
            continue
        sid, symbol = view['session_id'], p['symbol']
        session = next(s for s in sessions if s['session_id'] == sid)
        entry = session.get('entry_observation') or {}
        amount = abs(number(p['positionAmt']))
        if (session['engine'] != 'v2' or session['state'] != 'PROTECTED'
                or entry.get('status') != 'FILLED' or view.get('exit_pending')
                or number(entry['filled']) != amount + number(view.get('closed_quantity','0'))
                or any(o['symbol'] == symbol for o in orders)):
            continue
        active = [o for o in algos if o['symbol'] == symbol]
        verified = view['protections']
        if (len(active) != 2 or len(verified) != 2 or
                {v['type'] for v in verified} != {'STOP_MARKET', 'TAKE_PROFIT_MARKET'}):
            continue
        ids = []
        for order in active:
            link = order.get('management') or {}
            if (link.get('session_id') != sid or link.get('role') != 'CORE_PROTECTION'
                    or order.get('algoStatus') != 'NEW' or order.get('positionSide') != p['positionSide']
                    or (order.get('closePosition') not in (True, 'true') and number(order.get('quantity', 0)) != amount
                        and not (view.get('completed_targets') and order.get('type')=='STOP_MARKET'
                                 and amount < number(order.get('quantity',0)) <= number(entry['filled'])))):
                break
            ids.append((order['clientAlgoId'], order['algoId']))
        else:
            view['protection_basis'] = digest([account, sid, session['plan_ref'], view.get('target_revision'),
                                               view.get('policy_revision'),view.get('stop_policy'),symbol,p['positionSide'],
                                               p['positionAmt'], p['entryPrice'], sorted(ids), verified,
                                               view.get('completed_targets'),view.get('closed_quantity'),view.get('active_targets')])


def analyze(engine, request):
    symbol, basis, draft = request['symbol'], request['basis'], request['draft']
    snap = engine.snapshot(symbol)
    matches = [p for p in snap['positions'] if p['symbol'] == symbol
               and basis and p.get('management', {}).get('protection_basis') == basis]
    if len(matches) != 1 or not snap['mark']:
        return dict(error='Pozisyon, koruma veya fiyat doğrulanamadı. Hesabı yenileyin.')
    p, = matches
    view = p['management']
    session = next(s for s in snap['sessions'] if s['session_id'] == view['session_id'])
    info = engine.x.get('/fapi/v1/exchangeInfo', {})
    symbols = [s for s in info['symbols'] if s['symbol'] == symbol]
    if len(symbols) != 1 or symbols[0].get('status') != 'TRADING':
        return dict(error='Sembol işlem durumu doğrulanamadı.')
    # A fill during the filter lookup must not leave the old size in the comparison.
    latest = [row for row in engine.read('POSITIONS_V3', symbol) if row.get('positionSide') == p['positionSide']]
    if len(latest) != 1 or any(latest[0].get(k) != p[k] for k in ('symbol','positionAmt','entryPrice')):
        return dict(error='Pozisyon değişti. Hesabı yenileyin.')
    if not 0 <= engine.clock() - min(snap['observed_at'], snap['mark']['observed_at']) <= 15:
        return dict(error='Fiyat veya sembol bilgisi güncel değil.')
    try:
        with localcontext() as ctx:
            ctx.prec = 100
            filters = symbol_filters(symbols[0], 'REDUCE')
            return compare(session['plan'], p, draft, snap['mark']['price'], filters, snap['observed_at'])
    except (KeyError, TypeError, ArithmeticError):
        return dict(error='Koruma alanlarını ve miktar adımını kontrol edin.')
    except ValueError as exc:
        return dict(error=str(exc))


def _allocate(draft,amount,filters):
    levels = [draft['stop']] + [t['price'] for t in draft['targets']]
    if draft['trailing']:
        levels.append(draft['trailing']['activation_price'])
    if any(not price_allowed(number(v), filters['PRICE_FILTER']) for v in levels):
        raise ValueError('Fiyat adımı veya sınırı uygun değil.')
    return split_targets(str(abs(amount)), draft['targets'],
                         dict(lot=filters['LOT_SIZE'], market=filters.get('MARKET_LOT_SIZE', filters['LOT_SIZE'])))


def compare(plan, position, draft, mark, filters, observed):
    exact_fields(draft, 'stop targets break_even_after_target trailing', 'Koruma')
    if not draft['stop'] or not draft['targets']:
        raise ValueError('Stop ve en az bir hedef gerekli.')
    original=draft
    long=plan['direction']=='LONG'
    entry_stop=format(round_price(number(position['entryPrice']),filters['PRICE_FILTER'],up=long),'f')
    if draft['stop']=='ENTRY':
        draft=dict(draft,stop=entry_stop)
    management = dict(plan['management'], break_even_after_target=draft['break_even_after_target'])
    management.pop('trailing', None)
    if draft['trailing'] is not None:
        management['trailing'] = draft['trailing']
        # A running policy may already have passed its activation price.
        from agentrader.shared.validation import positive
        activation=positive(draft['trailing']['activation_price'],'Etkinleşme')
        active=(position['management'].get('stop_policy') or {}).get('trailing')
        if active and activation==number(active['activation_price']) and (1 if long else -1)*(activation-number(mark))<0:
            management['trailing']=dict(draft['trailing'],activation_price=mark)
    # Validate exit geometry around the current mark. Never persist this synthetic entry.
    candidate = dict(plan, version=plan['version'] + 1, stop=draft['stop'], targets=draft['targets'],
                     management=management, entry=dict(condition='IMMEDIATE', max_drift_bps=plan['entry']['max_drift_bps'],
                                                       trigger_price=None, reference_price=mark))
    validate_v2(candidate)
    amount = number(position['positionAmt'])
    entry = number(position['entryPrice'])
    parts = _allocate(draft,amount,filters)
    view = position['management']
    old = next(o['trigger'] for o in view['protections'] if o['type'] == 'STOP_MARKET')
    if original['stop']=='ENTRY' and (1 if long else -1)*(number(entry_stop)-number(old))<=0:
        raise ValueError('Mevcut stop zaten girişte veya daha sıkı.')
    def pnl(price, qty):
        return format((number(price) - entry) * qty, 'f')
    return dict(executable=False, basis=view['protection_basis'], session_id=view['session_id'],
                completed_targets=view.get('completed_targets'),closed_quantity=view.get('closed_quantity'),
                draft=original, observed_at=observed, quantity=str(abs(amount)),new_stop=draft['stop'],entry_stop=entry_stop,
                version=candidate['version'], mark=mark, old_stop=old, old_pnl=pnl(old, amount),
                new_pnl=pnl(draft['stop'], amount),
                targets=[dict(price=t['price'], quantity=t['quantity'],
                              pnl=pnl(t['price'], number(t['quantity']).copy_sign(amount))) for t in parts])
