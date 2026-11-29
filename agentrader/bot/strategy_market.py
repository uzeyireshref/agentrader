"""Strategy mark ordering and the validity window of an approved price decision."""
from contextlib import contextmanager
from contextvars import ContextVar
import time

from agentrader.bot.risk import number
from agentrader.shared.errors import MarketDataDeferred


class EntryPriceDeferred(ValueError):
    """The fresh market price no longer permits the proposed entry."""

    reason = 'ENTRY_PRICE_DEFERRED'


def no_send_reason(evidence):
    if evidence.get('delivery_status') == 'NOT_SENT' and evidence.get('orderId') is None:
        reason = evidence.get('reason')
        if reason in ('AUTHORITY_EXPIRED', EntryPriceDeferred.reason, MarketDataDeferred.reason):
            return reason
    return None


class StrategyMark:
    def __init__(self, data, symbol, offset_ms, max_age_seconds):
        if not isinstance(data, dict) or data.get('symbol') != symbol or type(data.get('time')) is not int:
            raise ValueError('Fiyat sembolü/zamanı eksik.')
        self.data = data
        self.price = number(data.get('markPrice'))
        if self.price <= 0:
            raise ValueError('Pozitif strateji mark fiyatı gerekli.')
        self.timestamp = data['time']
        self.offset_ms = offset_ms
        self.max_age_ms = max_age_seconds * 1000
        sampled_at = time.monotonic()
        age = self._age()
        self.expires = sampled_at + (self.max_age_ms - max(0, age)) / 1000
        self.check()

    def _age(self):
        return int(time.time() * 1000) + self.offset_ms - self.timestamp

    def check(self):
        if not -1000 <= self._age() <= self.max_age_ms or time.monotonic() >= self.expires:
            raise MarketDataDeferred()


_mark_capture = ContextVar('strategy_mark_capture', default=None)


@contextmanager
def capture_strategy_marks(store, session_id):
    """Collect marks validated by this read-only recovery, including an equal revision."""
    marks = []
    token = _mark_capture.set((store, session_id, marks))
    try:
        yield marks
    finally:
        _mark_capture.reset(token)


def record_mark(store, session_id, mark):
    # Use the same persisted watermark across worker turns and process restarts.
    key = 'strategy_mark_time:' + session_id
    row = store.db.execute('SELECT value FROM control WHERE name=?', (key,)).fetchone()
    if row is not None:
        previous = int(row[0])
        if mark.timestamp < previous:
            raise MarketDataDeferred()
    if row is None or mark.timestamp != previous:
        with store.db:
            store.db.execute('INSERT OR REPLACE INTO control VALUES(?,?)', (key, str(mark.timestamp)))
    capture = _mark_capture.get()
    if capture is not None and capture[0] is store and capture[1] == session_id:
        capture[2].append(mark)
