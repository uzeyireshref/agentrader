"""Delivery evidence shared by SINGLE recovery and account ownership."""
import json
import re
import time
from decimal import Decimal, InvalidOperation

from agentrader.shared.errors import ExchangeError


class ProtectionBudgetDeferred(ExchangeError):
    """A temporary read failure or request limit stopped a saved protection before dispatch."""

    def __init__(self, error):
        super().__init__(str(error), delivery_status='NOT_SENT')


class IncompleteOrderEvidence(ValueError):
    """A broker view lacks fields required for a financial decision."""


_FILL_TOTALS = frozenset('cumQty cumQuote cumBase baseQty quoteQty avgPrice'.split())
_ALGO_CHILD_FIELDS = {'actualOrderId', 'triggerTime', 'actualPrice', 'actualQty'}
_ATTACHED_PRICES = {'slPrice', 'slTriggerPrice', 'tpPrice', 'tpTriggerPrice'}
_DECIMALS = (frozenset('price triggerPrice stopPrice quantity origQty executedQty actualQty remainingQty '
                       'actualPrice activatePrice callbackRate icebergQty'.split()) | _FILL_TOTALS | _ATTACHED_PRICES)
_FLAGS = {'reduceOnly', 'closePosition', 'priceProtect'}
_IDS = {'algoId', 'orderId', 'actualOrderId', 'goodTillDate', 'triggerTime'}
_TEXT = frozenset('symbol side positionSide type origType algoType status algoStatus clientAlgoId clientOrderId '
                  'workingType timeInForce priceMatch selfTradePreventionMode'.split())
_FIELDS = _DECIMALS | _FLAGS | _IDS | _TEXT
_ACTIVE_NORMAL = {'NEW', 'PARTIALLY_FILLED', 'PENDING_CANCEL'}
_CLOSE_ALL_TYPES = {'STOP_MARKET', 'TAKE_PROFIT_MARKET'}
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
        elif (algo and key == 'actualQty' and value is None and row.get('algoStatus') == 'EXPIRED'
              and row.get('actualOrderId') in ('', '0', 0) and 'actualOrderId' in row
              and _value('triggerTime', row.get('triggerTime')) == 0
              and _value('actualPrice', row.get('actualPrice')) == 0):
            fields[key] = None  # Binance returns null quantity for an untriggered expired sibling.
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
        required.update(('clientAlgoId', 'algoId', 'algoStatus', 'algoType', 'workingType'))
        if fields.get('type') != 'TRAILING_STOP_MARKET':
            required.add('triggerPrice')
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
        missing = ', '.join(sorted(required - fields.keys()))
        raise IncompleteOrderEvidence(f'SINGLE finansal emir kanıtı eksik. Alanlar {missing}.')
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


def _comparison_fields(row, algo, *, bound_options=()):
    fields = _financial_fields(raw_order(row), algo)
    # Compare order terms and evidence. Omitted inactive fields and their venue
    # sentinels have the same meaning, but observed effects retain their values.
    inactive = {'closePosition': False, 'priceProtect': False, 'priceMatch': 'NONE', 'icebergQty': 0}
    if fields.get('timeInForce') != 'GTD':
        inactive['goodTillDate'] = 0
    if algo:
        inactive.update(dict.fromkeys(_ATTACHED_PRICES, 0))
        kind = fields['type']
        if kind in _CLOSE_ALL_TYPES and fields.get('closePosition') is True and fields.get('quantity', 0) == 0:
            fields.pop('reduceOnly', None)
            inactive['quantity'] = 0
        if fields['algoStatus'] == 'NEW':
            if any(fields.get(key) for key in _ALGO_CHILD_FIELDS):
                raise ValueError('NEW koşullu emir tetiklenme veya gerçekleşme kanıtı taşıyor.')
            for key in _ALGO_CHILD_FIELDS:
                fields.pop(key, None)
        if kind.endswith('_MARKET'):
            inactive['price'] = 0
    else:
        if fields['executedQty'] == 0:
            inactive.update(dict.fromkeys(_FILL_TOTALS, 0))
        if fields['type'] == 'MARKET':
            inactive['price'] = 0
        if fields.get('origType', fields['type']) in ('MARKET', 'LIMIT'):
            inactive['stopPrice'] = 0
    for key in bound_options:
        fields.pop(key, None)
    return {key: value for key, value in fields.items() if key not in inactive or value != inactive[key]}


