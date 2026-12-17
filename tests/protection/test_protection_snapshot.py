"""Worker and snapshot assertions for current protection evidence."""
import json
import os
from pathlib import Path
import time

import pytest

from agentrader.application.bot_engine import BotEngine
from agentrader.application.bot_worker import monitor
from agentrader.application.settings import WebSettings
from agentrader.bot.single_recovery import ProtectionEvidenceError
from agentrader.shared.exchange import ExchangeError
from agentrader.shared.mutation_deadline import MutationDeadline
import test_grid_runner as grid
from helpers.clock import stable_wall_clock
from protection_cases import close_all_case, market_limit, native_request, neutral, positions, setup_case


@pytest.fixture(autouse=True)
def snapshot_clock():
    with stable_wall_clock():
        yield


@pytest.mark.parametrize('strategy', ['GRID', 'NEUTRAL'])
def test_position_grid_binding(request, tmp_path, strategy):
    case = setup_case(request, neutral.NeutralTests if strategy == 'NEUTRAL' else grid.GridRunnerTests)
    sid = case.start()
    case.x.fill(case.order(0) if strategy == 'NEUTRAL' else case.cell(0, 'OPEN'), '.0002')
    case.runner.manage(sid, True)
    settings = WebSettings(application_database=tmp_path / 'app.db', execution_database=case.path,
                           market_database=tmp_path / 'market.db', owner=case.service.owner, token='a'*40,
                           bot_enabled=True)
    engine = BotEngine(settings, case.x, case.store, case.runner.limits)
    transition = case.runner.manage(sid, False)
    case.store.runtime_health(sid, transition, time.time())
    assert not any('management' in p for p in engine.snapshot('BTCUSDT')['positions'])
    for _ in range(16):
        if case.runner.manage(sid, True)['state'] in ('GRID_RUNNING', 'NEUTRAL_RUNNING'):
            break
    before = list(case.x.calls)
    report = case.runner.manage(sid, False)
    case.store.runtime_health(sid, report, time.time())
    snap = engine.snapshot('BTCUSDT')
    pos, = [p for p in snap['positions'] if float(p['positionAmt'])]
    assert report['state'] in ('GRID_RUNNING', 'NEUTRAL_RUNNING')
    assert pos['management']['session_id'] == sid
    assert snap['orders']
    assert all(o['management']['session_id'] == sid for o in snap['orders'])
    assert {o['management']['amend'] for o in snap['orders']} == ({'QUANTITY'} if strategy=='GRID' else {None})
    assert snap['algo_orders'] and all(not o['management']['cancel'] for o in snap['algo_orders'])
    assert any(o['type'] == 'STOP_MARKET' and o['source'] == 'OPEN_LIST' for o in pos['management']['protections'])
    assert case.x.calls == before


def protection_case(request, tmp_path):
    case = setup_case(request, positions.PositionCommandTests)
    settings = WebSettings(application_database=tmp_path / 'app.db', execution_database=case.path,
                           market_database=tmp_path / 'market.db', owner=case.owner, token='a'*40,
                           bot_enabled=True)
    engine = BotEngine(settings, case.x, case.store, case.limits)
    monitor(engine, {})
    original = case.x.get
    def read(path, params=None):
        rows = original(path, params)
        if path.endswith('/positionRisk'):
            return [dict(row, entryPrice='80000') for row in rows]
        return rows
    case.x.get = read
    return case, engine, settings, read


@pytest.mark.parametrize('loss', [None,'algo_timeout','cancel_timeout','before_intent','late_fill',
                                  'missing_listing','crossed','rejected'])
