import json
from types import SimpleNamespace

import pytest

from agentrader.application.bot_engine import BotEngine
from agentrader.application.queries import execution_status
from agentrader.bot.recovery_guardian import recover_once
from agentrader.bot.plans import PlanService
from agentrader.bot.single_runner import SingleRunner
from agentrader.shared.runtime import supervise_session
from agentrader.shared.state import StateStore
from stop_rejection import ALGO, case, failed_open


@pytest.mark.parametrize('crossed', [False, True])
@pytest.mark.parametrize('entrypoint', ['runner', 'guardian'])
@pytest.mark.parametrize('detail_time,list_time', [(1500, 1500), (2000, 2000), (None, 2100), (2100, 1500)])
def test_stale_sl_evidence_does_not_authorize_stop_cross_exit(case, entrypoint, crossed, detail_time, list_time):
    sid, original, posts, lookups = failed_open(case, chart=entrypoint == 'guardian')
    params = case.store.active_session(sid)['protections'][0]['params']
    first = dict(params, algoId=1, algoStatus='NEW', orderType='STOP_MARKET', updateTime=1000)
    native_get = case.x.get
    listed = [first]
    owner = case.service.owner

    def read(path, query=None):
        if path == '/fapi/v1/openAlgoOrders':
            return listed
        if path == '/fapi/v3/account':
            return {'assets': [], 'positions': [], 'availableBalance': '100'}
        return native_get(path, query)

    def turn():
        if entrypoint == 'guardian':
            return recover_once(case.store, owner, case.x, case.runner.limits, execute=True)['sessions'][0]
        return supervise_session(case.runner, sid, execute=True, emit=lambda _: None)

    case.x.get = read
    first_report = turn()
    first_intent = case.store.intent(original)
    assert first_report['state'] == 'CRITICAL_UNPROTECTED'
    assert first_intent['state'] == 'UNKNOWN'
    assert json.loads(first_intent['response'])['sl_conflict_update_ms'] == 1000

    # Both views have the original CID, algo ID, and scope. Their stop prices disagree.
    case.x.algos[original] = dict(first, updateTime=2000)
    listed[0] = dict(first, updateTime=2000, triggerPrice='77999')
    assert listed[0]['triggerPrice'] != first['triggerPrice']
    before = lookups.count((ALGO, {'clientAlgoId': original}))
    contradiction = turn()
    assert lookups.count((ALGO, {'clientAlgoId': original})) > before
    assert contradiction['state'] == 'CRITICAL_UNPROTECTED'
    conflict_intent = case.store.intent(original)
    assert conflict_intent['state'] == 'UNKNOWN'
    assert json.loads(conflict_intent['response'])['sl_conflict_update_ms'] == 2000
    owned = case.x.amount

    # Neither stale nor incomplete pairs supersede the conflict after restart.
    limits = case.runner.limits
    case.store.close()
    case.store = StateStore(case.path)
    case.runner = SingleRunner(PlanService(case.store, owner), case.x, limits)
    case.x.algos[original] = dict(first, updateTime=detail_time)
    listed[0] = dict(first, updateTime=list_time)
    before = lookups.count((ALGO, {'clientAlgoId': original}))
    if crossed:
        case.x.price = '78000'
    older = turn()
    assert lookups.count((ALGO, {'clientAlgoId': original})) > before

    status = case.store.active_session(sid)['status']
    intent = case.store.intent(original)['state']
    engine = BotEngine(SimpleNamespace(owner=owner), case.x, case.store, limits)
    bot, = engine.snapshot(params['symbol'])['sessions']
    local, = execution_status(case.path, owner)['active_sessions']
    reserve = case.runner.book.state(sid)
    assert len(posts) == 2 and reserve == 'COMMITTED'
    assert case.x.amount == owned > 0
    assert not any(method == 'DELETE' for method, _, _ in case.x.calls)
    assert (older['state'], status, intent, bot['state'], local['state']) == (
        'CRITICAL_UNPROTECTED', 'CRITICAL_UNPROTECTED', 'UNKNOWN',
        'CRITICAL_UNPROTECTED', 'CRITICAL_UNPROTECTED')


