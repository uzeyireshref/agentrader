"""Fresh flat-account risk and executable parameter preparation for plan v2.

Multi-assets totals are USD values, not coin amounts. Restrict new capacity to
verified USDT collateral and convert the aggregate USD ceiling conservatively.
No settings or orders are changed here.
"""
from agentrader.bot.history import income_history
from agentrader.bot.brackets import select_bracket
import time
from agentrader.bot.preflight_errors import PreflightRejection, account_settings_mismatch
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from math import lcm

from agentrader.bot.management import split_targets
from agentrader.bot.order_rules import validate_order
from agentrader.bot.plan_v2 import validate_v2
from agentrader.bot.plans import digest
from agentrader.bot.portfolio import Exposure, evaluate_portfolio, exposure_payload
from agentrader.bot.lot_rules import order_lots
from agentrader.bot.stop_costs import budget_unit_cost, single_prices
from agentrader.bot.risk import exceeds, number


def fresh(data, symbol, now_ms, max_age):
    if data.get('symbol') != symbol or type(data.get('time')) is not int:
        raise ValueError('Fiyat sembolü/zamanı eksik.')
    if not -1000 <= now_ms-data['time'] <= max_age*1000:
        raise ValueError('Fiyat veya varlık endeksi eski.')


def usdt_eligibility(info):
    assets=[a for a in info.get('assets',[]) if a.get('asset')=='USDT']
    return assets[0].get('marginAvailable') if len(assets)==1 else None


def collateral_usdt(account, config, index=None, *, asset_eligibility=None):
    multi = config.get('multiAssetsMargin')
    if type(multi) is not bool:
        raise ValueError('Çoklu varlık modu doğrulanamadı.')
    assets = [a for a in account['assets'] if a['asset'] == 'USDT']
    if len(assets) != 1:
        raise ValueError('USDT teminat kaydı gerekli.')
    asset = assets[0]
    available = number(asset['availableBalance'])
    if multi:
        # Account v3 omits the V2 eligibility flag. Exchange information publishes
        # the same asset property; any explicit denial still blocks valuation.
        flags=[v for v in (asset.get('marginAvailable'),asset_eligibility) if v is not None]
        if not flags or any(type(v) is not bool or v is False for v in flags) or index is None:
            raise ValueError('USDT teminat uygunluğu/endeksi gerekli.')
        # In Multi-Assets mode availableBalance can include other currencies.
        # Cap capacity by actually held USDT, exclude positive unrealized PnL,
        # and deduct existing initial margin instead of counting foreign assets.
        own=number(asset['walletBalance'])+min(number(asset['unrealizedProfit']),Decimal(0))-number(asset['initialMargin'])
        if number(asset['initialMargin'])<0:raise ValueError('USDT başlangıç teminatı geçersiz.')
        available=min(available,own)
        # USD needed to acquire one USDT: use the larger quoted rate.
        rate = max(number(index['index']), number(index['askRate']))
        if rate <= 0 or number(index['index']) <= 0 or number(index['askRate']) <= 0:
            raise ValueError('USDT/USD dönüşüm fiyatı geçersiz.')
        ceiling = number(account['availableBalance']) / rate
    else:
        ceiling = number(account['availableBalance'])
    value = min(available, ceiling)
    if value <= 0:
        raise PreflightRejection('COLLATERAL_INSUFFICIENT','Doğrulanmış kullanılabilir USDT teminatı yok.')
    return value


def current_collateral(exchange,account,config,index=None):
    eligibility=None
    if config.get('multiAssetsMargin') is True and any(a.get('asset')=='USDT' and 'marginAvailable' not in a for a in account['assets']):
        eligibility=usdt_eligibility(exchange.get('/fapi/v1/exchangeInfo'))
    return collateral_usdt(account,config,index,asset_eligibility=eligibility)


def read_many(exchange, requests):
    """Bounded concurrent GETs, each with independent transport and no DB writer."""
    if not requests:return ()
    from agentrader.shared.exchange import DemoExchange
    from agentrader.shared.transport import JsonTransport
    if type(exchange) is DemoExchange and type(exchange.transport) is JsonTransport:
        from concurrent.futures import ThreadPoolExecutor
        def read(item):
            path,params=item
            reader=DemoExchange(exchange.config,transport=JsonTransport(governor=exchange.transport.governor,
                read_attempts=exchange.transport.read_attempts,sleep=exchange.transport.sleep))
            reader.offset_ms=exchange.offset_ms
            return reader.get(path,params)
        with ThreadPoolExecutor(max_workers=min(4,len(requests))) as pool:
            from contextvars import copy_context
            futures=[pool.submit(copy_context().run,read,item) for item in requests]
            return tuple(future.result() for future in futures)
    return tuple(exchange.get(path,params) for path,params in requests)