def test_manual_stop_handover(request, tmp_path, loss):
    from contextlib import nullcontext
    from agentrader.application.bot_inbox import BotInbox
    from agentrader.application.bot_worker import process_bot_once
    case, engine, settings, read = protection_case(request, tmp_path)
    inbox = BotInbox(settings)
    inbox.initialize()
    snap = engine.snapshot('BTCUSDT')
    basis = snap['positions'][0]['management']['protection_basis']
    payload = dict(kind='TIGHTEN_STOP',session_id=case.sid,close_position=False,basis=basis,stop='79000')
    old = next(o for o in snap['algo_orders'] if o['triggerPrice']=='78400')['clientAlgoId']
    start = len(case.x.calls)
    def run(action, p, rid):
        inbox.accept(dict(request_id=rid,action=action,payload=p))
        return process_bot_once(inbox,execute=True,factory=lambda _:nullcontext(engine))
    for i,bad in enumerate([dict(stop='78000'),dict(stop='80000'),dict(basis='0'*64),dict(close_position=True)]):
        assert run('PREVIEW_CONTROL',payload|bad,'bad'+str(i))['state']=='FAILED'
    review = run('PREVIEW_CONTROL',payload,'review')
    assert review['state']=='SUCCEEDED', review
    assert len(case.x.calls)==start
    if loss=='late_fill':
        case.x.get = lambda path, params=None: ([dict(row,positionAmt='0.0006') for row in read(path,params)]
                                                if path.endswith('/positionRisk') else read(path,params))
    if loss=='missing_listing':
        def missing(path,params=None):
            rows = read(path,params)
            if path.endswith('/openAlgoOrders'):
                return [row for row in rows if row.get('triggerPrice')!='79000']
            return rows
        case.x.get = missing
    if loss=='crossed':
        case.x.get = lambda path,params=None: (dict(read(path,params),markPrice='78900')
                                               if path.endswith('/premiumIndex') else read(path,params))
    if loss=='rejected':
        def reject(method,path,params):
            case.x.calls.append((method,path,params))
            raise ExchangeError('rejected',-2021,400,delivery_status='REJECTED')
        case.x.request = reject
    if loss in ('algo_timeout','cancel_timeout'):
        send = case.x.request
        def lost(method,path,params):
            response = send(method,path,params)
            if method==('POST' if loss=='algo_timeout' else 'DELETE') and path.endswith('/algoOrder'):
                raise ExchangeError('lost',delivery_status='UNKNOWN')
            return response
        case.x.request = lost
    consent = dict(review_id=review['job_id'],review_digest=review['result']['review_digest'],
                   account_ref=engine.account_ref,execute_demo=True)
    if loss=='before_intent':
        from unittest.mock import patch
        with patch('agentrader.bot.single_runner.SingleRunner._post',side_effect=ValueError('interrupted')):
            result = run('CONFIRM',consent,'confirm')
    else:
        result = run('CONFIRM',consent,'confirm')
    if loss in ('algo_timeout','cancel_timeout'):
        case.x.request = send
        assert result['state']!='SUCCEEDED'
    if loss in ('missing_listing','rejected'):
        assert result['state']!='SUCCEEDED' and case.x.algos[old]['algoStatus']=='NEW'
        assert [(m,path) for m,path,_ in case.x.calls[start:]]==[('POST','/fapi/v1/algoOrder')]
        return
    if loss in ('late_fill','crossed'):
        assert result['state']!='SUCCEEDED' and len(case.x.calls)==start
        return
    if not loss:
        assert result['state']=='SUCCEEDED' and result['result']['state']=='STOP_MOVED', result
    if loss=='algo_timeout':
        assert case.x.algos[old]['algoStatus']=='NEW'
    count = len(case.x.calls)
    with pytest.raises(ValueError,match='REVIEW_NOT_OUTSTANDING'):
        engine.confirm(inbox,consent,execute=True)
    assert len(case.x.calls)==count
    from agentrader.bot.single_runner import SingleRunner
    from agentrader.bot.plans import PlanService
    from agentrader.shared.state import StateStore
    case.store.close()
    case.store = StateStore(case.path)
    runner = SingleRunner(PlanService(case.store,case.owner),case.x,case.limits)
    runner.manage(case.sid,True)
    assert runner.manage(case.sid,True)['state']=='MANAGING'
    if loss=='before_intent':
        assert len(case.x.calls)==start and case.x.algos[old]['algoStatus']=='NEW'
        return
    assert [(m,path) for m,path,_ in case.x.calls[start:]]==[('POST','/fapi/v1/algoOrder'),('DELETE','/fapi/v1/algoOrder')]
    assert case.x.calls[-1][2]['clientAlgoId']==old
    assert sorted(o['triggerPrice'] for o in case.x.algos.values() if o['algoStatus']=='NEW')==['79000','81600']
    engine = BotEngine(settings,case.x,case.store,case.limits)
    monitor(engine,{})
    snapshot = engine.snapshot('BTCUSDT')
    view = snapshot['positions'][0]['management']
    assert view['protection_basis']!=basis
    assert sorted(o['trigger'] for o in view['protections'])==['79000','81600']
    assert runner.book.state(case.sid)=='COMMITTED'
    assert runner.service.show(case.plan['plan_id'],1)['plan']==case.plan
    if loss is None:
        another = payload | dict(basis=view['protection_basis'],stop='79500')
        next_review = run('PREVIEW_CONTROL',another,'second-stop')
        assert next_review['state']=='SUCCEEDED', next_review
        again = run('CONFIRM',dict(consent,review_id=next_review['job_id'],
                    review_digest=next_review['result']['review_digest']),'second-confirm')
        assert again['state']=='SUCCEEDED' and again['result']['state']=='STOP_MOVED', again
        assert sorted(o['triggerPrice'] for o in case.x.algos.values() if o['algoStatus']=='NEW')==['79500','81600']