class ProtectionEvidenceError(ValueError):
    """A failed proof with the scoped observations safe to publish for review."""

    def __init__(self, params, source, reason, *views, status='UNVERIFIED', temporal=False):
        super().__init__(reason)
        self.client_id = params['clientAlgoId']
        self.status = status
        self.source = source
        self.temporal = temporal
        self.observed_at = time.time()
        self.observations = []
        for view, row in views:
            if not isinstance(row, dict):
                continue
            try:
                identity = broker_id(row, 'algoId')
            except ValueError:
                continue
            state = row.get('algoStatus')
            update = row.get('updateTime')
            scoped = all(row.get(key) == params.get(key)
                         for key in ('clientAlgoId', 'symbol', 'positionSide', 'side', 'algoType'))
            scoped = scoped and row.get('orderType', row.get('type')) == params['type']
            self.observations.append(dict(source=view, algo_id=identity,
                state=state if isinstance(state, str) else None,
                scope_matches=scoped,
                broker_update_time_ms=update if type(update) is int and update >= 0 else None))

    def status_fields(self):
        fields = dict(evidence_status=self.status, evidence_source=self.source,
                      evidence_reason=str(self), evidence_observed_at=self.observed_at,
                      broker_observations=self.observations)
        if self.temporal:
            fields['temporal_rejection'] = True
        if self.observations:
            row = next((row for row in self.observations if row['source'] == self.source), self.observations[0])
            fields['observed_broker_record'] = {key: row[key] for key in ('algo_id', 'state')}
        return fields


def protection_conflicts(health):
    """Load the persistent ordering of applicable contradictions in one session."""
    conflicts = dict(health.get('protection_conflicts', {}))
    for leg in health.get('close_status', []):
        for order in leg.get('local_protections', []):
            if order.get('evidence_status') != 'UNVERIFIED' or order.get('temporal_rejection'):
                continue
            prior = order.get('last_broker_record') or {}
            identity = prior.get('algo_id')
            if type(identity) is not int or identity <= 0:
                continue
            cid = order['client_algo_id']
            for view in order.get('broker_observations', []):
                update = view.get('broker_update_time_ms')
                if (view['algo_id'] != identity or type(update) is not int or update <= 0
                        or not _scoped_conflict_view(order, view)):
                    continue
                old = conflicts.get(cid)
                if old is None or update > old['update_time_ms']:
                    conflicts[cid] = dict(algo_id=identity, symbol=leg['symbol'],
                        position_side=leg['position_side'], type=order['type'], update_time_ms=update)
    return conflicts


def _scoped_conflict_view(order, view):
    if order.get('evidence_source') not in (view['source'], 'DETAIL_AND_OPEN_LIST'):
        return False
    if 'scope_matches' in view:
        return view['scope_matches']
    # Old status rows recorded identity and time without the raw scope.
    # Field-specific content checks ran after the scope checks in that schema.
    reason = order.get('evidence_reason', '')
    if order.get('evidence_source') == 'DETAIL_AND_OPEN_LIST':
        return reason == 'SINGLE koruma için açık liste ve emir kanıtı çelişiyor.'
    return reason.startswith(('reduceOnly ', 'closePosition ', 'quantity ', 'triggerPrice ',
                              'activatePrice ', 'callbackRate ', 'priceProtect ', 'Close-all ',
                              'NEW koşullu emir alt emir ', 'Koşullu emir tetik koruması '))


