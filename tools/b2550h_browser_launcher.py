"""Owner-operated launcher for the existing disposable browser harness."""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid
import socket
import zipfile
import os

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from tools.b2550h_fixture_finder import choose_fixture
HARNESS = REPO / 'tools/b2550h_browser_acceptance.py'

def disposable(value, root=REPO):
    base = root / '.validation-work'
    if base.resolve() != base:
        raise ValueError('Redirected validation root refused')
    p = (root / value).resolve(strict=True)
    if p == base or not p.is_relative_to(base):
        raise ValueError('Expected path inside .validation-work')
    return p

def classify(code, report):
    status = report.get('status')
    if code == 0 and status in ('PASS', 'PASS_PUBLISHED', 'PASS_REVIEW_REQUIRED'):
        return 'PASS'
    if code == 2 and status == 'PARTIAL':
        return 'PARTIAL'
    if code == 3 and status == 'BLOCKED': return 'BLOCKED'
    return 'FAIL'

def discover_browser(value=''):
    if value:
        path=Path(value).resolve(strict=True)
    else:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            path=Path(pw.chromium.executable_path).resolve()
    if not path.is_file(): raise ValueError('Chromium unavailable; install Playwright Chromium or enter its path')
    return path

def choose_port(value=''):
    port=int(value) if value else 0
    if value and not 1024<=port<=65535: raise ValueError('Invalid port')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',port))
        return sock.getsockname()[1]

def package_evidence(output):
    allowed={'launcher.json','launcher.log','fixture_scan.json','browser.json','isolation.json','compatibility.json','streamlit.log','visible-ui.txt','trace.zip','failure.png','native-phase8.png','stale-fit.png','recovered-fit.png','recovered-reload.png','compatibility.png','redundancy.png','incompatible.png'}
    target=output/'evidence.zip'
    with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_DEFLATED) as archive:
        for folder in (output,output/'browser'):
            if folder.is_symlink() or folder.resolve()!=folder: continue
            if not folder.is_dir(): continue
            for file in sorted(folder.iterdir()):
                if file.name in allowed and file.is_file() and not file.is_symlink() and file.resolve()==file:
                    archive.write(file,file.relative_to(output).as_posix())
    return target

def run_child(args, output, verify=False):
    start = time.monotonic()
    log = output / 'launcher.log'
    with log.open('w', encoding='utf8') as stream:
        with subprocess.Popen([sys.executable, '-B', str(HARNESS), *map(str,args)], cwd=REPO,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              encoding='utf8', errors='replace') as child:
            for line in child.stdout:
                print(line, end='', flush=True)
                stream.write(line); stream.flush()
            code = child.wait()
    try:
        if verify:
            raw = log.read_text(encoding='utf8')
            report = json.loads(raw[raw.index('{'):])
        else:
            report = json.loads((output/'browser/browser.json').read_text(encoding='utf8'))
    except (OSError, ValueError):
        report = {'status':'FAIL','error':'Missing or invalid child report'}
    status = classify(code, report)
    result = {'status':status,'child_exit_code':code,'elapsed_seconds':round(time.monotonic()-start,2),'report':report}
    (output/'launcher.json').write_text(json.dumps(result,indent=2),encoding='utf8')
    try: print('Evidence ZIP:',package_evidence(output))
    except (OSError,ValueError) as exc: print('Evidence packaging failed:',exc)
    if report.get('error'): print(report['error'])
    print(f'{status} | child exit {code} | {result["elapsed_seconds"]}s | {output}')
    return {'PASS':0,'PARTIAL':2,'FAIL':1,'BLOCKED':3}[status]

def output_dir():
    base = REPO / '.validation-work'
    if base.resolve() != base:
        raise ValueError('Redirected validation root refused')
    p = base / ('h4-launcher-'+uuid.uuid4().hex)
    p.mkdir(parents=True,exist_ok=False)
    return p

def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('--environment',action='store_true')
    args=parser.parse_args()
    print('Job AI Helper | Browser Regression Launcher')
    print('Python:',sys.executable)
    if args.environment:
        for name in ('streamlit','playwright'):
            print(name, 'available' if importlib.util.find_spec(name) else 'missing')
        print('Harness:', HARNESS.is_file())
        return 0 if HARNESS.is_file() and all(importlib.util.find_spec(n) for n in ('streamlit','playwright')) else 1
    while True:
        print('\n1 Verify existing result (read-only)\n2 Original stale scenario\n3 Recover only (no fitting)\n4 Environment check\n5 Native Generate & Fit (fresh stale clone)\n6 Native Generate & Fit (recovered clone)\n0 Exit')
        choice=input('Select: ').strip()
        if choice=='0': return 0
        if choice=='4':
            for name in ('streamlit','playwright'): print(name, bool(importlib.util.find_spec(name)))
            continue
        if choice not in ('1','2','3','5','6'): continue
        try:
            app=int(input('Application ID [163]: ') or '163')
            if app<1: raise ValueError('Invalid application ID')
            if choice=='1':
                work=disposable(input('Existing disposable workspace: ').strip().strip('"'))
                disposable(str(work/'data/applications.db'))
                gid=input('Exact generation ID: ').strip(); rid=input('Exact receipt ID: ').strip()
                if not gid or not rid: raise ValueError('Both IDs required')
                out=output_dir()
                run_child(['--verify-existing',work,'--app-id',app,'--generation-id',gid,'--receipt-id',rid],out,True)
            else:
                value=input('Recovered disposable database (path required): ' if choice=='6' else 'Disposable source database [Enter to scan]: ').strip().strip('"')
                if choice=='6' and not value: raise ValueError('Recovered database path required')
                if not value:
                    value=choose_fixture(REPO, app, output_dir())
                    if value is None: continue
                db=disposable(value)
                if not db.is_file() or db.name!='applications.db': raise ValueError('Expected applications.db')
                browser=discover_browser(input('Chromium executable [Enter to discover]: ').strip().strip('"'))
                port=choose_port(input('Local port [Enter for automatic]: ').strip())
                print('Chromium:',browser,'Port:',port)
                if input('Create a fresh disposable clone and run? [y/N]: ').lower()!='y': continue
                out=output_dir()
                run_child(['--database',db,'--output',out/'browser','--browser',browser,'--app-id',app,'--port',port,'--scenario','recovered-native' if choice=='6' else 'original-stale' if choice=='2' else 'recovery' if choice=='5' else 'recover-only']+(['--fit'] if choice=='5' else []),out)
        except (ValueError,OSError) as exc: print('BLOCKED:',exc)

if __name__=='__main__': raise SystemExit(main())