@pytest.mark.parametrize('scenario',['shares','replace','post_loss','delete_loss','missing','fill','reject','flat','interrupted'])
def test_target_handover(request,tmp_path,scenario):
    from contextlib import nullcontext
    from agentrader.application.bot_inbox import BotInbox
    from agentrader.application.bot_worker import process_bot_once
    from agentrader.bot.single_runner import SingleRunner
    from agentrader.shared.state import StateStore
    case, engine, settings, read = protection_case(request,tmp_path)
    inbox = BotInbox(settings)
    inbox.initialize()
    snap = engine.snapshot('BTCUSDT')
    basis = snap['positions'][0]['management']['protection_basis']
    old = next(o['clientAlgoId'] for o in snap['algo_orders'] if o['triggerPrice']=='81600')
    stop = next(o['clientAlgoId'] for o in snap['algo_orders'] if o['triggerPrice']=='78400')
    final = '81600' if scenario=='shares' else '82000'
    targets = [dict(price='81000',fraction='0.5'),dict(price=final,fraction='0.5')]
    payload = dict(kind='CHANGE_TARGETS',session_id=case.sid,close_position=False,basis=basis,targets=targets)
    start = len(case.x.calls)
    def run(action,p,rid):
        inbox.accept(dict(request_id=rid,action=action,payload=p))
        return process_bot_once(inbox,execute=True,factory=lambda _:nullcontext(engine))
    def confirm(review,rid):
        return run('CONFIRM',dict(review_id=review['job_id'],review_digest=review['result']['review_digest'],
                                   account_ref=engine.account_ref,execute_demo=True),rid)
    if scenario=='shares':
        for i,bad in enumerate([dict(basis='0'*64),dict(close_position=True),dict(targets=targets[:1]),
                dict(targets=[dict(targets[0],fraction='0.01'),dict(targets[1],fraction='0.99')]),
                dict(targets=[dict(targets[0],price='79000'),targets[1]])]):
            assert run('PREVIEW_CONTROL',payload|bad,'bad'+str(i))['state']=='FAILED'
    review = run('PREVIEW_CONTROL',payload,'review')
    assert review['state']=='SUCCEEDED',review
    assert len(case.x.calls)==start
    send = case.x.request
    def sending(method,path,params):
        if scenario=='reject':
            case.x.calls.append((method,path,params))
            raise ExchangeError('rejected',-2021,400,delivery_status='REJECTED')
        result = send(method,path,params)
        if (scenario,method) in [('post_loss','POST'),('delete_loss','DELETE'),('flat','POST')]:
            raise ExchangeError('lost',delivery_status='UNKNOWN')
        return result
    def changed(path,params=None):
        rows=read(path,params)
        if scenario=='missing' and path.endswith('/openAlgoOrders'):
            return [r for r in rows if r.get('triggerPrice')!=final]
        if scenario=='fill' and path.endswith('/positionRisk'):
            return [dict(r,positionAmt='0.0006') for r in rows]
        return rows
    case.x.request,case.x.get=sending,changed
    if scenario=='interrupted':
        from unittest.mock import patch
        with patch.object(SingleRunner,'_post',side_effect=ValueError('interrupted')):
            result=confirm(review,'apply')
    else:
        result=confirm(review,'apply')
    case.x.request,case.x.get=send,read
    assert case.x.algos[stop]['algoStatus']=='NEW'
    if scenario in ('missing','fill','reject'):
        assert result['state']!='SUCCEEDED',result
        assert case.x.algos[old]['algoStatus']=='NEW'
        assert [m for m,_,_ in case.x.calls[start:]]==([] if scenario=='fill' else ['POST'])
        if scenario=='reject':
            assert case.runner.manage(case.sid,True)['state']=='REJECTED'
            assert case.runner.manage(case.sid,True)['state']=='MANAGING'
            assert len(case.x.calls)==start+1
        return
    if scenario in ('post_loss','delete_loss','flat','interrupted'):
        assert result['state']!='SUCCEEDED'
    else:
        assert result['state']=='SUCCEEDED' and result['result']['state']=='TARGETS_UPDATED',result
    if scenario=='flat':
        case.native_stop_fill()
    case.store.close()
    case.store=StateStore(case.path)
    engine=BotEngine(settings,case.x,case.store,case.limits)
    runner=SingleRunner(engine.plans,case.x,case.limits)
    if scenario=='flat':
        assert runner.manage(case.sid,True)['state']=='CLOSED'
        assert not any(o['algoStatus']=='NEW' for o in case.x.algos.values())
        assert runner.book.state(case.sid)=='RELEASED'
        return
    if scenario=='interrupted':
        assert runner.manage(case.sid,True)['state']=='NOT_SENT'
        assert runner.manage(case.sid,True)['state']=='MANAGING'
        assert len(case.x.calls)==start and case.x.algos[old]['algoStatus']=='NEW'
        return
    runner.manage(case.sid,True)
    assert runner.manage(case.sid,True)['state']=='MANAGING'
    assert [m for m,_,_ in case.x.calls[start:]]==([] if scenario=='shares' else ['POST','DELETE'])
    assert sorted(o['triggerPrice'] for o in case.x.algos.values() if o['algoStatus']=='NEW')==['78400',final]
    assert runner.book.state(case.sid)=='COMMITTED'
    assert engine.plans.show(case.plan['plan_id'],1)['plan']==case.plan
    monitor(engine,{})
    reloaded=engine.snapshot('BTCUSDT')
    current=reloaded['positions'][0]['management']
    export=os.environ.get('AGENTRADER_PROTECTION_SNAPSHOT_DIR')
    if scenario=='post_loss' and export:
        (Path(export)/'target-reloaded.json').write_text(json.dumps(reloaded))
    assert current['active_targets']==targets and current['protection_basis']!=basis
    assert run('PREVIEW_CONTROL',payload,'stale')['state']=='FAILED'
    if scenario=='shares':
        updated=[dict(targets[0],fraction='0.6'),dict(targets[1],fraction='0.4')]
        another=payload|dict(basis=current['protection_basis'],targets=updated)
        second=run('PREVIEW_CONTROL',another,'share-preview')
        assert second['state']=='SUCCEEDED'
        applied=confirm(second,'share-confirm')
        assert applied['result']['revision']==2 and len(case.x.calls)==start
        with pytest.raises(ValueError,match='REVIEW_NOT_OUTSTANDING'):
            engine.confirm(inbox,dict(review_id=second['job_id'],review_digest=second['result']['review_digest'],
                                      account_ref=engine.account_ref,execute_demo=True),True)
        monitor(engine,{})
        view=engine.snapshot('BTCUSDT')['positions'][0]['management']
        assert view['active_targets']==updated and view['protection_basis']!=current['protection_basis']
    case.x.prices['BTCUSDT']='81001'
    assert runner.manage(case.sid,True)['state']=='TARGET_EXIT_SUBMITTED'
    assert case.x.calls[-1][2]['quantity']==('0.0004' if scenario=='shares' else '0.0003')
    assert runner.manage(case.sid,True)['state']=='MANAGING'
    assert len([p for m,path,p in case.x.calls[start:] if path.endswith('/order') and m=='POST'])==1


