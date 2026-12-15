"""Keep a synthetic broker and its runner on one increasing wall clock."""
from contextlib import contextmanager
from datetime import datetime
import time
from unittest.mock import patch


@contextmanager
def stable_wall_clock():
    wall, start = time.time(), time.monotonic()

    class PlanClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(time.time(), tz)

    with patch.object(time, 'time', side_effect=lambda: wall + (time.monotonic() - start)), \
            patch('agentrader.bot.plans.datetime', PlanClock):
        yield
