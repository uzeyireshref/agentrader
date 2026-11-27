"""Quiesced SQLite backup sets and non-destructive restore rehearsals."""
from contextlib import ExitStack, closing
from datetime import datetime, timezone
import hashlib
import json
import os
import tempfile
from pathlib import Path
import sqlite3
import time

from agentrader.shared.locking import execution_lock, execution_lock_path
from agentrader.shared.restore_fence import MARKER
from .restore_review import fence_restored_set

ROLES = ('application', 'execution', 'market', 'governor')
SCHEMA = 'agentrader-backup/1'


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=2)


def integrity(path):
    with closing(readonly(path)) as db:
        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('BACKUP_SQLITE_INTEGRITY_FAILED')


def sources(settings, governor=None):
    return dict(application=settings.application_database, execution=settings.execution_database,
                market=settings.market_database,
                governor=Path(governor) if governor else Path('data/request-governor.sqlite3').resolve())


def service_locks(settings):
    app = settings.application_database
    for suffix in ('.api.lock', '.bot-worker.lock', '.worker.lock', '.approval.lock'):
        yield app.with_name(app.name + suffix)
    yield execution_lock_path(settings.execution_database)


def create_backup(settings, destination, *, governor=None, online=False):
    paths = {k: Path(v).resolve() for k, v in sources(settings, governor).items()}
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError('BACKUP_DESTINATION_MUST_NOT_EXIST')
    if len(set(paths.values())) != len(paths):
        raise ValueError('BACKUP_SOURCE_PATH_COLLISION')
    for path in paths.values():
        if path == destination or destination in path.parents or path in destination.parents:
            raise ValueError('BACKUP_SOURCE_DESTINATION_OVERLAP')
    if not paths['application'].is_file():
        raise ValueError('BACKUP_APPLICATION_NOT_INITIALIZED')
    # All service locks are acquired before any snapshot, including SQLite write
    # fences across the full set. Non-cooperating processes cannot write existing DBs.
    with ExitStack() as stack:
        if not online:
            for lock in service_locks(settings):
                stack.enter_context(execution_lock(lock))
        for path in paths.values():
            if path.exists() and not online:
                if not path.is_file():
                    raise ValueError('BACKUP_SOURCE_INVALID')
                # rw never creates a missing DB. Rollback releases the fence.
                db = stack.enter_context(closing(sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, timeout=2)))
                db.execute('BEGIN IMMEDIATE')
        destination.mkdir(mode=0o700, parents=True)
        entries = {}
        try:
            for role, path in paths.items():
                if not path.exists():
                    entries[role] = {'state': 'NOT_INITIALIZED'}
                    continue
                target = destination / (role + '.sqlite3')
                with closing(readonly(path)) as source, closing(sqlite3.connect(target)) as output:
                    deadline = time.monotonic() + 120
                    def progress(status, remaining, total):
                        if time.monotonic() > deadline:
                            raise ValueError('BACKUP_TIMEOUT')
                    source.backup(output, pages=256, progress=progress, sleep=.01)
                target.chmod(0o600)
                integrity(target)
                entries[role] = dict(state='PRESENT', file=target.name, size=target.stat().st_size, sha256=sha256(target))
            manifest = dict(schema=SCHEMA, created_at=datetime.now(timezone.utc).isoformat(),
                            consistency='PER_DATABASE_ONLY' if online else 'QUIESCED_SQLITE_SET',
                            cross_store_reconciliation='REQUIRED',
                            execution_origin=str(paths['execution']),
                            application_origin=str(paths['application']),
                            owner_sha256=hashlib.sha256(settings.owner.encode()).hexdigest(),
                            environment='BINANCE_USDM_DEMO', files=entries, encrypted=False,
                            financial_execution_authorized=False)
            (destination / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
            (destination / 'manifest.json').chmod(0o600)
        except BaseException:
            # Keep failed data for investigation, but never give it a valid manifest.
            (destination / 'manifest.json').unlink(missing_ok=True)
            raise
    return dict(status='BACKUP_CREATED', files=sum(v['state'] == 'PRESENT' for v in entries.values()),
                encrypted=False, financial_execution_authorized=False)


def verify_backup(folder):
    folder = Path(folder).resolve()
    target = folder / 'manifest.json'
    if target.stat().st_size > 32768:
        raise ValueError('BACKUP_MANIFEST_INVALID')
    manifest = json.loads(target.read_text(encoding='utf-8'))
    if (not isinstance(manifest,dict) or manifest.get('schema') != SCHEMA or manifest.get('environment') != 'BINANCE_USDM_DEMO'
            or manifest.get('consistency') not in ('QUIESCED_SQLITE_SET', 'PER_DATABASE_ONLY') or set(manifest['files']) != set(ROLES)
            or manifest.get('financial_execution_authorized') is not False):
        raise ValueError('BACKUP_MANIFEST_INVALID')
    for role, entry in manifest['files'].items():
        if not isinstance(entry,dict):
            raise ValueError('BACKUP_MANIFEST_INVALID')
        if entry == {'state': 'NOT_INITIALIZED'}:
            continue
        if entry.get('state') != 'PRESENT' or entry.get('file') != role + '.sqlite3':
            raise ValueError('BACKUP_MANIFEST_INVALID')
        path = folder / entry['file']
        if path.is_symlink() or not path.is_file() or path.stat().st_size != entry['size'] or sha256(path) != entry['sha256']:
            raise ValueError('BACKUP_CHECKSUM_MISMATCH')
        integrity(path)
    return manifest


def restore_drill(folder, destination, *, owner):
    manifest = verify_backup(folder)
    if manifest.get('owner_sha256') != hashlib.sha256(owner.encode()).hexdigest():
        raise ValueError('BACKUP_OWNER_MISMATCH')
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError('RESTORE_DESTINATION_MUST_NOT_EXIST')
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.restore-', dir=destination.parent))
    marker = staging / MARKER
    with marker.open('x', encoding='utf-8') as stream:
        json.dump(dict(schema='restore-review/1', exchange_reconciliation='REQUIRED',
                       automatic_worker_start=False, financial_execution_authorized=False), stream)
        stream.flush()
        os.fsync(stream.fileno())
    marker.chmod(0o600)
    for role, entry in manifest['files'].items():
        if entry['state'] == 'PRESENT':
            # Read-only backup, then restore through SQLite rather than copying WAL files.
            with closing(readonly(Path(folder) / entry['file'])) as source, \
                    closing(sqlite3.connect(staging / entry['file'])) as output:
                source.backup(output)
            (staging / entry['file']).chmod(0o600)
            integrity(staging / entry['file'])
    fence_restored_set(staging)
    if manifest.get('execution_origin') and manifest.get('application_origin'):
        from agentrader.shared.restore_fence import ORIGIN_KEY
        origin = json.dumps([manifest['execution_origin'], manifest['application_origin']])
        with closing(sqlite3.connect(staging / 'execution.sqlite3')) as db, db:
            db.execute('INSERT OR REPLACE INTO control VALUES (?,?)', (ORIGIN_KEY, origin))
    # A competing executor creates its lock inside the destination. Rename
    # cannot replace that nonempty directory, on either supported OS.
    staging.rename(destination)
    return dict(status='RESTORE_DRILL_PASSED', exchange_reconciliation='REQUIRED',
                automatic_worker_start=False, financial_execution_authorized=False)
