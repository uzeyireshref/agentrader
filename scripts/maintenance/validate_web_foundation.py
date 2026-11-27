"""W1 full offline regression plus isolated loopback HTTP/restart evidence."""

# Allow direct execution from any working directory.
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.acceptance.pytest_runner import run_pytest
from scripts.maintenance.check_local_api import check_local_api


def protected_snapshot():
    files = [ROOT / 'risk-demo.json']
    for name in ('execution.sqlite3', 'market.sqlite3'):
        files.extend(p for p in (ROOT / 'data').glob(name + '*') if p.is_file())
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.exists()}


def main():
    before = protected_snapshot()
    result = run_pytest(ROOT, 'tests')
    smoke = {'result': 'NOT_RUN'}
    smoke_error = False
    if result.returncode == 0:
        try:
            smoke = check_local_api()
        except Exception:
            smoke_error = True
            smoke = {'result': 'FAILED', 'error': 'LOCAL_API_CHECK_FAILED'}
    unchanged = before == protected_snapshot()
    date = datetime.now(timezone(timedelta(hours=4))).date().isoformat()
    passed = result.returncode == 0 and not result.skipped and not smoke_error and smoke['result'] == 'PASSED' and unchanged
    report = {'date': date, 'timezone': 'Asia/Baku', 'package': 'W1',
              'test_command': 'python scripts/maintenance/validate_web_foundation.py',
              'result': 'PASSED' if passed else 'FAILED', 'test_count': result.tests,
              'baseline_test_count': 594, 'new_test_count': result.tests - 594,
              'skipped_count': result.skipped,
              'failures': result.failures + result.errors,
              'verification': 'OFFLINE_FAKE_EXCHANGE_AND_ISOLATED_LOOPBACK_HTTP',
              'local_http': smoke, 'existing_runtime_databases_and_risk_unchanged_during_validation': unchanged,
              'demo_writes_performed': 0, 'external_messages_sent': 0,
              'background_monitor_started': False, 'server_left_running': False,
              'scheduled_tasks_registered': 0, 'web_chart_implemented': False,
              'trading_http_commands_enabled': False, 'details': 'docs/project/history/20-W1-YEREL-UYGULAMA-API.md'}
    destination = ROOT / ('reports/web-foundation-validation-' + date.replace('-', '') + '.json')
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(result.output, end='')
    print(json.dumps({'result': report['result'], 'test_count': result.tests,
                      'local_http': smoke['result'], 'report': str(destination.relative_to(ROOT))}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
