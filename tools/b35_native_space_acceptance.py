"""Read-only acceptance of exact native space telemetry for a saved generation."""
import argparse
import json
import math
from contextlib import chdir, closing
import sqlite3
import sys
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from resume_builder.pdf_layout_geometry import measure_resume_layout
from tailoring.b35_optimization_health import optimization_health, packing_readback
from tailoring.b35_packing_telemetry import packing_observation, restoration_observation
from tailoring.b35_space_ledger import bind_selected_campaign_path, resume_path, snapshot

PASS, FAIL, NOT_EXERCISED, NOT_APPLICABLE = (
    'PASS', 'FAIL', 'NOT_EXERCISED', 'NOT_APPLICABLE')


def read_generation(database, application, generation):
    uri = Path(database).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.execute('PRAGMA query_only=ON')
        connection.row_factory = sqlite3.Row
        row = connection.execute('''SELECT * FROM application_tailoring_versions
            WHERE application_id=? AND generation_id=?''', (application, generation)).fetchone()
        if row is None:
            raise ValueError('Selected generation missing')
        receipt = connection.execute('''SELECT result_json FROM application_tailoring_verifications
            WHERE application_id=? AND generation_id=? ORDER BY created_at DESC, id DESC LIMIT 1''',
            (application, generation)).fetchone()
        state = {key: row[key] for key in ('application_id', 'generation_id', 'docx_path', 'pdf_path')}
        meta = connection.execute('''SELECT content_fingerprint, status FROM application_tailoring_generation_meta
            WHERE application_id=? AND generation_id=?''', (application, generation)).fetchone()
        if meta:
            state.update(dict(meta))
        for key in ('fit_result', 'generation_settings', 'projects', 'skills', 'project_inputs', 'candidate_pool', 'fit_estimate'):
            state[key] = json.loads(row[key + '_json'] or 'null')
        return state, json.loads(receipt[0]) if receipt else None


def native_geometry_matches(saved, measured):
    """Compare exact historical fields across the known additive geometry revisions."""
    if saved == measured:
        return True
    if not isinstance(saved, dict) or not isinstance(measured, dict):
        return False
    if measured.get('version') != 'b228-native-layout-geometry-v6-project-vertical-opportunities':
        return False
    version = saved.get('version')
    if version not in {'b228-native-layout-geometry-v4-glyph-advances',
                       'b228-native-layout-geometry-v5-project-line-opportunities'}:
        return False
    from copy import deepcopy
    projected = deepcopy(measured)
    projected['version'] = version
    for page in projected.get('pages', []):
        if version == 'b228-native-layout-geometry-v4-glyph-advances':
            page.pop('project_wrap_opportunities', None)
        for line in page.get('project_line_measurements', []):
            for key in ('left_pt', 'right_pt', 'text_sha256'):
                line.pop(key, None)
    return projected == saved


def ledger_valid(path):
    """Recompute signed net transitions without accepting repeated endpoints."""
    try:
        initial, terminal = path['initial'], path['terminal']
        previous = initial
        nodes = [initial, terminal, *(edge['child'] for edge in path['transitions'])]
        if any(type(node['free_pt']) not in (float, int) or not math.isfinite(node['free_pt'])
               or node['free_pt'] < 0 for node in nodes):
            return False
        seen = {(initial['docx_sha256'], initial['pdf_sha256'])}
        recovered = consumed = 0.0
        for edge in path['transitions']:
            child = edge['child']
            identity = (child['docx_sha256'], child['pdf_sha256'])
            if edge['parent'] != previous or identity in seen or child['body_box_pt'] != initial['body_box_pt']:
                return False
            seen.add(identity)
            delta = child['free_pt'] - previous['free_pt']
            recovered += max(delta, 0)
            consumed += max(-delta, 0)
            previous = child
        return (bool(path['transitions']) and previous == terminal
                and path['net_recovered_pt'] == round(recovered, 2)
                and path['net_consumed_pt'] == round(consumed, 2)
                and path['remaining_pt'] == terminal['free_pt'])
    except (KeyError, TypeError, ValueError):
        return False


