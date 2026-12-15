"""Compile bounded v2 LONG/SHORT arithmetic/geometric grid envelopes."""
import time
from decimal import Decimal
from fractions import Fraction

from agentrader.bot.grid import arithmetic_levels
from agentrader.bot.plan_v2 import validate_v2
from agentrader.shared.records import digest
from agentrader.bot.portfolio import Exposure, evaluate_portfolio, exposure_payload
from agentrader.bot.brackets import select_bracket
from agentrader.bot.risk import exceeds, number
from agentrader.bot.preflight_errors import PreflightRejection, account_settings_mismatch
from agentrader.bot.order_rules import symbol_filters
from agentrader.bot.lot_rules import order_lots, price_allowed, round_price
from agentrader.bot.stop_costs import budget_unit_cost


def compile_grid(plan, snapshot, limits, now=None):
    validate_v2(plan)
    if plan['execution']['strategy'] != 'GRID' or plan['entry']['condition'] == 'LIMIT' or len(plan['targets']) != 1:
        raise ValueError('Grid tek son hedef ve piyasa başlangıcı gerektirir.')
    now = time.time() if now is None else now
    empty=(snapshot.get('flat_verified') is True or
           (snapshot.get('target_flat_verified') is True and snapshot.get('ownership_verified') is True))
    if not empty or not 0 <= now-snapshot['observed_at'] <= limits.max_age_seconds:
        raise ValueError('Grid için taze ve boş hesap görünümü gerekli.')
    if snapshot['position_mode'] != plan['position_mode']:
        raise PreflightRejection('ACCOUNT_MODE_MISMATCH','Grid pozisyon modu planla uyuşmuyor.')
    settings = snapshot['settings']
    leverage = plan['execution']['leverage']
    account_leverage = int(settings['leverage'])
    if account_leverage != leverage or settings['marginType'] != plan['execution']['margin_mode']:
        raise account_settings_mismatch(plan, snapshot, account_leverage, now, limits.max_age_seconds,
                                        'Grid kaldıraç/teminat ayarı planla uyuşmuyor.')
    info = snapshot['symbol_info']
    if info['symbol'] != plan['symbol'] or info['status'] != 'TRADING' or info.get('quoteAsset') != 'USDT' or info.get('contractType', 'PERPETUAL') != 'PERPETUAL':
        raise ValueError('Grid için USDT perpetual filtreleri gerekli.')
    mark = snapshot['mark']
    if mark['symbol'] != plan['symbol']:
        raise ValueError('Grid mark sembolü uyuşmuyor.')
    price, ref, stop = map(number, (mark['markPrice'], plan['entry']['reference_price'], plan['stop']))
    condition = plan['entry']['condition']
    trigger = number(plan['entry']['trigger_price']) if plan['entry']['trigger_price'] is not None else None
    if condition == 'MARK_AT_OR_BELOW' and price > trigger or condition == 'MARK_AT_OR_ABOVE' and price < trigger:
        return {'state': 'WAITING_CONDITION', 'execution_authorized': False}
    sign = 1 if plan['direction'] == 'LONG' else -1
    if sign*(price-stop) <= 0 or sign*(number(plan['targets'][0]['price'])-price) <= 0:
        raise PreflightRejection('PRICE_OUTSIDE_PROTECTION','Grid başlangıç fiyatı stop/son hedef aralığı dışında.')
    if abs(price-ref)/ref*10000 > number(plan['entry']['max_drift_bps']):
        raise PreflightRejection('PRICE_DRIFT_EXCEEDED','Grid başlangıç fiyatı onaylanan tolerans dışında.')
    g = plan['grid'];lo,hi = number(g['lower']),number(g['upper']);count=g['intervals']
    if not lo <= price < hi:
        raise PreflightRejection('GRID_PRICE_OUTSIDE_BAND','Grid başlangıç fiyatı bandın dışında.')
    target = number(plan['targets'][0]['price'])
    if sign == 1 and target < hi or sign == -1 and target > lo:
        raise ValueError('Son hedef gridin çıkış sınırının dışında veya üzerinde olmalı.')
    filters=symbol_filters(info,'OPEN')
    pf=filters['PRICE_FILTER'];tick=number(pf['tickSize'])
    if tick<=0:raise PreflightRejection('PRICE_FILTER_REJECTED', 'Grid seviye hesabı için pozitif fiyat adımı gerekli.')
    close_lots=order_lots(filters, market=True)
    if g['spacing']=='ARITHMETIC':
        levels=arithmetic_levels(lo,hi,count)
    else:
        ratio=(hi/lo)**(Decimal(1)/count)
        levels=[lo]+[round_price(lo*ratio**i, pf) for i in range(1,count)]+[hi]
    for p in [*levels,stop,target]:
        if not price_allowed(p, pf):
            raise PreflightRejection('PRICE_FILTER_REJECTED', 'Grid fiyatları tick/aralık filtresine uymuyor.')
    if any(a>=b for a,b in zip(levels,levels[1:])):
        raise PreflightRejection('PRICE_FILTER_REJECTED', 'Tick yuvarlaması grid seviyelerini birleştiriyor.')
    amount=number(plan['sizing']['amount']);kind=plan['sizing']['kind']
    valuation_price=max(hi,stop,target)
    peak_unit=valuation_price*count
    adverse_entry=hi if sign==1 else lo
    unit=budget_unit_cost(kind, adverse_entry, stop, valuation_price, leverage, refill_envelope=True)*count
    maximum=Fraction(amount)/unit
    q=order_lots(filters).floor(maximum)
    if not close_lots.close_chunk(q):
        q=close_lots.floor(maximum)
    minimum=number(filters['MIN_NOTIONAL']['notional'])
    minimum_entry=min(levels[:-1] if sign==1 else levels[1:])
    if q<=0 or q*minimum_entry<minimum:
        raise PreflightRejection('GRID_BUDGET_TOO_SMALL','Grid bütçesi hücre başına minimum nominal/lot tutarını karşılamıyor.')
    notional=q*peak_unit
    if exceeds(notional, limits.max_notional):raise PreflightRejection('NOTIONAL_LIMIT','Grid toplam nominal sınırı aşılıyor.')
    tier=select_bracket(snapshot['brackets'],notional,leverage)
    isolated=plan['execution']['margin_mode']=='ISOLATED'
    exposure=Exposure(plan['symbol'],plan['direction'],str(q*count),str(adverse_entry),plan['stop'],
                      leverage,plan['execution']['margin_mode'],str(tier['maintMarginRatio']),
                      str(tier.get('cum', 0)) if isolated else '0', notional_price=str(valuation_price),
                      maintenance_brackets=snapshot['brackets'] if isolated else None)
    risk=evaluate_portfolio([exposure],snapshot['collateral'],snapshot['daily_loss'],snapshot['observed_at'],
                            now,limits,collateral_valuation_verified=True)
    slots=[{'index':i,'lower':str(a),'upper':str(b),'quantity':str(q),
            'seed':a>=price if sign==1 else b<=price} for i,(a,b) in enumerate(zip(levels,levels[1:]))]
    seed=q*sum(c['seed'] for c in slots)
    if seed and not close_lots.allows(seed):
        raise PreflightRejection('LOT_SIZE_REJECTED', 'Toplam grid başlangıç miktarı MARKET lot filtresine uymuyor.')
    core={'plan_digest':digest(plan),'slots':slots,'seed_quantity':str(seed),'notional_ceiling':str(notional),
          'exposures':[exposure_payload(exposure)]}
    return core | {'state':'READY','compiled_digest':digest(core),'risk':risk,
                   'execution_authorized':False,'geometric_rounding':'FLOOR_TO_TICK' if g['spacing']=='GEOMETRIC' else None}