@pytest.mark.parametrize('change', ['price', 'algo_id', 'scope', 'alias'])
def test_agreeing_views_must_match_durable_stop(case, change):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    cid = session['protections'][0]['params']['clientAlgoId']
    detail = case.x.algos[cid]
    alters = {
        'price': {'triggerPrice': '77999'}, 'algo_id': {'algoId': 999},
        'scope': {'positionSide': 'LONG'}, 'alias': {'clientAlgoId': 'foreign-cid'},
    }
    detail.update(alters[change], updateTime=2000)
    case.x.price = '78000'
    before = list(case.x.calls)
    result = case.runner.manage(sid, True)
    assert result['state'] == 'CRITICAL_UNPROTECTED'
    assert case.x.calls == before
    assert case.store.intent(cid)['state'] == 'NEW'
    assert case.runner.book.state(sid) == 'COMMITTED'
    proof = case.runner._protection_journal(session).order(cid)
    assert proof['unresolved']


def test_cli_recover_cannot_overwrite_newer_conflict(case):
    from agentrader.bot.execution import reconcile

    sid, original, posts, _ = failed_open(case)
    params = case.store.active_session(sid)['protections'][0]['params']
    detail = dict(params, algoId=1, algoStatus='NEW', updateTime=1000)
    listed = [detail]
    read = case.x.get

    def broker(path, query=None):
        if path == '/fapi/v1/openAlgoOrders':
            return listed
        if path == '/fapi/v3/account':
            return {'positions': [{'positionAmt': str(case.x.amount)}]}
        return read(path, query)

    case.x.get = broker
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    case.x.algos[original] = dict(detail, updateTime=2000)
    listed[0] = dict(detail, triggerPrice='77999', updateTime=2000)
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    case.x.algos[original] = listed[0] = dict(detail, updateTime=1500)
    reconcile(case.x, case.store)
    assert case.store.intent(original)['state'] == 'UNKNOWN'
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert len(posts) == 2 and case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('method, use_broker_id', [('POST', False), ('DELETE', False), ('DELETE', True)])
def test_raw_managed_request_requires_bound_action(case, monkeypatch, method, use_broker_id):
    from agentrader.shared.exchange import DemoExchange
    from agentrader.shared.errors import ExchangeError

    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    params = session['protections'][0]['params']
    cid = params['clientAlgoId']
    wire = []
    exchange = DemoExchange(case.x.config, store=case.store)
    monkeypatch.setattr(exchange, '_request', lambda *args: wire.append(args))
    if method == 'DELETE':
        params = ({'algoId': case.x.algos[cid]['algoId']} if use_broker_id else {'clientAlgoId': cid})
    with pytest.raises(ExchangeError) as denied:
        exchange.request(method, ALGO, params)
    assert denied.value.delivery_status == 'NOT_SENT'
    assert wire == [] and case.runner.book.state(sid) == 'COMMITTED'


def test_new_canonical_evidence_rejects_restore_without_original_intent(case):
    from agentrader.shared.restore_fence import MARKER, RestoreReviewRequired

    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    cid = session['protections'][0]['params']['clientAlgoId']
    del case.x.algos[cid]
    with case.store.db:
        case.store.db.execute('DELETE FROM intents WHERE client_id=?', (cid,))
    (case.path.parent / MARKER).touch()
    calls = list(case.x.calls)
    with pytest.raises(RestoreReviewRequired):
        case.runner.manage(sid, True)
    assert case.x.calls == calls
    assert case.runner.book.state(sid) == 'COMMITTED'


