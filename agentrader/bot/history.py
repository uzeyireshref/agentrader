"""Bounded REST history collection; never return a truncated risk view."""
import json
import time
from decimal import Decimal, InvalidOperation


class IncompleteHistory(ValueError):
    pass


class UnboundTradeOrder(IncompleteHistory):
    def __init__(self, order_ids):
        super().__init__('Gerçekleşme geçmişi yabancı emir içeriyor.')
        self.order_ids = order_ids


class TradeHistoryCoverage(IncompleteHistory):
    """A local coverage boundary prevented ownership verification."""
    def __init__(self, message, code, start_ms, end_ms):
        super().__init__(message)
        self.diagnostic = dict(category='TRADE_HISTORY_COVERAGE', code=code,
                               window_start_ms=start_ms, window_end_ms=end_ms)

    def bind(self, session_id, checkpoint):
        self.diagnostic.update(affected_session_id=session_id, **checkpoint)
        return self


class PendingTradeHistory(IncompleteHistory):
    """Broker orders prove more fills than the current REST history contains."""


TERMINAL_ORDER_STATES = frozenset({'FILLED', 'CANCELED', 'EXPIRED', 'EXPIRED_IN_MATCH', 'REJECTED'})


def _trade_binding(session):
    return dict(session_id=session['id'], account_ref=session['account_ref'], symbol=session['symbol'],
                plan_digest=session['plan_ref']['digest'], started_ms=session['started_ms'])


def record_closed_trade_proof(session, verified_trades):
    """Attach exact owned fills to the same record that will commit the verified close."""
    if not verified_trades:
        return
    from agentrader.shared.records import digest

    body = _trade_binding(session) | dict(
        last_trade_ms=max(t['time'] for t in verified_trades),
        trades={str(t['id']): digest(t) for t in verified_trades},
    )
    session['closed_trade_proof'] = body | {'digest': digest(body)}


def _exclude_closed_trades(runner, session, trades, known_orders):
    # Known live orders always take precedence. Unproven rows remain visible to ownership checks.
    unknown = [t for t in trades if str(t['orderId']) not in known_orders]
    if not unknown:
        return trades
    from agentrader.shared.records import digest

    candidates = runner.store.db.execute("""
        SELECT s.body,p.digest FROM managed_sessions s
        JOIN plan_versions p ON p.session_id=s.session_id
        JOIN risk_reservations r ON r.reservation_id=s.session_id
        WHERE s.active=0 AND p.state='CLOSED' AND p.owner=? AND r.state='RELEASED'
          AND r.account_ref=? AND json_extract(s.body,'$.symbol')=?
          AND json_extract(s.body,'$.started_ms')<=?
          AND json_extract(s.body,'$.closed_trade_proof.last_trade_ms')>=?
        """, (runner.service.owner, runner.account_ref, session['symbol'], session['started_ms'],
              min(t['time'] for t in unknown)))
    fingerprints = {str(t['id']): digest(t) for t in unknown}
    previous = set()
    for row in candidates:
        closed = json.loads(row['body'])
        if (closed['id']==session['id'] or closed.get('active') is not False
                or closed.get('status')!='CLOSED' or closed.get('account_ref')!=runner.account_ref
                or closed.get('plan_ref',{}).get('digest')!=row['digest']):
            continue
        proof = closed['closed_trade_proof']
        body = {k:v for k,v in proof.items() if k!='digest'}
        if (digest(body)!=proof.get('digest')
                or any(body.get(k)!=v for k,v in _trade_binding(closed).items())):
            raise IncompleteHistory('Kapalı oturum gerçekleşme kanıtı uyuşmuyor.')
        previous.update(ident for ident, fingerprint in fingerprints.items()
                        if body['trades'].get(ident)==fingerprint)
    return [t for t in trades if str(t['id']) not in previous]


