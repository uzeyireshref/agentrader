"""Delivery evidence shared by SINGLE recovery and account ownership."""
import json
import re
from decimal import Decimal, InvalidOperation

from agentrader.shared.errors import ExchangeError


class ProtectionBudgetDeferred(ExchangeError):
    """A saved SINGLE protection intent was stopped before REST dispatch."""

    def __init__(self, error):
        super().__init__(str(error), delivery_status='NOT_SENT')


_DECIMALS = frozenset('price triggerPrice stopPrice quantity origQty executedQty actualQty remainingQty '
                      'cumQty cumQuote cumBase baseQty quoteQty avgPrice actualPrice activatePrice callbackRate icebergQty'.split())
_FLAGS = {'reduceOnly', 'closePosition', 'priceProtect'}
_IDS = {'algoId', 'orderId', 'actualOrderId', 'goodTillDate', 'triggerTime'}
_TEXT = frozenset('symbol side positionSide type origType algoType status algoStatus clientAlgoId clientOrderId '
                  'workingType timeInForce priceMatch selfTradePreventionMode'.split())
_FIELDS = _DECIMALS | _FLAGS | _IDS | _TEXT
_ACTIVE_NORMAL = {'NEW', 'PARTIALLY_FILLED', 'PENDING_CANCEL'}
_DECIMAL_TEXT = re.compile(r'-?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')


def _value(key, value):
    if key in _DECIMALS:
        if not _DECIMAL_TEXT.fullmatch(str(value)):
            raise ValueError('SINGLE geçersiz sayısal emir kanıtı.')
        try:
            parsed = Decimal(str(value))
        except InvalidOperation:
            raise ValueError('SINGLE geçersiz sayısal emir kanıtı.') from None
        if not parsed.is_finite() or parsed < 0:
            raise ValueError('SINGLE geçersiz sayısal emir kanıtı.')
        return parsed
    if key in _FLAGS:
        if str(value).lower() not in ('true', 'false'):
            raise ValueError('SINGLE geçersiz mantıksal emir kanıtı.')
        return str(value).lower() == 'true'
    if key in _IDS:
        if key == 'actualOrderId' and value in (None, ''):
            return 0  # Explicit venue sentinel for an untriggered parent.
        if not str(value).isascii() or not str(value).isdecimal():
            raise ValueError('SINGLE geçersiz emir kimliği veya zamanı.')
        result = int(value)
        if not result and key in ('algoId', 'orderId'):
            raise ValueError('SINGLE pozitif borsa emir kimliği gerekli.')
        return result
    if not isinstance(value, str) or not value:
        raise ValueError('SINGLE geçersiz emir alanı.')
    return value


def _financial_fields(row, algo):
    if not isinstance(row, dict):
        raise ValueError('SINGLE emir kanıtı nesne olmalı.')
    fields = {}
    for key in row.keys() & _FIELDS:
        value = row[key]
        if (algo and key in ('actualPrice', 'actualQty') and value in (None, '')
                and row.get('actualOrderId') in (None, '', 0, '0') and row.get('algoStatus') == 'NEW'):
            fields[key] = None  # Explicitly pending; no fill amount inferred.
        else:
            fields[key] = _value(key, value)
    quantity = 'quantity' if algo else 'origQty'
    for alias, key in (('qty', quantity), ('activationPrice', 'activatePrice'), ('priceRate', 'callbackRate'),
                       ('orderType', 'type') if algo else ('quantity', quantity)):
        if alias in row:
            value = _value(key, row[alias])
            if key in fields and fields[key] != value:
                raise ValueError('SINGLE alternatif emir alanları çelişiyor.')
            fields.pop(alias, None)
            fields[key] = value
    required = {'symbol', 'side', 'positionSide', 'type'}
    if algo:
        required.update(('clientAlgoId', 'algoId', 'algoStatus', 'algoType', 'triggerPrice', 'workingType'))
        if fields.get('closePosition') is not True:
            required.add('quantity')
            if fields.get('positionSide') == 'BOTH':
                required.add('reduceOnly')
    else:
        required.update(('clientOrderId', 'orderId', 'status', 'origQty', 'executedQty'))
        if fields.get('type') == 'LIMIT':
            required.update(('timeInForce', 'price'))
        if 'origQty' in fields and 'executedQty' in fields:
            remaining = fields['origQty'] - fields['executedQty']
            if remaining < 0 or fields.get('remainingQty', remaining) != remaining:
                raise ValueError('SINGLE kalan miktar gerçekleşmelerle uyuşmuyor.')
            fields['remainingQty'] = remaining
    if fields.get('timeInForce') == 'GTD':
        required.add('goodTillDate')
    if not required <= fields.keys():
        raise ValueError('SINGLE finansal emir kanıtı eksik.')
    if (('origQty' in required and fields['origQty'] == 0)
            or ('quantity' in required and fields['quantity'] == 0)
            or (algo and fields['type'] in ('STOP_MARKET', 'TAKE_PROFIT_MARKET') and fields['triggerPrice'] == 0)):
        raise ValueError('SINGLE emir miktarı veya tetik fiyatı pozitif olmalı.')
    return fields


def broker_id(row, key):
    return _value(key, row.get(key))


