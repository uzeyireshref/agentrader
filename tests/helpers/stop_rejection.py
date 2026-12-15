import copy
import json
import time
from unittest.mock import patch

import pytest

import test_v2_runner as fixtures
from agentrader.shared.errors import ExchangeError


ALGO = '/fapi/v1/algoOrder'
NORMAL = '/fapi/v1/order'


@pytest.fixture
def case():
    context = fixtures.V2RunnerTests()
    context.setUp()
    try:
        yield context
    finally:
        context.tearDown()


def failed_open(case, delivery='REJECTED', code=-2021, *, accepted=False, chart=False, followup=None):
    original_request = case.x.request
    original_get = case.x.get
    commits, lookups = [], []
    first_stop = True
    tick = 0

    def read(path, params=None):
        nonlocal tick
        lookups.append((path, params))
        result = original_get(path, params)
        if path == '/fapi/v1/premiumIndex':
            tick = max(tick + 1, int(time.time() * 1000))
            result['time'] = tick
        return result

    def send(method, path, params):
        nonlocal first_stop
        if method == 'POST':
            cid = params.get('clientAlgoId', params.get('newClientOrderId'))
            row = case.store.intent(cid)
            assert row and row['state'] == 'SUBMITTING' and json.loads(row['params']) == params
            assert not case.store.db.in_transaction
            commits.append((path, cid))
        if method == 'POST' and path == ALGO and params['type'] == 'STOP_MARKET' and first_stop:
            first_stop = False
            if accepted:
                original_request(method, path, params)
            else:
                case.x.calls.append((method, path, copy.deepcopy(params)))
            raise ExchangeError('synthetic delivery', code, 400 if delivery == 'REJECTED' else 503,
                                delivery_status=delivery)
        if method == 'POST' and followup:
            followup(path, params)
        return original_request(method, path, params)

    case.x.get = read
    case.x.request = send
    if chart:
        case.plan['analysis_ref'] = 'shadow-event:' + 'a' * 64
    case.authorize()
    with (patch('agentrader.bot.execution_runner.guard_chart_entry', return_value=chart),
          patch('agentrader.bot.execution_runner.require_guardian', return_value='fixture'),
          pytest.raises(ExchangeError)):
        case.open()
    session = case.store.sessions()[0]
    cid = session['protections'][0]['params']['clientAlgoId']
    return session['id'], cid, commits, lookups