def verify_order_trades(orders, trades, *, exchange=None):
    """Reconcile each broker order independently, including conditional children."""
    by_id = {}
    for order in orders:
        order_id = str(order['orderId'])
        if order_id in by_id:
            raise IncompleteHistory('Gerçekleşme kimliği birden fazla emirle eşleşiyor.')
        by_id[order_id] = order
    totals = dict.fromkeys(by_id, Decimal(0))
    for trade in trades:
        order_id = str(trade['orderId'])
        order = by_id.get(order_id)
        if order is None:
            raise UnboundTradeOrder({str(t['orderId']) for t in trades} - by_id.keys())
        if (trade['side'] != order['side']
                or trade.get('positionSide') != order['positionSide']):
            raise IncompleteHistory('Emir gerçekleşme tarafı uyuşmuyor.')
        totals[order_id] += Decimal(str(trade['qty']))
    try:
        expected = {key: Decimal(str(order['executedQty'])) for key, order in by_id.items()}
        for key, qty in expected.items():
            old = by_id[key]
            if (exchange is None or not qty.is_finite() or qty < 0 or totals[key] <= qty
                    or old.get('status') not in ('NEW', 'PARTIALLY_FILLED')
                    or not old.get('clientOrderId') or not old.get('symbol')
                    or totals[key] > Decimal(str(old.get('origQty', 0)))):
                continue
            fresh = exchange.get('/fapi/v1/order', {'symbol': old['symbol'], 'orderId': old['orderId']})
            identity = ('symbol', 'orderId', 'clientOrderId', 'side', 'positionSide', 'type')
            if (isinstance(fresh, dict) and all(fresh.get(k) == old[k] for k in identity)
                    and fresh.get('status') in ('PARTIALLY_FILLED', 'FILLED', 'CANCELED', 'EXPIRED')
                    and Decimal(str(fresh.get('origQty', 0))) == Decimal(str(old['origQty']))
                    and totals[key] <= Decimal(str(fresh['executedQty'])) <= Decimal(str(old['origQty']))):
                # Restart the complete observation. Callers still hold the older order snapshot.
                from agentrader.shared.errors import MarketDataDeferred
                raise MarketDataDeferred()
        if any(not qty.is_finite() or qty < 0 or totals[key] > qty for key, qty in expected.items()):
            raise IncompleteHistory('Emir gerçekleşme miktarı uyuşmuyor.')
        if any(totals[key] < qty for key, qty in expected.items()):
            raise PendingTradeHistory('Emir gerçekleşme miktarı REST geçmişinde eksik.')
    except (KeyError, InvalidOperation) as exc:
        raise IncompleteHistory('Emir gerçekleşme miktarı geçersiz.') from exc


_CHILD_REQUIRED_STATES = frozenset({'TRIGGERING', 'TRIGGERED', 'FINISHED'})
_NO_CHILD_ID = (None, '', '0', 0)


def native_child_identity_pending(algos):
    return any(algo.get('algoStatus') in _CHILD_REQUIRED_STATES
               and algo.get('actualOrderId') in _NO_CHILD_ID for algo in algos.values())


