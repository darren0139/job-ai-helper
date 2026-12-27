"""Explicit compatibility review and recovery in the normal fitting workflow."""
import json
import streamlit as _streamlit


def render_unloaded_recovery(st, application_id, execution):
    """Expose recovery even when the Workspace has no current working draft."""
    from contextlib import closing
    from database import phase9f_tailoring_execution_manager as manager
    connection=manager._connect_read_only()
    if connection is None: return
    with closing(connection):
        rows=connection.execute('SELECT generation_id,generation_settings_json FROM application_tailoring_versions WHERE application_id=? ORDER BY created_at DESC',(int(application_id),)).fetchall()
    candidates=[]
    for row in rows:
        try:
            settings=json.loads(row['generation_settings_json'] or '{}')
            lifecycle=settings.get('phase9f_f_normal_lifecycle') or {}
            if lifecycle.get('generation_status')=='completed' and (lifecycle.get('provenance') or {}).get('execution_fingerprint')!=execution.get('execution_fingerprint'):
                candidates.append(str(row['generation_id']))
        except (ValueError,TypeError,AttributeError):
            continue
    if candidates:
        selected=st.selectbox('Historical draft for compatibility inspection',candidates,format_func=lambda value: value[:12],key=f'h2b_history_{application_id}')
        render_recovery(st,application_id,selected)


@_streamlit.fragment
def render_recovery(st, application_id, generation_id):
    from tailoring.phase9f_generation_recovery import review_recovery, recover_generation
    from tailoring.generation_controls_ui import restore_generation_to_session

    key=f'h2b_recovery_{application_id}_{generation_id}'
    with st.expander('Generation compatibility and recovery', expanded=True):
        st.caption('Inspect the current confirmed Base, JD, permitted evidence and saved draft before choosing recovery. No model call is needed for inspection or compatible recovery.')
        if st.button('Inspect generation compatibility',key=key+'_inspect'):
            st.session_state.pop(key,None)
            with st.spinner('Authenticating the historical and current contexts…'):
                st.session_state[key]=review_recovery(application_id,generation_id)
        report=st.session_state.get(key)
        if not report:
            return
        if report['eligible']:
            st.success('Compatible historical draft. Recovery creates a new current draft; fresh fitting and Phase 8 are required.')
        else:
            st.warning('Recovery unavailable. Review the differences and use the current confirmed Tailoring Base to generate Projects and Skills if recovery cannot be authenticated.')
        for reason in report.get('reasons',[]):
            st.write(reason)
        requirements=report.get('requirements') or {}
        if requirements.get('historical_count') is not None:
            st.write(f"Canonical requirements: {requirements['historical_count']} historical → {requirements['current_count']} current. {requirements['state'].replace('_',' ')}.")
        if report.get('registered_migration'):
            st.caption('Registered and authenticated JD policy migration. The original raw JD is preserved.')
        for row in report.get('fields',[]):
            if row['state']!='equal':
                st.write(f"{row['field']} · {row['state'].replace('_',' ')}")
        evidence=report.get('selected_evidence') or {}
        if evidence:
            st.write('Selected evidence: '+str([r['id'] for r in evidence['historical']])+' → '+str([r['id'] for r in evidence['current']]))
            st.caption('Permitted evidence pool: '+evidence['permitted_pool_mode'].replace('_',' '))
        grounding=report.get('grounding') or {}
        if grounding:
            st.write(f"Grounding: {grounding['verified_project_bullets']} achievements and {grounding['verified_skills']} Skills verified; {grounding['claim_review_required_count']} review risks.")
        st.caption(report.get('artifact_policy','Fresh native fitting and verification are required.'))
        st.download_button('Download compatibility report',json.dumps(report,ensure_ascii=False,indent=2,default=str),file_name=f'app_{application_id}_compatibility.json',mime='application/json',key=key+'_download')
        confirmation_key=key+'_confirm_'+str(report.get('review_fingerprint') or 'unavailable')
        confirmed=st.checkbox('I explicitly confirm recovery of the compatible historical draft',disabled=not report['eligible'],key=confirmation_key)
        if st.button('Recover compatible draft',type='primary',disabled=not (report['eligible'] and confirmed),key=key+'_recover'):
            try:
                with st.spinner('Recovering and binding the authenticated draft…'):
                    saved=recover_generation(application_id,generation_id,reviewed_fingerprint=report['review_fingerprint'],explicitly_confirmed=confirmed)
                restore_generation_to_session(application_id,saved)
                st.session_state[f'phase7_flash_{application_id}']='Authenticated draft recovered. Fresh Generate & Fit and automatic Phase 8 are required.'
                st.rerun()
            except Exception as error:
                st.error('Recovery failed: '+str(error))
