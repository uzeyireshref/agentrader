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
from protection_cases import close_all_case, market_limit, native_request, positions, setup_case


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
