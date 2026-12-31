from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager, closing
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import sys
import tempfile
import time
import uuid
from itertools import count
from unittest.mock import patch

# Set these before importing the production manager modules: LiteLLM may
# otherwise try to refresh its local cost map during import-time setup.
os.environ['LITELLM_LOCAL_MODEL_COST_MAP'] = 'True'
os.environ['JOB_AI_HELPER_OFFLINE_REPLAY'] = '1'

REPO_DEFAULT = Path(__file__).resolve().parents[1]
if str(REPO_DEFAULT) not in sys.path:
    sys.path.insert(0, str(REPO_DEFAULT))

from database import db_manager, phase9f_tailoring_execution_manager as manager
from database.tailoring_verification_manager import get_latest_tailoring_verification
from resume_builder import docx_projects_skills_replacer as writer
from resume_builder.pdf_layout_geometry import measure_resume_layout
from tailoring import phase9f_v364_document_reverify as base_reverify
from tailoring import phase9f_policy_transition_v312b215c as transition
from tailoring import phase9f_policy_adoption_v312b215c2 as adoption
from tailoring.b228_base_preservation import assess_normal_candidate
from tailoring.phase8_auto_verification import phase8_verification_is_current
from tailoring.final_uniqueness_b249d import audit_fit
from taxonomy_discovery.offline_execution import offline_execution
from tools import b247a_cross_profile_benchmark as bench
import parse


class ReplayBlocked(RuntimeError):
    pass


class SourceDatabaseChanged(ReplayBlocked):
    def __init__(self, record):
        self.record = record
        super().__init__('Source database or sidecar state changed during isolated replay')


@contextmanager
def manager_offline_guards():
    def no_network(*args, **kwargs):
        raise RuntimeError('offline manager replay blocked network access')
    with ExitStack() as stack:
        stack.enter_context(offline_execution('B2.50g.2 durable isolated manager replay'))
        for method in ('connect', 'connect_ex'):
            stack.enter_context(patch.object(socket.socket, method, no_network))
        yield


def require(condition, message):
    if not condition:
        raise ReplayBlocked(message)


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha_file(path):
    return sha_bytes(Path(path).read_bytes())


def database_integrity_snapshot(database):
    path = Path(database).resolve()
    require(path.is_file(), 'Bound source database is missing')
    sidecars = {}
    for suffix in ('-wal', '-shm', '-journal'):
        item = Path(str(path) + suffix)
        sidecars[suffix] = sha_file(item) if item.is_file() else None
    return {'main_sha256': sha_file(path), 'sidecars': sidecars}


@contextmanager
def source_database_integrity_guard(database, expected):
    before = database_integrity_snapshot(database)
    require(isinstance(expected, dict) and expected == before,
            'Source database or sidecar hashes do not match the durable fixture binding')
    record = {'before': before, 'after': None, 'unchanged': None}
    failure = None
    try:
        yield record
    except BaseException as exc:
        failure = exc
    after = database_integrity_snapshot(database)
    record['after'] = after
    record['unchanged'] = before == after
    if not record['unchanged']:
        raise SourceDatabaseChanged(record) from failure
    if failure is not None:
        failure.source_database_integrity = record
        raise failure


def resolve_explicit_path(value, base):
    require(isinstance(value, str) and value.strip(), 'Fixture path binding is missing')
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (Path(base) / path).resolve()


