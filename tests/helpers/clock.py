"""Keep a synthetic broker and its runner on one increasing wall clock."""
from contextlib import contextmanager
from datetime import datetime
import time
from unittest.mock import patch


@contextmanager
def stable_wall_clock(*, elapsed=None):
    # A later transport budget patch must not reset the broker's time origin.
    if elapsed is None:
        elapsed = time.monotonic
    wall, start = time.time(), elapsed()

    class PlanClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(time.time(), tz)

    with patch.object(time, 'time', lambda: wall + (elapsed() - start)), \
            patch('agentrader.bot.plans.datetime', PlanClock):
        yield
