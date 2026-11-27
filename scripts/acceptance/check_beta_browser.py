"""Real local TLS/WSS and built UI, synthetic market only, no Binance connection."""
import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def serve(folder, port, public_origin=None, http_backend=False):
    from types import SimpleNamespace
    from unittest.mock import patch
    import uvicorn
    from agentrader.api.app import create_app
    from agentrader.application.settings import WebSettings
    from agentrader.shared.locking import execution_lock
    from agentrader.shared.market_data import INTERVALS
    from scripts.chart.demo_browser_fixture import fixture_packet, fixture_response

    class Market:
        item = dict(symbol='BTCUSDT', base_asset='BTC', quote_asset='USDT', tick_size='0.1', contract_type='PERPETUAL')
        def catalog(self):
            return fixture_response('/api/markets', {'markets':[self.item], 'intervals':['15m']})
        def selection(self, symbol, interval):
            assert symbol == 'BTCUSDT' and interval in INTERVALS
            return self.item
        def history(self, symbol, interval, **kwargs):
            return fixture_response(f'/api/candles?symbol={symbol}&interval={interval}', {'candles':[], 'has_more':False})

    class State:
        def __init__(self, symbol, interval):
            self.symbol, self.interval = symbol, interval
        def subscribe(self, callback):
            # This fixture is static. Production feeds notify on real changes;
            # the endpoint's periodic freshness check supplies fixture heartbeats.
            return lambda: None
        def packet(self, *args, unchanged=None):
            if unchanged is not None:
                return None
            step = INTERVALS[self.interval]//1000
            now = int(time.time())//step*step
            rows = [dict(time=now-(299-i)*step, open=100+i*.1, high=110+i*.1, low=90+i*.1,
                         close=105+i*.1, volume=10+i, quote_volume=1000,
                         close_time=(now-(298-i)*step)*1000-1, closed=i<299) for i in range(300)]
            return fixture_packet(dict(type='snapshot',symbol=self.symbol,interval=self.interval,
                                       generation=1,sequence=1,status='LIVE',received_at=int(time.time()*1000),
                                       candles=rows,market=Market.item))

    class Hub:
        def acquire(self, symbol, interval):
            return SimpleNamespace(state=State(symbol,interval))
        def binding_context(self, *args):
            return None
        def release(self, feed):
            pass
        def close(self):
            pass

    settings = WebSettings(application_database=folder/'app.sqlite3', execution_database=folder/'execution.sqlite3',
                           market_database=folder/'market.sqlite3', token=os.environ['BETA_SMOKE_TOKEN'],
                           owner='beta-smoke', public_origin=public_origin or f'https://127.0.0.1:{port}')
    with patch('agentrader.shared.config.Config.load', side_effect=AssertionError('CREDENTIAL_ACCESS_FORBIDDEN')), \
            patch('agentrader.shared.exchange.DemoExchange.request', side_effect=AssertionError('EXCHANGE_IO_FORBIDDEN')), \
            execution_lock(settings.application_database.with_suffix('.sqlite3.api.lock')):
        uvicorn.run(create_app(settings, market=Market(), hub=Hub()), host='127.0.0.1', port=port,
                    ssl_certfile=None if http_backend else str(folder/'cert.pem'),
                    ssl_keyfile=None if http_backend else str(folder/'key.pem'),
                    ws='wsproto', proxy_headers=False, access_log=False, log_level='error')


def linux_path(path):
    value = Path(path).resolve().as_posix()
    return '/mnt/'+value[0].lower()+value[2:] if os.name == 'nt' else value


