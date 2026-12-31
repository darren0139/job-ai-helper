"""Authenticated comparison of two immutable normal-generation contexts.

A recovery review never promotes historical fit or Phase 8 receipts. The current
D confirmation and the registered transition classifier remain the authorities.
"""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import sqlite3

from database.phase9f_session_revision import active_execution_row, confirmation_row
from tailoring.phase9f_policy_transition_v312b215c import (
    _canonical_rows, authenticate_execution, classify_transition, describe_requirement_changes,
)
from tailoring.phase9f_tailoring_execution import fingerprint_value, validate_minor_full_execution_scope

VERSION = 'b2550h-authenticated-normal-generation-recovery-v1'


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _snapshot(connection, application_id, execution_row):
    from database import application_blueprint_manager as bindings
    from database import phase9f_application_confirmation_manager as confirmations
    from database import phase9f_tailoring_execution_manager as manager

    _require(execution_row is not None, 'Frozen execution is unavailable')
    execution = manager._row_to_execution(execution_row)
    row = confirmation_row(connection, application_id, confirmation_id=execution['confirmation_id'])
    _require(row is not None, 'Frozen confirmation is unavailable')
    confirmation = confirmations._row_to_confirmation(row)
    decision = bindings._get_decision_with_connection(connection, execution['phase9e_decision_id'])
    _require(isinstance(decision, dict), 'Frozen Tailoring Base decision is unavailable')
    jd = decision.get('current_jd_snapshot') or {}
    scope = validate_minor_full_execution_scope(application_id=application_id, confirmation=confirmation,
                                                decision=decision, exact_jd=jd)
    authenticate_execution(execution, scope)
    return execution, confirmation, decision, jd


def _compare(field, historical, current, *, classification='substantive_input_change'):
    if historical is None or current is None:
        state = 'unknown'
    elif historical == current:
        state = 'equal'
    else:
        state = classification
    return {'field': field, 'state': state, 'historical': historical, 'current': current}


def _canonical_comparison(previous, active):
    """Missing rows/IDs are unknown, including a legacy empty ID placeholder."""
    for snapshot in (previous, active):
        rows = snapshot.get('canonical_requirements')
        ids = snapshot.get('canonical_requirement_ids')
        if not isinstance(rows, list) or not isinstance(ids, list) or not snapshot.get('canonical_requirement_fingerprint'):
            return {'state': 'unknown', 'reason': 'Canonical rows, identities or fingerprint unavailable'}
        if not rows:
            if ids or fingerprint_value([]) != snapshot['canonical_requirement_fingerprint']:
                return {'state': 'unknown', 'reason': 'Empty historical requirement metadata is not authenticated'}
        else:
            try:
                _canonical_rows(snapshot)
            except ValueError as error:
                return {'state': 'unknown', 'reason': str(error)}
    changes = describe_requirement_changes(previous, active) if previous['canonical_requirements'] and active['canonical_requirements'] else []
    def requirement_rows(snapshot):
        return [{k: row.get(k) for k in ('requirement_id','text','importance','atomic_focus','atomic_group_id',
                                         'group_weight_fraction','credential_policy','classification','score_eligible',
                                         'evidence_eligible','tailoring_eligible','source_section')} for row in snapshot['canonical_requirements']]
    return {'state': 'equal' if previous['canonical_requirements'] == active['canonical_requirements'] else 'different',
            'historical_count': len(previous['canonical_requirements']), 'current_count': len(active['canonical_requirements']),
            'added_ids': sorted(set(active['canonical_requirement_ids']) - set(previous['canonical_requirement_ids'])),
            'removed_ids': sorted(set(previous['canonical_requirement_ids']) - set(active['canonical_requirement_ids'])),
            'changes': changes, 'historical_rows': requirement_rows(previous), 'current_rows': requirement_rows(active)}


