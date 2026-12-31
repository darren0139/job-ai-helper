"""Read-only UI for the B2.39a inventory. No approval or mutation actions."""
from contextlib import closing
from pathlib import Path
from datetime import datetime, timezone
import json
import sqlite3

from tailoring.evidence_redundancy_audit_b239a import audit_projects, library_project_rows, read_fitted_projects


def audit_saved_generation(application_id, generation_id, repo_root):
    from database import phase9f_tailoring_execution_manager as manager
    from database import tailoring_generation_control as control
    from database.user_profile_manager import get_all_evidence_items_for_snapshot
    from tailoring.project_section_tailor import _evidence_item_to_candidate
    from tailoring.phase9f_final_evidence_comparison_v2_4 import _docx_path
    # The ordinary generation getter initializes schema. Use its existing SQL
    # and deserializer on the manager's read-only connection instead.
    con=manager._connect_read_only()
    if con is None: raise ValueError('Application database unavailable')
    with closing(con):
        rows=con.execute(control._JOIN_SQL+' WHERE versions.application_id=? AND versions.generation_id=?',
                         (int(application_id),str(generation_id))).fetchall()
        if len(rows)!=1: raise ValueError('Exact saved generation unavailable or ambiguous')
        generation=control._generation_from_row(rows[0])
    execution=manager.get_phase9f_tailoring_execution(int(application_id),generation_id=str(generation_id))
    if not execution or not execution.get('execution_fingerprint') or not manager._normal_generation_matches_context(execution=execution,generation=generation):
        raise ValueError('Saved generation does not match its frozen execution')
    fit=generation.get('fit_result') or {}
    fitted=[]; digest=None; artifact_error=None
    try:
        if fit.get('generation_id')!=generation_id: raise ValueError('Saved fit generation mismatch')
        path,error=_docx_path(fit,Path(repo_root),int(application_id))
        if error or path is None: raise ValueError(error or 'Saved DOCX missing')
        fitted,digest=read_fitted_projects(fit,path.read_bytes())
    except (ValueError, OSError) as exc:
        artifact_error=str(exc)
    inputs=generation.get('project_inputs') or {}
    base=inputs.get('resume_projects')
    if not isinstance(base,list): raise ValueError('Saved frozen Base project profile missing')
    frozen_pool=manager._normal_generation_evidence_pool(execution=execution)
    frozen=frozen_pool['rows']
    # Compare persisted generation inputs with the frozen authority, rather
    # than silently swapping the current Library into historical evidence.
    if inputs.get('evidence_items')!=frozen: raise ValueError('Saved generation evidence differs from frozen execution')
    from database.phase9f_session_revision import active_execution_row
    from tailoring.phase9f_generation_recovery import _snapshot, _authenticated_payload
    with closing(manager._connect_read_only()) as con:
        _, _, decision, _ = _snapshot(con, int(application_id), active_execution_row(con,int(application_id),generation_id=str(generation_id)))
    if base != decision['starting_snapshot']['resume_profile_snapshot'].get('projects'):
        raise ValueError('Saved Base projects differ from the authenticated historical decision')
    generated=None; draft_error=None
    try:
        draft_authority=_authenticated_payload(generation,execution)
        from tailoring.project_title_resolution_v1 import full_title
        generated=[{'title':full_title(row),'project_id':row.get('project_id'),'bullets':row['draft_bullets']}
                   for row in generation['projects']['recommended_projects']]
    except (ValueError,TypeError,KeyError) as exc:
        draft_authority=None; draft_error=str(exc)
    live=get_all_evidence_items_for_snapshot(read_only=True)
    if not isinstance(live,list): raise ValueError('Current Library unavailable')
    metadata={'application_id':int(application_id),'generation_id':str(generation_id),'docx_sha256':digest, 'fitted_available':artifact_error is None, 'artifact_error':artifact_error,
              'generated_draft_authority':draft_authority,'generated_draft_error':draft_error,
              'optimizer_decisions_available':bool(fit.get('attempts')),
              'base_basis':'saved_frozen_project_profile_not_original_docx_readback',
              'frozen_pool_mode':frozen_pool['mode'],'frozen_pool_fingerprint':frozen_pool['rows_fingerprint'],
              'frozen_library_rows':len(frozen),'live_library_rows':len(live),
              'audited_at_utc':datetime.now(timezone.utc).isoformat(),
              'scope':'project_bullets_only; other Library categories are counted, not audited',
              'limitations':['Pair and role signals require review; they do not prove equivalent claims or native evidence loss.',
                             'The current live Library is not authorized for the saved frozen session.',
                             'Base inventory is the saved source profile, not a new authentication of the original DOCX.']}
    return audit_projects(base=base,frozen=library_project_rows(frozen,_evidence_item_to_candidate),
                          live=library_project_rows(live,_evidence_item_to_candidate),fitted=fitted,generated=generated,metadata=metadata)


