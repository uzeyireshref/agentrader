"""Shared atomic-opening assertions for strategy runner tests."""
import sqlite3
from contextlib import closing, contextmanager
from unittest.mock import patch

from agentrader.shared.records import transaction


def assert_atomic_opening(case):
    case.authorize()
    plan_id = case.plan['plan_id']
    db = case.store.db
    stages = (
        'AFTER INSERT ON risk_reservations',
        "AFTER UPDATE ON plan_versions WHEN NEW.state='EXECUTING'",
        'AFTER INSERT ON managed_sessions',
    )
    for stage in stages:
        with case.subTest(stage=stage):
            db.execute(f"""CREATE TEMP TRIGGER fail_opening {stage}
                           BEGIN SELECT RAISE(ABORT, 'simulated opening failure'); END""")
            try:
                with case.assertRaisesRegex(sqlite3.IntegrityError, 'simulated opening failure'):
                    case.runner.open(plan_id, 1, True)
            finally:
                db.execute('DROP TRIGGER fail_opening')
            with closing(sqlite3.connect(case.path)) as reader:
                for table in ('risk_reservations', 'plan_actions', 'managed_sessions', 'intents'):
                    case.assertEqual(reader.execute(f'SELECT count(*) FROM {table}').fetchone()[0], 0)
                case.assertEqual(reader.execute('SELECT state,action_id,session_id FROM plan_versions').fetchone(),
                                 ('AUTHORIZED', None, None))
                case.assertEqual(reader.execute('SELECT plan_id FROM plan_slots').fetchone(), (plan_id,))
                case.assertEqual(reader.execute("SELECT count(*) FROM events WHERE event='plan_entry_claimed'").fetchone()[0], 0)
            case.assertEqual(case.x.calls, [])

    @contextmanager
    def interrupt_after_commit(store):
        with transaction(store) as writing:
            yield writing
        raise SystemExit(73)

    with patch('agentrader.bot.execution_runner.transaction', interrupt_after_commit):
        with case.assertRaises(SystemExit):
            case.runner.open(plan_id, 1, True)
    session, = case.store.sessions()
    with closing(sqlite3.connect(case.path)) as reader:
        case.assertEqual(reader.execute('SELECT state,action_id,session_id FROM plan_versions').fetchone(),
                         ('EXECUTING', session['entry_id'], session['id']))
        case.assertEqual(reader.execute('SELECT reservation_id,state FROM risk_reservations').fetchone(),
                         (session['id'], 'RESERVED'))
        case.assertEqual(reader.execute('SELECT action_id,state FROM plan_actions').fetchone(),
                         (session['entry_id'], 'CLAIMED'))
        case.assertEqual(reader.execute('SELECT count(*) FROM intents').fetchone()[0], 0)
    with case.assertRaises(ValueError):
        case.runner.open(plan_id, 1, True)
    case.assertEqual(case.x.calls, [])
