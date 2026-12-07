"""Bind the tested Git revision and every deployable file; include no user data."""
import hashlib
import json
from pathlib import Path
import subprocess

from server_deploy import data_contract


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == '__main__':
    root = Path('.ci-package')
    report = json.loads((root / 'release-validation.json').read_text())
    assert report['financial_exchange_actions_performed'] is False
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    files = {p.relative_to(root).as_posix(): digest(p)
             for p in sorted(root.rglob('*')) if p.is_file()}
    wheel, = root.glob('agentrader-*.whl')
    (root / 'manifest.json').write_text(json.dumps({
        'schema': 'github-readonly-deploy/1', 'commit': commit, 'files': files,
        'financial_execution': False, 'data_contract': data_contract(wheel, root),
    }, indent=2) + '\n', encoding='utf-8')