def load_exact_case(spec_path, packet_path, case_id, *, repo=REPO_DEFAULT):
    spec_path = Path(spec_path).resolve()
    packet_path = Path(packet_path).resolve()
    repo = Path(repo).resolve()
    require(not spec_path.is_relative_to(repo) and not packet_path.is_relative_to(repo),
            'Manager spec and frozen packet must remain outside the repository')
    spec = bench.load(spec_path)
    manifest, loaded = bench.packet_cases(packet_path, allow_additional=True)
    require(spec.get('packet_digest') == manifest.get('digest'),
            'Private manager spec is bound to a different frozen packet')
    rows = [row for row in spec.get('cases', []) if row.get('case_id') == case_id]
    require(len(rows) == 1, 'Private spec must contain exactly one requested case')
    spec_case = rows[0]
    packet_rows = [(c, b, content) for c, b, content in loaded if c.get('case_id') == case_id]
    require(len(packet_rows) == 1, 'Frozen packet is missing the requested case')
    case, bundle, content = packet_rows[0]
    for key in ('profile', 'application_id', 'generation_id'):
        require(spec_case.get(key) == case.get(key), 'Private spec and packet case identity mismatch: ' + key)
    require(spec_case.get('identity') == case.get('identity'),
            'Private spec artifact identity does not match frozen packet')
    for name in ('bundle', 'base_docx', 'final_docx'):
        source_path = resolve_explicit_path(spec_case.get(name), spec_path.parent)
        require(source_path.is_file(), 'Bound fixture artifact is missing: ' + name)
        require(source_path.read_bytes() == content[name],
                'Bound fixture artifact bytes differ from the frozen packet: ' + name)
    if content.get('phase8') is not None:
        source_path = resolve_explicit_path(spec_case.get('phase8'), spec_path.parent)
        require(source_path.is_file() and source_path.read_bytes() == content['phase8'],
                'Bound Phase 8 receipt differs from the frozen packet')
    else:
        require(not spec_case.get('phase8'), 'Spec has an unexpected Phase 8 receipt binding')
    return spec, spec_case, case, bundle, content


def create_disposable_database_clone(source, clone):
    source = Path(source).resolve()
    clone = Path(clone).resolve()
    require(source.is_file(), 'Bound source database is missing')
    require(not clone.exists(), 'Disposable clone path already exists')
    clone.parent.mkdir(parents=True, exist_ok=True)
    source_uri = source.as_uri() + '?mode=ro'
    ro = sqlite3.connect(source_uri, uri=True)
    cp = None
    try:
        ro.execute('PRAGMA query_only=ON')
        cp = sqlite3.connect(clone)
        ro.backup(cp)
        cp.commit()
    finally:
        if cp is not None:
            cp.close()
        ro.close()
    return sha_file(clone)


def create_restricted_database_router(*, repo, source, clone, render_cache, connect):
    """Route the bound and legacy application DB names to one disposable clone."""
    repo = Path(repo).resolve()
    source = Path(source).resolve()
    clone = Path(clone).resolve()
    render_cache = Path(render_cache).resolve()
    application_db = (repo / 'data' / 'applications.db').resolve()

    def route(database, *args, **kwargs):
        loc = str(database)
        if loc == ':memory:' or (loc.startswith('file:') and 'mode=memory' in loc):
            return connect(database, *args, **kwargs)
        uri = loc.startswith('file:')
        raw = loc.split('?', 1)[0]
        if uri:
            raw_path = raw[5:]
            candidate = (Path.from_uri(raw).resolve() if raw.startswith('file://')
                         else Path(raw_path).resolve())
        else:
            candidate = Path(raw).resolve()
        if candidate == render_cache:
            return connect(candidate, *args, **kwargs)
        if candidate in {source, clone, application_db}:
            return connect(clone, *args, **kwargs)
        raise AssertionError('blocked unexpected database access: ' + candidate.name)

    return route


@contextmanager
def disposable_work_directory(root, case_id):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    work = root / (case_id + '-' + uuid.uuid4().hex)
    work.mkdir()
    try:
        yield work
    finally:
        shutil.rmtree(work)


def _safe_summary(value):
    if not isinstance(value, dict):
        return None
    allowed = {
        'status', 'scoring_version', 'scoring_policy_version', 'page_count',
        'fit_one_page', 'fitting_stop_reason', 'stop_reason',
        'source_db_sha256', 'clone_db_sha256_before', 'clone_db_sha256_after',
        'source_database_integrity_verified', 'network_guard_enforced',
        'provider_call_telemetry',
    }
    nested = {'final', 'policy_transition', 'metrics', 'scores', 'verification',
              'fitting', 'uniqueness', 'native_fit', 'source_database_integrity',
              'offline_execution', 'before', 'after', 'sidecars'}
    result = {}
    for key, item in value.items():
        name = str(key).casefold()
        if (name in allowed or name.endswith(('_count', '_seconds', '_score', '_sha256'))):
            if isinstance(item, (str, int, float, bool)) or item is None:
                result[key] = item
        elif name in nested and isinstance(item, dict):
            child = _safe_summary(item)
            if child:
                result[key] = child
    return result or None


