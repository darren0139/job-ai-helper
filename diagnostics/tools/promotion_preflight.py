"""Read-only interim/full promotion preflight for the B3.5 worktree."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from diagnostics.registry.validate_registry import load_registry, validate_registry
from diagnostics.guards.architecture_guards import run_guards, MANDATORY_B35_CONTRACTS
from diagnostics.runners.run_targeted_regression import build_parser, build_report

LESSONS = ROOT / 'diagnostics/docs/ENGINEERING_FAILURES_AND_LESSONS.md'
PROGRESS = ROOT / 'diagnostics/PROGRESS.md'


def git(root, *args):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS='0')
    return subprocess.check_output(['git', *args], cwd=root, env=env).decode('utf-8').strip('\n')


def paths(root, *args):
    return set(filter(None, git(root, *args).split('\0')))


def private_artifact(path):
    p = Path(path.lower())
    return (any(part in {'outputs', 'tmp', 'data', '.validation-work', '__pycache__', '.venv', 'logs', 'cache', 'caches', 'temp', '.pytest_cache'} for part in p.parts)
            or p.suffix in {'.db', '.sqlite', '.sqlite3', '.db-wal', '.db-shm', '.sqlite-wal', '.sqlite-shm', '.sqlite3-wal', '.sqlite3-shm', '.docx', '.pdf', '.zip', '.log', '.pyc', '.cache'}
            or p.name.startswith('.env') or '.bak.' in p.name
            or p.name.endswith(('.db-journal', '.sqlite-journal', '.sqlite3-journal'))
            or (len(p.parts) == 1 and (p.name.startswith('app27_') or p.name.startswith('b35') or 'replay' in p.stem) and p.suffix in {'.json', '.txt'}))


def inventory(root, base=None):
    head = git(root, 'rev-parse', 'HEAD')
    baseline = git(root, 'rev-parse', '--verify', base + '^{commit}') if base else None
    if baseline:
        git(root, 'merge-base', '--is-ancestor', baseline, head)
    committed = paths(root, 'diff', '--no-renames', '--name-only', '-z', baseline, head) if baseline else set()
    staged = paths(root, 'diff', '--cached', '--name-only', '-z')
    tracked = paths(root, 'diff', 'HEAD', '--name-only', '-z')
    untracked = paths(root, 'ls-files', '--others', '--exclude-standard', '-z')
    # Include unfamiliar non-artifact files for explicit mapping/review.
    source = sorted(p for p in committed | tracked | staged | untracked if not private_artifact(p))
    digest = hashlib.sha256()
    hashes = {}
    for name in source:
        file = root / name
        hashes[name] = hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else None
        digest.update(json.dumps([name, hashes[name]]).encode())
    return {'base': baseline, 'committed_changes': sorted(committed),
            'committed_artifacts': sorted(p for p in committed if private_artifact(p)),
            'tracked_changes': sorted(tracked), 'untracked': sorted(untracked), 'source': source,
            'excluded_artifacts': sorted((committed | tracked | staged | untracked) - set(source)), 'staged': sorted(staged),
            'staged_artifacts': sorted(p for p in staged if private_artifact(p)),
            'source_digest': digest.hexdigest(), 'source_hashes': hashes,
            'staged_worktree_conflicts': sorted(staged & paths(root, 'diff', '--name-only', '-z')),
            'head': head}


def read_json(path):
    return json.loads(Path(path).read_bytes())


def plan_for_paths(root, registry, source_paths):
    arguments = ['--root', str(root), '--registry', str(registry), '--dry-run']
    for name in source_paths:
        arguments.extend(('--changed-file', name))
    _, plan = build_report(build_parser().parse_args(arguments))
    return plan


def executable_tests(plan):
    return {test['path'] for test in plan['tests'] if test.get('executable')}


def promotion_identity(inv):
    if not inv.get('base') or inv['tracked_changes'] or inv['staged']:
        raise ValueError('Bound promotion requires a committed, clean candidate and explicit base.')
    if inv['committed_artifacts'] or inv['staged_artifacts'] or inv['source'] != inv['committed_changes']:
        raise ValueError('Bound promotion requires an exact committed source range without private artifacts.')
    return {key: inv[key] for key in ('base', 'head', 'source', 'source_digest', 'source_hashes')}


def bound_execution(root, base, destination, timeout=300.0):
    before = inventory(root, base)
    identity = promotion_identity(before)
    target = git(root, 'rev-parse', '--verify', destination + '^{commit}')
    if git(root, 'rev-parse', target + '^{tree}') != git(root, 'rev-parse', identity['base'] + '^{tree}'):
        raise ValueError('Promotion destination differs from baseline tree.')
    registry = root / 'diagnostics/registry/regression_registry.json'
    args = ['--root', str(root), '--registry', str(registry), '--timeout', str(timeout)]
    for name in identity['source']:
        args.extend(('--changed-file', name))
    code, report = build_report(build_parser().parse_args(args))
    after = inventory(root, base)
    if promotion_identity(after) != identity or git(root, 'rev-parse', '--verify', destination + '^{commit}') != target:
        raise ValueError('Promotion source or destination changed during execution.')
    report['promotion_binding'] = {'schema': 'b35-promotion-binding-v1', 'before': identity,
                                   'after': promotion_identity(after), 'destination': target}
    return code, report, {'inventory': before}


def validation_issues(plan, reports, snapshots, current, root, registry):
    """Reuse passing modules only when subsequent changes do not select them."""
    if not reports or len(reports) != len(snapshots):
        return ['Matching executed targeted reports and pre-run inventory snapshots required.']
    passed = set()
    issues = []
    for report, snapshot in zip(reports, snapshots):
        prior = snapshot.get('inventory', {})
        if prior.get('base') != current.get('base') or prior.get('head') != current['head'] or report.get('repository_root') != str(root):
            issues.append('Targeted evidence belongs to a different repository or HEAD.')
            continue
        if current.get('base'):
            try:
                identity = promotion_identity(current)
                binding = report.get('promotion_binding', {})
                if (binding.get('schema') != 'b35-promotion-binding-v1'
                        or binding.get('before') != identity or binding.get('after') != identity
                        or promotion_identity(prior) != identity
                        or report.get('exit_code') not in (0, 4)):
                    raise ValueError('Missing, stale or unsuccessful bound promotion evidence.')
                target = binding.get('destination', '')
                if not target or git(root, 'rev-parse', target + '^{tree}') != git(root, 'rev-parse', identity['base'] + '^{tree}'):
                    raise ValueError('Bound destination tree mismatch.')
            except (KeyError, ValueError, subprocess.CalledProcessError) as exc:
                issues.append(str(exc))
                continue
        if report.get('dry_run') or not report.get('execution', {}).get('executed'):
            issues.append('Targeted execution did not run.')
            continue
        invalidated = set()
        if prior.get('source_digest') != current['source_digest']:
            old_hashes = prior.get('source_hashes')
            if not isinstance(old_hashes, dict):
                issues.append('Changed source inventory lacks individual pre-run hashes.')
                continue
            hashes = current['source_hashes']
            changes = sorted(name for name in old_hashes.keys() | hashes.keys()
                             if old_hashes.get(name) != hashes.get(name))
            changed_plan = plan_for_paths(root, registry, changes)
            if changed_plan['exit_code'] not in (0, 4, 5):
                issues.append('Cannot map changes since earlier targeted execution.')
                continue
            invalidated = executable_tests(changed_plan)
        passed.update(test['path'] for test in report.get('tests', [])
                      if test.get('status') == 'passed' and test.get('returncode') == 0
                      and test['path'] not in invalidated)
    return issues + [f'Missing passing targeted test: {path}' for path in sorted(executable_tests(plan) - passed)]


def native_observation_issues(root, observation, search_version):
    """Check the saved representative run and exact selected local artifacts."""
    if not observation:
        return ['Saved representative native observation required for interim promotion.']
    current = next((run for run in observation.get('runs', [])
                    if run.get('search_version') == search_version), None)
    if not current or not current.get('generation_id') or not current.get('verification_id'):
        return ['Native observation lacks current search policy or generation/verification identity.']
    campaign = current.get('campaign', {})
    if not campaign.get('constructed_candidate_count') or not campaign.get('challenger_native_verifications'):
        return ['Native observation did not reach construction and challenger verification.']
    issues = []
    for kind, directory in (('docx', 'tailored_resumes'), ('pdf', 'resume_previews')):
        artifact = current.get('artifacts', {}).get(kind, {})
        name = artifact.get('filename', '')
        path = root / 'outputs' / directory / name
        if Path(name).name != name or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != artifact.get('sha256'):
            issues.append(f'Native observation has missing or mismatched selected {kind.upper()}.')
    return issues


def native_acceptance_gaps(root, receipt, inventory):
    """Check an owner-reviewed acceptance receipt and its exact local artifacts."""
    if not receipt or receipt.get('source_digest') != inventory['source_digest']:
        return ['Current-source exact native acceptance receipt missing.']
    required = ('eligibility', 'deadline', 'candidate_ordering', 'repeated_screening',
                'physical_reinvestment', 'whole_resume_quality', 'automatic_phase8', 'python313_ci')
    gaps = [f'Native/release acceptance pending: {name}' for name in required
            if receipt.get('acceptance', {}).get(name) != 'PASS']
    if receipt.get('owner_reviewed') is not True:
        gaps.append('Owner review of exact native acceptance required.')
    for name in ('before_docx', 'before_pdf', 'after_docx', 'after_pdf', 'phase8_receipt', 'geometry_receipt'):
        artifact = receipt.get('artifacts', {}).get(name, {})
        path = root / str(artifact.get('path', ''))
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != artifact.get('sha256'):
            gaps.append(f'Missing or mismatched acceptance artifact: {name}')
    return gaps


def preflight(root, reports=(), snapshots=(), native=None, observation=None, base=None):
    inv = inventory(root, base)
    registry = root / 'diagnostics/registry/regression_registry.json'
    data, error = load_registry(registry)
    errors = [error] if error else validate_registry(data, root)
    guards = run_guards(root, registry, strict=True)
    plan = plan_for_paths(root, registry, inv['source'])
    blockers = []
    gaps = []
    if errors: blockers.append('Registry validation failed.')
    if guards['exit_code']: blockers.append('Strict architecture guards failed.')
    from database.phase9f_tailoring_execution_manager import _canonical_fit_settings
    from tailoring import b228h_candidate_search, b228_live_joint
    identity = _canonical_fit_settings({'joint_optimization_effort': 'extended', 'joint_screening_mode': 'complete'})
    if identity.get('joint_optimization_policy') != b228_live_joint.VERSION + '+' + b228h_candidate_search.VERSION:
        blockers.append('Complete search fit compatibility identity is inconsistent.')
    if inv['committed_artifacts']:
        blockers.append('Private artifacts in committed promotion range.')
    if inv['staged_artifacts']:
        blockers.append('Private artifacts staged.')
    if inv['staged_worktree_conflicts']:
        blockers.append('Staged source differs from inspected working tree.')
    if plan['exit_code'] not in (0, 4): blockers.append('Targeted coverage plan incomplete.')
    blockers.extend(validation_issues(plan, reports, snapshots, inv, root, registry))
    blockers.extend(native_observation_issues(root, observation, b228h_candidate_search.VERSION))
    lesson = (root / LESSONS.relative_to(ROOT)).read_text(encoding='utf-8')
    progress = (root / PROGRESS.relative_to(ROOT)).read_text(encoding='utf-8')
    entries = {e['protection_id']: e for e in (data or {}).get('entries', [])}
    for pid in MANDATORY_B35_CONTRACTS:
        if pid not in lesson or pid not in progress:
            blockers.append(f'Missing lesson/progress mapping for {pid}.')
        if entries.get(pid, {}).get('verification_status') != 'verified':
            gaps.append(f'{pid}: full acceptance pending.')
    milestone = next((line for line in progress.splitlines() if line.startswith('## B3.5g-2a')), '')
    if not any(status in milestone for status in ('PARTIAL', 'PASS')):
        blockers.append('B3.5g-2a milestone status missing.')
    if 'OOP' not in progress or 'reinvestment' not in progress:
        blockers.append('Required unresolved quality work missing from progress.')
    # Native acceptance is an exact-document authority; this preflight cannot infer it from documentation.
    gaps.extend(native_acceptance_gaps(root, native, inv))
    if 'PASS' in milestone and gaps:
        blockers.append('Progress claims completion while full acceptance gaps remain.')
    elif 'PARTIAL' in milestone and not gaps:
        gaps.append('Progress still records partial milestone acceptance.')
    status = 'blocked' if blockers else 'interim_stable' if gaps else 'full_milestone'
    return {'status': status, 'inventory': inv, 'registry_errors': errors, 'guards': guards,
            'targeted_plan': plan, 'search_policy_identity': identity.get('joint_optimization_policy'), 'blockers': blockers, 'full_acceptance_gaps': gaps}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--validation-report', type=Path, action='append', default=[])
    parser.add_argument('--inventory-snapshot', type=Path, action='append', default=[])
    parser.add_argument('--native-observation', type=Path, help='Saved native execution and selected artifact readback.')
    parser.add_argument('--native-acceptance', type=Path, help='Owner-reviewed exact native acceptance receipt (optional).')
    parser.add_argument('--base', help='Ancestor commit or ref defining the promotion range.')
    parser.add_argument('--execute-bound', action='store_true', help='Execute exact committed-range targeted tests.')
    parser.add_argument('--destination', help='Promotion destination ref for bound execution.')
    parser.add_argument('--evidence-dir', type=Path, help='New directory for bound report and snapshot.')
    parser.add_argument('--timeout', type=float, default=300.0)
    parser.add_argument('--inventory-only', action='store_true', help='Capture inventory without evaluating acceptance.')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--strict', action='store_true', help='Fail if promotion is blocked.')
    parser.add_argument('--require-full', action='store_true', help='Require full milestone acceptance.')
    args = parser.parse_args()
    try:
        if args.execute_bound:
            if not args.base or not args.destination or not args.evidence_dir or args.inventory_only:
                raise ValueError('Bound execution requires --base, --destination and --evidence-dir.')
            directory = args.evidence_dir.resolve()
            if not directory.is_relative_to(ROOT / 'tmp'):
                raise ValueError('Evidence directory must be under repository tmp.')
            directory.mkdir(parents=True, exist_ok=False)
            code, report, snapshot = bound_execution(ROOT, args.base, args.destination, args.timeout)
            for name, value in (('report.json', report), ('inventory.json', snapshot)):
                (directory / name).write_text(json.dumps(value, indent=2), encoding='utf-8')
            print(json.dumps({'exit_code': code, 'evidence_dir': str(directory)}, indent=2))
            return code
        if args.inventory_only:
            print(json.dumps({'inventory': inventory(ROOT, args.base)}, indent=2))
            return 0
        result = preflight(ROOT, [read_json(path) for path in args.validation_report],
                           [read_json(path) for path in args.inventory_snapshot],
                           read_json(args.native_acceptance) if args.native_acceptance else None,
                           read_json(args.native_observation) if args.native_observation else None, args.base)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        result = {'status': 'blocked', 'blockers': [str(exc)], 'full_acceptance_gaps': []}
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print('Promotion:', result['status'])
        for item in result['blockers'] + result['full_acceptance_gaps']:
            print('-', item)
        for name in result.get('inventory', {}).get('source', []):
            print('SOURCE', name)
    if result['status'] == 'blocked' and (args.strict or args.require_full or args.inventory_only or args.execute_bound):
        return 1
    if args.require_full and result['status'] != 'full_milestone':
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