def read_protection_conflicts(store, session_id):
    from agentrader.bot.single_evidence import read_session_evidence

    proof = read_session_evidence(store.db, session_id)
    if proof:
        return {cid: dict(algo_id=row['algo_id'], symbol=row['params']['symbol'],
                          position_side=row['params']['positionSide'], type=row['params']['type'],
                          update_time_ms=row['floor'])
                for cid, row in proof[1]['orders'].items() if row['unresolved']}
    row = store.db.execute('SELECT value FROM control WHERE name=?', ('runtime_health:'+session_id,)).fetchone()
    return protection_conflicts(json.loads(row[0])) if row else {}


def bind_protection(raw, params, previous, *, source='DETAIL'):
    """Bind an algo observation to its submitted protection and prior identity."""
    try:
        return _bind_protection(raw, params, previous)
    except (ValueError, KeyError) as error:
        status = 'MISSING' if isinstance(error, IncompleteOrderEvidence) else 'UNVERIFIED'
        raise ProtectionEvidenceError(params, source, str(error), (source, raw_order(raw)), status=status) from error


def close_all_reduce_only_echo(params):
    return (params.get('type') in _CLOSE_ALL_TYPES and params.get('closePosition') in (True, 'true')
            and 'reduceOnly' not in params and 'quantity' not in params)


def _bind_protection(raw, params, previous):
    row = OrderEvidence(raw_order(raw), algo=True)
    close_all = params.get('closePosition') in (True, 'true')
    kind = params['type']
    status = row['algoStatus']
    for field in ('clientAlgoId', 'symbol', 'side', 'positionSide', 'type', 'algoType', 'workingType'):
        if row[field] != params[field]:
            raise ValueError(f'{field} kayıtlı korumayla uyuşmuyor.')
    if row.get('closePosition', False) != close_all:
        raise ValueError('closePosition kayıtlı korumayla uyuşmuyor.')
    # Binance can echo reduceOnly=true for a close-all order without a reduceOnly input.
    if not close_all_reduce_only_echo(params) and (
            row.get('reduceOnly', False) != (params.get('reduceOnly') in (True, 'true'))):
        raise ValueError('reduceOnly kayıtlı korumayla uyuşmuyor.')
    if close_all and (quantity := _value('quantity', row.get('quantity', 0))) != 0:
        # Binance echoes the filled child quantity on a finished close-position order.
        if not (status == 'FINISHED' and kind in _CLOSE_ALL_TYPES and 'quantity' not in params
                and row.get('actualOrderId') and row.get('triggerTime')
                and row.get('actualQty') is not None and quantity == _value('actualQty', row['actualQty'])):
            if status == 'FINISHED':
                raise ValueError('Terminal close-all miktarı geçerli tetik ve gerçekleşmeyle uyuşmuyor.')
            raise ValueError('Close-all miktarı sıfır olmalı.')
    if status == 'NEW' and row.get('actualOrderId', 0) != 0:
        raise ValueError('NEW koşullu emir alt emir kimliği taşıyor.')
    if status not in {'NEW','TRIGGERING','TRIGGERED','CANCELED','EXPIRED','REJECTED','FINISHED'}:
        raise ValueError('Koşullu emir durumu geçersiz.')
    if previous.get('delivery_status') == 'NOT_SENT':
        raise ValueError('Kesin gönderilmeme kaydı broker gözlemiyle çelişiyor.')
    if 'algoId' in previous and broker_id(previous, 'algoId') != row['algoId']:
        raise ValueError('algoId son kayıtlı broker kimliğiyle uyuşmuyor.')
    if previous.get('algoStatus') in {'CANCELED','EXPIRED','REJECTED','FINISHED'} and previous['algoStatus'] != status:
        raise ValueError('Son terminal emir durumu değişti.')
    for field in ('quantity', 'triggerPrice', 'activatePrice', 'callbackRate', 'priceProtect'):
        if field not in params:
            continue
        if field not in row and kind == 'TRAILING_STOP_MARKET' and field in ('activatePrice','callbackRate'):
            continue  # A venue view may omit trailing settings. Corroboration checks coverage.
        if field not in row:
            raise IncompleteOrderEvidence(f'{field} için broker kanıtı eksik.')
        if _value(field, row[field]) != _value(field, params[field]):
            raise ValueError(f'{field} kayıtlı korumayla uyuşmuyor.')
    if row.get('priceProtect', False) != (params.get('priceProtect') in (True, 'true')):
        raise ValueError('Koşullu emir tetik koruması uyuşmuyor.')
    before, after = previous.get('updateTime'), row.get('updateTime')
    if type(before) is int and type(after) is int and after < before:
        raise ValueError('Koşullu emir gözlemi kayıtlı kanıttan eski.')
    return row


