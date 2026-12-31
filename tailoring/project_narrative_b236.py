"""Conservative project narrative candidates; native verification owns adoption."""
from copy import deepcopy
import re

VERSION = 'b236a-project-narrative-v2'
PROOF = 'b236_narrative_trials'
# Explicit same-stack lead/detail pattern, not names or application ids.
_LEAD = re.compile(r'^Built full-stack (?P<domain>[^.;]+?) workflows in a \d+-person team using (?P<stack>React and Supabase/PostgreSQL), connecting frontend (?P<features>[^.;]+?) with a secure database-backed service\.$')
_SETUP = re.compile(r'^Set up the React and Supabase project environment and connected the frontend to the PostgreSQL-backed service\.$')
_FEATURES = re.compile(r'^Built (?P<domain>[^.;]+?) workflows including (?P<features>[^.;]+?), giving users working frontend access to (?P<outcome>[^.;]+?)\.$')
_ANDROID_LEAD = re.compile(
    r'^Led (?:frontend|mobile) implementation for (?:an? |the )?(?:[^.;]+? )?'
    r'Android application using [^.;]+\.$', re.I,
)


def is_android_project_lead(text):
    return bool(_ANDROID_LEAD.fullmatch(text))
_ANDROID_DETAIL = re.compile(r"^Integrated team members['’] code into a working Android application, supporting collaboration across a \d+-person project, and implemented [^.;:]+\.$")


def ci_style_variant(text):
    # Only the already proven positive CI fusion grammar; retain all facts and clauses.
    from tailoring.optimizer_consolidation_b234 import _CI
    first, sep, rest = text.partition('; ')
    if sep and first.startswith('Built ') and _CI.fullmatch(first + '.') and rest.startswith('added automated unit tests, with CI running '):
        return 'Developed ' + text[6:]
    return None


def query_detail_wording(lead, setup, feature):
    a,b,c = _LEAD.fullmatch(lead),_SETUP.fullmatch(setup),_FEATURES.fullmatch(feature)
    if not (a and b and c and a['domain']==c['domain']):
        return None
    # Keep the exact overall integration witness and preserve setup + feature detail.
    return 'Set up the React and Supabase project environment and implemented ' + c['features'] + ', giving users working frontend access to ' + c['outcome'] + '.'


def quality(projects):
    """Quality tie-break from actual text, not scoring evidence."""
    lead_missing=overlap=repeated=0
    for row in projects.get('recommended_projects', []):
        ts=row.get('draft_bullets',[])
        if ts and any(_ANDROID_DETAIL.fullmatch(t) for t in ts) and not _ANDROID_LEAD.fullmatch(ts[0]):
            lead_missing+=1
        if ts and _LEAD.fullmatch(ts[0]):
            overlap+=sum(bool(_SETUP.fullmatch(t) or (_FEATURES.fullmatch(t) and _FEATURES.fullmatch(t)['domain']==_LEAD.fullmatch(ts[0])['domain'])) for t in ts[1:])
        repeated+=sum(a.startswith('Built ') and b.startswith('Built ') for a,b in zip(ts,ts[1:]))
    return (-lead_missing,-overlap,-repeated)


def reintroduced(projects):
    for row in projects.get('recommended_projects',[]):
        ts=row.get('draft_bullets',[])
        for rec in row.get(PROOF,[]):
            if rec.get('retained') in ts and (any(t in ts for t in rec.get('replaced',[]) if t!=rec['retained'])
                    or (rec.get('lead') and rec['lead'] not in ts)):
                return True
    return False


