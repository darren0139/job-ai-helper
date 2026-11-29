"""Audit the final review packet and run each frozen evaluator in isolation."""
from argparse import ArgumentParser
from collections import Counter
from contextlib import closing
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch
from zipfile import ZipFile

V2 = '112d90995cdb1f5846979e2d7c75b3d153a9ab4e'
V3 = '2315a033d99e002e5fda23601feb2f3127c752c6'
VERSION = 'b224a-frozen-evaluator-adapter-v1.1'
LANES = {'required': 39, 'core': 15, 'preferred': 17, 'supporting': 45,
         'eligibility': 3, 'non_assessable': 15, 'ambiguous': 12}
STRICT_EXCLUSIONS = {
    5: 'Role-tier threshold inside a Preferred Requirements section',
    34: 'Range without an explicit minimum marker',
    44: 'Mixed competencies relying on heading for mandatory modality',
    45: 'Compound expected familiarity and demonstrated application',
    50: 'Explicit mandatory hardware facet in an unsplit multi-modal atom',
    52: 'Limited résumé assessability and non-explicit wording',
}
PINNED = ('tools/b224a_qualification_holdout.py', 'analysis_stability/stable_evidence_scoring.py',
          'analysis_stability/qualification_first_v1.py', 'analysis_stability/qualification_first_v2.py')


def digest(content):
    return sha256(content).hexdigest()


def csv_rows(data):
    return list(csv.DictReader(StringIO(data.decode('utf-8-sig'))))


def json_file(path, value):
    with path.open('x', encoding='utf-8') as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)


