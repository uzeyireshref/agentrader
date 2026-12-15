#!/usr/bin/env bash
set -euo pipefail

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
python -m venv "$work/venv"
source "$work/venv/bin/activate"
lock=deploy/beta/requirements-linux.lock
python -m pip download --only-binary=:all: --no-deps -r "$lock" -d "$work/wheelhouse"
python -m pip install --no-index --find-links "$work/wheelhouse" -r "$lock"
python -m pip install 'pytest==8.4.2'
npm_package=$(node -p "require('./frontend/package.json').packageManager")
if [[ "npm@$(npm --version)" != "$npm_package" ]]; then
    npm install --prefix "$work" --no-audit --no-fund "$npm_package"
    export PATH="$work/node_modules/.bin:$PATH"
fi
(cd frontend && npm ci --no-audit)

isolated() {
    sudo unshare --net bash -ec '
        ip link set lo up
        exec setpriv --reuid="$1" --regid="$2" --init-groups env PATH="$3" HOME="$4" "${@:5}"
    ' bash "$(id -u)" "$(id -g)" "$PATH" "$HOME" "$@"
}

isolated python scripts/acceptance/run_hardening.py
isolated python -m unittest discover -s deploy/github -p test_deploy.py
isolated python -m deploy.github.package "$work"