@pytest.mark.parametrize('scenario',['now','after','trail','stale','changed','remaining','late','partial','lost','multi','resize'])
def test_open_stop_policy(request,tmp_path,scenario):
    from contextlib import nullcontext
    from agentrader.application.bot_inbox import BotInbox
    from agentrader.application.bot_worker import process_bot_once
    from agentrader.bot.single_runner import SingleRunner
    from agentrader.shared.state import StateStore
    case,engine,settings,read=protection_case(request,tmp_path)
    inbox=BotInbox(settings)
    inbox.initialize()
    def run(action,p):
        from uuid import uuid4
        inbox.accept(dict(request_id=uuid4().hex,action=action,payload=p))
        return process_bot_once(inbox,execute=True,factory=lambda _:nullcontext(engine))
    def refresh():
        monitor(engine,{})
        return engine.snapshot('BTCUSDT')
    def preview(snap,kind='CHANGE_STOP_POLICY',**fields):
        basis=snap['positions'][0]['management']['protection_basis']
        return run('PREVIEW_CONTROL',dict(session_id=case.sid,close_position=False,basis=basis,kind=kind,**fields))
    def apply(review):
        assert review['state']=='SUCCEEDED',review
        result=run('CONFIRM',dict(review_id=review['job_id'],review_digest=review['result']['review_digest'],
                                  account_ref=engine.account_ref,execute_demo=True))
        return result
    def restart():
        nonlocal engine
        case.store.close()
        case.store=StateStore(case.path)
        engine=BotEngine(settings,case.x,case.store,case.limits)
        return SingleRunner(engine.plans,case.x,case.limits)
    snap=refresh()
    disabled=dict(trailing=None,break_even_after_target=None)
    follow=dict(activation_price='80500',distance_bps='100',min_step_bps='10')
    enabled=dict(disabled,trailing=follow)
    def export_review(review,stop,policy):
        directory=os.environ.get('AGENTRADER_PROTECTION_SNAPSHOT_DIR')
        if not directory:
            return
        payload=dict(symbol='BTCUSDT',basis=snap['positions'][0]['management']['protection_basis'],
                     draft=dict(policy,stop=stop,targets=case.plan['targets']))
        result=engine.perform(None,dict(action='ANALYZE_PROTECTION',payload=json.dumps(payload)))
        (Path(directory)/f'{scenario}-edit.json').write_text(json.dumps(dict(
            snapshot=snap,result=result,preview=review['result'])))
    start=len(case.x.calls)
    if scenario=='now':
        assert preview(snap,'MOVE_TO_ENTRY')['state']=='FAILED'
        case.x.prices['BTCUSDT']='80400'
        snap=refresh()
        review=preview(snap,'MOVE_TO_ENTRY')
        export_review(review,'ENTRY',disabled)
        assert len(case.x.calls)==start
        assert apply(review)['result']['state']=='STOP_MOVED'
        assert restart().manage(case.sid,True)['state']=='MANAGING'
        assert preview(refresh(),'MOVE_TO_ENTRY')['state']=='FAILED'
    elif scenario in ('multi','resize'):
        targets=[dict(price='81000',fraction='0.2'),dict(price='81200',fraction='0.3'),
                 dict(price='82000',fraction='0.5')]
        assert apply(preview(snap,'CHANGE_TARGETS',targets=targets))['result']['state']=='TARGETS_UPDATED'
        case.x.prices['BTCUSDT']='81001'
        assert restart().manage(case.sid,True)['state']=='TARGET_EXIT_SUBMITTED'
        snap=refresh()
        view=snap['positions'][0]['management']
        assert view['planned_targets']==['81200','82000']
        assert view['closed_quantity']=='0.0001'
        assert view['active_targets'][0]['fraction']=='0.33333334'
        assert apply(preview(snap,'MOVE_TO_ENTRY'))['result']['state']=='STOP_MOVED'
        snap=refresh()
        assert apply(preview(snap,'TIGHTEN_STOP',stop='80400'))['result']['state']=='STOP_MOVED'
        if scenario=='resize':
            case.x.prices['BTCUSDT']='81201'
            assert restart().manage(case.sid,True)['state']=='TARGET_EXIT_SUBMITTED'
            snap=refresh()
            assert snap['positions'][0]['management']['completed_targets']==2
            assert apply(preview(snap,'TIGHTEN_STOP',stop='80500'))['result']['state']=='STOP_MOVED'
            stop,=[a for a in case.x.algos.values() if a['algoStatus']=='NEW' and a['type']=='STOP_MARKET']
            assert stop['quantity']=='0.0004'
            return
        assert apply(preview(refresh(),**dict(disabled,break_even_after_target=1)))['result']['state']=='STOP_POLICY_UPDATED'
        case.x.prices['BTCUSDT']='81201'
        assert restart().manage(case.sid,True)['state']=='TARGET_EXIT_SUBMITTED'
        assert restart().manage(case.sid,True)['state']=='STOP_MOVED'
        assert refresh()['positions'][0]['management']['closed_quantity']=='0.0003'
        return
    elif scenario in ('after','remaining','late','partial','lost'):
        targets=[dict(price='81000',fraction='0.5'),dict(price='82000',fraction='0.5')]
        assert apply(preview(snap,'CHANGE_TARGETS',targets=targets))['result']['state']=='TARGETS_UPDATED'
        snap=refresh()
        assert preview(snap,**dict(disabled,break_even_after_target=2))['state']=='FAILED'
        assert apply(preview(snap,**dict(disabled,break_even_after_target=1)))['result']['state']=='STOP_POLICY_UPDATED'
        runner=restart()
        assert runner.manage(case.sid,True)['state']=='MANAGING'
        case.x.prices['BTCUSDT']='81001'
        assert runner.manage(case.sid,True)['state']=='TARGET_EXIT_SUBMITTED'
        assert restart().manage(case.sid,True)['state']=='STOP_MOVED'
        if scenario!='after':
            snap=refresh()
            view=snap['positions'][0]['management']
            assert view['completed_targets']==1 and view['closed_quantity']=='0.0003'
            assert view['active_targets']==[dict(price='82000',fraction='1')]
            before=len(case.x.calls)
            if scenario=='partial':
                cid=case.store.active_session(case.sid)['exits'][0]['params']['newClientOrderId']
                case.store.update(cid,'PARTIALLY_FILLED',json.loads(case.store.intent(cid)['response']))
                pending=engine.snapshot('BTCUSDT')
                assert 'protection_basis' not in pending['positions'][0]['management']
                assert preview(snap,'TIGHTEN_STOP',stop='80500')['state']=='FAILED'
                assert len(case.x.calls)==before
                if directory:=os.environ.get('AGENTRADER_PROTECTION_SNAPSHOT_DIR'):
                    (Path(directory)/'exit-pending.json').write_text(json.dumps(pending))
                return
            review=preview(snap,'TIGHTEN_STOP',stop='80500')
            assert review['result']['data']['quantity']=='0.0004',review
            if scenario=='late':
                case.x.get=lambda path,params=None: ([dict(r,positionAmt='0.0003') for r in read(path,params)]
                                                       if path.endswith('/positionRisk') else read(path,params))
                assert apply(review)['state']!='SUCCEEDED' and len(case.x.calls)==before
                return
            assert apply(review)['result']['state']=='STOP_MOVED'
            snap=refresh()
            revised=[dict(price='81200',fraction='0.5'),dict(price='82500',fraction='0.5')]
            if scenario=='lost':
                revised=[dict(price='81200',fraction='0.6'),dict(price='82500',fraction='0.4')]
            review=preview(snap,'CHANGE_TARGETS',targets=revised)
            assert [r['quantity'] for r in review['result']['data']['stages']]==['0.0002','0.0002']
            if scenario=='remaining' and (directory:=os.environ.get('AGENTRADER_PROTECTION_SNAPSHOT_DIR')):
                payload=dict(symbol='BTCUSDT',basis=review['result']['payload']['basis'],
                             draft=dict(disabled,stop='80500',targets=revised))
                result=engine.perform(None,dict(action='ANALYZE_PROTECTION',payload=json.dumps(payload)))
                (Path(directory)/'remaining-edit.json').write_text(json.dumps(dict(
                    snapshot=snap,result=result,target_preview=review['result'])))
            if scenario=='lost':
                send=case.x.request
                def lost(method,path,params):
                    send(method,path,params)
                    raise ExchangeError('lost',delivery_status='UNKNOWN')
                case.x.request=lost
                start=len(case.x.calls)
                assert apply(review)['state']!='SUCCEEDED'
                case.x.request=send
                assert restart().manage(case.sid,True)['state']=='TARGETS_UPDATED'
                assert [m for m,_,_ in case.x.calls[start:]]==['POST','DELETE']
            else:
                assert apply(review)['result']['state']=='TARGETS_UPDATED'
            runner=restart()
            assert runner.manage(case.sid,True)['state']=='MANAGING'
            assert refresh()['positions'][0]['management']['active_targets']==revised
            follow['activation_price']='81100'
            assert apply(preview(refresh(),**enabled))['result']['state']=='STOP_POLICY_UPDATED'
            case.x.prices['BTCUSDT']='81210'
            assert restart().manage(case.sid,True)['state']=='TARGET_EXIT_SUBMITTED'
            assert restart().manage(case.sid,True)['state']=='STOP_MOVED'
            assert restart().manage(case.sid,True)['state']=='MANAGING'
            exits=case.store.active_session(case.sid)['exits']
            assert [e['stage_index'] for e in exits]==[1,2]
            assert [e['params']['quantity'] for e in exits]==['0.0003','0.0002']
            active=[a for a in case.x.algos.values() if a['algoStatus']=='NEW']
            assert {a['triggerPrice'] for a in active}=={'80500','82500'}
            assert next(a for a in active if a['type']=='STOP_MARKET')['quantity']=='0.0002'
            assert refresh()['positions'][0]['management']['completed_targets']==2
            return
    else:
        assert preview(snap,**dict(enabled,trailing=dict(follow,min_step_bps='110')))['state']=='FAILED'
        review=preview(snap,**enabled)
        if scenario=='trail':
            export_review(review,review['result']['data']['old_stop'],enabled)
        assert review['state']=='SUCCEEDED',review
        if scenario=='changed':
            case.x.get=lambda path,params=None: ([dict(r,positionAmt='0.0006') for r in read(path,params)]
                                                   if path.endswith('/positionRisk') else read(path,params))
            assert apply(review)['state']!='SUCCEEDED' and len(case.x.calls)==start
            return
        other=preview(snap,**dict(enabled,trailing=dict(follow,distance_bps='120')))
        assert apply(review)['result']['state']=='STOP_POLICY_UPDATED'
        assert len(case.x.calls)==start
        if scenario=='stale':
            assert apply(other)['state']!='SUCCEEDED' and len(case.x.calls)==start
            return
        runner=restart()
        assert runner.manage(case.sid,True)['state']=='MANAGING'
        case.x.prices['BTCUSDT']='81000'
        assert runner.manage(case.sid,True)['state']=='STOP_MOVED'
        snap=refresh()
        assert snap['positions'][0]['management']['stop_policy']==enabled
        assert preview(snap,**dict(enabled,trailing=dict(follow,distance_bps='100.00')))['state']=='FAILED'
        assert preview(snap,**dict(enabled,trailing=dict(follow,activation_price='80400')))['state']=='FAILED'
        if directory:=os.environ.get('AGENTRADER_PROTECTION_SNAPSHOT_DIR'):
            (Path(directory)/'trail-reloaded.json').write_text(json.dumps(snap))
        assert apply(preview(snap,**dict(enabled,trailing=dict(follow,distance_bps='50'))))['result']['state']=='STOP_POLICY_UPDATED'
        runner=restart()
        assert runner.manage(case.sid,True)['state']=='STOP_MOVED'
        count=len(case.x.calls)
        assert apply(preview(refresh(),**disabled))['result']['state']=='STOP_POLICY_UPDATED'
        case.x.prices['BTCUSDT']='81500'
        assert restart().manage(case.sid,True)['state']=='MANAGING'
        assert len(case.x.calls)==count
    active=[a for a in case.x.algos.values() if a['algoStatus']=='NEW']
    stop,=[a for a in active if a['type']=='STOP_MARKET']
    assert float(stop['triggerPrice'])==(80595 if scenario=='trail' else 80000)
    assert float(stop['quantity'])==(0.0004 if scenario=='after' else 0.0007)
    assert len(active)==2 and any(a['type']=='TAKE_PROFIT_MARKET' for a in active)
    assert engine.plans.show(case.plan['plan_id'],1)['plan']==case.plan


