"""Shared unittest cases also support the explicit pytest fixture lifecycle."""
import time
import pytest
import test_multi_session
import test_neutral


@pytest.mark.parametrize('case_type', [test_multi_session.MultiSessionTests, test_neutral.NeutralTests])
def test_manual_teardown_restores_the_process_clock(case_type):
    original = time.time
    case = case_type()
    case.setUp()
    case.tearDown()
    assert time.time is original

