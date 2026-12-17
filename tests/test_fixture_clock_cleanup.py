"""Shared unittest cases also support the explicit pytest fixture lifecycle."""
import time
from unittest.mock import patch
import pytest
import test_multi_session
import test_neutral
import test_grid_runner
import test_v2_runner
from helpers.clock import stable_wall_clock


def test_synthetic_clock_ignores_wall_rollback_but_preserves_elapsed_time():
    from agentrader.bot import plans
    from datetime import timezone

    elapsed = 4090.06
    with patch('time.time', return_value=10000) as host:
        with stable_wall_clock(elapsed=lambda: elapsed):
            host.return_value -= 1
            elapsed += 12
            assert time.time() == 10012
            assert plans.datetime.now(timezone.utc).timestamp() == 10012
        assert time.time() == 9999


def test_transport_budget_clock_does_not_rebase_broker_time():
    with patch('time.monotonic', return_value=4000) as elapsed, stable_wall_clock():
        start = time.time()
        with patch('time.monotonic', return_value=100):
            elapsed.return_value += 2
            assert time.time() == start + 2
            assert time.monotonic() == 100


def test_clock_is_bound_at_construction_and_explicit_clocks_win(request):
    from agentrader.application.bot_engine import BotEngine
    from agentrader.application.bot_inbox import BotInbox
    from agentrader.bot.reservations import ReservationBook

    case = test_multi_session.MultiSessionTests()
    request.addfinalizer(case.doCleanups)
    case.setUp()
    settings = case._web_settings()
    with patch('time.time', return_value=12345):
        engine = BotEngine(settings, case.x, case.store, case.limits)
        book = ReservationBook(case.store, engine.account_ref)
        inbox = BotInbox(settings)
        explicit = lambda: 54321
        overrides = [BotEngine(settings, case.x, case.store, case.limits, explicit),
                     ReservationBook(case.store, engine.account_ref, explicit), BotInbox(settings, explicit)]
    assert [obj.clock() for obj in (engine, book, inbox)] == [12345] * 3
    assert [obj.clock() for obj in overrides] == [54321] * 3


@pytest.mark.parametrize('case_type', [test_multi_session.MultiSessionTests, test_neutral.NeutralTests,
                                      test_grid_runner.GridRunnerTests, test_v2_runner.V2RunnerTests])
def test_manual_teardown_restores_the_process_clock(case_type):
    original = time.time
    case = case_type()
    case.setUp()
    case.tearDown()
    assert time.time is original