def probe_matches(row, probe):
    delta = probe.get('space_consumed_vs_round_incumbent_pt')
    free = probe.get('unused_bottom_body_pt')
    verified = (probe.get('status') in ('verified_feasible', 'verified_intermediate') and
                type(delta) in (int, float) and math.isfinite(delta) and
                type(free) in (int, float) and math.isfinite(free) and free >= 0)
    expected = (free, max(0, -delta), max(0, delta)) if verified else (None, None, None)
    return (row['remaining_pt'], row['net_recovered_pt'], row['net_consumed_pt']) == expected


def artifact_index(directories):
    """Find retained exact endpoint bytes under explicitly supplied artifact roots."""
    result = {}
    for directory in directories:
        for path in directory.rglob('*'):
            if path.is_file() and path.suffix.lower() in ('.docx', '.pdf'):
                result[(path.suffix.lower(), sha256(path.read_bytes()).hexdigest())] = path
    return result


def geometry_endpoint(node, artifacts):
    docx = artifacts.get(('.docx', node['docx_sha256']))
    pdf = artifacts.get(('.pdf', node['pdf_sha256']))
    if docx is None or pdf is None:
        return None
    return snapshot({'pdf_path': str(pdf), 'layout_geometry': measure_resume_layout(pdf, docx)}, node['docx_sha256']) or {}


def native_endpoint(node, artifacts, projects):
    from tailoring.resume_quality_inspector_b254e import read_exact_document_content
    docx = artifacts.get(('.docx', node['docx_sha256']))
    pdf = artifacts.get(('.pdf', node['pdf_sha256']))
    if docx is None or pdf is None:
        return None
    content, reason = read_exact_document_content(docx.read_bytes(), projects, require_all_projects=False)
    if not content:
        return None
    skills = content['skills']
    geometry = measure_resume_layout(pdf, docx, skill_categories=[row['category'] for row in skills['skill_lines']])
    fit = {'pdf_path': str(pdf), 'layout_geometry': geometry, 'tailored_skills_used': skills}
    return fit, snapshot(fit, node['docx_sha256'])


def checkpoint_prefix_valid(path, prior):
    """Verify the resumed prefix once, using the production checkpoint authority."""
    try:
        transitions = prior['transitions']
        if not ledger_valid(prior) or not ledger_valid(path):
            return False
        checked = resume_path(prior, path['initial'], prior['terminal'], None)
        return checked is not None and path['transitions'][:len(transitions)] == checked
    except (KeyError, TypeError, ValueError):
        return False


def shared_deadline_valid(joint):
    """Verify parent elapsed accounting and the nested pass's inherited envelope."""
    try:
        scheduling = joint['joint_scheduling']
        campaign = joint['campaign']
        limit, elapsed = scheduling['envelope_seconds'], scheduling['elapsed_seconds']
        remaining, overrun = scheduling['remaining_seconds'], scheduling['overrun_seconds']
        if not all(type(value) in (int, float) and math.isfinite(value) and value >= 0
                   for value in (limit, elapsed, remaining, overrun)):
            return False
        if (limit != campaign['elapsed_limit_seconds'] or campaign['joint_scheduling']['envelope_seconds'] != limit
                or not math.isclose(remaining, max(0, limit - elapsed), abs_tol=0.002)
                or not math.isclose(overrun, max(0, elapsed - limit), abs_tol=0.002)
                or (overrun > 0 and not scheduling.get('overrun_reason'))):
            return False
        restoration = (joint.get('final_restoration') or {}).get('campaign')
        if restoration:
            return (restoration['elapsed_limit_seconds'] == limit
                    and restoration['joint_scheduling']['envelope_seconds'] == limit
                    and restoration['joint_scheduling']['elapsed_seconds'] <= elapsed + 0.002
                    and campaign['elapsed_seconds'] + restoration['elapsed_seconds'] <= elapsed + 0.002)
        return True
    except (KeyError, TypeError, ValueError):
        return False


