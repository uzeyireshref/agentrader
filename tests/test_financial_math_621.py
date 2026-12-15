"""Independent acceptance references for the 6.2.1 financial contracts."""
import random
from decimal import Decimal, localcontext
from fractions import Fraction
from types import SimpleNamespace

import pytest

from agentrader.application.bot_analytics import indicative, summarize
from agentrader.bot.grid_plan import compile_grid
from agentrader.bot.isolated_margin import IsolatedMarginCommands
from agentrader.bot.lot_rules import market_close_quantity
from agentrader.bot.management import split_targets
from agentrader.bot.order_rules import validate_order
from agentrader.bot.order_send_guard import validate_before_send
from agentrader.bot.portfolio import Exposure, evaluate_portfolio, isolated_liquidation_price
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.bot.risk import RiskLimits
from agentrader.bot.v2_preflight import prepare_single
from test_plan_v2 import plan_v2


F = Fraction
RATE = F(1, 1000)
NOW = 1001
LIMITS = RiskLimits(Decimal('1e12'), Decimal('1e12'), Decimal('1e12'), Decimal('1e12'), 8, 15)


def decimal_text(value):
    value = F(value)
    with localcontext() as context:
        context.prec = 60
        return format(Decimal(value.numerator) / Decimal(value.denominator), 'f')


def inputs(mark='100', tick='.01', step='.01', leverage=20, margin='CROSSED', min_notional='0'):
    filters = [
        dict(filterType='PRICE_FILTER', minPrice='0', maxPrice='1000000', tickSize=tick),
        dict(filterType='LOT_SIZE', minQty=step, maxQty='10000000', stepSize=step),
        dict(filterType='MARKET_LOT_SIZE', minQty=step, maxQty='10000000', stepSize=step),
        dict(filterType='MIN_NOTIONAL', notional=min_notional),
    ]
    snapshot = dict(symbol_info=dict(symbol='BTCUSDT', status='TRADING', quoteAsset='USDT',
        contractType='PERPETUAL', filters=filters), position_mode='one-way', observed_at=1000,
        now_ms=1001000, finished_at=1001, collateral='1e12', daily_loss='0', flat_verified=True,
        settings=dict(leverage=leverage, marginType=margin),
        mark=dict(symbol='BTCUSDT', markPrice=mark, time=1001000),
        brackets=[dict(notionalFloor='0', notionalCap='1000000000000000', initialLeverage=100,
                       maintMarginRatio='.004', cum='0')])
    return snapshot


def make_single(snapshot, direction='LONG', stop='90', target='120', kind='NOTIONAL',
                amount='105', drift='1', limit=None):
    plan = plan_v2()
    plan.update(direction=direction, stop=stop, targets=[dict(price=target, fraction='1')])
    plan['execution'].update(leverage=snapshot['settings']['leverage'], margin_mode=snapshot['settings']['marginType'])
    plan['entry'].update(condition='LIMIT' if limit is not None else 'IMMEDIATE',
                         reference_price=snapshot['mark']['markPrice'], max_drift_bps=drift, trigger_price=limit)
    plan['sizing'].update(kind=kind, amount=amount)
    return plan


