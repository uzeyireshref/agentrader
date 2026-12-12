#!/usr/bin/python3
"""Root-owned entry point for tested, read-only demo releases. Never restores DBs."""
import fcntl
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sqlite3
import stat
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
DEPLOY_LOCK = Path('/run/lock/agentrader-deploy.lock')
GUARDIAN = 'agentrader-guardian'
READ_ONLY_OPERATIONS = frozenset({
    'GET_MARK_PRICE', 'QUERY_ORDER', 'PUBLIC_QUERY', 'PRIVATE_QUERY', 'QUERY_HISTORY',
    'QUERY_HISTORY_EXPORT', 'QUERY_NATIVE_TRAILING', 'QUERY_CANCEL_TIMER',
})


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


def data_contract(wheel, package):
    """Permit an automatic reader rollback only with identical backend files and dependencies."""
    with zipfile.ZipFile(wheel) as archive:
        files = {name: hashlib.sha256(archive.read(name)).hexdigest()
                 for name in archive.namelist() if not name.endswith('/')
                 and not name.startswith('agentrader/web_assets/') and not name.endswith('.dist-info/RECORD')}
    for name in ('requirements-linux.lock', 'beta_ops.py', 'beta_notify.py'):
        files[name] = sha(package / name)
    for dependency in (package / 'wheelhouse').glob('*.whl'):
        files['wheelhouse/' + dependency.name] = sha(dependency)
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def installed_packages(release):
    packages, = (release / '.venv/lib').glob('python*/site-packages')
    return packages


def installed_files_hash(release):
    packages = installed_packages(release)
    launcher = release / '.venv/bin/python'
    files = [release / '.venv/pyvenv.cfg', launcher, *(release / 'scripts/maintenance').glob('*.py')]
    files.extend(path for path in packages.rglob('*') if path.is_file() and '__pycache__' not in path.parts)
    hashes = {path.relative_to(release).as_posix(): sha(path) for path in files}
    hashes['.venv/bin/python:resolved'] = str(launcher.resolve(strict=True))
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()


def database_schemas(env):
    snapshots = []
    for key in ('AGENTRADER_WEB_DATABASE', 'AGENTRADER_EXECUTION_DATABASE', 'AGENTRADER_CHART_DATABASE'):
        path = Path(env[key])
        if not path.is_absolute():
            raise ValueError('DEPLOY_DATABASE_PATH_INVALID')
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            db.execute('BEGIN')
            version = db.execute('PRAGMA user_version').fetchone()[0]
            schema = db.execute('SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name').fetchall()
            applied = []
            if any(row[1] == 'app_schema_migrations' for row in schema):
                applied = db.execute('SELECT version,name,digest FROM app_schema_migrations ORDER BY version').fetchall()
            snapshots.append((version, schema, applied))
    return snapshots


def load_env():
    return dict(line.split('=', 1) for line in Path('/etc/agentrader/web.env').read_text().splitlines()
                if '=' in line and not line.startswith('#'))


def worker_authority_anchor():
    import pwd

    return Path(pwd.getpwnam('agentrader').pw_dir).resolve() / '.agentrader' / 'execution-domain'


def refuse_marker(path, reason):
    try:
        path.lstat()
    except FileNotFoundError:
        return
    raise ValueError(reason)


