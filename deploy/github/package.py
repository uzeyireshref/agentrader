"""Build two clean wheels from locally verified inputs and seal the read-only package."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

from packaging.utils import canonicalize_name, parse_wheel_filename

from agentrader.acceptance.release import REQUIRED_PACKAGE_INPUTS, verify
from deploy.github.server_deploy import data_contract, sha


def check_dependencies(folder, lock):
    expected = {}
    for line in lock.read_text().splitlines():
        if line.strip() and not line.startswith('#'):
            name, version = line.split('==')
            expected[canonicalize_name(name)] = version
    for path in folder.iterdir():
        if path.is_symlink() or not path.is_file():
            raise ValueError('UNEXPECTED_DEPENDENCY')
        name, version, _, _ = parse_wheel_filename(path.name)
        if expected.pop(name, None) != str(version):
            raise ValueError('UNEXPECTED_DEPENDENCY')
    if expected:
        raise ValueError('MISSING_DEPENDENCY')


def build_wheel(output, hashes):
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for name, expected in hashes.items():
            if name.startswith('agentrader/') or name in REQUIRED_PACKAGE_INPUTS or name == 'pyproject.toml':
                target = Path(tmp) / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(name, target)
                if sha(target) != expected:
                    raise ValueError('BUILD_INPUT_CHANGED')
        subprocess.run([sys.executable, '-c',
                        'import sys, setuptools.build_meta as b; b.build_wheel(sys.argv[1])',
                        output.resolve()], cwd=tmp, check=True)
    wheel, = output.glob('agentrader-*.whl')
    return wheel


def seal(root, commit):
    wheel, = root.glob('agentrader-*.whl')
    names = {wheel.name, 'requirements-linux.lock', 'release-validation.json',
             'beta_ops.py', 'beta_notify.py', 'wheelhouse'}
    if ({p.name for p in root.iterdir()} != names
            or any(p.is_symlink() for p in root.iterdir())):
        raise ValueError('UNEXPECTED_PACKAGE_CONTENT')
    check_dependencies(root / 'wheelhouse', root / 'requirements-linux.lock')
    files = {p.relative_to(root).as_posix(): sha(p)
             for p in sorted(root.rglob('*')) if p.is_file()}
    (root / 'manifest.json').write_text(json.dumps({
        'schema': 'github-readonly-deploy/1', 'commit': commit, 'files': files,
        'financial_execution': False, 'data_contract': data_contract(wheel, root),
    }, indent=2) + '\n', encoding='utf-8')
    with tarfile.open('release.tgz', 'w:gz') as archive:
        for name in [*files, 'manifest.json']:
            archive.add(root / name, arcname=name, recursive=False)


def main(work):
    report = Path('reports/hardening-20261117/release-validation.json')
    evidence = report.read_bytes()
    result = verify(Path.cwd(), report)
    if result['status'] != 'LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING':
        raise ValueError(result)
    acceptance = json.loads(evidence)
    if (evidence != report.read_bytes() or acceptance.get('hardening_scope') is not True
            or acceptance.get('beta_release_scope') is not True):
        raise ValueError('PACKAGE_EVIDENCE_INVALID')
    hashes = acceptance['source_sha256']
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    os.environ['SOURCE_DATE_EPOCH'] = subprocess.check_output(
        ['git', 'show', '-s', '--format=%ct', commit], text=True).strip()
    root = work / 'package'
    root.mkdir()
    (work / 'wheelhouse').rename(root / 'wheelhouse')
    for source in ('deploy/beta/requirements-linux.lock', 'scripts/maintenance/beta_ops.py',
                   'scripts/maintenance/beta_notify.py'):
        target = root / Path(source).name
        shutil.copyfile(source, target)
        if sha(target) != hashes[source]:
            raise ValueError('PACKAGE_INPUT_CHANGED')
    (root / report.name).write_bytes(evidence)
    wheel = build_wheel(root, hashes)
    if sha(wheel) != sha(build_wheel(work / 'repeat', hashes)):
        raise ValueError('WHEEL_MISMATCH')
    seal(root, commit)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
