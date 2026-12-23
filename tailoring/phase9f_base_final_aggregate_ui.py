"""Read-only Selected Base and Final Tailored inspection in the after-fit UI."""
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
from sqlite3 import Error as SQLiteError

import streamlit as st

from tailoring.phase9f_base_final_aggregate import build_comparison, coverage_summary
from tailoring.phase9f_current_score_v312b216c import matching_fitted_projection, render_base_to_fitted
from tailoring.phase9f_final_evidence_comparison_v2_4 import (
    _docx_path, _expected_final_counts, _read_exact_docx_bullets,
)
from tailoring.phase9f_independent_bullet_scores_v312b214b import HARD
from tailoring.phase9f_multi_project_evidence_v36 import project_checkboxes
from tailoring.phase9f_resume_changes import read_base_projects, read_selected_base_artifact
from tailoring.phase9f_v39_final_bullet_review import render_strengths_limits
from tailoring.project_title_resolution_v1 import clean, full_title, title_key


PROJECT_PRESENCE = {
    'Removed': 'Removed from Final Tailored',
    'Added': 'Added in Final Tailored',
}


def _lineage(events):
    sources = {}
    for event in events:
        kind = event['change_type']
        if kind == 'bullet_fusion':
            sources[clean(event['merged_bullet'])] = tuple(map(clean, event['source_bullets']))
        elif kind == 'compact_rewrite':
            before = event.get('original_draft_bullets')
            after = event.get('compact_draft_bullets')
            indexes = event.get('compacted_bullet_indexes')
            if not all(isinstance(value, list) for value in (before, after, indexes)):
                continue
            for i in indexes:
                if (type(i) is int and 0 <= i < min(len(before), len(after))
                        and isinstance(before[i], str) and isinstance(after[i], str)
                        and clean(before[i]) != clean(after[i])):
                    sources[clean(after[i])] = (clean(before[i]),)
    return sources


def read_fitted_projects(fit, *, application_id, generation_id, repo_root, pinned_sha256=None):
    """Check actual project wording against the saved fitter's final state."""
    if (fit.get('generation_id') != generation_id or fit.get('fit_one_page') is not True
            or fit.get('page_count') != 1 or fit.get('fit_status') != 'verified_one_page'):
        raise ValueError('The saved generation has no exact one-page fitting receipt.')
    path, error = _docx_path(fit, repo_root, application_id)
    if error:
        raise ValueError(error)
    content = path.read_bytes()
    digest = sha256(content).hexdigest()
    if any(pin and pin != digest for pin in (fit.get('docx_sha256'), pinned_sha256)):
        raise ValueError('The fitted DOCX hash differs from its saved verification.')
    snapshot = fit.get('fitting_input_snapshot') or {}
    prepared = ((snapshot.get('prepared_initial_state') or {}).get('projects') or {}).get('recommended_projects')
    used = (fit.get('tailored_projects_used') or {}).get('recommended_projects')
    if not all(isinstance(rows, list) and all(isinstance(row, dict) for row in rows)
               for rows in (prepared, used)):
        raise ValueError('The fitted project snapshot or final wording receipt is missing.')
    titles = [full_title(row) for row in prepared]
    counts, events, error = _expected_final_counts(fit, titles, verify_heading_absence=True)
    if counts is None:
        raise ValueError(error)
    removed = {name for name, history in events.items()
               if any(event['change_type'] == 'remove_project' for event in history)}
    expected = set(titles) - removed
    final_rows = {full_title(row): row for row in used}
    if len(final_rows) != len(used) or final_rows.keys() != expected:
        raise ValueError('The final project receipt disagrees with the saved fitting changes.')
    actual, error = _read_exact_docx_bullets(BytesIO(content), titles, present_only=True,
                                            strict_layout=True, require_all_titles=False)
    if error or actual.keys() != expected:
        raise ValueError(error or 'The fitted DOCX project headings differ from the final project receipt.')
    result = []
    for name, bullets in actual.items():
        row = final_rows[name]
        saved = row.get('draft_bullets')
        if (not isinstance(saved, list) or not all(isinstance(text, str) for text in saved)
                or len(bullets) != counts[name] or bullets != list(map(clean, saved))):
            raise ValueError('Actual fitted bullets differ from the saved final wording for ' + name + '.')
        result.append({'project': name, 'project_id': row.get('project_id'), 'bullets': bullets,
                       'lineage': _lineage(events[name])})
    return result, digest