def refuse_financial_state():
    command = subprocess.check_output(['systemctl', 'show', 'agentrader-bot', '-p', 'ExecStart'], text=True)
    if '--execute-demo' in command:
        raise ValueError('FINANCIAL_EXECUTION_REQUIRES_MANUAL_DEPLOY')
    if subprocess.run(['systemctl', 'is-active', '--quiet', 'agentrader-guardian']).returncode == 0:
        raise ValueError('GUARDIAN_REQUIRES_MANUAL_DEPLOY')
    authority = worker_authority_anchor()
    for record in (authority / 'initialized', authority / 'domain.sqlite3'):
        refuse_marker(record, 'EXECUTION_AUTHORITY_REQUIRES_MANUAL_DEPLOY')
    refuse_marker(Path('/var/lib/agentrader/RESTORE_REVIEW_REQUIRED.json'),
                  'RESTORE_REVIEW_REQUIRES_MANUAL_DEPLOY')
    with sqlite3.connect('file:/var/lib/agentrader/execution.sqlite3?mode=ro', uri=True) as db:
        if db.execute('SELECT count(*) FROM managed_sessions WHERE active=1').fetchone()[0]:
            raise ValueError('ACTIVE_SESSIONS_REQUIRE_MANUAL_DEPLOY')
        if db.execute("SELECT count(*) FROM intents WHERE state IN ('UNKNOWN','SUBMITTING','PREPARED','NEW')").fetchone()[0]:
            raise ValueError('UNRESOLVED_INTENTS_REQUIRE_MANUAL_DEPLOY')
        if db.execute("""SELECT 1 FROM control WHERE name IN ('halt','restore_review_required')
                         OR name LIKE 'stream_pending:%' LIMIT 1""").fetchone():
            raise ValueError('UNRESOLVED_CONTROL_REQUIRES_MANUAL_DEPLOY')
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        delivery_tables = {'v2_cancellations', 'batch_cancellations', 'order_create_batches', 'ws_deliveries'}
        account_tables = {'account_commands', 'margin_commands', 'order_modifications'}
        for table in sorted(tables & (delivery_tables | account_tables)):
            states = ('SUBMITTING', 'UNKNOWN', 'ACKNOWLEDGED') if table in account_tables else ('SUBMITTING', 'UNKNOWN')
            placeholders = ','.join('?' for _ in states)
            if db.execute(f"SELECT 1 FROM {table} WHERE state IN ({placeholders}) LIMIT 1", states).fetchone():
                raise ValueError('UNRESOLVED_DELIVERY_REQUIRES_MANUAL_DEPLOY')
        if 'exchange_commands' in tables and any(
            row[0] not in READ_ONLY_OPERATIONS
            for row in db.execute("SELECT operation FROM exchange_commands WHERE state IN ('SUBMITTING','UNKNOWN')")
        ):
            raise ValueError('UNRESOLVED_COMMAND_REQUIRES_MANUAL_DEPLOY')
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


def service_configuration():
    configuration = {}
    for unit in (*SERVICES, GUARDIAN):
        command = ['systemctl', 'show', unit]
        for field in ('NeedDaemonReload', 'FragmentPath', 'DropInPaths', 'EnvironmentFiles', 'ExecStart', 'User'):
            command.extend(('-p', field))
        properties = {}
        files = []
        for line in subprocess.check_output(command, text=True).splitlines():
            name, value = line.split('=', 1)
            if name == 'EnvironmentFiles':
                if value:
                    paths = re.split(r' \(ignore_errors=(?:yes|no)\)(?:\s+|$)', value)
                    if paths[-1] or not all(Path(file).is_absolute() for file in paths[:-1]):
                        raise ValueError('DEPLOY_ENVIRONMENT_FILES_INVALID')
                    files.extend(paths[:-1])
            else:
                properties[name] = value
        if properties.get('NeedDaemonReload') != 'no':
            raise ValueError('DEPLOY_UNIT_RELOAD_REQUIRED')
        if not properties.get('FragmentPath') and unit == GUARDIAN:
            continue
        argv = re.findall(r'argv\[\]=([^;]+)', properties['ExecStart'])
        if len(argv) != 1:
            raise ValueError('DEPLOY_UNIT_COMMAND_INVALID')
        args = shlex.split(argv[0])
        options = [arg.partition('=')[0] for arg in args if arg.startswith('--') and len(arg) > 2]
        if not args or any(flag.startswith(option) for flag in ('--execute-demo', '--user-stream') for option in options):
            raise ValueError('FINANCIAL_EXECUTION_REQUIRES_MANUAL_DEPLOY')
        files.extend([properties['FragmentPath'], *shlex.split(properties['DropInPaths'])])
        configuration[unit] = (tuple(args), properties['User'], tuple((file, sha(Path(file))) for file in sorted(files)))
    return configuration


def verify_service_configuration(expected, *, running=()):
    if service_configuration() != expected:
        raise ValueError('DEPLOY_SERVICE_CONFIGURATION_CHANGED')
    for unit in running:
        pid = int(subprocess.check_output(['systemctl', 'show', unit, '-p', 'MainPID', '--value'], text=True))
        if pid <= 1:
            raise ValueError('DEPLOY_SERVICE_PROCESS_MISSING')
        actual = tuple(os.fsdecode(value) for value in Path('/proc', str(pid), 'cmdline').read_bytes().split(b'\0')[:-1])
        if actual != expected[unit][0]:
            raise ValueError('DEPLOY_SERVICE_PROCESS_COMMAND_CHANGED')