def _authenticated_payload(generation, execution):
    from resume_builder.fitting_provenance import (
        canonicalize_fitting_projects, canonicalize_fitting_skills, fitting_input_fingerprint,
    )
    from database import phase9f_tailoring_execution_manager as manager

    lifecycle = manager._normal_lifecycle_state(generation)
    projects, skills = generation.get('projects'), generation.get('skills')
    _require(manager._normal_generation_is_complete(generation) and isinstance(projects, dict) and isinstance(skills, dict),
             'Completed generated Projects and Skills are unavailable')
    if all((lifecycle.get('stages', {}).get(k) or {}).get('result_fingerprint') == fingerprint_value(v)
           for k, v in (('projects', projects), ('skills', skills))):
        return 'completed_stage_fingerprints'
    # Normal fitting can replace the original stage payload with the exact
    # fitter caller state. Authenticate that independently of artifact paths.
    fit = lifecycle.get('fit') or {}
    snapshot = fit.get('fitting_input_snapshot') or {}
    other = (generation.get('fit_result') or {}).get('fitting_input_snapshot')
    digest = snapshot.get('fitting_input_fingerprint')
    if (digest and snapshot == other and digest == fit.get('fitting_input_fingerprint') == fitting_input_fingerprint(snapshot)
            and all(snapshot.get('source_artifact', {}).get(k) == execution['source_artifact'].get(k)
                    for k in ('artifact_type', 'sha256', 'byte_size'))
            and snapshot.get('caller_input') == {'projects': canonicalize_fitting_projects(projects),
                                                'skills': canonicalize_fitting_skills(skills)}):
        return 'authenticated_fitting_caller_snapshot'
    raise ValueError('Historical generated content has no matching completed-stage or fitter-input fingerprint')