def checked_packet(reviewed, original, extraction):
    from analysis_stability.stable_evidence_scoring import canonicalise_requirements
    from tools.b224a_qualification_holdout import _intake

    contents = reviewed.read_bytes()
    with ZipFile(BytesIO(contents)) as new, ZipFile(original) as old:
        files = {name: new.read(name) for name in new.namelist()}
        sums = dict((line.split(maxsplit=1)[1].strip(), line.split()[0])
                    for line in files['SHA256SUMS.txt'].decode().splitlines())
        if (set(files) != set(sums) | {'SHA256SUMS.txt'}
                or len(files) != len(new.namelist())
                or any('/' in n or '\\' in n for n in files)
                or any(digest(files[name]) != checksum for name, checksum in sums.items())):
            raise ValueError('Reviewed ZIP file hash or inventory mismatch')
        receipt = json.loads(files['review_receipt.json'])
        if (receipt['status'] != 'all_184_judgments_user_confirmed_final_reconciliation_complete'
                or receipt['pending_reconciliation'] or receipt['evaluation_authorized'] is not True
                or receipt['classifier_predictions_run'] is not False
                or receipt['source_packet_sha256'] != digest(original.read_bytes())):
            raise ValueError('Review authorization or frozen packet identity mismatch')
        for name, field in (('manifest.json', 'source_manifest_sha256'),
                            ('frozen_jd_sources.json', 'frozen_sources_sha256'),
                            ('README.md', None)):
            if old.read(name) != files[name] or (field and digest(files[name]) != receipt[field]):
                raise ValueError(f'Original frozen {name} mismatch')
        for name, field in (('requirement_review.csv', 'requirement_csv_sha256'), ('jd_review.csv', 'jd_csv_sha256')):
            if (digest(old.read(name)) != receipt['original_'+field]
                    or digest(files[name]) != receipt['reviewed_'+field]):
                raise ValueError('Review CSV identity mismatch')
        requirements = csv_rows(files['requirement_review.csv'])
        jobs_review = csv_rows(files['jd_review.csv'])
        for name, rows, mutable in (
            ('requirement_review.csv', requirements, {'expected_lane', 'reviewer', 'notes'}),
            ('jd_review.csv', jobs_review, {'candidate_qualifications_in_full_jd', 'reviewer', 'notes'}),
        ):
            before = csv_rows(old.read(name))
            if len(before) != len(rows) or [{k: v for k, v in r.items() if k not in mutable} for r in before] != [
                    {k: v for k, v in r.items() if k not in mutable} for r in rows]:
                raise ValueError('Frozen review row content or order changed')
        if any(r['reviewer'] != receipt['reviewer_identifier'] for r in requirements + jobs_review):
            raise ValueError('Reviewer metadata mismatch')

    manifest = json.loads(files['manifest.json'])
    source = json.loads(files['frozen_jd_sources.json'])['jobs']
    if [[int(r['jd_id']), r['requirement_id']] for r in requirements] != manifest['selected']:
        raise ValueError('Manifest requirement IDs or order differ')
    if [int(r['jd_id']) for r in jobs_review] != [j['jd_id'] for j in source]:
        raise ValueError('Full JD order or identity differs')
    observed = [[i, int(r['jd_id']), r['requirement_id'], r['expected_lane']]
                for i, r in enumerate(requirements, 1)]
    expected = [[r[k] for k in ('csv_row', 'jd_id', 'requirement_id', 'expected_lane')]
                for r in receipt['requirement_decisions'] if r['status'] == 'user_confirmed_in_chat']
    jd_labels = {int(r['jd_id']): r['candidate_qualifications_in_full_jd'] for r in jobs_review}
    if (observed != expected or len(requirements) != receipt['requirement_count'] or len(requirements) != 146
            or Counter(r['expected_lane'] for r in requirements) != LANES or receipt['lane_counts'] != LANES
            or len(jd_labels) != 38 or len(jobs_review) != receipt['full_jd_count']
            or Counter(jd_labels.values()) != {'yes': 37, 'no': 1} or jd_labels.get(2012) != 'no'
            or jd_labels != {r['jd_id']: r['candidate_qualifications_in_full_jd'] for r in receipt['full_jd_decisions']}):
        raise ValueError('Final review receipt counts or identities differ')
    for row in receipt['final_reconciliation']:
        if (observed[row['csv_row']-1] != [row['csv_row'], row['jd_id'], row['requirement_id'], row['final_lane']]
                or row['confirmation'] != 'explicit_user_confirmation_in_chat'):
            raise ValueError('Reconciled review row differs')
    frozen_intake = {}
    for item in source:
        raw = item['raw_jd']
        if digest(raw.encode()) != item['raw_jd_sha256']:
            raise ValueError('Individual JD digest differs')
        native = canonicalise_requirements(jd_profile={}, raw_jd_text=raw)['requirements']
        for row in _intake(item['jd_id'], native, raw):
            frozen_intake[(row['jd_id'], row['requirement_id'])] = row
    for row in requirements:
        identity = int(row['jd_id']), row['requirement_id']
        match = frozen_intake.get(identity)
        if not match or any(row[k] != str(match[k] or '') for k in ('heading', 'wording', 'source_parent', 'pool_stratum')):
            raise ValueError(f'Pinned native atom or raw parent differs for {identity}')

    strict = [r for r in observed if r[-1] == 'required' and r[0] not in STRICT_EXCLUSIONS]
    # Independently require a threshold or mandatory phrase in the atom itself.
    cue = re.compile(r'\b(?:at least|minimum|more than|required|must|shall have|\d+\+? years?)\b', re.I)
    if len(strict) < 30 or any(not cue.search(requirements[r[0]-1]['wording']) for r in strict):
        raise ValueError('Fewer than 30 explicit assessable mandatory rows confirmed')
    extraction.mkdir()
    for name, data in files.items():
        (extraction / name).write_bytes(data)
    return ({'reviewed_packet_sha256': digest(contents), 'original_packet_sha256': receipt['source_packet_sha256'],
             'file_sha256': sums, 'expected_lanes': LANES, 'full_jd_counts': dict(Counter(jd_labels.values())),
             'reviewer': receipt['reviewer_identifier'], 'method': receipt['review_method'],
             'mandatory_audit': {'strict_count': len(strict), 'row_ids': strict, 'conservative_exclusions': STRICT_EXCLUSIONS}},
            source, jd_labels)


