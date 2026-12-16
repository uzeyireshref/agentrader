import pytest
from stop_rejection import case

from agentrader.bot.single_recovery import (
    refresh_normal_views, refresh_protection_views, verify_normal_views, verify_protection_views,
)


NORMAL = dict(clientOrderId='child', orderId=8, symbol='BTCUSDT', type='LIMIT', side='SELL',
              positionSide='BOTH', status='PARTIALLY_FILLED', origQty='4', executedQty='1',
              timeInForce='GTD', goodTillDate=99000, price='10', reduceOnly=True)
ALGO = dict(clientAlgoId='stop', algoId=2, symbol='BTCUSDT', orderType='STOP_MARKET',
            algoType='CONDITIONAL', algoStatus='NEW', side='SELL', positionSide='BOTH',
            quantity='4', triggerPrice='10', reduceOnly=True, workingType='MARK_PRICE')


def test_expired_untriggered_sibling_with_null_quantity():
    from agentrader.bot.single_recovery import bind_protection

    params = dict(ALGO, type='STOP_MARKET')
    raw = dict(ALGO, algoStatus='EXPIRED', actualOrderId='', actualQty=None,
               actualPrice='0.000000', triggerTime=0)
    bound = bind_protection(raw, params, ALGO)
    assert bound['actualQty'] is None
    verify_protection_views({'stop': bound}, [])
    with pytest.raises(ValueError):
        verify_protection_views({'stop': bound}, [raw])
    for change in (dict(actualOrderId='9'), dict(triggerTime=1), dict(actualPrice='1'),
                   dict(algoStatus='FINISHED')):
        with pytest.raises(ValueError):
            bind_protection(raw | change, params, ALGO)


def test_finished_close_all_binds_echo_to_filled_child():
    from types import SimpleNamespace
    from agentrader.bot.history import conditional_child, IncompleteHistory
    from agentrader.bot.single_recovery import bind_protection

    params = dict(ALGO, closePosition=True, type='STOP_MARKET')
    del params['quantity'], params['reduceOnly']
    raw = dict(params, quantity='0.0021', algoStatus='FINISHED', actualOrderId='9',
               triggerTime=99, actualQty='0.0021', actualPrice='100')
    parent = bind_protection(raw, params, {})
    child = dict(orderId=9, clientOrderId='c', symbol='BTCUSDT', status='FILLED', type='MARKET',
                 side='SELL', positionSide='BOTH', executedQty='0.0021', origQty='0.0021')
    runner = SimpleNamespace(store=SimpleNamespace(intent=lambda cid: None),
                             x=SimpleNamespace(get=lambda path, query: child))
    assert conditional_child(runner, parent, terminal=True)['orderId'] == 9
    for change in (dict(actualOrderId=''), dict(actualQty='0.002'), dict(triggerTime=0),
                   dict(algoStatus='NEW')):
        with pytest.raises(ValueError):
            bind_protection(raw | change, params, {})
    child.update(executedQty='0.002',origQty='0.002')
    with pytest.raises(IncompleteHistory):
        conditional_child(runner, parent, terminal=True)