def conditional_child(runner, algo, *, terminal=False):
    """Resolve the normal-order identity under an already scoped algo intent."""
    from agentrader.bot.single_recovery import OrderEvidence, broker_id

    child_id = algo.get('actualOrderId')
    status = algo.get('algoStatus')
    if child_id in _NO_CHILD_ID:
        if terminal and status in _CHILD_REQUIRED_STATES:
            raise PendingTradeHistory('Koşullu alt emir gerçekleşme kanıtı henüz eksik.')
        return None
    if (type(algo.get('algoId')) is not int or algo['algoId'] <= 0
            or not str(child_id).isascii() or not str(child_id).isdigit() or int(child_id) <= 0
            or status not in _CHILD_REQUIRED_STATES | {'CANCELED', 'EXPIRED', 'REJECTED'}):
        raise IncompleteHistory('Koşullu alt emir kimliği/durumu geçersiz.')
    saved = runner.store.intent(algo['clientAlgoId'])
    previous = (json.loads(saved['response']) or {}) if saved and saved['response'] else {}
    if isinstance(algo, OrderEvidence):
        for key in ('algoId', 'actualOrderId'):
            if key in previous:
                previous[key] = broker_id(previous, key)
    if (previous.get('algoId', algo['algoId']) != algo['algoId']
            or previous.get('actualOrderId') not in (None, '', 0, '0', child_id, str(child_id), int(child_id))):
        raise IncompleteHistory('Koşullu alt emir kimliği kayıtlı borsa kanıtıyla uyuşmuyor.')
    from agentrader.shared.exchange import ExchangeError

    try:
        order = runner.x.get('/fapi/v1/order', {'symbol': algo['symbol'], 'orderId': int(child_id)})
    except ExchangeError as exc:
        if exc.code != -2013:
            raise
        raise PendingTradeHistory('Koşullu alt emir gerçekleşme kanıtı henüz eksik.') from None
    if isinstance(algo, OrderEvidence) and isinstance(order, dict):
        order = OrderEvidence(order, algo=False)
    if (not isinstance(order, dict) or type(order.get('orderId')) is not int or order['orderId'] != int(child_id)
            or any(order.get(key) != algo[key] for key in ('symbol', 'side', 'positionSide'))
            or order.get('status') not in TERMINAL_ORDER_STATES | {'NEW', 'PARTIALLY_FILLED', 'PENDING_CANCEL'}):
        raise IncompleteHistory('Koşullu alt emir kimliği/tarafı uyuşmuyor.')
    try:
        original, filled = (Decimal(str(order[key])) for key in ('origQty', 'executedQty'))
        valid = (original.is_finite() and filled.is_finite() and original > 0 and 0 <= filled <= original
                 and (order['status'] != 'FILLED' or 0 < filled == original)
                 and (order['status'] != 'PARTIALLY_FILLED' or 0 < filled < original)
                 and (order['status'] not in ('NEW', 'REJECTED') or filled == 0))
    except (KeyError, InvalidOperation):
        valid = False
    if not valid:
        raise IncompleteHistory('Koşullu alt emir gerçekleşme miktarı geçersiz.')
    if (str(algo.get('closePosition',False)).lower() == 'true'
            and status == 'FINISHED' and (echo := Decimal(str(algo.get('quantity', 0)))) > 0
            and (order['status'] != 'FILLED' or not echo == original == filled
                 or Decimal(str(algo.get('actualQty', 'NaN'))) != filled)):
        raise IncompleteHistory('Close-all parent miktarı tamamlanan alt emirle uyuşmuyor.')
    if (terminal or status == 'FINISHED') and order['status'] not in TERMINAL_ORDER_STATES:
        raise IncompleteHistory('Koşullu alt emir terminal değil; kapanış kanıtı oluşturulamaz.')
    return order