@pytest.mark.parametrize('group', range(12))
def test_original_480_single_inputs_against_independent_exact_reference(group):
    rng = random.Random(620261128)
    checked = 0
    for index in range(480):
        mark = F(rng.choice(['0.0001', '.001', '1', '100', '80000']))
        tick = mark / 10000
        step = F(rng.choice(['.001', '.01', '.1']))
        direction = ('LONG','SHORT')[index % 2]
        kind = ('NOTIONAL','MARGIN','MAX_LOSS')[index % 3]
        sign = 1 if direction=='LONG' else -1
        drift = rng.randint(1,100)
        leverage = rng.choice([2,5,10,20])
        limit = (index // 6) % 2 == 1
        entry = mark-sign*tick if limit else mark
        low = min(mark,entry)*(1-F(drift,10000))
        high = max(mark,entry)*(1+F(drift,10000))
        stop = mark*(1-sign*F(2,100))
        target = mark*(1+sign*F(3,100))
        # Preserve the original budget inputs, including cases at exact lot thresholds.
        previous_cost = {'NOTIONAL':high,'MARGIN':high/leverage+2*RATE*high,
                         'MAX_LOSS':max(abs(low-stop),abs(high-stop))+2*RATE*high}[kind]
        amount = F(decimal_text(previous_cost*step*F(rng.randint(101,999),10)))
        if index % 12 != group:
            continue
        # Keep the original 480 budgets. Market lots must also cover the
        # permitted movement from the approved reference to the next mark.
        if not limit:
            high *= 1 + F(drift,10000)
            low *= 1 - F(drift,10000)
        adverse = high if sign==1 else low
        fee_at_stop = RATE*adverse + RATE*stop
        adverse_loss = sign*(adverse-stop)
        cash_fee = RATE*high + RATE*max(high,stop)
        unit = {'NOTIONAL':high,'MARGIN':high/leverage+cash_fee,
                'MAX_LOSS':adverse_loss+fee_at_stop}[kind]
        quantity = (amount // (unit*step))*step
        snapshot = inputs(decimal_text(mark),decimal_text(tick),decimal_text(step),leverage)
        plan = make_single(snapshot,direction,decimal_text(stop),decimal_text(target),kind,
                           decimal_text(amount),str(drift),decimal_text(entry) if limit else None)
        result = prepare_single(plan,snapshot,LIMITS,now=NOW)
        view = summarize(plan,snapshot,result)
        assert F(result['entry']['params']['quantity']) == F(result['quantity']) == quantity
        assert F(result['notional_ceiling']) == quantity*high
        assert F(result['risk']['fee_reserve']) == quantity*cash_fee
        assert F(result['risk']['risk_with_fee_reserve']) == quantity*(adverse_loss+fee_at_stop)
        assert F(view['stop_risk']) == F(result['risk']['risk_with_fee_reserve'])
        assert F(view['pnl_at_mark']) == sign*quantity*(mark-entry)
        assert F(view['target_gross']) == sign*quantity*(target-entry)
        assert abs(F(view['initial_margin'])-quantity*high/leverage) <= F(1,10**20)
        assert quantity*unit <= amount < (quantity+step)*unit
        checked += 1
    assert checked == 40


@pytest.mark.parametrize('limit', ['80000', None], ids=['fixed-limit','reviewed-market'])
def test_original_short_stop_fee_and_minimum_notional(limit):
    snap=inputs('80000','.1','.0001',min_notional='50')
    plan=make_single(snap,'SHORT','86000','78000','MAX_LOSS','4.3176112',limit=limit)
    with pytest.raises(PreflightRejection) as exc:
        prepare_single(plan,snap,RiskLimits(),now=NOW)
    assert exc.value.reason=='MIN_NOTIONAL_REJECTED'
    adverse=F(79992) if limit else F(79992)*F('0.9999')
    expected=F('.0007')*(86000-adverse+RATE*adverse+RATE*86000)
    plan['sizing']['amount']=decimal_text(expected)
    result=prepare_single(plan,snap,RiskLimits(),now=NOW)
    assert F(result['quantity']) == F('.0007')
    assert F(result['risk']['risk_with_fee_reserve']) == expected
    if limit:
        assert expected == F('4.3217944')
    assert F(indicative(plan,snap)['stop_risk']) == expected


@pytest.mark.parametrize('limit,threshold',[('100','100.01'),(None,'100.020001')])
def test_budget_immediately_below_one_lot_cannot_round_up(limit,threshold):
    snap=inputs(step='1')
    plan=make_single(snap,amount=decimal_text(F(threshold)-F(1,10**27)),limit=limit)
    with pytest.raises(PreflightRejection) as exc:
        prepare_single(plan,snap,LIMITS,now=NOW)
    assert exc.value.reason=='BUDGET_TOO_SMALL'
    plan['sizing']['amount']=threshold
    assert F(prepare_single(plan,snap,LIMITS,now=NOW)['quantity']) == 1


def test_fee_free_portfolio_uses_only_the_directional_stop_distance():
    exposure = Exposure('BTCUSDT','SHORT','2','100','110',5,'CROSSED','.004',notional_price='101')
    risk=evaluate_portfolio([exposure],1000,0,1000,NOW,LIMITS,fee_rate=0,collateral_valuation_verified=True)
    assert F(risk['risk_with_fee_reserve']) == 20
    assert F(risk['stop_fee']) == F(risk['fee_reserve']) == 0


def ladder(rate='.03', deduction='2.525'):
    return [dict(notionalFloor='0',notionalCap='101',initialLeverage=10,maintMarginRatio='.005',cum='0'),
            dict(notionalFloor='101',notionalCap='1000',initialLeverage=4,maintMarginRatio=rate,cum=deduction)]


@pytest.mark.parametrize('direction', ['LONG','SHORT'])
@pytest.mark.parametrize('nominal', ['100.99','101','101.01'])
def test_isolated_liquidation_crosses_at_the_maintenance_notional(direction, nominal):
    q=F(2)
    exposure=F(nominal)
    side=1 if direction=='LONG' else -1
    order_cost=120 if side==1 else 90
    maintenance=exposure*F('.005') if exposure<101 else exposure*F('.03')-F('2.525')
    equity=maintenance-side*(exposure-order_cost)
    actual=isolated_liquidation_price(direction,decimal_text(q),order_cost,decimal_text(equity),ladder())
    assert F(actual)==exposure/q


@pytest.mark.parametrize('limit', ['100', None], ids=['fixed-limit','reviewed-market'])
def test_original_isolated_short_stop_and_margin_reduction_are_rejected(limit):
    snap=inputs(leverage=5,margin='ISOLATED')
    snap['brackets']=ladder()
    plan=make_single(snap,'SHORT','119','80',amount='100.01',limit=limit)
    adverse=F('99.99') if limit else F('99.99')*F('0.9999')
    qty=F(1) if limit else F('.99')
    expected=(adverse+adverse/5+F('2.525')/qty)/(1+F('.03'))
    assert expected < 119 and expected > 118
    with pytest.raises(PreflightRejection) as exc:
        prepare_single(plan,snap,LIMITS,now=NOW)
    assert exc.value.reason=='LIQUIDATION_BUFFER'
    plan['stop']='118.64'
    corrected=prepare_single(plan,snap,LIMITS,now=NOW)
    assert abs(F(corrected['risk']['positions'][0]['estimated_liquidation'])-expected) < F(1, 10**20)
    rows={
        '/fapi/v1/premiumIndex':snap['mark'],
        '/fapi/v1/leverageBracket':{'symbol':'BTCUSDT','brackets':ladder('.04','3.535')},
        '/fapi/v1/openAlgoOrders':[dict(symbol='BTCUSDT',positionSide='BOTH',algoStatus='NEW',
            orderType='STOP_MARKET',side='BUY',workingType='MARK_PRICE',closePosition=True,triggerPrice='118.85')],
    }
    runner=SimpleNamespace(x=SimpleNamespace(get=lambda path,params:rows[path]),
                           clock=lambda:NOW,managed_ref=None,_shared_risk=lambda _:None)
    with pytest.raises(ValueError,match='tamponlu'):
        IsolatedMarginCommands._check_change(runner,dict(symbol='BTCUSDT',positionSide='BOTH',type=2,amount='.2'),
                                            dict(positionAmt='-1',entryPrice='99.99',isolatedWallet='20.2'))


def test_isolated_margin_evidence_fails_closed_when_bracket_data_is_missing():
    rows=ladder()
    rows[1].pop('cum')
    with pytest.raises(ValueError,match='eksik'):
        isolated_liquidation_price('SHORT','1','100','20',rows)


def test_grid_capacity_can_be_closed_under_market_max_without_rounding_up():
    snap=inputs('109',step='1')
    snap['symbol_info']['filters'][2]['maxQty']='2'
    plan=make_single(snap,stop='85',target='120',amount='480')
    plan['execution']['strategy']='GRID'
    plan['management'].update(allow_scale_in=True,allow_reentry=True)
    plan['grid']=dict(lower='90',upper='110',intervals=4,spacing='ARITHMETIC')
    compiled=compile_grid(plan,snap,LIMITS,now=NOW)
    assert F(compiled['seed_quantity'])==0
    quantity=sum(F(c['quantity']) for c in compiled['slots'])
    assert quantity==4
    for first in (4,3,2):
        assert F(market_close_quantity(first,snap['symbol_info']))==2
    assert F(market_close_quantity(1,snap['symbol_info']))==1


def test_affine_market_lots_partition_without_leaving_a_too_small_tail():
    snap=inputs(step='.01')
    lot,market=snap['symbol_info']['filters'][1:3]
    lot.update(minQty='.05',maxQty='.11',stepSize='.02')
    market.update(minQty='.03',maxQty='.09',stepSize='.02')
    assert market_close_quantity(Decimal('.14'),snap['symbol_info'])==Decimal('.09')
    assert market_close_quantity(Decimal('.12'),snap['symbol_info'])==Decimal('.07')
    with pytest.raises(PreflightRejection):
        market_close_quantity(Decimal('.04'),snap['symbol_info'])
    market['minQty']='.04'
    with pytest.raises(PreflightRejection,match='kesişmiyor'):
        market_close_quantity(Decimal('.12'),snap['symbol_info'])


def test_market_partition_against_enumerated_remainders():
    for first in range(1,5):
        for step in range(1,5):
            for count in range(1,4):
                legal=range(first,first+step*count,step)
                snap=inputs(step=str(step))
                for row in snap['symbol_info']['filters'][1:3]:
                    row.update(minQty=str(first),maxQty=str(legal[-1]))
                feasible={0}
                for quantity in range(1,41):
                    candidates=[chunk for chunk in legal if quantity-chunk in feasible]
                    if not candidates:
                        with pytest.raises(PreflightRejection):
                            market_close_quantity(quantity,snap['symbol_info'])
                        continue
                    feasible.add(quantity)
                    actual=market_close_quantity(quantity,snap['symbol_info'])
                    assert actual in candidates and quantity-actual in feasible


def test_compiler_uses_broker_price_and_quantity_grid_origins():
    snap=inputs(mark='100.01',tick='.02',step='.02')
    price,lot,market=snap['symbol_info']['filters'][:3]
    price['minPrice']='0.01'
    lot['minQty']='.03'
    market['minQty']='.01'
    p=make_single(snap,stop='85.01',target='120.01',amount='5.002',limit='100.01')
    result=prepare_single(p,snap,LIMITS,now=NOW)
    assert F(result['quantity'])==F('.05')
    assert result['entry']['params']['price']=='100.01'
    p['entry'].update(condition='IMMEDIATE',trigger_price=None)
    p['execution']['strategy']='GRID'
    p['management'].update(allow_scale_in=True,allow_reentry=True)
    p['grid']=dict(lower='90.01',upper='110.01',intervals=4,spacing='ARITHMETIC')
    p['sizing']['amount']='480'
    # Whole cells remain closeable with the affine lot. The two-cell seed, on
    # the other hand, is not one order on that lattice.
    with pytest.raises(PreflightRejection) as exc:
        compile_grid(p,snap,LIMITS,now=NOW)
    assert exc.value.reason=='LOT_SIZE_REJECTED'
    snap['mark']['markPrice']='109.01'
    p['entry']['reference_price']='109.01'
    result = compile_grid(p, snap, LIMITS, now=NOW)
    assert result['state'] == 'READY'
    assert F(result['seed_quantity']) == 0
    assert len(result['slots']) == 4
    for slot in result['slots']:
        qty = F(slot['quantity'])
        assert qty >= F('.03') and (qty - F('.03')) % F('.02') == 0
        assert qty * 4 * F('110.01') <= 480


def test_common_stage_lot_and_partial_native_fallback():
    lot={'minQty':'.02','maxQty':'1','stepSize':'.02'}
    market={'minQty':'.01','maxQty':'1','stepSize':'.01'}
    rules={'lot':lot,'market':market}
    targets=[dict(price='110',fraction='.5'),dict(price='120',fraction='.5')]
    assert [F(x['quantity']) for x in split_targets('.06',targets,rules)]==[F('.02'),F('.04')]
    assert split_targets('.02',targets,rules,native_final_only=True)==[]
    with pytest.raises(ValueError):
        split_targets('.02',targets,rules)


@pytest.mark.parametrize('side', ['BUY','SELL'])
def test_price_match_is_blocked_at_final_guard_for_either_open_side_but_reduction_is_legal(side):
    snap=inputs()
    info=snap['symbol_info']
    params=dict(symbol='BTCUSDT',positionSide='BOTH',type='LIMIT',quantity='1',
                side=side,timeInForce='GTC',priceMatch='OPPONENT_20')
    venue=SimpleNamespace(get=lambda path,p=None:{'symbols':[info]} if path.endswith('exchangeInfo') else snap['mark'])
    with pytest.raises(PreflightRejection) as exc:
        validate_before_send(venue,[{'params':params,'operation':'OPEN'}],'one-way',15,clock=lambda:NOW)
    assert exc.value.reason=='PRICE_MATCH_UNBOUNDED'
    reduction=validate_order(params|{'reduceOnly':True},info,'one-way','REDUCE','100',snap['now_ms'])
    validate_before_send(venue,[reduction],'one-way',15,clock=lambda:NOW)