@pytest.mark.parametrize('kind,partial,fault', [
    ('TAKE_PROFIT_MARKET', False, fault) for fault in ('client', 'both', 'other', 'wrong')
] + [('STOP_MARKET', partial, 'client') for partial in (False, True)])
def test_acknowledged_protection_detail_visibility(case, monkeypatch, kind, partial, fault):
    from agentrader.shared.errors import ExchangeError

    if partial:
        case.limit_plan(partial=True)
    else:
        case.authorize()
    original = case.x.get
    misses_seen, lookups = [], []

    def get(path, params=None):
        detail = original(path, params)
        if path == '/fapi/v1/algoOrder' and detail['orderType'] == kind:
            lookups.append(params)
            if 'clientAlgoId' in params or fault == 'both':
                misses_seen.append(detail['clientAlgoId'])
                raise ExchangeError('synthetic read', -2014 if fault == 'other' else -2013, 400, delivery_status='READ_FAILED')
            if fault == 'wrong':
                return detail | {'clientAlgoId': 'different-order'}
        return detail

    monkeypatch.setattr(case.x, 'get', get)
    if fault == 'client':
        sid = case.open()['session_id']
        assert case.store.active_session(sid)['status'] == 'PROTECTED'
        assert case.store.halt_reason() is None
    else:
        with pytest.raises(ValueError if fault == 'wrong' else ExchangeError):
            case.open()
        assert case.store.halt_reason()
        sid = case.store.sessions()[0]['id']
    posts = [params for method, path, params in case.x.calls if method == 'POST' and path.endswith('/algoOrder')]
    assert [p['type'] for p in posts] == ['STOP_MARKET', 'TAKE_PROFIT_MARKET']
    cid, = (p['clientAlgoId'] for p in posts if p['type'] == kind)
    checks = 2 if kind == 'STOP_MARKET' else 1
    assert misses_seen == [cid] * (2 if fault == 'both' else checks)
    reads = [{'clientAlgoId': cid}] + ([] if fault == 'other' else [{'algoId': case.x.algos[cid]['algoId']}])
    assert lookups == reads * checks
    assert case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('listing,kind', [
    ('absent', 'STOP_MARKET'), ('foreign_id', 'STOP_MARKET'),
    ('matching', 'STOP_MARKET'), ('matching', 'TAKE_PROFIT_MARKET'),
])
def test_active_protection_on_monitor(case, monkeypatch, listing, kind):
    from agentrader.shared.errors import ExchangeError

    case.authorize()
    sid = case.open()['session_id']
    before = list(case.x.calls)
    leg, = (a for a in case.x.algos.values() if a['orderType'] == kind)
    original = case.x.get
    lookups, listings = [], []

    def get(path, params=None):
        result = original(path, params)
        if path.endswith('/algoOrder') and result['algoId'] == leg['algoId']:
            lookups.append(params)
            if listing != 'matching' or 'clientAlgoId' in params:
                raise ExchangeError('synthetic read', -2013, 400, delivery_status='READ_FAILED')
        if path.endswith('/openAlgoOrders'):
            listings.append(result)
            if listing != 'matching':
                others = [a for a in result if a['algoId'] != leg['algoId']]
                return others if listing == 'absent' else others + [dict(leg, algoId=9999)]
        return result

    monkeypatch.setattr(case.x, 'get', get)
    state = case.runner.manage(sid, True)['state']
    if listing == 'matching':
        assert state == 'MANAGING' and case.store.active_session(sid)['status'] == 'PROTECTED'
        assert not case.store.halt_reason()
    else:
        assert state == 'CRITICAL_UNPROTECTED' and case.store.halt_reason()
    assert listings and lookups == [{'clientAlgoId': leg['clientAlgoId']}, {'algoId': leg['algoId']}]
    assert case.runner.book.state(sid) == 'COMMITTED'
    assert case.x.calls == before and case.x.amount > 0


def assert_single_native_fill(case, before):
    assert case.x.calls[:len(before)] == before
    (method, path, order), = case.x.calls[len(before):]
    assert (method, path, order['newClientOrderId']) == ('POST', '/fapi/v1/order', 'native-child')
    assert order['reduceOnly'] == 'true' and case.x.amount == 0