def select_release(target):
    link = BASE / 'next'
    if link.exists() or link.is_symlink():
        raise ValueError('DEPLOY_LINK_ALREADY_EXISTS')
    link.symlink_to(target)
    os.replace(link, BASE / 'current')


def start_read_only(configuration, env):
    verify_service_configuration(configuration)
    run('systemctl', 'start', 'agentrader-api', 'agentrader-bot')
    verify_service_configuration(configuration, running=SERVICES)
    for _ in range(30):
        try:
            ready = healthy(env)
        except (OSError, ValueError):
            ready = False
        if ready:
            verify_service_configuration(configuration, running=SERVICES)
            run('systemctl', 'start', 'agentrader-health.service')
            return
        time.sleep(1)
    raise ValueError('DEPLOY_HEALTH_FAILED')


def rollback_release(current, manifest, schemas, configuration, env):
    if schemas is None:
        return False
    try:
        previous = json.loads((current / 'manifest.json').read_text())
        marker = json.loads((current / 'deployed.json').read_text())
    except (FileNotFoundError, ValueError):
        return False
    if not isinstance(previous, dict) or not isinstance(marker, dict):
        return False
    old_contract = previous.get('data_contract')
    installed = marker.get('installed_files_hash')
    if (previous.get('financial_execution') is not False or previous.get('commit') != current.name
            or marker.get('financial_execution') is not False or marker.get('commit') != current.name
            or marker.get('data_contract') != old_contract
            or not isinstance(installed, str) or not re.fullmatch('[0-9a-f]{64}', installed)
            or not isinstance(old_contract, str) or not re.fullmatch('[0-9a-f]{64}', old_contract)
            or old_contract != manifest.get('data_contract') or database_schemas(env) != schemas):
        return False
    refuse_financial_state()
    verify_service_configuration(configuration)
    if installed_files_hash(current) != installed:
        return False
    select_release(current)
    start_read_only(configuration, env)
    return True


def checked_content(staging, current, commit):
    content = staging / 'content'
    content.mkdir()
    manifest = validate_archive(staging / 'package.tgz', content, commit)
    wheels = list(content.glob('agentrader-*.whl'))
    if len(wheels) != 1:
        raise ValueError('ONE_APPLICATION_WHEEL_REQUIRED')
    previous_packages = installed_packages(current)
    old_migrations = {path.relative_to(previous_packages).as_posix(): sha(path)
                      for path in (previous_packages / 'agentrader/migrations').rglob('*.py')}
    if package_migrations(wheels[0]) != old_migrations:
        raise ValueError('MIGRATION_CHANGE_REQUIRES_MANUAL_DEPLOY')
    if 'data_contract' in manifest and manifest['data_contract'] != data_contract(wheels[0], content):
        raise ValueError('DEPLOY_DATA_CONTRACT_MISMATCH')
    return content, wheels[0], manifest


INCOMING = Path('/home/ghdeploy/incoming/release.tgz')


