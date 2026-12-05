"""Explicit local worker. W1 processes runtime.inspect only, never trading actions."""
import time

from agentrader.shared.locking import execution_lock
from agentrader.shared.error_records import ErrorAttempt, safe_attempt_id
from .queries import StorageUnavailable


def process_one(service, *, error_records=None):
    claimed = service.queue.claim(service.settings.owner)
    if claimed is None:
        return {'state': 'IDLE'}
    if claimed['state'] == 'FAILED':
        _record_failure(error_records, claimed['request_id'], 'INVALID_STORED_COMMAND')
        return claimed
    rid = claimed['request_id']
    try:
        result = service.status()
    except (StorageUnavailable, OSError):
        service.queue.finish(service.settings.owner, rid, error_code='STATUS_UNAVAILABLE')
        _record_failure(error_records, rid, 'STATUS_UNAVAILABLE')
    else:
        service.queue.finish(service.settings.owner, rid, result=result)
    return service.command(rid)


def _record_failure(sink, request_id, code):
    if sink is not None:
        attempt = ErrorAttempt(sink, 'runtime.inspect', 'worker', __name__, attempt_id=safe_attempt_id(request_id))
        attempt.failure(code, category='application', outcome='failed')
        attempt.emit()


def run_worker(service, *, once=False, interval=2, sleep=time.sleep, emit=None, error_records=None):
    if type(interval) is not int or not 1 <= interval <= 10:
        raise ValueError('İşçi aralığı 1–10 saniye olmalı.')
    # Separate from the financial execution_lock path: read-only work may coexist
    # with an existing trading monitor. Only one application worker may claim.
    with execution_lock(service.settings.worker_lock):
        service.initialize()
        try:
            while True:
                service.queue.heartbeat('RUNNING')
                result = process_one(service, error_records=error_records)
                if emit is not None:
                    emit(result)
                if once:
                    return result
                sleep(interval)
        finally:
            service.queue.heartbeat('STOPPED')