def literal_fusion_readback(joint, docx_hash, pdf_hash):
    """Report independent probe outcomes; never sum alternative space deltas."""
    segments = []
    for name, campaign in (("main", joint.get("campaign")),
                           ("restoration", (joint.get("final_restoration") or {}).get("campaign"))):
        if not campaign:
            continue
        rows = []
        for probe in campaign.get("probes", []):
            if probe.get("b239b_method") != "literal_shared_clause_fusion":
                continue
            verified = probe.get("status") in ("verified_feasible", "verified_intermediate")
            exact = probe.get("b239b_exact_document_quality_verified") is True
            delta = probe.get("space_consumed_vs_round_incumbent_pt")
            measured = verified and exact and type(delta) in (int, float) and math.isfinite(delta)
            rows.append({"signature": probe.get("signature"), "strategy": probe.get("strategy"),
                         "status": probe.get("status"), "reason": probe.get("reason"),
                         "exact_quality_verified": exact,
                         "selected_artifact_match": bool(verified and exact and
                             probe.get("docx_sha256") == docx_hash and probe.get("pdf_sha256") == pdf_hash),
                         "net_recovered_pt": max(0, -delta) if measured else None,
                         "net_consumed_pt": max(0, delta) if measured else None})
        segments.append({"segment": name, "screenings": campaign.get("b35_literal_fusion_screenings"),
                         "probes": rows})
    return segments