def _saved_docx_pin(generation, native_score):
    from database.tailoring_verification_manager import get_latest_tailoring_verification
    from tailoring.phase8_verification import build_phase8_generation_snapshot_fingerprint

    app, gid = generation['application_id'], generation['generation_id']
    if native_score and native_score.get('application_id') == app and native_score.get('generation_id') == gid:
        return native_score.get('final_docx_sha256')
    receipt = get_latest_tailoring_verification(app, gid, read_only=True) or {}
    if (receipt.get('application_id') == app and receipt.get('generation_id') == gid
            and receipt.get('verified_generation_snapshot_fingerprint') ==
            build_phase8_generation_snapshot_fingerprint(generation)):
        return (receipt.get('document_analysis') or {}).get('final_document_sha256')
    return None


@st.cache_data(scope='session', max_entries=4, show_spinner=False)
def _comparison_for_scope(scope, base, final, projects, report, raw_jd, policy, jd_hash, base_error, final_error):
    return build_comparison(base, final, projects, report, raw_jd, policy,
                            saved_jd_hash=jd_hash, base_error=base_error, final_error=final_error)


def render_saved_comparison(st, *, application_id, generation_id, generation, execution, decision,
                            baseline_report, raw_jd, native_score, repo_root, load_execution=False):
    key = f'phase9f_base_final_{application_id}_{generation_id}'
    panel = st.expander('Selected Base vs Final Tailored', expanded=False, key=key, on_change='rerun')
    if not panel.open:
        return
    with panel:
        if (not generation_id or generation.get('application_id') != application_id
                or generation.get('generation_id') != generation_id):
            st.info('The selected application has no matching saved fitting generation.')
            return
        if load_execution:
            from database.phase9f_tailoring_execution_manager import get_phase9f_tailoring_execution

            try:
                execution = get_phase9f_tailoring_execution(application_id, generation_id=generation_id)
            except (OSError, SQLiteError, ValueError):
                execution = None
            if not execution:
                st.info("The saved fitting execution is unavailable.")
                return
        fit = generation.get('fit_result') or {}
        settings = generation.get('generation_settings') or {}
        provenance = settings.get('phase9f_f_provenance') or {}
        binding = settings.get('phase9e_binding') or {}
        decision = decision or {}
        execution = execution or {}
        jd_hash = None
        if (provenance.get('exact_jd_identity_fingerprint')
                and provenance['exact_jd_identity_fingerprint'] == execution.get('exact_jd_identity_fingerprint')
                and provenance.get('execution_fingerprint') == execution.get('execution_fingerprint')
                and binding.get('decision_fingerprint') == decision.get('decision_fingerprint')
                and binding.get('starting_snapshot_fingerprint') ==
                (decision.get('starting_snapshot') or {}).get('starting_snapshot_fingerprint')):
            jd_hash = (provenance.get('exact_jd') or {}).get('raw_jd_sha256')
        base = final = base_hash = final_hash = None
        base_error = final_error = ''
        try:
            artifact = read_selected_base_artifact(application_id, generation_id, execution, decision, read_only=True)
            if ((fit.get('fitting_input_snapshot') or {}).get('source_artifact') or {}).get('sha256') != artifact['sha256']:
                raise ValueError('The fitted input does not identify this Selected Base DOCX.')
            base = read_base_projects(artifact, decision)
            base_hash = artifact['sha256']
        except (KeyError, OSError, SQLiteError, TypeError, ValueError) as exc:
            base_error = str(exc)
            st.info('Selected Base readback unavailable. ' + base_error)

        try:
            final, final_hash = read_fitted_projects(
                fit, application_id=application_id, generation_id=generation_id,
                repo_root=Path(repo_root), pinned_sha256=_saved_docx_pin(generation, native_score),
            )
        except (AttributeError, KeyError, OSError, SQLiteError, TypeError, ValueError) as exc:
            final_error = str(exc)
            st.info('Final Tailored readback unavailable. ' + final_error)

        policy = ''
        if raw_jd:
            from tailoring.job_match_ab_analysis import current_ab_identity

            try:
                policy = current_ab_identity(raw_jd).get('scoring_version')
            except (OSError, TypeError, ValueError):
                # Keep the verified wordings visible if scoring identity cannot be resolved.
                pass
        current = matching_fitted_projection(native_score, application_id=application_id,
            generation_id=generation_id, decision=decision, raw_jd=raw_jd,
            base_sha256=base_hash, final_sha256=final_hash)
        if current and current.get('scoring_version') != policy:
            current = None

        scope = (application_id, generation_id, base_hash, final_hash)
        try:
            baseline = {key: baseline_report.get(key) for key in ('raw_jd_text', 'stable_analysis')}
            from tailoring.b250c5a_jd_link_recovery import recover_projects
            projects, recovery_note = recover_projects(generation, execution, baseline, raw_jd, policy, jd_hash)
            if recovery_note:
                st.caption(recovery_note)
            comparison = _comparison_for_scope(scope, base, final, projects, baseline,
                                               raw_jd, policy, jd_hash, base_error, final_error)
        except ValueError as exc:
            _render_native_score(st, current)
            st.info(str(exc))
            return
        digest = sha256(str(scope).encode('utf-8')).hexdigest()[:24]
        render_comparison(st, comparison, current, key=key + '_' + digest)