@pytest.mark.parametrize('invalidate', ['revision', 'fence', 'none'])
def test_committed_action_rechecked_at_first_write(case, monkeypatch, invalidate):
    from agentrader.bot.single_action import SingleAction
    from agentrader.shared.mutation_deadline import check_first_write
    from agentrader.bot.order_rules import validate_order
    from agentrader.shared.exchange import DemoExchange
    from agentrader.shared.errors import ExchangeError
    from agentrader.shared.restore_fence import MARKER
    import time

    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    baseline = list(case.x.calls)
    info = case.x.get('/fapi/v1/exchangeInfo')['symbols'][0]
    params = dict(symbol=session['symbol'], side='SELL', positionSide='BOTH', type='MARKET',
                  quantity=str(case.x.amount), reduceOnly='true',
                  newClientOrderId=case.runner._id(session, 'close-0'))
    proposal = validate_order(params, info, 'one-way', 'REDUCE', '80000', int(time.time() * 1000))
    session['exits'].append(proposal)
    case.store.save_session(session)
    assert case.store.reserve(params['newClientOrderId'], proposal['path'], params)
    action = SingleAction(case.store, session, 'POST', proposal['path'], params, 'normal',
                          case.x.amount, case.runner.limits)
    exchange = DemoExchange(case.x.config, store=case.store)
    writes = []

    def before_first_write(method, path, payload):
        assert not case.store.db.in_transaction
        assert case.store.intent(payload['newClientOrderId'])['state'] == 'SUBMITTING'
        if invalidate == 'revision':
            case.runner._protection_journal(session).classify(None)
        elif invalidate == 'fence':
            (case.path.parent / MARKER).touch()
        check_first_write()
        writes.append((method, path, payload))
        return {'status': 'NEW'}

    monkeypatch.setattr(exchange, '_request', before_first_write)
    if invalidate == 'none':
        assert action.send(exchange, 'POST', proposal['path'], params) == {'status': 'NEW'}
        assert writes == [('POST', proposal['path'], params)]
    else:
        with pytest.raises(ExchangeError) as blocked:
            action.send(exchange, 'POST', proposal['path'], params)
        assert blocked.value.delivery_status == 'NOT_SENT'
        assert not writes
    with pytest.raises(ExchangeError):
        action.send(exchange, 'POST', proposal['path'], params)
    assert len(writes) == int(invalidate == 'none')
    assert case.x.calls == baseline
    assert case.runner.book.state(sid) == 'COMMITTED'


def test_last_broker_refresh_persists_conflict_before_dispatch(case, monkeypatch):
    from agentrader.bot import execution_runner

    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    cid = session['protections'][0]['params']['clientAlgoId']
    snapshot = case.x.algos[cid].copy()
    broker_validate = execution_runner.validate_before_send
    before = list(case.x.calls)

    def contradiction(*args, **kwargs):
        result = broker_validate(*args, **kwargs)
        case.x.algos[cid].update(updateTime=2000, triggerPrice='77999')
        return result

    case.x.price = '78000'
    with monkeypatch.context() as patch:
        patch.setattr(execution_runner, 'validate_before_send', contradiction)
        assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert case.x.calls == before
    assert case.store.intent(cid)['state'] == 'NEW'
    assert case.runner._protection_journal(session).order(cid)['floor'] == 2000
    case.x.algos[cid] = dict(snapshot, updateTime=1500)
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert case.x.calls == before
    assert case.runner.book.state(sid) == 'COMMITTED'


def test_terminal_detail_cannot_precede_last_active_listing(case):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    cid = session['protections'][0]['params']['clientAlgoId']
    read = case.x.get

    def broker(path, query=None):
        result = read(path, query)
        if path == '/fapi/v1/openAlgoOrders':
            for order in result:
                if order['clientAlgoId'] == cid:
                    order['updateTime'] = 2000
        return result

    case.x.get = broker
    case.x.algos[cid]['updateTime'] = 1500
    assert case.runner.manage(sid, False)['state'] == 'MANAGING'
    case.x.algos[cid].update(algoStatus='CANCELED', updateTime=1800)
    case.x.price = '78000'
    before = list(case.x.calls)
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert case.x.calls == before
    assert case.store.intent(cid)['state'] == 'NEW'
    assert case.runner._protection_journal(session).order(cid)['floor'] == 2000
    assert case.runner.book.state(sid) == 'COMMITTED'


def test_closing_status_observation_cannot_be_skipped_by_later_older_refresh(case, monkeypatch):
    from agentrader.bot import close_status

    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    cid = session['protections'][0]['params']['clientAlgoId']
    case.x.algos[cid]['updateTime'] = 1000
    assert case.runner.manage(sid, False)['state'] == 'MANAGING'
    before = list(case.x.calls)

    read_listing = close_status.read_open_protections
    def newer_listing(exchange, algos, *, symbol):
        return [row | {'triggerPrice': '77999', 'updateTime': 2000}
                if row['clientAlgoId'] == cid else row for row in read_listing(exchange,algos,symbol=symbol)]

    monkeypatch.setattr(close_status, 'read_open_protections', newer_listing)
    case.x.price = '78000'
    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    assert case.x.calls == before
    assert case.runner._protection_journal(session).order(cid)['floor'] == 2000
    assert case.runner.book.state(sid) == 'COMMITTED'