def run_case(*, repo, spec_path, packet_path, case_id, scratch_root, output_path):
    repo = Path(repo).resolve()
    spec_path = Path(spec_path).resolve()
    packet_path = Path(packet_path).resolve()
    scratch_root = Path(scratch_root).expanduser().resolve()
    output_path = Path(output_path).expanduser().resolve()
    require(not scratch_root.is_relative_to(repo), 'Manager scratch must be outside the repository')
    require(not output_path.is_relative_to(repo), 'Manager output must be outside the repository')
    require(not output_path.is_relative_to(scratch_root), 'Manager output cannot be inside disposable scratch')
    require(not output_path.exists(), 'Manager output already exists')
    spec, spec_case, case, bundle, content = load_exact_case(spec_path, packet_path, case_id, repo=repo)
    source = resolve_explicit_path(spec_case.get('database'), spec_path.parent)
    expected_source_integrity = spec_case.get('database_integrity_baseline')
    require(source.is_file(), 'Explicit source database binding is missing')
    output_path.parent.mkdir(parents=True, exist_ok=True)
    scratch_root.mkdir(parents=True, exist_ok=True)

    with disposable_work_directory(scratch_root, case_id) as work:
        case_work = work / 'manager-work'
        case_work.mkdir()
        clone = work / 'disposable-clone.sqlite3'
        integrity = {}
        with source_database_integrity_guard(source, expected_source_integrity) as integrity:
            clone_db_sha_before = create_disposable_database_clone(source, clone)
            base_path = resolve_explicit_path(spec_case['base_docx'], spec_path.parent)
            final_docx = resolve_explicit_path(spec_case['final_docx'], spec_path.parent)
            base_sha = sha_file(base_path)
            final_sha = sha_file(final_docx)
            saved_exec_fp = ((bundle.get('phase9f_tailoring_execution_debug') or {}).get('execution_fingerprint'))
            recorded = ((bundle.get('generation_settings_provenance_v312b214') or {}).get('recorded') or {}).get('fitting')
            orig_connect = sqlite3.connect
            render_cache_path = case_work / 'native-render-cache.sqlite3'
            from resume_builder import native_render_cache_b230 as render_cache_module
            original_begin_render_cache = render_cache_module.begin_render_cache
            seq = count(10000)

            route = create_restricted_database_router(
                repo=repo, source=source, clone=clone, render_cache=render_cache_path,
                connect=orig_connect)

            def isolated_render_cache(application_id, *, enabled=True, path=None, env_factory=None, cross_application=True):
                return original_begin_render_cache(application_id, enabled=enabled, path=render_cache_path,
                                                   env_factory=env_factory, cross_application=cross_application)

            def safe_mkdtemp(prefix='tmp_'):
                path = case_work / (str(prefix) + str(next(seq)))
                path.mkdir(parents=True, exist_ok=False)
                return str(path)

            class SafeTemporaryDirectory:
                def __init__(self, prefix='tmp_'):
                    self.name = safe_mkdtemp(prefix)
                def __enter__(self):
                    return self.name
                def __exit__(self, *exc):
                    return False
                def cleanup(self):
                    return None

            @contextmanager
            def safe_tempdir(prefix='tmp_'):
                yield safe_mkdtemp(prefix)

            with patch.dict(os.environ, {
                    'LITELLM_LOCAL_MODEL_COST_MAP': 'True',
                    'JOB_AI_HELPER_OFFLINE_REPLAY': '1',
                    'TMP': str(case_work), 'TEMP': str(case_work)}), \
                 patch.object(tempfile, 'tempdir', str(case_work)):
                missing_docx = Path()
                original_transition_hash = transition._file_hash
                original_read = parse.read_resume_docx
                original_path_read_bytes = Path.read_bytes

                def mapped_hash(path):
                    if Path(str(path)) == missing_docx and not missing_docx.is_file():
                        return final_sha
                    return original_transition_hash(path)

                def mapped_read(path, *args, **kwargs):
                    if Path(str(path)) == missing_docx and not missing_docx.is_file():
                        return original_read(str(final_docx), *args, **kwargs)
                    return original_read(path, *args, **kwargs)

                def mapped_path_read_bytes(path):
                    if path == missing_docx and not missing_docx.is_file():
                        return final_docx.read_bytes()
                    return original_path_read_bytes(path)

                with ExitStack() as stack:
                    stack.enter_context(manager_offline_guards())
                    stack.enter_context(patch.object(db_manager, 'DB_PATH', clone))
                    stack.enter_context(patch.object(manager.base_manager, 'DB_PATH', clone))
                    stack.enter_context(patch.object(sqlite3, 'connect', route))
                    stack.enter_context(patch.object(sqlite3.dbapi2, 'connect', route))
                    stack.enter_context(patch.object(render_cache_module, 'begin_render_cache', isolated_render_cache))
                    stack.enter_context(patch.object(writer, 'TAILORED_RESUME_DIR', case_work / 'tailored-resume'))
                    stack.enter_context(patch.object(writer, 'PREVIEW_DIR', case_work / 'preview'))
                    stack.enter_context(patch.object(writer, 'SAVED_RESUME_DIR', case_work / 'saved-resume'))
                    stack.enter_context(patch.object(tempfile, 'mkdtemp', safe_mkdtemp))
                    stack.enter_context(patch.object(tempfile, 'TemporaryDirectory', SafeTemporaryDirectory))
                    stack.enter_context(patch.object(base_reverify, 'TemporaryDirectory', SafeTemporaryDirectory))
                    execution = manager.get_phase9f_tailoring_execution(case['application_id'])
                    generation = manager.get_tailoring_generation(case['application_id'], case['generation_id'])
                    if not execution or not generation:
                        raise RuntimeError('frozen execution/generation missing from disposable snapshot')
                    if not manager.is_phase9f_normal_lifecycle_execution(execution):
                        raise RuntimeError('generation not eligible for current normal lifecycle')
                    if not manager._normal_generation_matches_context(execution=execution, generation=generation):
                        raise RuntimeError('generation does not match current frozen execution')
                    missing_docx = Path(str((generation.get('fit_result') or {}).get('docx_path') or ''))
                    if ((execution.get('source_artifact') or {}).get('sha256')) != base_sha:
                        raise RuntimeError('manager Base differs from exact fixture')
                    if saved_exec_fp and execution.get('execution_fingerprint') != saved_exec_fp:
                        raise RuntimeError('manager execution fingerprint differs from exact bundle')
                    if recorded is None:
                        recorded = deepcopy((manager._normal_lifecycle_state(generation).get('fit') or {}).get('settings') or {})
                    if not recorded:
                        raise RuntimeError('exact fit settings missing')
                    old_receipt = get_latest_tailoring_verification(case['application_id'], case['generation_id'], read_only=True) or {}
                    prior_sha = ((old_receipt.get('document_analysis') or {}).get('final_document_sha256'))
                    if prior_sha != final_sha:
                        raise RuntimeError('exact prior verification receipt does not match frozen DOCX')
                    stack.enter_context(patch.object(transition, '_file_hash', mapped_hash))
                    stack.enter_context(patch.object(adoption, '_file_hash', mapped_hash))
                    stack.enter_context(patch.object(parse, 'read_resume_docx', mapped_read))
                    stack.enter_context(patch.object(Path, 'read_bytes', mapped_path_read_bytes))
                    preview = transition.run_transition_preview(case['application_id'], case['generation_id'])
                    policy_receipt = adoption.accept_policy_transition(case['application_id'], case['generation_id'],
                        reviewed_fingerprint=adoption.preview_identity(preview), explicitly_confirmed=True)
                    policy_transition = {
                        'before_score': (preview.get('native_comparison') or {}).get('before_score'),
                        'after_score': (preview.get('native_comparison') or {}).get('after_score'),
                        'verification_fingerprint': policy_receipt.get('verification_fingerprint'),
                        'approval_floor_ready_at_acceptance': policy_receipt.get('approval_floor_ready_at_acceptance'),
                        'clone_only': True, 'artifact_path_alias_used': not missing_docx.is_file(),
                        'artifact_sha256': final_sha,
                    }
                    started = time.perf_counter()
                    result = manager.run_phase9f_normal_fit(application_id=case['application_id'],
                        generation_id=case['generation_id'], actor_label='B2.50g.2 offline benchmark',
                        fit_settings=deepcopy(recorded), joint_progress=lambda _msg: None)
                    elapsed = round(time.perf_counter() - started, 3)
                    status = result.get('cache_status')
                    exec_result = result.get('execution') or {}
                    draft = result.get('draft') or {}
                    result_generation_id = draft.get('generation_id') or exec_result.get('generation_id') or case['generation_id']
                    final_generation = manager.get_tailoring_generation(case['application_id'], result_generation_id) or draft
                    fit = deepcopy((final_generation or {}).get('fit_result') or draft.get('fit_result') or {})
                    receipt = get_latest_tailoring_verification(case['application_id'], result_generation_id, read_only=True) or {}
                    docx_sha = bench.file_sha(fit['docx_path']) if fit.get('docx_path') and Path(fit['docx_path']).is_file() else None
                    current_verification = phase8_verification_is_current(receipt, final_generation) if receipt and final_generation else False
                    uniqueness = audit_fit(fit) if fit else {'status': 'unavailable'}
                    stable = receipt.get('after_stable_analysis') or {}
                    metrics = bench.summarized(stable) if stable else None
                    pages = writer.count_pdf_pages(fit['pdf_path']) if fit.get('pdf_path') and Path(fit['pdf_path']).is_file() else None
                    geometry = measure_resume_layout(fit['pdf_path'], fit['docx_path'],
                        skill_categories=[x.get('category', '') for x in (fit.get('tailored_skills_used') or {}).get('skill_lines', [])]) if pages and fit.get('docx_path') else None
                    eligible = assess_normal_candidate(receipt, final_generation, raw_jd=bundle['analysis_report']['raw_jd_text'],
                        base_sha256=base_sha, base_docx=base_path) if receipt and final_generation and current_verification else {'eligible': False, 'reasons': ['fresh current Phase 8 receipt unavailable']}
                    lineage = receipt.get('claim_lineage') or {}
                    projects = (fit.get('tailored_projects_used') or {}).get('recommended_projects') or []
                    skills = (fit.get('tailored_skills_used') or {}).get('skill_lines') or []
                    joint = fit.get('b228_live_joint') or {}
                    out = {
                        'case_id': case_id, 'profile': case['profile'], 'application_id': case['application_id'],
                        'source_generation_id': case['generation_id'], 'result_generation_id': result_generation_id,
                        'status': status, 'error_type': result.get('error_type'),
                        'source_db_sha256': integrity['before']['main_sha256'],
                        'clone_db_sha256_before': clone_db_sha_before, 'clone_db_sha256_after': sha_file(clone),
                        'policy_transition': policy_transition,
                        'identity': {
                            'source_base_sha256': base_sha, 'execution_fingerprint': execution.get('execution_fingerprint'),
                            'saved_execution_fingerprint': saved_exec_fp,
                            'section_scope_fingerprint': execution.get('section_scope_fingerprint'),
                            'exact_jd_identity_fingerprint': execution.get('exact_jd_identity_fingerprint'),
                            'evidence_snapshot_fingerprint': execution.get('evidence_snapshot_fingerprint'),
                            'section_scope': {k: execution.get('section_scope', {}).get(k) for k in
                                ('addressability_mode', 'confirmed_intensity', 'enabled_sections', 'projects_addressable', 'skills_addressable')},
                        },
                        'settings': {'recorded_fit_settings': recorded, 'canonical_fit_settings': manager._canonical_fit_settings(recorded)},
                        'manager_path': {
                            'current_stage': exec_result.get('current_stage'), 'cache_status': status,
                            'output_generation_status': final_generation.get('status') if final_generation else None,
                            'normal_fit_replayed': status != 'exact_normal_fit_reused',
                            'joint_receipt': {k: joint.get(k) for k in ('version', 'effort', 'status', 'reason', 'adopted', 'render_requests', 'adopted_docx_sha256')},
                            'joint_campaign': {k: (joint.get('campaign') or {}).get(k) for k in
                                ('version', 'screening_mode', 'render_request_limit', 'render_requests_used', 'elapsed_limit_seconds', 'elapsed_seconds', 'stop_reason', 'status', 'incumbent_docx_sha256')},
                        },
                        'final': {
                            'docx_sha256': docx_sha,
                            'pdf_sha256': bench.file_sha(fit['pdf_path']) if fit.get('pdf_path') and Path(fit['pdf_path']).is_file() else None,
                            'page_count': pages, 'fit_one_page': fit.get('fit_one_page'),
                            'current_phase8': current_verification, 'approval_ready': eligible.get('eligible'),
                            'approval_reasons': eligible.get('reasons'), 'metrics': metrics,
                            'achievement_uniqueness': uniqueness,
                            'technology_display_audit': receipt.get('technology_display_audit'),
                            'claim_lineage_summary': {k: lineage.get(k) for k in
                                ('claim_review_required_count', 'authenticated_claim_count', 'unlinked_claim_count', 'source_counts') if k in lineage},
                            'project_allocation': [{'title': p.get('project_title') or p.get('title'),
                                'bullet_count': len(p.get('draft_bullets') or []), 'source_ids': p.get('source_evidence_ids') or []} for p in projects],
                            'skill_line_count': len(skills), 'skill_count': sum(len(x.get('items') or []) for x in skills),
                            'skill_lines': skills, 'layout_geometry': geometry,
                            'fitting_summary': {k: fit.get(k) for k in (
                                'fitting_policy_version', 'fitting_search_algorithm_version', 'page_density_mode', 'page_fill_ratio',
                                'render_budget', 'render_budget_used', 'candidate_states_rendered', 'reduction_candidates_rendered',
                                'restoration_candidates_rendered', 'restoration_batch_count', 'restored_change_count',
                                'permanently_rejected_restoration_count', 'remaining_active_reductions', 'remaining_quality_loss',
                                'b231a_horizontal_packing', 'skill_fit_receipt', 'v39_auto_dedupe')},
                        },
                        'elapsed_seconds': elapsed,
                        'offline_execution': {'network_guard_enforced': True, 'provider_call_telemetry': 'not_measured'},
                    }
        out['source_database_integrity'] = integrity
        out['source_database_integrity_verified'] = bool(integrity.get('unchanged'))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        bench.emit(output_path, out)
        print(json.dumps({
            'case_id': case_id, 'status': out.get('status'),
            'result_generation_id': out.get('result_generation_id'), 'pages': (out.get('final') or {}).get('page_count'),
            'metrics': ((out.get('final') or {}).get('metrics') or {}).get('metrics'),
            'approval_ready': (out.get('final') or {}).get('approval_ready'),
            'uniqueness_status': ((out.get('final') or {}).get('achievement_uniqueness') or {}).get('status'),
            'joint_status': ((out.get('manager_path') or {}).get('joint_receipt') or {}).get('status'),
            'joint_reason': ((out.get('manager_path') or {}).get('joint_receipt') or {}).get('reason'),
            'elapsed_seconds': out.get('elapsed_seconds'),
            'source_database_integrity_verified': out.get('source_database_integrity_verified'),
            'network_guard_enforced': True, 'provider_call_telemetry': 'not_measured',
        }, sort_keys=True), flush=True)
        return out


