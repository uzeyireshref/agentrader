"""Explicit beta backup, isolated restore, health and release commands. Restore review uses read-only exchange I/O."""
import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys
from datetime import datetime, timezone
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from agentrader.application.settings import WebSettings
from agentrader.maintenance.backup import create_backup, verify_backup, restore_drill
from functools import partial
from agentrader.maintenance.health import check_health, probe_api
from agentrader.maintenance.release import create_release, verify_release, rollback_check
from agentrader.shared.locking import ExecutionBusy


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    backup = sub.add_parser('backup')
    backup.add_argument('--output', type=Path, required=True)
    backup.add_argument('--governor', type=Path, default=Path('data/request-governor.sqlite3'))
    backup.add_argument('--online', action='store_true', help='Per-database snapshots; cross-store reconciliation required')
    daily = sub.add_parser('scheduled-backup')
    daily.add_argument('--directory', type=Path, required=True)
    verify = sub.add_parser('verify-backup')
    verify.add_argument('folder', type=Path)
    restore = sub.add_parser('restore-drill')
    restore.add_argument('folder', type=Path)
    restore.add_argument('--output', type=Path, required=True)
    for name in ('begin-restore-handover', 'complete-restore-review', 'reconcile-restore-close'):
        review = sub.add_parser(name)
        review.add_argument('--account-ref', required=True, help='Expected SHA-256 demo API credential reference')
        if name == 'reconcile-restore-close':
            review.add_argument('--session-id', required=True)
            review.add_argument('--order-id', type=int, action='append', required=True)
    enrollment = sub.add_parser('initialize-execution-authority')
    enrollment.add_argument('--account-ref', required=True)
    enrollment.add_argument('--adopt-legacy', action='store_true')
    sub.add_parser('recover-execution-descriptor')
    health = sub.add_parser('health')
    health.add_argument('--port', type=int, default=8765)
    health.add_argument('--backup', type=Path)
    health.add_argument('--governor', type=Path, default=Path('data/request-governor.sqlite3'))
    health.add_argument('--report', type=Path)
    health.add_argument('--backup-root', type=Path)
    release = sub.add_parser('prepare-release')
    release.add_argument('--output', type=Path, required=True)
    check = sub.add_parser('verify-release')
    check.add_argument('folder', type=Path)
    rollback = sub.add_parser('rollback-check')
    rollback.add_argument('folder', type=Path)
    args = parser.parse_args(argv)
    try:
        settings = WebSettings.load()
        if args.command == 'backup':
            result = create_backup(settings, args.output, governor=args.governor, online=args.online)
        elif args.command == 'scheduled-backup':
            leaf = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
            result = create_backup(settings, args.directory/leaf, online=True)
            pointer = args.directory/'latest.json'
            temporary = args.directory/('latest-' + uuid.uuid4().hex + '.tmp')
            temporary.write_text(json.dumps({'folder': leaf}), encoding='utf-8')
            temporary.replace(pointer)
        elif args.command == 'verify-backup':
            verify_backup(args.folder)
            result = dict(status='BACKUP_VERIFIED', financial_execution_authorized=False)
        elif args.command == 'restore-drill':
            result = restore_drill(args.folder, args.output, owner=settings.owner)
        elif args.command in ('begin-restore-handover', 'complete-restore-review', 'reconcile-restore-close'):
            from agentrader.maintenance.restore_review import begin_restore_handover, complete_restore_review
            from agentrader.shared.config import Config
            from agentrader.shared.exchange import DemoExchange, ExchangeError
            try:
                exchange = DemoExchange(Config.load(), database=settings.execution_database)
                if args.command == 'reconcile-restore-close':
                    result = reconcile_close(settings, exchange, args)
                else:
                    review = begin_restore_handover if args.command == 'begin-restore-handover' else complete_restore_review
                    result = review(settings, exchange, expected_account_ref=args.account_ref)
            except ExecutionBusy:
                print(json.dumps(dict(status='BLOCKED', error='RESTORE_EXECUTION_BUSY')))
                return 2
            except (ValueError, ExchangeError) as exc:
                code = str(exc)
                if not re.fullmatch(r'(?:RESTORE|FLAT_ACCOUNT|ACCOUNT_MODE|EXECUTION)_[A-Z_]+', code):
                    code = 'RESTORE_EXCHANGE_OR_RECONCILIATION_FAILED'
                print(json.dumps(dict(status='BLOCKED', error=code)))
                return 2
        elif args.command == 'initialize-execution-authority':
            from agentrader.shared.config import Config
            from agentrader.shared.exchange import DemoExchange, ExchangeError
            try:
                result = initialize_authority_command(settings, DemoExchange(Config.load()), args)
            except ExchangeError as exc:
                if not isinstance(exc, ValueError):
                    raise ValueError('EXECUTION_AUTHORITY_ACCOUNT_PROOF_FAILED') from exc
                raise
        elif args.command == 'recover-execution-descriptor':
            from agentrader.shared.execution_owner import recover_authority_descriptor
            recover_authority_descriptor()
            result = {'status':'EXECUTION_DESCRIPTOR_RECOVERED'}
        elif args.command == 'health':
            if args.backup_root:
                name = json.loads((args.backup_root/'latest.json').read_text(encoding='utf-8'))['folder']
                if not isinstance(name, str) or Path(name).name != name or '/' in name or '\\' in name or name in ('.','..'):
                    raise ValueError('BACKUP_POINTER_INVALID')
                args.backup = args.backup_root/name
            result = check_health(settings, backup=args.backup, governor=args.governor,
                                  api_probe=partial(probe_api, port=args.port))
            if args.report:
                args.report.parent.mkdir(parents=True, exist_ok=True)
                args.report.write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
        elif args.command == 'prepare-release':
            result = create_release(ROOT, args.output)
        elif args.command == 'verify-release':
            verify_release(args.folder)
            result = dict(status='RELEASE_VERIFIED', financial_execution_authorized=False)
        else:
            result = rollback_check(ROOT, args.folder, settings)
        print(json.dumps(result))
        return 1 if result['status'] == 'ATTENTION_REQUIRED' else 0
    except ExecutionBusy:
        print(json.dumps(dict(status='BLOCKED',error='SERVICES_MUST_BE_STOPPED_FOR_QUIESCED_BACKUP',financial_execution_authorized=False)))
        return 2
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        # Never print exception text, paths, DB bodies, owner or credentials.
        code = str(exc)
        if not isinstance(exc, ValueError) or not re.fullmatch(r'EXECUTION_AUTHORITY_[A-Z_]+', code):
            code = 'BETA_MAINTENANCE_FAILED'
        print(json.dumps(dict(status='BLOCKED', error=code, financial_execution_authorized=False)))
        return 2



