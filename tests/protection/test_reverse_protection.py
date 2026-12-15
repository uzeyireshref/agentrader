from contextlib import contextmanager
from decimal import Decimal

import pytest

from agentrader.bot.close_status import protection_status
from agentrader.bot.preflight_errors import PreflightRejection
from agentrader.shared.exchange import ExchangeError
import test_grid_runner as grid
import test_neutral as neutral
import test_position_commands as positions
from protection_cases import market_filter, setup_case


def fill_source_part(case, amount):
    exchange=case.fixture.x
    order=exchange.orders[case.entry]
    original=order['origQty']
    order['origQty']=amount
    exchange.fill(case.entry)
    order.update(origQty=original,status='PARTIALLY_FILLED')


@pytest.mark.parametrize('rules',[('.0001','.0003','.0001'),('.0006','.01','.0001'),
                                 ('.0002','.01','.0002')])
def test_reverse_preview_explains_single_market_lot_blocker(request,rules):
    case=setup_case(request,positions.SourceCancellationTests)
    fill_source_part(case,'.0005')
    f=case.fixture
    market_filter(f.x,list(rules))
    before=list(f.x.calls)
    with pytest.raises(PreflightRejection) as failure:
        f.commands.prepare(case.request)
    assert failure.value.reason=='REVERSE_SOURCE_LOT_UNSUPPORTED'
    assert f.x.calls==before and f.x.orders[case.entry]['status']=='PARTIALLY_FILLED'
    assert case.runner.book.state(case.session['id'])=='COMMITTED'
    assert f.store.db.execute('SELECT count(*) FROM exchange_commands').fetchone()[0]==0


def test_reverse_worker_preview_returns_specific_read_only_diagnostic(request,tmp_path):
    from agentrader.application.bot_engine import BotEngine
    from agentrader.application.bot_inbox import BotInbox
    from agentrader.application.bot_worker import process_bot_once
    from agentrader.application.service import ApplicationService
    from agentrader.application.settings import WebSettings

    case=setup_case(request,positions.SourceCancellationTests)
    f=case.fixture
    fill_source_part(case,'.0005')
    market_filter(f.x,['.0001','.0003','.0001'])
    settings=WebSettings(application_database=tmp_path/'app.db',execution_database=f.path,
                         market_database=tmp_path/'market.db',owner=f.owner,token='a'*40,bot_enabled=True)
    ApplicationService(settings).initialize()
    inbox=BotInbox(settings)

    @contextmanager
    def factory(_settings):
        yield BotEngine(settings,f.x,f.store,case.runner.limits)

    inbox.accept(dict(request_id='reverse-r3-lot',action='PREVIEW_COMMAND',
                      payload={k:case.request[k] for k in ('operation','scope','parameters')}))
    before=list(f.x.calls)
    outcome=process_bot_once(inbox,execute=True,factory=factory)
    assert outcome['state']=='FAILED'
    assert outcome['result']['diagnostic']['reason']=='REVERSE_SOURCE_LOT_UNSUPPORTED'
    assert f.x.calls==before and f.x.orders[case.entry]['status']=='PARTIALLY_FILLED'


@pytest.mark.parametrize('change',['filter','position','late_fill'])
def test_reverse_refreshes_feasibility_before_cancel_and_after_a_late_fill(request,change):
    case=setup_case(request,positions.SourceCancellationTests)
    f=case.fixture
    if change!='position':fill_source_part(case,'.0002')
    rules=['.0001','.0004','.0001']
    market_filter(f.x,rules)
    preview=f.commands.prepare(case.request)
    assert preview['prepared_details']['reverse_preview']['close_type']=='SINGLE_MARKET'
    if change=='filter':rules[1]='.0001'
    if change=='position':fill_source_part(case,'.0005')
    if change=='late_fill':f.x.race_id=case.entry
    before=len(f.x.calls)
    result=f.commands.apply(preview['command_id'],preview['digest'],execute=True)
    assert result['result']['close_blocker']=='REVERSE_SOURCE_LOT_UNSUPPORTED'
    assert case.runner.book.state(case.session['id'])=='COMMITTED'
    assert case.runner.service.show('reverse-after-cancel',1)['state']=='PENDING_APPROVAL'
    if change=='late_fill':
        assert result['state']=='FINAL_WITH_ERRORS'
        assert result['result']['source_cancel']['order_status']=='FILLED'
        assert [m for m,_,_ in f.x.calls[before:]]==['DELETE']
    else:
        assert result['state']=='NOT_SENT'
        assert f.x.orders[case.entry]['status']=='PARTIALLY_FILLED'
        assert len(f.x.calls)==before
        assert 'source_cancel' not in result['result']


@pytest.mark.parametrize('maximum',['.0007','.0010'])
def test_reverse_valid_terminal_source_uses_one_close(request,maximum):
    case=setup_case(request,positions.PositionCommandTests)
    case.next_plan()
    market_filter(case.x,['.0001',maximum,'.0001'])
    prepared,result=case.execute(positions.REVERSE)
    assert result['state']=='APPLIED' and result['result']['source_plan_state']=='CLOSED'
    assert prepared['prepared_details']['reverse_preview']['source_quantity']=='0.0007'
    assert result['result']['next_plan_state']=='MANAGING' and case.x.amounts['BTCUSDT'] < 0
    new, = case.store.sessions()
    assert new['id'] != case.sid and case.runner.book.state(new['id'])=='COMMITTED'
    close,=case.changes()
    assert close['quantity']=='0.0007' and close['reduceOnly']=='true'
    assert case.runner.book.state(case.sid)=='RELEASED'


