"""Keep a synthetic broker and its runner on one increasing wall clock."""
from contextlib import contextmanager
import time
from unittest.mock import patch


@contextmanager
def stable_wall_clock():
    wall, start = time.time(), time.monotonic()
    with patch.object(time, 'time', side_effect=lambda: wall + (time.monotonic() - start)):
        yield
