"""Owner-operated manual launch using the existing guarded browser server."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def validation_root(root):
    root = Path(root).resolve(strict=True)
    base = root.parent
    if base.name != '.validation-work' or base.resolve() != base:
        raise ValueError('Run from a disposable code worktree directly under .validation-work')
    return base


def check_workspace(path, base):
    path = Path(path).absolute()
    if path.resolve(strict=True) != path or path.parent != base:
        raise ValueError('Expected a non-redirected direct disposable workspace')
    for folder, dirs, files in os.walk(path):
        # Git metadata is not application storage.
        dirs[:] = [d for d in dirs if d != '.git']
        for name in dirs + files:
            p = Path(folder) / name
            if p.is_symlink() or p.resolve() != p or (p.is_file() and p.stat().st_nlink > 1):
                raise ValueError('Redirected or shared file: ' + str(p))
    db = path / 'data/applications.db'
    if not db.is_file():
        raise ValueError('Missing disposable database: ' + str(db))
    return path


def mount(source, base, app):
    source = Path(source).resolve(strict=True)
    if source.name != 'applications.db' or source.parent.name != 'data':
        raise ValueError('Select a structured backup: <backup>/data/applications.db')
    target = base / ('manual-' + uuid.uuid4().hex)
    target.mkdir()
    db = target / 'data/applications.db'
    db.parent.mkdir()
    with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as origin:
        with closing(sqlite3.connect(db)) as clone:
            origin.backup(clone)
            if clone.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ValueError('Database integrity check failed')
    shutil.copytree(ROOT / 'assets', target / 'assets')
    from tools.b2550h_fixture_integrity import relocate_rows
    report = relocate_rows(db, source.parent.parent, target, app)
    print('Selected application artifact report:', report)
    print('New clone:', target)
    return target


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--workspace', type=Path, default=ROOT)
    parser.add_argument('--mount', action='store_true')
    parser.add_argument('--app-id', type=int, default=27)
    parser.add_argument('--port', type=int, default=8502)
    args = parser.parse_args()
    base = validation_root(ROOT)
    if args.mount:
        from tkinter import Tk, filedialog
        window = Tk(); window.withdraw()
        try:
            source = filedialog.askopenfilename(title='Select backup data/applications.db', filetypes=[('SQLite database', '*.db')])
        finally:
            window.destroy()
        if not source:
            return 0
        target = mount(source, base, args.app_id)
        print('Launch using Disposable_Streamlit.cmd --workspace "' + str(target) + '"')
        return 0
    work = check_workspace(args.workspace, base)
    from tools.b2550h_browser_launcher import choose_port
    choose_port(str(args.port))
    for folder in ('tmp', 'data/saved_resumes', 'outputs/tailored_resumes', 'outputs/resume_previews'):
        (work / folder).mkdir(parents=True, exist_ok=True)
    os.chdir(work)
    os.environ.update(PYTHON_DOTENV_DISABLED='1', LITELLM_LOCAL_MODEL_COST_MAP='True',
                      TEMP=str(work/'tmp'), TMP=str(work/'tmp'))
    for key, name in [('TAVILY_USAGE_DB','tavily_usage.db'), ('TAXONOMY_DISCOVERY_REVIEW_DB','taxonomy_review.db'), ('TECHNOLOGY_REGISTRY_PROPOSAL_DB','technology_proposals.db')]:
        os.environ[key] = str(work/'data'/name)
    print('Code:', ROOT, '\nStorage:', work, '\nURL: http://127.0.0.1:' + str(args.port), flush=True)
    from tools.b2550h_browser_acceptance import guarded_server
    guarded_server(work, args.port)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError, sqlite3.Error) as exc:
        print('BLOCKED:', exc, file=sys.stderr)
        raise SystemExit(1)