def test_protection_analysis_binds_active_orders_and_never_writes(request, tmp_path):
    case, engine, settings, read = protection_case(request, tmp_path)
    original = case.x.get
    before = list(case.x.calls)
    snap = engine.snapshot('BTCUSDT')
    basis = snap['positions'][0]['management']['protection_basis']
    draft = dict(stop='79000', targets=[dict(price='82000', fraction='1')],
                 break_even_after_target=None, trailing=None)
    def analyze(d, key=basis):
        payload = dict(symbol='BTCUSDT', basis=key, draft=d)
        return engine.perform(None, dict(action='ANALYZE_PROTECTION', payload=json.dumps(payload)))
    from contextlib import nullcontext
    from agentrader.application.bot_inbox import BotInbox
    from agentrader.application.bot_worker import process_bot_once
    inbox = BotInbox(settings)
    inbox.initialize()
    job = dict(request_id='compare', action='ANALYZE_PROTECTION',
               payload=dict(symbol='BTCUSDT', basis=basis, draft=draft))
    queued = inbox.accept(job)
    assert inbox.claim(defer_background_reads=True) is None
    completed = process_bot_once(inbox, factory=lambda _: nullcontext(engine))
    assert completed['state'] == 'SUCCEEDED', completed
    result = completed['result']
    assert result['basis'] == basis and result['version'] == 2
    assert float(result['old_pnl']) == -1.12 and float(result['new_pnl']) == -0.7
    assert result['targets'][0]['quantity'] == '0.0007'
    assert result['executable'] is False
    with pytest.raises(ValueError, match='REVIEW_NOT_READY'):
        engine.confirm(inbox, dict(review_id=queued['job_id']), execute=True)
    assert case.service.show(case.plan['plan_id'], 1)['plan'] == case.plan
    from agentrader.application.protection_analysis import compare
    from agentrader.bot.order_rules import symbol_filters
    info = next(s for s in original('/fapi/v1/exchangeInfo')['symbols'] if s['symbol']=='BTCUSDT')
    short = compare(dict(case.plan, direction='SHORT'),
                    dict(positionAmt='-0.0007',entryPrice='80000',
                         management=dict(session_id=case.sid,protection_basis=basis, protections=[dict(type='STOP_MARKET',trigger='81600')])),
                    dict(draft,stop='80500',targets=[dict(price='78000',fraction='1')]),
                    '80000',symbol_filters(info, 'REDUCE'),snap['observed_at'])
    assert float(short['new_pnl']) == -0.35 and float(short['targets'][0]['pnl']) == 1.4
    for direction,amount,old,mark,target,expected in [
            ('SHORT','-0.0007','81600','79600','78000',80000),
            ('LONG','0.0007','78400','80400','82000',80000.1)]:
        moved=compare(dict(case.plan,direction=direction),
                      dict(positionAmt=amount,entryPrice='80000.000001',
                           management=dict(session_id=case.sid,protection_basis=basis,
                                           protections=[dict(type='STOP_MARKET',trigger=old)])),
                      dict(draft,stop='ENTRY',targets=[dict(price=target,fraction='1')]),
                      mark,symbol_filters(info,'REDUCE'),snap['observed_at'])
        assert float(moved['new_stop'])==expected
    assert analyze(draft, '0'*64)['error']
    for change in [dict(stop='81000'), dict(stop='79000.000001'), dict(break_even_after_target=1),
                   dict(targets=[dict(price='82000', fraction='0.5')]), dict(targets=[])]:
        assert analyze(draft | change)['error']
    multi = draft | dict(targets=[dict(price='81000',fraction='0.5'),dict(price='82000',fraction='0.5')],
                        break_even_after_target=1, trailing=dict(activation_price='80500',distance_bps='50',min_step_bps='10'))
    export = os.environ.get('AGENTRADER_PROTECTION_SNAPSHOT_DIR')
    if export:
        preview = engine.perform(inbox, dict(action='PREVIEW_CONTROL',job_id='preview-stop',payload=json.dumps(
            dict(kind='TIGHTEN_STOP',session_id=case.sid,close_position=False,basis=basis,stop=draft['stop']))))
        stop_only = analyze(dict(draft, targets=case.plan['targets']))
        target_only = analyze(dict(multi,stop='78400',break_even_after_target=None,trailing=None))
        target_preview = engine.perform(inbox,dict(action='PREVIEW_CONTROL',job_id='preview-target',payload=json.dumps(
            dict(kind='CHANGE_TARGETS',session_id=case.sid,close_position=False,basis=basis,targets=multi['targets']))))
        (Path(export) / 'protection-edit.json').write_text(json.dumps(dict(snapshot=snap,result=result,
                                                                          target_only=target_only,target_preview=target_preview,
                                                                          stop_only=stop_only,preview=preview)))
    engine = BotEngine(settings, case.x, case.store, case.limits)
    replay = BotInbox(settings).accept(job)
    assert replay['duplicate'] and replay['job_id'] == queued['job_id'] and replay['result'] == result
    assert analyze(draft)['basis'] == basis
    assert [float(t['quantity']) for t in analyze(multi)['targets']] == [0.0003,0.0004]
    assert analyze(multi | dict(trailing=dict(multi['trailing'],min_step_bps='60')))['error']
    position_reads = 0
    def changed(path, params=None):
        nonlocal position_reads
        rows = read(path, params)
        if path.endswith('/positionRisk'):
            position_reads += 1
            if position_reads > 1:
                return [dict(row, positionAmt='0.0006') for row in rows]
        return rows
    case.x.get = changed
    assert analyze(draft)['error']
    assert position_reads == 2
    assert analyze(draft)['error']
    case.x.get = lambda path, params=None: (dict(read(path, params), time=1)
                                            if path.endswith('/premiumIndex') else read(path, params))
    assert analyze(draft)['error']
    case.x.get = lambda path, params=None: [] if path.endswith('/openAlgoOrders') else read(path, params)
    assert analyze(draft)['error']
    assert case.x.calls == before


