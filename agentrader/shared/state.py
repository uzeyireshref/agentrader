"""SQLite üzerinde gönderim niyetleri ve kalıcı giriş durdurma durumu."""
import json
import sqlite3


class StateStore:
    def __init__(self, path=None):
        from .locking import execution_database, execution_lock_path
        path = self.path = execution_database(path)
        execution_lock_path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        from .transport import remaining_budget
        self.db = sqlite3.connect(path, timeout=remaining_budget(10))
        self.db.row_factory = sqlite3.Row
        from agentrader.shared.storage_context import bind_execution, check_execution
        from .restore_fence import REVIEW_KEY, marker_present
        schema = '''
            CREATE TABLE IF NOT EXISTS intents (
              client_id TEXT PRIMARY KEY, path TEXT NOT NULL, params TEXT NOT NULL,
              state TEXT NOT NULL, response TEXT, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS control (name TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS single_protection_evidence (
              session_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS events (
              id INTEGER PRIMARY KEY, event TEXT NOT NULL, payload TEXT NOT NULL,
              created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS managed_sessions (
              session_id TEXT PRIMARY KEY, body TEXT NOT NULL, active INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS plan_versions (
              plan_id TEXT NOT NULL, version INTEGER NOT NULL, body TEXT NOT NULL,
              digest TEXT NOT NULL, state TEXT NOT NULL, owner TEXT NOT NULL,
              token_hash TEXT NOT NULL, approval_until REAL, authorized_by TEXT,
              authorized_at REAL, action_id TEXT, session_id TEXT,
              PRIMARY KEY(plan_id,version));
            CREATE TABLE IF NOT EXISTS plan_slots (
              symbol TEXT PRIMARY KEY, plan_id TEXT NOT NULL, version INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS plan_actions (
              action_id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, version INTEGER NOT NULL,
              kind TEXT NOT NULL, state TEXT NOT NULL,
              UNIQUE(plan_id,version,kind));
            CREATE INDEX IF NOT EXISTS intents_by_state ON intents(state);
            CREATE INDEX IF NOT EXISTS managed_sessions_active
              ON managed_sessions(active) WHERE active=1;
            CREATE INDEX IF NOT EXISTS plan_versions_by_state
              ON plan_versions(state,plan_id,version,session_id);
        '''
        try:
            check_execution(self.db)
            self.db.execute('PRAGMA journal_mode=WAL')
            self.db.execute('PRAGMA synchronous=FULL')
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                check_execution(self.db)
                # executescript would commit the writer transaction before running the DDL.
                for statement in schema.strip().removesuffix(';').split(';'):
                    self.db.execute(statement)
                if self.db.execute('PRAGMA user_version').fetchone()[0] < 1:
                    self.db.execute('PRAGMA user_version=1')
                # bind_execution commits the namespace together with the schema.
                bind_execution(self.db)
            if marker_present(self.path):
                with self.db:
                    self.db.execute('BEGIN IMMEDIATE')
                    if marker_present(self.path):
                        self.db.execute('INSERT OR IGNORE INTO control VALUES (?,?)', (REVIEW_KEY, 'required'))
        except BaseException:
            self.db.close()
            raise

    def event(self, event, payload):
        with self.db:
            self.db.execute('INSERT INTO events(event,payload) VALUES (?,?)',
                            (event, json.dumps(payload)))

    def reserve(self, client_id, path, params):
        # UNIQUE kimlik iki süreçte de yalnızca bir gönderim hakkı verir.
        try:
            with self.db:
                self.db.execute('INSERT INTO intents(client_id,path,params,state) VALUES (?,?,?,?)',
                                (client_id, path, json.dumps(params), 'SUBMITTING'))
            return True
        except sqlite3.IntegrityError:
            return False

    def update(self, client_id, state, response=None, *, transaction=None):
        from contextlib import nullcontext

        if transaction is not None and (transaction is not self.db or not self.db.in_transaction):
            raise ValueError('Emir niyeti etkin depo işlemi gerektirir.')
        with (self.db if transaction is None else nullcontext(transaction)) as db:
            db.execute('UPDATE intents SET state=?,response=?,updated_at=CURRENT_TIMESTAMP WHERE client_id=?',
                       (state, json.dumps(response), client_id))

    def intents(self):
        return [dict(row) for row in self.db.execute('SELECT * FROM intents ORDER BY rowid')]

    def intent(self,client_id):
        row=self.db.execute('SELECT * FROM intents WHERE client_id=?',(client_id,)).fetchone()
        return dict(row)if row else None

    def halt(self, reason):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO control VALUES ('halt',?)", (reason,))

    def halt_reason(self):
        row = self.db.execute("SELECT value FROM control WHERE name='halt'").fetchone()
        return row[0] if row else None

    def clear_halt(self):
        with self.db:
            self.db.execute("DELETE FROM control WHERE name='halt'")

    def save_stream_observation(self, session_id, event):
        """Persist the REST barrier and sanitized audit record atomically."""
        body = json.dumps(event)
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO control VALUES (?,?)',
                            ('stream_pending:'+session_id, body))
            self.db.execute('INSERT INTO events(event,payload) VALUES (?,?)',
                            ('user_stream_observed', body))

    def pending_stream_observation(self, session_id):
        row = self.db.execute('SELECT value FROM control WHERE name=?',
                              ('stream_pending:'+session_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def clear_stream_observation(self, session_id, event_id):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            event = self.pending_stream_observation(session_id)
            if event is not None and event.get('event_id') != event_id:
                raise ValueError('Uzlaştırılacak kullanıcı akışı olayı değişti.')
            self.db.execute('DELETE FROM control WHERE name=?', ('stream_pending:'+session_id,))

    def unresolved_account_command(self):
        if self.db.execute("SELECT 1 FROM control WHERE name LIKE 'stream_pending:%'").fetchone():
            return True
        for table in ('account_commands','margin_commands','order_modifications'):
            if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                if self.db.execute(f"SELECT 1 FROM {table} WHERE state IN ('UNKNOWN','SUBMITTING','ACKNOWLEDGED')").fetchone():return True
        return False

    def runtime_health(self,session_id,report,observed_at,*,pause=None):
        from agentrader.shared.records import transaction
        with transaction(self):
            self._write_runtime_health(session_id,report,observed_at,pause)

    def _write_runtime_health(self,session_id,report,observed_at,pause):
        from agentrader.shared.monitor_health import SUCCESS_STATES
        from agentrader.bot.single_evidence import read_session_evidence
        from agentrader.bot.single_recovery import protection_conflicts, read_protection_conflicts
        body={'session_id':session_id,'state':report['state'],'observed_at':observed_at,
              'service_stopped':report.get('service_stopped',False)}
        evidence = read_session_evidence(self.db, session_id)
        if evidence:
            body.update(protection_revision=evidence[0], protection_state=evidence[1]['status'])
        old=self.db.execute('SELECT value FROM control WHERE name=?',('runtime_health:'+session_id,)).fetchone()
        previous=json.loads(old[0]) if old else {}
        if evidence:
            if isinstance(report.get('net_position_amount'), str):
                body['last_position'] = dict(amount=report['net_position_amount'], observed_at=observed_at)
            elif 'last_position' in previous:
                body['last_position'] = previous['last_position']
        pause_key='bot_monitor_paused:'+session_id
        paused=self.db.execute('SELECT 1 FROM control WHERE name=?',(pause_key,)).fetchone() is not None
        known=protection_conflicts(previous)
        conflicts = (read_protection_conflicts(self, session_id) if evidence else
                     protection_conflicts(dict(report, protection_conflicts=known)))
        if (paused and (previous.get('diagnostic') or {}).get('category')=='PROTECTION_EVIDENCE'
                and conflicts==known and not (body['state']=='CLOSED' and self.db.execute(
                    "SELECT 1 FROM managed_sessions WHERE session_id=? AND active=0 AND json_extract(body,'$.status')='CLOSED'",
                    (session_id,)).fetchone())):
            return  # A stale or uninformative read must not replace a pending review.
        if paused and body['service_stopped'] and body['state'] in SUCCESS_STATES:
            # A halted risk check does not resume the strategy monitor.
            body['state'] = 'SESSION_REVIEW_REQUIRED'
            if previous.get('diagnostic'):
                body['diagnostic'] = previous['diagnostic']
        healthy=body['state'] in SUCCESS_STATES and not body['service_stopped']
        previous_success=previous.get('last_success_at', previous.get('observed_at')
            if previous.get('state') in SUCCESS_STATES and not previous.get('service_stopped') else None)
        body['last_success_at']=observed_at if healthy else previous_success
        diagnostic=report.get('diagnostic')
        if isinstance(diagnostic,dict):
            body['diagnostic']={k:v for k,v in diagnostic.items() if k in ('category','code','http_status','delivery_status','retryable') and isinstance(v,(str,int,bool,type(None)))}
            if diagnostic.get('category')=='TRADE_HISTORY_COVERAGE':
                for key in ('window_start_ms','window_end_ms','checkpoint_covered_through_ms'):
                    if type(diagnostic.get(key)) is int:
                        body['diagnostic'][key] = diagnostic[key]
                for key in ('affected_session_id','checkpoint_digest'):
                    if isinstance(diagnostic.get(key), str):
                        body['diagnostic'][key] = diagnostic[key]
        if type(report.get('read_attempt')) is int:body['read_attempt']=report['read_attempt']
        if isinstance(report.get('close_status'),list):body['close_status']=report['close_status']
        if isinstance(report.get('net_position_amount'),str):body['net_position_amount']=report['net_position_amount']
        if healthy and body['state'] in ('GRID_RUNNING', 'GRID_DRAINING'):
            body['grid_position'] = report.get('position')
        if healthy and body['state'] in ('NEUTRAL_RUNNING', 'NEUTRAL_DRAINING'):
            body['grid_positions'] = report.get('positions')
        if healthy and 'grid' in report and ('grid_position' in body or 'grid_positions' in body):
            body['grid'] = report['grid']
        if conflicts:body['protection_conflicts']=conflicts
        from agentrader.shared.operation_telemetry import runtime_note
        runtime_note(self.db,body['state'],observed_at)
        if pause is not None:
            self.db.execute('INSERT OR REPLACE INTO control VALUES (?,?)',
                            (pause_key,json.dumps(pause)))
        self.db.execute('INSERT OR REPLACE INTO control VALUES (?,?)',
                        ('runtime_health:'+session_id,json.dumps(body)))

    def service_stop_request(self,session_id):
        row=self.db.execute('SELECT value FROM control WHERE name=?',('service_stop:'+session_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def close(self):
        self.db.close()

    def create_session(self, session, *, _db):
        if _db is not self.db or not _db.in_transaction:
            raise ValueError('Yeni oturum etkin depo işlemi gerektirir.')
        _db.execute('INSERT INTO managed_sessions VALUES (?,?,?)',
                    (session['id'], json.dumps(session), int(session['active'])))

    def save_session(self, session, *, deadline=None):
        with self.db:
            if deadline is not None:
                self.db.execute('BEGIN IMMEDIATE')
                deadline.check()
            self.db.execute('INSERT OR REPLACE INTO managed_sessions VALUES (?,?,?)',
                            (session['id'], json.dumps(session), int(session['active'])))
            if deadline is not None:
                deadline.check()

    def sessions(self, active=True):
        return [json.loads(row['body']) for row in self.db.execute(
            'SELECT body FROM managed_sessions WHERE active=? ORDER BY rowid', (int(active),))]

    def active_session(self, session_id):
        row = self.db.execute('SELECT body FROM managed_sessions WHERE session_id=? AND active=1',
                              (session_id,)).fetchone()
        return json.loads(row['body']) if row is not None else None