@pytest.mark.parametrize('visible_in_history', [False, True])
def test_target_fills_between_owned_trades_and_position(case, monkeypatch, visible_in_history):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    case.runner.manage(sid, False)
    target = case.x.algos[session['protections'][1]['params']['clientAlgoId']]
    stop = case.x.algos[session['protections'][0]['params']['clientAlgoId']]
    original = case.x.get
    before_fill = list(case.x.calls)
    triggered = False
    def get(path, params=None):
        nonlocal triggered
        if path == '/fapi/v1/userTrades' and not triggered:
            before = original(path,params)
            qty = str(case.x.amount)
            child = case.x.request('POST','/fapi/v1/order',dict(symbol='BTCUSDT',type='MARKET',side='SELL',
                quantity=qty,positionSide=target['positionSide'],reduceOnly='true',newClientOrderId='native-child'))
            target.update(algoStatus='FINISHED',actualOrderId=child['orderId'],updateTime=200)
            stop.update(algoStatus='EXPIRED',actualOrderId='',updateTime=201)
            triggered = True
            return original(path, params) if visible_in_history else before
        return original(path,params)
    monkeypatch.setattr(case.x,'get',get)
    result=case.runner.manage(sid,False)
    assert triggered and result['state']=='MARKET_DATA_DEFERRED'
    assert case.x.amount == 0
    assert case.store.halt_reason() is None and case.runner.book.state(sid)=='COMMITTED'
    assert case.runner.manage(sid,False)['state']=='CLOSED'
    assert case.runner.book.state(sid)=='RELEASED'
    assert_single_native_fill(case, before_fill)


@pytest.mark.parametrize('fault', ['none', 'missing_fill', 'wrong_history'])
def test_historical_terminal_conflict_requires_independent_proof(case, monkeypatch, fault):
    from agentrader.bot.single_recovery import ProtectionEvidenceError

    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    proposal = session['protections'][1]
    cid = proposal['params']['clientAlgoId']
    case.runner.manage(sid, False)
    parent = case.x.algos[cid]
    stamp = session['started_ms'] + 3000
    qty = str(case.x.amount)
    child = case.x.request('POST','/fapi/v1/order',dict(symbol='BTCUSDT', type='MARKET', side='SELL',
        quantity=qty, positionSide=parent['positionSide'], reduceOnly='true', newClientOrderId='target-child'))
    case.x.orders['target-child']['updateTime'] = stamp
    parent.update(algoStatus='FINISHED', actualOrderId=child['orderId'], quantity=qty,
                  actualQty=qty, actualPrice=child['avgPrice'], triggerTime=stamp-1, updateTime=stamp)
    journal = case.runner._protection_journal(session)
    from agentrader.bot import single_evidence
    original = single_evidence.bind_protection
    def legacy_binder(raw, params, previous, *, source='DETAIL'):
        if raw.get('algoStatus')=='FINISHED' and raw.get('quantity')==qty:
            raise ProtectionEvidenceError(params, source, 'Close-all miktarı sıfır olmalı.',(source,raw))
        return original(raw, params, previous, source=source)
    with monkeypatch.context() as legacy:
        legacy.setattr(single_evidence,'bind_protection',legacy_binder)
        with pytest.raises(ProtectionEvidenceError):
            journal.observe(proposal, parent, [])
    assert journal.order(cid)['unresolved']
    read = case.x.get
    def query(path, params=None):
        if path == '/fapi/v1/allAlgoOrders':
            return [parent if fault != 'wrong_history' else parent | dict(actualOrderId=999)]
        if path == '/fapi/v1/userTrades':
            return [] if fault == 'missing_fill' else [dict(id=77, symbol='BTCUSDT', time=stamp,
                qty=qty, side='SELL', positionSide=parent['positionSide'],orderId=child['orderId'])]
        return read(path,params)
    monkeypatch.setattr(case.x,'get',query)
    case.x.calls.clear()
    if fault == 'none':
        case.runner._review_protection(session,proposal,parent,[])
        assert journal.order(cid)['terminal_reconciliation']['proof']['fills'] == [77]
        assert not journal.order(cid)['unresolved']
    else:
        with pytest.raises(ValueError):
            case.runner._review_protection(session,proposal,parent,[])
        assert journal.order(cid)['unresolved']
    assert case.x.calls == [] and case.runner.book.state(sid) == 'COMMITTED'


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
    verify(base, base.copy())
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

    rows = {
        '/fapi/v1/order': NORMAL | dict(status='NEW', executedQty='0', cumQuote='0'),
        '/fapi/v1/openOrders': [NORMAL | dict(status='NEW', executedQty='0')],
        '/fapi/v1/algoOrder': ALGO | dict(actualQty='0'),
        '/fapi/v1/openAlgoOrders': [ALGO | dict(actualOrderId='')],
    }

    class Exchange:
        def get(self, path, params=None):
            return rows[path]

    opened, _ = refresh_normal_views(Exchange(), {'child': normal})
    assert opened == rows['/fapi/v1/openOrders']
    refresh_protection_views(Exchange(), {'stop': stop})
    rows['/fapi/v1/openOrders'][0]['orderId'] = 999
    rows['/fapi/v1/openAlgoOrders'][0]['algoId'] = 999
    with pytest.raises(ValueError):
        refresh_normal_views(Exchange(), {'child': normal})
    with pytest.raises(ValueError):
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
    verify(ALGO, ALGO.copy())
    row = ALGO | {key: value}
    with pytest.raises(ValueError):
        verify(row, row.copy())


