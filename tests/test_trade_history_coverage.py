"""Bounded trade-history review across monitor, restart and read-only status."""
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from agentrader.application.bot_worker import monitor
from agentrader.application.queries import execution_status
from agentrader.bot.history import TradeHistoryCoverage
from agentrader.shared.records import canonical, digest
from agentrader.bot.plans import PlanService
from agentrader.bot.single_runner import SingleRunner
from agentrader.shared.runtime import supervise_session
from agentrader.shared.state import StateStore
import test_position_commands

DAY_MS = 86_400_000


@pytest.fixture
def position():
    fixture = test_position_commands.PositionCommandTests()
    fixture.setUp()
    try:
        yield fixture
    finally:
        fixture.tearDown()


def checkpoint(case):
    return tuple(case.store.db.execute(
        'SELECT body,digest FROM session_trade_checkpoints WHERE session_id=?', (case.sid,)
    ).fetchone())


def begin_history(case, clock):
    case.x.supports_trade_cursor = True
    assert case.runner.manage(case.sid, execute=True)['state'] == 'MANAGING'
    clock[0] += 3 * DAY_MS
    assert case.runner.manage(case.sid, execute=True)['state'] == 'MANAGING'
    return checkpoint(case)


def restart(case):
    case.store.close()
    case.store = StateStore(case.path)
    case.service = PlanService(case.store, case.owner)
    case.runner = SingleRunner(case.service, case.x, case.limits)


@pytest.mark.parametrize('offset', [1, 0, -1], ids=['inside', 'inclusive-boundary', 'outside'])
def test_native_stop_history_boundary(position, offset):
    case = position
    original_session = case.store.active_session(case.sid)
    clock = [original_session['started_ms'] + 5000]
    with patch('time.time', side_effect=lambda: clock[0] / 1000):
        prior = begin_history(case, clock)
        clock[0] += 4 * DAY_MS
        _, fill = case.native_stop_fill()
        fill['time'] = clock[0] - 6 * DAY_MS + offset
        assert case.x.amounts['BTCUSDT'] == 0
        mutations = list(case.x.calls)
        if offset >= 0:
            assert case.runner.manage(case.sid, execute=True)['state'] == 'CLOSED'
            assert case.runner.book.state(case.sid) == 'RELEASED'
            assert checkpoint(case) != prior
            closed, = case.store.sessions(False)
            assert closed['closed_trade_proof']['trades'][str(fill['id'])] == digest(fill)
            assert [method for method, _, _ in case.x.calls[len(mutations):]] == ['DELETE']
        else:
            emitted = []
            with pytest.raises(TradeHistoryCoverage):
                supervise_session(case.runner, case.sid, execute=True, emit=emitted.append)
            assert [r['state'] for r in emitted] == ['SESSION_REVIEW_REQUIRED']
            restart(case)
            case.x.mutation_sequence = len(mutations)
            engine = SimpleNamespace(x=case.x, store=case.store, plans=case.service,
                                     limits=case.limits, owned_session=case.runner._session)
            monitor(engine, {})
            saved = case.store.db.execute('SELECT value FROM control WHERE name=?',
                                          ('bot_monitor_paused:' + case.sid,)).fetchone()
            assert json.loads(saved[0])['reason'] == 'RECONCILIATION_REQUIRED'
            assert case.runner.book.state(case.sid) == 'COMMITTED'
            assert checkpoint(case) == prior
            assert 'closed_trade_proof' not in case.store.active_session(case.sid)
            assert case.x.calls == mutations

            with patch('agentrader.shared.config.Config.load', side_effect=AssertionError('credential access')), \
                 patch.object(case.x, 'get', side_effect=AssertionError('broker read')), \
                 patch.object(case.x, 'request', side_effect=AssertionError('broker mutation')):
                store_before = case.store.db.total_changes
                status = execution_status(case.path, case.owner, clock=lambda: clock[0] / 1000)
                foreign = execution_status(case.path, 'local:foreign')
                assert case.store.db.total_changes == store_before
            item, = status['active_sessions']
            assert item['session_id'] == case.sid
            assert foreign['active_sessions'] == []
            assert item['trade_history_review'] == dict(
                category='TRADE_HISTORY_COVERAGE', code='TRADE_BEFORE_WINDOW',
                window_start_ms=clock[0] - 6 * DAY_MS, window_end_ms=clock[0],
                checkpoint_covered_through_ms=json.loads(prior[0])['covered_through_ms'],
                checkpoint_digest=prior[1], affected_session_id=case.sid, account_ref=original_session['account_ref'],
                plan_digest=original_session['plan_ref']['digest'], reservation_state='COMMITTED',
                observation='LOCAL_ONLY', broker_evidence_verified=False,
                next_review='VERIFY_ACCOUNT_ORDER_CHILD_AND_COMPLETE_FILL_HISTORY')


def test_checkpoint_gap_reports_without_a_history_read(position):
    case = position
    clock = [case.store.active_session(case.sid)['started_ms'] + 5000]
    with patch('time.time', side_effect=lambda: clock[0] / 1000):
        body, _ = begin_history(case, clock)
        old = json.loads(body)
        old['covered_through_ms'] -= 3 * DAY_MS
        with case.store.db:
            case.store.db.execute('UPDATE session_trade_checkpoints SET body=?,digest=? WHERE session_id=?',
                                  (canonical(old), digest(old), case.sid))
        prior = checkpoint(case)
        clock[0] += 4 * DAY_MS
        restart(case)
        read = Mock(wraps=case.x.get)
        before = list(case.x.calls)
        with patch.object(case.x, 'get', read), pytest.raises(TradeHistoryCoverage) as failure:
            case.runner.manage(case.sid, execute=True)
        assert failure.value.diagnostic['code'] == 'CHECKPOINT_COVERAGE_GAP'
        assert failure.value.diagnostic['checkpoint_digest'] == prior[1]
        assert not any(args[0][0] == '/fapi/v1/userTrades' for args in read.call_args_list)
        assert case.x.calls == before
        assert case.runner.book.state(case.sid) == 'COMMITTED'
        assert checkpoint(case) == prior