def _review(connection, application_id, generation_id):
    from database import phase9f_tailoring_execution_manager as manager
    from database import tailoring_generation_control as control
    from analysis_stability.stable_evidence_scoring import SCORING_VERSION
    from tailoring.phase8_claim_lineage import audit_claim_lineage_v2
    from tailoring.project_section_tailor import build_project_candidate_pool
    from tailoring.stable_tailoring_ranking import build_deterministic_skills_result

    report = {'version': VERSION, 'application_id': int(application_id), 'generation_id': str(generation_id),
              'eligible': False, 'fresh_fit_required': True, 'fields': [], 'reasons': []}
    current = _snapshot(connection, application_id, active_execution_row(connection, application_id))
    old = _snapshot(connection, application_id, active_execution_row(connection, application_id, generation_id=generation_id))
    now, _, decision, jd = current
    then, _, old_decision, old_jd = old
    rows = connection.execute(control._JOIN_SQL + ' WHERE versions.application_id=? AND versions.generation_id=?',
                              (int(application_id), str(generation_id))).fetchall()
    _require(len(rows) == 1, 'Historical generation is missing or ambiguous in this application')
    generation = control._generation_from_row(rows[0])
    _require(manager._normal_generation_matches_context(execution=then, generation=generation), 'Historical generation context is unauthenticated')
    _require(manager.is_phase9f_normal_lifecycle_execution(now) and manager.is_phase9f_normal_lifecycle_execution(then), 'Only normal lifecycle generations qualify')
    report['current_execution_fingerprint'] = now['execution_fingerprint']
    report['historical_execution_fingerprint'] = then['execution_fingerprint']
    report['fingerprints'] = manager.normal_generation_context_report(execution=now,generation=generation)['fields']
    fields = report['fields']
    for k in ('raw_text', 'raw_jd_sha256', 'canonical_jd_id', 'source_version_id', 'jd_profile', 'source_application_link'):
        # Do not include long personal texts/profiles in the review report.
        a,b = old_jd.get(k),jd.get(k)
        if k in ('raw_text','jd_profile'):
            a,b = (fingerprint_value(v) if v is not None else None for v in (a,b))
        fields.append(_compare('JD '+k,a,b))
    for k in ('source','frozen_content','source_artifact'):
        fields.append(_compare('Base '+k,then['semantic_identity'].get(k),now['semantic_identity'].get(k)))
    if now['source_type']=='base_resume':
        artifact_rows=connection.execute('SELECT sha256,byte_size,artifact_bytes FROM global_master_resume_artifacts WHERE master_version_id=? AND artifact_kind=?',
                                         (now['source_id'],'original')).fetchall()
        identity=now['source_artifact']
        authenticated=(len(artifact_rows)==1 and isinstance(artifact_rows[0]['artifact_bytes'],bytes)
                       and sha256(artifact_rows[0]['artifact_bytes']).hexdigest()==artifact_rows[0]['sha256']==identity['sha256']
                       and len(artifact_rows[0]['artifact_bytes'])==artifact_rows[0]['byte_size']==identity['byte_size'])
        report['base_artifact_authentication']='verified' if authenticated else 'unavailable_or_mismatched'
        if not authenticated:
            report['reasons'].append('Immutable Base DOCX bytes could not be authenticated')
    else:
        report['base_artifact_authentication']='requires_production_source_resolution'
    before,after = old_decision['starting_snapshot'],decision['starting_snapshot']
    for k in ('resume_text_snapshot','resume_profile_snapshot'):
        fields.append(_compare('Base '+k, fingerprint_value(before[k]) if k in before else None,
                               fingerprint_value(after[k]) if k in after else None))
    fields.append(_compare('Base starting snapshot metadata',then['starting_snapshot_fingerprint'],now['starting_snapshot_fingerprint'],classification='metadata_only'))
    report['requirements'] = _canonical_comparison(old_jd,jd)
    old_stable=(old_decision.get('effective_starting_comparison') or old_decision.get('comparison') or {}).get('stable_analysis_snapshot') or {}
    stable=(decision.get('effective_starting_comparison') or decision.get('comparison') or {}).get('stable_analysis_snapshot') or {}
    report['policies'] = {'historical_scoring':old_stable.get('scoring_version'),'current_scoring':stable.get('scoring_version'),
                          'historical_extraction':old_stable.get('jd_structure_inference_version'),'current_extraction':stable.get('jd_structure_inference_version')}
    migration_needed = report['requirements']['state'] != 'equal' or report['policies']['historical_scoring'] != report['policies']['current_scoring'] or report['policies']['historical_extraction'] != report['policies']['current_extraction']
    if report['requirements']['state']=='unknown':
        report['reasons'].append('Canonical requirement history is missing or unverifiable')
    elif migration_needed:
        try:
            report['registered_migration'] = classify_transition(decision={**old_decision,'scope_activation_status':'active','current_scope_status':'stale'},current_jd=jd,active_scorer=SCORING_VERSION)
            report['requirements']['state']='authenticated_registered_migration'
        except ValueError as error:
            report['reasons'].append('Policy migration cannot be authenticated: '+str(error))
    for k in ('confirmed_intensity',):
        fields.append(_compare(k,then.get(k),now.get(k)))
    old_scope,new_scope = then['section_scope'],now['section_scope']
    for execution,scope in ((then,old_scope),(now,new_scope)):
        selected=scope.get('selected_evidence')
        rows=execution['evidence_snapshot']['rows']
        if not isinstance(selected,list) or any(row not in rows for row in selected) or [row.get('id') for row in selected]!=scope.get('selected_evidence_ids'):
            report['reasons'].append('Selected evidence is not bound to the immutable evidence snapshot')
    for k in ('policy_version','phase9a_version','enabled_sections','projects_addressable','skills_addressable','addressability_mode'):
        fields.append(_compare('Scope '+k,old_scope.get(k),new_scope.get(k)))
    old_pool=manager._normal_generation_evidence_pool(execution=then)
    pool=manager._normal_generation_evidence_pool(execution=now)
    fields.append(_compare('Permitted evidence pool',old_pool['rows_fingerprint'],pool['rows_fingerprint']))
    fields.append(_compare('Frozen evidence snapshot',then['evidence_snapshot_fingerprint'],now['evidence_snapshot_fingerprint']))
    selected_class = 'diagnostic_selection_change' if old_pool['mode']==pool['mode']=='complete_frozen_snapshot' and old_pool['rows']==pool['rows'] else 'substantive_input_change'
    for k in ('positive_gain_projects_addressable','positive_gain_skills_addressable','opportunity_fingerprint'):
        fields.append(_compare('Scope '+k,old_scope.get(k),new_scope.get(k),classification=selected_class))
    fields.append(_compare('Selected evidence IDs',old_scope.get('selected_evidence_ids'),new_scope.get('selected_evidence_ids'),classification=selected_class))
    fields.append(_compare('Selected evidence content',old_scope.get('selected_evidence_fingerprint'),new_scope.get('selected_evidence_fingerprint'),classification=selected_class))
    report['selected_evidence'] = {'historical': [{'id':r.get('id'),'title':r.get('title'),'content_fingerprint':fingerprint_value(r)} for r in old_scope.get('selected_evidence',[])],
                                   'current': [{'id':r.get('id'),'title':r.get('title'),'content_fingerprint':fingerprint_value(r)} for r in new_scope.get('selected_evidence',[])],
                                   'permitted_pool_mode':pool['mode']}
    report['reasons'].extend(f"{field['field']}: {field['state']}" for field in fields if field['state'] in ('unknown','substantive_input_change'))
    if then['execution_fingerprint'] == now['execution_fingerprint']:
        report['reasons'].append('Generation is already bound to the current execution')
    try:
        report['payload_authority'] = _authenticated_payload(generation,then)
        profile=after['resume_profile_snapshot']
        inputs=generation.get('project_inputs') or {}
        _require(inputs.get('resume_projects')==profile.get('projects') and inputs.get('evidence_items')==pool['rows'], 'Historical generated inputs differ from permitted Base or evidence')
        candidates=build_project_candidate_pool(resume_profile=profile,evidence_items=pool['rows'])
        # Rebuild evidence and skill ranking from the permitted inputs, not
        # from unverified historical claim/ranking records.
        projects=deepcopy(generation['projects']); skills=deepcopy(generation['skills'])
        visible_projects={'recommended_projects':[{k:deepcopy(row[k]) for k in ('title','display_title','project_id','draft_bullets') if k in row} for row in projects['recommended_projects']]}
        visible_skills={'skill_lines':deepcopy(skills['skill_lines'])}
        ranked=build_deterministic_skills_result(raw_result=visible_skills,resume_profile=profile,evidence_items=pool['rows'],stable_analysis=stable,selected_projects_result=visible_projects)
        visible_skills['deterministic_skill_ranking']=ranked.get('deterministic_skill_ranking',[])
        from tailoring.combined_project_bullet_sources_v2_7 import source_bullet_records
        from tailoring.project_title_resolution_v1 import mutually_resolve_project
        # The ordinary lineage reader indexes evidence_records, whereas the
        # current candidate pool stores separate Base and Library bullet lists.
        # Resolve ownership before exposing those literal records to lineage.
        source_rows=[]
        for row in visible_projects['recommended_projects']:
            source, method=mutually_resolve_project(row,visible_projects['recommended_projects'],candidates)
            if source is not None:
                source_rows.append({**row,'evidence_records':source_bullet_records(source),'source_resolution':method})
        grounding=audit_claim_lineage_v2(profile,{'projects':visible_projects,'skills':visible_skills,'candidate_pool':source_rows})
        report['grounding']={'verified_project_bullets':grounding['verified_project_bullet_count'], 'verified_skills':grounding['verified_skill_count'], 'claim_review_required_count':grounding['claim_review_required_count'], 'project_risks':grounding['project_bullet_review_risks'],'skill_risks':grounding['skill_review_risks']}
        _require(grounding['claim_review_required_count']==0,'Generated achievements or Skills require source review')
        # Generation may have retained old requirement metadata. Refresh with
        # the authoritative current ranking before writing a new draft.
        from tailoring.technical_metadata_refresh_p3c2c2 import refresh_projects
        projects=refresh_projects(projects,stable)
        skills={**skills, **ranked, 'skill_lines':visible_skills['skill_lines']}
        skills.pop('adaptive_fit_selection',None)
        skills.pop('adaptive_fit_original_skill_ranking',None)
        skills.pop('adaptive_fit_full_pool_seed_lines',None)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        report['reasons'].append(str(error))
        projects=skills=candidates=None
    report['artifact_policy']='Fresh exact DOCX/PDF and Phase 8 verification required; historical artifacts and receipts are not recovery authority.'
    report['eligible']=not report['reasons']
    report['review_fingerprint']=fingerprint_value(report)
    return report, (current,generation,projects,skills,candidates,pool)


