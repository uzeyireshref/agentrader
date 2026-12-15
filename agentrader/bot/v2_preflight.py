"""Fresh flat-account risk and executable parameter preparation for plan v2.

Multi-assets totals are USD values, not coin amounts. Restrict new capacity to
verified USDT collateral and convert the aggregate USD ceiling conservatively.
No settings or orders are changed here.
"""
from agentrader.bot.history import TERMINAL_ORDER_STATES, trading_income_usdt
from agentrader.bot.brackets import select_bracket, symbol_brackets, symbol_row
import time
from agentrader.shared.exchange import PUBLIC, PRIVATE
from agentrader.bot.preflight_errors import PreflightRejection, account_settings_mismatch
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from math import lcm

from agentrader.bot.management import split_targets
from agentrader.bot.order_rules import fresh, symbol_filters, validate_order
from agentrader.bot.plan_v2 import validate_v2
from agentrader.shared.records import digest
from agentrader.bot.portfolio import Exposure, evaluate_portfolio, exposure_payload
from agentrader.bot.lot_rules import order_lots
from agentrader.bot.stop_costs import budget_unit_cost, single_prices
from agentrader.bot.risk import number


def usdt_eligibility(info):
    assets=[a for a in info.get('assets',[]) if a.get('asset')=='USDT']
    return assets[0].get('marginAvailable') if len(assets)==1 else None


def collateral_usdt(account, config, index=None, *, asset_eligibility=None):
    multi = config.get('multiAssetsMargin')
    if type(multi) is not bool:
        raise PreflightRejection('MULTI_ASSETS_UNVERIFIED','Çoklu varlık modu doğrulanamadı.')
    try:
        asset, = (a for a in account['assets'] if a['asset']=='USDT')
        available = number(asset['availableBalance'])
        ceiling = number(account['availableBalance'])
        if multi:
            # Account v3 may omit eligibility. Any explicit denial still wins.
            flags = [v for v in (asset.get('marginAvailable'),asset_eligibility) if v is not None]
            margin = number(asset['initialMargin'])
            rates = number(index['index']), number(index['askRate'])
            if not flags or any(v is not True for v in flags) or margin<0 or min(rates)<=0:
                raise ValueError
            # Exclude foreign assets and positive PnL, using the higher USD cost of one USDT.
            own = number(asset['walletBalance']) + min(number(asset['unrealizedProfit']),Decimal(0)) - margin
            available = min(available,own)
            ceiling /= max(rates)
    except (KeyError, TypeError, ValueError):
        raise PreflightRejection('COLLATERAL_UNVERIFIED','USDT teminatı veya dönüşüm kuru doğrulanamadı.') from None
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
    return tuple(result() for result in read_results(exchange, requests))


def read_results(exchange, requests):
    """Return ordered result callbacks so each GET error reaches its own validator."""
    if not requests:return ()
    from agentrader.shared.exchange import DemoExchange
    from agentrader.shared.transport import JsonTransport
    if type(exchange) is DemoExchange and type(exchange.transport) is JsonTransport:
        from concurrent.futures import ThreadPoolExecutor
        def read(item):
            path,params=item
            reader=DemoExchange(exchange.config,_reader_of=exchange,transport=JsonTransport(governor=exchange.transport.governor,
                read_attempts=exchange.transport.read_attempts,sleep=exchange.transport.sleep))
            reader.offset_ms=exchange.offset_ms
            return reader.get(path,params)
        with ThreadPoolExecutor(max_workers=min(4,len(requests))) as pool:
            from contextvars import copy_context
            return tuple(pool.submit(copy_context().run,read,item).result for item in requests)
    from functools import partial
    return tuple(partial(exchange.get,path,params) for path,params in requests)


def single_details(exchange, groups, filled_entry=None, *, entries=None):
    """One bounded read group. Keep each result scoped to its session and order kind."""
    requests = {}
    known = {}
    for session, ids in groups:
        sid = session['id']
        if not (filled_entry and sid==filled_entry[0] and filled_entry[1]['status'] in TERMINAL_ORDER_STATES):
            order = entries.get((exchange.mutation_sequence,sid,session['symbol'],session['entry_id'])) if entries else None
            if order is None:
                requests[sid,None] = ('/fapi/v1/order',{'symbol':session['symbol'],'origClientOrderId':session['entry_id']})
            else:
                known[sid,None] = lambda row=order: row
        for cid in ids:
            requests[sid,cid] = ('/fapi/v1/algoOrder',{'clientAlgoId':cid})
    return known | dict(zip(requests,read_results(exchange,requests.values())))


