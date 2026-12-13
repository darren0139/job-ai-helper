"""Execute one approved canary arm from an isolated repository copy."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from pypdf import PdfReader

from database import db_manager
from database.phase9f_tailoring_execution_manager import (
    prepare_or_reuse_phase9f_tailoring_execution, run_or_reuse_phase9f_normal_generation_phase8,
    run_phase9f_normal_fit, run_phase9f_normal_generation,
)
from tailoring.phase9f_automatic_bestof_v30 import evaluate_auto
from tailoring.phase9f_final_evidence_comparison_v2_4 import build_final_evidence_audit
from tailoring.phase9f_joint_resume_optimizer_v2_6 import materialize_verified_candidate
from tailoring.phase9f_same_work_selection_v37 import build_same_work_optimization
from tools.b221_qualification_replay import text_hash
from tools.b221_v2_canary import authorized_launch_binding, validate_generated_case


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def run_arm(*, original, plan, authorization, model, arm, root):
    binding = authorized_launch_binding(plan, original, authorization)
    if authorization.get('generation_model') != model:
        raise ValueError('The chosen model does not match live authorization')
    roots = authorization.get('isolated_run_roots') or {}
    if (set(roots) != {'legacy', 'v2'} or Path(roots['legacy']).resolve() == Path(roots['v2']).resolve()
            or roots[arm] != str(root)):
        raise ValueError('Use the two distinct authorized workspaces for the legacy and V2 arms')
    if db_manager.DB_PATH.resolve() != root / 'data/applications.db':
        raise ValueError('The database must be owned by the isolated workspace')

    application = original['application_id']
    prepared_result = prepare_or_reuse_phase9f_tailoring_execution(application_id=application)
    prepared = prepared_result['prepared']
    report = prepared['baseline_report']
    jd = report['raw_jd_text']
    if text_hash(jd) != original['jd_sha256']:
        raise ValueError('Current frozen JD differs from the canary allowlist')
    from database.phase9f_tailoring_execution_manager import _resolve_prepared_source_artifact

    source = _resolve_prepared_source_artifact(
        decision=prepared['decision'], confirmation=prepared['confirmation'],
        expected_identity=prepared_result['execution']['source_artifact'],
    )
    base = source.get('artifact_bytes')
    if not isinstance(base, bytes) or sha256(base).hexdigest() != original['base_docx_sha256']:
        raise ValueError('Current frozen Base DOCX differs from the canary allowlist')
    settings = authorization.get('generation_settings')
    fit_settings = authorization.get('fit_settings')
    generation_result = run_phase9f_normal_generation(
        application_id=application, generation_model=model, generation_settings=settings,
        qualification_canary=binding if arm == 'v2' else None,
    )
    generated = generation_result['generation']
    if generated['status'] != 'draft' or generated['generation_id'] == original['generation_id']:
        raise ValueError('Canary requires a separate unapproved generation')
    fitted = run_phase9f_normal_fit(application_id=application, generation_id=generated['generation_id'],
                                   fit_settings=fit_settings)['generation']
    checked = run_or_reuse_phase9f_normal_generation_phase8(
        application_id=application, generation_id=fitted['generation_id'],
    )
    if checked.get('issues') or not checked['verification'].get('approval_ready'):
        reasons = checked.get('issues') or checked['verification']['approval_readiness_reasons']
        raise ValueError(f'Native Phase 8 rejected the draft: {reasons}')
    verification = checked['verification']
    projects = fitted['projects']
    fit = fitted['fit_result']
    path = Path(fit['docx_path']).resolve()
    pdf_path = Path(fit['pdf_path']).resolve()
    pdf_path.relative_to(root / 'outputs')
    if len(PdfReader(pdf_path).pages) != 1:
        raise ValueError('The independently read fitted PDF is not one page')
    audit = build_final_evidence_audit(projects, fit, fitted['candidate_pool'], repo_root=root,
                                      application_id=application, expected_generation_id=fitted['generation_id'])
    bestof = evaluate_auto(
        audit=audit, projects=projects, fit=fit, generation=fitted, baseline_report=report,
        raw_jd_text=jd, source_docx=path, repo_root=root, application_id=application,
        optimizer=build_same_work_optimization, generator=materialize_verified_candidate,
        rank_native_bonus=True, native_bonus_policy=True,
        qualification_canary=binding if arm == 'v2' else None,
    )
    result = {'arm': arm, 'application_id': application, 'generation_id': fitted['generation_id'],
              'generation_cache_status': generation_result['cache_status'], 'generation_settings': fitted['generation_settings'],
              'docx_sha256': sha256(path.read_bytes()).hexdigest(), 'pdf_sha256': sha256(pdf_path.read_bytes()).hexdigest(),
              'native_phase8': verification, 'bestof': bestof,
              'projects': projects, 'fit_projects': fit.get('tailored_projects_used'),
              'skills': fitted.get('skills'), 'fit_skills': fit.get('tailored_skills_used')}
    return result, fitted, verification, jd, base, path


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--authorization', type=Path, required=True)
    parser.add_argument('--isolation-root', type=Path, required=True)
    parser.add_argument('--arm', choices=('legacy', 'v2'), required=True)
    parser.add_argument('--application', type=int, required=True)
    parser.add_argument('--model', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--execute', action='store_true', help='Explicitly request the separately authorized live arm')
    args = parser.parse_args()
    if not args.execute:
        parser.error('Live execution is disabled without --execute')
    root = args.isolation_root.resolve()
    if root != Path.cwd().resolve() or not (root / 'data/applications.db').is_file():
        parser.error('Run from the isolated copy containing its own application database')
    plan, authorization = read_json(args.plan), read_json(args.authorization)
    original = next((r for r in plan['verified_replays'] if r['application_id'] == args.application), None)
    if original is None:
        parser.error('Application is not in the current verified canary plan')
    if args.output.exists():
        parser.error('Output exists. Choose a new file to preserve the earlier run.')
    result, fitted, verification, jd, base, path = run_arm(
        original=original, plan=plan, authorization=authorization, arm=args.arm, model=args.model, root=root,
    )
    if args.arm == 'v2':
        try:
            result['qualification_projection'] = validate_generated_case(
                plan, original, fitted, verification, raw_jd=jd, frozen_base_bytes=base,
                final_path=path, bestof=result['bestof'],
            )
        except ValueError as exc:
            result['validation_failure'] = str(exc)
    elif result['bestof']['status'] != 'verified':
        result['validation_failure'] = result['bestof']['reason']
    with args.output.open('x', encoding='utf-8') as output:
        json.dump(result, output, indent=2, ensure_ascii=False)
    if 'validation_failure' in result:
        parser.exit(1, result['validation_failure'] + '\n')


if __name__ == '__main__':
    main()