def run():
    from playwright.sync_api import sync_playwright
    from scripts.chart.measure_chart_interactions import INSPECT
    out = ROOT/'reports/customer-beta-20261121'
    out.mkdir(parents=True, exist_ok=True)
    (ROOT/'.tmp').mkdir(exist_ok=True)
    result = dict(schema='beta-browser/1', passed=False, transport='REAL_LOCAL_TLS_WSS',
                  certificate='SELF_SIGNED_TEST_ONLY', market='SYNTHETIC_ONLY',
                  authenticated_exchange_acceptance='NOT_RUN', financial_exchange_actions_performed=False)
    with tempfile.TemporaryDirectory(prefix='beta-browser-', dir=ROOT/'.tmp') as name:
        folder = Path(name)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            port = sock.getsockname()[1]
        origin = f'https://127.0.0.1:{port}'
        openssl = ['wsl','-d','Ubuntu-24.04','--exec','openssl'] if os.name == 'nt' else ['openssl']
        subprocess.run(openssl+['req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=127.0.0.1',
                               '-addext','subjectAltName=IP:127.0.0.1','-keyout',linux_path(folder/'key.pem'),
                               '-out',linux_path(folder/'cert.pem')], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        token = secrets.token_urlsafe(32)
        env = {k:v for k,v in os.environ.items() if not k.startswith(('BINANCE_','AGENTRADER_'))}
        env['BETA_SMOKE_TOKEN'] = token
        server = subprocess.Popen([sys.executable,__file__,'--serve',str(folder),'--port',str(port)],cwd=ROOT,env=env,
                                  stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            for _ in range(150):
                if server.poll() is not None:
                    raise RuntimeError('TEST_SERVER_FAILED')
                with socket.socket() as sock:
                    if sock.connect_ex(('127.0.0.1',port)) == 0:
                        break
                time.sleep(.1)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                context = browser.new_context(ignore_https_errors=True, viewport={'width':1400,'height':1000})
                page = context.new_page()
                errors, frames = [], []
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.on('websocket',lambda ws:ws.on('framereceived',lambda frame:frames.append(frame)))
                page.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
                page.goto(origin)
                page.get_by_label('Davet erişim anahtarı').fill('wrong')
                page.get_by_role('button',name='Çalışma alanını aç').click()
                page.get_by_role('alert').filter(has_text='Giriş doğrulanamadı').wait_for()
                assert page.evaluate("fetch('/api/markets').then(r=>r.status)") == 401
                page.get_by_label('Davet erişim anahtarı').fill(token)
                page.get_by_role('button',name='Çalışma alanını aç').click()
                page.wait_for_function("document.querySelector('.shell-state')!==null")
                try:
                    page.wait_for_function('() => { const v=('+INSPECT+')(); return v?.renderedBars===300; }')
                except Exception:
                    result['chart_diagnostic']=page.evaluate('() => {const v=('+INSPECT+')();return {state:document.querySelector(".shell-state")?.textContent,bars:v?.barCount,rendered:v?.renderedBars};}')
                    result['received_frames']=len(frames)
                    page.screenshot(path=str(out/'browser-failure.png'))
                    raise
                assert frames and any('snapshot' in str(frame) for frame in frames)
                cookies = context.cookies()
                assert any(c['httpOnly'] and c['secure'] and c['sameSite']=='Strict' for c in cookies)
                stored = page.evaluate('JSON.stringify([Object.entries(localStorage),Object.entries(sessionStorage)])')
                assert token not in stored and token not in page.url
                page.screenshot(path=str(out/'browser-desktop.png'))
                page.set_viewport_size({'width':390,'height':844})
                page.wait_for_timeout(200)
                close=page.get_by_label('Yan paneli kapat',exact=True)
                if close.is_visible():close.click()
                chart=page.locator('.chart-host').bounding_box()
                assert chart and chart['width']>=300 and chart['height']>200
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                page.screenshot(path=str(out/'browser-mobile.png'))
                assert page.evaluate("fetch('/api/session',{method:'DELETE'}).then(r=>r.status)") == 200
                page.reload()
                page.get_by_label('Davet erişim anahtarı').wait_for()
                assert page.evaluate("fetch('/api/markets').then(r=>r.status)") == 401
                assert not errors
                result.update(passed=True, browser=browser.version, rendered_candles=300,
                              login_logout=True, secure_cookie=True, secret_storage=False,
                              real_wss_frames=len(frames), mobile_overflow=False, page_errors=len(errors))
                browser.close()
        except Exception as error:
            result['error_type'] = type(error).__name__
        finally:
            server.terminate()
            try:
                server.wait(timeout=20)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=10)
    (out/'browser.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--serve',type=Path)
    parser.add_argument('--port',type=int)
    parser.add_argument('--public-origin')
    parser.add_argument('--http-backend',action='store_true')
    args=parser.parse_args()
    if args.serve:
        serve(args.serve,args.port,args.public_origin,args.http_backend)
    else:
        raise SystemExit(run())
