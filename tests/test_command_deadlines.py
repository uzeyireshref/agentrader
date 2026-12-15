"""Timed commands must carry review authority all the way to wire dispatch."""
from contextlib import contextmanager
from copy import deepcopy
import ast
import io
import json
from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request

from agentrader.shared.mutation_deadline import MutationDeadline, execution_authority
from agentrader.shared.transport import JsonTransport, RequestGovernor
import test_account_commands as account
import test_batch_commands as batch
import test_cancel_scope_commands as cancel
import test_grid_runner as grid
import test_isolated_margin as margin
import test_native_trailing_commands as trailing
import test_neutral as neutral
import test_order_amend as amend
import test_shared_rate_ws as ws
from agentrader.shared.mutation_deadline import MutationDeadlineExpired


class CommandDeadlineTests(unittest.TestCase):
    @contextmanager
    def fixture(self, case):
        f = case()
        f.setUp()
        try:
            yield f
        finally:
            try:
                f.tearDown()
            finally:
                f.doCleanups()

    def apply_at_boundary(self, f, apply, *, offset=0):
        wall = [100.0]
        deadline = MutationDeadline(101.0, lambda: wall[0])
        transport = JsonTransport(RequestGovernor(f.store.path.with_name('rate-test.db')))
        original = f.x.request
        sent = []

        def request(method, path, params):
            def send(*args, **kwargs):
                sent.append((method, path))
                return io.BytesIO(json.dumps(original(method, path, params)).encode())
            url = 'https://demo-fapi.binance.com' + path
            return transport.perform(Mock(open=send), lambda: Request(url, method=method), method, url)

        def wait_for_budget(*args):
            wall[0] = 101.0 + offset

        with (patch.object(f.x, 'request', side_effect=request),
              patch('agentrader.shared.rate_budget.reserve', side_effect=wait_for_budget),
              execution_authority(deadline)):
            result = apply()
        return result, sent

    def test_account_setting_review_expires_at_rest_dispatch(self):
        with self.fixture(account.AccountCommandTests) as f:
            prepared = f.command()
            result, sent = self.apply_at_boundary(f, lambda: f.apply(prepared))
            self.assertEqual(sent, [])
            self.assertEqual(result['state'], 'NOT_SENT')
            self.assertEqual(f.x.leverage, 10)
            self.assertEqual(f.store.db.execute('SELECT state FROM account_commands').fetchone()[0], 'NOT_SENT')

    def test_amend_review_expires_at_rest_dispatch(self):
        with self.fixture(amend.OrderAmendTests) as f:
            _, _, prepared = f.prepared()
            before = deepcopy(f.x.orders)
            result, sent = self.apply_at_boundary(f, lambda: f.apply(prepared))
            self.assertEqual(sent, [])
            self.assertEqual(result['state'], 'NOT_SENT')
            self.assertEqual(f.x.orders, before)

    def test_margin_review_expires_at_rest_dispatch(self):
        with self.fixture(margin.IsolatedMarginTests) as f:
            prepared = f.prepare()
            result, sent = self.apply_at_boundary(f, lambda: f.apply(prepared))
            self.assertEqual(sent, [])
            self.assertEqual(result['state'], 'NOT_SENT')

    def test_native_trailing_review_expires_without_touching_core_protection(self):
        with self.fixture(trailing.NativeTrailingTests) as f:
            prepared = f.commands.prepare(f.request())
            before = deepcopy(f.x.algos)
            result, sent = self.apply_at_boundary(f, lambda: f.commands.apply(
                prepared['command_id'], prepared['digest'], execute=True))
            self.assertEqual(sent, [])
            self.assertEqual(result['state'], 'NOT_SENT')
            self.assertEqual(len(f.x.algos), 2)
            self.assertEqual(f.x.algos, before)

    def test_selected_cancel_review_expires_at_rest_dispatch(self):
        with self.fixture(cancel.CancelScopeTests) as f:
            f.x.add_normal('manual')
            prepared = f.commands.prepare(f.request())
            _, sent = self.apply_at_boundary(f, lambda: f.commands.apply(
                prepared['command_id'], prepared['digest'], execute=True))
            self.assertEqual(sent, [])
            self.assertEqual(f.x.orders['manual']['status'], 'NEW')
            states = f.store.db.execute('SELECT DISTINCT state FROM v2_cancellations').fetchall()
            self.assertEqual([row[0] for row in states], ['NOT_SENT'])

    def test_batch_amend_journals_each_unsent_member(self):
        with self.fixture(batch.BatchCommandTests) as f:
            prepared = f.commands.prepare(f.amend_request())
            result, sent = self.apply_at_boundary(f, lambda: f.commands.apply(
                prepared['command_id'], prepared['digest'], execute=True))
            self.assertEqual(sent, [])
            self.assertEqual([child['state'] for child in result['result']['commands']], ['NOT_SENT'])

    def test_batch_cancel_preserves_all_open_orders_on_expiry(self):
        with self.fixture(batch.BatchCommandTests) as f:
            f.x.add_normal('manual')
            f.x.add_normal('second')
            prepared = f.commands.prepare(f.cancel_request())
            _, sent = self.apply_at_boundary(f, lambda: f.commands.apply(
                prepared['command_id'], prepared['digest'], execute=True), offset=.001)
            self.assertEqual(sent, [])
            self.assertEqual([order['status'] for order in f.x.orders.values()], ['NEW', 'NEW'])
            self.assertEqual(f.store.db.execute(
                "SELECT count(*) FROM v2_cancellations WHERE state='NOT_SENT'"
            ).fetchone()[0], 4)

    def test_expired_native_cancel_allows_later_explicit_cancel(self):
        with self.fixture(trailing.NativeTrailingTests) as f:
            created, _ = f.create()
            request = f.request(trailing.CANCEL, 'stop-native', created['command_id'])
            prepared = f.commands.prepare(request)
            result, sent = self.apply_at_boundary(f, lambda: f.commands.apply(
                prepared['command_id'], prepared['digest'], execute=True))
            self.assertEqual(sent, [])
            self.assertEqual(result['state'], 'NOT_SENT')
            _, later = f.command(trailing.CANCEL, created['command_id'], 'reviewed-again')
            self.assertEqual(later['state'], 'APPLIED')

    def test_valid_authority_just_before_boundary_sends(self):
        with self.fixture(account.AccountCommandTests) as f:
            prepared = f.command()
            result, sent = self.apply_at_boundary(f, lambda: f.apply(prepared), offset=-.001)
            self.assertEqual(sent, [('POST', '/fapi/v1/leverage')])
            self.assertEqual(f.x.leverage, 20)
            self.assertEqual(result['state'], 'APPLIED')

    def test_expired_account_command_cannot_revive_after_reopen(self):
        from agentrader.bot.account_commands import AccountCommands
        from agentrader.shared.state import StateStore

        with self.fixture(account.AccountCommandTests) as f:
            with patch('time.time', return_value=1000.0):
                prepared = f.command()
            with patch('time.time', return_value=2000.0):
                self.assertEqual(f.apply(prepared)['state'], 'EXPIRED')
            f.store.close()
            f.store = StateStore(f.path)
            service = AccountCommands(f.x, f.store, 'owner')
            with patch('time.time', return_value=1000.0):
                result = service.apply(prepared['command_id'], prepared['digest'])
            self.assertEqual(result['state'], 'EXPIRED')
            self.assertEqual(f.x.calls, [])

    def test_unobserved_expiration_cannot_revive_after_restart_and_clock_rollback(self):
        from agentrader.bot.account_commands import AccountCommands
        from agentrader.shared.state import StateStore

        with self.fixture(account.AccountCommandTests) as f:
            with (patch('time.time', return_value=1000.0),
                  patch('agentrader.shared.mutation_deadline.continuous_time', return_value=50.0)):
                prepared = f.command()
            for uptime in (1000.0, 1100.0):
                f.store.close()
                f.store = StateStore(f.path)
                service = AccountCommands(f.x, f.store, 'owner')
                with (patch('time.time', return_value=1000.0),
                      patch('agentrader.shared.mutation_deadline.continuous_time', return_value=uptime)):
                    result = service.apply(prepared['command_id'], prepared['digest'])
                self.assertEqual(result['state'], 'EXPIRED')
                self.assertEqual(service.row(prepared['command_id'])[0]['state'], 'EXPIRED')
                self.assertEqual(f.x.calls, [])

    def test_command_restart_preserves_only_provably_live_authority(self):
        from agentrader.bot.account_commands import AccountCommands
        from agentrader.shared.state import StateStore
        from agentrader.shared import mutation_deadline as clocks

        for reason in ('same_boot', 'wall_advanced', 'new_boot', 'clock_unavailable', 'legacy'):
            with self.subTest(reason=reason), self.fixture(account.AccountCommandTests) as f:
                with patch.object(clocks, 'continuous_time', return_value=50.0):
                    if reason=='legacy':
                        with patch.object(clocks, '_boot_clock', side_effect=OSError):
                            prepared=f.command()
                    else:
                        prepared=f.command()
                f.store.close()
                f.store=StateStore(f.path)
                service=AccountCommands(f.x,f.store,'owner')
                boot, _ = clocks._boot_clock()
                cases = {'new_boot': (boot+'-changed', lambda:51.0),
                         'clock_unavailable': (boot, Mock(side_effect=OSError)),
                         'same_boot': (boot, lambda:51.0),
                         'wall_advanced': (boot, lambda:51.0),
                         'legacy': (boot, lambda:51.0)}
                wall = prepared['expires_at'] + 1 if reason=='wall_advanced' else time.time()
                with patch.object(clocks, '_boot_clock', return_value=cases[reason]), patch('time.time', return_value=wall):
                    result=service.apply(prepared['command_id'],prepared['digest'])
                    expected='APPLIED' if reason=='same_boot' else 'EXPIRED'
                    self.assertEqual(result['state'],expected)
                    self.assertEqual(service.row(prepared['command_id'])[0]['state'],expected)
                    self.assertEqual(len(f.x.calls),int(reason=='same_boot'))
                if reason!='same_boot':
                    fresh=service.prepare('LEVERAGE',20,'BTCUSDT')
                    self.assertEqual(service.apply(fresh['command_id'],fresh['digest'])['state'],'APPLIED')
                    self.assertEqual(len(f.x.calls),1)

    def test_plan_and_approval_expire_independently_after_restart(self):
        from agentrader.bot.plans import PlanService, example_plan
        from agentrader.shared.validation import timestamp
        from agentrader.shared.state import StateStore

        for action in ('pending', 'approved'):
            with self.subTest(action=action), self.fixture(account.AccountCommandTests) as f:
                service=PlanService(f.store,'owner')
                plan=example_plan()
                now=timestamp(plan['created_at'])+1
                with patch('agentrader.shared.mutation_deadline.continuous_time', return_value=50.0):
                    created=service.create(plan,'owner',now=now)
                    if action=='approved':
                        service.authorize(plan['plan_id'],1,created['authorization_token'],'approve','owner',ttl=2,now=now)
                f.store.close()
                f.store=StateStore(f.path)
                service=PlanService(f.store,'owner')
                elapsed=2 if action=='approved' else timestamp(plan['expires_at'])-now
                with patch('agentrader.shared.mutation_deadline.continuous_time', return_value=50.0+elapsed):
                    self.assertEqual(service.show(plan['plan_id'],1,now=now)['state'],'EXPIRED')
                    with self.assertRaisesRegex(ValueError,'EXPIRED'):
                        service.authorize(plan['plan_id'],1,created['authorization_token'],'approve','owner',now=now)
                self.assertEqual(f.store.db.execute('SELECT count(*) FROM plan_slots').fetchone()[0],0)
                self.assertEqual(f.store.intents(),[])
                self.assertEqual(f.x.calls,[])

    def test_native_boot_clock_is_shared_by_separate_python_processes(self):
        from agentrader.shared.mutation_deadline import sample_authority_clock

        first=sample_authority_clock()
        self.assertIsNotNone(first)
        child=subprocess.run(
            [sys.executable,'-c',
             'import json; from agentrader.shared.mutation_deadline import sample_authority_clock; '
             'print(json.dumps(sample_authority_clock()))'],
            check=True,capture_output=True,text=True,timeout=10)
        other=json.loads(child.stdout)
        self.assertEqual(other[0],first[0])
        self.assertLessEqual(first[1],other[1])
        self.assertLessEqual(other[1],sample_authority_clock()[1])

    def test_timed_leaf_handlers_use_bounded_dispatch(self):
        root=Path(__file__).resolve().parents[1]/'agentrader'/'bot'
        modules=('account_commands','batch_commands','cancel_commands','cancel_timers','exchange_commands',
                 'isolated_margin','native_trailing','order_amend','position_commands','single_commands')
        for module in modules:
            with self.subTest(module=module):
                tree=ast.parse((root/(module+'.py')).read_text(encoding='utf-8'))
                bypass=[node.lineno for node in ast.walk(tree)
                        if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute)
                        and node.func.attr=='request' and not (
                            node.args and isinstance(node.args[0],ast.Constant) and node.args[0].value=='GET')]
                self.assertEqual(bypass,[], 'Timed handlers must route mutations through send_mutation or a bounded runner')

    def test_unsent_single_entry_reconciles_slot_and_reservation(self):
        with self.fixture(ws.WsExecutionIntegrationTests) as f:
            f.authorize()
            wall = [100.0]
            guard = MutationDeadline(101.0, lambda: wall[0])
            connector = f.x.ws_orders.connector

            def wait(url):
                socket = connector(url)
                wall[0] = 101.0
                return socket

            f.x.ws_orders.connector = wait
            with self.assertRaises(MutationDeadlineExpired):
                f.runner.open(f.plan['plan_id'], 1, execute=True, entry_deadline=guard)
            row = f.service.show(f.plan['plan_id'], 1)
            self.assertEqual(json.loads(f.store.intent(row['action_id'])['response'])['delivery_status'], 'NOT_SENT')
            self.assertEqual(row['state'], 'CLOSED')
            self.assertEqual(f.store.sessions(), [])
            self.assertEqual(f.store.db.execute('SELECT count(*) FROM plan_slots').fetchone()[0], 0)
            self.assertEqual(f.runner.book.state(row['session_id']), 'RELEASED')
            self.assertIsNone(f.store.halt_reason())
            self.assertEqual(f.backend.calls, [])

    def assert_flat_resources_released(self, f, plan_id, service=None):
        row = (service or f.service).show(plan_id, 1)
        self.assertEqual(row['state'], 'CLOSED')
        self.assertEqual(f.store.db.execute('SELECT count(*) FROM plan_slots').fetchone()[0], 0)
        self.assertEqual(f.store.db.execute(
            'SELECT state FROM risk_reservations WHERE reservation_id=?', (row['session_id'],)
        ).fetchone()[0], 'RELEASED')
        self.assertEqual(f.store.sessions(), [])

    def test_unsent_grid_seed_drains_and_releases(self):
        with self.fixture(grid.GridRunnerTests) as f:
            f.authorize()
            result, sent = self.apply_at_boundary(f, lambda: f.runner.open(f.plan['plan_id'], 1, execute=True))
            self.assertEqual(sent, [])
            self.assertEqual(result['state'], 'CLOSED')
            self.assert_flat_resources_released(f, f.plan['plan_id'])
            self.assertIsNone(f.store.halt_reason())

    def test_unsent_neutral_open_releases_after_flat_drain(self):
        with self.fixture(neutral.NeutralTests) as f:
            f.authorize()
            result, sent = self.apply_at_boundary(f, lambda: f.runner.open(f.plan['plan_id'], 1, execute=True))
            self.assertEqual(sent, [])
            self.assertEqual(result['state'], 'NEUTRAL_DRAINING')
            f.runner.manage(result['session_id'], execute=False)
            self.assert_flat_resources_released(f, f.plan['plan_id'])

    def test_unsent_native_batch_closes_all_plans_and_reports_not_sent(self):
        with self.fixture(batch.BatchCommandTests) as f:
            request = f.plans()
            prepared = f.commands.prepare(request)
            result, sent = self.apply_at_boundary(f, lambda: f.commands.apply(
                prepared['command_id'], prepared['digest'], execute=True))
            self.assertEqual(sent, [])
            self.assertEqual(result['state'], 'NOT_SENT')
            for ref in request['parameters']['plans']:
                self.assert_flat_resources_released(f, ref['plan_id'])
