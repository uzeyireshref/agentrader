"""Decimal portfolio risk for leveraged LONG/SHORT inventory and pending entries.

All inputs must come from a fresh, reconciled account snapshot. Pending reductions
never release margin or risk before their fills. This evaluator does not submit orders.
"""
from agentrader.bot.preflight_errors import PreflightRejection
from dataclasses import asdict, dataclass
from decimal import Decimal
from fractions import Fraction

from agentrader.bot.brackets import validate_brackets
from agentrader.bot.risk import RiskLimits, exceeds, number
from agentrader.bot.stop_costs import single_unit_risk


@dataclass(frozen=True)
class Exposure:
    symbol: str
    direction: str
    quantity: str
    entry: str
    stop: str | None
    leverage: int
    margin_mode: str
    maintenance_ratio: str
    maintenance_deduction: str = '0'
    extra_isolated_margin: str = '0'
    notional_price: str | None = None
    maintenance_brackets: list | None = None


def exposure_payload(exposure):
    body = asdict(exposure)
    if body['maintenance_brackets'] is None:
        del body['maintenance_brackets']
    return body


def liquidation_price(direction,quantity,entry,margin,maintenance_ratio,deduction='0'):
    q,e,m,r,d=map(number,(quantity,entry,margin,maintenance_ratio,deduction))
    if q<=0 or e<=0 or m<0 or not 0<=r<1 or d<0:
        raise ValueError('Likidasyon girdileri geçersiz.')
    if direction=='LONG': return max(Decimal(0),(q*e-m-d)/(q*(1-r)))
    if direction=='SHORT': return (q*e+m+d)/(q*(1+r))
    raise ValueError('Yön LONG veya SHORT olmalı.')


def isolated_liquidation_price(direction, quantity, entry_cost, wallet, brackets):
    """Solve the equity/maintenance intersection in its own notional bracket."""
    q, cost, margin = (Fraction(number(value)) for value in (quantity, entry_cost, wallet))
    if direction not in ('LONG', 'SHORT') or min(q, cost) <= 0 or margin < 0:
        raise ValueError('İzole likidasyon girdileri geçersiz.')
    rows = validate_brackets(brackets, require_leverage=False)
    sign = 1 if direction == 'LONG' else -1
    roots = []
    previous = None
    for row in rows:
        floor, cap, rate = (Fraction(number(row[k])) for k in
                            ('notionalFloor', 'notionalCap', 'maintMarginRatio'))
        if floor and 'cum' not in row:
            raise ValueError('İzole bakım basamağı kümülatif düzeltmesi eksik.')
        deduction = Fraction(number(row.get('cum', 0)))
        if previous is not None and floor * rate - deduction != floor * previous[0] - previous[1]:
            raise ValueError('İzole bakım basamakları sınırda süreksiz.')
        if not floor and deduction:
            raise ValueError('İlk bakım basamağının kümülatif düzeltmesi sıfır olmalı.')
        previous = rate, deduction
        root = (sign * cost - margin - deduction) / (sign - rate)
        if floor <= root < cap:
            roots.append(root / q)
    if sign == 1 and margin >= cost:
        return Decimal(0)
    if len(roots) != 1:
        raise ValueError('İzole likidasyon mevcut bakım basamaklarında doğrulanamadı.')
    root = roots[0]
    return Decimal(root.numerator) / Decimal(root.denominator)


