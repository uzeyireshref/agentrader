"""Local alert evaluation, safe fixed codes only. No credentials or exchange I/O."""
from contextlib import closing
from datetime import datetime
import hashlib
import math
from pathlib import Path
import shutil
import sqlite3
import time
import json
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request
from urllib.parse import urlsplit

from agentrader.application.bot_inbox import BotInbox
from agentrader.application.operations import operation_status
from agentrader.application.queries import StorageUnavailable
from .backup import readonly, verify_backup


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe_api(settings, port=8765):
    if type(port) is not int or not 1 <= port <= 65535:
        return False
    headers = {'Authorization': 'Bearer ' + settings.token}
    if settings.public_origin:
        headers['Host'] = urlsplit(settings.public_origin).netloc
    try:
        request = Request(f'http://127.0.0.1:{port}/api/health', headers=headers)
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=2) as response:
            value = json.loads(response.read(32768))
            if isinstance(value,dict) and value.get('service')=='agentrader' and value.get('status')=='OK':
                return value
            return False
    except (OSError, ValueError, TypeError):
        return False


def check_health(settings, *, backup=None, governor=None, clock=time.time, disk_usage=shutil.disk_usage,
                 api_probe=probe_api):
    alerts = []
    now = clock()
    if type(now) not in (int, float) or not math.isfinite(now) or now < 0:
        raise ValueError('HEALTH_CLOCK_INVALID')
    api=api_probe(settings)
    if not api:
        alerts.append('API_UNAVAILABLE')
    elif isinstance(api,dict):
        shadow=api.get('shadow_tracking',{})
        if not shadow.get('worker_running') or shadow.get('worker_error'):
            alerts.append('SHADOW_WORKER_UNAVAILABLE')
        if api.get('feed_health',{}).get('unserved'):
            alerts.append('REQUIRED_FEED_UNAVAILABLE')
    readiness=None
    try:
        with closing(readonly(settings.application_database)) as db:
            if db.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                alerts.append('APPLICATION_INTEGRITY_FAILED')
        inbox = BotInbox(settings, clock=clock).status()
        readiness=inbox['readiness']
        if settings.bot_enabled:
            if inbox['worker'] != 'FRESH':
                alerts.append('BOT_WORKER_NOT_FRESH')
            if inbox.get('progress') and inbox.get('readiness',{}).get('progressing') is False:
                alerts.append('BOT_LOOP_NOT_PROGRESSING')
            if inbox['error_code']:
                alerts.append('BOT_WORKER_ERROR')
            if (inbox['queue']['oldest_pending_age_seconds'] or 0) > 60:
                alerts.append('BOT_QUEUE_DELAYED')
            if (inbox['queue']['running_age_seconds'] or 0) > 120:
                alerts.append('BOT_JOB_STALLED')
        usage = disk_usage(Path(settings.application_database).parent)
        if usage.free < 1024 ** 3 or usage.free / usage.total < .10:
            alerts.append('DISK_SPACE_LOW')
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
        alerts.append('APPLICATION_UNAVAILABLE')
    try:
        operations = operation_status(settings.execution_database, settings.owner,
                                      governor_database=governor or Path('data/request-governor.sqlite3'), clock=clock)
        if operations['health'] != 'NO_LOCAL_BLOCKER_OBSERVED':
            alerts.append('EXECUTION_REVIEW_REQUIRED')
    except (StorageUnavailable, OSError, ValueError):
        alerts.append('EXECUTION_STATUS_UNAVAILABLE')
    if backup is None:
        alerts.append('BACKUP_NOT_CONFIGURED')
    else:
        try:
            manifest = verify_backup(backup)
            if manifest.get('owner_sha256') != hashlib.sha256(settings.owner.encode()).hexdigest():
                raise ValueError('BACKUP_OWNER_MISMATCH')
            created = datetime.fromisoformat(manifest['created_at'])
            if created.tzinfo is None:
                raise ValueError('BACKUP_TIME_INVALID')
            age = now - created.timestamp()
            if age < 0 or age > 26 * 3600:
                alerts.append('BACKUP_NOT_FRESH')
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
            alerts.append('BACKUP_INVALID')
    return dict(schema='beta-health/1', status='ATTENTION_REQUIRED' if alerts else 'NO_LOCAL_BLOCKER_OBSERVED',
                alerts=sorted(set(alerts)), observed_at=now, exchange_access='NOT_CHECKED',
                worker_readiness=readiness,feed_health=api.get('feed_health') if isinstance(api,dict) else None,
                trading_readiness='UNPROVEN', financial_execution_authorized=False)