def test_position_management_requires_current_session_and_open_orders(request, tmp_path):
    case = setup_case(request, positions.PositionCommandTests)
    settings = WebSettings(application_database=tmp_path / 'app.db', execution_database=case.path,
                           market_database=tmp_path / 'market.db', owner=case.owner, token='a'*40,
                           bot_enabled=True)
    engine = BotEngine(settings, case.x, case.store, case.limits)
    monitor(engine, {})
    snap = engine.snapshot('BTCUSDT')
    position, = [p for p in snap['positions'] if float(p['positionAmt'])]
    view = position['management']
    assert len(snap['algo_orders']) == 2
    assert all(o['management']['role']=='CORE_PROTECTION' and not o['management']['cancel']
               for o in snap['algo_orders'])
    assert view['session_id'] == case.sid
    assert view['planned_stop'] == case.plan['stop']
    assert view['planned_targets'] == [target['price'] for target in case.plan['targets']]
    assert all(order['source'] == 'PAIRED' for order in view['protections'])
    assert {order['type'] for order in view['protections']} == {'STOP_MARKET', 'TAKE_PROFIT_MARKET'}
    export = os.environ.get('AGENTRADER_PROTECTION_SNAPSHOT_DIR')
    if export:
        (Path(export) / 'managed.json').write_text(json.dumps(snap), encoding='utf-8')
    original = case.x.get

    def changed(path, params=None):
        rows = original(path, params)
        return [] if path.endswith('/openAlgoOrders') else rows

    case.x.get = changed
    assert engine.snapshot('BTCUSDT')['positions'][0]['management']['protections'] == []

    def mixed(path, params=None):
        if path.endswith('/positionRisk'):
            return [dict(positionAmt='1', positionSide='BOTH', symbol='BTCUSDT'),
                    dict(positionAmt='-2', positionSide='BOTH', symbol='ETHUSDT')]
        if path.endswith('/symbolConfig'):
            assert not params
            return [dict(symbol='ETHUSDT', leverage=7, marginType='ISOLATED'),
                    dict(symbol='BTCUSDT', leverage=12, marginType='CROSSED')]
        if path.endswith('/accountConfig'):
            return dict(dualSidePosition=False)
        return original(path, params)

    case.x.get = mixed
    mixed_snapshot = engine.snapshot('BTCUSDT')
    btc, eth = mixed_snapshot['positions']
    assert btc['settings']['leverage'] == mixed_snapshot['settings']['leverage'] == 12
    assert eth['settings']['leverage'] == 7 and eth['settings']['margin'] == 'ISOLATED'
    assert 'management' not in btc and 'management' not in eth

    def ambiguous(path, params=None):
        if path.endswith('/positionRisk'):
            return original(path, params) * 2
        if path.endswith('/symbolConfig'):
            return mixed(path) * 2
        return mixed(path, params)

    case.x.get = ambiguous
    duplicate = engine.snapshot('BTCUSDT')
    assert duplicate['settings'] is None
    assert all('settings' not in p and 'management' not in p for p in duplicate['positions'])
    case.x.get = original
    engine.clock = lambda: time.time() + 31
    assert all('management' not in p for p in engine.snapshot('BTCUSDT')['positions'])