def symbol_metadata(exchange,symbol):
    return read_many(exchange,(
        ('/fapi/v1/symbolConfig',{'symbol':symbol}),
        ('/fapi/v1/leverageBracket',{'symbol':symbol}),('/fapi/v1/exchangeInfo',None)))


def collect_flat_snapshot(exchange, symbol, limits, clock=time.time, *, ownership=None,allow_target_owned=False):
    start = clock()
    exchange.sync_time()
    config,mode=read_many(exchange,(('/fapi/v1/accountConfig',None),('/fapi/v1/positionSide/dual',None)))
    if config.get('canTrade') is not True:
        raise PreflightRejection('ACCOUNT_NOT_ELIGIBLE','Hesap işlem uygunluğu doğrulanamadı.')
    if type(mode.get('dualSidePosition')) is not bool:
        raise ValueError('Pozisyon modu doğrulanamadı.')
    account,positions,normal,algos=read_many(exchange,((
        '/fapi/v3/account',None),('/fapi/v3/positionRisk',None),
        ('/fapi/v1/openOrders',None),('/fapi/v1/openAlgoOrders',None)))
    flat=not (any(number(p['positionAmt']) for p in account['positions']+positions) or normal or algos)
    proof=None
    if ownership is None:
        if not flat:raise PreflightRejection('ACCOUNT_NOT_FLAT','İlk v2 yürütmesi için hesap pozisyonsuz ve emirsiz olmalı.')
    else:
        if not allow_target_owned and (any(p['symbol']==symbol and number(p['positionAmt']) for p in positions)
                or any(o['symbol']==symbol for o in normal+algos)):
            raise PreflightRejection('TARGET_SYMBOL_OCCUPIED','Hedef sembolde mevcut pozisyon veya açık emir var.')
        proof=ownership.verify(positions=positions,normal=normal,algos=algos,account_positions=account['positions'])
        if not allow_target_owned and any(s['symbol']==symbol for s in proof['sessions']):
            raise PreflightRejection('TARGET_SYMBOL_OCCUPIED','Hedef sembolde mevcut bot oturumu var.')
        unprotected = [leg for leg in proof['sessions'] if not leg['protected']]
        if not allow_target_owned and unprotected:
            if all(leg.get('stop_disabled') for leg in unprotected):
                raise PreflightRejection('SESSION_STOP_DISABLED', 'Açık pozisyonun planında Stop Loss kapalı.')
            raise PreflightRejection('SESSION_PROTECTION_UNVERIFIED','Eş oturumların etkin stop koruması doğrulanmalı.')
        if allow_target_owned and (not any(s['symbol']==symbol and s['protected'] for s in proof['sessions']) or
                                   any(not s['protected'] for s in proof['sessions'])):
            raise ValueError('Risk artışında hedef dahil bütün oturumların koruması doğrulanmalı.')
    # Independent symbol metadata reads need not consume three serial network
    # round trips inside the 15-second account proof. Each worker has its own
    # HTTP transport; the host-wide rate governor remains shared.
    from agentrader.integration.preview_preflight import ReadOnlyDemoAccount
    settings,brackets,info=(exchange.read_symbol_metadata(symbol) if isinstance(exchange,ReadOnlyDemoAccount) else symbol_metadata(exchange,symbol))
    selected = [s for s in settings if s['symbol'] == symbol]
    if len(selected) != 1:
        raise ValueError('Sembol hesap ayarı doğrulanamadı.')
    brackets = [brackets] if isinstance(brackets, dict) else brackets
    selected_brackets = [b for b in brackets if b['symbol'] == symbol]
    if len(selected_brackets) != 1 or number(selected_brackets[0].get('notionalCoef', 1)) != 1:
        raise ValueError('Kaldıraç basamağı veya özel çarpanı ayrıca doğrulanmalı.')
    symbols = [s for s in info['symbols'] if s['symbol'] == symbol]
    if len(symbols) != 1:
        raise ValueError('Sembol filtreleri gerekli.')
    server_offset=getattr(exchange,'offset_ms',0)/1000
    midnight = datetime.fromtimestamp(start+server_offset, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    incomes = income_history(exchange, int(midnight.timestamp()*1000))
    relevant = [r for r in incomes if r['incomeType'] in ('REALIZED_PNL', 'COMMISSION', 'FUNDING_FEE')]
    if any(r['asset'] != 'USDT' for r in relevant):
        raise ValueError('Günlük sonuçların varlık dönüşümü gerekli.')
    pnl = sum((number(r['income']) for r in relevant), Decimal(0))
    if proof is not None and any(number(s['amount']) for s in proof['sessions']):
        usdt=[a for a in account['assets'] if a['asset']=='USDT']
        if len(usdt)!=1 or 'unrealizedProfit' not in usdt[0]:
            raise ValueError('Çoklu oturum günlük riski için USDT gerçekleşmemiş sonuç gerekli.')
        pnl+=min(number(usdt[0]['unrealizedProfit']),Decimal(0))
    quotes=read_many(exchange,((('/fapi/v1/assetIndex', {'symbol':'USDTUSD'}),) if config['multiAssetsMargin'] else ()) + (('/fapi/v1/premiumIndex',{'symbol':symbol}),))
    index=quotes[0] if config['multiAssetsMargin'] else None
    mark=quotes[-1]
    if index is not None and not isinstance(index, dict):
        raise ValueError('Tek USDTUSD endeksi bekleniyor.')
    end = clock()
    now_ms = int(end*1000) + getattr(exchange, 'offset_ms', 0)
    fresh(mark, symbol, now_ms, limits.max_age_seconds)
    if index is not None:
        fresh(index, 'USDTUSD', now_ms, limits.max_age_seconds)
    if not 0 <= end-start <= limits.max_age_seconds:
        raise PreflightRejection('SNAPSHOT_STALE','Hesap görünümü toplanırken eskidi.')
    if datetime.fromtimestamp(end+server_offset, timezone.utc).date() != midnight.date():
        raise PreflightRejection('SNAPSHOT_STALE','Gün değişti; günlük kayıp görünümü yenilenmeli.')
    return {'symbol_info': symbols[0], 'mark': mark, 'settings': selected[0],
            'settings_source': 'BINANCE_USDM_SYMBOL_CONFIG',
            'position_mode': 'hedge' if mode['dualSidePosition'] else 'one-way',
            'multi_assets': config['multiAssetsMargin'],
            'collateral': str(collateral_usdt(account, config, index,asset_eligibility=usdt_eligibility(info))),
            'daily_loss': str(max(-pnl, Decimal(0))),
            'brackets': selected_brackets[0]['brackets'], 'observed_at': start,
            'finished_at': end, 'now_ms': now_ms, 'flat_verified': flat,
            'target_flat_verified':not allow_target_owned,'ownership_verified':proof is not None,
            'ownership_digest':proof['digest'] if proof else None}


def joint_step(*steps):
    steps = [number(s) for s in steps if number(s) > 0]
    if not steps:
        raise ValueError('Pozitif miktar adımı gerekli.')
    scale = 10 ** max(max(-s.as_tuple().exponent, 0) for s in steps)
    return Decimal(lcm(*(int(s*scale) for s in steps))) / scale


def prepare_single(plan, snapshot, limits, now=None, *, observation=None):
    validate_v2(plan)
    if plan['execution']['strategy'] != 'SINGLE':
        raise ValueError('Grid için ayrı rezervasyon ve yürütme gerekli.')
    if plan['entry'].get('order_options', {}).get('price_match'):
        raise PreflightRejection('PRICE_MATCH_UNBOUNDED', 'Yeni risk için açık limit fiyatı gerekli.')
    if snapshot.get('flat_verified') is not True and not (snapshot.get('target_flat_verified') is True and snapshot.get('ownership_verified') is True):
        raise ValueError('Boş hesap kanıtı gerekli.')
    now = time.time() if now is None else now
    if not 0 <= now-snapshot['observed_at'] <= limits.max_age_seconds:
        raise PreflightRejection('SNAPSHOT_STALE','Hesap görünümü eskidi.')
    if snapshot['position_mode'] != plan['position_mode']:
        raise PreflightRejection('ACCOUNT_MODE_MISMATCH','Hesap pozisyon modu planla uyuşmuyor.')
    settings = snapshot['settings']
    account_leverage = int(settings['leverage'])
    if (account_leverage != plan['execution']['leverage']
            or settings['marginType'] != plan['execution']['margin_mode']):
        raise account_settings_mismatch(plan, snapshot, account_leverage, now, limits.max_age_seconds,
                                        'Kaldıraç/teminat ayarı planla uyuşmuyor; otomatik değiştirilmedi.')
    info, mark = snapshot['symbol_info'], snapshot['mark']
    if info.get('quoteAsset') != 'USDT' or info.get('contractType', 'PERPETUAL') != 'PERPETUAL':
        raise ValueError('USDT perpetual sözleşmesi gerekli.')
    if info['symbol'] != plan['symbol'] or mark['symbol'] != plan['symbol']:
        raise ValueError('Plan ve görünüm sembolü uyuşmuyor.')
    price = number(mark['markPrice'])
    direction = 1 if plan['direction'] == 'LONG' else -1
    stop = number(plan['stop']) if plan['stop'] is not None else None
    if stop is None and (auto_add := settings.get('isAutoAddMargin')) is not False and auto_add != 'false':
        raise PreflightRejection('ISOLATED_AUTO_MARGIN_UNVERIFIED',
                                 'Stop olmadan izole marjinde otomatik teminat ekleme kapalı olmalı.')
    condition = plan['entry']['condition']
    trigger = number(plan['entry']['trigger_price']) if plan['entry']['trigger_price'] is not None else None
    if condition == 'MARK_AT_OR_BELOW' and price > trigger or condition == 'MARK_AT_OR_ABOVE' and price < trigger:
        return {'state': 'WAITING_CONDITION', 'execution_authorized': False}
    entry = trigger if condition == 'LIMIT' else price
    for value in (price, entry):
        if (stop is not None and direction*(value-stop) <= 0 or
                plan['targets'] and direction*(number(plan['targets'][0]['price'])-value) <= 0):
            raise PreflightRejection('PRICE_OUTSIDE_PROTECTION','Fiyat stop ve hedef aralığı dışında.')
        if abs(value-number(plan['entry']['reference_price']))/number(plan['entry']['reference_price'])*10000 > number(plan['entry']['max_drift_bps']):
            raise PreflightRejection('PRICE_DRIFT_EXCEEDED','Fiyat onaylı tolerans dışında.')
    filters = {f['filterType']: f for f in info['filters']}
    lot = filters['LOT_SIZE']
    market_lot = filters.get('MARKET_LOT_SIZE', lot)
    amount = number(plan['sizing']['amount'])
    leverage = plan['execution']['leverage']
    kind = plan['sizing']['kind']
    reference = number(plan['entry']['reference_price']) if condition != 'LIMIT' else None
    risk_entry, worst_price = single_prices(plan['direction'], entry, price,
                                           number(plan['entry']['max_drift_bps']), reference=reference)
    unit_cost = budget_unit_cost(kind, risk_entry, stop, worst_price, leverage)
    quantity = order_lots(filters, market=True).floor(Fraction(amount) / unit_cost)
    if observation is not None:
        observation['quantity'] = str(quantity)
    if quantity <= 0:
        raise PreflightRejection('BUDGET_TOO_SMALL','Bütçe geçerli miktara yetmiyor.')
    notional = quantity*worst_price
    tier = select_bracket(snapshot['brackets'],notional,leverage)
    isolated = plan['execution']['margin_mode'] == 'ISOLATED'
    exposure = Exposure(plan['symbol'], plan['direction'], str(quantity), str(risk_entry),
                        plan['stop'], leverage, plan['execution']['margin_mode'],
                        str(tier['maintMarginRatio']), str(tier.get('cum', 0)) if isolated else '0',
                        notional_price=str(worst_price),
                        maintenance_brackets=snapshot['brackets'] if isolated else None)
    risk = evaluate_portfolio([exposure], snapshot['collateral'], snapshot['daily_loss'],
                              snapshot['observed_at'], now, limits,
                              collateral_valuation_verified=True)
    if Fraction(quantity) * unit_cost > Fraction(amount):
        raise PreflightRejection('BUDGET_TOO_SMALL', 'Nihai lot onaylanan bütçeyi aşıyor.')
    # SHORT adverse entry reduces nominal; enforce the high-price ceiling separately.
    if exceeds(notional, limits.max_notional):
        raise PreflightRejection('NOTIONAL_LIMIT','Nominal üst sınırı aşılıyor.')
    side = 'BUY' if direction == 1 else 'SELL'
    ps = 'BOTH' if plan['position_mode'] == 'one-way' else plan['direction']
    order = {'symbol': plan['symbol'], 'side': side, 'positionSide': ps,
             'type': 'LIMIT' if condition == 'LIMIT' else 'MARKET', 'quantity': str(quantity)}
    if condition == 'LIMIT':
        order.update(price=str(entry), timeInForce='GTC')
    from agentrader.bot.entry_options import apply_options
    order=apply_options(order,plan['entry'])
    proposal = validate_order(order, info, plan['position_mode'], 'OPEN', price, snapshot['now_ms'])
    targets = split_targets(str(quantity), plan['targets'], {'market': market_lot, 'lot': lot}) if plan['targets'] else []
    exit_side = 'SELL' if direction == 1 else 'BUY'
    protections = []
    from agentrader.bot.plan_v2 import single_protection_levels
    for kind_, value in single_protection_levels(plan):
        params = {'symbol': plan['symbol'], 'side': exit_side, 'positionSide': ps,
                  'type': kind_, 'closePosition': 'true', 'triggerPrice': value,
                  'workingType': 'MARK_PRICE'}
        protections.append(validate_order(params, info, plan['position_mode'], 'CLOSE', price, snapshot['now_ms']))
    return {'state': 'READY', 'plan_digest': digest(plan), 'quantity': str(quantity),
            'notional_ceiling': str(notional), 'risk': risk, 'entry': proposal,
            'targets': targets, 'protections': protections, 'exposures':[exposure_payload(exposure)],'execution_authorized': False}
