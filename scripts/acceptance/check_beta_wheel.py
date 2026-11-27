"""Install the same locked wheel offline in two freshly created Ubuntu venvs."""
import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import sysconfig
import venv
from zipfile import ZipFile


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(args):
    assert platform.system() == 'Linux' and platform.machine() == 'x86_64'
    assert sys.version_info[:2] == (3, 12)
    assert platform.freedesktop_os_release()['VERSION_ID'] == '24.04'
    assert sysconfig.get_config_var('SOABI') == 'cpython-312-x86_64-linux-gnu'
    args.output.mkdir(parents=True, exist_ok=True)
    args.environments.mkdir(parents=True, exist_ok=False)
    env = dict(PATH=os.defpath, LANG='C.UTF-8', PIP_CONFIG_FILE=os.devnull,
               PIP_DISABLE_PIP_VERSION_CHECK='1', PYTHONNOUSERSITE='1')

    def run(command):
        return subprocess.check_output(command, env=env, cwd=args.environments, text=True, timeout=180)

    def normalize(name):
        return re.sub(r'[-_.]+', '-', name).lower()

    lock = dict(line.strip().split('==') for line in args.lock.read_text().splitlines()
                if line.strip() and not line.lstrip().startswith('#'))
    expected = {normalize(name): value for name, value in lock.items()}
    inputs = json.loads(args.inputs.read_bytes())
    contents = {}
    with ZipFile(args.wheel) as wheel:
        assert wheel.testzip() is None
        for entry in wheel.namelist():
            if entry.startswith('agentrader/'):
                source = entry
            elif '.data/data/share/agentrader/replay-inputs/' in entry:
                source = entry.split('/replay-inputs/', 1)[1]
            else:
                continue
            assert hashlib.sha256(wheel.read(entry)).hexdigest() == inputs[source], entry
            contents[entry] = inputs[source]
        assert {p for p in inputs if p.startswith('agentrader/')} <= set(contents)
        metadata = next(p for p in wheel.namelist() if p.endswith('.dist-info/METADATA'))
        expected['agentrader'] = re.search(r'^Version: (.+)$', wheel.read(metadata).decode(), re.M)[1]

    installed_check = '''
import hashlib,json,site,sys
from pathlib import Path
import agentrader,fastapi,uvicorn,httpx,pydantic_core,websocket,wsproto
from agentrader.chart.replay_report import replay_summary
root = Path(site.getsitepackages()[0])
assert Path(agentrader.__file__).resolve().is_relative_to(root)
assert replay_summary()['passed_count'] == 36
result = {}
for name, expected in json.loads(sys.argv[1]).items():
    path = root/name if name.startswith('agentrader/') else Path(sys.prefix)/name.split('.data/data/',1)[1]
    result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    assert result[name] == expected, name
print(json.dumps(dict(origin=str(agentrader.__file__),native=str(pydantic_core._pydantic_core.__file__),
                      replay_count=36,files=result),sort_keys=True))
'''
    for label in ('one', 'two'):
        folder = args.environments/label
        venv.EnvBuilder(with_pip=False).create(folder)
        python = folder/'bin/python'
        pip = [sys.executable,'-I','-m','pip','--python',str(python)]
        (args.output/f'install-{label}.log').write_text(run(pip+[
            'install','--no-index','--no-deps','--only-binary=:all:','--no-compile',
            '--find-links',str(args.wheelhouse),'-r',str(args.lock),str(args.wheel)]))
        inventory = json.loads(run(pip+['list','--format=json']))
        assert {normalize(row['name']):row['version'] for row in inventory} == expected
        (args.output/f'inventory-{label}.json').write_text(json.dumps(inventory,indent=2)+'\n')
        (args.output/f'pip-check-{label}.log').write_text(run(pip+['check']))
        (args.output/f'installed-{label}.json').write_text(
            run([str(python),'-I','-c',installed_check,json.dumps(contents)]))
        for cli in ([str(folder/'bin/agentrader'),'--help'],
                    [str(python),'-I','-m','agentrader','web','bot-worker','--help'],
                    [str(python),'-I','-m','agentrader','service','guardian-status','--help'],
                    [str(python),'-I','-m','agentrader','service','operations','--help']):
            run(cli)
    (args.output/'artifacts.json').write_text(json.dumps(dict(
        wheel={args.wheel.name:digest(args.wheel)},lock={args.lock.name:digest(args.lock)},
        wheelhouse={p.name:digest(p) for p in sorted(args.wheelhouse.glob('*.whl'))},
        python=platform.python_version(),architecture=platform.machine(),abi=sysconfig.get_config_var('SOABI'),
        glibc=platform.libc_ver()[1],installer=version('pip'),files=len(contents),packages=len(expected)),indent=2)+'\n')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ('wheel','wheelhouse','lock','inputs','output','environments'):
        parser.add_argument(field,type=lambda path:Path(path).absolute())
    check(parser.parse_args())
