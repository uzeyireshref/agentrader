"""Read-only, explicit external close proof for an active restored session."""
from .history import TERMINAL_ORDER_STATES
from .risk import number


def read_operator_orders(runner, session, ids):
    from agentrader.shared.exchange import ExchangeError

    direction = session['plan'].get('direction')
    mode = session['plan']['position_mode']
    orders = []
    for order_id in ids:
        try:
            order = runner.x.get('/fapi/v1/order', {'symbol': session['symbol'], 'orderId': order_id})
        except ExchangeError as exc:
            raise ValueError('RESTORE_OPERATOR_ORDER_UNVERIFIED') from exc
        side = order.get('positionSide')
        closing_direction = direction if mode == 'one-way' else side
        if (order.get('symbol') != session['symbol'] or type(order.get('orderId')) is not int or order['orderId'] != order_id or
                order.get('type') != 'MARKET' or order.get('status') not in TERMINAL_ORDER_STATES or
                not (0 < number(order['executedQty']) <= number(order['origQty'])) or
                (order['status'] == 'FILLED' and number(order['executedQty']) != number(order['origQty'])) or
                order.get('side') != {'LONG':'SELL','SHORT':'BUY'}.get(closing_direction) or
                (mode == 'one-way' and (side != 'BOTH' or str(order.get('reduceOnly')).lower() != 'true')) or
                (mode == 'hedge' and side not in ('LONG','SHORT')) or
                type(order.get('updateTime')) is not int or order['updateTime'] < session['started_ms']):
            raise ValueError('RESTORE_OPERATOR_ORDER_SCOPE_MISMATCH')
        orders.append(order)
    return orders


def verify_operator_fills(trades, ids):
    """Explicit fills can only consume inventory already evidenced by owned fills."""
    positions = {}
    used = set()
    for trade in sorted(trades, key=lambda row: (row['time'], row['id'])):
        side = trade['positionSide']
        old = positions.get(side, number(0))
        delta = number(trade['qty']) * (1 if trade['side'] == 'BUY' else -1)
        current = old + delta
        if trade['orderId'] in ids:
            if old * delta >= 0 or old * current < 0:
                raise ValueError('RESTORE_OPERATOR_FILL_NOT_REDUCING')
            used.add(trade['orderId'])
        positions[side] = current
    if used != set(ids) or any(positions.values()):
        raise ValueError('RESTORE_OPERATOR_CLOSE_NOT_PROVEN')