def symbol_setting(rows, symbol, reason='SYMBOL_SETTINGS_UNVERIFIED'):
    row = symbol_row(rows,symbol,reason)
    leverage = str(row.get('leverage'))
    if row.get('marginType') in ('CROSSED','ISOLATED') and leverage.isascii() and leverage.isdecimal() and int(leverage)>0:
        return row
    raise PreflightRejection(reason,'Sembol hesap ayarı doğrulanamadı.')


def symbol_metadata(exchange,symbol,quotes=(),*,account_settings=None,portfolio_brackets=False):
    requests = (('/fapi/v1/leverageBracket',None if portfolio_brackets else {'symbol':symbol}),('/fapi/v1/exchangeInfo',None)) + quotes
    if account_settings is not None:
        return (account_settings, *read_many(exchange, requests))
    return read_many(exchange, (('/fapi/v1/symbolConfig',{'symbol':symbol}),) + requests)


def _cross_margin_matches(account, margin, pending, pnl):
    """Reconcile all cross positions once against the shared wallet."""
    asset = next(a for a in account['assets'] if a['asset'] == 'USDT')
    try:
        free = number(asset['availableBalance'])
        equity = Fraction(number(asset['crossWalletBalance'])) + pnl
        return (number(asset['openOrderInitialMargin']) == pending
                and number(asset['positionInitialMargin']) == margin - pending
                and ('initialMargin' not in asset or number(asset['initialMargin']) == margin)
                and number(asset['crossUnPnl']) == number(asset['unrealizedProfit']) == pnl
                and number(account['availableBalance']) == free and Fraction(free) + margin == equity)
    except (KeyError, ValueError):
        return False


def _funded_peers(proof, positions, account, normal):
    """Bind posted margin to its reservation without changing spendable cash."""
    def index(rows):
        return {(p['symbol'],p['positionSide']):p for p in rows}
    def values(row, pnl_key):
        fields = ('isolatedWallet','initialMargin',pnl_key)
        if all(row.get(k) is not None for k in fields):
            return tuple(number(row[k]) for k in fields)
    risk, balances = index(positions), index(account['positions'])
    funded, cross = {}, {}
    total_margin = total_pending = total_pnl = Fraction(0)
    entries = set()
    for leg in proof['sessions']:
        sid = leg['session_id']
        candidate = proof.get('funded_candidates', {}).get(sid)
        if not candidate or not leg['protected']:
            continue
        mode, reserved, entry = candidate
        key = leg['symbol'], leg['position_side']
        try:
            a, b = balances[key], risk[key]
            observed = values(a,'unrealizedProfit')
            if not observed or observed != values(b,'unRealizedProfit'):
                continue
            wallet, margin, pnl = observed
            if mode == 'CROSSED':
                pending = Fraction(number(b['openOrderInitialMargin']))
                position = number(b['positionInitialMargin'])
                if (wallet or b.get('marginAsset') != 'USDT'
                        or pending < 0 or (pending > 0) != bool(entry)
                        or position != Fraction(margin) - pending
                        or position < 0 or (position > 0) != bool(number(leg['amount']))
                        or (not position and pnl)):
                    continue
                if entry:
                    entries.add((leg['symbol'],entry))
                total_margin += Fraction(margin)
                total_pending += pending
                total_pnl += Fraction(pnl)
                cross[sid] = (mode,leg['symbol'],str(reserved),str(margin),str(max(pnl,0)))
                continue
        except (KeyError, ValueError):
            if mode != 'CROSSED':
                raise
            continue
        covered = min(wallet + min(pnl, Decimal(0)), margin)
        if covered > 0:
            funded[sid] = (mode,leg['symbol'],leg['amount'],str(covered),'0')
    if (cross and len(cross) == len(proof['sessions']) and len(entries) == len(normal)
            and entries == {(o['symbol'],o['clientOrderId']) for o in normal}
            and _cross_margin_matches(account,total_margin,total_pending,total_pnl)):
        return cross
    return {} if normal else funded


class ReadOnlyDemoAccount:
    """Expose only allowlisted GET requests; no settings, orders or listen keys."""
    def __init__(self, exchange):
        self._exchange = exchange

    @property
    def config(self):
        return self._exchange.config

    @property
    def offset_ms(self):
        return getattr(self._exchange,'offset_ms',0)

    def request(self, method, path, params=None):
        if method != 'GET' or path not in PUBLIC | PRIVATE:
            raise ValueError('READ_ONLY_DEMO_REQUEST_REQUIRED')
        return self._exchange.request(method, path, params)

    def get(self, path, params=None):
        return self.request('GET', path, params)

    def sync_time(self):
        # The concrete adapter's implementation performs only GET /time.
        return self._exchange.sync_time()

    def read_symbol_metadata(self,symbol):
        # Fixed GET-only metadata capability, never a general writer delegation.
        result=symbol_metadata(self._exchange,symbol)
        if isinstance(getattr(self,'calls',None),list):
            self.calls.extend(dict(method='GET',path=p,private=p in PRIVATE) for p in
                ('/fapi/v1/symbolConfig','/fapi/v1/leverageBracket','/fapi/v1/exchangeInfo'))
        return result