def development_overlap(source, downloads, root):
    from tools.b221_qualification_replay import readonly_db

    previous = json.loads((downloads/'experimental_native_419_candidate.json').read_text(encoding='utf-8'))['jobs']
    latest = json.loads(
        (root/'tests/fixtures/b221e_new_employer_holdout.json').read_text(encoding='utf-8'))['jobs']
    active = json.loads((root/'benchmark_results/b221_v3_development_20261129.json').read_text(encoding='utf-8'))['cases']
    hashes = {j['raw_jd_sha256'] for j in previous} | {j['jd_hash'] for j in latest} | {j['jd_sha256'] for j in active}
    if hashes & {j['raw_jd_sha256'] for j in source}:
        raise ValueError('Exact development and holdout raw JD overlap detected')
    known = {}
    with closing(readonly_db(root/'data/applications.db')) as db:
        for item in previous + latest:
            key = item['job_id']
            row = db.execute('SELECT description FROM discovered_jobs WHERE id=?', (key,)).fetchone()
            expected = item.get('raw_jd_sha256') or item['jd_hash']
            if row and digest(row[0].encode()) == expected:
                known[key, expected] = row[0]
        for item in active:
            if item['application_id'] == 12:
                continue
            key = item['application_id']
            row = db.execute('SELECT report_json FROM applications WHERE id=?', (key,)).fetchone()
            raw = json.loads(row[0])['raw_jd_text']
            if digest(raw.encode()) == item['jd_sha256']:
                known[f'app-{key}', item['jd_sha256']] = raw
    with closing(readonly_db(downloads/'applications.db')) as db:
        raw = json.loads(db.execute('SELECT report_json FROM applications WHERE id=12').fetchone()[0])['raw_jd_text']
        expected = next(row['jd_sha256'] for row in active if row['application_id'] == 12)
        if digest(raw.encode()) == expected:
            known['app-12', expected] = raw

    def grams(raw):
        tokens = re.findall(r'[\w+#]+', raw.casefold())
        return set(zip(*(tokens[i:] for i in range(5))))
    dev = {key: grams(raw) for key, raw in known.items()}
    comparisons = []
    for job in source:
        exact = grams(job['raw_jd'])
        for (key, _), sample in dev.items():
            if not exact or not sample:
                continue
            shared = len(exact & sample)
            sim = shared / len(exact | sample)
            containment = shared / min(len(exact), len(sample))
            if sim >= .65 or containment >= .80:
                comparisons.append({'jd': job['jd_id'], 'development_id': key, 'jaccard': sim,
                                    'containment': containment})
    return {'known_development_hashes': len(hashes), 'exact_overlap': 0, 'recovered_texts': len(dev),
            'text_comparison_thresholds': {'jaccard': .65, 'containment': .80}, 'near_duplicates': comparisons,
            'employer_overlap_prior_v1': sorted({j['company'].casefold() for j in source}
                                               & {j['company'].casefold() for j in latest})}


def archive_code(commit, path):
    binary = subprocess.check_output(['git', 'archive', '--format=zip', commit])
    path.mkdir()
    with ZipFile(BytesIO(binary)) as archive:
        for member in archive.namelist():
            (path/member).resolve().relative_to(path.resolve())
        archive.extractall(path)


def guarded_child(cwd, command, log):
    guard = ("import runpy,socket,sys;"
             "deny=lambda *a,**k: (_ for _ in ()).throw(RuntimeError('Network disabled for frozen evaluation'));"
             "socket.socket.connect=deny;socket.socket.connect_ex=deny;socket.create_connection=deny;"
             "kind,target,*args=sys.argv[1:];sys.argv=[target,*args];"
             "runpy.run_module(target,run_name='__main__') if kind=='module' "
             "else runpy.run_path(target,run_name='__main__')")
    env = {**os.environ, 'LITELLM_LOCAL_MODEL_COST_MAP': 'True', 'PYTHONUTF8': '1'}
    for key in ('PYTHONPATH', 'JOB_AI_HELPER_OWNED_RECOGNITION_POLICY', 'JOB_AI_HELPER_V312A17_NATIVE_FULLSTACK_POLICY'):
        env.pop(key, None)
    launch = [sys.executable, '-B', '-c', guard, *command]
    result = subprocess.run(launch, cwd=cwd, env=env, capture_output=True, text=True, encoding='utf-8', timeout=120)
    json_file(log, {'argv': launch, 'cwd': str(cwd), 'exit_code': result.returncode,
                    'stdout': result.stdout, 'stderr': result.stderr})
    if result.returncode:
        raise RuntimeError(f'Frozen evaluator refused or failed. See {log}')