def initialize_authority_command(settings, exchange, args):
    from contextlib import ExitStack, closing
    import hashlib
    import time

    from agentrader.maintenance.backup import service_locks
    from agentrader.maintenance.restore_review import confirmation_blocked, local_blockers, verify_flat_account
    from agentrader.shared.execution_owner import initialize_authority
    from agentrader.shared.locking import execution_lock
    from agentrader.shared.restore_fence import review_required
    from agentrader.shared.state import StateStore

    account_ref = hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
    if not exchange.config.api_key or args.account_ref != account_ref:
        raise ValueError('EXECUTION_AUTHORITY_CREDENTIAL_MISMATCH')
    if review_required(settings.execution_database):
        raise ValueError('EXECUTION_AUTHORITY_RESTORE_INELIGIBLE')
    with ExitStack() as stack:
        for lock in service_locks(settings):
            stack.enter_context(execution_lock(lock))
        store = stack.enter_context(closing(StateStore(settings.execution_database)))
        if review_required(store.path, store.db) or local_blockers(store, account_ref, settings.owner):
            raise ValueError('EXECUTION_AUTHORITY_STORE_RECONCILIATION_REQUIRED')
        if settings.application_database.is_file():
            with closing(sqlite3.connect(settings.application_database.as_uri() + '?mode=ro', uri=True)) as app:
                if confirmation_blocked(app, store, settings.owner, account_ref):
                    raise ValueError('EXECUTION_AUTHORITY_APPLICATION_RECONCILIATION_REQUIRED')
        observed = verify_flat_account(exchange)
        if time.monotonic() - observed > 15 or local_blockers(store, account_ref, settings.owner):
            raise ValueError('EXECUTION_AUTHORITY_EVIDENCE_EXPIRED')
        initialize_authority(store.path, legacy=args.adopt_legacy)
    return {'status':'EXECUTION_AUTHORITY_INITIALIZED'}


def reconcile_close(settings, exchange, args):
    from contextlib import closing
    import hashlib

    from agentrader.bot.account_runtime import runner_for
    from agentrader.bot.plans import PlanService
    from agentrader.bot.risk import RiskLimits
    from agentrader.maintenance.restore_operator import reconcile_operator_close
    from agentrader.shared.locking import mutation_lock
    from agentrader.shared.state import StateStore

    if (not exchange.config.api_key or args.account_ref != hashlib.sha256(exchange.config.api_key.encode()).hexdigest()
            or not settings.execution_database.is_file()):
        raise ValueError('RESTORE_ACCOUNT_OR_STORE_MISMATCH')
    with mutation_lock(settings.execution_database):
        with closing(StateStore(settings.execution_database)) as store:
            row = store.db.execute('SELECT body FROM managed_sessions WHERE session_id=?', (args.session_id,)).fetchone()
            if row is None:
                raise ValueError('RESTORE_OPERATOR_SESSION_REQUIRED')
            session = json.loads(row[0])
            runner = runner_for(PlanService(store, settings.owner), exchange,
                                RiskLimits.load(settings.bot_risk_profile), session)
            result = reconcile_operator_close(runner, args.session_id, args.order_id)
            return result | {'status': result['state']}


if __name__ == '__main__':
    raise SystemExit(main())
