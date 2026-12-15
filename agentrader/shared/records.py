"""Canonical JSON, content identity and atomic SQLite writes shared by product stores."""
from contextlib import contextmanager
import hashlib
import json


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


@contextmanager
def transaction(store):
    store.db.execute('BEGIN IMMEDIATE')
    try:
        yield store.db
        store.db.commit()
    except BaseException:
        store.db.rollback()
        raise
