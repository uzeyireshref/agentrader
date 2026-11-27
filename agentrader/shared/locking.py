"""Süreç çökmesinde işletim sistemi tarafından bırakılan tek yürütücü kilidi."""
import os
from contextlib import contextmanager
from pathlib import Path
from threading import local


_owned = local()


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
    if path in getattr(_owned, 'paths', ()) and _owned.pid == os.getpid():
        yield
    else:
        with execution_lock(path):
            yield


class ExecutionBusy(ValueError):
    """The OS lock is held; callers must never force a second writer."""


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