def inspect_recovery(connection, application_id, generation_id):
    try:
        return _review(connection,int(application_id),str(generation_id))[0]
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, sqlite3.Error) as error:
        return {'version':VERSION,'application_id':int(application_id),'generation_id':str(generation_id),
                'eligible':False,'fresh_fit_required':True,'reasons':[str(error)]}


def review_recovery(application_id,generation_id):
    from database import phase9f_tailoring_execution_manager as manager
    connection=manager._connect_read_only()
    if connection is None: raise ValueError('Application database unavailable')
    with closing(connection):
        connection.execute('BEGIN')
        report=inspect_recovery(connection,application_id,generation_id)
    if report['eligible']:
        try:
            execution=manager.get_phase9f_tailoring_execution(int(application_id))
            confirmation,decision,exact_jd,_,_=manager._load_execution_inputs(int(application_id))
            _require(execution['execution_fingerprint']==report['current_execution_fingerprint'],'Current execution changed; inspect again')
            validator=validate_minor_full_execution_scope
            if decision.get('scoring_policy_transition'):
                from tailoring.phase9f_policy_adoption_v312b215c2 import validate_execution_scope
                validator=validate_execution_scope
            scope=validator(application_id=int(application_id),confirmation=confirmation,decision=decision,exact_jd=exact_jd)
            authenticate_execution(execution,scope)
            manager._resolve_prepared_source_artifact(decision=decision,confirmation=confirmation,expected_identity=execution['source_artifact'])
        except (ValueError, TypeError, KeyError, OSError) as error:
            report['eligible']=False
            report['reasons'].append('Exact current source could not be resolved: '+str(error))
            report.pop('review_fingerprint',None)
    return report


