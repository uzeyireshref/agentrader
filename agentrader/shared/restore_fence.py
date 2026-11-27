"""Fail-closed restore admission for the execution database."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
import sqlite3

from .errors import ExchangeError
from .locking import execution_database

MARKER = 'RESTORE_REVIEW_REQUIRED.json'
REQUIRED = 'RESTORE_RECONCILIATION_REQUIRED'
REVIEW_KEY = 'restore_review_required'
ORIGIN_KEY = 'restore_origin'
_permission = ContextVar('restore_recovery_request', default=None)


class RestoreReviewRequired(ValueError, ExchangeError):
    def __init__(self):
        ExchangeError.__init__(self, REQUIRED, delivery_status='NOT_SENT')


def marker_present(database):
    try:
        # A malformed marker or broken symlink is still a fence.
        (database.parent / MARKER).lstat()
        return True
    except FileNotFoundError:
        return False


def review_required(database, db=None):
    database = execution_database(database)
    if marker_present(database):
        return True
    if db is None:
        try:
            database.stat()
        except FileNotFoundError:
            return False
        with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as connection:
            return review_required(database, connection)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='control'").fetchone():
        return False
    return db.execute('SELECT 1 FROM control WHERE name=?', (REVIEW_KEY,)).fetchone() is not None


def require_reviewed(store):
    if review_required(store.path, store.db):
        raise RestoreReviewRequired()


@contextmanager
def verified_recovery_request(store, method, endpoint, params):
    """Authorize only the exact request selected by live session reconciliation."""
    token = _permission.set((store.path, method, endpoint, dict(params)))
    try:
        yield
    finally:
        _permission.reset(token)


def check_dispatch(database, method, endpoint, params, db=None):
    if review_required(database, db):
        if _permission.get() != (database, method, endpoint, dict(params or {})):
            raise RestoreReviewRequired()
