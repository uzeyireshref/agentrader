"""Quiesced SQLite backup sets and non-destructive restore rehearsals."""
from contextlib import ExitStack, closing, nullcontext
from datetime import datetime, timezone
import hashlib
import json
import os
import tempfile
from pathlib import Path
import re
import sqlite3
import stat
import time
import uuid

from agentrader.shared.locking import execution_lock, execution_lock_path
from agentrader.shared.restore_fence import MARKER
from .restore_review import fence_restored_set

ROLES = ('application', 'execution', 'market', 'governor')
SCHEMA = 'agentrader-backup/1'
SCHEDULED_NAME = re.compile(r'[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}')
SCHEDULED_KEEP = 7
SCHEDULED_BYTES = 2 * 1024**3
BACKUP_MEMBERS = {'manifest.json', *(role + '.sqlite3' for role in ROLES)}
LEGACY_SIDECARS = ('-wal', '-shm')
BACKUP_SIDECARS = {role + '.sqlite3' + suffix for role in ROLES for suffix in (*LEGACY_SIDECARS, '-journal')}


def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def readonly(path, *, snapshot=False):
    uri = Path(path).resolve().as_uri() + '?mode=ro'
    # Backup members are complete standalone snapshots covered by their hashes.
    return sqlite3.connect(uri + ('&immutable=1' if snapshot else ''), uri=True, timeout=2)


