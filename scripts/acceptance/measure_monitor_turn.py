"""Offline fixed workload for comparing serial monitor turns on a controlled monotonic clock."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from agentrader.application.bot_worker import monitor
from agentrader.bot.recovery_guardian import recover_once
from agentrader.shared.state import StateStore
from agentrader.shared.errors import ExchangeError
from agentrader.shared.transport import JsonTransport


def measure(name, count, latency, *, turns=2):
    elapsed = broker = backoff = 0.
    attempts = 0
    longest_get = 0.
    def sleep(seconds):
        nonlocal elapsed, backoff
        elapsed += seconds
        backoff += seconds
    def open_request(request, timeout):
        nonlocal elapsed, broker, attempts, longest_get
        attempts += 1
        wait = min(timeout, latency)
        longest_get = max(longest_get,wait)
        broker += wait
        elapsed += wait
        if latency > timeout or name == 'retry' and attempts % 2:
            raise TimeoutError()
        return BytesIO(b'invalid' if name == 'malformed' else b'{}')
    with tempfile.TemporaryDirectory() as tmp:
        store = StateStore(Path(tmp)/'exec.db')
        try:
            if name == 'guardian':
                start = time.monotonic()
                result = recover_once(store, 'fixture', Mock(), None)
                return dict(state=result['state'], wall_seconds=time.monotonic()-start)
            for n in range(count):
                store.save_session(dict(id=str(n), active=True))
            engine = Mock(store=store)
            engine.x.mutation_sequence = 0
            governor = Mock()
            if name == 'cooldown':
                governor.check.side_effect = ExchangeError('cooldown', http_status=429, retry_after=60)
            transport = JsonTransport(governor=governor, sleep=sleep)
            engine.x.sync_time.side_effect = lambda: transport.perform(Mock(open=open_request), Mock(), 'GET', 'https://fixture.invalid')
            runner = Mock()
            durations, intervals, previous, deferred = [], [], {}, []
            checked = []
            def manage(sid, *, execute):
                if execute:
                    checked.append(sid)
                    if sid in previous:
                        intervals.append(round(elapsed-previous[sid],3))
                    previous[sid]=elapsed
                return dict(state='MANAGING')
            runner.manage.side_effect=manage
            start = time.perf_counter()
            with patch('agentrader.bot.account_runtime.runner_for',return_value=runner), patch('time.monotonic',side_effect=lambda:elapsed), patch('agentrader.bot.cancel_timers.tick',return_value={'worker_state':'WAITING'}), patch('agentrader.bot.cancel_timers.load',return_value=({'last_attempt_ms':time.time()*1000},{'lease_until_ms':time.time()*1000+60000,'countdown_ms':60000})):
                for _ in range(turns):
                    before = elapsed
                    monitor(engine, {'timer':'digest'} if name=='timer' else {})
                    durations.append(round(elapsed-before,3))
                    reports = [json.loads(row[0]) for row in store.db.execute("SELECT value FROM control WHERE name LIKE 'runtime_health:%'")]
                    deferred.append(sum('DEFERRED' in r['state'] for r in reports))
                    # Worker interval, or a queued read occupying its existing 12 s budget.
                    elapsed += 12 if name=='queued_read' else 1
            return dict(turn_seconds=durations,success_intervals=intervals,checked=checked,deferred=deferred,broker_seconds=round(broker,3),backoff_seconds=round(backoff,3),longest_get_seconds=longest_get,wall_seconds=time.perf_counter()-start)
        finally:
            store.close()


if __name__=='__main__':
    cases=[('single',1,1),('multiple',4,1),('queued_read',4,1),('timer',2,1),('slow',4,5),('timeout',2,20),('retry',2,1),('cooldown',1,0),('malformed',1,1),('guardian',0,0)]
    print(json.dumps({name:measure(name,n,delay) for name,n,delay in cases},indent=2))