def account_trades(exchange, symbol, start_ms, end_ms=None, *, page_size=1000, max_requests=100,from_id=None):
    """Freeze the time boundary, then continue by trade ID (never timestamp+1)."""
    end_ms = (int(time.time()*1000) + getattr(exchange, 'offset_ms', 0)
              if end_ms is None else end_ms)
    if (type(start_ms) is not int or type(end_ms) is not int or
            not 0 <= start_ms <= end_ms or end_ms-start_ms > 7*86400000 or
            type(page_size) is not int or not 1 <= page_size <= 1000 or
            type(max_requests) is not int or max_requests < 1):
        raise ValueError('Geçersiz gerçekleşme geçmişi aralığı veya bütçesi.')
    params = dict(symbol=symbol, startTime=start_ms, endTime=end_ms, limit=page_size)
    if from_id is not None:
        if type(from_id) is not int or from_id<0:raise ValueError('Invalid trade cursor')
        params=dict(symbol=symbol,fromId=from_id,limit=page_size)
    seen = {}
    cursor = from_id
    previous_time = start_ms
    for _ in range(max_requests):
        rows = exchange.get('/fapi/v1/userTrades', params)
        if not isinstance(rows, list) or len(rows) > page_size:
            raise IncompleteHistory('Geçersiz gerçekleşme geçmişi yanıtı.')
        ids = []
        passed_end = False
        for row in rows:
            if (not isinstance(row, dict) or row.get('symbol') != symbol or
                    type(row.get('id')) is not int or row['id'] < 0 or
                    type(row.get('orderId')) is not int or row['orderId'] < 0 or
                    type(row.get('time')) is not int or
                    row.get('side') not in ('BUY', 'SELL')):
                raise IncompleteHistory('Geçersiz gerçekleşme kaydı.')
            if row['time'] < start_ms:
                raise TradeHistoryCoverage('Geçersiz gerçekleşme kaydı.', 'TRADE_BEFORE_WINDOW', start_ms, end_ms)
            try:
                qty = Decimal(str(row['qty']))
                if not qty.is_finite() or qty <= 0:
                    raise ValueError()
            except (KeyError, InvalidOperation, ValueError):
                raise IncompleteHistory('Geçersiz gerçekleşme miktarı.') from None
            ident = row['id']
            if (cursor is not None and ident < cursor) or (ids and ident <= ids[-1]):
                raise IncompleteHistory('Gerçekleşme geçmişi ilerlemiyor.')
            if row['time'] < previous_time:
                raise IncompleteHistory('Gerçekleşme zaman sırası uyuşmuyor.')
            previous_time = row['time']
            ids.append(ident)
            if row['time'] > end_ms:
                if cursor is None:
                    raise IncompleteHistory('Gerçekleşme istenen aralık dışında.')
                passed_end = True
                continue
            if passed_end:
                raise IncompleteHistory('Gerçekleşme zaman sırası uyuşmuyor.')
            if ident in seen:
                raise IncompleteHistory('Tekrarlanan gerçekleşme kimliği.')
            seen[ident] = row
        if passed_end or len(rows) < page_size:
            return list(seen.values())
        cursor = ids[-1]+1
        params = dict(symbol=symbol, fromId=cursor, limit=page_size)
    raise IncompleteHistory('Gerçekleşme geçmişi istek bütçesini aştı.')


def session_trades(runner,session,*,known_orders=None,recheck=False):
    """Return scoped fills and a raw checkpoint candidate for the ownership check."""
    from agentrader.shared.records import digest
    end=int(time.time()*1000)+getattr(runner.x,'offset_ms',0)
    start=session['started_ms'];window=6*86400000
    if not getattr(runner.x,'supports_trade_cursor',False):
        if end-start>window:
            raise TradeHistoryCoverage('Oturum geçmişi doğrulanmış devralma sınırını aştı.',
                                       'SESSION_EXCEEDS_WINDOW', end-window, end).bind(session['id'], {})
        try:
            rows=account_trades(runner.x,session['symbol'],start,end)
        except TradeHistoryCoverage as error:
            error.bind(session['id'], {})
            raise
        return (rows if known_orders is None else _exclude_closed_trades(runner,session,rows,known_orders)), None
    db=runner.store.db
    db.execute('CREATE TABLE IF NOT EXISTS session_trade_checkpoints (session_id TEXT PRIMARY KEY,body TEXT NOT NULL,digest TEXT NOT NULL)')
    row=db.execute('SELECT body,digest FROM session_trade_checkpoints WHERE session_id=?',(session['id'],)).fetchone()
    binding=dict(session_id=session['id'],account_ref=runner.account_ref,symbol=session['symbol'],
                 plan_digest=session['plan_ref']['digest'],started_ms=start)
    previous=None
    checkpoint_context = {}
    if row:
        previous=json.loads(row['body'])
        if digest(previous)!=row['digest'] or any(previous.get(k)!=v for k,v in binding.items()):
            raise IncompleteHistory('Oturum fill checkpoint kimliği/bütünlüğü uyuşmuyor.')
        covered = previous['covered_through_ms']
        checkpoint_context = dict(checkpoint_covered_through_ms=covered, checkpoint_digest=row['digest'])
        if not 0<=end-covered<=window:
            error = TradeHistoryCoverage('Oturum fill checkpoint boşluğu güvenli pencereyi aştı.',
                                         'CHECKPOINT_IN_FUTURE' if covered>end else 'CHECKPOINT_COVERAGE_GAP',
                                         max(start,end-window), end)
            raise error.bind(session['id'], checkpoint_context)
        # Older checkpoints were published before verification. Rebuild once
        # while the complete session still fits the bounded history window.
        if previous.get('version') != 2 and 0 <= end-start <= window:
            previous = None
    elif not 0<=end-start<=window:
        raise TradeHistoryCoverage('Eski oturum için doğrulanmış fill checkpoint gerekli.',
                                   'CHECKPOINT_REQUIRED' if end>=start else 'SESSION_IN_FUTURE',
                                   max(start,end-window), end).bind(session['id'], {})
    retained=previous['trades'] if previous else []
    last_id=max((t['id'] for t in retained),default=None)
    # Empty, continuously checked sessions can move the empty boundary forward;
    # nonempty sessions continue by ID, never timestamp+1.
    low=max(start,end-window) if previous else start
    if recheck and last_id is None:
        raise PendingTradeHistory('Gerçekleşme geçmişi henüz eksik.')
    try:
        rows=account_trades(runner.x,session['symbol'],low,end,
                            from_id=None if recheck or last_id is None else last_id+1,
                            max_requests=8 if recheck else 100)
    except TradeHistoryCoverage as error:
        error.bind(session['id'], checkpoint_context)
        raise
    combined=retained+rows
    if recheck:
        by_id = {t['id']: t for t in retained}
        for trade in rows:
            if by_id.setdefault(trade['id'], trade) != trade:
                raise IncompleteHistory('Tekrarlanan gerçekleşme içeriği uyuşmuyor.')
        combined = sorted(by_id.values(), key=lambda trade: trade['id'])
        if any(left['time'] > right['time'] for left, right in zip(combined, combined[1:])):
            raise IncompleteHistory('Gerçekleşme zaman sırası uyuşmuyor.')
    elif len({t['id'] for t in combined})!=len(combined):
        raise IncompleteHistory('Tekrarlanan checkpoint fill kimliği.')
    body=binding|dict(version=2,covered_through_ms=end,trades=combined)
    scoped = combined if known_orders is None else _exclude_closed_trades(runner,session,combined,known_orders)
    return scoped, (body, row['digest'] if row else None)


