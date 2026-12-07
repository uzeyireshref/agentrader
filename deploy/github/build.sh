#!/usr/bin/env bash
set -euo pipefail
python -m venv .ci-venv
source .ci-venv/bin/activate
python -m pip install -r deploy/beta/requirements-linux.lock 'pytest==8.4.2'
npm install --global npm@11.19.0
(cd frontend && npm ci --no-audit)
mkdir -p reports/hardening-20261117
export SOURCE_DATE_EPOCH
SOURCE_DATE_EPOCH=$(git show -s --format=%ct HEAD)
# Isolate test processes and all descendants from external networks.
sudo unshare --net bash -c 'ip link set lo up; exec setpriv --reuid="$1" --regid="$2" --init-groups env PATH="$3" HOME="$4" python scripts/acceptance/run_hardening.py' bash "$(id -u)" "$(id -g)" "$PATH" "$HOME"
sudo unshare --net bash -c 'ip link set lo up; exec setpriv --reuid="$1" --regid="$2" --init-groups env PATH="$3" HOME="$4" python -m unittest discover -s deploy/github -p test_deploy.py' bash "$(id -u)" "$(id -g)" "$PATH" "$HOME"
python scripts/acceptance/verify_local_release.py
mkdir -p .ci-package/wheelhouse .ci-wheel-repeat
python -c 'from setuptools.build_meta import build_wheel; build_wheel(".ci-package")'
python -c 'from setuptools.build_meta import build_wheel; build_wheel(".ci-wheel-repeat")'
cmp .ci-package/agentrader-*.whl .ci-wheel-repeat/agentrader-*.whl
python -m pip download --only-binary=:all: --no-deps -r deploy/beta/requirements-linux.lock -d .ci-package/wheelhouse
cp deploy/beta/requirements-linux.lock .ci-package/
cp scripts/maintenance/beta_ops.py scripts/maintenance/beta_notify.py .ci-package/
cp reports/hardening-20261117/release-validation.json .ci-package/
python deploy/github/package.py
tar -czf release.tgz -C .ci-package .
