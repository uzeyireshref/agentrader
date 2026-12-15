"""Isolated crash-test child. Only a parent-owned loopback fake exchange is allowed."""
import argparse
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import sys
import threading
import time
from urllib.parse import urlparse
from urllib.request import Request,build_opener,ProxyHandler
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
from agentrader.shared.config import Config
from agentrader.shared.errors import ExchangeError
from agentrader.shared.transport import NoRedirect
from agentrader.shared.locking import ExecutionBusy, execution_lock, execution_lock_path
from agentrader.shared.records import transaction
from agentrader.bot.plans import PlanService
from agentrader.bot.recovery_guardian import run_guardian
from agentrader.bot.reservations import ReservationBook
from agentrader.bot.risk import RiskLimits
from agentrader.shared.state import StateStore
from agentrader.bot.single_runner import SingleRunner
from test_plan_v2 import plan_v2
from test_v2_preflight import snapshot


def watch_parent():
    # Like the ChartBot fixture, let EOF reach the real interpreter through
    # the Windows venv launcher. This scenario requires a hard crash.
    def crash_on_eof():
        sys.stdin.buffer.read()
        os._exit(137)

    threading.Thread(target=crash_on_eof, daemon=True).start()


def main():
    p=argparse.ArgumentParser();p.add_argument('role',choices=['guardian','executor'])
    p.add_argument('--database',required=True);p.add_argument('--url',required=True);p.add_argument('--stage');p.add_argument('--marker')
    args=p.parse_args();target=urlparse(args.url)
    if target.scheme!='http' or target.hostname!='127.0.0.1' or target.path not in ('','/'):
        raise ValueError('Loopback fake exchange only')
    watch_parent()
    opener=build_opener(ProxyHandler({}),NoRedirect())
    runtime_lock=execution_lock_path(args.database)
    def pause(stage):
        if args.stage!=stage:return
        Path(args.marker).write_text(stage)
        while True:time.sleep(.1)
    class RemoteExchange:
        config=Config('demo-key','secret-never-output');offset_ms=0
        def sync_time(self):pass
        def get(self,path,params=None):return self.request('GET',path,params)
        def request(self,method,path,params=None):
            if method=='POST' and path=='/fapi/v1/order':pause('before_delivery')
            payload=json.dumps(dict(method=method,path=path,params=params)).encode()
            with opener.open(Request(args.url+'/exchange',data=payload,headers={'Content-Type':'application/json'}),timeout=5) as response:
                data=json.load(response)
            if data.get('error'):raise ExchangeError('Isolated fake exchange response',data['code'],delivery_status=data['delivery_status'])
            if method=='POST' and path=='/fapi/v1/order':pause('entry_accepted')
            if method=='POST' and path=='/fapi/v1/algoOrder':pause('protection_accepted')
            return data['result']
    if args.role=='guardian':
        run_guardian(Path(args.database),'local:test',RemoteExchange,RiskLimits(),execute=True)
        return
    with ExitStack() as stack:
        deadline = time.monotonic() + 8
        while True:
            try:
                stack.enter_context(execution_lock(runtime_lock))
                break
            except ExecutionBusy:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.05)
        store=StateStore(Path(args.database))
        try:
            service=PlanService(store,'local:test');plan=plan_v2()
            plan['plan_id']='isolated-crash-plan';plan['analysis_ref']='shadow-event:'+'a'*64
            plan['entry'].update(condition='LIMIT',trigger_price='79900')
            created=service.create(plan,'local:test');service.authorize(plan['plan_id'],1,created['authorization_token'],'approve','local:test')
            original_reserve=ReservationBook.reserve;original_claim=PlanService.claim;original_create=StateStore.create_session
            def reserve(self,*a,**k):
                result=original_reserve(self,*a,**k);pause('after_reserve');return result
            def claim(self,*a,**k):
                result=original_claim(self,*a,**k);pause('after_claim');return result
            def create_session(self,*a,**k):
                result=original_create(self,*a,**k);pause('after_session');return result
            @contextmanager
            def opening_transaction(store):
                with transaction(store) as db:
                    yield db
                pause('after_session_commit')
            def fresh_snapshot(*a,**k):
                s=snapshot();s.update(observed_at=time.time(),finished_at=time.time(),now_ms=int(time.time()*1000));return s
            with patch('agentrader.bot.execution_runner.guard_chart_entry',return_value=True),patch('agentrader.bot.execution_runner.collect_flat_snapshot',side_effect=fresh_snapshot),\
                 patch.object(ReservationBook,'reserve',reserve),patch.object(PlanService,'claim',claim),\
                 patch.object(StateStore,'create_session',create_session),patch('agentrader.bot.execution_runner.transaction',opening_transaction):
                SingleRunner(service,RemoteExchange(),RiskLimits()).open(plan['plan_id'],1,True)
                pause('protected')
        finally:store.close()

if __name__=='__main__':main()