def checked_session_trades(runner, session, orders):
    """Stage history reconciled to broker orders, without advancing the cursor."""
    known_orders = {str(order['orderId']) for order in orders}
    trades, checkpoint = session_trades(runner, session, known_orders=known_orders)
    try:
        verify_order_trades(orders, trades, exchange=runner.x)
    except PendingTradeHistory:
        if not checkpoint or checkpoint[1] is None:
            raise
        # A previously sampled order can lag another order. Once its higher
        # executedQty is visible, make one bounded overlapping read.
        trades, checkpoint = session_trades(runner, session, known_orders=known_orders, recheck=True)
        verify_order_trades(orders, trades, exchange=runner.x)
    return trades, checkpoint


def checked_trades_after_protections(runner, session, orders, protections, *, closing=False):
    """Discard the snapshot if newly triggered owned children explain every unbound ID."""
    from agentrader.shared.errors import MarketDataDeferred

    try:
        return checked_session_trades(runner, session, orders)
    except UnboundTradeOrder as exc:
        missing = set(exc.order_ids)
        for cid, previous in protections.items():
            if previous.get('algoStatus') != 'NEW' or not previous.get('algoId'):
                continue
            fresh = runner.x.get('/fapi/v1/algoOrder', {'clientAlgoId': cid})
            if (fresh.get('clientAlgoId') == cid and str(fresh.get('algoId')) == str(previous['algoId'])
                    and fresh.get('symbol') == session['symbol']
                    and fresh.get('algoStatus') in ('TRIGGERING', 'TRIGGERED', 'FINISHED')
                    and str(fresh.get('actualOrderId')) in missing):
                child = conditional_child(runner, fresh, terminal=closing)
                if child is not None:
                    missing.discard(str(child['orderId']))
        if missing:
            raise
        raise MarketDataDeferred() from exc


