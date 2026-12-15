import os
import sys
import subprocess
import io
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from agentrader.shared.state import StateStore
from scripts.bot.watch_approved_demo import restart_proof, emit


class DemoRestartTests(unittest.TestCase):
    def test_redirected_legacy_windows_log_keeps_turkish_text(self):
        buffer = io.BytesIO()
        stream = io.TextIOWrapper(buffer, encoding='cp1252')
        with patch('scripts.bot.watch_approved_demo.sys.stdout', stream):
            emit(event='işlem', reason='Giriş koşulu sağlandı')
        stream.flush()
        result = json.loads(buffer.getvalue().decode('ascii'))
        self.assertEqual(result['reason'], 'Giriş koşulu sağlandı')

    def test_separate_process_checkpoint_keeps_entry_and_stop(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            store = StateStore(Path(folder) / 'state.sqlite3')
            try:
                store.reserve('entry', '/fapi/v1/order', {'side': 'BUY'})
                store.reserve('partial', '/fapi/v1/order', {'side': 'SELL', 'reduceOnly': 'true'})
                session = {'id': 'session', 'entry_id': 'entry', 'plan': {'stop': '80000'}}
                before = {'session_id': 'session', 'entry_id': 'entry', 'stop': '80000', 'pid': -1}
                store.close()
                before['pid'] = os.getpid()
                child = subprocess.run([sys.executable, '-c', '''
import json, sys
from contextlib import closing
from pathlib import Path
from agentrader.shared.state import StateStore
from scripts.bot.watch_approved_demo import restart_proof
with closing(StateStore(Path(sys.argv[1]))) as store:
    print(json.dumps(restart_proof(store, json.loads(sys.argv[2]), json.loads(sys.argv[3]))))
''', str(Path(folder) / 'state.sqlite3'), json.dumps(session), json.dumps(before)],
                                       text=True, capture_output=True, check=True, timeout=20)
                proof = json.loads(child.stdout)
                self.assertNotEqual(proof['current_pid'], os.getpid())
                self.assertEqual(proof, dict(session_id='session', entry_id='entry', stop='80000',
                                             current_pid=proof['current_pid'], previous_pid=os.getpid(), buy_intents=1))
                store = StateStore(Path(folder) / 'state.sqlite3')
                before['pid'] = proof['current_pid']
                for change in ({'pid': os.getpid()}, {'entry_id':'partial'}, {'stop': '79999'}, {'session_id': 'other'}):
                    with self.subTest(change=change), self.assertRaises(ValueError):
                        restart_proof(store, session, before | change)
                store.reserve('duplicate', '/fapi/v1/order', {'side': 'BUY'})
                with self.assertRaises(ValueError):
                    restart_proof(store, session, before)
            finally:
                store.close()
