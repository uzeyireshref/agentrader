"""Süreç çökmesinde işletim sistemi tarafından bırakılan tek yürütücü kilidi."""
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from threading import local


_owned = local()
DEPLOY_LOCK = Path('/run/lock/agentrader-deploy.lock')
VPS_DATA = Path('/var/lib/agentrader')
VPS_RELEASES = Path('/opt/agentrader/releases')


def execution_database(path=None):
    if path is None:
        configured = Path(os.environ.get('AGENTRADER_EXECUTION_DATABASE', 'data/execution.sqlite3'))
        path = Path(__file__).resolve().parents[2] / configured
    return Path(path).resolve()


def execution_lock_path(database=None):
    database = execution_database(database)
    try:
        # SQLite WAL sidecars themselves are path-based. A hard-linked alias
        # cannot safely participate in the store or its execution lock.
        if database.stat().st_nlink > 1:
            raise ValueError('EXECUTION_DATABASE_HARD_LINK_DENIED')
    except FileNotFoundError:
        pass
    return database.with_name(database.name + '.execution.lock')


@contextmanager
def mutation_lock(database):
    """Reuse the physical lock only within its owning thread and process."""
    path = execution_lock_path(database)
    with deployment_lock(database):
        if path in getattr(_owned, 'paths', ()) and _owned.pid == os.getpid():
            yield
        else:
            with execution_lock(path):
                yield


class ExecutionBusy(ValueError):
    """The OS lock is held; callers must never force a second writer."""


@contextmanager
def deployment_lock(database=None, *, financial=True):
    if not financial or not managed_deployment(database):
        yield
        return
    import fcntl

    fd = os.open(DEPLOY_LOCK, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as lock:
        metadata = os.fstat(fd)
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != 0
                or metadata.st_nlink != 1 or metadata.st_mode & 0o022):
            raise ValueError('DEPLOY_LOCK_INVALID')
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ExecutionBusy('DEPLOYMENT_IN_PROGRESS') from None
        yield


def managed_deployment(database=None):
    return os.name == 'posix' and (
        Path(__file__).resolve().is_relative_to(VPS_RELEASES)
        or execution_database(database).is_relative_to(VPS_DATA)
    )


@contextmanager
def execution_lock(path=None):
    if path is None:
        path = execution_lock_path()
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = path.open('a+b')
    locked = False
    try:
        try:
            stream.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except OSError:
            raise ExecutionBusy('Başka bir işlem motoru çalışıyor; paralel emir gönderimi reddedildi.') from None
        if getattr(_owned, 'pid', None) != os.getpid():
            _owned.pid = os.getpid()
            _owned.paths = set()
        owned_paths = _owned.paths
        owned_paths.add(path)
        try:
            yield
        finally:
            owned_paths.remove(path)
    finally:
        if locked:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
        stream.close()