def test_not_sent_absence_observation_persists_newer_positive_conflict(case):
    sid, cid, posts, lookups = failed_open(case, 'NOT_SENT')
    session = case.store.active_session(sid)
    params = session['protections'][0]['params']
    active = dict(params, algoId=70, algoStatus='NEW', orderType='STOP_MARKET', updateTime=1500)
    case.x.algos[cid] = dict(active, triggerPrice='77999', updateTime=2000)
    from agentrader.bot.single_recovery import ProtectionEvidenceError, definitely_unsent
    with pytest.raises(ValueError, match='uzlaştırma gerekli') as blocked:
        case.runner.manage(sid, True)
    assert isinstance(blocked.value.__cause__, ProtectionEvidenceError)
    intent = case.store.intent(cid)
    evidence = json.loads(intent['response'])
    assert intent['state'] == 'REJECTED' and evidence['delivery_status'] == 'NOT_SENT'
    assert evidence['broker_observed'] and not definitely_unsent(intent)
    assert len(posts) == 2 and case.runner.book.state(sid) == 'COMMITTED'
    lookups.clear()
    floor = case.runner._protection_journal(session).order(cid).get('floor')
    case.x.algos[cid] = active
    case.x.price = '78000'
    result = case.runner.manage(sid, True)
    assert (result['state'], floor, case.store.intent(cid)['state'], len(posts)) == (
        'CRITICAL_UNPROTECTED', 2000, 'UNKNOWN', 2)
    assert (ALGO, {'clientAlgoId': cid}) in lookups
    assert not any(method == 'DELETE' for method, _, _ in case.x.calls)
    assert case.runner.book.state(sid) == 'COMMITTED'


def test_newer_parent_with_missing_child_cannot_yield_to_older_active_stop(case, monkeypatch):
    from agentrader.bot.history import PendingTradeHistory
    from agentrader.shared.errors import ExchangeError

    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    cid = session['protections'][0]['params']['clientAlgoId']
    active = dict(case.x.algos[cid], updateTime=1000)
    case.x.algos[cid] = active
    assert case.runner.manage(sid, False)['state'] == 'MANAGING'
    before = list(case.x.calls)
    read = case.x.get

    def missing_child(path, params=None):
        if path == '/fapi/v1/order' and params.get('orderId') == 70:
            raise ExchangeError('missing synthetic child', -2013)
        return read(path, params)

    monkeypatch.setattr(case.x, 'get', missing_child)
    case.x.algos[cid] = dict(active, algoStatus='FINISHED', actualOrderId=70, updateTime=2000)
    with pytest.raises(PendingTradeHistory):
        case.runner.manage(sid, True)
    proof = case.runner._protection_journal(session).read()[1]
    case.x.algos[cid] = dict(active, updateTime=1500)
    case.x.price = '78000'
    result = case.runner.manage(sid, True)
    assert (proof['status'], proof['orders'][cid]['detail_ms'], result['state']) == (
        'CRITICAL_UNPROTECTED', 2000, 'CRITICAL_UNPROTECTED')
    assert case.x.calls == before
    assert case.runner.book.state(sid) == 'COMMITTED'



def test_verified_child_identity_cannot_be_replaced(case, monkeypatch):
    case.authorize()
    sid = case.open()['session_id']
    session = case.store.active_session(sid)
    proposal = session['protections'][0]
    cid = proposal['params']['clientAlgoId']
    parent = dict(case.x.algos[cid], algoStatus='FINISHED', actualOrderId=70, updateTime=2000)
    case.x.algos[cid] = parent
    before = list(case.x.calls)
    read = case.x.get

    def child_detail(path, params=None):
        if path == '/fapi/v1/order' and params.get('orderId') in (70, 71):
            return dict(symbol=parent['symbol'], side=parent['side'], positionSide=parent['positionSide'],
                        clientOrderId=f"synthetic-child-{params['orderId']}", type='MARKET',
                        orderId=params['orderId'], status='CANCELED', origQty='.001', executedQty='0')
        return read(path, params)

    monkeypatch.setattr(case.x, 'get', child_detail)
    assert case.runner._review_protection(session, proposal, parent)['actualOrderId'] == 70
    case.x.algos[cid] = dict(parent, actualOrderId=71, updateTime=2100)
    case.x.price = '78000'

    assert case.runner.manage(sid, True)['state'] == 'CRITICAL_UNPROTECTED'
    proof = case.runner._protection_journal(session).order(cid)
    assert (proof['child_id'], proof['floor'], proof['unresolved']) == (70, 2100, True)
    assert case.runner.book.state(sid) == 'COMMITTED'
    assert case.x.calls == before