def save_trade_checkpoints(db, checkpoints):
    """Publish raw history only after its scoped ownership checks succeed."""
    from agentrader.shared.records import canonical, digest

    checkpoints = [candidate for candidate in checkpoints if candidate is not None]
    if not checkpoints:
        return
    # Keep a batch atomic even if the caller catches a rejected candidate.
    db.execute('SAVEPOINT verified_trade_checkpoints')
    try:
        for body, previous_digest in checkpoints:
            current_digest = digest(body)
            if previous_digest is None:
                written = db.execute('INSERT OR IGNORE INTO session_trade_checkpoints VALUES(?,?,?)',
                                     (body['session_id'],canonical(body),current_digest))
            else:
                written = db.execute('UPDATE session_trade_checkpoints SET body=?,digest=? WHERE session_id=? AND digest=?',
                                     (canonical(body),current_digest,body['session_id'],previous_digest))
            if written.rowcount != 1:
                raise IncompleteHistory('Gerçekleşme checkpoint başka bir doğrulamayla değişti.')
        db.execute('RELEASE verified_trade_checkpoints')
    except BaseException:
        db.execute('ROLLBACK TO verified_trade_checkpoints')
        db.execute('RELEASE verified_trade_checkpoints')
        raise


def trading_income_usdt(exchange, start_ms, end_ms=None):
    """Realized trading income only. Each caller owns its clock and open PnL policy."""
    from agentrader.bot.risk import number
    total = Decimal(0)
    for row in income_history(exchange, start_ms, end_ms):
        if row['incomeType'] in ('REALIZED_PNL','COMMISSION','FUNDING_FEE'):
            if row['asset'] != 'USDT':
                raise ValueError('Günlük sonuçların varlık dönüşümü gerekli.')
            total += number(row['income'])
    return total


def income_history(exchange, start_ms, end_ms=None, *, page_size=1000, max_requests=127):
    """Split saturated inclusive windows, including their millisecond boundaries.

    A full single-millisecond window cannot prove completeness without a cursor.
    Fail closed in that case, and on exhausted request budgets.
    """
    end_ms = (int(time.time()*1000) + getattr(exchange, 'offset_ms', 0)
              if end_ms is None else end_ms)
    if (type(start_ms) is not int or type(end_ms) is not int or
            not 0 <= start_ms <= end_ms or type(page_size) is not int or
            not 1 <= page_size <= 1000 or type(max_requests) is not int or max_requests < 1):
        raise ValueError('Geçersiz geçmiş aralığı veya istek bütçesi.')
    pending = [(start_ms, end_ms)]
    result = []
    calls = 0
    while pending:
        if calls >= max_requests:
            raise IncompleteHistory('Gelir geçmişi istek bütçesini aştı; eksik veri kullanılamaz.')
        low, high = pending.pop()
        rows = exchange.get('/fapi/v1/income',
                            {'startTime': low, 'endTime': high, 'limit': page_size})
        calls += 1
        if not isinstance(rows, list) or len(rows) > page_size:
            raise IncompleteHistory('Geçersiz gelir geçmişi yanıtı.')
        for row in rows:
            if not isinstance(row, dict):
                raise IncompleteHistory('Geçersiz gelir kaydı.')
            if (type(row.get('time')) is not int or not low <= row['time'] <= high or
                    type(row.get('tranId')) is not int or row['tranId'] < 0 or
                    not isinstance(row.get('incomeType'), str) or not row['incomeType'] or
                    not isinstance(row.get('asset'), str) or not row['asset']):
                raise IncompleteHistory('Gelir kaydı istenen zaman aralığı dışında.')
            try:
                if not Decimal(str(row['income'])).is_finite():
                    raise ValueError()
            except (KeyError, InvalidOperation, ValueError):
                raise IncompleteHistory('Geçersiz gelir tutarı.') from None
        if len(rows) == page_size:
            if low == high:
                raise IncompleteHistory('Tek milisaniyedeki gelir kayıtları eksiksiz doğrulanamadı.')
            middle = (low + high)//2
            pending.extend(((middle+1, high), (low, middle)))
        else:
            result.extend(rows)
    # Transaction identifiers are scoped by income type, not globally unique.
    seen = {}
    unique = []
    for row in result:
        key = (row.get('incomeType'), str(row['tranId']))
        if key in seen:
            if seen[key] != row:
                raise IncompleteHistory('Çelişkili gelir işlem kimliği.')
            continue
        seen[key] = row
        unique.append(row)
    return unique
