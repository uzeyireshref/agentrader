#!/usr/bin/python3
"""Root-owned entry point for tested, read-only demo releases. Never restores DBs."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile

BASE = Path('/opt/agentrader')
SERVICES = ['agentrader-api', 'agentrader-bot', 'agentrader-status-reader']
TIMERS = ['agentrader-backup.timer', 'agentrader-health.timer']


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_archive(archive, target, commit):
    with tarfile.open(archive) as source:
        members = source.getmembers()
        if sum(m.size for m in members) > 150 * 1024 * 1024:
            raise ValueError('PACKAGE_TOO_LARGE')
        names = []
        for member in members:
            p = Path(member.name)
            if p.is_absolute() or '..' in p.parts or not (member.isfile() or member.isdir()):
                raise ValueError('UNSAFE_ARCHIVE')
            if member.isfile():
                name = p.as_posix().removeprefix('./')
                if name in names:
                    raise ValueError('DUPLICATE_ARCHIVE_MEMBER')
                names.append(name)
        source.extractall(target, filter='data')
    manifest = json.loads((target / 'manifest.json').read_text())
    if (manifest['schema'] != 'github-readonly-deploy/1' or manifest['commit'] != commit
            or manifest['financial_execution'] is not False):
        raise ValueError('MANIFEST_SCOPE_INVALID')
    if set(names) != set(manifest['files']) | {'manifest.json'}:
        raise ValueError('MANIFEST_FILES_MISMATCH')
    for name, expected in manifest['files'].items():
        if sha(target / name) != expected:
            raise ValueError('PACKAGE_HASH_MISMATCH')
    return manifest


def package_migrations(wheel):
    with zipfile.ZipFile(wheel) as z:
        return {n: hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist()
                if n.startswith('agentrader/migrations/') and n.endswith('.py')}


def load_env():
    return dict(line.split('=', 1) for line in Path('/etc/agentrader/web.env').read_text().splitlines()
                if '=' in line and not line.startswith('#'))


def refuse_financial_state():
    command = subprocess.check_output(['systemctl', 'show', 'agentrader-bot', '-p', 'ExecStart'], text=True)
    if '--execute-demo' in command:
        raise ValueError('FINANCIAL_EXECUTION_REQUIRES_MANUAL_DEPLOY')
    if subprocess.run(['systemctl', 'is-active', '--quiet', 'agentrader-guardian']).returncode == 0:
        raise ValueError('GUARDIAN_REQUIRES_MANUAL_DEPLOY')
    with sqlite3.connect('file:/var/lib/agentrader/execution.sqlite3?mode=ro', uri=True) as db:
        if db.execute('SELECT count(*) FROM managed_sessions WHERE active=1').fetchone()[0]:
            raise ValueError('ACTIVE_SESSIONS_REQUIRE_MANUAL_DEPLOY')
        if db.execute("SELECT count(*) FROM intents WHERE state IN ('UNKNOWN','SUBMITTING','PREPARED','NEW')").fetchone()[0]:
            raise ValueError('UNRESOLVED_INTENTS_REQUIRE_MANUAL_DEPLOY')
    with sqlite3.connect('file:/var/lib/agentrader-web/application-demo.sqlite3?mode=ro', uri=True) as db:
        if db.execute("SELECT count(*) FROM app_bot_jobs WHERE state IN ('PENDING','RUNNING')").fetchone()[0]:
            raise ValueError('QUEUE_NOT_DRAINED_RETRY_LATER')


def healthy(env):
    request = urllib.request.Request('http://127.0.0.1:8765/api/health',
                                     headers={'Authorization': 'Bearer ' + env['AGENTRADER_WEB_TOKEN']})
    if env.get('AGENTRADER_PUBLIC_ORIGIN'):
        from urllib.parse import urlsplit
        request.add_header('Host', urlsplit(env['AGENTRADER_PUBLIC_ORIGIN']).netloc)
    with urllib.request.urlopen(request, timeout=3) as response:
        health = json.load(response)
    return (health.get('status') == 'OK'
            and health.get('worker_readiness', {}).get('live') is True
            and 'READ_ONLY' in health.get('worker_readiness', {}).get('reasons', []))


def deploy(commit):
    if not re.fullmatch('[0-9a-f]{40}', commit):
        raise ValueError('INVALID_COMMIT')
    current = (BASE / 'current').resolve(strict=True)
    target = BASE / 'releases' / commit
    marker = target / 'deployed.json'
    if current == target and marker.is_file():
        print('ALREADY_DEPLOYED', commit)
        return
    if target.exists():
        raise ValueError('RELEASE_ALREADY_EXISTS_REVIEW_REQUIRED')
    refuse_financial_state()
    with tempfile.TemporaryDirectory(prefix='agentrader-deploy-', dir='/opt/agentrader') as folder:
        staging = Path(folder)
        shutil.copyfile('/home/ghdeploy/incoming/release.tgz', staging / 'package.tgz')
        content = staging / 'content'
        content.mkdir()
        validate_archive(staging / 'package.tgz', content, commit)
        wheels = list(content.glob('agentrader-*.whl'))
        if len(wheels) != 1:
            raise ValueError('ONE_APPLICATION_WHEEL_REQUIRED')
        old_python = current / '.venv/bin/python'
        old_migrations = json.loads(subprocess.check_output([str(old_python), '-c',
            'import agentrader.migrations,pathlib,json,hashlib; p=pathlib.Path(agentrader.migrations.__file__).parent; '
            'print(json.dumps({"agentrader/migrations/"+f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in p.glob("*.py")}))'], text=True))
        if package_migrations(wheels[0]) != old_migrations:
            raise ValueError('MIGRATION_CHANGE_REQUIRES_MANUAL_DEPLOY')
        target.mkdir(mode=0o755)
        run('/usr/bin/python3', '-m', 'venv', str(target / '.venv'))
        py = target / '.venv/bin/python'
        run(str(py), '-m', 'pip', 'install', '--no-index', '--find-links', str(content / 'wheelhouse'),
            '-r', str(content / 'requirements-linux.lock'), stdout=subprocess.DEVNULL)
        run(str(py), '-m', 'pip', 'install', '--no-index', '--no-deps', str(wheels[0]), stdout=subprocess.DEVNULL)
        run(str(py), '-m', 'pip', 'check')
        maintenance = target / 'scripts/maintenance'
        maintenance.mkdir(parents=True)
        for name in ('beta_ops.py', 'beta_notify.py'):
            shutil.copyfile(content / name, maintenance / name)
        shutil.copyfile(content / 'manifest.json', target / 'manifest.json')
        (target / 'data').symlink_to('/var/lib/agentrader-web')
        # Daily online backup provides a recovery point; no automatic DB rollback.
        run('systemctl', 'start', 'agentrader-backup.service')
        enabled = [t for t in TIMERS if subprocess.run(['systemctl', 'is-active', '--quiet', t]).returncode == 0]
        run('systemctl', 'stop', *TIMERS)
        try:
            run('systemctl', 'stop', 'agentrader-backup.service', 'agentrader-health.service')
            run('systemctl', 'stop', *SERVICES)
            refuse_financial_state()
            link = BASE / 'next'
            if link.exists() or link.is_symlink():
                raise ValueError('DEPLOY_LINK_ALREADY_EXISTS')
            link.symlink_to(target)
            os.replace(link, BASE / 'current')
            run('systemctl', 'start', 'agentrader-api', 'agentrader-bot')
            env = load_env()
            for _ in range(30):
                try:
                    if healthy(env):
                        break
                except (OSError, ValueError):
                    pass
                time.sleep(1)
            else:
                raise ValueError('DEPLOY_HEALTH_FAILED')
            run('systemctl', 'start', 'agentrader-health.service')
            marker.write_text(json.dumps({'commit': commit, 'previous_release': current.name,
                                          'financial_execution': False}) + '\n')
        except BaseException:
            # An application may already have written data: never restore a stale DB automatically.
            run('systemctl', 'stop', *SERVICES)
            print('DEPLOY_FAILED_SERVICES_STOPPED_MANUAL_REVIEW_REQUIRED', file=sys.stderr)
            raise
        finally:
            if enabled:
                run('systemctl', 'start', *enabled)
    print('DEPLOYED_READ_ONLY', commit)


if __name__ == '__main__':
    with open('/run/lock/agentrader-deploy.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deploy(sys.argv[1])
