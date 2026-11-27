"""Ubuntu local acceptance. Run as root in a private mount namespace with unshare -m.

Only creates random temporary system accounts and a native /tmp fixture.
"""
from contextlib import ExitStack
import errno
import http.client
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import pwd
import grp
import secrets
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from unittest.mock import Mock

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[2]


def denied(operation, extra_errno=None):
    try:
        operation()
    except OSError as exc:
        if exc.errno in (errno.EPERM, errno.EACCES, extra_errno):
            return
        raise
    raise AssertionError('protected operation succeeded')


def phase(action, arguments):
    if os.environ.get('AGENTRADER_ACCEPT_INSTALLED'):
        import agentrader
        origin=Path(agentrader.__file__).resolve()
        assert origin.is_relative_to(Path(sys.prefix).resolve()) and 'site-packages' in origin.parts
    from agentrader.application.bot_inbox import BotInbox
    from agentrader.application.service import ApplicationService
    from agentrader.application.settings import WebSettings
    from agentrader.bot.recovery_guardian import recover_once
    from agentrader.shared.config import Config
    from agentrader.shared.exchange import DemoExchange
    from agentrader.shared.execution_owner import execution_owner, initialize_authority, current_grant
    from agentrader.shared.locking import mutation_lock
    from agentrader.shared.restore_fence import MARKER, review_required
    from agentrader.shared.state import StateStore
    from agentrader.shared.transport import RequestGovernor
    os.umask(0o077)
    settings = WebSettings.load()
    database = settings.execution_database
    financial = database.parent
    shared = settings.application_database.parent
    service = ApplicationService(settings)
    inbox = BotInbox(settings)
    if action == 'init':
        store = StateStore(database)
        initialize_authority(database)
        with mutation_lock(database), execution_owner(database) as authority:
            print(json.dumps(current_grant(authority)))
            assert recover_once(store, settings.owner, Mock(), None)['state'] == 'IDLE'
        store.close()
        service.initialize()
    elif action == 'enqueue':
        service.initialize()
        assert service.status()['execution']['storage'] == 'AVAILABLE'
        job = inbox.accept(dict(request_id='uid-probe', action='CONTEXT', payload={}))
        RequestGovernor().record('fixture.invalid', {'Retry-After': '60'}, 429)
        print(job['job_id'])
    elif action == 'claim':
        from agentrader.shared.errors import ExchangeError
        try:
            RequestGovernor().check('fixture.invalid')
        except ExchangeError as exc:
            assert exc.http_status == 429
        else:
            raise AssertionError('missing shared cooldown')
        if os.environ.get('AGENTRADER_ACCEPT_INSTALLED'):
            assert inbox.show(arguments[0])['state']=='SUCCEEDED'
        else:
            job = inbox.claim()
            assert job['job_id'] == arguments[0]
            inbox.finish(job['job_id'], result={'state': 'OBSERVED'})
        store = StateStore(database)
        store.halt('uid-fixture')
        store.close()
    elif action == 'inspect':
        jid, pid, *paths = arguments
        status = service.status()['execution']
        assert status['storage'] == 'AVAILABLE' and status['entry_halted']
        operations = service.operations()
        assert operations['storage'] == 'AVAILABLE' and operations['read_only']
        assert inbox.show(jid)['state'] == 'SUCCEEDED'
        for name in paths:
            path = Path(name)
            denied(lambda: os.close(os.open(path, os.O_WRONLY)))
            denied(lambda: path.rename(financial / 'replacement'))
            denied(path.unlink)
            denied(lambda: os.link(path, shared / 'protected-link'), errno.EXDEV)
        denied(lambda: (financial / 'new').touch())
        denied(lambda: (financial / 'link').symlink_to(database))
        denied(lambda: Path('worker.env').read_bytes())
        denied(lambda: Path('/proc', pid, 'environ').read_bytes())
        with sqlite3.connect(database) as db:
            try:
                db.execute("INSERT INTO control VALUES('isolation-test','1')")
            except sqlite3.OperationalError as exc:
                assert exc.sqlite_errorcode & 255 == sqlite3.SQLITE_READONLY
            else:
                raise AssertionError('financial SQL write allowed')
        second = shared / 'api-test.sqlite3'
        second.touch()
        os.environ['AGENTRADER_AUTHORITY_DIRECTORY'] = str(shared / 'descriptor')
        for target in (database, second):
            denied(lambda: initialize_authority(target))
        adapter = DemoExchange(Config('synthetic-key', 'synthetic-secret'), database=database)
        adapter._request = Mock()
        denied(lambda: adapter.request('POST', '/fapi/v1/leverage', {}))
        adapter._request.assert_not_called()
    elif action == 'verify':
        with mutation_lock(database), execution_owner(database) as authority:
            assert review_required(database)
            print(json.dumps(current_grant(authority)))