@pytest.mark.parametrize('filled_index', [0, 1])
def test_native_exit_between_detail_and_open_list(case, monkeypatch, filled_index):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    case.runner.manage(sid, False)
    cids = [p['params']['clientAlgoId'] for p in session['protections']]
    filled, sibling = cids[filled_index], cids[1-filled_index]
    original = case.x.get
    before_fill = list(case.x.calls)
    triggered = False

    def get(path, params=None):
        nonlocal triggered
        if path == '/fapi/v1/openAlgoOrders' and not params and not triggered:
            parent = case.x.algos[filled]
            child = case.x.request('POST', '/fapi/v1/order', dict(symbol='BTCUSDT', type='MARKET',
                side='SELL', quantity=str(case.x.amount), positionSide=parent['positionSide'],
                reduceOnly='true', newClientOrderId='native-child'))
            parent.update(algoStatus='FINISHED', actualOrderId=child['orderId'], updateTime=200)
            case.x.algos[sibling].update(algoStatus='EXPIRED', actualOrderId='', updateTime=201)
            triggered = True
        return original(path, params)

    monkeypatch.setattr(case.x, 'get', get)
    assert case.runner.manage(sid, False)['state'] == 'MARKET_DATA_DEFERRED'
    assert triggered and case.store.halt_reason() is None
    assert case.runner.book.state(sid) == 'COMMITTED'
    assert case.runner.manage(sid, False)['state'] == 'CLOSED'
    assert case.runner.book.state(sid) == 'RELEASED'
    assert_single_native_fill(case, before_fill)
    assert [case.store.intent(cid)['state'] for cid in (filled, sibling)] == ['FINISHED', 'EXPIRED']


@pytest.mark.parametrize('bad', ['still_new', 'same_time', 'wrong_id'])
def test_missing_open_protection_without_bound_transition(case, monkeypatch, bad):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    case.runner.manage(sid, False)
    cid = session['protections'][0]['params']['clientAlgoId']
    original = case.x.get
    missed = False

    def get(path, params=None):
        nonlocal missed
        result = original(path, params)
        if path == '/fapi/v1/openAlgoOrders' and not params:
            missed = True
            return [row for row in result if row['clientAlgoId'] != cid]
        if missed and path == '/fapi/v1/algoOrder' and params['clientAlgoId'] == cid:
            if bad == 'same_time':
                return result | dict(algoStatus='EXPIRED')
            if bad == 'wrong_id':
                return result | dict(algoStatus='EXPIRED', algoId=9999, updateTime=201)
        return result

    monkeypatch.setattr(case.x, 'get', get)
    before = list(case.x.calls)
    result = case.runner.manage(sid, False)
    assert missed and result['state'] == 'CRITICAL_UNPROTECTED'
    assert case.store.halt_reason() and case.runner.book.state(sid) == 'COMMITTED'
    assert case.x.calls == before
