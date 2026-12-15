"""Temporal authority of a durable broker protection review."""
from contextlib import closing
import json
import sqlite3
import time

import pytest

from agentrader.application.bot_engine import BotEngine
from agentrader.application.bot_inbox import BotError
from agentrader.application.bot_worker import monitor
from agentrader.application.settings import WebSettings
from agentrader.bot.single_recovery import ProtectionEvidenceError
from agentrader.shared.mutation_deadline import MutationDeadline
from agentrader.shared.state import StateStore
import protection_cases as fixtures
import test_grid_runner as grid


class Timeline:
    def __init__(self, request, tmp_path):
        self.case = case = fixtures.setup_case(request, fixtures.positions.PositionCommandTests)
        review = case.commands.prepare(fixtures.native_request(case))
        created = case.commands.apply(review['command_id'], review['digest'], execute=True)
        assert created['state'] == 'APPLIED'
        self.cid = created['result']['client_algo_id']
        self.order = case.x.algos[self.cid]
        self.initial = self.order | {'updateTime': int(time.time()*1000) - 1000}
        case.store.update(self.cid, 'NEW', self.initial)
        self.start_ms = self.initial['updateTime']
        self.raw_get = case.x.get
        self.calls = list(case.x.calls)
        self.settings = WebSettings(application_database=tmp_path/'app.db', execution_database=case.path,
            market_database=tmp_path/'market.db', owner=case.owner, token='d'*40, bot_enabled=True)
        self.engine = BotEngine(self.settings,case.x,case.store,case.limits)
        self.views(0,0)
        monitor(self.engine,{})
        self.success = self.snapshot()['runtime_health']['last_success_at']

    def views(self, detail_ms, listing_ms, *, conflict=None):
        def source(offset, name):
            snapshot = self.initial.copy()
            if offset is None:
                snapshot.pop('updateTime')
            else:
                snapshot['updateTime'] = self.start_ms + offset
            if conflict == name:
                snapshot['reduceOnly'] = False
            return snapshot

        detail, listing = source(detail_ms,'DETAIL'), source(listing_ms,'OPEN_LIST')

        def get(path,params=None):
            result = self.raw_get(path,params)
            if path == '/fapi/v1/algoOrder' and (params or {}).get('clientAlgoId') == self.cid:
                return detail.copy()
            if path == '/fapi/v1/openAlgoOrders':
                return [listing.copy() if row['clientAlgoId'] == self.cid else row for row in result]
            return result

        self.case.x.get = get

    def snapshot(self):
        session, = self.engine.snapshot('BTCUSDT')['sessions']
        return session

    def resume(self):
        return self.engine._confirm_control({'kind':'RESUME_MONITOR','session_id':self.case.sid},
                                            MutationDeadline(time.time()+20))

    def assert_resumed(self):
        result = self.resume()
        assert result['state'] == 'MONITOR_RESUMED' and not result['order_sent']
        assert result['entry_halt_cleared'] and not self.case.store.halt_reason()
        assert not self.snapshot()['monitor_paused']
        self.assert_finance()

    def paused(self):
        session = self.snapshot()
        health = session['runtime_health']
        assert session['monitor_paused'] and self.case.store.halt_reason()
        assert health['state'] == 'SESSION_REVIEW_REQUIRED' and health['last_success_at'] == self.success
        row, = [order for leg in health['close_status'] for order in leg['local_protections']
                if order['client_algo_id'] == self.cid]
        assert 'reduceOnly' in row['evidence_reason'] and row['intent_state'] == 'NEW'
        assert row['evidence_status'] == 'UNVERIFIED'
        return row

    def assert_finance(self):
        case = self.case
        assert case.x.calls == self.calls and str(case.x.amounts['BTCUSDT']) == '0.0007'
        assert case.store.db.execute('SELECT state FROM risk_reservations WHERE reservation_id=?',
                                     (case.sid,)).fetchone()[0] == 'COMMITTED'


@pytest.mark.parametrize('source', ['DETAIL','OPEN_LIST'])
def test_scoped_recovery_ordering(request,tmp_path,source):
    t = Timeline(request,tmp_path)
    t.views(200 if source=='DETAIL' else 0,200 if source=='OPEN_LIST' else 0,conflict=source)
    monitor(t.engine,{})
    initial = t.paused()
    assert initial['evidence_source'] == source
    if source == 'DETAIL':
        t.case.store.close()
        t.case.store = StateStore(t.case.path)
        t.engine = BotEngine(t.settings,t.case.x,t.case.store,t.case.limits)

    for times in ((100,100),(200,200),(300,100),(100,300),(300,None)):
        t.views(*times)
        with pytest.raises(ProtectionEvidenceError, match='kayıtlı koruma çelişkisinden'):
            t.resume()
        assert t.paused() == initial
    t.views(300,300)
    t.assert_resumed()
    monitor(t.engine,{})
    assert t.snapshot()['runtime_health']['state'] == 'MANAGING'
    monitor(t.engine,{})  # The same resolved broker revision remains valid.
    assert t.snapshot()['runtime_health']['state'] == 'MANAGING'
    t.views(100,100)
    with pytest.raises(ProtectionEvidenceError):
        t.resume()
    t.assert_finance()


def test_new_conflict_seen_while_recovering_advances_saved_boundary(request,tmp_path):
    t = Timeline(request,tmp_path)
    t.views(0,200,conflict='OPEN_LIST')
    monitor(t.engine,{})
    t.views(400,0,conflict='DETAIL')
    with pytest.raises(ProtectionEvidenceError, match='reduceOnly'):
        t.resume()
    assert t.paused()['evidence_source'] == 'DETAIL'
    t.views(300,300)
    with pytest.raises(ProtectionEvidenceError, match='kayıtlı koruma çelişkisinden'):
        t.resume()
    assert t.paused()['broker_observations'][0]['broker_update_time_ms'] == t.start_ms + 400
    t.views(500,500)
    t.assert_resumed()