def recover_generation(application_id, generation_id, *, reviewed_fingerprint, explicitly_confirmed, actor_label='Local user'):
    """Create one new normal draft under the current authenticated execution.

    Recheck under a single write transaction. A deterministic identifier makes
    retries idempotent without updating the historical row or its verification.
    """
    from database import phase9f_tailoring_execution_manager as manager
    from database import tailoring_generation_control as control
    from database import tailoring_version_manager as versions
    from tailoring.quality_cache_inspector_b2550f import generation_policy_identity
    from tailoring.project_section_tailor import estimate_project_section_length

    _require(explicitly_confirmed is True and isinstance(reviewed_fingerprint,str) and len(reviewed_fingerprint)==64,
             'Explicit confirmation of the reviewed compatibility report is required')
    application_id=int(application_id)
    current=manager.get_phase9f_tailoring_execution(application_id)
    _require(isinstance(current,dict),'Current execution unavailable')
    # The normal preparation authority recomputes current D/Phase 9E and
    # exact JD identity and authenticates the immutable source artifact bytes.
    prepared=manager.prepare_phase9f_tailoring_execution(application_id,
        frozen_evidence_snapshot=current['evidence_snapshot'], frozen_section_scope=current['section_scope'])
    _require(prepared['execution_fingerprint']==current['execution_fingerprint'],'Current frozen execution changed; inspect again')
    connection=manager._connect()
    try:
        connection.execute('BEGIN IMMEDIATE')
        report, material=_review(connection,application_id,generation_id)
        _require(report['eligible'],'; '.join(report['reasons']))
        _require(report['review_fingerprint']==reviewed_fingerprint,'Compatibility report changed; inspect again')
        (execution,confirmation,decision,jd),historical,projects,skills,candidates,pool=material
        _require(execution['execution_fingerprint']==prepared['execution_fingerprint'],'Current execution changed; inspect again')
        recovery_id=fingerprint_value({'version':VERSION,'application_id':application_id,'historical_generation_id':generation_id,
                                       'execution_fingerprint':execution['execution_fingerprint']})[:32]
        existing=connection.execute(control._JOIN_SQL+' WHERE versions.application_id=? AND versions.generation_id=?',(application_id,recovery_id)).fetchone()
        if existing is not None:
            saved=control._generation_from_row(existing)
            lineage=(saved.get('generation_settings') or {}).get('generation_recovery') or {}
            _require(lineage.get('review_fingerprint')==reviewed_fingerprint and manager._normal_generation_matches_context(execution=execution,generation=saved),
                     'Existing recovery identity is inconsistent')
            connection.commit()
            return saved
        old_lifecycle=manager._normal_lifecycle_state(historical)
        settings=manager._canonical_generation_settings(old_lifecycle.get('settings'))
        model=str(old_lifecycle.get('model') or '')
        fingerprint_settings,persisted_context=manager._normal_generation_identity_settings(execution=execution,prepared=prepared,settings=settings,model=model)
        lineage={'version':VERSION,'historical_generation_id':str(generation_id),
                 'historical_execution_fingerprint':report['historical_execution_fingerprint'],
                 'current_execution_fingerprint':report['current_execution_fingerprint'],
                 'review_fingerprint':reviewed_fingerprint,'payload_authority':report['payload_authority'],
                 'registered_migration':report.get('registered_migration'),'fresh_fit_required':True}
        input_fingerprint=fingerprint_value({'recovery':lineage,'projects':projects,'skills':skills})
        evidence_pool={k:deepcopy(pool[k]) for k in ('policy_version','mode','row_ids','rows_fingerprint')}
        inputs={'generation_input_fingerprint':input_fingerprint,'fingerprint_settings':fingerprint_settings,
                'persisted_context':persisted_context,'evidence_pool':evidence_pool}
        stored=manager._new_normal_generation_settings(execution=execution,settings=settings,model=model,inputs=inputs)
        stored['generation_recovery']=lineage
        stored['phase9f_f_evidence_pool']=evidence_pool
        lifecycle=stored['phase9f_f_normal_lifecycle']
        lifecycle['generation_status']='completed'
        lifecycle['quality_policy_identity']=generation_policy_identity()
        lifecycle['stages']={k:{'status':'completed','result_fingerprint':fingerprint_value(v),'recovery_from_generation_id':str(generation_id)} for k,v in (('projects',projects),('skills',skills))}
        content=manager._visible_resume_content_identity(prepared=prepared,projects=projects,skills=skills)
        lifecycle['content_identity']=content
        project_inputs={'resume_projects':deepcopy(prepared['baseline_report']['resume_profile']['projects']),'evidence_items':deepcopy(pool['rows'])}
        estimate=estimate_project_section_length(projects,max_projects=max(1,len(projects['recommended_projects'])),max_total_bullets=max(1,sum(len(row['draft_bullets']) for row in projects['recommended_projects'])))
        now=manager._now()
        # Both ordinary generation storage rows are inserted atomically. No
        # old draft or approval pointer is updated. A new fit creates its own
        # current receipt through the normal manager entry point.
        connection.execute('''INSERT INTO application_tailoring_versions
            (application_id,generation_id,persistence_version,candidate_pool_json,project_inputs_json,fit_estimate_json,projects_json,skills_json,generation_settings_json,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)''',(application_id,recovery_id,versions.TAILORING_PERSISTENCE_VERSION,
            *[versions._dump(v) for v in (candidates,project_inputs,estimate,projects,skills,stored)],now,now))
        connection.execute('''INSERT INTO application_tailoring_generation_meta
            (application_id,generation_id,phase7_version,input_fingerprint,generation_kind,status,parent_generation_id,restored_from_generation_id,base_content_fingerprint,content_fingerprint,content_changed,phase9e_decision_fingerprint,created_at,updated_at)
            VALUES (?,?,?,?,?,'draft',?,?,?,?,?,?,?,?)''',(application_id,recovery_id,control.PHASE7_PERSISTENCE_VERSION,input_fingerprint,
            manager.PHASE9F_F_NORMAL_GENERATION_KIND,str(generation_id),str(generation_id),content['base_content_fingerprint'],content['content_fingerprint'],int(content['content_changed']),execution['phase9e_decision_fingerprint'],now,now))
        manager._insert_event(connection,execution_id=execution['execution_id'],application_id=application_id,attempt_number=1,
            event_type='normal_generation_authenticated_recovery',status=execution['status'],current_stage='normal_application_generation',
            actor_label=actor_label,details={**lineage,'generation_id':recovery_id})
        saved=control._generation_from_row(connection.execute(control._JOIN_SQL+' WHERE versions.application_id=? AND versions.generation_id=?',(application_id,recovery_id)).fetchone())
        connection.commit()
        versions.invalidate_generation_views()
        return saved
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