def account_inventory(exchange, symbol, *, allow_target_owned=False):
    account,positions,normal,algos=read_many(exchange,(
        ('/fapi/v3/account',None),('/fapi/v3/positionRisk',None),
        ('/fapi/v1/openOrders',None),('/fapi/v1/openAlgoOrders',None)))
    occupied={p['symbol'] for p in account['positions']+positions if number(p['positionAmt'])}
    if not allow_target_owned and (symbol in occupied or any(o['symbol']==symbol for o in normal+algos)):
        raise PreflightRejection('TARGET_SYMBOL_OCCUPIED','Hedef sembolde mevcut pozisyon veya açık emir var.')
    return account,positions,normal,algos,occupied


def collect_flat_snapshot(exchange, symbol, limits, clock=None, *, ownership=None,allow_target_owned=False,
                          decision_only=False,portfolio_brackets=False,full_history=True):
    if clock is None:clock = time.time
    start = clock()
    from agentrader.shared.exchange import sync_for_reads
    sync_for_reads(exchange)
    peer_settings = None
    if ownership is not None and decision_only:
        config, peer_settings = read_many(exchange, (('/fapi/v1/accountConfig',None),('/fapi/v1/symbolConfig',None)))
    else:
        config=exchange.get('/fapi/v1/accountConfig')
    if config.get('canTrade') is not True:
        raise PreflightRejection('ACCOUNT_NOT_ELIGIBLE','Hesap işlem uygunluğu doğrulanamadı.')
    if type(config.get('dualSidePosition')) is not bool:
        raise PreflightRejection('ACCOUNT_MODE_UNVERIFIED','Pozisyon modu doğrulanamadı.')
    account,positions,normal,algos,occupied=account_inventory(exchange,symbol,allow_target_owned=allow_target_owned)
    flat=not (occupied or normal or algos)
    proof=None
    if ownership is None:
        if occupied:raise PreflightRejection('POSITION_OWNERSHIP_UNVERIFIED','Açık pozisyonun oturumu doğrulanamadı.')
        if normal:raise PreflightRejection('ORDER_OWNERSHIP_UNVERIFIED','Açık normal emrin oturumu doğrulanamadı.')
        if algos:raise PreflightRejection('ALGO_OWNERSHIP_UNVERIFIED','Açık koşullu emrin oturumu doğrulanamadı.')
    else:
        proof=ownership.verify(positions=positions,normal=normal,algos=algos,account_positions=account['positions'],
                               snapshot_mode=config['dualSidePosition'], snapshot_settings=peer_settings)
        if not allow_target_owned and any(s['symbol']==symbol for s in proof['sessions']):
            raise PreflightRejection('TARGET_SYMBOL_OCCUPIED','Hedef sembolde mevcut bot oturumu var.')
        single_asset_entry = not allow_target_owned and config.get('multiAssetsMargin') is False
        unprotected = [leg for leg in proof['sessions'] if not leg['protected']
                       and not (decision_only and single_asset_entry and leg.get('stop_disabled') and leg.get('isolated_risk_reserved'))]
        if not allow_target_owned and unprotected:
            if all(leg.get('stop_disabled') for leg in unprotected):
                raise PreflightRejection('SESSION_STOP_DISABLED', 'Açık pozisyonun planında Stop Loss kapalı.')
            raise PreflightRejection('SESSION_PROTECTION_UNVERIFIED','Eş oturumların etkin stop koruması doğrulanmalı.')
        if allow_target_owned and (not any(s['symbol']==symbol and s['protected'] for s in proof['sessions']) or
                                   any(not s['protected'] for s in proof['sessions'])):
            raise PreflightRejection('SESSION_PROTECTION_UNVERIFIED','Risk artışında hedef dahil bütün oturumların koruması doğrulanmalı.')
    # With a daily cap, sample prices after the potentially paginated income history.
    need_income = limits.max_daily_loss is not None or (full_history and not decision_only)
    multi = config.get('multiAssetsMargin')
    prices = (('/fapi/v1/assetIndex', {'symbol':'USDTUSD'}),) if multi is True else ()
    prices += (('/fapi/v1/premiumIndex',{'symbol':symbol}),)
    settings,brackets,info,*quotes = (exchange.read_symbol_metadata(symbol) if isinstance(exchange,ReadOnlyDemoAccount)
                                     else symbol_metadata(exchange,symbol,() if need_income else prices,
                                                          account_settings=peer_settings,portfolio_brackets=portfolio_brackets))
    selected = symbol_setting(settings,symbol)
    ladder = symbol_brackets(brackets, symbol)
    metadata = symbol_row(info.get('symbols') if isinstance(info,dict) else None,symbol,'SYMBOL_FILTERS_UNVERIFIED')
    server_offset=getattr(exchange,'offset_ms',0)/1000
    midnight = datetime.fromtimestamp(start+server_offset, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    pnl = None
    if need_income:
        pnl = trading_income_usdt(exchange, int(midnight.timestamp()*1000))
        if proof is not None and any(number(s['amount']) for s in proof['sessions']):
            usdt=[a for a in account['assets'] if a['asset']=='USDT']
            if len(usdt)!=1 or 'unrealizedProfit' not in usdt[0]:
                raise PreflightRejection('COLLATERAL_UNVERIFIED','Çoklu oturum günlük riski için USDT gerçekleşmemiş sonuç gerekli.')
            pnl+=min(number(usdt[0]['unrealizedProfit']),Decimal(0))
    if not quotes:
        quotes=read_many(exchange,prices)
    index=quotes[0] if multi is True else None
    mark=quotes[-1]
    end = clock()
    now_ms = int(end*1000) + getattr(exchange, 'offset_ms', 0)
    fresh(mark, symbol, now_ms, limits.max_age_seconds)
    if multi is True:
        fresh(index, 'USDTUSD', now_ms, limits.max_age_seconds)
    if not 0 <= end-start <= limits.max_age_seconds:
        raise PreflightRejection('SNAPSHOT_STALE','Hesap görünümü toplanırken eskidi.')
    if pnl is not None and datetime.fromtimestamp(end+server_offset, timezone.utc).date() != midnight.date():
        raise PreflightRejection('SNAPSHOT_STALE','Gün değişti; günlük kayıp görünümü yenilenmeli.')
    return {'symbol_info': metadata, 'mark': mark, 'settings': selected,
            'settings_source': 'BINANCE_USDM_SYMBOL_CONFIG',
            'position_mode': 'hedge' if config['dualSidePosition'] else 'one-way',
            'multi_assets': multi,
            'collateral': str(collateral_usdt(account, config, index,asset_eligibility=usdt_eligibility(info))),
            'daily_loss': None if pnl is None else str(max(-pnl, Decimal(0))),
            'funded_peers': (_funded_peers(proof,positions,account,normal)
                             if proof and single_asset_entry else {}),
            'brackets': ladder, 'portfolio_brackets': brackets if portfolio_brackets else None, 'observed_at': start,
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
        raise PreflightRejection('ACCOUNT_NOT_FLAT','Boş hesap kanıtı gerekli.')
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
        raise PreflightRejection('CONTRACT_UNSUPPORTED','USDT perpetual sözleşmesi gerekli.')
    if info.get('symbol') != plan['symbol'] or mark.get('symbol') != plan['symbol']:
        raise PreflightRejection('SNAPSHOT_STALE','Plan ve görünüm sembolü uyuşmuyor.')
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
    reference = number(plan['entry']['reference_price'])
    drift = number(plan['entry']['max_drift_bps'])
    for value in (price,) if entry == price else (price, entry):
        if (stop is not None and direction*(value-stop) <= 0 or
                plan['targets'] and direction*(number(plan['targets'][0]['price'])-value) <= 0):
            raise PreflightRejection('PRICE_OUTSIDE_PROTECTION','Fiyat stop ve hedef aralığı dışında.')
        # A new post-only plan may rest away from Mark. Its explicit limit
        # remains bound to the approved reference, including at final send.
        if (value == price and plan['entry'].get('resting_price') is True
                and condition == 'LIMIT' and plan['entry'].get('order_options', {}).get('time_in_force') == 'GTX'
                and direction * (price - entry) > 0):
            continue
        if abs(value-reference)/reference*10000 > drift:
            raise PreflightRejection('PRICE_DRIFT_EXCEEDED','Fiyat onaylı tolerans dışında.')
    filters = symbol_filters(info,'OPEN')
    lot = filters['LOT_SIZE']
    market_lot = filters.get('MARKET_LOT_SIZE', lot)
    amount = number(plan['sizing']['amount'])
    leverage = plan['execution']['leverage']
    kind = plan['sizing']['kind']
    risk_entry, worst_price = single_prices(plan['direction'], entry, price, drift,
                                           reference=None if condition == 'LIMIT' else reference)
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
