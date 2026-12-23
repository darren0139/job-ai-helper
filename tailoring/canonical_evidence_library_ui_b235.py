"""Explicit library promotion and reversible audit UI; no auto-approval."""
from contextlib import nullcontext
from pathlib import Path
import sqlite3


def render_promotion(st, *, generation, execution, verification, embedded=False):
    from tailoring.optimizer_consolidation_b234 import PROOF
    if not any(p.get(PROOF) for p in generation.get('fit_result',{}).get('tailored_projects_used',{}).get('recommended_projects',[])):
        return
    from database.canonical_evidence_library_b235 import preview_generation, promote_generation
    from database.tailoring_verification_manager import get_latest_tailoring_verification
    from database.tailoring_generation_control import get_tailoring_generation
    from database.phase9f_tailoring_execution_manager import get_phase9f_tailoring_execution, Phase9FFExecutionError
    app, gid = generation['application_id'], generation['generation_id']
    with (nullcontext() if embedded else st.expander('Reusable consolidated Evidence Library bullets', expanded=True)):
        st.caption('Preserve original sources. Promotion is separate from résumé approval and affects future evidence snapshots only.')
        from tailoring.phase8_auto_verification import phase8_verification_is_current
        if (not execution or not verification or verification.get('approval_ready') is not True
                or not phase8_verification_is_current(verification, generation)):
            st.info('An exact current approval-ready Phase 8 receipt is required. After verification below, refresh this panel.')
            if st.button('Refresh Library reuse status', key=f'b236_refresh_{app}_{gid}'):
                st.rerun()
            return
        # Deliberately opt in to the source recheck instead of parsing the Base on every rerun.
        key = f'b235_preview_{app}_{gid}'
        if st.button('Check verified consolidations for Library reuse',key=key):
            st.session_state[key+'_show'] = True
        if not st.session_state.get(key+'_show'):
            return
        try:
            plans, held = preview_generation(generation=generation,execution=execution,verification=verification,repo_root=Path.cwd())
            for plan in plans:
                st.markdown('**'+plan['project']+'**')
                st.write(plan['canonical'])
                st.caption('Already in Library' if plan['already_present'] else f"Ready to append to Library entry {plan['library_id']}; original alternatives retained.")
            for item in held:
                st.warning(item['project']+': '+item['reason'])
            if not plans:
                st.info('No authenticated consolidation is available to promote.')
            elif any(not p['already_present'] for p in plans) and st.button('Save all eligible consolidated bullets to Evidence Library',key=key+'_save'):
                current_generation = get_tailoring_generation(app,gid)
                current_execution = get_phase9f_tailoring_execution(app,generation_id=gid)
                current_receipt = get_latest_tailoring_verification(app,gid,read_only=True)
                if not current_generation or not current_receipt:
                    raise ValueError('Saved generation or receipt missing.')
                result, held = promote_generation(generation=current_generation,execution=current_execution,verification=current_receipt,repo_root=Path.cwd())
                for item in result:
                    st.success(item['project']+': '+item['status'])
                for item in held:
                    st.warning(item['project']+': '+item['reason'])
        except (ValueError,KeyError,TypeError,OSError,sqlite3.Error,Phase9FFExecutionError) as exc:
            st.warning('Library promotion withheld: '+str(exc))


def render_active_fit_promotion(st, *, application_id, fit_result):
    if not isinstance(fit_result, dict) or not fit_result.get('generation_id'):
        return
    from tailoring.optimizer_consolidation_b234 import PROOF
    if not any(p.get(PROOF) for p in (fit_result.get('tailored_projects_used') or {}).get('recommended_projects', [])):
        return
    from database.tailoring_generation_control import get_tailoring_generation
    from database.tailoring_verification_manager import get_latest_tailoring_verification
    from database.phase9f_tailoring_execution_manager import get_phase9f_tailoring_execution, Phase9FFExecutionError
    gid = fit_result['generation_id']
    panel = st.expander("Reusable consolidated Evidence Library bullets", expanded=False,
                        key=f"library_reuse_{application_id}_{gid}", on_change="rerun")
    if not panel.open:
        return
    with panel:
        try:
            generation = get_tailoring_generation(application_id, gid)
            if not generation or generation.get('generation_id') != gid:
                return
            execution = get_phase9f_tailoring_execution(application_id, generation_id=gid)
            verification = get_latest_tailoring_verification(application_id, gid, read_only=True)
            render_promotion(st, generation=generation, execution=execution, verification=verification, embedded=True)
        except (ValueError, KeyError, TypeError, OSError, sqlite3.Error, Phase9FFExecutionError) as exc:
            st.warning('Library reuse unavailable: ' + str(exc))


def render_history(st):
    from database.user_profile_manager import DB_PATH
    from database.canonical_evidence_library_b235 import list_promotions, revoke
    with st.expander('Canonical achievements — consolidated Library wording',expanded=False):
        st.caption('Source alternatives remain available for different JDs. Revoke restores the previous Library description only if no later edit would be overwritten. Existing application snapshots remain unchanged.')
        try:
            records = list_promotions(DB_PATH)
            if not records: st.caption('No consolidated bullets promoted yet.')
            for row in records:
                info=row['record']
                st.markdown('**'+info['project']+'** · '+row['status'])
                st.write(info['canonical'])
                st.caption('Source generation '+str(info['generation_id'])[:8]+' · Library entry '+str(info['library_id']))
                for alternative in info.get('related_alternatives',[]): st.caption('Related alternative: '+alternative)
                if row['status']=='active' and st.button('Revoke this promotion',key='b235_revoke_'+row['id']):
                    revoke(DB_PATH,row['id']); st.rerun()
        except (ValueError,KeyError,TypeError,OSError,sqlite3.Error) as exc:
            st.warning('Consolidation history unavailable: '+str(exc))
