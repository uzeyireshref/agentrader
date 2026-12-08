"""Provide disposable OS-authority anchors for tests and their child interpreters."""
from contextlib import closing, contextmanager
import importlib
from pathlib import Path
import sqlite3

from agentrader.shared import execution_owner as owner


def install(anchor, *, auto_enroll):
    owner.authority_anchor = lambda: Path(anchor)
    if not auto_enroll:
        return
    original = owner.execution_owner

    @contextmanager
    def provisioned(database=None, *, read_only=False):
        if not read_only and database is not None and not (Path(anchor) / 'domain.sqlite3').exists():
            path = Path(database)
            path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(path)):
                pass
            owner.initialize_authority(path)
        with original(database, read_only=read_only) as db:
            yield db

    owner.execution_owner = provisioned
    for module in ('agentrader.shared.exchange', 'agentrader.application.bot_worker',
                   'agentrader.bot.recovery_guardian', 'agentrader.maintenance.restore_review',
                   'agentrader.maintenance.restore_operator'):
        importlib.import_module(module).execution_owner = provisioned