def test_recovery_cannot_commit_over_replaced_review(request,tmp_path,monkeypatch):
    from agentrader.shared import runtime
    t = Timeline(request,tmp_path)
    t.views(0,200,conflict='OPEN_LIST')
    monitor(t.engine,{})
    t.views(300,300)
    original_monitor = runtime.monitor_session

    def intervening_review(*args, **kwargs):
        from agentrader.bot.native_trailing import session_proposals
        from agentrader.bot.single_evidence import SingleProtectionEvidence
        from agentrader.bot.close_status import unresolved_closes

        baseline = next(original_monitor(*args,**kwargs))
        t.views(300, 400, conflict='OPEN_LIST')
        with closing(StateStore(t.case.path)) as concurrent:
            session = concurrent.active_session(t.case.sid)
            proposal, = session_proposals(concurrent, session, session['account_ref'], t.case.owner)
            journal = SingleProtectionEvidence(concurrent, session)
            detail = t.case.x.get('/fapi/v1/algoOrder', {'clientAlgoId': t.cid})
            listed = t.case.x.get('/fapi/v1/openAlgoOrders')
            with pytest.raises(ProtectionEvidenceError) as conflict:
                journal.observe(proposal, detail, listed)
            report = dict(state='SESSION_REVIEW_REQUIRED', service_stopped=True,
                          diagnostic={'category': 'PROTECTION_EVIDENCE'})
            report['close_status'] = unresolved_closes(
                concurrent, session, session['account_ref'], t.case.owner, failure=conflict.value,
            )
            concurrent.runtime_health(t.case.sid, report, time.time())
        yield baseline

    monkeypatch.setattr(runtime,'monitor_session',intervening_review)
    with pytest.raises(BotError,match='MONITOR_RECONCILIATION_REQUIRED'):
        t.resume()
    t.paused()
    t.assert_finance()


def test_preexisting_review_survives_sqlite_backup(request,tmp_path):
    t = Timeline(request,tmp_path)
    t.views(200,0,conflict='DETAIL')
    monitor(t.engine,{})
    legacy = t.snapshot()['runtime_health']
    legacy.pop('protection_conflicts')
    for leg in legacy['close_status']:
        for protection in leg['local_protections']:
            for observation in protection.get('broker_observations', []):
                observation.pop('scope_matches')
    with t.case.store.db:
        t.case.store.db.execute('UPDATE control SET value=? WHERE name=?',
                               (json.dumps(legacy),'runtime_health:'+t.case.sid))
    restored = tmp_path/'restored.sqlite3'
    with closing(sqlite3.connect(restored)) as db:
        t.case.store.db.backup(db)
    t.case.store.close()
    t.case.store = StateStore(restored)
    t.engine = BotEngine(t.settings,t.case.x,t.case.store,t.case.limits)
    t.views(100,100)
    with pytest.raises(ProtectionEvidenceError,match='kayıtlı koruma çelişkisinden'):
        t.resume()
    t.paused()
    t.views(300,300)
    t.assert_resumed()


@pytest.mark.parametrize('strategy', ['GRID','NEUTRAL'])
def test_shared_close_view_uses_same_persistent_ordering(request,strategy):
    if strategy == 'NEUTRAL':
        case,sid = fixtures.close_all_case(request,strategy)
    else:
        case = fixtures.setup_case(request,grid.GridRunnerTests)
        sid = case.start()
        case.x.fill(case.cell(0,'OPEN'),'.0001')
        case.runner.manage(sid,True)
        fixtures.market_limit(case.x,str(case.x.amount*2),'.01')
        case.runner.stop(sid,close_position=True,execute=True)
    before = list(case.x.calls)
    initial = case.runner.manage(sid,False)
    stop = next(row for leg in initial['close_status'] for row in leg['broker_verified']['protections']
                if row['type']=='STOP_MARKET' and row['state']=='NEW')
    cid = stop['client_algo_id']
    original = case.x.get
    timestamp = int(time.time()*1000)-1000

    def views(offset, conflict=False):
        def read(path,params=None):
            raw = original(path,params)
            if path.endswith('/openAlgoOrders'):
                change = {'updateTime':timestamp+offset}
                if conflict:
                    change['triggerPrice'] = '1'
                return [row | change if row['clientAlgoId']==cid else row for row in raw]
            if path.endswith('/algoOrder') and (params or {}).get('clientAlgoId')==cid:
                # NEUTRAL journals each detail read. Keep that acknowledged
                # revision earlier than the independently newer list conflict.
                return raw | {'updateTime':timestamp+(0 if conflict else offset)}
            return raw
        case.x.get = read

    views(200,True)
    case.store.runtime_health(sid,case.runner.manage(sid,False),time.time())
    views(100)
    legs = case.runner.manage(sid,False)['close_status']
    unresolved = next(row for leg in legs for row in leg['local_protections'] if row['client_algo_id']==cid)
    assert unresolved['temporal_rejection'] and unresolved['evidence_status']=='UNVERIFIED'
    assert not any(row['client_algo_id']==cid for leg in legs for row in leg['broker_verified']['protections'])
    views(300)
    legs = case.runner.manage(sid,False)['close_status']
    assert any(row['client_algo_id']==cid for leg in legs for row in leg['broker_verified']['protections'])
    assert case.x.calls==before