def render_historical_comparison(st, *, application_id, decision, workspace,
                                 baseline_report, raw_jd, repo_root):
    """Display a saved fit for the same frozen decision while its policy is stale."""
    fingerprint = (decision or {}).get('decision_fingerprint')
    if not fingerprint:
        return
    versions = (workspace.get('loaded_generation'), workspace.get('application_approved_generation'),
                *workspace.get('browsable_versions', ()))
    for generation in versions:
        if (not generation or generation.get('application_id') != application_id
                or generation.get('phase9e_decision_fingerprint') != fingerprint
                or not generation.get('generation_id')
                or (generation.get('fit_result') or {}).get('fit_one_page') is not True):
            continue
        generation_id = generation['generation_id']
        st.markdown('### Résumé Changes & Selection Decisions')
        st.caption(f'Saved fitting generation {generation_id[:8]} · Read-only')
        render_saved_comparison(
            st, application_id=application_id, generation_id=generation_id, generation=generation,
            execution=None, decision=decision, baseline_report=baseline_report, raw_jd=raw_jd,
            native_score=None, repo_root=repo_root, load_execution=True,
        )
        return


def _fmt(points, *, signed=False):
    if points is None:
        return 'Unavailable'
    return format(points, '+.3f' if signed and points else '.3f')


def _requirement(rid, comparison, *, sign=''):
    req = comparison['catalog'][rid]
    importance = req['importance'].replace('_', ' ').title()
    return f"{req['text']} · {rid} · {importance} · {sign}{_fmt(comparison['weights'][rid])} pts"


def _changes(st, summary, comparison):
    gained, lost = summary['gained'], summary['lost']
    if gained is None:
        st.caption('Unique requirements gained and lost are unavailable until both totals can be verified.')
        return
    with st.popover(f'{len(gained)} gained · {len(lost)} lost unique requirements'):
        for label, ids, sign in (('Gained', gained, '+'), ('Lost', lost, '−')):
            st.markdown('**' + label + '**')
            if not ids:
                st.caption('None')
            for rid in ids:
                st.write(escape(_requirement(rid, comparison, sign=sign)))
    if any(clean(comparison['catalog'][rid]['importance']).casefold() in HARD for rid in lost):
        st.warning('Required/Core evidence lost. Check the lost requirements even when the total is unchanged.')


