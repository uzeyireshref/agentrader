"""Isolate the host-local financial authority from the developer installation."""
import hashlib
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parent / 'helpers'))
import authority_fixture


@pytest.fixture(autouse=True)
def isolated_execution_authority(request, monkeypatch, tmp_path_factory):
    from agentrader.shared import execution_owner

    key = hashlib.sha256(request.node.nodeid.encode()).hexdigest()[:24]
    directory = tmp_path_factory.getbasetemp() / 'execution-authority' / key
    anchor = directory / 'anchor'
    auto_enroll = request.path.name != 'test_authority_stop_lifecycle.py'
    startup = tmp_path_factory.getbasetemp() / 'test-python-startup'
    startup.mkdir(exist_ok=True)
    (startup / 'sitecustomize.py').write_text(
        'import os\nfrom authority_fixture import install\n'
        'install(os.environ["AGENTRADER_TEST_ANCHOR"], auto_enroll=os.environ["AGENTRADER_TEST_AUTO_ENROLL"]=="1")\n',
        encoding='utf-8')
    helpers = str(Path(__file__).parent / 'helpers')
    monkeypatch.setenv('PYTHONPATH', os.pathsep.join(filter(None, (
        str(startup), helpers, str(Path(__file__).resolve().parents[1]), os.environ.get('PYTHONPATH'),
    ))))
    monkeypatch.setenv('AGENTRADER_TEST_ANCHOR', str(anchor))
    monkeypatch.setenv('AGENTRADER_TEST_AUTO_ENROLL', '1' if auto_enroll else '0')
    monkeypatch.setenv('AGENTRADER_AUTHORITY_DIRECTORY', str(directory))
    monkeypatch.setenv('AGENTRADER_EXECUTION_DATABASE', str(directory / 'execution.sqlite3'))
    monkeypatch.setattr(execution_owner, 'authority_anchor', lambda: anchor)
    if auto_enroll:
        import importlib

        modules = [importlib.import_module(name) for name in (
            'agentrader.shared.exchange', 'agentrader.application.bot_worker',
            'agentrader.bot.recovery_guardian', 'agentrader.maintenance.restore_review',
            'agentrader.maintenance.restore_operator',
        )]
        for module in [execution_owner, *modules]:
            monkeypatch.setattr(module, 'execution_owner', execution_owner.execution_owner)
        authority_fixture.install(anchor, auto_enroll=True)
