import pytest

from agentrader.bot.single_recovery import (
    refresh_normal_views, refresh_protection_views, verify_normal_views, verify_protection_views,
)


NORMAL = dict(clientOrderId='child', orderId=8, symbol='BTCUSDT', type='LIMIT', side='SELL',
              positionSide='BOTH', status='PARTIALLY_FILLED', origQty='4', executedQty='1',
              timeInForce='GTD', goodTillDate=99000, price='10', reduceOnly=True)
ALGO = dict(clientAlgoId='stop', algoId=2, symbol='BTCUSDT', orderType='STOP_MARKET',
            algoType='CONDITIONAL', algoStatus='NEW', side='SELL', positionSide='BOTH',
            quantity='4', triggerPrice='10', reduceOnly=True, workingType='MARK_PRICE')


def verify(row, listed):
    if 'clientAlgoId' in row:
        verify_protection_views({'stop': row}, [listed])
    else:
        verify_normal_views({'child': row}, [listed])


@pytest.mark.parametrize('base,key,before,after', [
    (ALGO, 'clientAlgoId', 'stop', 'other'), (ALGO, 'algoId', 2, 3),
    (NORMAL, 'clientOrderId', 'child', 'other'), (NORMAL, 'orderId', 8, 9),
    (ALGO, 'algoStatus', 'NEW', 'EXPIRED'), (NORMAL, 'status', 'PARTIALLY_FILLED', 'FILLED'),
    (ALGO, 'orderType', 'STOP_MARKET', 'TAKE_PROFIT_MARKET'), (NORMAL, 'type', 'LIMIT', 'MARKET'),
    (NORMAL, 'origType', 'LIMIT', 'MARKET'), (ALGO, 'algoType', 'CONDITIONAL', 'OTHER'),
    (NORMAL, 'symbol', 'BTCUSDT', 'ETHUSDT'), (ALGO, 'side', 'SELL', 'BUY'),
    (NORMAL, 'positionSide', 'BOTH', 'LONG'), (ALGO, 'quantity', '0.0004', '0.0001'),
    (ALGO, 'triggerPrice', '80000', '70000'), (ALGO, 'closePosition', False, True),
    (NORMAL, 'reduceOnly', True, False), (NORMAL, 'origQty', '4', '3'),
    (NORMAL, 'executedQty', '1', '2'), (NORMAL, 'remainingQty', '3', '2'),
    (NORMAL, 'price', '10', '11'), (ALGO, 'workingType', 'MARK_PRICE', 'CONTRACT_PRICE'),
    (ALGO, 'actualOrderId', 0, 9), (ALGO, 'priceProtect', True, False),
    (NORMAL, 'timeInForce', 'GTD', 'GTC'), (NORMAL, 'goodTillDate', 99000, 99999),
    (NORMAL, 'priceMatch', 'NONE', 'QUEUE'), (NORMAL, 'selfTradePreventionMode', 'NONE', 'EXPIRE_BOTH'),
    (ALGO, 'triggerTime', 0, 100), (ALGO, 'actualQty', '0', '1'), (ALGO, 'actualPrice', '0', '12'),
    *((NORMAL, key, '1', '2') for key in ('cumQty', 'cumQuote', 'cumBase', 'baseQty', 'quoteQty',
                                          'avgPrice', 'icebergQty', 'stopPrice')),
    (ALGO, 'activatePrice', '1', '2'), (ALGO, 'callbackRate', '1', '2'),
])
def test_one_financial_field_changes(base, key, before, after):
    detail = base | {key: before}
    verify(detail, detail.copy())
    with pytest.raises(ValueError):
        verify(detail, detail | {key: after})


@pytest.mark.parametrize('base,key', [(base, key) for base in (NORMAL, ALGO) for key in base
                                      if key not in ('clientAlgoId', 'clientOrderId', 'reduceOnly')]
                         + [(ALGO, 'reduceOnly')])
def test_required_field_missing_in_both(base, key):
    row = base.copy()
    del row[key]
    with pytest.raises(ValueError):
        verify(row, row.copy())