def accept(state, receipt, docx, pdf, *, historical=False, expected_pdf=None, artifacts=None,
           prior_checkpoint=None, execution_report=None):
    artifacts = dict(artifacts or {})
    original_state = state
    fit = dict(state['fit_result'] or {}, docx_path=str(docx), pdf_path=str(pdf))
    state = dict(state, fit_result=fit)
    joint = fit.get('b228_live_joint') or {}
    campaign = joint.get('campaign') or {}
    results = {}

    def record(name, status, reason):
        results[name] = {'status': status, 'reason': reason}

    def check(name, valid, reason):
        record(name, PASS if valid else FAIL, reason)

    def missing(name, applicable, reason):
        record(name, NOT_EXERCISED if historical else FAIL if applicable else NOT_APPLICABLE, reason)

    docx_hash, pdf_hash = (sha256(Path(p).read_bytes()).hexdigest() for p in (docx, pdf))
    artifacts.update({('.docx', docx_hash): Path(docx), ('.pdf', pdf_hash): Path(pdf)})
    receipt = receipt or {}
    receipt_hash = (receipt.get('document_analysis') or {}).get('final_document_sha256')
    saved_path = fit.get('b35_selected_space_path')
    terminal = (saved_path or {}).get('terminal') or {}
    pdf_pins = [pin for pin in (terminal.get('pdf_sha256'), joint.get('adopted_pdf_sha256'),
                               fit.get('pdf_sha256'), expected_pdf) if pin]
    docx_pins = [pin for pin in (receipt_hash, joint.get('adopted_docx_sha256'), terminal.get('docx_sha256'),
                                fit.get('docx_sha256'), (fit.get('portfolio_quality_b1_final_audit') or {}).get('docx_sha256')) if pin]
    check('docx_identity', bool(docx_pins) and all(pin == docx_hash for pin in docx_pins),
          'Exact DOCX against saved receipt and available pins')
    if pdf_pins:
        check('pdf_identity', all(pin == pdf_hash for pin in pdf_pins), 'Exact PDF against saved pin')
    else:
        missing('pdf_identity', True, 'No saved PDF digest; computed identity is unauthenticated')
    geometry = measure_resume_layout(pdf, docx, skill_categories=[row['category'] for row in
                    (fit.get('tailored_skills_used') or {}).get('skill_lines', [])])
    measured = snapshot(dict(fit, layout_geometry=geometry), docx_hash)
    saved = snapshot(fit, docx_hash)
    check('native_geometry', measured is not None and measured == saved and
          native_geometry_matches(fit.get('layout_geometry'), geometry) and fit.get('fit_one_page') is True and
          fit.get('page_count') == 1, 'Existing PDF layout authority remeasured exact saved fields; historical additional fields remain unrecorded')
    from tailoring.phase8_verification import document_artifact_is_current
    check('phase8_binding', bool(receipt_hash and receipt_hash == docx_hash and
          receipt.get('generation_id') == state['generation_id'] and
          receipt.get('application_id') == state['application_id'] and
          document_artifact_is_current(receipt, state)), 'Saved Phase 8 exact document and generation binding')
    from tailoring.phase8_auto_verification import phase8_verification_refresh_reason
    currentness = phase8_verification_refresh_reason(receipt, original_state)
    health = optimization_health(fit)
    adopted = joint.get('adopted') is True and not fit.get('retained_selected_base')
    restoration_receipt = joint.get('final_restoration') or {}
    applicable = adopted and (not restoration_receipt.get('adopted')
                              or restoration_receipt.get('version') == 'b250ef2-final-density-v2')
    if saved_path:
        valid = ledger_valid(saved_path)
        check('selected_artifact_binding', applicable and bind_selected_campaign_path(fit) == saved_path, 'Exact selected segment binding')
        check('transition_continuity_and_totals', valid, 'Recomputed signed net space and unique transition endpoints')
        if valid:
            nodes = [saved_path['initial'], *(edge['child'] for edge in saved_path['transitions'])]
            measured_nodes = [geometry_endpoint(node, artifacts) for node in nodes]
            if any(observed is not None and observed != node for observed, node in zip(measured_nodes, nodes)):
                record('native_transition_endpoints', FAIL, 'Retained native artifact geometry contradicts saved endpoint')
            elif all(observed is not None for observed in measured_nodes):
                record('native_transition_endpoints', PASS, f'All {len(nodes)} selected path endpoints independently remeasured')
            else:
                record('native_transition_endpoints', NOT_EXERCISED, f'{sum(node is not None for node in measured_nodes)}/{len(nodes)} selected path endpoints available')
        else:
            record('native_transition_endpoints', NOT_EXERCISED, 'Invalid saved path cannot establish native endpoints')
    else:
        missing('selected_artifact_binding', applicable, 'No selected segment saved')
        missing('transition_continuity_and_totals', applicable, 'No selected segment saved')
        missing('native_transition_endpoints', applicable, 'No selected segment saved')
    if campaign.get('checkpoint_restored') is True and prior_checkpoint and saved_path:
        if not checkpoint_prefix_valid(saved_path, prior_checkpoint):
            record('checkpoint_continuation', FAIL, 'Saved checkpoint prefix does not match the resumed segment')
        else:
            endpoints = [prior_checkpoint[key] for key in ('initial', 'terminal')]
            observed = [geometry_endpoint(node, artifacts) for node in endpoints]
            if any(node is None for node in observed):
                record('checkpoint_continuation', NOT_EXERCISED, 'Checkpoint prefix matches; exact native root or endpoint unavailable')
            else:
                check('checkpoint_continuation', observed == endpoints, 'Exact checkpoint root, endpoint and unique resumed prefix verified')
    else:
        record('checkpoint_continuation', NOT_EXERCISED, 'No restored compatible prior checkpoint path supplied for comparison')
    if saved_path:
        check('duplicate_or_mismatched_transitions', ledger_valid(saved_path), 'Repeated endpoint or disconnected transition rejected')
    else:
        missing('duplicate_or_mismatched_transitions', applicable, 'No selected segment available for transition validation')
    probes = campaign.get('probes') or []
    observations = health.get('probe_space') or {}
    rows = observations.get('probes') or []
    if probes:
        check('independent_probe_isolation', len(rows) == len(probes) and
              observations.get('scope') == 'independent_round_incumbent_comparisons' and
              all(probe_matches(row, probe) for probe, row in zip(probes, rows)), 'Independent signed observations; no sibling aggregation')
    else:
        record('independent_probe_isolation', NOT_EXERCISED, 'No probes recorded')
    # Packing is recorded before the final quality decision. Held candidates
    # have provisional geometry but no final verified-probe association.
    provisional = [probe for probe in probes if probe.get('b35_packing_observation')
                   and probe.get('status') not in ('verified_feasible', 'verified_intermediate')]
    packing = [probe for probe in probes if probe.get('b35_packing_observation')
               and probe.get('status') in ('verified_feasible', 'verified_intermediate')]
    withheld = all(packing_readback(probe) is None for probe in provisional)
    verified_pairs = 0
    native_mismatches = 0
    if packing:
        valid = withheld and (historical or all(probe.get('b35_packing_observation') for probe in probes
            if probe.get('status') in ('verified_feasible', 'verified_intermediate')))
        for probe in packing:
            obs = packing_readback(probe)
            if not obs:
                valid = False
                continue
            delta = round(obs['child']['free_pt'] - obs['parent']['free_pt'], 2)
            valid &= (obs['parent']['body_box_pt'] == obs['child']['body_box_pt'] and
                      obs['net_vertical_delta_pt'] == delta and obs['recovered_pt'] == max(0, delta) and
                      obs['consumed_pt'] == max(0, -delta) and
                      obs['child']['free_pt'] == probe.get('unused_bottom_body_pt') and
                      -delta == probe.get('space_consumed_vs_round_incumbent_pt'))
            projects = fit.get('tailored_projects_used') or state.get('projects') or {}
            before = native_endpoint(obs['parent'], artifacts, projects)
            after = native_endpoint(obs['child'], artifacts, projects)
            if before and after:
                verified_pairs += 1
                if (before[1] != obs['parent'] or after[1] != obs['child'] or
                    packing_observation(before[0], after[0], before[1], after[1]) != obs):
                    native_mismatches += 1
        check('packing_identity', valid, f'Verified probe identity and signed endpoint delta; {len(provisional)} provisional held receipts withheld')
    else:
        missing('packing_identity', any(p.get('status') in ('verified_feasible', 'verified_intermediate') for p in probes) or not withheld, f'No authenticated packing receipt; {len(provisional)} provisional held receipts withheld')
    if native_mismatches:
        record('horizontal_and_skills', FAIL, f'{native_mismatches} exact endpoint pairs contradict observations')
    elif packing and verified_pairs == len(packing):
        record('horizontal_and_skills', PASS, f'{verified_pairs} exact endpoint pairs remeasured and Skills read back')
    else:
        record('horizontal_and_skills', NOT_EXERCISED, f'{verified_pairs}/{len(packing)} exact packing endpoint pairs available and read back')
    restoration = joint.get('b35_restoration_observation')
    if restoration:
        check('restoration_and_deadline', restoration == restoration_observation(campaign, joint.get('final_restoration'),
              restoration.get('callback_available'), restoration.get('requested_mode'), restoration.get('effective_mode_before')),
              'Recomputed outcome and campaign time; shared deadline recorded' if campaign.get('joint_scheduling') else
              'Recomputed outcome and campaign time; historical shared deadline unknown')
    else:
        missing('restoration_and_deadline', bool(campaign), 'No restoration observation')
    if joint.get('joint_scheduling'):
        check('shared_deadline', shared_deadline_valid(joint), 'Parent deadline and nested restoration accounting independently validated')
    elif str(campaign.get('version') or '').startswith('b228h-complete-pool-search-v29'):
        missing('shared_deadline', True, 'Current scheduling execution missing joint envelope receipt')
    else:
        record('shared_deadline', NOT_APPLICABLE, 'Execution predates shared deadline instrumentation')
    if execution_report and execution_report.get('cache_status') == 'compatible_verified_draft_retained':
        attempted = execution_report.get('attempted_fit') or {}
        selected = execution_report.get('selected_fit') or {}
        preservation = execution_report.get('historical_preservation') or {}
        distinct = (execution_report.get('attempted_generation') != state['generation_id'] and
                    execution_report.get('selected_generation') == state['generation_id'])
        check('retained_incumbent', distinct and selected.get('b35_selected_space_path') == saved_path and
              (not saved_path or saved_path != attempted.get('b35_selected_space_path')) and
              preservation.get('old_generation_rows_unchanged') is True,
              'Retained generation owns its saved ledger; attempted generation remains distinct')
    elif not adopted:
        check('retained_incumbent', not saved_path, 'Retained incumbent has no adopted challenger segment')
    else:
        record('retained_incumbent', NOT_APPLICABLE, 'Adopted challenger')
    check('unknown_measurements', all(row['remaining_pt'] is not None or
          (row['net_recovered_pt'] is None and row['net_consumed_pt'] is None) for row in rows), 'Unavailable probe values remain null')
    floor = None
    if not historical and type(receipt.get('approval_ready')) is bool:
        from tailoring.b228_base_preservation import recorded_approval_matches
        from tailoring.phase9f_v361_approval_floor import assess_phase9f_approval_floor
        floor = assess_phase9f_approval_floor(receipt, generation_id=state['generation_id'], docx_sha256=docx_hash)
        bound = recorded_approval_matches(receipt, original_state)
        ready = receipt['approval_ready']
        check('quality_and_approval_protections', (floor['ready'] and bound and currentness == 'current') if ready else
              (not floor['ready'] and not bound and original_state.get('status') != 'approved'),
              'Existing exact Phase 8 approval floor and saved whole-resume policy binding; no scoring rerun')
    else:
        record('quality_and_approval_protections', NOT_EXERCISED, 'No current approval decision independently validated')
    fusion = literal_fusion_readback(joint, docx_hash, pdf_hash)
    fusion_probes = [p for segment in fusion for p in segment['probes']]
    verified_fusion = [p for p in fusion_probes if p['status'] in ('verified_feasible', 'verified_intermediate')]
    if verified_fusion:
        check('literal_fusion_proof', all(p['exact_quality_verified'] for p in verified_fusion),
              'Saved native exact-document proof flag for verified literal fusion probes')
    else:
        record('literal_fusion_proof', NOT_EXERCISED, 'No verified literal fusion probe; no improvement claim')
    return {'literal_fusion': fusion, 'application_id': state['application_id'], 'generation_id': state['generation_id'],
            'historical': historical, 'docx': str(docx), 'pdf': str(pdf), 'docx_sha256': docx_hash,
            'pdf_sha256': pdf_hash, 'verification_id': receipt.get('verification_id'),
            'phase8_stored_path_currentness': currentness, 'approval_floor': floor, 'approval_ready': receipt.get('approval_ready'), 'verdict': receipt.get('verdict'),
            'search_version': campaign.get('version'), 'checkpoint_restored': campaign.get('checkpoint_restored'),
            'provisional_packing_receipts_withheld': len(provisional), 'geometry': geometry, 'health': health, 'contracts': results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True, type=Path)
    parser.add_argument('--application', required=True, type=int)
    parser.add_argument('--generation', required=True)
    parser.add_argument('--docx', required=True, type=Path)
    parser.add_argument('--pdf', required=True, type=Path)
    parser.add_argument('--expected-pdf-sha256')
    parser.add_argument('--historical', action='store_true')
    parser.add_argument('--artifact-dir', type=Path, action='append', default=[], help='Optional retained probe artifact root')
    parser.add_argument('--prior-checkpoint', type=Path, help='Saved pre-execution checkpoint path JSON')
    parser.add_argument('--execution-report', type=Path, help='Production manager result identities and historical preservation report')
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args()
    try:
        with args.report.open('x', encoding='utf-8') as output:
            try:
                state, receipt = read_generation(args.database, args.application, args.generation)
                docx, pdf = args.docx.resolve(), args.pdf.resolve()
                artifacts = artifact_index([path.resolve() for path in args.artifact_dir])
                prior = json.loads(args.prior_checkpoint.read_text(encoding='utf-8')) if args.prior_checkpoint else None
                execution = json.loads(args.execution_report.read_text(encoding='utf-8')) if args.execution_report else None
                with chdir(args.database.resolve().parent.parent):
                    report = accept(state, receipt, docx, pdf, historical=args.historical,
                                    expected_pdf=args.expected_pdf_sha256, artifacts=artifacts, prior_checkpoint=prior,
                                    execution_report=execution)
            except (OSError, ValueError, TypeError, sqlite3.Error, KeyError) as exc:
                report = {'application_id': args.application, 'generation_id': args.generation, 'error': str(exc)}
            json.dump(report, output, indent=2, allow_nan=False)
    except OSError as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1
    for name, result in report.get('contracts', {}).items():
        print(f'{result["status"]}: {name} ({result["reason"]})')
    failed = 'error' in report or any(r['status'] == FAIL for r in report.get('contracts', {}).values())
    if 'error' in report:
        print(report['error'], file=sys.stderr)
    print(f'{"FAIL" if failed else "PASS (bounded readback)"}: {args.report}')
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