def corroborate_protection(detail, open_orders, params, previous, *, conflict=None):
    """Bind each matching view to the same intent before comparing the views."""
    trailing = (params.keys() & {'activatePrice', 'callbackRate'}
                if params['type'] == 'TRAILING_STOP_MARKET' else ())
    cid=detail['clientAlgoId']
    matching=[]
    views = [('DETAIL', detail)]
    for raw in open_orders:
        if raw.get('clientAlgoId') == cid or (
                raw.get('symbol') == detail['symbol'] and 'algoId' in raw
                and broker_id(raw,'algoId') == detail['algoId']):
            views.append(('OPEN_LIST', raw))
            try:
                listed=bind_protection(raw,params,previous,source='OPEN_LIST')
            except ProtectionEvidenceError as error:
                raise ProtectionEvidenceError(params, 'OPEN_LIST', str(error), *views, status=error.status) from error
            if any(field not in detail and field not in listed for field in trailing):
                raise ProtectionEvidenceError(params, 'DETAIL_AND_OPEN_LIST',
                    'Trailing aktivasyon veya callback kanıtı eksik.', *views, status='MISSING')
            matching.append(listed)
    if detail['algoStatus'] == 'NEW' and not matching:
        raise ProtectionEvidenceError(params, 'OPEN_LIST', 'Etkin emir açık listede bulunamadı.',
                                      *views, status='MISSING')
    try:
        _verify_views({cid: detail}, matching, True, bound_options=trailing)
    except ValueError as error:
        raise ProtectionEvidenceError(params, 'DETAIL_AND_OPEN_LIST', str(error), *views) from error
    if (conflict is not None and conflict['algo_id'] == detail['algoId']
            and conflict['symbol'] == params['symbol'] and conflict['position_side'] == params['positionSide']
            and conflict['type'] == params['type']):
        for source, row in views:
            update = row.get('updateTime')
            if type(update) is not int or update <= conflict['update_time_ms']:
                raise ProtectionEvidenceError(params, source,
                    'Emir güncellemesi kayıtlı koruma çelişkisinden daha yeni olarak doğrulanamadı.',
                    *views, temporal=True)


def _verify_views(details, open_orders, algo, *, bound_options=()):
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
                or _comparison_fields(row, algo, bound_options=bound_options)
                != _comparison_fields(detail, algo, bound_options=bound_options)):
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
        if _comparison_fields(actual, True) != _comparison_fields(prior, True):
            raise ValueError('SINGLE koruma kanıtı gönderim öncesinde değişti.')
        current[cid] = actual
    verify_protection_views(current, exchange.get('/fapi/v1/openAlgoOrders'))


def read_bound_algo(exchange, params, previous):
    cid = params['clientAlgoId']
    identity = previous.get('algoId')
    try:
        order = exchange.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
    except ExchangeError as exc:
        # The client-ID index may lag a successful create acknowledgement.
        if exc.code != -2013 or previous.get('clientAlgoId') != cid or type(identity) is not int or identity <= 0:
            raise
        order = exchange.get('/fapi/v1/algoOrder', {'algoId': identity})
    if order.get('clientAlgoId') != cid or (identity is not None and order.get('algoId') != identity):
        raise ValueError('Koşullu emir kimlikleri kayıtlı emirle uyuşmuyor.')
    return order