def test_neutral_unsent_protection_has_only_local_provenance(request):
    case=setup_case(request,neutral.NeutralTests)
    sid=case.start()
    case.x.fill(case.order(0),'.0002')
    market_filter(case.x,['.0005','.01','.0001'])
    send=case.x.request

    def not_sent(method,path,params):
        if method=='POST' and path.endswith('/algoOrder'):
            raise ExchangeError('blocked before transport',delivery_status='NOT_SENT')
        return send(method,path,params)

    case.x.request=not_sent
    assert case.runner.manage(sid,True)['state']=='NEUTRAL_CLOSE_REQUIRED'
    before=list(case.x.calls)
    snapshot=case.runner.manage(sid,False)
    leg=next(row for row in snapshot['close_status'] if row['position_side']=='LONG')
    assert case.x.calls==before
    assert leg['broker_verified']['protections']==[]
    local,=leg['local_protections']
    assert local['intent_state']=='REJECTED' and local['delivery_status']=='NOT_SENT'
    assert local['last_broker_record'] is None and local['client_algo_id'] not in case.x.algos
    assert leg['broker_verified']['position_amount']=='0.0002' and leg['reservation_state']=='COMMITTED'


@pytest.mark.parametrize('scenario',['response_rejection','broker_rejected','unknown','submitting','verified',
                                     'stale','identity_conflict','listing_conflict','missing_open'])
def test_protection_evidence_classification(request,scenario):
    case=setup_case(request,positions.PositionCommandTests)
    session=case.store.sessions()[0]
    cid=session['protections'][0]['params']['clientAlgoId']
    actual=dict(case.x.algos[cid])
    previous=dict(actual)
    observed={cid:actual}
    opened=[dict(actual)]
    state='NEW'
    expected='NEW'
    if scenario=='response_rejection':
        # This branch models a first rejection without any earlier broker acceptance.
        with case.store.db:
            case.store.db.execute('DELETE FROM single_protection_evidence WHERE session_id=?',
                                  (session['id'],))
        state='REJECTED'
        previous={'delivery_status':'REJECTED','code':-2021}
        observed={}
        opened=[]
        expected=None
    elif scenario=='broker_rejected':
        actual['algoStatus']='REJECTED'
        state='REJECTED'
        opened=[]
        expected='REJECTED'
    elif scenario in ('unknown','submitting','stale'):
        state={'unknown':'UNKNOWN','submitting':'SUBMITTING','stale':'NEW'}[scenario]
        previous=previous if scenario=='stale' else {'delivery_status':state}
        observed={}
        opened=[]
        expected=None
    elif scenario=='identity_conflict':
        actual['algoId']+=100
        opened=[actual]
        expected=None
    elif scenario=='listing_conflict':
        opened[0]['triggerPrice']='79999'
        expected=None
    elif scenario=='missing_open':
        opened=None
        expected=None
    case.store.update(cid,state,previous)
    broker,local=protection_status(case.store,session,'BOTH',observed,opened)
    order=next(row for row in local if row['client_algo_id']==cid)
    assert order['intent_state']==state
    assert [row['state'] for row in broker]==([expected] if expected else [])
    if expected:
        assert order['evidence_status']=='VERIFIED'
        assert broker[0]['client_algo_id']==cid and broker[0]['broker_algo_id']==actual['algoId']
    elif scenario in ('identity_conflict','listing_conflict'):
        assert order['evidence_status']=='UNVERIFIED'
    else:
        assert order['evidence_status']=='MISSING'
    assert case.runner.book.state(case.sid)=='COMMITTED'
    if scenario=='response_rejection':
        assert order['delivery_status']=='REJECTED' and order['response_code']==-2021
        assert order['last_broker_record'] is None
    elif scenario=='stale':
        assert order['last_broker_record']['state']=='NEW'


@pytest.mark.parametrize('strategy',['SINGLE','GRID'])
def test_verified_protection_view_keeps_scope_and_never_mutates(request,strategy):
    if strategy=='SINGLE':
        case=setup_case(request,positions.PositionCommandTests)
        sid=case.sid
        market_filter(case.x,['.0008','.01','.0001'])
        case.x.prices['BTCUSDT']='78000'
    else:
        case=setup_case(request,grid.GridRunnerTests)
        sid=case.start()
        case.x.fill(case.cell(0,'OPEN'),'.0001')
        case.runner.manage(sid,True)
        market_filter(case.x,[str(case.x.amount+Decimal('.0001')),'.01','.0001'])
        case.runner.stop(sid,close_position=True,execute=True)
    before=list(case.x.calls)
    leg,=case.runner.manage(sid,False)['close_status']
    assert case.x.calls==before
    assert {row['type'] for row in leg['broker_verified']['protections']}=={'STOP_MARKET','TAKE_PROFIT_MARKET'}
    verified = leg['broker_verified']['protections']
    assert len(verified)==2 and all(row['broker_algo_id']>0 for row in verified)
    assert {row['client_algo_id'] for row in verified} == {p['client_algo_id'] for p in leg['local_protections']}
    for row in verified:
        assert row['broker_algo_id'] == case.x.algos[row['client_algo_id']]['algoId']
    assert len(leg['local_protections'])==2 and leg['reservation_state']=='COMMITTED'