def check_installed_http(root, process, api, worker, job_id):
    """Run both installed entry points with only loopback available."""
    def start(name, *args, synthetic=False):
        options=process(name)
        if synthetic:
            options['env'].update(BINANCE_DEMO_API_KEY='fixture-key',BINANCE_DEMO_API_SECRET='fixture-secret')
        with (root/(name+'.log')).open('w') as log:
            return subprocess.Popen([sys.executable,'-I','-m','agentrader',*args],stdout=log,stderr=log,**options)

    def stop(child):
        if child.poll() is None:
            child.terminate()
            try:child.wait(15)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(5)

    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]

    def fetch(path, *, auth=True, data=None, method=None, cookie=None, response_header=None):
        headers={'Host':'beta.example.com','Origin':'https://beta.example.com'}
        if auth:headers['Authorization']='Bearer '+'x'*48
        if cookie is not None:headers['Cookie']=cookie
        payload=json.dumps(data) if data is not None else None
        if payload is not None:headers['Content-Type']='application/json'
        conn=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
        try:
            conn.request(method or ('POST' if payload else 'GET'),path,payload,headers)
            reply=conn.getresponse()
            body=reply.read()
            return reply.status,reply.getheader(response_header) if response_header else body
        finally:
            conn.close()

    with ExitStack() as children:
        server=start(api,'web','serve','--port',str(port))
        children.callback(stop,server)
        for _ in range(100):
            if server.poll() is not None:raise RuntimeError((root/(api+'.log')).read_text())
            try:
                assert fetch('/api/health',auth=False)[0]==401
                break
            except ConnectionRefusedError:time.sleep(.1)
        assert fetch('/api/health')[0]==200
        from agentrader.api.session import COOKIE
        cookies=[]
        for _ in range(2):
            status,header=fetch('/api/session',method='POST',response_header='Set-Cookie')
            assert status==200
            cookie=SimpleCookie(header)[COOKIE]
            assert cookie['secure'] and cookie['httponly'] and cookie['samesite']=='strict'
            cookies.append(f'{COOKIE}={cookie.value}')
        assert cookies[0]!=cookies[1]
        assert fetch('/api/status',auth=False,cookie=cookies[0])[0]==200
        assert fetch('/api/session',method='DELETE',auth=False,cookie=cookies[0])[0]==200
        assert fetch('/api/status',auth=False,cookie=cookies[0])[0]==401
        assert fetch('/api/status',auth=False,cookie=cookies[1])[0]==200
        index_status,index=fetch('/')
        assets=re.findall(rb'(?:src|href)="(/assets/[^"]+)"',index)
        import agentrader
        package=Path(agentrader.__file__).resolve().parent/'web_assets'
        assert index_status==200 and assets and index==(package/'index.html').read_bytes()
        for asset in assets:
            url=asset.decode()
            assert fetch(url)==(200,(package/url.lstrip('/')).read_bytes())
        status,body=fetch('/api/replay-validation')
        assert status==200 and json.loads(body)['passed_count']==36
        status,result=fetch('/api/bot/jobs',data=dict(request_id='uid-http-probe',action='CONTEXT',payload={}))
        assert status==202
        http_job=json.loads(result)['job_id']
        assert http_job!=job_id
        bot=start(worker,'web','bot-worker',synthetic=True)
        children.callback(stop,bot)
        for _ in range(100):
            if bot.poll() is not None:raise RuntimeError((root/(worker+'.log')).read_text())
            status,body=fetch('/api/bot/jobs/'+http_job)
            if status==200 and json.loads(body)['state']=='SUCCEEDED':break
            time.sleep(.1)
        else:
            raise RuntimeError((root/(worker+'.log')).read_text())
        for path in ('/api/health','/api/status','/api/operations'):
            status,body=fetch(path)
            report=json.loads(body)
            assert status==200 and report['feed_health']['active']==0
            assert 'READ_ONLY' in report['worker_readiness']['reasons']
        print(f'PACKAGED api=HTTP worker=READ_ONLY assets={len(assets)} status=AVAILABLE session_revocation=PASSED')