def refresh_active_protections(exchange, store, session_id, proposals, evidence):
    """Refresh the recorded active protections after the venue filter reads."""
    if not proposals:
        return
    conflicts = read_protection_conflicts(store, session_id)
    details = {}
    for proposal in proposals:
        params = proposal['params']
        cid = params['clientAlgoId']
        saved = intent_for(store, proposal)
        if saved is None or cid not in evidence:
            raise ProtectionEvidenceError(params, 'DETAIL', 'Gönderim için kayıtlı etkin koruma eksik.', status='MISSING')
        prior = bind_protection(evidence[cid], params, json.loads(saved['response'] or '{}'))
        current = bind_protection(read_bound_algo(exchange, params, prior), params, prior)
        if current['algoStatus'] != 'NEW':
            raise ProtectionEvidenceError(params, 'DETAIL', 'Gönderim öncesinde koruma etkin değil.', ('DETAIL', current))
        details[cid] = (params, prior, current)
    listing = exchange.get('/fapi/v1/openAlgoOrders')
    for cid, (params, prior, current) in details.items():
        corroborate_protection(current, listing, params, prior, conflict=conflicts.get(cid))


class ObservationChanged(ValueError):
    """Discard the snapshot before dispatch. A new decision needs fresh ownership."""


def refresh_normal_views(exchange, evidence, *, symbol=None, additional_reads=()):
    from agentrader.bot.v2_preflight import read_many

    if symbol is not None and any(prior['symbol'] != symbol for prior in evidence.values()):
        raise ValueError('SINGLE normal emir kanıtı hedef sembolle uyuşmuyor.')
    requests = tuple(('/fapi/v1/order', {'symbol': prior['symbol'], 'origClientOrderId': cid})
                     for cid, prior in evidence.items())
    listing = ('/fapi/v1/openOrders', {'symbol': symbol} if symbol else None)
    observations = read_many(exchange, (*additional_reads, *requests, listing))
    details = observations[len(additional_reads):-1]
    opened = observations[-1]
    if not isinstance(opened, list) or (symbol is not None and any(
            not isinstance(row, dict) or row.get('symbol') != symbol or row.get('clientOrderId') not in evidence
            for row in opened)):
        raise ValueError('SINGLE açık emir listesi hedef sembolün sahipliğiyle uyuşmuyor.')
    current = {}
    for (cid, prior), actual in zip(evidence.items(), details):
        before, after = _comparison_fields(prior, False), _comparison_fields(actual, False)
        if before != after:
            mutable = _FILL_TOTALS | {'status', 'executedQty', 'remainingQty'}
            if (before['status'] not in _ACTIVE_NORMAL or after['executedQty'] < before['executedQty']
                    or any(before.get(k) != after.get(k) for k in (before.keys() | after.keys()) - mutable)):
                raise ValueError('SINGLE normal emir kanıtı gönderim öncesinde değişti.')
            raise ObservationChanged('SINGLE normal emir kanıtı gönderim öncesinde değişti.')
        current[cid] = actual
    verify_normal_views(current, opened)
    return opened, observations[:len(additional_reads)]


def intent_for(store, proposal, *, observe_conflict=False):
    """Bind the intent to its proposal. Only read-side reconciliation may inspect a conflict."""
    params = proposal['params']
    cid = params.get('clientAlgoId', params.get('newClientOrderId'))
    intent = store.intent(cid)
    if intent is not None and (intent['path'] != proposal['path'] or json.loads(intent['params']) != params):
        raise ValueError('SINGLE kurtarma niyeti kayıtlı emirle uyuşmuyor.')
    if intent is not None and not observe_conflict:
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


# DA-02 must verify the endpoint, code, status and visibility behavior before
# a combination can be added. Values are verified minimum visibility delays.
CONFIRMED_SL_REJECTIONS = {}


def confirmed_sl_rejection(proposal, evidence):
    if (proposal['path'] == '/fapi/v1/algoOrder'
            and proposal['params'].get('type') == 'STOP_MARKET'
            and evidence.get('delivery_status') == 'REJECTED'):
        return CONFIRMED_SL_REJECTIONS.get((evidence.get('code'), evidence.get('http_status')))
    return None


