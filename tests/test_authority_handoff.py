import time
from types import SimpleNamespace

import pytest
import test_bot_terminal as terminal
import test_neutral as neutral
from agentrader.application.bot_engine import BotEngine
from agentrader.application.bot_worker import process_bot_once
from agentrader.bot.neutral_runner import NeutralGridRunner
from agentrader.shared.mutation_deadline import MutationDeadline, monitor_entry_window


@pytest.mark.parametrize('expired', [False, True])
def test_first_send_uses_review_and_fresh_monitor(expired, monkeypatch):
    case = terminal.BotTerminalTests()
    case.setUp()
    try:
        case.x = neutral.NeutralExchange()
        case.engine = BotEngine(case.settings, case.x, case.store, neutral.neutral_limits())
        draft = dict(symbol='BTCUSDT', kind='NEUTRAL', entry='80000', stop='76000',
                     grid=dict(lower='78000', upper='82000', intervals='4', upperStop='84000',
                               spacing='ARITHMETIC', sizing='NOTIONAL', budget='300', longPercent='50'),
                     execution=dict(leverage='20', margin='CROSSED', positionMode='hedge',
                                    condition='IMMEDIATE', driftBps='50', trigger='80000'))
        case.job('PREVIEW_PLAN', {'draft': draft})
        review = case.process()
        assert review['state'] == 'SUCCEEDED', review
        case.consent(review)
        old = MutationDeadline.from_duration(6)
        ready = SimpleNamespace(admit=lambda *a, **kw: old)
        answer = process_bot_once(case.inbox, execute=True, factory=case.factory, readiness=ready)
        assert answer['state'] == 'SUCCEEDED', answer
        sid = answer['result']['session_id']
        session = case.store.active_session(sid)
        row = case.engine.plans.show(session['plan_ref']['plan_id'], 1)
        assert row['approval_until'] > old.expires_at + 10
        assert not case.x.orders
        target = row['approval_until'] if expired else old.expires_at
        time.sleep(max(0, target - time.time()) + 0.1)
        assert old.remaining() <= 0
        runner = NeutralGridRunner(case.engine.plans, case.x, case.engine.limits)
        with monitor_entry_window(MutationDeadline.from_duration(30)):
            outcome = runner.manage(sid, True)
        assert len(case.x.orders) == (0 if expired else 1), outcome
        if expired:
            assert not case.x.calls
            assert not case.store.intents()
        else:
            order, = case.x.orders.values()
            assert (order['type'], order['status'], order['executedQty']) == ('LIMIT', 'NEW', '0')
            assert case.store.intent(order['clientOrderId'])['state'] == 'NEW'
            assert not any(case.x.legs.values())
    finally:
        case.tearDown()
        case.doCleanups()