def main(argv=None):
    parser = argparse.ArgumentParser(description='Isolated current-policy manager replay against an explicit private cohort binding.')
    parser.add_argument('--repo', type=Path, default=REPO_DEFAULT)
    parser.add_argument('--spec', type=Path, required=True)
    parser.add_argument('--packet', type=Path, required=True)
    parser.add_argument('--case-id', required=True)
    parser.add_argument('--scratch-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        run_case(repo=args.repo, spec_path=args.spec, packet_path=args.packet,
                 case_id=args.case_id, scratch_root=args.scratch_root, output_path=args.output)
        return 0
    except Exception as exc:
        error = {'status': 'blocked', 'case_id': args.case_id, 'error_type': type(exc).__name__,
                 'error': str(exc), 'offline_execution': {'network_guard_enforced': None,
                 'provider_call_telemetry': 'not_measured'}}
        if isinstance(exc, SourceDatabaseChanged):
            error['source_database_integrity'] = exc.record
            error['source_database_integrity_verified'] = False
        elif getattr(exc, 'source_database_integrity', None) is not None:
            error['source_database_integrity'] = exc.source_database_integrity
            error['source_database_integrity_verified'] = bool(exc.source_database_integrity.get('unchanged'))
        try:
            out = args.output.expanduser().resolve()
            if not out.exists() and not out.is_relative_to(args.repo.resolve()):
                out.parent.mkdir(parents=True, exist_ok=True)
                bench.emit(out, error)
        except Exception:
            pass
        print(json.dumps(error, sort_keys=True), file=sys.stderr, flush=True)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
