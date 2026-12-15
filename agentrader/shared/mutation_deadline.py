"""Absolute authority for a single mutation, checked again at transport dispatch."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from math import isfinite
from pathlib import Path
import sys
import time
from uuid import UUID

from .errors import ExchangeError, MarketDataDeferred


_sending = ContextVar('mutation_deadline', default=())
_authority = ContextVar('execution_authority', default=())
_monitor_entry = ContextVar('monitor_entry_window',default=())

@contextmanager
def monitor_entry_window(deadline):
    token = _monitor_entry.set((deadline,))
    try:
        yield
    finally:
        _monitor_entry.reset(token)

def monitor_entry_allowed():
    limits = _monitor_entry.get()
    return not limits or limits[0] is not None and limits[0].remaining()>0

def suspend_monitor_entries():
    if _monitor_entry.get():
        _monitor_entry.set((None,))

def limit_monitor_entry(deadline):
    limits = _monitor_entry.get()
    return _MonitorEntryDeadline(deadline, limits[0]) if limits else deadline


class _MonitorEntryDeadline:
    def __init__(self, authority, readiness):
        self.authority = authority
        self.readiness = readiness

    def check(self):
        self.authority.check()
        if self.readiness is None or self.readiness.remaining() <= 0 or not monitor_entry_allowed():
            error = MarketDataDeferred()
            error.code = 'WORKER_READINESS_EXPIRED'
            raise error


@lru_cache(maxsize=1)
def _boot_clock():
    """Return the clock and its identity, shared by processes on this boot."""
    if sys.platform.startswith('linux') and hasattr(time, 'CLOCK_BOOTTIME'):
        boot = UUID(Path('/proc/sys/kernel/random/boot_id').read_text().strip())
        try:
            offsets = Path('/proc/self/timens_offsets').read_text().splitlines()
        except FileNotFoundError:
            offsets = []
        namespace_offset = next((' '.join(row.split()[1:]) for row in offsets
                                 if row.split()[:1] == ['boottime']), '0 0')
        return f'linux:{boot}:{namespace_offset}', lambda: time.clock_gettime(time.CLOCK_BOOTTIME)
    if sys.platform == 'win32':
        import ctypes

        ntdll = ctypes.WinDLL('ntdll')
        query_boot = ntdll.NtQuerySystemInformation
        query_boot.argtypes = (ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p)
        query_boot.restype = ctypes.c_long
        # SystemBootEnvironmentInformation starts with the system boot GUID.
        info = ctypes.create_string_buffer(32)
        if query_boot(90, info, len(info), None) != 0:
            raise OSError('Windows boot identity unavailable')
        boot = UUID(bytes_le=info.raw[:16])
        if not boot.int:
            raise OSError('Windows boot identity unavailable')
        kernel = ctypes.WinDLL('kernel32')
        query_time = getattr(kernel, 'QueryInterruptTimePrecise', None)
        if query_time is None:
            query_time = ctypes.WinDLL('kernelbase').QueryInterruptTimePrecise
        query_time.argtypes = (ctypes.POINTER(ctypes.c_ulonglong),)
        query_time.restype = None

        def read_time():
            ticks = ctypes.c_ulonglong()
            query_time(ctypes.byref(ticks))
            return ticks.value / 10_000_000

        return f'windows:{boot}', read_time
    raise OSError('Continuous boot clock unavailable')


def continuous_time():
    return _boot_clock()[1]()


def sample_authority_clock():
    """Sample before reading wall time, so sampling delays cannot extend TTL."""
    try:
        return _boot_clock()[0], continuous_time()
    except (OSError, ValueError, AttributeError):
        return None


def capture_authority(sample, now, expires_at):
    """Bind an absolute expiry to a continuous clock sample."""
    if sample is None:
        return None
    boot, start = sample
    return [boot, start, start + (expires_at - now)]


def _authority_remaining(proof):
    try:
        boot, start, end = proof
        if boot != _boot_clock()[0] or not all(type(t) in (int, float) and isfinite(t) for t in (start, end)):
            return 0
        current = continuous_time()
        return end - current if start <= current else 0
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        return 0


def authority_valid(proof):
    return _authority_remaining(proof) > 0


class MutationDeadlineExpired(ExchangeError):
    reason = 'AUTHORITY_EXPIRED'

    def __init__(self):
        super().__init__('Gönderim yetkisi sona erdi.', delivery_status='NOT_SENT')


class MutationDeadline:
    def __init__(self, expires_at, clock=None, *, proofs=()):
        self.expires_at = expires_at
        self.clock = clock or (lambda: time.time())
        start = time.monotonic()
        self.started_at = self.clock()
        self.monotonic_until = start + (expires_at - self.started_at)
        self.proofs = proofs

    @classmethod
    def from_duration(cls, seconds):
        return cls(time.time() + seconds)

    def remaining(self, now=None):
        now = self.clock() if now is None else now
        if now < self.started_at:
            return 0
        return min(self.expires_at - now, self.monotonic_until - time.monotonic(),
                   *(_authority_remaining(proof) for proof in self.proofs))

    def check(self):
        if not self.remaining() > 0:
            raise MutationDeadlineExpired()


def command_deadline(body, clock=None):
    return MutationDeadline(body['expires_at'], clock, proofs=(body.get('authority_clock'),))


@contextmanager
def execution_authority(*deadlines):
    """Carry a limit through preflight to explicitly bounded mutations."""
    token = _authority.set((*_authority.get(), *(d for d in deadlines if d is not None)))
    try:
        yield
    finally:
        _authority.reset(token)


def bounded_expiry(expires_at, now, deadline):
    """Persist no more authority than is still available to this command."""
    return min(expires_at, *(now + bound.remaining(now) for bound in (*_authority.get(), deadline)))


def check_execution_authority(*deadlines):
    """Validate authority before accepting a durable or multi-step decision."""
    for deadline in (*_authority.get(), *deadlines):
        if deadline is not None:
            deadline.check()


def send_mutation(exchange, method, path, params, deadline, *, market_mark=None):
    deadlines = tuple(bound for bound in (deadline, market_mark) if bound is not None)
    token = _sending.set((*_sending.get(), *_authority.get(), *deadlines))
    try:
        check_mutation_deadline(method)
        return exchange.request(method, path, params)
    finally:
        _sending.reset(token)


def check_mutation_deadline(method):
    if method != 'GET':
        for deadline in _sending.get():
            deadline.check()


first_write_check = ContextVar('single_action_at_wire', default=None)


def check_first_write():
    verify = first_write_check.get()
    if verify is not None:
        verify()
