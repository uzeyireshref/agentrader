"""Local Chromium acceptance, inside the isolated pytest runner only."""
from contextlib import contextmanager
from dataclasses import replace
from decimal import Decimal
import itertools
import json
import subprocess
import socket
import threading
import time
from urllib.request import urlopen
from unittest.mock import patch

import uvicorn
import pytest
import websocket

from agentrader.api.app import create_app
from agentrader.application.bot_engine import BotEngine
from agentrader.application.bot_worker import run_bot_worker
from agentrader.shared.state import StateStore
import test_bot_terminal as terminal


@pytest.mark.parametrize('exit_path', ['entry_loss', 'outage', 'lost', 'pending', 'pending_close', 'pending_reduce',
                                       'gradual_manual', 'gradual_native', 'gradual', 'gradual_no_stop', 'partial_log', 'partial_log_no_stop', 'cancel_log', 'interrupted', 'stopped', 'advancing', 'manual', 'native', 'expired_child', 'overlap', 'overlap_manual',
                                       'overlap_close', 'overlap_gap', 'overlap_expired', 'pending_late', 'no_fill',
                                       'pending_close_offline', 'gradual_restart', 'cancel_restart','gradual_storage'])
def test_browser_single(tmp_path, exit_path):
    stopped = exit_path == 'stopped'
    if stopped: exit_path = 'interrupted'
    lost_result = exit_path.endswith(('_restart','_storage'))
    storage = exit_path == 'gradual_storage'
    if lost_result:
        exit_path = 'cancel_log' if exit_path == 'cancel_restart' else 'gradual'
    offline_close = exit_path == 'pending_close_offline'
    if offline_close:
        exit_path = 'pending_close'
    assert {name for _, name in socket.if_nameindex()} == {'lo'}
    case = terminal.BotTerminalTests()
    case.setUp()
    _, snap = case.plan_fixture(fresh_reads=True)
    snap.update(position_mode='hedge', multi_assets=False)
    snap['settings'].update(leverage=3, marginType='ISOLATED')
    case.x.symbol_settings.update(leverage=3, marginType='ISOLATED')
    if exit_path.endswith('no_stop'):
        snap['settings']['isAutoAddMargin'] = False
        case.x.symbol_settings['isAutoAddMargin'] = False
    case.x.hedge = True
    advancing = exit_path in ('advancing', 'interrupted')
    case.x.partial = not advancing and exit_path != "cancel_log"
    case.x.limit_pending = advancing or exit_path == "cancel_log"
    deferred = []
    progress = []
    if lost_result:
        perform = BotEngine.perform
        def interrupt_entry(engine, inbox, job, execute):
            result = perform(engine,inbox,job,execute)
            if isinstance(result,dict) and result.get('state')=='ENTRY_SUBMITTED':
                deferred.append(job['job_id'])
                if storage:
                    raise OSError('synthetic result loss')
                raise SystemExit()
            return result
        mock = patch.object(BotEngine,'perform',interrupt_entry)
        mock.start()
        case.addCleanup(mock.stop)
    if advancing:
        from agentrader.bot.exchange_commands import ExchangeCommands
        finish = ExchangeCommands._finish
        def interrupt(self, cid, state, result):
            if state == 'APPLIED' and result.get('phase') == 'FULL_FILL' and not deferred:
                deferred.append(cid)
                if exit_path == 'interrupted':
                    raise SystemExit()
                return finish(self, cid, 'UNKNOWN', {'automatic_resend':False})
            return finish(self, cid, state, result)
        mock = patch.object(ExchangeCommands, '_finish', interrupt)
        mock.start()
        case.addCleanup(mock.stop)
    cancels = []
    send = case.x.request
    def dispatch(method, path, params):
        if exit_path == 'no_fill' and method == 'POST' and params.get('type') == 'MARKET':
            cid = params['newClientOrderId']
            case.x.calls.append((method,path,params))
            case.x.orders[cid] = params | dict(clientOrderId=cid, orderId=len(case.x.orders)+1,
                origQty=params['quantity'], executedQty='0', avgPrice='0', status='EXPIRED',
                updateTime=int(time.time()*1000))
            return dict(case.x.orders[cid])
        if exit_path == 'overlap_gap' and method == 'POST' and params.get('type') == 'LIMIT':
            reply = send(method, path, params)
            case.x.price = '77900'
            return reply
        if exit_path == 'entry_loss' and method == 'POST' and params.get('type') == 'LIMIT':
            from agentrader.shared.errors import ExchangeError
            send(method, path, params)
            raise ExchangeError('lost entry reply', delivery_status='UNKNOWN')
        if (exit_path in ('lost', 'pending', 'pending_close', 'pending_reduce', 'pending_late', 'outage')
                or exit_path.startswith('overlap')) and method == 'DELETE' and path.endswith('/order'):
            from agentrader.shared.errors import ExchangeError
            cancels.append(params)
            if exit_path.startswith('overlap'):
                case.x.price = '77900'
            if exit_path in ('lost', 'outage'):
                send(method, path, params)
            raise ExchangeError('lost cancel reply', delivery_status='UNKNOWN')
        return send(method, path, params)
    case.x.request = dispatch
    before_get = case.x.get
    failed_reads = []
    def read(path, params=None):
        if ((exit_path == 'outage' and cancels or exit_path == 'entry_loss' and case.x.orders)
                and path.endswith('/order') and not failed_reads):
            from agentrader.shared.errors import ExchangeError
            failed_reads.append(path)
            raise ExchangeError('connection unavailable', delivery_status='READ_FAILED', retryable=True)
        if path == '/fapi/v3/account':
            return dict(totalWalletBalance='1000', availableBalance='1000', assets=[], positions=[])
        if advancing and case.x.orders and not progress and path.endswith('/userTrades'):
            order = next(iter(case.x.orders.values()))
            def advance(n):
                case.x.amount = Decimal('0.0001') * n
                order.update(executedQty=str(case.x.amount), status='FILLED' if n==9 else 'PARTIALLY_FILLED')
                case.x.trades[:] = [dict(orderId=order['orderId'],qty='0.0001',side='BUY') for _ in range(n)]
            progress.append(order['executedQty'])
            advance(4)
            result = before_get(path,params)
            progress.append(len(result))
            advance(9)
            return result
        if advancing and len(progress)==2 and path.endswith('/order'):
            progress.append(params.get('orderId'))
        result = before_get(path, params)
        if path == '/fapi/v1/openAlgoOrders':
            for item in result: item.setdefault('actualQty','0.0')
        if path == '/fapi/v1/algoOrder':
            result.setdefault('actualPrice','0.0')
        return result
    case.x.get = read
    def assert_account(units):
        expected = Decimal('0.0001') * units
        assert case.x.amount == expected
        orders = list(case.x.orders.values())
        assert len({o['orderId'] for o in orders}) == len(orders)
        assert len({o['clientOrderId'] for o in orders}) == len(orders)
        assert sum(Decimal(o['executedQty']) * (1 if o['side'] == 'BUY' else -1)
                   for o in orders) == expected
        assert [o['side'] for o in orders].count('BUY') == 1
        assert all(o['symbol'] == 'BTCUSDT' and o['positionSide'] == 'LONG' for o in orders)
        reservation, = case.store.db.execute('SELECT reservation_id, state FROM risk_reservations')
        assert reservation[1] == ('COMMITTED' if expected else 'RELEASED')
        assert bool(case.store.active_session(reservation[0])) == bool(expected)
        active = [a for a in case.x.algos.values() if a['algoStatus'] == 'NEW']
        if not expected:
            assert not active
            assert all(o['status'] in ('FILLED', 'EXPIRED', 'CANCELED') for o in orders)
        elif exit_path.endswith('no_stop'):
            assert not case.x.algos
        else:
            stop_order, = [a for a in active if a['type'] == 'STOP_MARKET']
            assert (stop_order['side'], stop_order['positionSide']) == ('SELL', 'LONG')
            assert Decimal(stop_order['triggerPrice']) == 78000

    settings = replace(case.settings, local_auto_login=True)
    server = uvicorn.Server(uvicorn.Config(create_app(settings), host='127.0.0.1', port=20831, log_level='error'))
    api = threading.Thread(target=server.run,daemon=True)
    api.start()
    @contextmanager
    def factory(settings):
        store = StateStore(settings.execution_database)
        try: yield BotEngine(settings, case.x, store, case.engine.limits)
        finally: store.close()
    stop = threading.Event()
    def worker():
        def pause(_seconds):
            if stop.wait(.25):
                raise SystemExit()
        try: run_bot_worker(settings, execute=True, factory=factory, sleep=pause)
        except SystemExit: pass
    thread = threading.Thread(target=worker,daemon=True)
    thread.start()
    chrome = subprocess.Popen(['/opt/google/chrome/chrome','--headless','--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--remote-debugging-port=20832','--user-data-dir='+str(tmp_path/'profile'),'about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    seq=itertools.count(1)
    try:
        for _ in range(150):
            try:
                page=next(p for p in json.load(urlopen('http://127.0.0.1:20832/json/list')) if p['type']=='page' and p['url']=='about:blank')
                ws=websocket.create_connection(page['webSocketDebuggerUrl'],suppress_origin=True,timeout=4)
                break
            except (OSError,StopIteration): time.sleep(.1)
        else:
            raise AssertionError("Chrome did not expose the isolated tab")
        def cdp(method,**params):
            n=next(seq); ws.send(json.dumps(dict(id=n,method=method,params=params)))
            while True:
                result=json.loads(ws.recv())
                if result.get('method') == 'Runtime.exceptionThrown':
                    print('JS ERROR',result['params']['exceptionDetails'].get('exception'),flush=True)
                if result.get('id')==n:return result['result']
        def js(expr):
            evaluation = cdp('Runtime.evaluate', expression=expr, returnByValue=True)
            assert 'exceptionDetails' not in evaluation, evaluation.get('exceptionDetails')
            return evaluation['result'].get('value')
        def wait(expr):
            for _ in range(165):
                if js(expr):return
                time.sleep(.2)
            raise AssertionError((expr,js('document.body.innerText.slice(-1300)'),[(j['action'],j['state'],j.get('error_code')) for j in case.inbox.recent()[:6]]))
        def click(title):
            wait("(()=>{let e=Array.from(document.querySelectorAll('button')).find(e=>e.textContent.trim()==="+json.dumps(title)+" && e.offsetWidth && !e.disabled);if(e){e.click();return true}})()")
        def fill(name,value):
            wait("(()=>{let e=document.querySelector('input[name="+name+"]');if(!e)return;Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,"+json.dumps(value)+");e.dispatchEvent(new Event('input',{bubbles:true}));return true})()")
        def confirm():
            wait("(()=>{let e=document.querySelector('dialog[open] input[type=checkbox]');if(e&&!e.disabled){if(!e.checked)e.click();return true}})()")
            click('Demo hesabında uygula')
        cdp('Runtime.enable')
        cdp('Network.enable')
        for _ in range(150):
            if server.started or not api.is_alive():
                break
            time.sleep(.1)
        assert server.started
        navigation = cdp('Page.navigate',url='http://127.0.0.1:20831/?view=bot')
        assert not navigation.get('errorText'), navigation
        click('Yeni işlem')
        fill('entry','80000');fill('amount','80')
        if exit_path.endswith('no_stop'):
            for label in ('Stop Loss', 'Take Profit'):
                wait("(()=>{let e=Array.from(document.querySelectorAll('label')).find(e=>e.textContent.trim()==='"+label+"')?.querySelector('input');if(e){if(e.checked)e.click();return !e.checked}})()")
        else:
            wait("(()=>{let e=Array.from(document.querySelectorAll('label')).find(e=>e.textContent.trim()==='Stop Loss')?.querySelector('input');if(e){if(!e.checked)e.click();return true}})()")
            fill('stop','78000')
            if js("!!document.querySelector('input[name=target]')"):fill('target','84000')
        if not exit_path.startswith('gradual'):
            wait("(()=>{let e=document.querySelector('input[name=keep-remainder]');if(!e)return false;if(e.checked)e.click();return !e.checked})()")
        click('Hesapta ön kontrol yap')
        if exit_path.startswith('gradual'):
            wait("document.querySelector('dialog[open]')?.innerText.includes('Kısmi dolumda kalan miktar aynı emirde bekler')")
        if exit_path.startswith('partial_log'):
            wait("document.querySelector('dialog[open]')?.innerText.includes('Limit emri kısmen gerçekleşirse')")
        confirm()
        if lost_result:
            if storage:
                click('Talebi Kayıtlar bölümünde incele')
            else:
                thread.join(10)
                assert not thread.is_alive() and case.inbox.show(deferred[0])['state']=='RUNNING'
                thread = threading.Thread(target=worker,daemon=True)
                thread.start()
            cdp('Page.reload')
            time.sleep(1)
            click('Kayıtlar')
            wait("Array.from(document.querySelectorAll('article')).some(a=>a.innerText.includes('Kullanıcı onayı') && a.innerText.includes('Bekleyen miktar'))")
            assert case.inbox.show(deferred[0])['error_code']==('BOT_STORAGE_UNAVAILABLE' if storage else 'WORKER_INTERRUPTED')
            assert js("document.body.innerText.includes('Hesap bölümünde emirleri')" if storage else "document.body.innerText.includes('Talep yeniden gönderilmedi')")
            assert js("document.body.innerText.includes('inceleme bekleyen')")
        if exit_path == 'entry_loss':
            wait("document.querySelector('dialog[open]')?.innerText.includes('Borsa yanıtı doğrulanamadı')")
            assert [j['state'] for j in case.inbox.recent() if j['action']=='CONFIRM'] == ['NEEDS_REVIEW']
            click('Talebi Kayıtlar bölümünde incele')
        wait("document.body.innerText.includes('Kalıcı iş günlüğü')")
        if exit_path in ('gradual', 'gradual_no_stop'):
            wait("document.body.innerText.includes('Bekleyen miktar')")
            order = next(iter(case.x.orders.values()))
            assert order['status']=='PARTIALLY_FILLED' and 0 < case.x.amount < Decimal(order['origQty'])
            if exit_path.endswith('no_stop'):
                assert not case.x.algos
            else:
                assert any(a['algoStatus']=='NEW' and a['type']=='STOP_MARKET' for a in case.x.algos.values())
            cdp('Page.reload')
            time.sleep(1)
            wait("document.body.innerText.includes('Bekleyen miktar')")
            stop.set()
            thread.join(8)
            assert not thread.is_alive()
            delta = Decimal(order['origQty']) - case.x.amount
            case.x.trades.append(dict(orderId=order['orderId'],qty=str(delta),side=order['side']))
            case.x.amount += delta
            order.update(status='FILLED',executedQty=order['origQty'],updateTime=order['updateTime']+1)
            stop = threading.Event()
            thread = threading.Thread(target=worker,daemon=True)
            thread.start()
            wait("document.body.innerText.includes('Giriş tamamen gerçekleşti')")
            if lost_result:
                wait("Array.from(document.querySelectorAll('article')).some(a=>a.innerText.includes('Kullanıcı onayı') && a.innerText.includes('Giriş tamamen gerçekleşti')) && !document.body.innerText.includes('inceleme bekleyen')")
                assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='COMMITTED'
            assert sum(path.endswith('/order') and m in ('POST','DELETE') for m,path,_ in case.x.calls)==1
            assert_account(9)
            return
        if exit_path.startswith('partial_log'):
            check = "Array.from(document.querySelectorAll('article')).some(a=>a.innerText.includes('Kullanıcı onayı') && a.innerText.includes('İptal edilen miktar') && a.innerText.includes('kısmi gerçekleşme üzerine'))"
            wait(check)
            order = next(iter(case.x.orders.values()))
            assert order['status'] == 'CANCELED' and 0 < case.x.amount < Decimal(order['origQty'])
            assert Decimal(order['executedQty']) == case.x.amount
            if exit_path.endswith('no_stop'):
                assert not case.x.algos
            assert js("document.body.innerText.includes('Gerçekleşen miktar " + order['executedQty'] + " / " + order['origQty'] + "')")
            cdp('Page.reload')
            time.sleep(1)
            wait(check)
            assert sum(m == 'POST' and path.endswith('/order') for m,path,_ in case.x.calls) == 1
            assert_account(4)
            return
        if exit_path == 'cancel_log':
            wait("document.body.innerText.includes('Kullanıcı onayı')")
            with case.store.db:
                case.store.db.execute("UPDATE plan_versions SET approval_until=? WHERE session_id IS NOT NULL", (time.time()-1,))
            time.sleep(3)
            assert next(iter(case.x.orders.values()))['status'] == 'NEW'
            assert len(case.x.calls) == 1
            with case.store.db:
                case.store.db.execute("UPDATE control SET value=json_set(value,'$[2]',json_extract(value,'$[1]')) WHERE name LIKE 'plan_clock:plan:%'")
            check = "Array.from(document.querySelectorAll('article')).some(a=>a.innerText.includes('Kullanıcı onayı') && a.innerText.includes('Pozisyon açılmadı') && a.innerText.includes('süresi dolduğu'))"
            wait(check)
            cdp('Page.reload')
            time.sleep(1)
            wait(check)
            assert case.x.amount == 0
            if lost_result:
                assert not js("document.body.innerText.includes('inceleme bekleyen')")
                assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='RELEASED'
                assert len(case.x.orders)==1
            assert sum(m == "DELETE" and path.endswith("/order") for m,path,_ in case.x.calls) == 1
            assert_account(0)
            return
        click('Hesap')
        if exit_path.startswith('overlap'):
            wait("document.body.innerText.includes('dolmayan toplamı 0.0002')")
            stop.set()
            thread.join(8)
            assert not thread.is_alive()
            entry, sale = case.x.orders.values()
            assert [p['origClientOrderId'] for p in cancels]==[entry['clientOrderId']]
            assert case.x.amount==Decimal('0.0002') and sale['status']=='PARTIALLY_FILLED'
            if exit_path == 'overlap_gap':
                assert not case.x.algos
                assert js("document.body.innerText.includes('Etkin stop doğrulanmadı. Kapanış henüz doğrulanmadı.')")
                assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='COMMITTED'
                entry.update(status='CANCELED', updateTime=entry['updateTime']+1)
                sale.update(status='EXPIRED', updateTime=sale['updateTime']+1)
                case.x.partial = False
                stop = threading.Event()
                thread = threading.Thread(target=worker, daemon=True)
                thread.start()
                wait("document.body.innerText.includes('Risk rezervi bırakıldı.')")
                assert case.x.amount == 0 and len(cancels)==1
                assert [o['origQty'] for o in case.x.orders.values()]==['0.0009','0.0004','0.0002']
                assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='RELEASED'
                assert_account(0)
                return
            assert any(a['type']=='STOP_MARKET' and a['algoStatus']=='NEW'
                       and str(a['closePosition']).lower()=='true' for a in case.x.algos.values())
            # The remainder fills while the worker is down. Entry DELETE was lost.
            entry.update(status='FILLED', executedQty=entry['origQty'], updateTime=entry['updateTime']+1)
            case.x.trades.append(dict(orderId=entry['orderId'],side='BUY',qty='0.0005'))
            case.x.amount += Decimal('0.0005')
            case.x.partial = False
            if exit_path in ('overlap_manual','overlap_close','overlap_expired'):
                case.x.price='80000'
            stop = threading.Event()
            thread = threading.Thread(target=worker, daemon=True)
            thread.start()
            cdp('Page.reload')
            time.sleep(1)
            click('Hesap')
            # The position changed while the worker was offline. A page reload
            # may restore a cached snapshot, so request a fresh account read.
            click('Hesabı yenile')
            if exit_path=='overlap':
                wait("document.body.innerText.includes('0.0009 / 0.0009') && document.body.innerText.includes('dolmayan toplamı 0.0002')")
                assert case.x.amount == Decimal('0.0002')
                assert [o['origQty'] for o in case.x.orders.values()]==['0.0009','0.0004','0.0005']
                assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='COMMITTED'
                assert_account(2)
                return
        protected_session = """Array.from(document.querySelectorAll('article.bot-live-session')).some(a =>
            a.innerText.includes('BTCUSDT · v2 · PROTECTED') &&
            a.innerText.includes('Giriş gerçekleşmesi') &&
            a.innerText.includes('Son oturum kaydında stop etkin.'))"""
        wait(protected_session)
        assert case.x.amount > 0 and any(a['algoStatus']=='NEW' and a['type']=='STOP_MARKET' for a in case.x.algos.values())
        case.x.partial=False
        if cancels:
            stop.set()
            thread.join(8)
            assert not thread.is_alive()
            stop = threading.Event()
            thread = threading.Thread(target=worker, daemon=True)
            thread.start()
        cdp('Page.reload')
        time.sleep(1)
        wait(protected_session)
        assert any(a['algoStatus']=='NEW' and a['type']=='STOP_MARKET' for a in case.x.algos.values())
        if exit_path in ('overlap_manual','overlap_close','overlap_expired'):
            wait("document.body.innerText.includes('Bu emirlerin dışında kalan pozisyon 0.0005')")
            assert case.x.amount==Decimal('0.0007') and len(case.x.orders)==2
        elif advancing:
            print('OBSERVATIONS',progress,flush=True)
            assert js("document.body.innerText.includes('0.0009 / 0.0009')")
            assert progress == ['0',4,1]
        else:
            assert js("document.body.innerText.includes('0.0004 / 0.0009')")
            if exit_path == 'pending':
                assert js("document.body.innerText.includes('Giriş iptali teyit bekliyor')")
                order = next(iter(case.x.orders.values()))
                assert order['status'] == 'PARTIALLY_FILLED'
                assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='COMMITTED'
                # The original cancellation finally takes effect on the broker.
                order.update(status='CANCELED', updateTime=order['updateTime']+1)
                wait("document.body.innerText.includes('Kalan giriş iptal edildi')")
            if exit_path in ('pending_close', 'pending_reduce', 'pending_late', 'gradual_manual','gradual_native'):
                order = next(iter(case.x.orders.values()))
                assert order['status'] == 'PARTIALLY_FILLED'
                case.x.partial = False
            else:
                assert js("document.body.innerText.includes('Kalan giriş iptal edildi')")
                assert next(iter(case.x.orders.values()))['status']=='CANCELED'
        sid = case.store.sessions()[0]['id']
        if exit_path in ('outage', 'entry_loss'):
            assert failed_reads
            click('İzlemeye dönüşü incele')
            confirm()
            wait("document.body.innerText.includes('Kalıcı iş günlüğü')")
            click('Hesap')
            wait("document.body.innerText.includes('Giriş gerçekleşmesi') && !document.body.innerText.includes('İzlemeye dönüşü incele')")
        if exit_path == 'expired_child':
            stop.set()
            thread.join(8)
            assert not thread.is_alive()
            parent = next(a for a in case.x.algos.values() if a['type']=='STOP_MARKET')
            case.x.price = '77900'
            case.x.orders['zero'] = dict(clientOrderId='zero', orderId=2, symbol='BTCUSDT',
                positionSide='LONG', side='SELL', type='MARKET', status='EXPIRED', origQty='0.0004',
                executedQty='0', avgPrice='0', updateTime=int(time.time()*1000))
            parent.update(algoStatus='FINISHED', actualOrderId='2', updateTime=parent['updateTime']+1)
            case.x.price = '80500'
            stop = threading.Event()
            thread = threading.Thread(target=worker,daemon=True)
            thread.start()
            for _ in range(150):
                if len(case.x.algos) > 2:
                    break
                time.sleep(.1)
            replacement, = [a for a in case.x.algos.values() if a['type']=='STOP_MARKET' and a['algoStatus']=='NEW']
            assert replacement['clientAlgoId'] != parent['clientAlgoId'] and replacement['triggerPrice']=='78000'
            cdp('Page.reload')
            time.sleep(1)
            click('Hesap')
            wait(protected_session + " && document.body.innerText.includes('Doğrulanan net miktar 0.0004')")
            assert len(case.x.orders)==2 and case.x.amount==Decimal('0.0004')
            assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='COMMITTED'
            # A separate user close must still work after renewal.
        if exit_path in ('native', 'gradual_native'):
            stop_order = next(a for a in case.x.algos.values() if a['type']=='STOP_MARKET')
            child = case.x.request('POST','/fapi/v1/order',dict(newClientOrderId='native-child',
                symbol='BTCUSDT',side='SELL',positionSide='LONG',type='MARKET',quantity=str(case.x.amount)))
            stop_order.update(algoStatus='FINISHED', actualOrderId=str(child['orderId']), updateTime=stop_order['updateTime']+1)
            wait("document.body.innerText.includes('Risk rezervi bırakıldı.')")
            assert js("document.body.innerText.includes('stop emri tetiklendi')")
            assert case.x.amount == 0 and not case.store.active_session(sid)
            if exit_path == 'gradual_native':
                assert order['status'] == 'CANCELED'
                assert len(case.x.orders) == 2
            print('NATIVE STOP RELEASED')
            assert_account(0)
            return
        click('Yönetim')
        time.sleep(.5)
        def select(value):
            wait("(()=>{let e=Array.from(document.querySelectorAll('.bot-live-commands select')).find(e=>[...e.options].some(o=>o.value==="+json.dumps(value)+"));if(!e)return;e.value="+json.dumps(value)+";e.dispatchEvent(new Event('change',{bubbles:true}));return true})()")
        if exit_path in ('overlap_manual','pending_reduce'):
            select('REDUCE_POSITION')
            fill('quantity','50')
        else:
            select('CLOSE_POSITION')
        sid = case.store.sessions()[0]['id']
        select(sid)
        click('Hesapta ön kontrol yap')
        confirm()
        if exit_path == 'no_fill':
            wait("document.body.innerText.includes('Gerçekleşme yok') && document.body.innerText.includes('Emir dolmadan sona erdi.')")
            assert not js("document.body.innerText.includes('Risk rezervi bırakıldı.')")
            assert case.store.active_session(sid) and case.x.amount==Decimal('0.0004')
            assert len(case.x.orders)==2 and case.store.db.execute('select state from risk_reservations').fetchone()[0]=='COMMITTED'
            assert any(a['type']=='STOP_MARKET' and a['algoStatus']=='NEW' for a in case.x.algos.values())
            assert_account(4)
            return
        if exit_path in ('overlap_expired', 'pending_late'):
            if exit_path == 'overlap_expired':
                wait("document.body.innerText.includes('önceki azaltma emrinin sonucu bekleniyor')")
                sale.update(status='EXPIRED',updateTime=sale['updateTime']+1)
                left = Decimal('0.0002')
            else:
                wait("document.body.innerText.includes('Pozisyon azaldı, giriş sonucu bekleniyor')")
                stop.set()
                thread.join(8)
                assert not thread.is_alive() and case.x.amount == 0
                order.update(status='FILLED', executedQty=order['origQty'], updateTime=order['updateTime']+1)
                left = Decimal('0.0005')
                case.x.trades.append(dict(orderId=order['orderId'],side='BUY',qty=str(left)))
                case.x.amount += left
                stop = threading.Event()
                thread = threading.Thread(target=worker, daemon=True)
                thread.start()
            writes = len(case.x.orders)
            wait("document.body.innerText.includes('Kapanış tamamlanmadı')")
            assert case.store.active_session(sid) and len(case.x.orders)==writes and case.x.amount==left
            assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='COMMITTED'
            assert any(a['type']=='STOP_MARKET' and a['algoStatus']=='NEW' for a in case.x.algos.values())
            click('Yönetim')
            select('CLOSE_POSITION')
            select(sid)
            click('Hesapta ön kontrol yap')
            confirm()
            wait("document.body.innerText.includes('Risk rezervi bırakıldı.')")
            assert len(case.x.orders)==writes+1 and case.x.amount==0
            assert Decimal(list(case.x.orders.values())[-1]['origQty'])==left
            assert_account(0)
            return
        if exit_path == 'overlap_close':
            wait("document.body.innerText.includes('önceki azaltma emrinin sonucu bekleniyor')")
            assert case.x.amount==Decimal('0.0002') and len(cancels)==1
            assert [o['origQty'] for o in case.x.orders.values()]==['0.0009','0.0004','0.0005']
            assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='COMMITTED'
            sale.update(status='FILLED',executedQty=sale['origQty'],updateTime=sale['updateTime']+1)
            case.x.trades.append(dict(orderId=sale['orderId'],side='SELL',qty='0.0002'))
            case.x.amount-=Decimal('0.0002')
            wait("document.body.innerText.includes('Risk rezervi bırakıldı.') && document.body.innerText.includes('Emir kısmen gerçekleşti.')")
            assert case.store.db.execute("select json_extract(result,'$.phase') from exchange_commands where operation='CLOSE_POSITION'").fetchone()[0]=='PARTIAL_FILL'
            assert len(case.x.orders)==3 and not case.store.active_session(sid)
            assert_account(0)
            return
        if exit_path == 'overlap_manual':
            wait("document.body.innerText.includes('REDUCE_POSITION · Uygulandı')")
            assert case.x.amount==Decimal('0.0004') and len(cancels)==1
            assert [o['origQty'] for o in case.x.orders.values()]==['0.0009','0.0004','0.0003']
            assert sale['status']=='PARTIALLY_FILLED' and case.store.active_session(sid)
            assert_account(4)
            return
        if exit_path == 'pending_reduce':
            wait("document.body.innerText.includes('REDUCE_POSITION · Uygulandı')")
            assert str(case.x.amount)=='0.0002' and case.store.active_session(sid)
            assert len(cancels)==1 and order['status']=='PARTIALLY_FILLED'
            assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='COMMITTED'
            assert [a['algoStatus'] for a in case.x.algos.values() if a['type']=='STOP_MARKET']==['NEW']
            assert sum(m=='POST' and p.endswith('/order') for m,p,_ in case.x.calls)==2
            assert_account(2)
            return
        if exit_path == 'pending_close':
            wait("document.body.innerText.includes('Pozisyon azaldı, giriş sonucu bekleniyor')")
            assert case.x.amount == 0 and case.store.active_session(sid)
            assert case.store.db.execute('select state from risk_reservations').fetchone()[0]=='COMMITTED'
            assert len(cancels)==1
            if offline_close:
                [(cid,)] = case.store.db.execute("select command_id from exchange_commands where operation='CLOSE_POSITION'")
                deferred.append(cid)
                cdp('Network.emulateNetworkConditions',offline=True,latency=0,downloadThroughput=-1,uploadThroughput=-1)
            order.update(status='CANCELED', updateTime=order['updateTime']+1)
        if exit_path == 'interrupted':
            thread.join(8)
            assert deferred and not thread.is_alive()
            cdp('Network.emulateNetworkConditions',offline=True,latency=0,downloadThroughput=-1,uploadThroughput=-1)
            thread = threading.Thread(target=worker,daemon=True)
            thread.start()
        if exit_path == 'interrupted' or offline_close:
            for _ in range(100):
                if case.store.db.execute('select state from exchange_commands where command_id=?',deferred).fetchone()[0]=='APPLIED':
                    break
                time.sleep(.1)
            else:
                pytest.fail('Close did not settle while the browser was offline')
            if stopped:
                stop.set()
                thread.join(8)
                assert not thread.is_alive()
            cdp('Network.emulateNetworkConditions',offline=False,latency=0,downloadThroughput=-1,uploadThroughput=-1)
            cdp('Page.reload')
            time.sleep(1)
            click('Kayıtlar')
            if stopped:
                wait("document.body.innerText.includes('Hesap bağlantısı kapalı') && document.body.innerText.includes('Son doğrulanmış kayıt')")
        wait("document.body.innerText.includes('Risk rezervi bırakıldı.') && document.body.innerText.includes('Emir tamamen gerçekleşti.')")
        wait("Array.from(document.querySelectorAll('.bot-live-session p')).some(p=>p.innerText.includes('Güncel kapanış sonucu') && p.innerText.includes('Emir tamamen gerçekleşti.'))")
        assert case.store.db.execute("select json_extract(result,'$.phase') from exchange_commands where operation='CLOSE_POSITION'").fetchone()[0]=='FULL_FILL'
        if exit_path == 'gradual_manual':
            assert order['status'] == 'CANCELED'
            assert sum(m=='DELETE' and path.endswith('/order') for m,path,_ in case.x.calls)==1
        if deferred:
            assert js("Array.from(document.querySelectorAll('.bot-live-session p')).some(p=>p.innerText.includes('Güncel kapanış sonucu') && p.innerText.includes("+json.dumps(deferred[0])+"))")
            assert not js("document.body.innerText.includes('İnceleme bekleyen işler var')")
        if exit_path in ('lost','pending','outage'):
            assert len(cancels)==1
            assert sum(p.endswith('/algoOrder') and m=='POST' and a['type']=='STOP_MARKET' for m,p,a in case.x.calls)==1
        assert case.x.amount == 0
        assert sum(m=='POST' and p.endswith('/order') for m,p,_ in case.x.calls)==2
        if exit_path == 'expired_child':
            assert js("document.body.innerText.includes('bağlı emir hiç dolmadı')")
        else:
            assert not js("document.body.innerText.includes('stop emri tetiklendi')")
        assert not case.store.active_session(sid)
        assert case.store.db.execute('select state from risk_reservations where reservation_id=?',(sid,)).fetchone()[0]=='RELEASED'
        if advancing:
            assert len(deferred)==1
            assert case.store.db.execute('select state from exchange_commands where command_id=?',deferred).fetchone()[0]=='APPLIED'
        assert_account(0)
        print('MANUAL CLOSE RELEASED')
    finally:
        stop.set();thread.join(8);chrome.terminate();chrome.wait(timeout=8);server.should_exit=True
        api.join(5)
        case.doCleanups()
