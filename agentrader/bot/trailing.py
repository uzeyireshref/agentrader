"""Deterministic mark-price trailing policy; existing plans remain disabled."""
from agentrader.bot.lot_rules import round_price
from agentrader.bot.risk import number


def advance_trailing(policy, direction, mark, tick, current_stop, state=None, *, minimum_price='0'):
    sign=1 if direction=='LONG' else -1
    if direction not in ('LONG','SHORT'):
        raise ValueError('Takip yönü geçersiz.')
    price,step,previous=map(number,(mark,tick,current_stop))
    if min(price,step,previous)<=0:
        raise ValueError('Takip fiyat/adım/stop verisi geçersiz.')
    state=dict(state or {})
    watermark=number(state.get('watermark',price))
    watermark=max(watermark,price) if sign==1 else min(watermark,price)
    active=state.get('active',False) or sign*(watermark-number(policy['activation_price']))>=0
    state.update(watermark=str(watermark),active=active)
    if not active:
        return state,None
    raw=watermark*(1-sign*number(policy['distance_bps'])/10000)
    trigger=round_price(raw, {'minPrice':minimum_price,'tickSize':step}, up=sign==-1)
    if trigger<=0:
        raise ValueError('Takip stop fiyatı adımla ifade edilemiyor.')
    improvement=sign*(trigger-previous)
    if improvement<=0 or improvement/previous*10000<number(policy['min_step_bps']):
        return state,None
    return state,trigger