class OrderEvidence(dict):
    """Validated decision fields and the exact observation used for journaling."""

    def __init__(self, raw, *, algo):
        fields = _financial_fields(raw, algo)
        super().__init__(raw)
        self.update({key: str(value) if isinstance(value, Decimal) else value
                     for key, value in fields.items()})
        self.raw = raw


def raw_order(row):
    return row.raw if isinstance(row, OrderEvidence) else row


def _verify_views(details, open_orders, algo):
    client, status = ('clientAlgoId', 'algoStatus') if algo else ('clientOrderId', 'status')
    broker = 'algoId' if algo else 'orderId'
    identities = {(r.get('symbol'), _value(broker, r[broker])) for r in details.values() if broker in r}
    active = {'NEW'} if algo else _ACTIVE_NORMAL
    listed = set()
    for row in open_orders:
        cid = row.get(client)
        if not isinstance(cid, str) or not cid:
            raise ValueError('SINGLE açık emir kimliği eksik.')
        if cid not in details:
            if broker in row and (row.get('symbol'), _value(broker, row[broker])) in identities:
                raise ValueError('SINGLE aynı borsa emri farklı istemci kimliğiyle listelendi.')
            continue  # Account ownership checks foreign and other-session orders.
        detail = details[cid]
        if (cid in listed or detail.get(status) not in active
                or _financial_fields(row, algo) != _financial_fields(detail, algo)):
            raise ValueError('SINGLE koruma için açık liste ve emir kanıtı çelişiyor.')
        listed.add(cid)
    if listed != {cid for cid, row in details.items() if row.get(status) in active}:
        raise ValueError('SINGLE etkin emir açık listede doğrulanamadı; terminal durum belirsiz.')


def verify_protection_views(details, open_orders):
    _verify_views(details, open_orders, True)


def verify_normal_views(details, open_orders):
    _verify_views(details, open_orders, False)


def refresh_protection_views(exchange, evidence):
    current = {}
    for cid, prior in evidence.items():
        if prior.get('orderType', prior.get('type')) not in ('STOP_MARKET', 'TAKE_PROFIT_MARKET'):
            continue
        actual = exchange.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
        if _financial_fields(actual, True) != _financial_fields(prior, True):
            raise ValueError('SINGLE koruma kanıtı gönderim öncesinde değişti.')
        current[cid] = actual
    verify_protection_views(current, exchange.get('/fapi/v1/openAlgoOrders'))


def refresh_normal_views(exchange, evidence):
    current = {}
    for cid, prior in evidence.items():
        actual = exchange.get('/fapi/v1/order', {'symbol': prior['symbol'], 'origClientOrderId': cid})
        if _financial_fields(actual, False) != _financial_fields(prior, False):
            raise ValueError('SINGLE normal emir kanıtı gönderim öncesinde değişti.')
        current[cid] = actual
    verify_normal_views(current, exchange.get('/fapi/v1/openOrders'))


def intent_for(store, proposal):
    params = proposal['params']
    cid = params.get('clientAlgoId', params.get('newClientOrderId'))
    intent = store.intent(cid)
    if intent is not None and (intent['path'] != proposal['path'] or json.loads(intent['params']) != params):
        raise ValueError('SINGLE kurtarma niyeti kayıtlı emirle uyuşmuyor.')
    if intent is not None:
        evidence = json.loads(intent['response'] or 'null')
        if isinstance(evidence, dict) and evidence.get('broker_observed'):
            raise ValueError('SINGLE kurtarma kimliği borsada görünüyor; uzlaştırma gerekli.')
    return intent


def definitely_unsent(intent):
    if intent is None or intent['state'] != 'REJECTED':
        return False
    evidence = json.loads(intent['response'] or 'null')
    return (isinstance(evidence, dict) and evidence.get('delivery_status') == 'NOT_SENT'
            and evidence.keys() <= {'delivery_status', 'code', 'reason'})


def require_absent(store, exchange, proposal):
    """Check both order views and retain any contradiction across restarts."""
    params = proposal['params']
    algo = 'clientAlgoId' in params
    field = 'clientAlgoId' if algo else 'clientOrderId'
    cid = params['clientAlgoId' if algo else 'newClientOrderId']
    query = {field: cid} if algo else {'symbol': params['symbol'], 'origClientOrderId': cid}
    intent = intent_for(store, proposal)
    if intent is not None and not definitely_unsent(intent):
        raise ValueError('SINGLE kurtarma teslimatı belirsiz.')
    try:
        exchange.get(proposal['path'], query)
    except ExchangeError as exc:
        if exc.code != -2013:
            raise
        open_path = '/fapi/v1/openAlgoOrders' if algo else '/fapi/v1/openOrders'
        if not any(order.get(field) == cid for order in exchange.get(open_path)):
            return
    if intent is not None:
        evidence = json.loads(intent['response'])
        store.update(cid, intent['state'], evidence | {'broker_observed': True})
    elif store.reserve(cid, proposal['path'], params):
        store.update(cid, 'UNKNOWN', {'broker_observed': True})
    raise ValueError('SINGLE kurtarma kimliği borsada görünüyor; uzlaştırma gerekli.')
