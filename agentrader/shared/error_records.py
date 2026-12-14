"""Bounded, best-effort diagnostics for failed user actions."""
import json
import logging
import math
import os
import re
import stat
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from queue import Empty, Full, Queue
from uuid import uuid4

from .locking import ExecutionBusy, execution_lock


RECORD_BYTES = 8192
FILE_BYTES = 5 * 1024 * 1024
BACKUPS = 3
QUEUE_SIZE = 256
_logger = logging.getLogger(__name__)
_active = ContextVar('user_error_record', default=None)
_decimal = re.compile(r'[+-]?(?:[0-9]{1,32}(?:[.,][0-9]{0,24})?|[.,][0-9]{1,24})(?:[eE][+-]?[0-9]{1,2})?')
_code = re.compile(r'[A-Z][A-Z0-9_]{0,79}')
_symbol = re.compile(r'[A-Z0-9]{2,20}USDT', re.ASCII)
_job_id = re.compile(r'(?:job|cmd)-[a-f0-9]{40}')
_uuid = re.compile(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}')
_frame = re.compile(r'[A-Za-z_][A-Za-z0-9_.<>]{0,80}')

_numbers = frozenset('''leverage entry stop target amount quantity price stopPrice triggerPrice activationPrice
    callbackRate driftBps trigger limit version revision expected_revision expected_version
    expected_drawing_revision count intervals grids lower upper gridLow gridHigh gridCount lowerPrice upperPrice
    stopLoss takeProfit targetPrice newPrice newQuantity new_price new_quantity close_quantity
    allocation percent fraction tolerance query_price ratio time start_time end_time reference_time
    expires_ms observed_at checked_at age_seconds max_age_seconds ttl_seconds countdown_ms heartbeat_ms lease_ms
    period offset length deviation width height lineWidth opacity before limit_price stop_price activation_price
    callback_rate trigger_price interpolation budget multiplier size window k d smoothing value ttl
    price_floor price_ceiling reference_price next_version expected_binding_revision activation callback floor ceiling cooldown_seconds'''.split())
_containers = frozenset('''payload draft parameters scope execution options entry targets trailing grid sizing risk_limits
    definition condition schedule channels actions inputs context queries query requests members plans orders
    operations configuration indicators params geometry anchors points style settings layout panes
    patch changes items package positions stop protection market conditions right upper notification_schedule
    reduction rule filters adjustment values cancel_timer orders drawings annotations arguments'''.split())