def propose(row, authorized, eligible, *, fuse=None, car=None, diagnostics=None):
    from tailoring.optimizer_consolidation_b234 import PROOF as FUSION_PROOF, _proof_valid, _metadata
    def record(reason, **details):
        if diagnostics is not None:
            diagnostics.append({'reason': reason, **details})
    metas=_metadata(row)
    if metas is None or not row['draft_bullets']:
        return []
    ts=row['draft_bullets']; out=[]
    def finish(candidate, kind, replaced, retained):
        for i,(text,meta) in enumerate(zip(candidate['draft_bullets'],candidate['bullet_evidence_priorities'])):
            meta.update(bullet_index=i,bullet_text=text)
        candidate['compact_bullets']=[]
        candidate['allocated_bullet_count']=len(candidate['draft_bullets'])
        candidate['protected_bullet_indexes']=[i for i,m in enumerate(candidate['bullet_evidence_priorities']) if m.get('protect_during_fitting') or m.get('protected_requirement_ids') or m.get('unique_required_core_count')]
        candidate[PROOF]=[*candidate.get(PROOF,[]),{'version':VERSION,'method':kind,'replaced':replaced,'retained':retained}]
        if _metadata(candidate) is not None and not reintroduced({'recommended_projects':[candidate]}):
            out.append((candidate,kind))
    # Style-only alternative to existing reproducible CI fusion. No new claims.
    for i,t in enumerate(ts):
        if not i or not ts[i-1].startswith('Built ') or metas[i].get('lead_first_policy_version'):
            continue
        styled=ci_style_variant(t)
        proof=next((r for r in row.get(FUSION_PROOF,[]) if r.get('retained')==t and _proof_valid(r,ts) and set(r.get('sources',[]))<=authorized),None)
        if styled and proof:
            cand=deepcopy(row);cand['draft_bullets'][i]=styled
            for rec in cand[FUSION_PROOF]:
                if rec==proof: rec['retained']=styled
            finish(cand,'vary_fused_opening_verb',[t],styled)
    # Lead remains unchanged. Merge the two technical details with existing metadata merger/CAR.
    if _LEAD.fullmatch(ts[0]) and ts[0] not in authorized:
        record('lead_source_not_authorized')
    if ts[0] in authorized:
        for i in range(1,len(ts)-1):
            j=i+1
            merged=query_detail_wording(ts[0],ts[i],ts[j])
            if not merged: continue
            if not {ts[i],ts[j]}<=authorized:
                record('detail_source_not_authorized'); continue
            if any(metas[k].get('lead_first_policy_version') or metas[k].get('fusion_source_count',1) not in (None,1) for k in (i,j)):
                record('detail_lead_or_prior_fusion_protected'); continue
            if car is None:
                from resume_builder.car_retention import evaluate_car_retention as car
            if fuse is None:
                from resume_builder.evidence_aware_fitting import fuse_project_bullets as fuse
            # The unchanged, authenticated lead contains the same connection
            # outcome. Check CAR on the entire affected narrative, not on an
            # isolated detail which intentionally omits the repeated clause.
            # Still require a concrete action/context in the new detail.
            detail_audit = car([ts[i],ts[j]], merged)
            project_audit = car([ts[0],ts[i],ts[j]], ts[0] + ' ' + merged)
            if not project_audit.get('preserves_minimum'):
                record('project_car_rejected', reasons=project_audit.get('reasons', [])); continue
            if not detail_audit.get('preserves_minimum'):
                # Only allow the known redundant connection result to move
                # to the unchanged lead. Other CAR losses remain blocking.
                reasons = set(detail_audit.get('reasons', []))
                if not reasons or not reasons <= {'candidate_lost_result_dimension','candidate_lost_too_many_result_signals'}:
                    record('detail_car_rejected', reasons=sorted(reasons)); continue
                if (set(detail_audit.get('source_result_cues', [])) - set(detail_audit.get('retained_result_cues', []))) != {'connect'}:
                    record('detail_result_not_represented'); continue
            cand=deepcopy(row);fuse(cand,first_index=i,second_index=j,merged_bullet=merged)
            if cand.get('draft_bullets')!=[*ts[:i],merged,*ts[j+1:]] or _metadata(cand) is None: continue
            m=cand['bullet_evidence_priorities'][i]
            if any(not (set(metas[i].get(k) or [])|set(metas[j].get(k) or []))<=set(m.get(k) or []) for k in ('supported_requirement_ids','protected_requirement_ids')): continue
            if any(metas[k].get('protect_during_fitting') or metas[k].get('unique_required_core_count') for k in (i,j)) and not m.get('protect_during_fitting'): continue
            finish(cand,'consolidate_lead_details',[ts[i],ts[j]],merged)
            if out and out[-1][0] is cand:
                cand[PROOF][-1].update(lead=ts[0], car_scope='unchanged_lead_and_details', detail_car=detail_audit, project_car=project_audit)
                record('constructed', method='consolidate_lead_details')
    # Restore literal source introduction, never synthesize ownership claims or overwrite fusion.
    if any(_ANDROID_DETAIL.fullmatch(t) for t in ts) and not any(_ANDROID_LEAD.fullmatch(t) for t in ts):
        for item in eligible:
            t=item.get('text','')
            if not item.get('sources') or not _ANDROID_LEAD.fullmatch(t): continue
            cand=deepcopy(row);cand['draft_bullets'].insert(0,t)
            cand['bullet_evidence_priorities'].insert(0,{**deepcopy(item.get('metadata') or {}),'protect_during_fitting':True})
            cand['evidence_records']=[*cand.get('evidence_records',[]),{'text':t,'source':'resume' if 'base' in item['sources'] else 'evidence_library','kind':'bullet'}]
            finish(cand,'restore_source_project_intro',[],t)
            break
    return out
