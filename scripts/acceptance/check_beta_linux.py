"""Validate deploy templates with Linux tools in an isolated directory, no service install."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import hashlib
import os
import secrets
import socket
import time
import ssl
import http.client
import sys


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        return sock.getsockname()[1]


def proxy_smoke(folder,nginx,conf,upstream,tls_port):
    import websocket
    token=secrets.token_urlsafe(32)
    origin=f'https://beta.example.com:{tls_port}'
    authority=f'beta.example.com:{tls_port}'
    env={k:v for k,v in os.environ.items() if not k.startswith(('BINANCE_','AGENTRADER_'))}
    env['BETA_SMOKE_TOKEN']=token
    server=subprocess.Popen([sys.executable,'scripts/acceptance/check_beta_browser.py','--serve',str(folder),
                             '--port',str(upstream),'--public-origin',origin,'--http-backend'],cwd=ROOT,env=env,
                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    proxy=None
    try:
        for _ in range(150):
            if server.poll() is not None:raise RuntimeError('PROXY_BACKEND_FAILED')
            with socket.socket() as sock:
                if sock.connect_ex(('127.0.0.1',upstream))==0:break
            time.sleep(.1)
        proxy=subprocess.Popen([str(nginx),'-p',str(folder),'-c',str(conf),'-g','daemon off;'],
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(50):
            if proxy.poll() is not None:raise RuntimeError('PROXY_FAILED')
            with socket.socket() as sock:
                if sock.connect_ex(('127.0.0.1',tls_port))==0:break
            time.sleep(.1)
        def request(method,path,headers=None):
            connection=http.client.HTTPSConnection('127.0.0.1',tls_port,context=ssl._create_unverified_context(),timeout=5)
            connection.request(method,path,headers={'Host':authority,**(headers or {})})
            response=connection.getresponse()
            status,cookie,body=response.status,response.getheader('Set-Cookie'),response.read()
            connection.close()
            return status,cookie,body
        assert request('GET','/api/markets')[0]==401
        assert request('GET','/api/markets',{'Host':'evil.example.com'})[0]==400
        status,cookie,_=request('POST','/api/session',{'Authorization':'Bearer '+token,'Origin':origin})
        assert status==200 and 'Secure' in cookie and 'HttpOnly' in cookie
        cookie=cookie.split(';')[0]
        assert request('GET','/api/markets',{'Cookie':cookie,'Origin':origin})[0]==200
        assert request('GET','/api/markets',{'Cookie':cookie,'Origin':'https://evil.example.com'})[0]==403
        ws=websocket.create_connection(f'wss://127.0.0.1:{tls_port}/api/market-stream?symbol=BTCUSDT&interval=15m',
                                       host=authority,origin=origin,cookie=cookie,sslopt={'cert_reqs':ssl.CERT_NONE},
                                       timeout=5,http_no_proxy=['127.0.0.1'])
        try:
            packet=json.loads(ws.recv())
            assert packet['type']=='snapshot' and len(packet['candles'])==300
        finally:ws.close()
        assert request('DELETE','/api/session',{'Cookie':cookie,'Origin':origin})[0]==200
        return 'PASSED_REAL_LINUX_NGINX_HTTP_WSS'
    finally:
        for process in (proxy,server):
            if process:
                process.terminate()
                try:process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    process.kill();process.wait(timeout=10)

ROOT = Path(__file__).resolve().parents[2]


def run():
    out = ROOT/'reports/customer-beta-20261121'
    out.mkdir(parents=True,exist_ok=True)
    result = dict(schema='beta-linux/1',passed=False,system_services_installed=False,
                  production_tls_acceptance='NOT_RUN',financial_exchange_actions_performed=False)
    with tempfile.TemporaryDirectory(prefix='agentrader-linux-') as name:
        folder = Path(name)
        try:
            # Download/extract one distro package without root or apt installation.
            subprocess.run(['apt-get','download','nginx'],cwd=folder,check=True,capture_output=True,timeout=90)
            package = next(folder.glob('nginx_*.deb'))
            subprocess.run(['dpkg-deb','-x',str(package),str(folder/'package')],check=True,capture_output=True)
            nginx = folder/'package/usr/sbin/nginx'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                            '-subj','/CN=beta.example.com','-keyout',str(folder/'key.pem'),'-out',str(folder/'cert.pem')],
                           check=True,capture_output=True)
            text = (ROOT/'deploy/beta/nginx.conf').read_text()
            plain_port,tls_port,upstream=free_port(),free_port(),free_port()
            text = text.replace('/etc/letsencrypt/live/beta.example.com/fullchain.pem',str(folder/'cert.pem'))
            text = text.replace('/etc/letsencrypt/live/beta.example.com/privkey.pem',str(folder/'key.pem'))
            text = text.replace('listen 80;',f'listen 127.0.0.1:{plain_port};').replace('listen 443 ssl;',f'listen 127.0.0.1:{tls_port} ssl;')
            text = text.replace('http://127.0.0.1:8765',f'http://127.0.0.1:{upstream}')
            conf = folder/'nginx.conf'
            conf.write_text(f'pid {folder}/nginx.pid;\nerror_log stderr;\nevents {{}}\nhttp {{\n'
                            f'access_log off;\nclient_body_temp_path {folder}/body;\n'
                            f'proxy_temp_path {folder}/proxy;\nfastcgi_temp_path {folder}/fastcgi;\n'
                            f'uwsgi_temp_path {folder}/uwsgi;\nscgi_temp_path {folder}/scgi;\n{text}\n}}\n')
            subprocess.run([str(nginx),'-t','-p',str(folder),'-c',str(conf)],check=True,capture_output=True)
            result['nginx_syntax']='PASSED'
            result['proxy_runtime']=proxy_smoke(folder,nginx,conf,upstream,tls_port)
            installed=json.loads(subprocess.run([sys.executable,'-m','pip','list','--format=json'],capture_output=True,text=True,check=True).stdout)
            installed={p['name'].lower():p['version'] for p in installed}
            for pin in (ROOT/'deploy/beta/requirements-linux.lock').read_text().splitlines():
                if pin and not pin.startswith('#'):
                    name,version=pin.split('==')
                    if installed.get(name.lower())!=version:raise RuntimeError('LINUX_DEPENDENCY_LOCK_DRIFT')
            result['linux_dependency_lock']='VERIFIED'
            units=[]
            for source in sorted((ROOT/'deploy/beta').glob('*')):
                if source.suffix not in ('.service','.timer'):
                    continue
                target=folder/source.name
                # Same directives/arguments, substitute only installation paths.
                text=source.read_text().replace('/opt/agentrader/current/.venv/bin/python','/usr/bin/python3')
                text=text.replace('/usr/bin/rclone','/usr/bin/true')
                text=text.replace('/opt/agentrader/current',str(ROOT))
                target.write_text(text)
                units.append(str(target))
            checked=subprocess.run(['systemd-analyze','verify','--man=no',*units],capture_output=True,text=True)
            (out/'linux-unit-verification.txt').write_text(checked.stdout+checked.stderr)
            if checked.returncode:
                raise RuntimeError('SYSTEMD_VERIFY_FAILED')
            subprocess.run(['apt-get','download','rclone'],cwd=folder,check=True,capture_output=True,timeout=90)
            package=next(folder.glob('rclone_*.deb'))
            subprocess.run(['dpkg-deb','-x',str(package),str(folder/'package')],check=True,capture_output=True)
            rclone=str(folder/'package/usr/bin/rclone')
            passwords=[subprocess.run([rclone,'obscure',secrets.token_urlsafe(32)],check=True,capture_output=True,text=True).stdout.strip() for _ in range(2)]
            env=dict(os.environ,RCLONE_CONFIG_BETABACKUP_TYPE='crypt',
                     RCLONE_CONFIG_BETABACKUP_REMOTE=str(folder/'encrypted'),
                     RCLONE_CONFIG_BETABACKUP_PASSWORD=passwords[0],RCLONE_CONFIG_BETABACKUP_PASSWORD2=passwords[1])
            source=folder/'plaintext';source.mkdir()
            content=b'Synthetic backup encryption rehearsal only.'
            (source/'application.sqlite3').write_bytes(content)
            subprocess.run([rclone,'copy',str(source),'betabackup:','--config','/dev/null'],env=env,check=True,capture_output=True,timeout=30)
            encrypted=[p for p in (folder/'encrypted').rglob('*') if p.is_file()]
            if not encrypted or any(p.name=='application.sqlite3' or content in p.read_bytes() for p in encrypted):
                raise RuntimeError('ENCRYPTION_FAILED')
            subprocess.run([rclone,'copy','betabackup:',str(folder/'decrypted'),'--config','/dev/null'],env=env,check=True,capture_output=True,timeout=30)
            if (folder/'decrypted/application.sqlite3').read_bytes()!=content:
                raise RuntimeError('DECRYPTION_FAILED')
            maintenance=subprocess.run(['/usr/bin/python3','-m','unittest','discover','-s','tests','-p','test_beta_maintenance.py'],
                                       cwd=ROOT,capture_output=True,text=True)
            (out/'linux-maintenance-tests.txt').write_text(maintenance.stdout+maintenance.stderr)
            if maintenance.returncode:raise RuntimeError('LINUX_MAINTENANCE_TESTS_FAILED')
            for pattern in ('test_beta_boundary.py','test_beta_flow.py','test_web_api.py','test_bot_terminal.py'):
                checked=subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-p',pattern],cwd=ROOT,capture_output=True,text=True)
                (out/('linux-'+pattern+'.txt')).write_text(checked.stdout+checked.stderr)
                if checked.returncode:raise RuntimeError('LINUX_API_REGRESSION_FAILED')
            result.update(passed=True,systemd_syntax='PASSED',units=len(units),
                          encrypted_backup_roundtrip='PASSED_LOCAL_RCLONE_CRYPT',offsite_delivery='NOT_RUN',
                          linux_maintenance_tests='PASSED',
                          linux_api_regressions='PASSED',
                          substitutions='temporary TLS paths, unprivileged ports, installed Python path, rclone executable stub for unit syntax')
        except Exception as error:
            result['error_type']=type(error).__name__
            if isinstance(error,subprocess.CalledProcessError):
                value=(error.stdout or b'')+(error.stderr or b'')
                if isinstance(value,bytes):value=value.decode('utf-8',errors='replace')
                (out/'linux-tool-error.txt').write_text(value)
    (out/'linux.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(run())
