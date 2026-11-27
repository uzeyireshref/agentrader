"""Complete pre-server acceptance, with real local TLS browser and Linux template checks."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))


def main():
    from agentrader.application.settings import WebSettings
    from agentrader.application.service import ApplicationService
    from agentrader.shared.state import StateStore
    from agentrader.bot.plans import PlanService
    from agentrader.maintenance.backup import create_backup, restore_drill
    from agentrader.maintenance.release import create_release, verify_release, rollback_check
    from agentrader.acceptance.release import verify
    out=ROOT/'reports/customer-beta-20261121'
    out.mkdir(parents=True,exist_ok=True)
    target=out/'preflight.json'
    if target.exists():target.replace(out/('preflight.previous-'+uuid.uuid4().hex+'.json'))
    result=dict(schema='beta-pre-server/1',passed=False,financial_exchange_actions_performed=False,
                authenticated_exchange_acceptance='NOT_RUN',production_deployment='NOT_RUN')
    active_stage='INITIALIZATION'
    try:
        commands=[('hardening',[sys.executable,'scripts/acceptance/run_hardening.py']),
                  ('browser',[sys.executable,'scripts/acceptance/check_beta_browser.py']),
                  ('linux',(['wsl','-d','Ubuntu-24.04','--exec','.tmp/beta-linux-dependencies/venv/bin/python'] if os.name=='nt' else [str(ROOT/'.tmp/beta-linux-dependencies/venv/bin/python')])+
                   ['scripts/acceptance/check_beta_linux.py']),
                  ('layout',[sys.executable,'scripts/maintenance/check_project_layout.py'])]
        for name, command in commands:
            active_stage=name
            completed=subprocess.run(command,cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
            (out/(name+'.txt')).write_text(completed.stdout+completed.stderr,encoding='utf-8')
            print(name+': '+str(completed.returncode),flush=True)
            if completed.returncode:raise RuntimeError(name.upper()+'_FAILED')
        release=ROOT/'releases'/('beta-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])
        active_stage='release_and_restore_drill'
        result['release']=create_release(ROOT,release)
        verify_release(release)
        linux_python=(['wsl','-d','Ubuntu-24.04','--exec','.tmp/beta-linux-dependencies/venv/bin/python']
                      if os.name=='nt' else [str(ROOT/'.tmp/beta-linux-dependencies/venv/bin/python')])
        active_stage='prepare_linux_wheelhouse'
        cached=subprocess.run(linux_python+['scripts/acceptance/check_beta_install.py'],
                              cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
        (out/'wheelhouse.txt').write_text(cached.stdout+cached.stderr,encoding='utf-8')
        if cached.returncode:raise RuntimeError('LINUX_WHEELHOUSE_PREPARATION_FAILED')
        active_stage='clean_linux_install'
        installed=subprocess.run(linux_python+['scripts/acceptance/check_beta_install.py',release.relative_to(ROOT).as_posix()],
                                 cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
        (out/'fresh-install.txt').write_text(installed.stdout+installed.stderr,encoding='utf-8')
        print('clean-linux-install: '+str(installed.returncode),flush=True)
        if installed.returncode:raise RuntimeError('CLEAN_LINUX_INSTALL_FAILED')
        result['clean_linux_install']=json.loads((out/'fresh-install.json').read_text(encoding='utf-8'))
        active_stage='restore_and_rollback_drill'
        with tempfile.TemporaryDirectory(prefix='beta-drill-') as name:
            folder=Path(name)
            settings=WebSettings(application_database=folder/'application.sqlite3',
                                 execution_database=folder/'execution.sqlite3',market_database=folder/'market.sqlite3',
                                 owner='isolated-beta-drill')
            ApplicationService(settings).initialize()
            store=StateStore(settings.execution_database)
            try:
                PlanService(store,settings.owner)
                store.reserve('uncertain','/fapi/v1/order',{'symbol':'BTCUSDT'})
                store.update('uncertain','UNKNOWN')
                create_backup(settings,folder/'backup',governor=folder/'governor.sqlite3',runtime_lock=folder/'runtime.lock')
                result['restore_drill']=restore_drill(folder/'backup',folder/'restored',owner=settings.owner)
                result['rollback']=rollback_check(ROOT,release,settings)
            finally:store.close()
        validation=verify(ROOT,ROOT/'reports/hardening-20261117/release-validation.json')
        if validation['status']!='LOCAL_SCOPE_VERIFIED_EXTERNAL_ACCEPTANCE_PENDING':raise RuntimeError('SOURCES_CHANGED')
        result.update(passed=True,status='PRE_SERVER_LOCAL_ACCEPTANCE_PASSED',release_directory=release.relative_to(ROOT).as_posix(),
                      source_files_verified=validation['source_files_verified'],
                      remaining=['PROVIDER_AND_REGION_ACCESS','DNS_AND_TRUSTED_TLS','LINUX_SERVICE_RUNTIME_AND_ALERT_DELIVERY',
                                 'ENCRYPTED_OFFSITE_BACKUP','AUTHENTICATED_BINANCE_DEMO_ACCEPTANCE','SUPERVISED_48_72_HOUR_PILOT'])
    except Exception as error:
        result['error_type']=type(error).__name__
        result['stage']=active_stage
    target.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))
    return 0 if result['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
