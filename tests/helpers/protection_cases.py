import test_neutral as neutral
import test_position_commands as positions


def setup_case(request, case_type):
    case = case_type()
    request.addfinalizer(case.doCleanups)
    case.setUp()
    request.addfinalizer(case.tearDown)
    return case


def market_filter(exchange, rules):
    original = exchange.get

    def read(path, params=None):
        result = original(path, params)
        if path.endswith('/exchangeInfo'):
            # A later broker read can observe a changed lot limit.
            minimum, maximum, step = rules
            for symbol in result['symbols']:
                symbol['filters'] = [row for row in symbol['filters'] if row['filterType'] != 'MARKET_LOT_SIZE']
                symbol['filters'].append(dict(filterType='MARKET_LOT_SIZE', minQty=minimum,
                                              maxQty=maximum, stepSize=step))
        return result

    exchange.get = read


def market_limit(exchange, minimum, maximum, step='.0001'):
    market_filter(exchange, (minimum, maximum, step))


def close_all_case(request,engine):
    if engine=='SINGLE':
        case=setup_case(request,positions.PositionCommandTests)
        sid=case.sid
        market_limit(case.x,'.0008','.01')
        case.x.prices['BTCUSDT']='78000'
    else:
        case=setup_case(request,neutral.NeutralTests)
        sid=case.start()
        case.x.fill(case.order(0),'.0002')
        case.runner.manage(sid,True)
        market_limit(case.x,'.0005','.01')
        assert case.runner.stop(sid,close_position=True,execute=True)['state']=='NEUTRAL_CLOSE_REQUIRED'
    return case,sid


def native_request(case):
    payload=case.request(positions.CLOSE,key='r5-native')
    payload['operation']='CREATE_NATIVE_TRAILING'
    payload['parameters'].update(quantity='0.0007',activate_price='80500',callback_rate='1',working_type='MARK_PRICE')
    return payload
