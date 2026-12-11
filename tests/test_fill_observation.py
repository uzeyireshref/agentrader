from unittest.mock import Mock

import pytest

from agentrader.bot.history import IncompleteHistory, verify_order_trades
from agentrader.shared.errors import MarketDataDeferred


@pytest.mark.parametrize(('change', 'expected'), [
    ({'executedQty': '3'}, MarketDataDeferred),
    ({'executedQty': '5'}, IncompleteHistory),
    ({'executedQty': '1'}, IncompleteHistory),
    ({'clientOrderId': 'unrelated'}, IncompleteHistory),
])
def test_fills_advance_between_three_observations(change, expected):
    order = dict(symbol='BTCUSDT', orderId=1, clientOrderId='entry', side='BUY',
                 positionSide='LONG', type='LIMIT', status='PARTIALLY_FILLED',
                 executedQty='1', origQty='4')
    trade = dict(orderId=1, side='BUY', positionSide='LONG', qty='2')
    exchange = Mock()
    exchange.get.return_value = order | {'executedQty': '2'} | change
    with pytest.raises(expected):
        verify_order_trades([order], [trade], exchange=exchange)
    exchange.get.assert_called_once_with('/fapi/v1/order', {'symbol': 'BTCUSDT', 'orderId': 1})
