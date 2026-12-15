"""Run the real manage CLI against a persisted, process-local fake broker."""
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch

from agentrader.bot.risk import number
from agentrader.bot.single_runner import SingleRunner
from agentrader.bot.order_send_guard import validate_before_send
from agentrader.cli import plan_cli
from agentrader.shared.execution_owner import dispatch_record, execution_owner
from agentrader.shared.restore_fence import check_dispatch
from agentrader.shared.state import StateStore

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_v2_runner import ExecutionExchange


def main():
    root, database = map(Path, sys.argv[1:3])
    sid, kind, phase = sys.argv[3:]
    snapshot = root / 'broker.json'
    broker = ExecutionExchange()
    for key, value in json.loads(snapshot.read_text()).items():
        setattr(broker, key, number(value) if key == 'amount' else value)
    at_send = False

    def preflight(*args, **kwargs):
        nonlocal at_send
        validate_before_send(*args, **kwargs)
        at_send = True

    if hasattr(broker, 'listed_algos'):
        read = broker.get
        def get(path, params=None):
            if path == '/fapi/v1/openAlgoOrders' and (not getattr(broker, 'late_conflict', False) or at_send):
                return broker.listed_algos
            return read(path, params)
        broker.get = get

    def hold():
        (root / 'ready').touch()
        while True:
            time.sleep(.02)

    wire = broker.request

    def dispatch(method, path, params):
        check_dispatch(database, method, path, params)
        with execution_owner(database) as authority, dispatch_record(authority, database, method, path, params):
            if phase == 'transport':
                hold()
            result = wire(method, path, params)
            if method == 'POST' and path == '/fapi/v1/algoOrder' and hasattr(broker, 'listed_algos'):
                broker.listed_algos.append(dict(result))
            data = {key: getattr(broker, key) for key in ('orders', 'algos', 'trades', 'price', 'calls')}
            with snapshot.open('w') as stream:
                json.dump(dict(data, amount=str(broker.amount)), stream)
                stream.flush()
                os.fsync(stream.fileno())
            if phase == 'accepted':
                hold()
            return result

    save = SingleRunner._save
    replace = SingleRunner._fresh_restore_protection
    reserve = StateStore.reserve
    update = StateStore.update

    def save_session(self, session):
        if phase == 'before_prepared' and kind in ('exit', 'stop'):
            if kind == 'exit' and session['exits'] and 'stage_index' not in session['exits'][-1]:
                hold()
            if kind == 'stop' and session['stop_transitions'][-1].get('retry_of'):
                hold()
        return save(self, session)

    def replace_protection(self, *args, **kwargs):
        if phase == 'before_prepared' and kind == 'target':
            hold()
        return replace(self, *args, **kwargs)

    def reserve_intent(self, *args):
        if phase == 'prepared':
            hold()
        return reserve(self, *args)

    def update_intent(self, cid, state, response=None, **kwargs):
        if phase == 'before_commit' and state in ('NEW', 'FILLED') and any(
                cid in (params.get('newClientOrderId'), params.get('clientAlgoId')) for _, _, params in broker.calls):
            hold()
        return update(self, cid, state, response, **kwargs)

    broker.request = dispatch
    os.environ['AGENTRADER_EXECUTION_DATABASE'] = str(database)
    with (patch.object(plan_cli, 'DemoExchange', return_value=broker),
          patch('agentrader.bot.execution_runner.validate_before_send', side_effect=preflight),
          patch.object(plan_cli.Config, 'load', return_value=broker.config),
          patch.object(plan_cli.getpass, 'getuser', return_value='test'),
          patch.object(SingleRunner, '_save', save_session),
          patch.object(SingleRunner, '_fresh_restore_protection', replace_protection),
          patch.object(StateStore, 'reserve', reserve_intent),
          patch.object(StateStore, 'update', update_intent)):
        return plan_cli.main(['manage', sid, '--execute-demo', '--iterations', '1'])


if __name__ == '__main__':
    raise SystemExit(main())
