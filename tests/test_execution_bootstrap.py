import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from agentrader.shared.state import StateStore
from agentrader.shared.storage_context import check_execution, execution_context_state


class ExecutionBootstrapTests(unittest.TestCase):
    def test_namespace_write_error_rolls_back_the_entire_bootstrap(self):
        real_connect = sqlite3.connect

        def deny_namespace_write(*args, **kwargs):
            db = real_connect(*args, **kwargs)
            db.set_authorizer(lambda action, table, *_: sqlite3.SQLITE_DENY
                              if action == sqlite3.SQLITE_INSERT and table == 'execution_namespace'
                              else sqlite3.SQLITE_OK)
            return db

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'execution.sqlite3'
            with patch('agentrader.shared.state.sqlite3.connect', side_effect=deny_namespace_write):
                with self.assertRaises(sqlite3.DatabaseError):
                    StateStore(path)

            with closing(real_connect(path)) as db:
                self.assertEqual(db.execute('SELECT name FROM sqlite_schema').fetchall(), [])
                self.assertEqual(db.execute('PRAGMA user_version').fetchone(), (0,))

            with closing(StateStore(path)) as store:
                self.assertEqual(execution_context_state(store.db), 'VERIFIED')
                self.assertEqual(store.db.execute('PRAGMA user_version').fetchone()[0], 1)
                self.assertFalse(store.db.in_transaction)

    def test_store_is_rechecked_after_taking_the_bootstrap_writer_lock(self):
        checked = []

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'execution.sqlite3'

            def add_unbound_table_after_first_check(db):
                check_execution(db)
                if not checked:
                    checked.append(True)
                    with closing(sqlite3.connect(path)) as other:
                        other.execute('CREATE TABLE foreign_record (value TEXT NOT NULL)')
                        with other:
                            other.execute("INSERT INTO foreign_record VALUES ('retained')")

            with patch('agentrader.shared.storage_context.check_execution',
                       side_effect=add_unbound_table_after_first_check):
                with self.assertRaisesRegex(ValueError, 'EXECUTION_CONTEXT_UNVERIFIED'):
                    StateStore(path)

            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute('SELECT name FROM sqlite_schema').fetchall(), [('foreign_record',)])
                self.assertEqual(db.execute('SELECT value FROM foreign_record').fetchall(), [('retained',)])