def integrity(path):
    with closing(readonly(path, snapshot=True)) as db:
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
                    if output.execute('PRAGMA journal_mode=DELETE').fetchone()[0] != 'delete':
                        raise ValueError('BACKUP_SNAPSHOT_JOURNAL_MODE_INVALID')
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
    metadata = target.lstat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 32768:
        raise ValueError('BACKUP_MANIFEST_INVALID')
    manifest = json.loads(target.read_text(encoding='utf-8'))
    if (not isinstance(manifest,dict) or manifest.get('schema') != SCHEMA or manifest.get('environment') != 'BINANCE_USDM_DEMO'
            or manifest.get('consistency') not in ('QUIESCED_SQLITE_SET', 'PER_DATABASE_ONLY')
            or not isinstance(manifest.get('files'), dict) or set(manifest['files']) != set(ROLES)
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
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size != entry['size'] or sha256(path) != entry['sha256']:
            raise ValueError('BACKUP_CHECKSUM_MISMATCH')
        # Older backup verification could leave an empty WAL and a SHM cache
        # next to a complete, checksummed snapshot. Journal data has no manifest hash.
        for suffix in (*LEGACY_SIDECARS, '-journal'):
            try:
                metadata = path.with_name(path.name + suffix).lstat()
            except FileNotFoundError:
                continue
            if (suffix == '-journal' or not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
                    or suffix == '-wal' and metadata.st_size != 0):
                raise ValueError('BACKUP_UNVERIFIED_SIDECAR')
        integrity(path)
    return manifest


def _schedule_lock(root):
    control = root / '.scheduled'
    control.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = control / 'lock'
    if control.is_symlink() or control.is_junction() or lock.is_symlink():
        raise ValueError('BACKUP_CONTROL_PATH_INVALID')
    return execution_lock(lock)


def _backup_files(folder, allowed=BACKUP_MEMBERS):
    if folder.is_symlink() or folder.is_junction() or not folder.is_dir():
        raise ValueError('BACKUP_DIRECTORY_INVALID')
    files = {p.name: p for p in folder.iterdir()}
    if not files.keys() <= allowed or any(
        not stat.S_ISREG(p.lstat().st_mode) or p.lstat().st_nlink != 1 for p in files.values()
    ):
        raise ValueError('BACKUP_DIRECTORY_HAS_UNMANAGED_CONTENT')
    return files


def _clear_slot(folder):
    if not folder.exists() and not folder.is_symlink():
        return
    for path in _backup_files(folder, BACKUP_MEMBERS | BACKUP_SIDECARS).values():
        path.unlink()
    folder.rmdir()


def _sync_directory(path):
    if os.name != 'nt':
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def latest_backup(root, *, missing_ok=False):
    pointer = Path(root) / 'latest.json'
    try:
        metadata = pointer.lstat()
    except FileNotFoundError:
        if missing_ok:
            return None
        raise
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 4096:
        raise ValueError('BACKUP_POINTER_INVALID')
    payload = json.loads(pointer.read_text(encoding='utf-8'))
    name = payload.get('folder') if isinstance(payload, dict) else None
    if not isinstance(name, str) or not name or Path(name).name != name or '/' in name or '\\' in name or name in ('.', '..'):
        raise ValueError('BACKUP_POINTER_INVALID')
    return pointer.parent / name


def _scheduled_sets(root, manifest, latest):
    previous = []
    for folder in root.iterdir():
        authoritative = folder == latest
        if not SCHEDULED_NAME.fullmatch(folder.name):
            continue
        try:
            if folder.is_symlink() or folder.is_junction():
                raise ValueError('BACKUP_DIRECTORY_INVALID')
            old = verify_backup(folder)
            if (old['consistency'] != 'PER_DATABASE_ONLY'
                or any(old.get(k) != manifest[k] for k in ('owner_sha256', 'application_origin', 'execution_origin'))
                or old['files']['application']['state'] != 'PRESENT'
                or not isinstance(old.get('created_at'), str)):
                raise ValueError('BACKUP_SCHEDULED_SET_INVALID')
        except (FileNotFoundError, NotADirectoryError, ValueError, KeyError, TypeError):
            if authoritative:
                raise
            continue
        except sqlite3.DatabaseError as exc:
            # A failed read or lock is inconclusive; only known corruption can
            # be skipped, and only when the set is not the recovery authority.
            if authoritative or (getattr(exc, 'sqlite_errorcode', 0) & 0xff) not in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
                raise
            continue

        # A verified set contributes to source coverage even if its directory
        # contains an operator marker or files that automatic cleanup cannot own.
        members = {entry['file'] for entry in old['files'].values() if entry['state'] == 'PRESENT'}
        allowed = members | {'manifest.json', '.keep'}
        allowed.update(name + suffix for name in members for suffix in LEGACY_SIDECARS)
        try:
            files = _backup_files(folder, allowed)
            size = sum(p.stat().st_size for p in files.values())
            preserved = '.keep' in files
        except (OSError, ValueError):
            size, preserved = 0, True
        previous.append((old['created_at'], folder, size, old['files'], preserved))

    if latest is not None and not any(folder == latest for _, folder, _, _, _ in previous):
        raise ValueError('BACKUP_LATEST_SET_MISSING')
    return sorted(previous, reverse=True)


def _retain_scheduled(previous, current_size, retired):
    retained, total, removed = 1, current_size, 0
    for _, folder, size, _, preserved in previous:
        if preserved:
            continue
        if retained < 2 or (not removed and retained < SCHEDULED_KEEP and total + size <= SCHEDULED_BYTES):
            retained += 1
            total += size
        else:
            folder.rename(retired)
            _clear_slot(retired)
            removed += 1
    return dict(retained=retained, bytes=total, removed=removed, over_budget=total > SCHEDULED_BYTES)


def scheduled_backup(settings, root):
    root = Path(root).resolve()
    if any(root == p.resolve() or root in p.resolve().parents for p in sources(settings).values()):
        raise ValueError('BACKUP_ROOT_SOURCE_OVERLAP')
    with _schedule_lock(root):
        latest = latest_backup(root, missing_ok=True)
        if latest is not None and not SCHEDULED_NAME.fullmatch(latest.name):
            raise ValueError('BACKUP_POINTER_INVALID')
        control = root / '.scheduled'
        staging, retired = control / 'staging', control / 'retired'
        _clear_slot(staging)
        current = root / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8])
        pending = control / 'latest.json'
        pending.unlink(missing_ok=True)
        expected = {role for role, path in sources(settings).items() if path.exists()}
        try:
            result = create_backup(settings, staging, online=True)
            manifest = verify_backup(staging)
            current_size = sum(p.stat().st_size for p in _backup_files(staging).values())
            previous = _scheduled_sets(root, manifest, latest)
            expected.update(role for _, _, _, files, _ in previous
                            for role, entry in files.items() if entry['state'] == 'PRESENT')
            if any(manifest['files'][role]['state'] != 'PRESENT' for role in expected):
                raise ValueError('BACKUP_EXPECTED_SOURCE_MISSING')
            _clear_slot(retired)
            with (staging / 'manifest.json').open('r+b') as stream:
                os.fsync(stream.fileno())
            _sync_directory(staging)
            with pending.open('x', encoding='utf-8') as stream:
                json.dump({'folder': current.name}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            staging.rename(current)
            try:
                _sync_directory(root)
                pending.replace(root / 'latest.json')
            except OSError:
                current.rename(staging)
                raise
            _sync_directory(root)
        finally:
            _clear_slot(staging)
            pending.unlink(missing_ok=True)
        return result | {'retention': _retain_scheduled(previous, current_size, retired)}


def restore_drill(folder, destination, *, owner):
    folder = Path(folder).resolve()
    root = folder.parent
    scheduled = SCHEDULED_NAME.fullmatch(folder.name) and ((root / '.scheduled').exists() or (root / 'latest.json').is_file())
    with _schedule_lock(root) if scheduled else nullcontext():
        return _restore_drill(folder, destination, owner=owner)


def _restore_drill(folder, destination, *, owner):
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
            with closing(readonly(Path(folder) / entry['file'], snapshot=True)) as source, \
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
