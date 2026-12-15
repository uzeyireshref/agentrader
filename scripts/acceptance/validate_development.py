"""Run the test suite and loopback restart checks in an isolated checkout."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile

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
    http = {'result': 'NOT_RUN'}
    if result.passed:
        try:
            http = check_local_api(include_drawings=True)
        except Exception:
            http = {'result': 'FAILED', 'error': 'LOCAL_API_CHECK_FAILED'}
    unchanged = before == protected_snapshot()
    passed = result.passed and http['result'] == 'PASSED' and unchanged
    date = datetime.now(timezone(timedelta(hours=4))).date()
    report = {
        'date': date.isoformat(), 'timezone': 'Asia/Baku',
        'result': 'PASSED' if passed else 'FAILED',
        'test_count': result.tests, 'skipped_count': result.skipped,
        'failures': result.failures + result.errors,
        'local_http': http,
        'existing_runtime_databases_and_risk_unchanged_during_validation': unchanged,
    }
    reports = ROOT / 'reports'
    reports.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=reports, encoding='utf-8', delete=False,
                                     prefix=f'development-validation-{date:%Y%m%d}-', suffix='.json') as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
    print(result.output, end='')
    print(json.dumps({'result': report['result'], 'test_count': result.tests,
                      'http': http['result'], 'report': Path(out.name).relative_to(ROOT).as_posix()}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