def _bullet_card(st, bullet, comparison):
    with st.container(border=True):
        st.caption(bullet['status'])
        st.markdown('**' + _fmt(bullet['points']) + (' pts**' if bullet['points'] is not None else '**'))
        st.markdown(f'<p style="overflow-wrap:anywhere">{escape(bullet["text"])}</p>', unsafe_allow_html=True)
        strengths = [escape(_requirement(rid, comparison)) for rid in sorted(bullet['ids'] or ())]
        if not strengths:
            strengths = ['Saved links unavailable.' if bullet['ids'] is None else 'No saved JD links for this wording.']
        render_strengths_limits(st, strengths, ['No assessed gaps recorded.'])
        if bullet['lineage']:
            st.caption('Recorded source wording')
            for text in bullet['lineage']:
                st.markdown(f'<p style="overflow-wrap:anywhere">{escape(text)}</p>', unsafe_allow_html=True)


def _render_native_score(st, current):
    st.markdown('#### Native whole-résumé Job Match')
    if current:
        render_base_to_fitted(st, current)
    else:
        st.caption('Current native verification unavailable')


def render_comparison(st, comparison, current, *, key):
    """Display inspection controls and the already verified native score."""
    _render_native_score(st, current)
    rows = comparison['projects']
    if not rows:
        st.caption('No verified project wording available for comparison.')
        return
    names = [row['project'] for row in rows]
    labels = {
        row['project']: f"{row['project']} — {PROJECT_PRESENCE[row['status']]}"
        for row in rows if row['status'] in PROJECT_PRESENCE
    }
    st.markdown('#### Inspect projects')
    selected = set(project_checkboxes(st, names, key=key, default=names[:1], actions=True, labels=labels))
    checked = [row for row in rows if row['project'] in selected]
    st.markdown('#### Selected projects — saved JD-link coverage points (not Job Match)')
    st.caption(f'{len(checked)} of {len(rows)} projects selected')
    if not checked:
        st.info('Select at least one project to compare.')
        return

    weights = comparison['weights']
    summary = coverage_summary(checked, weights)
    with st.container(horizontal=True, gap='medium'):
        st.metric('Selected Base points', _fmt(summary['base_points']))
        st.metric('Final Tailored points', _fmt(summary['final_points']))
        st.metric('Evidence points change', _fmt(summary['delta'], signed=True))
    _changes(st, summary, comparison)
    st.caption('Each requirement counts once per bullet, project or checked set. The weight is the highest validated '
               'saved weight for that requirement across all projects in the comparison.')
    for row in checked:
        summary = coverage_summary([row], weights)
        with st.container(border=True):
            st.markdown('#### ' + escape(row['project']))
            status = row['status']
            if status == 'Comparison unavailable':
                st.caption(status)
            else:
                presence = PROJECT_PRESENCE.get(status, 'Retained project')
                st.caption(f"{presence} · Project point change {_fmt(summary['delta'], signed=True)}")
            _changes(st, summary, comparison)
            for column, side, label in zip(st.columns(2), ('base', 'final'), ('Selected Base', 'Final Tailored')):
                with column:
                    item = row[side]
                    st.markdown('##### ' + label)
                    st.metric('Project total points', _fmt(item['points']))
                    if item['present'] is not None:
                        count = len(item['bullets'])
                        st.caption(f'{count} bullet' + ('s' if count != 1 else ''))
                    if item['present'] is False:
                        st.caption('Not in ' + label)
                    if item['reason']:
                        st.caption(escape(item['reason']))
                    for bullet in item['bullets']:
                        _bullet_card(st, bullet, comparison)

