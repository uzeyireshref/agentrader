"""Secret-free release directories and conservative pre-rollback compatibility checks."""
from contextlib import closing
from importlib import metadata
import hashlib
import json
from pathlib import Path
import shutil

from agentrader.migrations import MIGRATIONS
from .backup import readonly, sha256


def storage_contract(root):
    # A rollback may cross UI/API changes, but storage/execution implementation
    # changes require a separate reviewed migration. Do not guess compatibility.
    root = Path(root)
    paths = set((root/'agentrader/bot').rglob('*.py'))
    paths.update((root/'agentrader/shared').rglob('*.py'))
    paths.update((root/'agentrader/migrations').rglob('*.py'))
    paths.update((root/'agentrader/application').rglob('*.py'))
    paths.update((root/'agentrader/integration').rglob('*.py'))
    return hashlib.sha256(json.dumps({p.relative_to(root).as_posix():sha256(p) for p in sorted(paths)}, sort_keys=True).encode()).hexdigest()


def create_release(root, destination):
    from agentrader.acceptance.release import CAPABILITY_CATALOG, REQUIRED_PACKAGE_INPUTS, verify
    root, destination = Path(root).resolve(), Path(destination).resolve()
    report = root/'reports/hardening-20261117/release-validation.json'
    if verify(root, report)['status'] != 'LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING':
        raise ValueError('RELEASE_CURRENT_ACCEPTANCE_REQUIRED')
    if destination.exists():
        raise ValueError('RELEASE_DESTINATION_MUST_NOT_EXIST')
    if any(destination.is_relative_to(root/base) for base in ('agentrader','scripts','deploy','frontend','tests')):
        raise ValueError('RELEASE_DESTINATION_OVERLAPS_SOURCE')
    if not (root/'agentrader/web_assets/index.html').is_file():
        raise ValueError('RELEASE_FRONTEND_MISSING')
    if not (root/'deploy/beta/requirements-linux.lock').is_file():
        raise ValueError('RELEASE_LINUX_DEPENDENCY_LOCK_REQUIRED')
    if any(not (root/name).is_file() for name in REQUIRED_PACKAGE_INPUTS):
        raise ValueError('RELEASE_PACKAGE_INPUT_MISSING')
    selected = []
    for base in ('agentrader', 'deploy/beta', 'docs/development/customer-beta-20261121'):
        for path in (root/base).rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc':
                name = path.relative_to(root).as_posix()
                if name.startswith('agentrader/data/') and name != CAPABILITY_CATALOG:
                    continue
                selected.append(path)
    selected.extend(root/name for name in sorted(REQUIRED_PACKAGE_INPUTS - {CAPABILITY_CATALOG}))
    selected += [root/'pyproject.toml', root/'README.md',
                 root/'scripts/maintenance/beta_ops.py',root/'scripts/maintenance/beta_notify.py']
    # Packaging allowlist: do not include runtime data, .env, risk profile, logs,
    # user configuration or arbitrary root files, even when they are untracked.
    for path in selected:
        if path.is_symlink() or '.env' in path.name and not path.name.endswith('.env.example'):
            raise ValueError('RELEASE_UNEXPECTED_SOURCE')
        if path.suffix in ('.sqlite','.sqlite3','.db','.pem','.key','.log'):
            raise ValueError('RELEASE_UNEXPECTED_SOURCE')
    destination.mkdir(parents=True, mode=0o700)
    evidence_manifest=json.loads(report.read_text(encoding='utf-8'))['source_sha256']
    for path in selected:
        target = destination/path.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        expected=evidence_manifest.get(path.relative_to(root).as_posix())
        if expected is not None and sha256(target)!=expected:
            raise ValueError('RELEASE_SOURCE_CHANGED_DURING_COPY')
    evidence = destination/'acceptance/local-validation.json'
    evidence.parent.mkdir(parents=True)
    shutil.copyfile(report,evidence)
    installed = {}
    for name in ('fastapi','starlette','uvicorn','wsproto','websocket-client','tzdata','httpx'):
        try:
            installed[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            raise ValueError('RELEASE_DEPENDENCY_MISSING') from None
    manifest = dict(schema='beta-release/1', storage_contract=storage_contract(root),
                    migrations={str(v):hashlib.sha256(json.dumps(sql).encode()).hexdigest() for v, name, sql in MIGRATIONS},
                    files={p.relative_to(destination).as_posix():sha256(p) for p in sorted(destination.rglob('*')) if p.is_file()},
                    installed_versions=installed, python_lock='deploy/beta/requirements-linux.lock',
                    local_acceptance_sha256=sha256(report), financial_execution_authorized=False)
    (destination/'release-manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    return dict(status='RELEASE_PREPARED', files=len(manifest['files']),
                financial_execution_authorized=False)


def verify_release(folder):
    folder = Path(folder).resolve()
    target = folder/'release-manifest.json'
    if target.stat().st_size > 1024*1024:
        raise ValueError('RELEASE_MANIFEST_INVALID')
    manifest = json.loads(target.read_text(encoding='utf-8'))
    if not isinstance(manifest,dict) or manifest.get('schema') != 'beta-release/1' or not isinstance(manifest.get('files'), dict):
        raise ValueError('RELEASE_MANIFEST_INVALID')
    for name, expected in manifest['files'].items():
        original = folder/name
        path = original.resolve()
        if not path.is_relative_to(folder) or original.is_symlink() or sha256(path) != expected:
            raise ValueError('RELEASE_CHECKSUM_MISMATCH')
    actual = {p.relative_to(folder).as_posix() for p in folder.rglob('*')
              if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'
              and p.name != 'release-manifest.json' and '.venv' not in p.parts
              and not any(part.endswith('.egg-info') for part in p.relative_to(folder).parts)}
    if actual != set(manifest['files']):
        raise ValueError('RELEASE_UNEXPECTED_FILES')
    return manifest


def rollback_check(current_root, target_release, settings):
    manifest = verify_release(target_release)
    if manifest['storage_contract'] != storage_contract(current_root):
        raise ValueError('ROLLBACK_STORAGE_REVIEW_REQUIRED')
    with closing(readonly(settings.application_database)) as db:
        applied = {str(v):digest for v,digest in db.execute('SELECT version,digest FROM app_schema_migrations')}
    if (sorted(int(v) for v in applied) != list(range(1,len(applied)+1))
            or any(manifest['migrations'].get(v) != checksum for v,checksum in applied.items())):
        raise ValueError('ROLLBACK_MIGRATION_INCOMPATIBLE')
    return dict(status='ROLLBACK_COMPATIBILITY_PASSED', services_must_be_stopped=True,
                switch_performed=False, exchange_reconciliation='REQUIRED', financial_execution_authorized=False)
