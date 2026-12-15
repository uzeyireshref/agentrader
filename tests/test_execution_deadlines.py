"""Expiry at durable authority and transport boundaries, with no exchange I/O."""
from contextlib import closing, contextmanager
import io
import unittest
from unittest.mock import Mock, patch

import test_bot_terminal as terminal
import test_chart_approval as chart
import test_cancel_timers as timers
import test_grid_runner as grid
import test_shared_rate_ws as ws
from agentrader.application import bot_engine
from agentrader.bot import cancel_timers
from agentrader.bot.account_runtime import compile_plan
from agentrader.shared.errors import ExchangeError
from agentrader.shared.mutation_deadline import MutationDeadline, send_mutation


class ExecutionDeadlineTests(unittest.TestCase):
    @contextmanager
    def fixture(self, case):
        fixture = case()
        fixture.setUp()
        try:
            yield fixture
        finally:
            try:
                fixture.tearDown()
            finally:
                fixture.doCleanups()

    def test_review_expiring_during_preflight_cannot_authorize(self):
        with self.fixture(terminal.BotTerminalTests) as f:
            draft, _ = f.plan_fixture()
            f.job('PREVIEW_PLAN_AUTHORIZATION', {'draft': draft})
            preview = f.process()
            review = preview['result']
            f.consent(preview)
            now = [review['expires_at'] - .1]
            f.engine.clock = lambda: now[0]
            plan_id = review['payload']['plan_id']
            before = tuple(f.store.db.execute(
                'SELECT state, token_hash FROM plan_versions WHERE plan_id=?', (plan_id,)
            ).fetchone())
            def compile_then_expire(*args):
                result = compile_plan(*args)
                now[0] = review['expires_at']
                return result

            with patch('agentrader.application.bot_engine.compile_plan', side_effect=compile_then_expire):
                result = f.process(True)
            self.assertEqual(result['error_code'], 'REVIEW_EXPIRED_OR_RISK_CHANGED')
            self.assertEqual(tuple(f.store.db.execute(
                'SELECT state, token_hash FROM plan_versions WHERE plan_id=?', (plan_id,)
            ).fetchone()), before)
            self.assertEqual(f.store.db.execute('SELECT count(*) FROM plan_slots').fetchone()[0], 0)
            self.assertEqual(f.x.calls, [])

    def test_restarted_worker_cannot_confirm_stale_review_with_rolled_back_wall(self):
        from agentrader.shared.state import StateStore

        with self.fixture(terminal.BotTerminalTests) as f:
            with patch('agentrader.shared.mutation_deadline.continuous_time', return_value=50.0):
                preview=f.preview()
                f.consent(preview)
            with closing(StateStore(f.settings.execution_database)) as store:
                f.engine=bot_engine.BotEngine(f.settings,f.x,store,f.engine.limits)
                f.engine.clock=lambda:preview['result']['expires_at']-60
                with patch('agentrader.shared.mutation_deadline.continuous_time', return_value=110.0):
                    result=f.process(True)
                self.assertEqual(result['error_code'],'REVIEW_EXPIRED_OR_RISK_CHANGED')
                self.assertEqual(store.db.execute('SELECT state FROM exchange_commands').fetchone()[0],'PREPARED')
                self.assertEqual(store.intents(),[])
                self.assertEqual(f.x.calls,[])

    def test_chart_worker_expires_queued_consent_before_contacting_exchange(self):
        from agentrader.integration.chart_approval import ApprovalInbox
        from agentrader.shared.mutation_deadline import continuous_time

        with self.fixture(chart.ChartApprovalTests) as f:
            start=continuous_time()
            with patch('agentrader.shared.mutation_deadline.continuous_time', return_value=start):
                f.inbox.accept(f.plan_id,f.command)
            f.inbox=ApprovalInbox(f.settings,clock=f.clock)
            with patch('agentrader.shared.mutation_deadline.continuous_time', return_value=start+60):
                self.assertIsNone(f.process())
                self.assertEqual(f.inbox.show(f.command['request_id'])['state'],'EXPIRED')
            self.assertEqual(f.inbox.show(f.command['request_id'])['state'],'EXPIRED')
            self.assertEqual(f.f.store.db.execute('SELECT state FROM plan_versions').fetchone()[0],'PENDING_APPROVAL')
            self.assertEqual(f.f.x.calls,[])

    def test_restarted_timer_does_not_renew_a_countdown_that_has_elapsed(self):
        from agentrader.bot.exchange_commands import ExchangeCommands
        from agentrader.shared.state import StateStore

        with self.fixture(timers.CancelTimerTests) as f:
            with patch('agentrader.shared.mutation_deadline.continuous_time', return_value=50.0):
                _, _, timer_id=f.arm()
            f.store.close()
            f.store=StateStore(f.path)
            f.commands=ExchangeCommands(f.x,f.store,f.owner)
            _,body=cancel_timers.load(f.commands,timer_id)
            f.advance(2)
            with patch('agentrader.shared.mutation_deadline.continuous_time', return_value=56.0):
                result=cancel_timers.tick(f.commands,timer_id,body['source_digest'],execute=True)
            self.assertEqual(result['worker_state'],'DEADLINE_PASSED')
            self.assertTrue(result['timer']['deadline_may_have_passed'])
            self.assertEqual(len(f.posts()),1)
            self.assertEqual(f.store.db.execute('SELECT count(*) FROM cancel_timer_attempts').fetchone()[0],1)
            self.assertTrue(result['timer']['new_entries_blocked'])

    def test_timer_expiring_after_durable_claim_does_not_rearm(self):
        for delay, expected_calls in ((.49, 2), (.50, 1), (.51, 1)):
            with self.subTest(delay=delay), self.fixture(timers.CancelTimerTests) as f:
                _, _, timer_id = f.arm()
                _, body = cancel_timers.load(f.commands, timer_id)
                row, _ = cancel_timers.load(f.commands, timer_id)
                f.clock[0] = (row['last_attempt_ms'] + 5500) / 1000
                transaction = cancel_timers.transaction

                boundary = row['last_attempt_ms'] + 5500 + round(delay * 1000)

                @contextmanager
                def commit_then_wait(store):
                    with transaction(store) as db:
                        yield db
                    f.clock[0] = max(f.clock[0], boundary / 1000)

                with patch.object(cancel_timers, 'transaction', commit_then_wait):
                    result = cancel_timers.tick(f.commands, timer_id, body['source_digest'], execute=True)
                self.assertEqual(len(f.posts()), expected_calls, result)
                if expected_calls == 1:
                    self.assertEqual(result['worker_state'], 'STOPPED_UNCERTAIN')
                    self.assertTrue(result['timer']['new_entries_blocked'])
                    attempt = f.store.db.execute(
                        'SELECT state FROM cancel_timer_attempts WHERE timer_id=? AND seq=2', (timer_id,)
                    ).fetchone()
                    self.assertEqual(attempt['state'], 'NOT_SENT')

    def test_review_expiring_while_taking_writer_lock_rolls_back_consent(self):
        with self.fixture(terminal.BotTerminalTests) as f:
            draft, _ = f.plan_fixture()
            f.job('PREVIEW_PLAN_AUTHORIZATION', {'draft': draft})
            preview = f.process()
            f.consent(preview)
            expires_at = preview['result']['expires_at']
            now = [expires_at - .1]
            f.engine.clock = lambda: now[0]
            original = bot_engine.transaction

            @contextmanager
            def wait_for_writer(store):
                with original(store) as db:
                    now[0] = expires_at
                    yield db

            with patch.object(bot_engine, 'transaction', wait_for_writer):
                self.assertEqual(f.process(True)['error_code'], 'REVIEW_EXPIRED_OR_RISK_CHANGED')
            self.assertEqual(f.store.db.execute('SELECT state FROM plan_versions').fetchone()[0], 'PENDING_APPROVAL')
            self.assertEqual(f.store.db.execute('SELECT count(*) FROM plan_slots').fetchone()[0], 0)

    def test_rest_governor_wait_enforces_boundary_after_signing(self):
        with self.fixture(ws.WsOrderTests) as f:
            rest = f.exchange('rest')
            wall = [100.0]
            for offset in (-.001, 0, .001):
                with self.subTest(offset=offset):
                    wall[0] = 100.0
                    guard = MutationDeadline(101.0, lambda: wall[0])
                    rest.opener.reset_mock()
                    rest.opener.open.return_value = io.BytesIO(b'{}')
                    with patch('agentrader.shared.rate_budget.reserve', side_effect=lambda *_: wall.__setitem__(0, 101.0 + offset)):
                        if offset < 0:
                            self.assertEqual(send_mutation(rest, 'POST', '/fapi/v1/order', f.params, guard), {})
                            rest.opener.open.assert_called_once()
                        else:
                            with self.assertRaises(ExchangeError) as caught:
                                send_mutation(rest, 'POST', '/fapi/v1/order', f.params, guard)
                            self.assertEqual(caught.exception.delivery_status, 'NOT_SENT')
                            rest.opener.open.assert_not_called()

    def test_ws_deadline_after_order_budget_claim_records_not_sent(self):
        with self.fixture(ws.WsOrderTests) as f:
            wall = [100.0]
            guard = MutationDeadline(101.0, lambda: wall[0])
            with patch('agentrader.shared.ws_orders.reserve') as reserve:
                def advance_on_order_charge(*args):
                    if reserve.call_count == 2:
                        wall[0] = 101.0
                reserve.side_effect = advance_on_order_charge
                with self.assertRaises(ExchangeError) as caught:
                    send_mutation(f.x, 'POST', '/fapi/v1/order', f.params, guard)
            self.assertEqual(caught.exception.delivery_status, 'NOT_SENT')
            self.assertEqual(f.sockets[0].sent, [])
            self.assertTrue(f.sockets[0].closed)
            row = f.store.db.execute('SELECT state,transport_faults FROM ws_deliveries').fetchone()
            self.assertEqual(tuple(row), ('NOT_SENT', 0))

    def test_backward_wall_clock_does_not_extend_inflight_authority(self):
        with self.fixture(ws.WsOrderTests) as f:
            rest = f.exchange('rest')
            wall = [100.0]
            monotonic = [1000.0]
            with patch('agentrader.shared.mutation_deadline.time.monotonic', side_effect=lambda: monotonic[0]):
                guard = MutationDeadline(101.0, lambda: wall[0])
                def rollback(*args):
                    wall[0] = 99.0
                    monotonic[0] += 1
                with patch('agentrader.shared.rate_budget.reserve', side_effect=rollback):
                    with self.assertRaises(ExchangeError) as caught:
                        send_mutation(rest, 'POST', '/fapi/v1/order', f.params, guard)
            self.assertEqual(caught.exception.delivery_status, 'NOT_SENT')
            rest.opener.open.assert_not_called()

    def test_delayed_ws_entry_ack_preserves_protective_orders(self):
        with self.fixture(ws.WsExecutionIntegrationTests) as f:
            f.authorize()
            wall = [100.0]
            expiry = MutationDeadline(101.0, lambda: wall[0])
            original = f.dispatch

            def response(request):
                if request['method'] == 'order.place':
                    wall[0] = 102.0
                return original(request)

            f.x.ws_orders.connector = lambda _: ws.Socket(response)
            result = f.runner.open(f.plan['plan_id'], 1, execute=True, entry_deadline=expiry)
            self.assertEqual(result['status'], 'protected')
            self.assertEqual(len(f.backend.orders), 1)
            self.assertEqual(len(f.backend.algos), 2)
            order, = f.backend.orders.values()
            self.assertEqual(order['status'], 'FILLED')
            self.assertCountEqual(
                [(a['type'], a['algoStatus'], a['side'], a['closePosition'], 'quantity' in a) for a in f.backend.algos.values()],
                [(kind, 'NEW', 'SELL', 'true', False) for kind in ('STOP_MARKET', 'TAKE_PROFIT_MARKET')],
            )
            self.assertEqual(f.store.db.execute(
                'SELECT count(*) FROM ws_deliveries WHERE state=\'ACKNOWLEDGED\''
            ).fetchone()[0], 3)

    def test_ws_timeout_after_send_is_unknown_even_if_authority_then_expires(self):
        with self.fixture(ws.WsOrderTests) as f:
            wall = [100.0]
            guard = MutationDeadline(101.0, lambda: wall[0])
            def lost_response(_):
                wall[0] = 102.0
                raise TimeoutError
            socket = ws.Socket(lost_response)
            f.x.ws_orders.connector = lambda _: socket
            with self.assertRaises(ExchangeError) as caught:
                send_mutation(f.x, 'POST', '/fapi/v1/order', f.params, guard)
            self.assertEqual(caught.exception.delivery_status, 'UNKNOWN')
            with self.assertRaises(ExchangeError):
                f.send()
            self.assertEqual(len(socket.sent), 1)
            self.assertEqual(f.store.db.execute('SELECT state FROM ws_deliveries').fetchone()[0], 'UNKNOWN')

    def test_grid_opening_batch_expiry_keeps_seed_inventory_protected(self):
        with self.fixture(grid.GridRunnerTests) as f:
            f.authorize()

            def expire_batch(exchange, method, path, params, deadline, *, market_mark=None):
                if path == '/fapi/v1/batchOrders':
                    deadline = MutationDeadline(100.0, lambda: 100.0)
                return send_mutation(exchange, method, path, params, deadline, market_mark=market_mark)

            with patch('agentrader.shared.mutation_deadline.send_mutation', side_effect=expire_batch):
                result = f.runner.open(f.plan['plan_id'], 1, execute=True)
            self.assertEqual(result['state'], 'GRID_DRAINING')
            self.assertFalse(any(m == 'POST' and p == '/fapi/v1/batchOrders' for m,p,_ in f.x.calls))
            self.assertEqual(f.store.db.execute('SELECT state FROM order_create_batches').fetchone()[0], 'NOT_SENT')
            amount = f.x.amount
            self.assertGreater(amount, 0)
            f.runner.manage(result['session_id'], execute=True)
            self.assertEqual(f.x.amount, amount)
            self.assertEqual(f.store.sessions()[0]['phase'], 'DRAINING')
            self.assertEqual([a['algoStatus'] for a in f.x.algos.values()], ['NEW', 'NEW'])
            self.assertIsNone(f.store.halt_reason())
