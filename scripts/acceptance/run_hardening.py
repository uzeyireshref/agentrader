"""Reproduce current offline acceptance and bind all runtime, frontend and test sources."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from agentrader.acceptance.release import INDICATOR_REFERENCE_GENERATOR, REQUIRED_PACKAGE_INPUTS, verify
from scripts.acceptance.pytest_runner import run_pytest

OUT=ROOT/'reports/hardening-20261117'


def source_paths():
    result=set()
    for directory in ('agentrader','tests','scripts/acceptance','scripts/maintenance','frontend/src','frontend/tests','frontend/scripts','docs/development/hardening-20261117','deploy/beta'):
        for path in (ROOT/directory).rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and (path.suffix in ('.py','.ts','.tsx','.json','.css','.md') or directory.startswith(('frontend/','deploy/'))):
                result.add(path)
    result.add(ROOT/INDICATOR_REFERENCE_GENERATOR)
    for name in ('package.json','package-lock.json','tsconfig.json','vite.config.ts','index.html'):
        result.add(ROOT/'frontend'/name)
    result.update(ROOT/p for p in REQUIRED_PACKAGE_INPUTS | {'pyproject.toml'})
    result.update(p for p in (ROOT/'agentrader/web_assets').rglob('*') if p.is_file())
    result.update(ROOT/p for p in ('docs/development/exchange-operations-20261115/packages.json','docs/development/exchange-operations-20261115/G23-scope.json'))
    return sorted(result)


def hashes():
    return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in source_paths()}


def run(name, args, cwd=ROOT, *, env=None):
    started=time.monotonic()
    result=subprocess.run(args,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',errors='replace',env=(os.environ if env is None else env)|{'PYTHONIOENCODING':'utf-8'})
    (OUT/(name+'.txt')).write_text(result.stdout,encoding='utf-8')
    print(name+': '+str(result.returncode),flush=True)
    if result.returncode:raise RuntimeError('ACCEPTANCE_FAILED: '+name)
    return result.stdout,round(time.monotonic()-started,3)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    current=OUT/'release-validation.json'
    if current.exists():
        current.replace(OUT/('release-validation.previous-'+uuid.uuid4().hex+'.json'))
    # Regenerate affected evidence, never rewrite old exchange-development reports.
    run('binding-evidence',[sys.executable,'scripts/chart/build_binding_evidence.py'])
    run('chart-replay',[sys.executable,'-c',
        "import json; from scripts.chart.run_chart_p7 import run_suite; from pathlib import Path; r=run_suite(); Path('reports/hardening-20261117/chart-replay.json').write_text(json.dumps(r,indent=2),encoding='utf-8'); assert r['passed']; Path('agentrader/replay_validation.json').write_text(json.dumps(r,indent=2)+'\\n',encoding='utf-8'); print(r['passed_count'])"])
    npm=['cmd.exe','/d','/c','npm'] if os.name=='nt' else ['npm']
    run('frontend-fixture',[sys.executable,INDICATOR_REFERENCE_GENERATOR])
    run('frontend-build',npm+['run','build'],ROOT/'frontend')
    before=hashes()
    started = time.monotonic()
    # Only snapshots from this Python run may feed the two React integration cases.
    with tempfile.TemporaryDirectory(prefix='agentrader-snapshot-') as folder:
        env = os.environ | {'AGENTRADER_PROTECTION_SNAPSHOT_DIR': folder}
        regression = run_pytest(ROOT, 'tests', env=env)
        seconds = round(time.monotonic()-started,3)
        (OUT/'python-tests.txt').write_text(regression.output,encoding='utf-8')
        if not regression.passed:
            raise RuntimeError('PYTHON_ACCEPTANCE_INCOMPLETE')
        tests = regression.tests
        output, front_seconds = run(
            'frontend-tests',
            npm + ['--node-options=--test-reporter=tap', 'test', '--', 'tests/integration/protectionSnapshot.tsx'],
            ROOT/'frontend', env=env,
        )
    front_tests=int(re.search(r'# tests (\d+)',output).group(1))
    if not front_tests or not all(re.search(rf'^# {field} 0$', output, re.M)
                                  for field in ('fail', 'skipped', 'cancelled', 'todo')):
        raise RuntimeError('FRONTEND_ACCEPTANCE_INCOMPLETE')
    run('reliability',[sys.executable,'scripts/acceptance/run_reliability.py','--output',str(OUT/'reliability.json')])
    run('data-access-benchmark',[sys.executable,'scripts/maintenance/benchmark_hardening.py','--output',str(OUT/'after-data-access.json')])
    run('indicator-benchmark',npm+['exec','--','tsx','scripts/benchmark-indicators.ts',str(OUT/'indicators.json')],ROOT/'frontend')
    after=hashes()
    if before!=after:raise RuntimeError('SOURCES_CHANGED_DURING_ACCEPTANCE')
    reliability=json.loads((OUT/'reliability.json').read_text(encoding='utf-8'))
    replay=json.loads((OUT/'chart-replay.json').read_text(encoding='utf-8'))
    report=dict(schema='reliability-priority-validation/1',hardening_scope=True,beta_release_scope=True,baseline_regression_tests=1672,
        full_regression=dict(tests_run=tests,seconds=seconds,result='OK',skipped=0),
        frontend=dict(tests_run=front_tests,seconds=front_seconds,result='OK',skipped=0,build='OK'),
        reliability_suite=reliability,chart_replay=dict(passed=replay['passed_count'],total=replay['total']),
        authenticated_exchange_acceptance='NOT_RUN',financial_exchange_actions_performed=False,
        browser_physical_acceptance='NOT_RUN',source_sha256=after)
    (OUT/'release-validation.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    result=verify(ROOT,OUT/'release-validation.json');print(json.dumps(result),flush=True)
    return 0 if result['status']=='LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING' else 1

if __name__=='__main__':raise SystemExit(main())
