from contextlib import closing
import sqlite3
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentrader.migrations import migrate, MIGRATIONS
from agentrader.application.commands import CommandQueue


class ApplicationMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'app.db'

    def test_repeat_preserves_existing_tables_user_version_and_queued_commands(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE old_records (body TEXT)')
            db.execute("INSERT INTO old_records VALUES ('kept')")
            db.execute('PRAGMA user_version=17')
        self.assertEqual(migrate(self.path), {'schema_version': MIGRATIONS[-1][0]})
        CommandQueue(self.path).accept('owner', {'request_id': 'r', 'action': 'runtime.inspect', 'payload': {}})
        migrate(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute('SELECT * FROM old_records').fetchone(), ('kept',))
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 17)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM app_commands').fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM app_schema_migrations').fetchone()[0], len(MIGRATIONS))

    def test_edited_migration_digest_is_rejected_without_losing_commands(self):
        migrate(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE app_schema_migrations SET digest='edited'")
        with self.assertRaises(ValueError):
            migrate(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute('SELECT digest FROM app_schema_migrations').fetchone()[0], 'edited')

    def test_future_version_is_rejected(self):
        migrate(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO app_schema_migrations VALUES (99,'future','hash')")
        with self.assertRaises(ValueError):
            migrate(self.path)

    def test_snapshot_indexes_upgrade_v16_in_place_and_preserve_old_rows(self):
        import hashlib,json
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('CREATE TABLE app_schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,digest TEXT NOT NULL)')
            for version,name,statements in MIGRATIONS:
                if version>16:
                    break
                for sql in statements:
                    db.execute(sql)
                db.execute('INSERT INTO app_schema_migrations VALUES(?,?,?)',
                           (version,name,hashlib.sha256(json.dumps(statements).encode()).hexdigest()))
            db.execute("""INSERT INTO app_bot_jobs VALUES('legacy','owner','SNAPSHOT','invalid','hash',
                          'SUCCEEDED',1,1,NULL,NULL,NULL)""")
        before=self.path.stat().st_ino
        for _ in range(2):
            self.assertEqual(migrate(self.path)['schema_version'],MIGRATIONS[-1][0])
        self.assertEqual(self.path.stat().st_ino,before)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT payload FROM app_bot_jobs WHERE job_id='legacy'").fetchone(),('invalid',))
            self.assertEqual(len(db.execute("SELECT name FROM sqlite_schema WHERE name LIKE 'app_bot_snapshot_%'").fetchall()),2)

    def test_adopted_bot_tables_keep_migration_name_and_allow_repeated_startup(self):
        import hashlib,json
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute('CREATE TABLE app_schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,digest TEXT NOT NULL)')
            for version,name,statements in MIGRATIONS[:13]:
                for sql in statements:db.execute(sql)
                db.execute('INSERT INTO app_schema_migrations VALUES(?,?,?)',(version,name,hashlib.sha256(json.dumps(statements).encode()).hexdigest()))
            for sql in MIGRATIONS[13][2][:2]:db.execute(sql)
            db.execute("INSERT INTO app_bot_worker VALUES('owner',1,'STOPPED',NULL)")
        migrate(self.path)
        migrate(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT name FROM app_schema_migrations WHERE version=14').fetchone()[0],'bot_terminal_queue')
            self.assertEqual(db.execute('SELECT owner FROM app_bot_worker').fetchone()[0],'owner')

    def test_failed_migration_rolls_back_all_ddl_and_preserves_existing_data(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE app_worker_state (legacy TEXT)')
            db.execute("INSERT INTO app_worker_state VALUES ('original')")
        with self.assertRaises(sqlite3.OperationalError):
            migrate(self.path)
        with closing(sqlite3.connect(self.path)) as db, db:
            self.assertEqual(db.execute('SELECT * FROM app_worker_state').fetchall(), [('original',)])
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn('app_commands', tables)
            self.assertNotIn('app_schema_migrations', tables)

    def seed_application_version(self,path,start):
        with patch('agentrader.migrations.MIGRATIONS',MIGRATIONS[:start]):
            migrate(path)
        with closing(sqlite3.connect(path)) as db,db:
            db.execute("INSERT INTO app_bot_worker VALUES('owner',1,'STOPPED',NULL)")

    def test_one_backup_has_real_baseline_for_each_upgrade(self):
        for start,end in ((14,16),(16,18),(17,18)):
            with self.subTest(start=start,end=end):
                path=self.path.with_name(f'upgrade-{start}.db')
                self.seed_application_version(path,start)
                with patch('agentrader.migrations.MIGRATIONS',MIGRATIONS[:end]):
                    for _ in range(2):
                        self.assertEqual(migrate(path)['schema_version'],end)
                backups=list(path.parent.glob(path.name+'.before-*.bak'))
                self.assertEqual(len(backups),1)
                self.assertIn(f'-from-v{start}-',backups[0].name)
                with closing(sqlite3.connect(backups[0])) as db:
                    self.assertEqual(db.execute('PRAGMA quick_check').fetchone(),('ok',))
                    self.assertEqual(db.execute('SELECT max(version) FROM app_schema_migrations').fetchone(),(start,))
                    self.assertEqual(db.execute('SELECT owner FROM app_bot_worker').fetchone(),('owner',))
                with closing(sqlite3.connect(path)) as db:
                    stamps=db.execute('SELECT version,digest FROM app_schema_migrations ORDER BY version').fetchall()
                    self.assertEqual(stamps,[(v,hashlib.sha256(json.dumps(sql).encode()).hexdigest())
                                             for v,_,sql in MIGRATIONS[:end]])
                    self.assertEqual(db.execute('SELECT owner FROM app_bot_worker').fetchone(),('owner',))

    def test_ddl_and_ledger_failure_roll_back_and_allow_retry(self):
        self.seed_application_version(self.path,16)
        for position in ('ddl','ledger'):
            with self.subTest(position=position):
                with closing(sqlite3.connect(self.path)) as db,db:
                    if position=='ddl':
                        db.execute('CREATE TABLE app_browser_sessions(blocker TEXT)')
                    else:
                        db.execute("""CREATE TRIGGER reject_v18 BEFORE INSERT ON app_schema_migrations
                            WHEN new.version=18 BEGIN SELECT RAISE(ABORT,'interrupted'); END""")
                with self.assertRaises(sqlite3.Error):
                    migrate(self.path)
                with closing(sqlite3.connect(self.path)) as db,db:
                    self.assertEqual(db.execute('SELECT max(version) FROM app_schema_migrations').fetchone(),(16,))
                    self.assertEqual(db.execute('SELECT owner FROM app_bot_worker').fetchone(),('owner',))
                    self.assertIsNone(db.execute("SELECT 1 FROM sqlite_schema WHERE name='app_bot_snapshot_lookup'").fetchone())
                    db.execute('DROP TABLE app_browser_sessions' if position=='ddl' else 'DROP TRIGGER reject_v18')
        for backup in self.path.parent.glob('*.bak'):
            with closing(sqlite3.connect(backup)) as db:
                self.assertEqual(db.execute('SELECT max(version) FROM app_schema_migrations').fetchone(),(16,))
        self.assertEqual(migrate(self.path)['schema_version'],18)

    def test_backup_failure_aborts_without_publishing_partial_copy(self):
        self.seed_application_version(self.path,17)
        with patch('agentrader.migrations.os.replace',side_effect=OSError('fixture')):
            with self.assertRaises(OSError):
                migrate(self.path)
        self.assertEqual(list(self.path.parent.glob('*.bak')),[])
        self.assertEqual(list(self.path.parent.glob('*.tmp')),[])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute('SELECT max(version) FROM app_schema_migrations').fetchone(),(17,))
        self.assertEqual(migrate(self.path)['schema_version'],18)