def evaluate_portfolio(exposures,available_collateral,daily_loss,observed_at,now,
                       limits=RiskLimits(),fee_rate='0.001',liquidation_buffer_bps='25',
                       *,collateral_valuation_verified=False):
    if not collateral_valuation_verified:
        raise ValueError('Çoklu varlık/teminat değerlemesi doğrulanmadan giriş yapılamaz.')
    collateral,fee,buffer=map(number,(available_collateral,fee_rate,liquidation_buffer_bps))
    day = number(daily_loss) if daily_loss is not None or limits.max_daily_loss is not None else None
    if collateral<=0 or (day is not None and day<0) or not 0<=fee<=Decimal('.1') or not 0<=buffer<=1000:
        raise ValueError('Portföy girdileri geçersiz.')
    if not 0<=number(now)-number(observed_at)<=limits.max_age_seconds:
        raise PreflightRejection('SNAPSHOT_STALE','Portföy görünümü eski veya gelecekte.')
    if not exposures: raise ValueError('En az bir maruziyet gerekli.')
    groups={}
    for leg in exposures:
        if leg.direction not in ('LONG','SHORT') or leg.margin_mode not in ('CROSSED','ISOLATED'):
            raise ValueError('Desteklenmeyen yön veya teminat modu.')
        if type(leg.leverage) is not int or leg.leverage<1:
            raise ValueError('Kaldıraç geçersiz.')
        q,e,r,d,extra=map(number,(leg.quantity,leg.entry,leg.maintenance_ratio,
                                   leg.maintenance_deduction,leg.extra_isolated_margin))
        s = number(leg.stop) if leg.stop is not None else None
        if s is None and leg.margin_mode != 'ISOLATED':
            raise ValueError('Stop olmadan izole marjin gerekli.')
        if min(q,e)<=0 or (s is not None and s<=0) or not 0<=r<1 or d<0 or extra<0:
            raise ValueError('Maruziyet geçersiz.')
        valuation=number(leg.notional_price)if leg.notional_price is not None else e
        if valuation<e or valuation<=0:raise ValueError('Nominal değerleme fiyatı girişin altında olamaz.')
        if s is not None and ((leg.direction=='LONG' and s>=e) or (leg.direction=='SHORT' and s<=e)):
            raise ValueError('Stop yönle uyumsuz.')
        key=(leg.symbol,leg.direction)
        profile=(leg.leverage,leg.margin_mode,r,d,leg.maintenance_brackets)
        group=groups.setdefault(key,{'profile':profile,'qty':Decimal(0),'cost':Decimal(0),
                                    'loss':Decimal(0),'stop_fees':Decimal(0),'fees':Decimal(0),
                                    'valuation':Decimal(0),'stops':[],'extra':Decimal(0)})
        if group['profile']!=profile:
            raise ValueError('Aynı pozisyonda çelişen kaldıraç/teminat/basamak bilgisi.')
        gross, stop_fees, reserve = single_unit_risk(e, s, valuation, leg.leverage, fee)
        if s is None:
            group['loss']+=extra
        else:
            group['stops'].append(s)
        group['qty']+=q;group['cost']+=q*e;group['loss']+=q*gross
        group['stop_fees']+=q*stop_fees
        group['fees']+=q*reserve
        group['valuation']+=q*valuation
        group['extra']+=extra
    total=sum(g['valuation'] for g in groups.values())
    loss=sum(g['loss'] for g in groups.values())
    margin=sum(g['valuation']/g['profile'][0]+g['extra'] for g in groups.values())
    fees=sum(g['fees'] for g in groups.values())
    stop_fees=sum(g['stop_fees'] for g in groups.values())
    stop_risk=loss+stop_fees
    if exceeds(total, limits.max_notional): raise PreflightRejection('NOTIONAL_LIMIT','Toplam nominal tutar sınırı.')
    if exceeds(len(groups), limits.max_positions): raise PreflightRejection('POSITION_COUNT_LIMIT','Pozisyon sayısı sınırı.')
    if any(exceeds(g['loss'] + g['stop_fees'], limits.max_trade_loss) for g in groups.values()):
        raise PreflightRejection('TRADE_RISK_LIMIT','İşlem başına stop ve masraf bütçesi.')
    if exceeds(stop_risk, limits.max_total_loss): raise PreflightRejection('TOTAL_RISK_LIMIT','Toplam açık risk bütçesi.')
    if day is not None and exceeds(day + stop_risk, limits.max_daily_loss): raise PreflightRejection('DAILY_LOSS_LIMIT','Günlük kayıp bütçesi.')
    if margin+fees>collateral: raise PreflightRejection('COLLATERAL_INSUFFICIENT','Başlangıç teminatı ve masraf rezervi yetersiz.')
    isolated=sum(g['valuation']/g['profile'][0]+g['extra'] for g in groups.values() if g['profile'][1]=='ISOLATED')
    cross_total=sum(g['cost'] for g in groups.values() if g['profile'][1]=='CROSSED')
    results=[]
    for (symbol,direction),g in groups.items():
        leverage,mode,mmr,deduction,brackets=g['profile']
        allocation=(g['cost']/leverage+g['extra'] if mode=='ISOLATED'
                    else (collateral-isolated-fees)*g['cost']/cross_total)
        if mode == 'ISOLATED' and brackets is not None:
            try:
                liq = isolated_liquidation_price(direction, g['qty'], g['cost'], allocation, brackets)
            except ValueError as exc:
                raise PreflightRejection('LIQUIDATION_UNAVAILABLE', str(exc)) from exc
        else:
            liq=liquidation_price(direction,g['qty'],g['cost']/g['qty'],allocation,mmr,deduction)
        # Require every authorized stop to precede liquidation, conservatively.
        safe=not g['stops'] or (min(g['stops'])>liq*(1+buffer/10000) if direction=='LONG'
                               else max(g['stops'])<liq*(1-buffer/10000))
        if not safe: raise PreflightRejection('LIQUIDATION_BUFFER','Stop likidasyondan önce güvenli tamponla çalışmıyor.')
        results.append({'symbol':symbol,'direction':direction,'notional':str(g['valuation']),
                        'estimated_liquidation':str(liq),'margin_mode':mode})
    return {'notional':str(total),'initial_margin':str(margin),'fee_reserve':str(fees),
            'stop_loss_excluding_costs':str(loss),'stop_fee':str(stop_fees),'risk_with_fee_reserve':str(stop_risk),
            'positions':results,'warning':'Likidasyon hesabı modeldir; borsa basamağı/teminat verisi güncel doğrulanmalıdır.'}