_enums = {
    'margin': {'isolated', 'cross', 'crossed', 'ISOLATED', 'CROSSED', 'CROSS'},
    'margin_mode': {'ISOLATED', 'CROSSED', 'CROSS'},
    'marginType': {'ISOLATED', 'CROSSED', 'CROSS'},
    'margin_type': {'ISOLATED', 'CROSSED', 'CROSS'},
    'positionMode': {'one-way', 'hedge'}, 'position_mode': {'one-way', 'hedge'},
    'positionSide': {'LONG', 'SHORT', 'BOTH'}, 'position_side': {'LONG', 'SHORT', 'BOTH'},
    'side': {'Long', 'Short', 'LONG', 'SHORT', 'BUY', 'SELL', 'BOTH'},
    'type': {'MARKET', 'LIMIT', 'STOP', 'STOP_MARKET', 'TAKE_PROFIT', 'TAKE_PROFIT_MARKET', 'TRAILING_STOP_MARKET'},
    'orderType': {'MARKET', 'LIMIT'}, 'order_type': {'MARKET', 'LIMIT'},
    'kind': {'SINGLE', 'GRID', 'NEUTRAL', 'HALT_ENTRY', 'STOP_GRID', 'RESUME_MONITOR',
             'horizontal_line', 'trend_line', 'long_plan', 'short_plan', 'channel', 'text', 'note',
             'SMA', 'EMA', 'RSI', 'MACD', 'BB', 'ATR', 'VWAP', 'SESSION_VWAP', 'ANCHORED_VWAP'},
    'strategy': {'SINGLE', 'GRID', 'NEUTRAL_GRID'}, 'sizing': {'MARGIN', 'MAX_LOSS', 'NOTIONAL'},
    'condition': {'IMMEDIATE', 'LIMIT', 'MARK_AT_OR_BELOW', 'MARK_AT_OR_ABOVE'},
    'tif': {'GTC', 'IOC', 'FOK', 'GTX', 'GTD'}, 'timeInForce': {'GTC', 'IOC', 'FOK', 'GTX', 'GTD'},
    'interval': {'1m', '3m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '8h', '12h', '1d', '3d', '1w', '1M'},
    'scale': {'LINEAR', 'LOG'}, 'workingType': {'MARK_PRICE', 'CONTRACT_PRICE'},
    'direction': {'ANY', 'ABOVE', 'BELOW'}, 'trigger_mode': {'ONCE', 'REPEAT'},
}
_enums['base_interval'] = _enums['interval']
_booleans = frozenset('''enabled close_position execute_demo reduceOnly closePosition priceProtect
    acknowledged dualSidePosition multiAssetsMargin feeBurn include_snapshots summary'''.split())
_domain_outcomes = {
    'UNKNOWN': 'indeterminate', 'NEEDS_REVIEW': 'indeterminate', 'SUBMITTING': 'indeterminate',
    'NOT_SENT': 'not_sent', 'READ_FAILED': 'external_error', 'REJECTED': 'rejected',
    'FAILED': 'failed', 'FINAL_WITH_ERRORS': 'partial_failure', 'INVALID_INPUT': 'validation_rejected',
    'REVISION_CONFLICT': 'rejected', 'NOT_FOUND': 'rejected', 'UNSUPPORTED_OPERATION': 'rejected',
    'SOURCE_MISMATCH': 'rejected', 'INVALIDATED': 'rejected', 'BLOCKED': 'blocked',
}
_risk_rejections = frozenset('''ACCOUNT_NOT_ELIGIBLE ACCOUNT_NOT_FLAT COLLATERAL_INSUFFICIENT
    NOTIONAL_LIMIT POSITION_COUNT_LIMIT TRADE_RISK_LIMIT TOTAL_RISK_LIMIT DAILY_LOSS_LIMIT
    LIQUIDATION_BUFFER LIQUIDATION_UNAVAILABLE TARGET_SYMBOL_OCCUPIED SESSION_PROTECTION_UNVERIFIED SESSION_STOP_DISABLED
    PRICE_MATCH_UNBOUNDED PRICE_DRIFT_EXCEEDED SNAPSHOT_STALE SESSION_ENTRY_CONFLICT
    POSITION_OWNERSHIP_UNVERIFIED POSITION_QUANTITY_MISMATCH ORDER_OWNERSHIP_UNVERIFIED ALGO_OWNERSHIP_UNVERIFIED'''.split())


def safe_code(value):
    return value if type(value) is str and _code.fullmatch(value) else None


def safe_attempt_id(value):
    return value if type(value) is str and _uuid.fullmatch(value) else None


def _known_secret(value, secrets):
    return type(value) is str and any(secret in value for secret in secrets)


def project_input(value, secrets=()):
    """Project specific, typed fields. Unknown, free-text and opaque values are omitted."""
    remaining = 192

    def visit(node, depth):
        nonlocal remaining
        if depth > 7 or not remaining:
            return None
        if type(node) is list:
            result = [child for item in node[:16] if (child := visit(item, depth + 1)) is not None]
            return result or None
        if type(node) is not dict:
            return None
        data = {}
        for key, item in node.items():
            if not remaining:
                break
            remaining -= 1
            if _known_secret(item, secrets):
                continue
            if key in _containers and type(item) in (dict, list):
                child = visit(item, depth + 1)
                if child is not None:
                    data[key] = child
            elif key in _enums and type(item) is str and item in _enums[key]:
                data[key] = item
            elif key in _booleans and type(item) is bool:
                data[key] = item
            elif key == 'symbol' and type(item) is str and _symbol.fullmatch(item):
                data[key] = item
            elif key in _numbers and type(item) in (str, int, float):
                if ((type(item) is str and len(item) <= 40 and _decimal.fullmatch(item))
                        or (type(item) is int and abs(item) <= 10**18)
                        or (type(item) is float and math.isfinite(item) and abs(item) <= 10**18)):
                    data[key] = item
        return data or None

    return visit(value, 0) or {}


def capture_input(value):
    attempt = _active.get()
    if attempt is not None:
        attempt.input(value)


def capture_cli_input(args):
    attempt = _active.get()
    if attempt is not None:
        value = vars(args)
        attempt.input(value)
        subcommand = value.get('command')
        if (type(subcommand) is str and re.fullmatch(r'[a-z][a-z-]{0,31}', subcommand)
                and not _known_secret(subcommand, attempt.secrets)):
            attempt.record['subcommand'] = subcommand


def capture_error(code, *, stage=None):
    attempt = _active.get()
    if attempt is not None:
        if stage is None and 'error_code' in attempt.record:
            attempt.message_key(code)
        else:
            attempt.failure(code, stage=stage)


def capture_result(result):
    attempt = _active.get()
    if attempt is not None:
        attempt.result(result)
    return result


def capture_exception(exc, code='UNEXPECTED_EXCEPTION'):
    attempt = _active.get()
    if attempt is not None:
        attempt.record_exception(exc, code)


def current_attempt():
    return _active.get()


@contextmanager
def use_attempt(attempt):
    marker = _active.set(attempt)
    try:
        yield
    finally:
        _active.reset(marker)


class ErrorAttempt:
    def __init__(self, sink, action, stage, source, *, attempt_id=None, secrets=()):
        self.sink = sink
        self.secrets = sink.secrets + tuple(secret for secret in secrets if type(secret) is str and secret)
        if not attempt_id or _known_secret(attempt_id, self.secrets):
            attempt_id = str(uuid4())
        self.record = dict(attempt_id=attempt_id, action=action, stage=stage, source=source)
        self.emitted = False

    def input(self, value, name='input'):
        try:
            fields = project_input(value, self.secrets)
            if fields:
                self.record[name] = fields
        except Exception:
            self.sink.drop('CAPTURE_FAILED')

    def correlate(self, **ids):
        for key in ('job_id', 'command_id', 'review_id'):
            value = ids.get(key)
            if type(value) is str and _job_id.fullmatch(value) and not _known_secret(value, self.secrets):
                self.record[key] = value

    def failure(self, code, *, stage=None, category=None, outcome=None):
        if stage:
            self.record['stage'] = stage
        if category:
            self.record['category'] = category
        if outcome:
            self.record['outcome'] = outcome
        if (code := safe_code(code)) and not _known_secret(code, self.secrets):
            self.record['error_code'] = code

    def message_key(self, code):
        if (code := safe_code(code)) and not _known_secret(code, self.secrets):
            self.record['message_key'] = code

    def exception(self, exc, *, frames=False):
        try:
            name = type(exc).__name__
            if _frame.fullmatch(name) and not _known_secret(name, self.secrets):
                self.record['exception'] = name
            if frames:
                positions = []
                trace = exc.__traceback__
                while trace is not None:
                    module = trace.tb_frame.f_globals.get('__name__', '')
                    function = trace.tb_frame.f_code.co_name
                    if (type(module) is str and module.startswith('agentrader.') and _frame.fullmatch(module)
                            and _frame.fullmatch(function) and not _known_secret(module + function, self.secrets)):
                        positions.append(dict(module=module, function=function, line=trace.tb_lineno))
                    trace = trace.tb_next
                self.record['frames'] = positions[-12:]
                if positions:
                    self.record['failure_source'] = positions[-1]['module']
        except Exception:
            self.sink.drop('CAPTURE_FAILED')

    def exchange(self, code, status, delivery):
        fields = {}
        if type(code) is int and -100000 <= code <= 100000:
            fields['code'] = code
        if type(status) is int and 100 <= status <= 599:
            fields['http_status'] = status
        if type(delivery) is str and delivery in ('NOT_SENT', 'REJECTED', 'UNKNOWN', 'READ_FAILED'):
            fields['delivery_status'] = delivery
        if fields:
            self.record['exchange'] = fields

    def record_exception(self, exc, code):
        from agentrader.bot.preflight_errors import PreflightRejection
        from .errors import ExchangeError, LocalRateLimit

        if isinstance(exc, PreflightRejection):
            reason = exc.reason
            category = 'preflight'
            if reason in ('ACCOUNT_MODE_UNVERIFIED', 'ACCOUNT_MODE_MISMATCH', 'ACCOUNT_SETTINGS_MISMATCH'):
                category = 'account_configuration'
            elif reason in _risk_rejections:
                category = 'financial_guard'
            self.failure(reason, stage='preflight', category=category, outcome='rejected')
            self.message_key(reason)
            self.exception(exc, frames=True)
            self.input(getattr(exc, 'plan_settings', None), 'normalized')
            self.input(getattr(exc, 'account_settings', None), 'observed')
            if getattr(exc, 'settings_source', None) == 'BINANCE_USDM_SYMBOL_CONFIG':
                self.record['observation_source'] = 'BINANCE_USDM_SYMBOL_CONFIG'
        elif isinstance(exc, ExchangeError):
            if exc.code == -2013:
                self.exception(exc, frames=True)
            delivery = exc.delivery_status
            self.exchange(exc.code, exc.http_status, delivery)
            from .exchange import allowed_requests
            route = getattr(exc, 'request_route', None)
            if isinstance(route, tuple) and route in allowed_requests():
                request = dict(method=route[0], route=route[1], retryable=exc.retryable is True)
                phase = getattr(exc, 'request_phase', None)
                if phase in ('budget','local_quota','request','authority','connect','dns','tls','connect_or_headers','body','decode','broker'):
                    request['phase'] = phase
                for key in ('request_attempt', 'elapsed_ms', 'budget_ms'):
                    value = getattr(exc, key, None)
                    if type(value) is int and value >= 0:
                        request[key] = value
                self.record['broker_request'] = request
            outcome = _domain_outcomes.get(delivery, 'external_error') if type(delivery) is str else 'external_error'
            if isinstance(exc, LocalRateLimit):
                self.failure(LocalRateLimit.reason, category='local_rate_limit', outcome=outcome)
            else:
                self.failure(code, category='external_service', outcome=outcome)
        elif isinstance(exc, (ValueError, TypeError, KeyError, ArithmeticError)):
            self.failure(safe_code(getattr(exc, 'code', None)) or code, category='validation', outcome='rejected')
            self.exception(exc, frames=True)
        else:
            self.failure(code, category='exception', outcome='failed')
            self.exception(exc, frames=True)

    def result(self, result):
        """Read known domain result fields without interpreting financial delivery."""
        try:
            if type(result) is not dict:
                return
            state = result.get('state')
            if type(state) is str and state in _domain_outcomes:
                self.record['domain_state'] = state
                detail = result.get('error')
                code = detail.get('code') if type(detail) is dict else result.get('error_code') or result.get('reason')
                self.failure(code or state, category='domain', outcome=_domain_outcomes[state])
            self.correlate(command_id=result.get('command_id'))
            nested = result.get('result')
            items = result.get('results')
            if type(items) is not list and type(nested) is dict:
                items = nested.get('orders') or nested.get('members') or nested.get('results')
            if type(items) is list:
                failures = []
                for position, item in enumerate(items[:32]):
                    if type(item) is not dict or safe_code(item.get('state')) not in _domain_outcomes:
                        continue
                    detail = item.get('error')
                    code = safe_code(detail.get('code')) if type(detail) is dict else safe_code(item.get('error_code'))
                    failures.append(dict(index=position, state=item['state'],
                                         code=code if code and not _known_secret(code, self.secrets) else item['state']))
                if failures:
                    self.record['items'] = failures
                    if 'outcome' not in self.record:
                        self.failure('ITEM_FAILURE', category='domain', outcome='partial_failure')
        except Exception:
            self.sink.drop('CAPTURE_FAILED')

    def job_result(self, job):
        if job.get('state') not in ('SUCCEEDED', 'FAILED', 'NEEDS_REVIEW'):
            return
        self.correlate(job_id=job.get('job_id'))
        result = job.get('result')
        if type(result) is dict:
            self.result(result)
            diagnostic = result.get('diagnostic')
            if type(diagnostic) is dict:
                if diagnostic.get('category') == 'EXCHANGE':
                    from .errors import LocalRateLimit
                    delivery = diagnostic.get('delivery_status')
                    if 'exchange' not in self.record:
                        self.exchange(diagnostic.get('code'), None, delivery)
                    status = _domain_outcomes.get(delivery, 'external_error') if type(delivery) is str else 'external_error'
                    if diagnostic.get('reason') == LocalRateLimit.reason and delivery == 'NOT_SENT':
                        self.failure(LocalRateLimit.reason, category='local_rate_limit', outcome=status)
                    else:
                        self.failure(job.get('error_code'), category='external_service', outcome=status)
                elif diagnostic.get('category') == 'PREFLIGHT':
                    self.failure(diagnostic.get('reason'), stage='preflight',
                                 category=self.record.get('category', 'preflight'), outcome='rejected')
        if job['state'] == 'NEEDS_REVIEW':
            self.failure(None, outcome='indeterminate')
        elif job['state'] == 'FAILED' and 'outcome' not in self.record:
            self.failure(job.get('error_code'), category=self.record.get('category', 'application'), outcome='failed')
        if 'outcome' in self.record:
            self.record['job_state'] = job['state']
            code = safe_code(job.get('error_code'))
            if code and not _known_secret(code, self.secrets):
                self.record['job_error_code'] = code
            self.emit()

    def emit(self):
        if not self.emitted and 'outcome' in self.record:
            self.emitted = True
            def scrub(value):
                if type(value) is dict:
                    return {key: scrub(item) for key, item in value.items() if not _known_secret(item, self.secrets)}
                if type(value) is list:
                    return [scrub(item) for item in value if not _known_secret(item, self.secrets)]
                return value
            self.sink.submit(scrub(self.record) if self.secrets else self.record)


class ErrorRecords:
    def __init__(self, directory, *, version=None, commit=None, file_bytes=FILE_BYTES, queue_size=QUEUE_SIZE, secrets=()):
        self.path = Path(directory) / 'errors.jsonl'
        self.version = version
        self.commit = commit
        self.secrets = tuple(secret for secret in secrets if secret)
        self.file_bytes = file_bytes
        self.queue = Queue(maxsize=queue_size)
        self.stopped = threading.Event()
        self.drop_lock = threading.Lock()
        self.dropped = {}
        self.writer = threading.Thread(target=self._write, name='user-error-records', daemon=True)
        self.writer.start()

    @classmethod
    def from_environment(cls):
        directory = os.environ.get('AGENTRADER_ERROR_DIRECTORY')
        if not directory:
            return None
        from importlib.metadata import PackageNotFoundError, version
        try:
            try:
                package = version('agentrader')
            except PackageNotFoundError:
                package = None
            commit = None
            manifest = Path('manifest.json')
            if manifest.is_file():
                try:
                    with manifest.open('rb') as stream:
                        data = json.loads(stream.read(32768))
                    value = data.get('commit') if type(data) is dict else None
                    if type(value) is str and re.fullmatch(r'[a-f0-9]{40}', value):
                        commit = value
                except (OSError, ValueError):
                    _logger.warning('USER_ERROR_RELEASE_METADATA_UNAVAILABLE')
            secrets = tuple(os.environ.get(key) for key in
                            ('AGENTRADER_WEB_TOKEN', 'AGENTRADER_CHART_BOT_TOKEN', 'BINANCE_DEMO_API_KEY', 'BINANCE_DEMO_API_SECRET'))
            return cls(directory, version=package, commit=commit, secrets=secrets)
        except (OSError, ValueError, RuntimeError):
            _logger.warning('USER_ERROR_RECORDS_UNAVAILABLE')
            return None

    def drop(self, reason, count=1):
        with self.drop_lock:
            self.dropped[reason] = self.dropped.get(reason, 0) + count

    def submit(self, record):
        try:
            if self.stopped.is_set():
                self.drop('WRITER_STOPPED')
                return
            self.queue.put_nowait(dict(record, event_id=str(uuid4()), schema='agentrader.error/1',
                                      ts_utc=datetime.now(timezone.utc).isoformat(timespec='milliseconds'),
                                      release={key: value for key, value in
                                               (('version', self.version), ('commit', self.commit)) if value}))
        except Full:
            self.drop('QUEUE_FULL')
        except Exception:
            self.drop('CAPTURE_FAILED')

    def close(self, timeout=1):
        self.stopped.set()
        self.writer.join(timeout)
        if self.writer.is_alive():
            _logger.warning('USER_ERROR_RECORDS_DRAIN_TIMEOUT pending=%d', self.queue.qsize())

    def _report_drops(self):
        with self.drop_lock:
            dropped, self.dropped = self.dropped, {}
        if dropped:
            _logger.warning('USER_ERROR_RECORDS_DROPPED %s', ','.join(f'{key}={count}' for key, count in dropped.items()))

    def _write(self):
        next_report = 0
        while not self.stopped.is_set() or not self.queue.empty():
            try:
                record = self.queue.get(timeout=.2)
            except Empty:
                record = None
            try:
                if record is not None:
                    line = self._line(record)
                    if len(line) > min(RECORD_BYTES, self.file_bytes):
                        # Preserve identifying and outcome evidence if an input projection is too large.
                        for key in ('input', 'review_input', 'query', 'items', 'frames'):
                            record.pop(key, None)
                        record['details_omitted'] = 'RECORD_LIMIT'
                        self.drop('DETAILS_OMITTED')
                        line = self._line(record)
                    if len(line) > min(RECORD_BYTES, self.file_bytes):
                        self.drop('RECORD_TOO_LARGE')
                    else:
                        self._append(line)
            except Exception:
                self.drop('WRITE_FAILED')
            if time.monotonic() >= next_report:
                self._report_drops()
                next_report = time.monotonic() + 60
        self._report_drops()

    @staticmethod
    def _line(record):
        return (json.dumps(record, ensure_ascii=True, separators=(',', ':'), allow_nan=False) + '\n').encode('ascii')

    def _append(self, line):
        # Contention is retried only before an append starts, in the writer thread.
        deadline = time.monotonic() + .2
        while True:
            try:
                self._append_locked(line)
                return
            except ExecutionBusy:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.005)

    def _append_locked(self, line):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        parent = self.path.parent.lstat()
        if not stat.S_ISDIR(parent.st_mode) or (os.name != 'nt' and parent.st_mode & 0o077):
            raise OSError('UNSAFE_DIAGNOSTIC_DIRECTORY')
        lock = self.path.with_suffix('.lock')
        fd = self._open(lock)
        os.close(fd)
        with execution_lock(lock):
            fd = self._open(self.path)
            try:
                end = os.lseek(fd, 0, os.SEEK_END)
                if end:
                    os.lseek(fd, max(0, end - RECORD_BYTES), os.SEEK_SET)
                    tail = os.read(fd, min(end, RECORD_BYTES))
                    if not tail.endswith(b'\n'):
                        end -= len(tail) - tail.rfind(b'\n') - 1
                        if b'\n' not in tail:
                            while end:
                                start = max(0, end - RECORD_BYTES)
                                os.lseek(fd, start, os.SEEK_SET)
                                index = os.read(fd, end - start).rfind(b'\n')
                                end = start if index < 0 else start + index + 1
                                if index >= 0:
                                    break
                        os.ftruncate(fd, end)
                        self.drop('INCOMPLETE_TAIL')
            finally:
                os.close(fd)
            if end + len(line) > self.file_bytes:
                for index in range(BACKUPS, 0, -1):
                    source = self.path if index == 1 else self.path.with_suffix(f'.jsonl.{index - 1}')
                    if source.exists():
                        os.replace(source, self.path.with_suffix(f'.jsonl.{index}'))
            fd = self._open(self.path)
            try:
                os.lseek(fd, 0, os.SEEK_END)
                if os.write(fd, line) != len(line):
                    raise OSError('PARTIAL_DIAGNOSTIC_WRITE')
            finally:
                os.close(fd)

    @staticmethod
    def _open(path):
        if path.is_symlink():
            raise OSError('UNSAFE_DIAGNOSTIC_FILE')
        fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
                     | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0), 0o600)
        metadata = os.fstat(fd)
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
                or (os.name != 'nt' and metadata.st_mode & 0o077)):
            os.close(fd)
            raise OSError('UNSAFE_DIAGNOSTIC_FILE')
        return fd
