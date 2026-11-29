"""Stage a read-only plan and separate campaign owners from the pinned V2 source."""
from argparse import ArgumentParser
from contextlib import chdir, closing
from io import BytesIO
import json
from pathlib import Path
from shutil import copyfile
import sqlite3
from subprocess import check_output
from zipfile import ZipFile

from tools.b221_canary_recovery import digest, readonly_db
from tools.b221_v2_canary import _digest, prepare_plan

PINNED_V2 = '112d90995cdb1f5846979e2d7c75b3d153a9ab4e'


def materialize(pinned_code, root, database, cases):
    root.mkdir(parents=True)
    with ZipFile(BytesIO(pinned_code)) as archive:
        for member in archive.infolist():
            (root / member.filename).resolve().relative_to(root)
        archive.extractall(root)
    target = root / 'data/applications.db'
    if target.exists():
        raise ValueError('Pinned code archive unexpectedly contains an application database')
    target.parent.mkdir(exist_ok=True)
    with closing(readonly_db(database)) as source, closing(sqlite3.connect(target)) as copy:
        source.backup(copy)
    for case in cases:
        docx = Path(case['fitted_docx_path'])
        saved = Path(case['historical_fit_path'])
        output = root / saved
        output.resolve().relative_to(root / 'outputs/tailored_resumes')
        output.parent.mkdir(parents=True, exist_ok=True)
        if digest(docx) != case['fitted_docx_sha256']:
            raise ValueError('Campaign document differs from exact archive')
        copyfile(docx, output)

    with chdir(root), closing(readonly_db(target)) as db:
        plan = prepare_plan(db)
    verified = {row['verification_id']: row for row in plan['verified_replays']}
    owner = []
    for case in cases:
        current_id = case['current_verification_id']
        row = verified.get(current_id)
        if not row or row['base_docx_sha256'] != case['base_docx_sha256'] or row['jd_sha256'] != case['jd_sha256']:
            raise ValueError('Staged root does not reproduce the exact current case')
        owner.append({k: row[k] for k in ('application_id', 'generation_id', 'verification_id', 'jd_sha256',
                                          'base_docx_sha256', 'fitted_docx_sha256')} |
                     {'scope_sha256': row['projection']['scope']['scope_sha256']})
    return owner


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--readiness', type=Path, required=True)
    parser.add_argument('--isolation', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    isolation = args.isolation.resolve()
    if isolation.exists() or args.output.exists():
        parser.error('Choose new campaign paths')
    source = json.loads(args.readiness.read_text(encoding='utf-8'))
    saved = {r['application_id']: r for r in source['cases']}
    roster = {r['application_id']: r for r in source['planned_six_case_slate']}
    current = {}
    for app in (158, 156, 12):
        record = saved[app]
        authority = roster[app].get('current_authority') or {}
        current[app] = {**record, 'current_verification_id': authority.get('current_verification_id')
                       or record['historical_verification_id']}
    pinned = check_output(['git', 'archive', '--format=zip', PINNED_V2])
    arms = {}
    authorities = {}
    for arm in ('legacy', 'v2'):
        owners = {}
        for label, apps, database in (
            ('main', (158, 156), roster[156]['current_authority']['isolated_database']),
            ('archived-app12', (12,), roster[12]['current_authority']['isolated_database']),
        ):
            root = isolation / arm / label
            verified = materialize(pinned, root, Path(database), [current[a] for a in apps])
            owners[label] = {'root': str(root), 'cases': list(apps)}
            if arm == 'legacy':
                authorities[label] = verified
            elif authorities[label] != verified:
                raise ValueError('Arms differ in exact JD, document, generation or qualification scope')
        arms[arm] = owners

    identity = {'code_commit': PINNED_V2, 'native_scorer': source['native_scorer'],
                'opt_in_policy': source['policy'], 'holdout_packet_sha256': source['holdout_packet_sha256'],
                'current_owner_cases': authorities,
                'planned_jds': sorted(row['jd_sha256'] for row in source['planned_six_case_slate'])}
    result = {'format': 'b221-v2-campaign-preparation-v1', 'campaign_identity': identity,
              'campaign_sha256': _digest(identity), 'isolation': arms, 'launch_authorized': False,
              'status': 'prepared_with_three_current_cases',
              'pending': ['three_successful_controls', 'independent_human_release_gate',
                          'unify_allowlist_by_owner_for_live_runner', 'separate_paid_authorizations']}
    with args.output.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2, ensure_ascii=False)
    print(result['campaign_sha256'], result['status'])


if __name__ == '__main__':
    main()