@pytest.mark.parametrize(('scenario', 'source', 'status', 'reason'), [
    ('listing', 'OPEN_LIST', 'UNVERIFIED', 'reduceOnly'),
    ('detail', 'DETAIL', 'UNVERIFIED', 'reduceOnly'),
    ('both', 'DETAIL_AND_OPEN_LIST', 'UNVERIFIED', 'çelişiyor'),
    ('missing_listing', 'OPEN_LIST', 'MISSING', 'açık listede bulunamadı'),
    ('missing_detail', 'DETAIL', 'MISSING', 'ayrıntısı bulunamadı'),
    ('stale', 'DETAIL', 'UNVERIFIED', 'eski'),
])
def test_worker_and_snapshot_keep_current_protection_failure(request, tmp_path, scenario, source, status, reason):
    case = setup_case(request, positions.PositionCommandTests)
    prepared = case.commands.prepare(native_request(case))
    result = case.commands.apply(prepared['command_id'], prepared['digest'], execute=True)
    assert result['state'] == 'APPLIED'
    cid = result['result']['client_algo_id']
    original = case.x.get
    settings = WebSettings(application_database=tmp_path / 'app.db', execution_database=case.path,
                           market_database=tmp_path / 'market.db', owner=case.owner, token='a'*40,
                           bot_enabled=True)
    engine = BotEngine(settings, case.x, case.store, case.limits)

    def session_snapshot():
        snapshot = engine.snapshot('BTCUSDT')
        session, = snapshot['sessions']
        return snapshot, session

    before = list(case.x.calls)
    case.x.algos[cid]['updateTime'] = 20
    monitor(engine, {})
    _, normal = session_snapshot()
    assert normal['runtime_health']['state'] == 'MANAGING'
    success_time = normal['runtime_health']['last_success_at']
    assert isinstance(success_time, float)

    def changed(path, params=None):
        if path.endswith('/algoOrder') and (params or {}).get('clientAlgoId') == cid:
            if scenario == 'missing_detail':
                raise ExchangeError('synthetic absent detail', code=-2013, delivery_status='READ_FAILED')
            raw = original(path, params)
            if scenario == 'detail':
                return raw | {'reduceOnly': 'false'}
            if scenario == 'stale':
                return raw | {'updateTime': 19}
            return raw
        raw = original(path, params)
        if path.endswith('/openAlgoOrders'):
            if scenario == 'missing_listing':
                return [row for row in raw if row['clientAlgoId'] != cid]
            if scenario in ('listing', 'both'):
                override = {'reduceOnly': 'false'} if scenario == 'listing' else {'algoStatus': 'CANCELED'}
                return [row | override if row['clientAlgoId'] == cid else row for row in raw]
        return raw

    case.x.get = changed
    monitor(engine, {})
    snapshot, session = session_snapshot()
    health = session['runtime_health']
    assert session['monitor_paused'] and snapshot['entry_halted']
    assert not any('management' in p for p in snapshot['positions'])
    assert health['state'] == 'SESSION_REVIEW_REQUIRED' and health['service_stopped']
    assert health['last_success_at'] == success_time
    assert health['diagnostic']['category'] == 'PROTECTION_EVIDENCE'
    leg, = health['close_status']
    protection = next(p for p in leg['local_protections'] if p['client_algo_id'] == cid)
    assert leg['broker_verified'] is None and leg['reservation_state'] == 'COMMITTED'
    assert leg['position_side'] == 'BOTH' and leg['blocker'] == 'PROTECTION_UNRESOLVED'
    assert protection['intent_state'] == protection['last_broker_record']['state'] == 'NEW'
    assert protection['evidence_source'] == source and protection['evidence_status'] == status
    assert reason in protection['evidence_reason']
    assert success_time <= protection['evidence_observed_at'] <= health['observed_at']
    if scenario in ('listing', 'both'):
        assert {row['source'] for row in protection['broker_observations']} == {'DETAIL', 'OPEN_LIST'}
    if scenario == 'stale':
        assert protection['broker_observations'][0]['broker_update_time_ms'] == 19
    position, = [p for p in snapshot['positions'] if p['symbol'] == 'BTCUSDT']
    assert position['positionAmt'] == '0.0007'
    assert case.x.calls == before

    # An opt-in export feeds the exact backend payload to the supported UI test.
    export = os.environ.get('AGENTRADER_PROTECTION_SNAPSHOT_DIR')
    if export and scenario in ('listing', 'detail'):
        (Path(export) / f'{scenario}.json').write_text(json.dumps(snapshot), encoding='utf-8')

    payload = {'kind': 'RESUME_MONITOR', 'session_id': case.sid}
    with pytest.raises(ProtectionEvidenceError):
        engine._confirm_control(payload, MutationDeadline(time.time() + 15))
    blocked, pending = session_snapshot()
    assert pending['monitor_paused'] and blocked['entry_halted']
    assert pending['runtime_health']['last_success_at'] == success_time
    assert case.runner.book.state(case.sid) == 'COMMITTED'
    assert case.x.calls == before
    case.x.get = original
    case.x.algos[cid]['updateTime'] = 30
    resumed = engine._confirm_control(payload, MutationDeadline(time.time() + 15))
    assert resumed['state'] == 'MONITOR_RESUMED' and not resumed['order_sent']
    monitor(engine, {})
    after, recovered = session_snapshot()
    current, = [p for p in after['positions'] if p['symbol'] == 'BTCUSDT']
    assert current['positionAmt'] == position['positionAmt']
    assert recovered['runtime_health']['state'] == 'MANAGING'
    assert recovered['runtime_health']['last_success_at'] > success_time
    assert not recovered['monitor_paused']
    assert case.x.calls == before and case.runner.book.state(case.sid) == 'COMMITTED'


