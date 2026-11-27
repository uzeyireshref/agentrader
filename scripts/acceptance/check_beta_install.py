"""Clean Linux deployment rehearsal, using only a generated release."""
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import venv

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'reports/customer-beta-20261121'
OUT.mkdir(parents=True,exist_ok=True)
CACHE=ROOT/'.tmp/beta-linux-wheelhouse'
CACHE.mkdir(parents=True,exist_ok=True)


def call(args,cwd=None):
    env={k:v for k,v in os.environ.items() if k!='PYTHONPATH' and not k.startswith(('AGENTRADER_','BINANCE_'))}
    subprocess.run(args,cwd=cwd,env=env,capture_output=True,check=True,timeout=240)


def main():
    result=dict(schema='fresh-linux-install/1',passed=False,checked_at=datetime.now(timezone.utc).isoformat(),
                financial_exchange_actions_performed=False,binance_requests_performed=False)
    stage_name='wheelhouse'
    try:
        if len(sys.argv)<2:
            call([sys.executable,'-m','pip','download','-r',str(ROOT/'deploy/beta/requirements-linux.lock'),'--dest',str(CACHE)])
            result.update(status='DEPENDENCIES_CACHED',passed=True)
        else:
            release=ROOT/sys.argv[1]
            result['release_directory']=sys.argv[1]
            with tempfile.TemporaryDirectory(prefix='beta-fresh-install-') as name:
                folder=Path(name)
                stage=folder/'release'
                shutil.copytree(release,stage,ignore=shutil.ignore_patterns('.venv','__pycache__','*.egg-info'))
                environment=folder/'venv'
                venv.EnvBuilder(with_pip=False).create(environment)
                python=str(environment/'bin/python')
                pip=[sys.executable,'-m','pip','--python',python]
                stage_name='dependency_install'
                call(pip+['install','--no-index','--find-links',str(CACHE),'-r',str(stage/'deploy/beta/requirements-linux.lock')],cwd=folder)
                stage_name='release_manifest'
                call([python,str(stage/'scripts/maintenance/beta_ops.py'),'verify-release',str(stage)],cwd=folder)
                stage_name='application_install'
                wheels=folder/'wheel'
                call(pip+['wheel','--no-index','--no-deps','--no-build-isolation','--wheel-dir',str(wheels),str(stage)],cwd=folder)
                wheel,=wheels.glob('agentrader-*.whl')
                call(pip+['install','--no-index','--no-deps',str(wheel)],cwd=folder)
                call(pip+['check'],cwd=folder)
                call([python,'-m','agentrader','--help'],cwd=folder)
                call([python,'-c','import agentrader; from pathlib import Path; assert Path(agentrader.__file__).is_relative_to(Path('+repr(str(environment))+'))'],cwd=folder)
                stage_name='installed_api'
                with socket.socket() as sock:
                    sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
                token=secrets.token_urlsafe(32)
                env={k:v for k,v in os.environ.items() if k!='PYTHONPATH' and not k.startswith(('AGENTRADER_','BINANCE_'))}
                data=folder/'live-data';data.mkdir()
                env.update(AGENTRADER_WEB_DATABASE=str(data/'application.sqlite3'),
                           AGENTRADER_EXECUTION_DATABASE=str(data/'execution.sqlite3'),
                           AGENTRADER_CHART_DATABASE=str(data/'market.sqlite3'),
                           AGENTRADER_PUBLIC_ORIGIN='https://beta.example.com',AGENTRADER_WEB_TOKEN=token,
                           AGENTRADER_LOCAL_AUTO_LOGIN='0',AGENTRADER_BOT_ENABLED='0')
                server=subprocess.Popen([python,'-m','agentrader','web','serve','--port',str(port)],cwd=folder,env=env,
                                        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                try:
                    for _ in range(200):
                        if server.poll() is not None:raise RuntimeError('SERVER_EXITED')
                        with socket.socket() as sock:
                            if sock.connect_ex(('127.0.0.1',port))==0:break
                        time.sleep(.1)
                    def get(path,authorized=True,method='GET'):
                        connection=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
                        headers={'Host':'beta.example.com'}
                        if authorized:headers['Authorization']='Bearer '+token
                        connection.request(method,path,headers=headers)
                        response=connection.getresponse()
                        status,body,cookie=response.status,response.read(),response.getheader('Set-Cookie')
                        connection.close()
                        return status,body,cookie
                    assert get('/api/health',False)[0]==401
                    status,body,_=get('/api/health')
                    assert status==200 and json.loads(body)['status']=='OK'
                    assert json.loads(body)['trading_commands_enabled'] is False
                    stage_name='installed_capabilities'
                    status,body,_=get('/api/capabilities')
                    capabilities=json.loads(body)
                    assert status==200 and capabilities['count']>0
                    assert capabilities['count']==len(capabilities['operations'])
                    status,body,_=get('/api/replay-validation')
                    assert status==200 and json.loads(body)['state']=='VERIFIED_ISOLATED'
                    stage_name='installed_api'
                    status,body,_=get('/')
                    assert status==200
                    assets=re.findall(r'(?:src|href)="(/assets/[^"]+)"',body.decode())
                    assert assets
                    for asset in assets:assert get(asset)[0]==200
                    status,_,cookie=get('/api/session',method='POST')
                    assert status==200 and 'Secure' in cookie and 'HttpOnly' in cookie
                    assert not (data/'execution.sqlite3').exists()
                    result.update(passed=True,status='CLEAN_LINUX_INSTALL_PASSED',dependency_check='PASSED',
                                  installed_manifest='VERIFIED',api='PASSED',bundled_assets=len(assets),
                                  capability_count=capabilities['count'],
                                  auth_and_cookie='PASSED',execution_database_created=False)
                finally:
                    server.terminate()
                    try:server.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        server.kill();server.wait(timeout=10)
    except Exception as error:
        result.update(stage=stage_name,error_type=type(error).__name__)
    (OUT/('fresh-install.json' if len(sys.argv)>1 else 'wheelhouse.json')).write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
    return 0 if result['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