def stage_only(commit):
    # One bounded, root-owned pending package. Never run package code here.
    current = (BASE / 'current').resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='stage-', dir=BASE) as folder:
        staging = Path(folder)
        archive = staging / 'package.tgz'
        limit = 150 * 1024 * 1024
        with os.fdopen(os.open(INCOMING, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as src:
            metadata = os.fstat(src.fileno())
            if not stat.S_ISREG(metadata.st_mode) or not 0 < metadata.st_size <= limit:
                raise ValueError('INVALID_INCOMING_PACKAGE')
            with archive.open('xb') as out:
                os.fchmod(out.fileno(), 0o600)
                remaining = metadata.st_size
                while remaining:
                    block = src.read(min(remaining, 1024 * 1024))
                    if not block:
                        raise ValueError('INCOMPLETE_UPLOAD')
                    out.write(block)
                    remaining -= len(block)
                if src.read(1):
                    raise ValueError('UPLOAD_CHANGED')
        checked_content(staging, current, commit)
        digest = sha(archive)
        os.replace(archive, BASE / 'pending-release.tgz')
        print('STAGED_NOT_ACTIVE', commit, digest)


def deploy(commit):
    if not re.fullmatch('[0-9a-f]{40}', commit):
        raise ValueError('INVALID_COMMIT')
    current = (BASE / 'current').resolve(strict=True)
    target = BASE / 'releases' / commit
    marker = target / 'deployed.json'
    if current == target and marker.is_file():
        deployed = json.loads(marker.read_text())
        if not isinstance(deployed, dict) or deployed.get('commit') != commit or deployed.get('financial_execution') is not False:
            raise ValueError('DEPLOY_RELEASE_MARKER_INVALID')
        print('ALREADY_DEPLOYED', commit)
        return
    if target.exists():
        raise ValueError('RELEASE_ALREADY_EXISTS_REVIEW_REQUIRED')
    refuse_financial_state()
    configuration = service_configuration()
    with tempfile.TemporaryDirectory(prefix='agentrader-deploy-', dir='/opt/agentrader') as folder:
        staging = Path(folder)
        shutil.copyfile(INCOMING, staging / 'package.tgz')
        content, wheel, manifest = checked_content(staging, current, commit)
        target.mkdir(mode=0o755)
        run('/usr/bin/python3', '-m', 'venv', str(target / '.venv'))
        py = target / '.venv/bin/python'
        run(str(py), '-m', 'pip', 'install', '--no-index', '--find-links', str(content / 'wheelhouse'),
            '-r', str(content / 'requirements-linux.lock'), stdout=subprocess.DEVNULL)
        run(str(py), '-m', 'pip', 'install', '--no-index', '--no-deps', str(wheel), stdout=subprocess.DEVNULL)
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
        activated = False
        try:
            run('systemctl', 'stop', 'agentrader-backup.service', 'agentrader-health.service')
            run('systemctl', 'stop', *SERVICES)
            refuse_financial_state()
            verify_service_configuration(configuration)
            env = load_env()
            try:
                schemas = database_schemas(env) if 'data_contract' in manifest else None
            except (KeyError, OSError, sqlite3.Error, ValueError):
                schemas = None
            select_release(target)
            activated = True
            start_read_only(configuration, env)
            marker_body = {'commit': commit, 'previous_release': current.name, 'financial_execution': False}
            if 'data_contract' in manifest:
                marker_body['data_contract'] = manifest['data_contract']
                marker_body['installed_files_hash'] = installed_files_hash(target)
            pending_marker = marker.with_suffix('.tmp')
            pending_marker.write_text(json.dumps(marker_body) + '\n')
            os.replace(pending_marker, marker)
        except BaseException as error:
            # An application may already have written data: never restore a stale DB automatically.
            run('systemctl', 'stop', *SERVICES, 'agentrader-health.service')
            restored = False
            if activated and isinstance(error, (OSError, ValueError, subprocess.CalledProcessError)):
                try:
                    restored = rollback_release(current, manifest, schemas, configuration, env)
                except (KeyError, OSError, ValueError, sqlite3.Error, subprocess.CalledProcessError):
                    run('systemctl', 'stop', *SERVICES, 'agentrader-health.service')
            print('DEPLOY_FAILED_PREVIOUS_RELEASE_READ_ONLY' if restored else
                  'DEPLOY_FAILED_SERVICES_STOPPED_MANUAL_REVIEW_REQUIRED', file=sys.stderr)
            raise
        finally:
            if enabled:
                run('systemctl', 'start', *enabled)
    print('DEPLOYED_READ_ONLY', commit)


def dispatch(commit):
    if not re.fullmatch('[0-9a-f]{40}', commit):
        raise ValueError('INVALID_COMMIT')

    fd = os.open(DEPLOY_LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, 'r+b') as lock:
        metadata = os.fstat(fd)
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0
                or metadata.st_nlink != 1 or metadata.st_mode & 0o022):
            raise ValueError('DEPLOY_LOCK_INVALID')
        with_lock(lock, commit)


def with_lock(lock, commit):
    from grp import getgrnam
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        # Readers keep their locks during staging. A concurrent activation
        # has an exclusive lock, so even staging must wait for it to finish.
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('DEPLOYMENT_IN_PROGRESS') from None
        with (BASE / '.stage.lock').open('a') as writer:
            try:
                fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit('STAGING_IN_PROGRESS') from None
            return stage_only(commit)
    fd = lock.fileno()
    os.fchown(fd, 0, getgrnam('agentrader').gr_gid)
    os.fchmod(fd, 0o640)
    deploy(commit)


if __name__ == '__main__':
    dispatch(sys.argv[1])