def test_equivalent_evidence_and_one_sided_absence():
    detail = ALGO | dict(actualOrderId='', priceProtect=True)
    listed = detail | dict(type='STOP_MARKET', quantity='4.000', algoId='2', actualOrderId='0',
                           priceProtect='TRUE', reduceOnly='true', updateTime=99)
    del listed['orderType']
    verify(detail, listed)
    del listed['priceProtect']
    with pytest.raises(ValueError):
        verify(detail, listed)
    verify(NORMAL, NORMAL | dict(remainingQty='3.0', qty='4.00'))


def test_untriggered_child_has_no_fill_value():
    detail = ALGO | dict(actualOrderId='', actualPrice='')
    verify(detail, detail | dict(actualOrderId=0, actualPrice=None))
    verify(detail, detail | dict(actualPrice='0'))
    with pytest.raises(ValueError):
        verify(detail, detail | dict(actualPrice='0.01'))


def test_normal_no_fill_summaries_and_inactive_options_do_not_change_order():
    detail = NORMAL | dict(status='NEW', executedQty='0', avgPrice='0.00', cumQuote='0')
    listed = NORMAL | dict(status='NEW', executedQty='0.00', closePosition=False,
                           priceProtect=False, priceMatch='NONE')
    verify(detail, listed)
    with pytest.raises(ValueError):
        verify(detail, listed | dict(executedQty='1'))
    with pytest.raises(ValueError):
        verify(NORMAL | dict(avgPrice='10'), NORMAL)


def test_conditionals_agree_across_endpoint_field_sets():
    detail = ALGO | dict(closePosition=True, quantity='0', actualPrice='0.0000', actualOrderId='')
    listed = ALGO | dict(closePosition='true', actualQty='0', triggerTime=0,
                         slTriggerPrice='0', tpTriggerPrice='0')
    del listed['quantity'], listed['reduceOnly']
    verify(detail, listed)
    for fields in (dict(actualQty='1'), dict(actualOrderId=9), dict(triggerTime=17),
                   dict(tpTriggerPrice='12'), dict(priceProtect=True), dict(quantity='4')):
        with pytest.raises(ValueError):
            verify(detail, listed | fields)


def test_final_refresh_uses_same_evidence_comparison():
    normal = NORMAL | dict(status='NEW', executedQty='0', avgPrice='0.0')
    stop = ALGO | dict(actualPrice='0.0')

    class Exchange:
        def get(self, path, params=None):
            return {
                '/fapi/v1/order': NORMAL | dict(status='NEW', executedQty='0', cumQuote='0'),
                '/fapi/v1/openOrders': [NORMAL | dict(status='NEW', executedQty='0')],
                '/fapi/v1/algoOrder': ALGO | dict(actualQty='0'),
                '/fapi/v1/openAlgoOrders': [ALGO | dict(actualOrderId='')],
            }[path]

    refresh_normal_views(Exchange(), {'child': normal})
    refresh_protection_views(Exchange(), {'stop': stop})


def test_final_refresh_keeps_triggered_child_and_reported_fill():
    prior = ALGO | dict(algoStatus='FINISHED', actualOrderId=9, actualQty='1', actualPrice='10')

    class Exchange:
        def get(self, path, params=None):
            assert path == '/fapi/v1/algoOrder'
            return {key: value for key, value in prior.items() if key != 'actualQty'}

    with pytest.raises(ValueError, match='kanıtı gönderim öncesinde değişti'):
        refresh_protection_views(Exchange(), {'stop': prior})


def test_terminal_order_relisted_with_other_client_id():
    terminal = NORMAL | dict(status='EXPIRED')
    with pytest.raises(ValueError):
        verify(terminal, NORMAL | dict(clientOrderId='other', orderId='08'))


@pytest.mark.parametrize('key,value', [
    ('triggerPrice', '80_000'), ('triggerPrice', ' 80000'), ('triggerPrice', '８００００'),
    ('triggerPrice', 'NaN'), ('triggerPrice', 'Infinity'), ('triggerPrice', False),
    ('triggerPrice', '-1'), ('triggerPrice', '0'), ('quantity', '0'), ('quantity', None),
    ('algoId', '1.0'), ('algoId', True), ('algoId', 0), ('reduceOnly', 1),
])
def test_invalid_evidence_even_when_views_agree(key, value):
    row = ALGO | {key: value}
    with pytest.raises(ValueError):
        verify(row, row.copy())