def render_redundancy_audit(st, *, application_id, fit_result, repo_root, generation_id=None):
    gid=str(generation_id or (fit_result or {}).get('generation_id') or '')
    if not gid: return
    key=f'b239a_audit_{application_id}_{gid}'
    with st.expander('Project evidence redundancy audit — Base, Library and fitted résumé',expanded=True):
        st.caption('Read-only audit of all project bullets in the saved Base profile, frozen evidence pool, current Library and actual fitted DOCX. No automatic removal, score change, paid call or snapshot refresh.')
        if st.button('Run / refresh project redundancy audit',key=key+'_run'):
            st.session_state.pop(key,None)
            try:
                st.session_state[key]=audit_saved_generation(application_id,gid,repo_root)
            except Exception as exc:
                # Optional inspection must not break fitting, and a failed
                # refresh must never show the old report as current.
                st.warning('Audit unavailable: '+type(exc).__name__+': '+str(exc))
        report=st.session_state.get(key)
        if not report:return
        st.caption('Saved inspection at '+report['metadata']['audited_at_utc']+' · refresh to check current Library edits.')
        if not report['metadata'].get('fitted_available', True):
            st.warning('Source and available draft audit; fitted content unavailable: '+str(report['metadata']['artifact_error']))
        if report['metadata'].get('generated_draft_authority'):
            st.caption('Generated draft redundancy available from authenticated saved content.')
        else:
            st.warning('Generated draft unavailable: '+str(report['metadata'].get('generated_draft_error')))
        st.caption('Optimizer decision diagnostics '+('recorded; no fitted attribution without authenticated readback.' if report['metadata'].get('optimizer_decisions_available') else 'not recorded.'))
        st.write(report['inventory'])
        st.caption(f"{report['pair_comparisons']} within-project pairs screened. Possible overlaps are review hints, not deletion recommendations.")
        if report['identity_notes']: st.warning('Some project identities could not be uniquely joined. See JSON for details; no fuzzy merges were made.')
        for project in report['projects']:
            st.markdown('**'+project['project']+'**')
            by_id={b['id']:b for b in project['bullets']}
            for finding in project['fitted_findings']:
                st.write(finding['kind'].replace('_',' ').capitalize())
                for i in finding['bullet_ids']: st.caption(by_id[i]['text'])
            for item in project['unprinted_source_review']:
                b=by_id[item['source_id']]
                st.caption('Unprinted source to review ('+b['origin']+'): '+b['text'])
            if project['library_identity_changed']: st.warning('Current and frozen Library row identities differ; no authority transfer.')
            for i in project['live_only_wording_ids']:
                st.caption('Current Library only — not in frozen pool: '+by_id[i]['text'])
            if report['metadata'].get('fitted_available', True) and not project['fitted_findings']: st.caption('No fitted overlap or ordering hints detected by this audit; not proof of no redundancy.')
            st.caption(str(sum(p['scope']!='printed_pair' for p in project['pair_findings']))+' source-pair references or review hints; full wording and distinct terms in JSON.')
        st.download_button('Download complete redundancy audit JSON',data=json.dumps(report,ensure_ascii=False,indent=2),
                           file_name=f'app_{application_id}_b239a_{gid[:8]}.json',mime='application/json',key=key+'_download')
