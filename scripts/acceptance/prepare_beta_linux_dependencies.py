"""Resolve and pin beta web dependencies inside an isolated Linux venv, no global install."""
import json
from pathlib import Path
import subprocess
import tempfile
import venv

ROOT=Path(__file__).resolve().parents[2]


def main():
    folder=ROOT/'.tmp/beta-linux-dependencies'
    folder.mkdir(parents=True,exist_ok=True)
    python=folder/'venv/bin/python'
    result={'schema':'beta-linux-dependencies/1','passed':False,'global_install':False}
    try:
        if not python.exists():
            venv.EnvBuilder(with_pip=False).create(folder/'venv')
            with tempfile.TemporaryDirectory(prefix='beta-pip-') as name:
                bootstrap=Path(name)
                subprocess.run(['apt-get','download','python3-pip-whl'],cwd=bootstrap,check=True,capture_output=True,timeout=90)
                package=next(bootstrap.glob('python3-pip-whl_*.deb'))
                subprocess.run(['dpkg-deb','-x',str(package),str(bootstrap/'package')],check=True,capture_output=True)
                wheel=next((bootstrap/'package/usr/share/python-wheels').glob('pip-*.whl'))
                code='import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("pip",run_name="__main__")'
                subprocess.run([str(python),'-c',code,str(wheel),'install',str(wheel)],check=True,capture_output=True,timeout=60)
        subprocess.run([str(python),'-m','pip','install','setuptools>=68','wheel'],check=True,capture_output=True,timeout=180)
        subprocess.run([str(python),'-m','pip','install','--no-build-isolation','-e','.[web-test]'],cwd=ROOT,check=True,capture_output=True,timeout=300)
        installed=json.loads(subprocess.run([str(python),'-m','pip','list','--format=json'],check=True,capture_output=True,text=True).stdout)
        pins=sorted(p['name']+'=='+p['version'] for p in installed if p['name'].lower() not in ('agentrader','pip'))
        lock=ROOT/'deploy/beta/requirements-linux.lock'
        lock.write_text('# Resolved on Ubuntu 24.04 / Python 3.12 for this beta. Regenerate with prepare_beta_linux_dependencies.py.\n'+'\n'.join(pins)+'\n')
        result.update(passed=True,packages=len(pins),lock='deploy/beta/requirements-linux.lock')
    except Exception as error:
        result['error_type']=type(error).__name__
        if isinstance(error,subprocess.CalledProcessError):
            # A fixed marker is sufficient; do not dump index URLs or installer environment.
            result['stage']='DEPENDENCY_RESOLUTION_FAILED'
    out=ROOT/'reports/customer-beta-20261121'
    out.mkdir(parents=True,exist_ok=True)
    (out/'linux-dependencies.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
    return 0 if result['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
