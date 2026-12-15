"""Regression evidence must describe the run that actually completed."""
import json
import sys
from unittest.mock import Mock

from scripts.acceptance import validate_development
from scripts.acceptance.pytest_runner import PytestRun
from scripts.chart import run_chart_acceptance_packages as browser


def test_development_gate_keeps_each_run_and_rejects_partial_or_changed_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(validate_development, 'ROOT', tmp_path)
    result = Mock()
    monkeypatch.setattr(validate_development, 'run_pytest', result)
    api = Mock(return_value={'result': 'PASSED'})
    monkeypatch.setattr(validate_development, 'check_local_api', api)
    for count, skipped in [(0, 0), (2, 1)]:
        result.return_value = PytestRun(0, '', count, [], [], skipped)
        assert validate_development.main() == 1
    api.assert_not_called()

    result.return_value = PytestRun(0, '', 2, [], [], 0)
    assert validate_development.main() == 0
    api.assert_called_once_with(include_drawings=True)

    def change_fixture(**kwargs):
        (tmp_path / 'risk-demo.json').write_text('{}', encoding='utf-8')
        return {'result': 'PASSED'}

    api.side_effect = change_fixture
    assert validate_development.main() == 1
    reports = [json.loads(f.read_text(encoding='utf-8')) for f in (tmp_path / 'reports').glob('*.json')]
    assert len(reports) == 4
    assert sum(r['result'] == 'PASSED' for r in reports) == 1
    assert any(not r['existing_runtime_databases_and_risk_unchanged_during_validation'] for r in reports)


def test_browser_resume_rechecks_modified_script_without_replaying_unchanged_peer(tmp_path, monkeypatch):
    scripts = tmp_path / 'scripts/chart'
    scripts.mkdir(parents=True)
    reports = tmp_path / 'reports'
    reports.mkdir()
    entries = [('one', 'chart/one.py', 'one.json', 'one'), ('two', 'chart/two.py', 'two.json', 'two')]
    for name, *_ in entries:
        (scripts / f'{name}.py').write_text('# original', encoding='utf-8')
    monkeypatch.setattr(browser, 'ROOT', tmp_path)
    monkeypatch.setattr(browser, 'PACKAGES', {'suite': entries})
    monkeypatch.setattr(sys, 'argv', ['runner', 'suite', '--output-dir', str(tmp_path / 'out')])
    calls = []

    def run(command, **kwargs):
        script = command[1]
        calls.append(script)
        if len(calls) <= 2:
            (reports / ('one.json' if script.endswith('one.py') else 'two.json')).write_text(
                '{"passed":true}', encoding='utf-8')
        return Mock(returncode=0)

    monkeypatch.setattr(browser.subprocess, 'run', run)
    assert browser.main() == 0
    (scripts / 'one.py').write_text('# changed', encoding='utf-8')
    sys.argv.append('--resume')
    assert browser.main() == 1
    assert calls == [str(scripts / name) for name in ('one.py', 'two.py', 'one.py')]
    suite = json.loads((tmp_path / 'out/suite-browser-suite.json').read_text(encoding='utf-8'))
    assert not suite['passed']