@pytest.mark.parametrize('strategy', ['GRID', 'NEUTRAL'])
def test_shared_close_status_carries_protection_reason(request, strategy):
    if strategy == 'NEUTRAL':
        case, sid = close_all_case(request, strategy)
    else:
        case = setup_case(request, grid.GridRunnerTests)
        sid = case.start()
        case.x.fill(case.cell(0, 'OPEN'), '.0001')
        case.runner.manage(sid, True)
        market_limit(case.x, str(case.x.amount * 2), '.01')
        case.runner.stop(sid, close_position=True, execute=True)
    original = case.x.get
    before = list(case.x.calls)
    healthy = case.runner.manage(sid, False)['close_status']
    stop = next(row for leg in healthy for row in leg['broker_verified']['protections']
                if row['type'] == 'STOP_MARKET' and row['state'] == 'NEW')
    cid = stop['client_algo_id']

    def conflicting_listing(path, params=None):
        data = original(path, params)
        if path.endswith('/openAlgoOrders'):
            return [row | {'triggerPrice': '1'} if row['clientAlgoId'] == cid else row for row in data]
        return data

    case.x.get = conflicting_listing
    legs = case.runner.manage(sid, False)['close_status']
    leg = next(leg for leg in legs if any(p['client_algo_id'] == cid for p in leg['local_protections']))
    local = next(p for p in leg['local_protections'] if p['client_algo_id'] == cid)
    assert local['evidence_status'] == 'UNVERIFIED' and local['evidence_source'] == 'OPEN_LIST'
    assert 'triggerPrice' in local['evidence_reason']
    assert all(p['client_algo_id'] != cid for p in leg['broker_verified']['protections'])
    assert leg['reservation_state'] == 'COMMITTED' and case.x.calls == before
