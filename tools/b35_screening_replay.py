"""Offline reconstructed screening replay; never adopts or renders candidates."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(',', ':'), default=str).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def reconstruct(g, verification, debug, base_path, incumbent_path):
    fit = g['fit_result']
    lifecycle = g['generation_settings']['phase9f_f_normal_lifecycle']
    snapshot = fit['fitting_input_snapshot']
    campaign = fit['b228_live_joint']['campaign']
    require(g['generation_id'] == verification['generation_id'] == fit['generation_id'], 'generation mismatch')
    require(g['application_id'] == verification['application_id'] == debug['debug_meta']['application_id'], 'application mismatch')
    require(fit['b228_live_joint']['adopted'] is False, 'adopted frontier cannot be reconstructed by this replay')
    require(campaign['constructed_candidate_count'] == 0, 'only initial unconstructed frontier supported')
    require(verification['comparison_valid'] is True, 'invalid verification')
    incumbent_hash = sha256(Path(incumbent_path).read_bytes()).hexdigest()
    require(incumbent_hash == campaign['incumbent_docx_sha256'] == verification['document_analysis']['final_document_sha256'], 'incumbent hash mismatch')
    artifact = snapshot['source_artifact']
    require(artifact == lifecycle['provenance']['source_artifact'], 'base identity mismatch')
    require(sha256(Path(base_path).read_bytes()).hexdigest() == artifact['sha256'], 'base DOCX hash mismatch')
    rows = g['project_inputs']['evidence_items']
    require(digest(rows) == lifecycle['evidence_pool']['rows_fingerprint'], 'frozen evidence fingerprint mismatch')
    require([int(row['id']) for row in rows] == lifecycle['evidence_pool']['row_ids'], 'frozen evidence IDs mismatch')
    report = debug['analysis_report']
    identity = report['meta']['phase9f_b_document_score_provenance']['identity']
    require(identity['artifact_sha256'] == artifact['sha256'], 'baseline artifact mismatch')
    require(digest(report['resume_profile']) == identity['source_profile_fingerprint'], 'baseline profile mismatch')
    normal = verification['after_stable_analysis']
    base = verification['selected_base_analysis']['stable_analysis']
    expected = set(lifecycle['provenance']['exact_jd']['canonical_requirement_ids'])
    for analysis in (normal, base):
        require({r['requirement_id'] for r in analysis['canonical_requirements']} == expected, 'requirement identity mismatch')
    settings = {**snapshot['fitter_invocation'], **lifecycle['fit']['settings']}
    settings['project_header_layout'] = snapshot['fitter_invocation']['project_header_layout']
    source_projects = g['projects']
    settings['allow_joint_project_substitution'] = not (
        (source_projects.get('low_confidence_selection') or {}).get('selection_source') == 'user_override'
        or settings.get('adaptive_projects_mode') == 'preserve_generated')
    require(not settings.get('lock_projects') and not settings.get('lock_skills'), 'locked frontier unsupported')
    return fit, source_projects, normal, base, settings, report['resume_profile'], rows, artifact['sha256']


def deny(*args, **kwargs):
    raise RuntimeError('offline replay forbids network, database and subprocess access')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('generation', 'verification', 'debug', 'base-docx', 'incumbent-docx', 'output'):
        p.add_argument('--' + name, required=True, type=Path)
    p.add_argument('--budget-seconds', type=int, choices=(30, 60, 120, 300), default=60)
    p.add_argument('--profile', action='store_true')
    p.add_argument('--preflight', action='store_true')
    a = p.parse_args(argv)
    # Exclusive creation protects existing evidence from accidental overwrite.
    with a.output.open('x', encoding='utf-8') as out:
        result = {'status': 'blocked', 'mode': 'reconstructed_cold_cache_screening',
                  'budget_seconds': a.budget_seconds, 'profile_enabled': a.profile,
                  'limitations': ['No original warm caches or exact in-memory campaign settings',
                                  'Saved Phase 8 analysis substitutes for transient incumbent verification',
                                  'Cooperative deadline; individual calls may overrun',
                                  'Not native acceptance or proof of identical historical workload']}
        started = perf_counter()
        try:
            g, v, d = map(load, (a.generation, a.verification, a.debug))
            fit, projects, normal, base, settings, profile, rows, base_sha = reconstruct(g, v, d, a.base_docx, a.incumbent_docx)
            result.update(generation_id=g['generation_id'], application_id=g['application_id'],
                          historical_version=fit['b228_live_joint']['campaign']['version'],
                          input_fingerprint=digest([fit, projects, normal, base, settings, profile, rows, base_sha]))
            if a.preflight:
                result['status'] = 'preflight_passed'
            else:
                sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
                print('Building authenticated source pool (cold cache)', flush=True)
                with patch('sqlite3.connect', deny), patch('socket.socket.connect', deny), patch('socket.socket.connect_ex', deny), patch('subprocess.Popen', deny), patch.dict(os.environ, {'JOB_AI_B35_SCREENING_PROFILE': '1' if a.profile else '0', 'PYTHON_DOTENV_DISABLED': '1', 'LITELLM_LOCAL_MODEL_COST_MAP': 'True'}):
                    from tailoring.b228h_evidence_pool import build_source_pool
                    from tailoring.b228h_candidate_search import propose_complete, VERSION
                    from tailoring.fit_execution_control import FitExecutionControl, FitInterrupted
                    from tailoring.b35_screening_profile import screening_profile
                    result['search_version'] = VERSION
                    t = perf_counter()
                    settings['joint_source_pool'] = build_source_pool(base_path=a.base_docx, base_sha256=base_sha, resume_profile=profile, evidence_items=rows, control=FitExecutionControl(deadline=t+a.budget_seconds))
                    result['pool_build_seconds'] = perf_counter()-t
                    result['pool_fingerprint'] = digest(settings['joint_source_pool'])
                    print('Running production propose_complete', flush=True)
                    t = perf_counter()
                    try:
                        with screening_profile(result):
                            control = FitExecutionControl(deadline=t+a.budget_seconds)
                            moves, diagnostic = propose_complete(settings['joint_source_pool'], projects, fit, normal, base, settings, control=control)
                            control.check()
                        result.update(status='completed', candidate_count=len(moves), candidate_fingerprints=[digest(m) for m in moves], diagnostics=diagnostic)
                    except FitInterrupted as exc:
                        result.update(status='interrupted', stop_reason=exc.reason)
                    finally:
                        result['screening_seconds'] = perf_counter()-t
        except Exception as exc:
            result.update(status='blocked', error_type=type(exc).__name__, error=str(exc))
        finally:
            result['elapsed_seconds'] = perf_counter()-started
            json.dump(result, out, indent=2, default=str)
            out.write('\n')
    code = 0 if result['status'] in ('completed', 'preflight_passed') else 2 if result['status'] == 'interrupted' else 1
    print(f"{result['status']} | exit={code} | {result['elapsed_seconds']:.2f}s | {a.output}", flush=True)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