def run_fixture(root, stack, *, installed=False):
    if os.readlink('/proc/self/ns/mnt') == os.readlink('/proc/1/ns/mnt'):
        raise RuntimeError('use unshare --mount --propagation private')
    suffix = secrets.token_hex(4)
    worker, api, group = ['at' + prefix + suffix for prefix in ('w', 'a', 'g')]
    run = lambda *args: subprocess.run(args, check=True)
    run('groupadd', '--system', group)
    stack.callback(run, 'groupdel', group)
    finance, shared, empty = (root / x for x in ('finance', 'shared', 'empty'))
    for directory in (finance, shared, empty):
        directory.mkdir()
    for name, home, options in ((worker, finance, ['--user-group', '--groups', group]),
                                (api, empty, ['--gid', group])):
        run('useradd', '--system', '--no-create-home', '--home-dir', str(home),
            '--shell', '/usr/sbin/nologin', *options, name)
        stack.callback(run, 'userdel', name)
    uid = pwd.getpwnam(worker).pw_uid
    gid = grp.getgrnam(group).gr_gid
    for path, mode in ((finance, 0o2710), (shared, 0o3770)):
        os.chown(path, uid, gid)
        path.chmod(mode)
    run('mount', '--bind', str(shared), str(shared))
    stack.callback(run, 'umount', str(shared))
    run('mount', '-o', 'remount,bind,nosymfollow', str(shared))
    empty.chmod(0o555)
    root.chmod(0o755)
    secret = root / 'worker.env'
    secret.write_text('synthetic')
    secret.chmod(0o600)
    (root / 'data').symlink_to(finance)
    database = finance / 'execution.sqlite3'
    for path in (database, shared / 'app.sqlite3', shared / 'chart.sqlite3', shared / 'request-governor.sqlite3'):
        path.touch()
        os.chown(path, uid, gid)
        path.chmod(0o640 if path == database else 0o660)
    (finance / 'request-governor.sqlite3').symlink_to(shared / 'request-governor.sqlite3')
    environment = dict(PATH=os.defpath, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE='1',
                       AGENTRADER_WEB_TOKEN='x'*48, AGENTRADER_BOT_ENABLED='1',
                       AGENTRADER_WEB_OWNER='local:agentrader', AGENTRADER_EXECUTION_DATABASE=str(database),
                       AGENTRADER_WEB_DATABASE=str(shared / 'app.sqlite3'), AGENTRADER_CHART_DATABASE=str(shared / 'chart.sqlite3'),
                       AGENTRADER_AUTHORITY_DIRECTORY=str(finance / 'execution-authority'))
    if installed:
        assert os.readlink('/proc/self/ns/net') != os.readlink('/proc/1/ns/net')
        environment.pop('PYTHONPATH')
        environment['AGENTRADER_ACCEPT_INSTALLED']='1'
        environment['AGENTRADER_PUBLIC_ORIGIN']='https://beta.example.com'
        profile=root/'risk.json'
        profile.write_bytes((ROOT/'risk-demo.json').read_bytes())
        environment['AGENTRADER_BOT_RISK_PROFILE']=str(profile)

    def process(name):
        entry = pwd.getpwnam(name)
        return dict(cwd=root, user=entry.pw_uid, group=entry.pw_gid, extra_groups=os.getgrouplist(name, entry.pw_gid),
                    env=dict(environment, HOME=entry.pw_dir, USER=name), umask=0o077)

    def step(name, action, *args):
        return subprocess.check_output([sys.executable, SCRIPT, action, *args], text=True, **process(name)).strip()

    grant = step(worker, 'init')
    notify = stack.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM))
    address = str(root / 'ready')
    notify.bind(address)
    os.chmod(address, 0o666)
    notify.settimeout(10)
    options = process(worker)
    options['env'].update(NOTIFY_SOCKET=address, SECRET_FIXTURE='synthetic')
    keeper = subprocess.Popen([sys.executable, '-m', 'agentrader.maintenance.hold_status_wal'], **options)
    stack.callback(keeper.wait, 5)
    stack.callback(keeper.terminate)
    assert notify.recv(32) == b'READY=1'
    jid = step(api, 'enqueue')
    if installed:
        check_installed_http(root,process,api,worker,jid)
        subprocess.run([sys.executable,'-I','-m','agentrader','service','guardian-status'],
                       check=True,capture_output=True,**process(worker))
    step(worker, 'claim', jid)
    paths = [database, *[Path(str(database) + suffix) for suffix in ('-wal', '-shm', '.execution.lock')]]
    paths.extend(path for directory in (finance / '.agentrader', finance / 'execution-authority')
                 for path in directory.rglob('*') if path.is_file())
    for path in (finance / 'RESTORE_REVIEW_REQUIRED.json', Path(str(database) + '-journal')):
        path.touch()
        os.chown(path, uid, gid)
        path.chmod(0o600)
        paths.append(path)
    assert all(path.is_file() for path in paths)
    step(api, 'inspect', jid, str(keeper.pid), *map(str, paths))
    assert step(worker, 'verify') == grant
    assert list(empty.iterdir()) == []
    print(f'PASS worker_uid={uid} api_uid={pwd.getpwnam(api).pw_uid} protected_files={len(paths)} '
          'inbox=SUCCEEDED fresh_status=AVAILABLE guardian=IDLE restore_fence=ACTIVE grant=UNCHANGED '
          'unauthorized_writes=0 secret_reads=0 direct_dispatches=0 extra_authorities=0')


if __name__ == '__main__':
    if sys.argv[1:] == ['--installed-wheel'] or len(sys.argv)==1:
        with tempfile.TemporaryDirectory(prefix='agentrader-uid-') as directory, ExitStack() as cleanup:
            run_fixture(Path(directory), cleanup, installed=len(sys.argv)>1)
    else:
        phase(sys.argv[1], sys.argv[2:])