def run_adapter(mode, packet, output, trace):
    from analysis_stability.qualification_first_v1 import _geometry
    from analysis_stability.stable_evidence_scoring import SCORING_VERSION
    from tools import b224a_qualification_holdout as evaluator

    previous = evaluator.build_scope
    policy = evaluator.POLICY
    if mode == 'v3':
        from analysis_stability import qualification_first_v3 as v3
        policy = v3.POLICY
    scopes = {}

    def bind(rows, raw, *, policy):
        scope = v3.build_scope(rows, raw) if mode == 'v3' else previous(rows, raw, policy=policy)
        if scope['original_geometry_sha256'] != _geometry(rows):
            raise ValueError('Qualification projection changed the pinned native geometry')
        scopes[scope['jd_sha256']] = scope
        return scope

    with patch.object(evaluator, 'build_scope', bind), patch.object(evaluator, 'POLICY', policy):
        data = evaluator.evaluate(packet)
    json_file(output, data)
    json_file(trace, {'scorer': SCORING_VERSION, 'policy': policy, 'scopes': scopes})


def main():
    parser = ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation', required=True)
    p = sub.add_parser('compare')
    p.add_argument('--reviewed', type=Path, required=True)
    p.add_argument('--downloads', type=Path, default=Path.home()/'Downloads')
    p.add_argument('--output', type=Path, required=True)
    a = sub.add_parser('adapter')
    a.add_argument('mode', choices=('v2', 'v3'))
    a.add_argument('--packet', type=Path, required=True)
    a.add_argument('--output', type=Path, required=True)
    a.add_argument('--trace', type=Path, required=True)
    c = sub.add_parser('audit')
    c.add_argument('--reviewed', type=Path, required=True)
    c.add_argument('--original', type=Path, required=True)
    c.add_argument('--packet', type=Path, required=True)
    c.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.operation == 'audit':
        report, _, _ = checked_packet(args.reviewed, args.original, args.packet)
        json_file(args.output, report)
        return
    if args.operation == 'adapter':
        run_adapter(args.mode, args.packet, args.output, args.trace)
        return
    from shutil import copytree, copyfile

    output = args.output.resolve()
    root = Path.cwd()
    adapter = Path(__file__).resolve()
    output.mkdir(parents=True)
    original = args.downloads/'Job-AI-Helper-B221-V2-Qualification/B2.24a-human-review-packet.zip'
    packet = output/'reviewed-input'
    pinned = {mode: output/('pinned-'+mode) for mode in ('v2', 'v3')}
    for mode, commit in (('v2', V2), ('v3', V3)):
        archive_code(commit, pinned[mode])
    audit = output/'packet-audit.json'
    guarded_child(pinned['v2'], ['path', str(adapter), 'audit', '--reviewed', str(args.reviewed.resolve()),
                                '--original', str(original.resolve()), '--packet', str(packet),
                                '--output', str(audit)], output/'packet-audit-log.json')
    integrity = json.loads(audit.read_bytes())
    source = json.loads((packet/'frozen_jd_sources.json').read_bytes())['jobs']
    integrity['development_overlap'] = development_overlap(source, args.downloads, root)
    files = {}
    for path in PINNED:
        value = digest((pinned['v2']/path).read_bytes())
        if digest((pinned['v3']/path).read_bytes()) != value:
            raise ValueError('Frozen evaluator or scorer source changed')
        files[path] = value
    files['analysis_stability/qualification_first_v3.py'] = digest(
        (pinned['v3']/'analysis_stability/qualification_first_v3.py').read_bytes())
    integrity.update(version=VERSION, commits={'v2': V2, 'v3': V3}, pinned_file_sha256=files,
                     adapter_sha256=digest(adapter.read_bytes()), interpreter=sys.version)
    json_file(output/'integrity.json', integrity)
    cli_packet = output/'v2-cli-copy'
    copytree(packet, cli_packet)
    guarded_child(pinned['v2'], ['module', 'tools.b224a_qualification_holdout', 'evaluate',
                                '--directory', str(cli_packet)], output/'v2-cli-log.json')
    copyfile(cli_packet/'evaluation.json', output/'v2-initial.json')
    for mode in ('v2', 'v3'):
        result = output/('v2-adapter-equivalence.json' if mode == 'v2' else 'v3-initial.json')
        guarded_child(pinned[mode], ['path', str(adapter), 'adapter', mode, '--packet', str(packet),
                                    '--output', str(result), '--trace', str(output/(mode+'-scopes.json'))],
                      output/(mode+'-adapter-log.json'))
        if mode == 'v2' and (output/'v2-initial.json').read_bytes() != result.read_bytes():
            raise ValueError('Adapter could not reproduce pinned V2 output byte-for-byte')
    print('Initial frozen V2 and V3 results saved. V2 adapter output is byte-identical.')


if __name__ == '__main__':
    main()