def require_absent_after_sync_reject(store, exchange, proposal, *, journal=None):
    """Corroborate a separately verified rejection using the original algo ID."""
    cid = proposal['params']['clientAlgoId']
    intent = intent_for(store, proposal, observe_conflict=True)
    evidence = json.loads(intent['response'] or 'null') if intent else None
    if not isinstance(evidence, dict) or evidence.get('broker_rejected_sync') is not True:
        raise ValueError('SINGLE senkron stop reddi doğrulanmadı.')
    conflicted = intent['state'] == 'UNKNOWN' and evidence.get('broker_observed') is True
    if not conflicted and (intent['state'] != 'REJECTED' or confirmed_sl_rejection(proposal, evidence) is None):
        raise ValueError('SINGLE senkron stop reddi doğrulanmadı.')
    try:
        detail = exchange.get(proposal['path'], {'clientAlgoId': cid})
    except ExchangeError as exc:
        if exc.code != -2013:
            raise
        detail = None
    try:
        listed = exchange.get('/fapi/v1/openAlgoOrders', {'symbol': proposal['params']['symbol']})
    except (ValueError, ExchangeError, OSError):
        if journal is not None and detail is not None:
            journal.observe(proposal, detail, None, expected_absent=True)
        raise
    bound = journal.order(cid).get('algo_id') if journal is not None else None
    observed = [row for row in listed if row.get('clientAlgoId') == cid or
                bound is not None and str(row.get('algoId')) == str(bound)]
    if detail is None and not observed and not conflicted:
        return journal.record_rejection_absence(proposal, evidence) if journal is not None else None
    if journal is not None:
        journal.observe(proposal, detail, listed, expected_absent=True)
    elif detail is not None or observed:
        timestamps = [row['updateTime'] for row in [detail, *observed]
                      if row and type(row.get('updateTime')) is int]
        floor = max([evidence.get('sl_conflict_update_ms', 0), *timestamps])
        store.update(cid, 'UNKNOWN', evidence | {'broker_observed': True, 'sl_conflict_update_ms': floor})
    raise ValueError('Reddedilen SINGLE stop kimliği borsada görünüyor.')


def require_absent(store, exchange, proposal, *, journal=None, symbol_scoped=False, opened=None):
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
        detail = exchange.get(proposal['path'], query)
    except ExchangeError as exc:
        if exc.code != -2013:
            raise
        open_path = '/fapi/v1/openAlgoOrders' if algo else '/fapi/v1/openOrders'
        detail = None
        if opened is None:
            opened = exchange.get(open_path, {'symbol': params['symbol']}) if symbol_scoped else exchange.get(open_path)
        if symbol_scoped and (not isinstance(opened, list) or any(
                not isinstance(order, dict) or order.get('symbol') != params['symbol'] for order in opened)):
            raise ValueError('SINGLE yokluk kontrolünün açık emir listesi geçersiz.')
        bound = journal.order(cid).get('algo_id') if journal is not None else None
        if not any(order.get(field) == cid or (bound is not None and order.get('symbol') == params['symbol']
                   and str(order.get('algoId')) == str(bound)) for order in opened):
            return
    if journal is not None:
        if intent is None:
            store.reserve(cid, proposal['path'], params)
        try:
            journal.observe(proposal, detail, opened if opened is not None else [], expected_absent=True)
        except ProtectionEvidenceError as conflict:
            raise ValueError('SINGLE kurtarma kimliği borsada görünüyor; uzlaştırma gerekli.') from conflict
        raise ValueError('SINGLE kurtarma kimliği borsada görünüyor; uzlaştırma gerekli.')
    if intent is not None:
        evidence = json.loads(intent['response'])
        store.update(cid, intent['state'], evidence | {'broker_observed': True})
    elif store.reserve(cid, proposal['path'], params):
        store.update(cid, 'UNKNOWN', {'broker_observed': True})
    raise ValueError('SINGLE kurtarma kimliği borsada görünüyor; uzlaştırma gerekli.')
