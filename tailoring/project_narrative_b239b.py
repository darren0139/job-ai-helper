"""B2.39b active, conservative project narrative candidates.

Audit signals are retrieval/quality hints, never proof of equivalent claims.
Use exact eligible sources, existing proven fusions and bounded style edits.
No live Library reads, model calls, scoring authority or in-place mutation.
"""
from collections import Counter
from copy import deepcopy
from itertools import combinations
from functools import lru_cache
import re

from tailoring.evidence_redundancy_audit_b239a import first_verb, terms, GENERIC
from tailoring.phase9f_bullet_redundancy import same_achievement, group_coverage_relationship, _rest_delivery
from tailoring.claim_observations_b250a import is_broad_summary
from tailoring.canonical_achievement_b235 import canonical_covers
from tailoring.optimizer_consolidation_b234 import (
    PROOF as FUSION_PROOF, _metadata, _proof_valid, candidate_wording,
    propose_project_consolidations, compact_ci_wording,
)
from tailoring.project_narrative_b236 import PROOF as NARRATIVE_PROOF, VERSION as NARRATIVE_VERSION, propose as propose_prior_narrative, _LEAD as _INTEGRATION_LEAD, _SETUP as _INTEGRATION_SETUP, _FEATURES as _INTEGRATION_FEATURES, query_detail_wording

VERSION = 'b239b-general-project-narrative-v2-b254e-group-summary'
PROOF = 'b239b_narrative_trials'
# A project-level object must be the direct object, not a platform mentioned
# after a component, feature, tool, or data-access action. Prefer abstention.
_LEAD = re.compile(r'^(?:Built|Developed|Created|Designed|Engineered) (?:an? |the )?[^,.;]{0,85}?\b(?:application|app|platform|assistant|game|simulation)\b(?=\s*(?:for\b|using\b|with\b|in\b|that\b|to\b|,|\.|$))', re.I)
_LEAD_SCOPE = re.compile(r'^Led (?:frontend|backend|full.stack|software) (?:development|implementation) (?:for|of) (?:an? |the )?[^,.;]{1,90}\b(?:application|app|platform|game|simulation)\b', re.I)
_WORKFLOW_LEAD = re.compile(r'^(?:Built|Developed|Created) full.stack [^,.;]{1,60} workflows\b', re.I)
_COMPONENT = re.compile(r'\b(?:asset manager|(?:data|database|api) access|session(?:s)?|unit tests?|regression|audit tooling|pipeline|component|module|feature(?:s)?|sliders?|image.attachment|screen(?:s)?|authentication|login|environment|integration|service|query|polic(?:y|ies)|script(?:s)?|dashboard widget)\b', re.I)
# Only an explicit trailing distribution-context clause may be trimmed, and
# only when the identical channel is independently stated by a retained bullet.
_PUBLICATION = re.compile(r'(?P<clause>\s+for (?:an? |the )?(?:mobile |desktop |web )?(?:game|application|app) (?:published|released|distributed|launched) (?:on|via|through) (?P<channel>[A-Za-z0-9][A-Za-z0-9 .&+_-]{1,40}))\.$', re.I)
_CHANNEL = re.compile(r'\b(?:published|released|distributed|launched) (?:on|via|through) (?P<channel>[A-Za-z0-9][A-Za-z0-9 .&+_-]{1,40})\.$', re.I)
# Small, action-equivalent replacements only; never vary leadership or support verbs.
_STYLE = {'built': ('Developed', 'Created'), 'developed': ('Built', 'Created'),
          'created': ('Developed', 'Built')}


def role(text):
    if _LEAD_SCOPE.match(text) or _WORKFLOW_LEAD.match(text):
        return 'introduction'
    match = _LEAD.match(text)
    if match and not _COMPONENT.search(match.group(0)):
        return 'introduction'
    if first_verb(text) in GENERIC:
        # Generic verbs are not always vague; named technical objects veto.
        if not re.search(r'\b(?:[A-Z][A-Z0-9+]{1,}|[A-Z][a-z]+[A-Z][A-Za-z]+|\w+\.\w+)\b', text):
            return 'broad'
    return 'detail'


def channel(text):
    m = _CHANNEL.search(text)
    return m['channel'].strip().casefold() if m else None


def _repeat_verbs(texts):
    count = Counter(first_verb(t) for t in texts if first_verb(t))
    return sum(n-1 for n in count.values() if n > 1)


# Literal shared-clause grammar: keep every distinct assertion verbatim.
# No synonym inference, numeric reconciliation or negation/qualification edits.
_ADDITION = re.compile(r' and (?P<action>implemented|added|configured|integrated|created|developed|wrote|built|designed) (?P<object>[^.;:]+)\.$', re.I)
_UNCERTAIN = re.compile(r'\b(?:not|never|without|instead|only|except|replaced|removed|before|after|rather than|if|unless)\b', re.I)


def _equivalent_fusion_prefix(a, b):
    """Only existing closed REST claims or literal style-verb variants.

    Do not infer shared work from common terms, or combine distinct contexts.
    """
    if a == b:
        return True
    if any(re.search(r"[;:,.]|\band\b|\bor\b", t, re.I) for t in (a, b)):
        return False
    left, right = a.split(maxsplit=1), b.split(maxsplit=1)
    if (len(left) == len(right) == 2 and left[0].casefold() in _STYLE
            and right[0].casefold() in _STYLE and left[1] == right[1]):
        return True
    rest = _rest_delivery(a)
    return bool(rest and rest == _rest_delivery(b))


def literal_fusion(a,b):
    if a == b or _UNCERTAIN.search(a+' '+b): return None
    x,y = _ADDITION.search(a), _ADDITION.search(b)
    if not x or not y: return None
    prefix = a[:x.start()]
    if not _equivalent_fusion_prefix(prefix, b[:y.start()]) or len(prefix.split()) < 5 or first_verb(prefix) not in {'built','developed','created','designed','implemented','configured','integrated','engineered'}:
        return None
    if any(re.search(r'\band\b',m['object'],re.I) for m in (x,y)): return None
    if not terms(x['object']) or not terms(y['object']) or terms(x['object']) & terms(y['object']): return None
    # Disjoint added objects and identical first assertion; retain both
    # additional actions, never merge conflicting alternate outcomes.
    merged = a[:-1]+'; '+y['action'].lower()+' '+y['object']+'.'
    return merged if len(merged)+8 <= len(a)+len(b) and len(merged.split())<=65 else None


def literal_credit(projects):
    total=0
    for row in projects.get('recommended_projects',[]):
        ts=row.get('draft_bullets',[])
        valid=set()
        for p in row.get(PROOF,[]):
            src=p.get('replaced',[]);ret=p.get('retained')
            if (p.get('version')==VERSION and p.get('method')=='literal_shared_clause_fusion'
                    and len(src)==2 and all(isinstance(t,str) for t in src) and ret in ts
                    and not any(t in ts for t in src) and literal_fusion(*src)==ret):
                valid.add(tuple(src))
        total+=len(valid)
    return total


def visible_literal_fusion_sources(before, after):
    """Exact two-visible-source consolidation for bounded reinvestment only."""
    old = before.get('draft_bullets', [])
    new = after.get('draft_bullets', [])
    for proof in after.get(PROOF, []):
        src = proof.get('replaced', [])
        retained = proof.get('retained')
        if (proof.get('version') != VERSION or proof.get('method') != 'literal_shared_clause_fusion'
                or len(src) != 2 or not all(isinstance(t, str) for t in src)
                or src[0] == src[1] or not all(old.count(t) == 1 for t in src)
                or any(t in new for t in src) or new.count(retained) != 1
                or not (proof.get('car_retention') or {}).get('preserves_minimum')
                or literal_fusion(*src) != retained):
            continue
        expected = [retained if t == src[0] else t for t in old if t != src[1]]
        if expected == new:
            return tuple(src)
    return ()


def compact_integration_wording(lead, setup, feature):
    rich = query_detail_wording(lead,setup,feature)
    if not rich: return None
    # The exact lead names the stack. Keep environment setup, features and
    # outcome in the detail, removing only repeated stack/wordy phrasing.
    return rich.replace('Set up the React and Supabase project environment', 'Set up the project environment', 1)


def compact_feature_wording(lead, setup, feature):
    # A source substitution, not a claim that setup and implementation are
    # equivalent. The setup claim is deliberately omitted from this option.
    if not query_detail_wording(lead,setup,feature): return None
    m=_INTEGRATION_FEATURES.fullmatch(feature)
    if not m or _UNCERTAIN.search(feature): return None
    return 'Implemented '+m['features']+' for the '+m['domain']+' frontend.'


_ENGINE_BROAD = re.compile(r'^Contributed to engine-level systems and gameplay feature support in an? (?P<n>[2-9]|[1-9][0-9])-person team project\.$', re.I)
_ENGINE_ASSET = re.compile(r'^Built an? [^.;]+ asset manager (?:for a custom game engine|that centralised engine asset loading)[^.;]*\.$', re.I)
_ENGINE_AUDIO = re.compile(r'^Integrated (?P<tech>[^,.;]+) into gameplay systems, supporting (?P<outcome>[^,.;]+) in (?P<article>an?) (?P<n>[2-9]|[1-9][0-9]|two|three|four|five|six|seven|eight|nine|ten)-person engine project\.$', re.I)
_NUMBERS = dict(zip(('two','three','four','five','six','seven','eight','nine','ten'),map(str,range(2,11))))


def compact_engine_team(broad, asset, audio):
    b,a,c = _ENGINE_BROAD.fullmatch(broad), _ENGINE_ASSET.fullmatch(asset), _ENGINE_AUDIO.fullmatch(audio)
    if not (b and a and c) or _UNCERTAIN.search(broad+' '+asset+' '+audio) or b['n'] != _NUMBERS.get(c['n'].casefold(), c['n']): return None
    # Preserve team membership explicitly, not an invented leadership claim.
    return 'Integrated '+c['tech']+' into gameplay systems in '+c['article']+' '+c['n']+'-person engine team, supporting '+c['outcome']+'.'


def _integration_overlap(a,b):
    # Same explicit, previously supported lead/setup grammar. Shared stack
    # names alone are not evidence of a repeated activity.
    return bool((_INTEGRATION_LEAD.fullmatch(a) and _INTEGRATION_SETUP.fullmatch(b))
                or (_INTEGRATION_LEAD.fullmatch(b) and _INTEGRATION_SETUP.fullmatch(a)))


def _pairs(texts):
    # Direct, reproducible relationships only. Partial overlap is not
    # equivalence: penalize duplicated clauses, never delete unique facts.
    return [(a,b) for a,b in combinations(texts,2)
            if a == b or same_achievement(a,b) or canonical_covers(a,b) or canonical_covers(b,a)
            or candidate_wording(a,b) or literal_fusion(a,b) or _integration_overlap(a,b)]


@lru_cache(maxsize=4096)
def _text_quality(ts):
    roles = [role(t) for t in ts]
    misplaced = int('introduction' in roles and roles[0] != 'introduction')
    broad = roles.count('broad') if 'detail' in roles else max(0, roles.count('broad')-1)
    channels = Counter(c for t in ts if (c := channel(t)))
    detail = len({term for t,r in zip(ts,roles) if r == 'detail' for term in terms(t)})
    return (-len(_pairs(ts)), -misplaced, -broad, -sum(n-1 for n in channels.values()), -_repeat_verbs(ts), detail)


def overlap_regression(before, after):
    # Compare by exact project identity, not total counts that could hide a
    # new overlap in another project. Never infer equivalence across projects.
    from tailoring.project_title_resolution_v1 import full_title
    left = {full_title(r): _text_quality(tuple(r.get('draft_bullets', [])))[0]
            for r in before.get('recommended_projects', [])}
    return any(_text_quality(tuple(r.get('draft_bullets', [])))[0] < left.get(full_title(r), 0)
               for r in after.get('recommended_projects', []))


def quality_priority(before, candidate):
    old, new = quality(before), quality(candidate['projects'])
    cost = candidate['layout_line_estimate_delta']
    improvement = new[:5] > old[:5]
    narrative = bool(candidate.get('b239b_method') or candidate.get('b234_consolidation') or candidate.get('narrative_method') or candidate.get('strategy') == 'remove_canonical_redundancy')
    # Consolidations that free space before expanding unprinted evidence.
    if narrative and new[0] > old[0] and cost <= 0:
        bucket = 0
    elif narrative and improvement and cost <= 0:
        bucket = 1
    elif narrative and cost <= 0:
        bucket = 2
    elif narrative:
        bucket = 3
    else:
        bucket = 4
    compact = candidate.get("b239b_method", "").startswith("compact_")
    return (bucket, *(-v for v in new[:5]), max(0, cost), int(not compact), cost)



def quality(projects):
    """Lexicographic quality from printed text; never count audit warnings as duplicates."""
    metrics = [0]*6
    for row in projects.get('recommended_projects', []):
        for i, value in enumerate(_text_quality(tuple(row.get('draft_bullets', [])))):
            metrics[i] += value
        from tailoring.heading_context_b250bc3 import repeated_count
        metrics[3] -= repeated_count(row)
    return tuple(metrics)


def _quality(row):
    return quality({'recommended_projects':[row]})


def _prior_owned(row, text):
    # Do not rewrite or replace an existing proof's retained text or witnesses.
    for key in (FUSION_PROOF, NARRATIVE_PROOF, PROOF):
        for p in row.get(key, []):
            if text == p.get('retained') or text == p.get('lead') or text == p.get('witness'):
                return True
    return False


def _record_source(row,item):
    record = {'text':item['text'], 'source':'resume' if 'base' in item['sources'] else 'evidence_library', 'kind':'bullet'}
    records = row.setdefault('evidence_records', [])
    if record not in records: records.append(record)


def _remap(row, texts, meta):
    out = deepcopy(row)
    out['draft_bullets'] = list(texts)
    out['bullet_evidence_priorities'] = [{**deepcopy(meta[t]), 'bullet_text':t,'bullet_index':i} for i,t in enumerate(texts)]
    out['protected_bullet_indexes'] = [i for i,m in enumerate(out['bullet_evidence_priorities']) if m.get('protect_during_fitting') or m.get('protected_requirement_ids') or m.get('unique_required_core_count')]
    out['allocated_bullet_count'] = len(texts)
    out['compact_bullets'] = []
    return out


def _protected_rewrite(m):
    return bool(m.get('lead_first_policy_version') or m.get('fusion_source_count',1) not in (None,1))


def _protected_removal(m):
    return bool(_protected_rewrite(m) or m.get('protect_during_fitting') or m.get('protected_requirement_ids') or m.get('unique_required_core_count'))


def reintroduced(projects):
    for row in projects.get('recommended_projects', []):
        ts = row.get('draft_bullets', [])
        for p in row.get(PROOF, []):
            if p.get('retained') in ts and (any(t in ts for t in p.get('replaced',[]) if t!=p['retained']) or (p.get('witness') and p['witness'] not in ts)):
                return True
    return False


def propose(row, items, *, fuse=None, car=None, diagnostics=None):
    """Return (row, method, source items, fusion proof) candidates.

    All exact wording retrieval uses the caller's mutually resolved eligible
    frozen pool. Swaps may challenge protected JD witnesses but must preserve
    native per-row floors; leads and previous derivations are never swapped.
    """
    def log(reason, **kw):
        if diagnostics is not None: diagnostics.append({'reason':reason, **kw})
    metas = _metadata(row)
    if metas is None or not metas: return []
    ts = row['draft_bullets']; meta = dict(zip(ts,metas)); out=[]; seen=set()
    authorized={i['text']:i for i in items if i.get('sources') and i.get('admission') in {'eligible','already_visible'}}
    eligible=[i for i in authorized.values() if i.get('admission')=='eligible' and i['text'] not in ts]
    def finish(c, method, added=(), proof=None, replaced=(), retained=None, witness=None, allow_fusion_gain=False, car_audit=None):
        texts=c['draft_bullets']; sig=tuple(texts)
        if sig==tuple(ts) or sig in seen or _metadata(c) is None: return
        if not allow_fusion_gain and _quality(c)<=_quality(row): return
        if retained is not None:
            c[PROOF]=[*c.get(PROOF,[]),{'version':VERSION,'method':method,'replaced':list(replaced),'retained':retained,'witness':witness,'car_retention':deepcopy(car_audit),'requires_native_verification':True}]
        if reintroduced({'recommended_projects':[c]}): return
        seen.add(sig);out.append((c,method,list(added),proof))
        log('constructed',method=method,quality_before=_quality(row),quality_after=_quality(c),source_items=[i['text'] for i in added])
    # B2.48: revisit an existing authenticated B236 consolidation. Keep its
    # exact source pair, lead, metadata and independent backend contribution.
    for prior in row.get(NARRATIVE_PROOF, []):
        src=prior.get('replaced', []); lead=prior.get('lead'); retained=prior.get('retained')
        if (prior.get('version') != NARRATIVE_VERSION or prior.get('method') != 'consolidate_lead_details'
                or len(src)!=2 or not all(isinstance(t,str) for t in [lead,retained,*src])
                or lead not in ts or retained not in ts or ts.count(retained)!=1
                or not {lead,*src} <= set(authorized) or any(t in ts for t in src)
                or retained != query_detail_wording(lead,*src)
                or meta[retained].get('lead_first_policy_version')):
            continue
        text=compact_integration_wording(lead,*src)
        if not text or text==retained or text in ts: continue
        if car is None:
            from resume_builder.car_retention import evaluate_car_retention as car
        audit=car([lead,*src],lead+' '+text)
        if not audit.get('preserves_minimum'): continue
        c=_remap(row,[text if t==retained else t for t in ts],{**meta,text:meta[retained]})
        c[NARRATIVE_PROOF]=[{**p,'retained':text,'project_car':deepcopy(audit)} if p==prior else p for p in c[NARRATIVE_PROOF]]
        for t in (lead,*src): _record_source(c,authorized[t])
        finish(c,'compact_existing_integration_detail',replaced=[retained,*src],retained=text,witness=lead,allow_fusion_gain=True,car_audit=audit)
    # Reorder existing source introductions, including already derived details.
    leads=[t for t in ts if t in authorized and role(t)=='introduction']
    if len(leads)==1 and leads[0]!=ts[0]:
        lead=leads[0];finish(_remap(row,[lead,*[t for t in ts if t!=lead]],meta),'reorder_introduction')
    # An absent introduction is optional, not a compulsory extra bullet.
    # Only propose replacing a broad, non-protected row, not technical detail.
    if not leads and not any(role(t)=='introduction' for t in ts):
        for item in eligible:
            if role(item['text'])!='introduction': continue
            for old in ts:
                if role(old)!='broad' or _protected_removal(meta[old]) or _prior_owned(row,old): continue
                t=item['text'];c=_remap(row,[t,*[x for x in ts if x!=old]],{**meta,t:item.get('metadata') or {}})
                _record_source(c,item);finish(c,'restore_source_introduction',[item])
    # Group direct known overlapping work even when only ONE source is printed.
    # The existing CAR and metadata union construct the proof; no text invented
    # by the audit. The temporary expanded row is never rendered or saved.
    for old in ts:
        if _protected_rewrite(meta[old]): continue
        original=old; style_proof=None
        if old not in authorized or _prior_owned(row,old):
            # Allow only an exact earlier opening-verb edit to be upgraded
            # into the existing reproducible canonical fusion. The original
            # source must still be in the authorized frozen pool.
            for p in row.get(PROOF,[]):
                src=p.get('replaced',[])
                if (p.get('version')==VERSION and p.get('method')=='vary_source_opening_verb'
                        and p.get('retained')==old and not p.get('witness') and len(src)==1
                        and src[0] in authorized and src[0] not in ts
                        and old=='Developed '+src[0][6:] and src[0].startswith('Built ')):
                    style_proof=p;original=src[0];break
            if style_proof is None: continue
        for item in eligible:
            t=item['text']
            if t==original or not candidate_wording(original,t): continue
            texts=[original if x==old else x for x in ts]
            c=_remap(row,[*texts,t],{**meta,original:meta[old],t:item.get('metadata') or {}})
            if style_proof is not None:
                c[PROOF]=[p for p in c.get(PROOF,[]) if p!=style_proof]
            _record_source(c,item);_record_source(c,authorized[original])
            for merged,proof in propose_project_consolidations(c,{original,t},fuse=fuse,car=car):
                # B2.34 can also remove visible clauses covered by the resulting
                # fusion. The native campaign still verifies the shorter slate.
                if set(proof.get('sources',[]))!={original,t} or len(merged['draft_bullets'])>len(ts): continue
                if not _proof_valid(proof,merged['draft_bullets']): continue
                if style_proof is None:
                    finish(merged,'consolidate_unprinted_source',[item],proof,allow_fusion_gain=True)
                # Upgrade without undoing the previously verified style edit.
                for styled, method in propose_prior_narrative(merged,set(authorized),[],fuse=fuse,car=car):
                    if method != 'vary_fused_opening_verb': continue
                    retained_proof = next((p for p in styled.get(FUSION_PROOF,[]) if set(p.get('sources',[]))=={original,t} and _proof_valid(p,styled['draft_bullets'])),None)
                    if retained_proof:
                        finish(styled,'consolidate_unprinted_source_and_vary_verb',[item],retained_proof,allow_fusion_gain=True)
    # General exact shared-clause consolidation: both sources may already be
    # visible, or one may be an eligible but unprinted source. Reuse the Phase
    # 6C metadata merger; do not assume shared terms imply a common claim.
    for i,old in enumerate(ts):
        if old not in authorized or _prior_owned(row,old) or _protected_rewrite(meta[old]): continue
        others=[authorized[t] for t in ts[i+1:] if t in authorized]+eligible
        for item in others:
            t=item['text']; merged=literal_fusion(old,t)
            if not merged or merged in ts or _prior_owned(row,t) or _protected_rewrite(meta.get(t,item.get('metadata') or {})): continue
            if car is None:
                from resume_builder.car_retention import evaluate_car_retention as car
            audit=car([old,t],merged)
            if not audit.get('preserves_minimum'):
                log('car_rejected',method='literal_shared_clause_fusion',source=old,reasons=audit.get('reasons',[]));continue
            if fuse is None:
                from resume_builder.evidence_aware_fitting import fuse_project_bullets as fuse
            texts=[x for x in ts if x!=t];texts.insert(i+1,t)
            c=_remap(row,texts,{**meta,t:meta.get(t,item.get('metadata') or {})})
            _record_source(c,authorized[old]);_record_source(c,item)
            before=deepcopy(c['bullet_evidence_priorities'][i:i+2])
            fuse(c,first_index=i,second_index=i+1,merged_bullet=merged)
            expected=[*texts[:i],merged,*texts[i+2:]]
            if c.get('draft_bullets')!=expected or _metadata(c) is None: continue
            m=c['bullet_evidence_priorities'][i]
            if any(not set().union(*(set(b.get(k) or []) for b in before)) <= set(m.get(k) or []) for k in ('supported_requirement_ids','protected_requirement_ids')): continue
            if any(_protected_removal(b) for b in before) and not m.get('protect_during_fitting'): continue
            if int(m.get('fusion_source_count') or 0)<2: continue
            c=_remap(c,expected,dict(zip(expected,c['bullet_evidence_priorities'])))
            finish(c,'literal_shared_clause_fusion',[item] if t not in ts else [],replaced=[old,t],retained=merged,allow_fusion_gain=True,car_audit=audit)
    # Extend the existing lead/detail grammar to a setup-only slate. First
    # offer a space-saving context trim, then the authenticated feature detail.
    # Do not touch the independent backend security contribution.
    if ts and ts[0] in authorized and _INTEGRATION_LEAD.fullmatch(ts[0]):
        lead = ts[0]
        for i, old in enumerate(ts[1:],1):
            if _protected_rewrite(meta[old]): continue
            trim_proof = None
            setup = old
            if not _INTEGRATION_SETUP.fullmatch(old):
                # Reinvest recovered space without losing the previously
                # authenticated setup witness. Reconstruct only exact prior
                # trim proof, never expand an arbitrary unverified rewrite.
                for p in row.get(PROOF,[]):
                    sources = p.get('replaced',[])
                    if (p.get('version')==VERSION and p.get('method')=='trim_repeated_integration_context'
                            and p.get('retained')==old and p.get('witness')==lead and len(sources)==1
                            and _INTEGRATION_SETUP.fullmatch(sources[0]) and sources[0] in authorized
                            and sources[0].split(' and connected the frontend to ',1)[0]+'.'==old
                            and sources[0] not in ts):
                        trim_proof=p; setup=sources[0];break
                if trim_proof is None: continue
            elif old not in authorized or _prior_owned(row,old): continue
            if car is None:
                from resume_builder.car_retention import evaluate_car_retention as car
            if trim_proof is None:
                trimmed = old.split(' and connected the frontend to ',1)[0]+'.'
                audit = car([lead,old],lead+' '+trimmed)
                if audit.get('preserves_minimum') and trimmed not in ts:
                    c=_remap(row,[trimmed if x==old else x for x in ts],{**meta,trimmed:meta[old]})
                    _record_source(c,authorized[old]);_record_source(c,authorized[lead])
                    finish(c,'trim_repeated_integration_context',replaced=[old],retained=trimmed,witness=lead,car_audit=audit)
            for item in eligible:
                t=item['text']
                if not query_detail_wording(lead,setup,t): continue
                # Prefer a concrete feature to an unprotected setup-only row.
                # Do not transfer metadata from a deliberately omitted claim.
                short=compact_feature_wording(lead,setup,t)
                if short and short not in ts and not _protected_removal(meta[old]):
                    short_audit=car([lead,t],lead+' '+short)
                    if short_audit.get('preserves_minimum'):
                        c=_remap(row,[short if x==old else x for x in ts],{**meta,short:item.get('metadata') or {}})
                        if trim_proof is not None:
                            c[PROOF]=[p for p in c.get(PROOF,[]) if p!=trim_proof]
                        _record_source(c,item);_record_source(c,authorized[setup]);_record_source(c,authorized[lead])
                        finish(c,'compact_specific_feature_replacement',[item],replaced=[setup,t]+([old] if old!=setup else []),retained=short,witness=lead,allow_fusion_gain=True,car_audit=short_audit)
                texts=[*ts[:i],setup,t,*ts[i+1:]]
                c=_remap(row,texts,{**meta,setup:meta[old],t:item.get('metadata') or {}})
                if trim_proof is not None:
                    c[PROOF]=[p for p in c.get(PROOF,[]) if p!=trim_proof]
                _record_source(c,item);_record_source(c,authorized[setup])
                for merged, method in propose_prior_narrative(c,set(authorized),[],fuse=fuse,car=car):
                    if method=='consolidate_lead_details' and len(merged['draft_bullets'])==len(ts):
                        finish(merged,'restore_specific_integration_detail',[item],allow_fusion_gain=True)
    # Specific source swaps: a heuristic only retrieves alternatives; never
    # declare a vague bullet equivalent to an independent technical action.
    # Include zero-hit items. No promotion of live-only wording or new claims.
    for old in ts:
        if old not in authorized or role(old)!='broad' or _protected_rewrite(meta[old]) or _prior_owned(row,old): continue
        for item in eligible:
            t=item['text']
            if role(t)!='detail' or len(terms(t))<4: continue
            remaining=[x for x in ts if x!=old]
            if any(t==x or same_achievement(t,x) or canonical_covers(x,t) or canonical_covers(t,x) for x in remaining): continue
            novelty=terms(t)-set().union(*(terms(x) for x in remaining))
            if len(novelty)<3: continue
            c=_remap(row,[t if x==old else x for x in ts],{**meta,t:item.get('metadata') or {}});_record_source(c,item)
            finish(c,'replace_broad_with_specific',[item])
    # Repeated context/verbs: exact authenticated source only, with an unchanged
    # context witness and native verification. Never rewrite a prior fusion.
    used=Counter(first_verb(t) for t in ts)
    for i,old in enumerate(ts):
        if old not in authorized or _prior_owned(row,old) or _protected_rewrite(meta[old]) or role(old)=='introduction': continue
        variants=[]; verb=first_verb(old)
        if used[verb]>1 and any(first_verb(x)==verb for x in ts[:i]):
            for newverb in _STYLE.get(verb,()):
                if not used[newverb.casefold()]:
                    variants.append((newverb+old[len(verb):],'vary_source_opening_verb',None));break
        m=_PUBLICATION.search(old)
        if m:
            witness=next((x for x in ts if x!=old and x in authorized and channel(x)==m['channel'].strip().casefold()),None)
            if witness:
                variants.append((old[:m.start('clause')].rstrip()+'.','trim_repeated_publication_context',witness))
        for t,method,witness in variants:
            if t in ts: continue
            if car is None:
                from resume_builder.car_retention import evaluate_car_retention as car
            audit=car([old],t) if not witness else car([witness,old],witness+' '+t)
            if not audit.get('preserves_minimum'):
                log('car_rejected',method=method,source=old,reasons=audit.get('reasons',[]));continue
            c=_remap(row,[t if x==old else x for x in ts],{**meta,t:meta[old]});_record_source(c,authorized[old])
            finish(c,method,replaced=[old],retained=t,witness=witness,car_audit=audit)
    # Compact alternatives compete with the original full-length candidates.
    # Do not rewrite pre-existing retained fusions: only upgrade a newly
    # constructed alternative with a reproducible, authenticated source proof.
    for candidate, method, added, proof in list(out):
        if method.startswith('consolidate_unprinted_source') and proof:
            sources=proof.get('sources',[]); retained=proof.get('retained')
            if len(sources)!=2 or not set(sources)<=set(authorized): continue
            text=compact_ci_wording(*sources, styled=retained.startswith('Developed '))
            if not text or text in candidate['draft_bullets']: continue
            if car is None:
                from resume_builder.car_retention import evaluate_car_retention as car
            audit=car(sources,text)
            if not audit.get('preserves_minimum'): continue
            cm=dict(zip(candidate['draft_bullets'],_metadata(candidate)))
            c=_remap(candidate,[text if t==retained else t for t in candidate['draft_bullets']],{**cm,text:cm[retained]})
            cp={**proof,'method':'compact_shared_clause_fusion','retained':text,'car_retention':deepcopy(audit)}
            c[FUSION_PROOF]=[cp if p==proof else p for p in c.get(FUSION_PROOF,[])]
            if _proof_valid(cp,c['draft_bullets']):
                finish(c,'compact_ci_consolidation',added,cp,replaced=[retained],retained=text,allow_fusion_gain=True,car_audit=audit)
        if method=='restore_specific_integration_detail':
            for proof in candidate.get(NARRATIVE_PROOF,[]):
                src=proof.get('replaced',[]);lead=proof.get('lead');ret=proof.get('retained')
                if proof.get('method')!='consolidate_lead_details' or len(src)!=2 or lead not in authorized or not set(src)<=set(authorized) or ret not in candidate['draft_bullets']: continue
                text=compact_integration_wording(lead,*src)
                if not text or text==ret: continue
                if car is None:
                    from resume_builder.car_retention import evaluate_car_retention as car
                audit=car([lead,*src],lead+' '+text)
                if not audit.get('preserves_minimum'): continue
                cm=dict(zip(candidate['draft_bullets'],_metadata(candidate)))
                c=_remap(candidate,[text if t==ret else t for t in candidate['draft_bullets']],{**cm,text:cm[ret]})
                c[NARRATIVE_PROOF]=[{**p,'retained':text} if p==proof else p for p in c.get(NARRATIVE_PROOF,[])]
                finish(c,'compact_specific_integration_detail',added,replaced=[ret,*src],retained=text,witness=lead,allow_fusion_gain=True,car_audit=audit)
    # A broad engine/team statement may be absorbed into explicit engine and
    # gameplay achievements ONLY with matching team count, exact authorized
    # sources and intact protected metadata. CAR and native floors decide.
    for broad in ts:
        if broad not in authorized or _protected_removal(meta[broad]) or _prior_owned(row,broad): continue
        for asset in ts:
            if asset==broad or asset not in authorized: continue
            for audio in ts:
                if audio in (asset,broad) or audio not in authorized or _prior_owned(row,audio) or _protected_rewrite(meta[audio]): continue
                text=compact_engine_team(broad,asset,audio)
                if not text or text in ts: continue
                if car is None:
                    from resume_builder.car_retention import evaluate_car_retention as car
                # The asset bullet is retained verbatim as the coverage witness.
                # CAR receives only the broad and audio claims being replaced;
                # counting the retained witness as a removed source incorrectly
                # asks one fused bullet to preserve three source actions.
                audit=car([broad,audio],asset+' '+text)
                if not audit.get('preserves_minimum'): continue
                if fuse is None:
                    from resume_builder.evidence_aware_fitting import fuse_project_bullets as fuse
                # Place the broad source adjacent to the audio for metadata union.
                ordered=[t for t in ts if t!=broad];idx=ordered.index(audio);ordered.insert(idx+1,broad)
                c=_remap(row,ordered,meta)
                fuse(c,first_index=idx,second_index=idx+1,merged_bullet=text)
                expected=[*ordered[:idx],text,*ordered[idx+2:]]
                if c.get('draft_bullets')!=expected or _metadata(c) is None: continue
                m=c['bullet_evidence_priorities'][idx]
                if any(not (set(meta[broad].get(k) or [])|set(meta[audio].get(k) or []))<=set(m.get(k) or []) for k in ('supported_requirement_ids','protected_requirement_ids')): continue
                if _protected_removal(meta[audio]) and not m.get('protect_during_fitting'): continue
                if int(m.get('fusion_source_count') or 0)<2: continue
                c=_remap(c,expected,dict(zip(expected,c['bullet_evidence_priorities'])))
                for source in (broad,asset,audio):_record_source(c,authorized[source])
                finish(c,'compact_engine_team_context',replaced=[broad,audio],retained=text,witness=asset,car_audit=audit)
    # B2.39: compact only exact, source-backed repeated product context.
    from tailoring.content_refinement_b239 import lead_detail_wording, compact_deployment_wording
    for lead in ts[:1]:
        if lead not in authorized:
            continue
        for old in ts[1:]:
            if _protected_rewrite(meta[old]) or _protected_removal(meta[old]):
                continue
            source = old
            prior_style = None
            if old not in authorized or _prior_owned(row, old):
                # Upgrade only the existing reproducible Built -> Developed edit.
                for prior in row.get(PROOF, []):
                    src = prior.get('replaced', [])
                    if (prior.get('version') == VERSION and prior.get('method') == 'vary_source_opening_verb'
                            and prior.get('retained') == old and not prior.get('witness')
                            and len(src) == 1 and src[0] in authorized and src[0] not in ts
                            and src[0].startswith('Built ') and old == 'Developed ' + src[0][6:]):
                        prior_style = prior
                        source = src[0]
                        break
                if prior_style is None:
                    continue
            # Never remove a prior consolidation's retained text or witness.
            if any(old in (p.get('retained'), p.get('lead'), p.get('witness'))
                   for key in (FUSION_PROOF, NARRATIVE_PROOF) for p in row.get(key, [])):
                continue
            text = lead_detail_wording(lead, old)
            if not text or text in ts:
                continue
            if car is None:
                from resume_builder.car_retention import evaluate_car_retention as car
            audit = car([lead, source], lead + ' ' + text)
            if not audit.get('preserves_minimum'):
                continue
            c = _remap(row, [text if t == old else t for t in ts], {**meta, text: meta[old]})
            if prior_style is not None:
                c[PROOF] = [p for p in c.get(PROOF, []) if p != prior_style]
            _record_source(c, authorized[source])
            _record_source(c, authorized[lead])
            finish(c, 'compact_repeated_product_context', replaced=list(dict.fromkeys([source, old])),
                   retained=text, witness=lead, allow_fusion_gain=True, car_audit=audit)
    # Compact a previously verified deployment consolidation by replaying
    # BOTH authorized original sources and preserving its existing proof.
    for proof in row.get(FUSION_PROOF, []):
        sources, retained = proof.get('sources', []), proof.get('retained')
        if (proof.get('method') != 'shared_clause_fusion' or len(sources) != 2
                or not set(sources) <= set(authorized) or not _proof_valid(proof, ts)):
            continue
        if any(retained in (p.get('retained'), p.get('lead'), p.get('witness'))
               for key in (PROOF, NARRATIVE_PROOF) for p in row.get(key, [])):
            continue
        text = compact_deployment_wording(retained)
        if not text or text in ts:
            continue
        if car is None:
            from resume_builder.car_retention import evaluate_car_retention as car
        audit = car(sources, text)
        if not audit.get('preserves_minimum'):
            continue
        c = _remap(row, [text if t == retained else t for t in ts], {**meta, text: meta[retained]})
        cp = {**proof, 'method': 'compact_deployment_shared_clause', 'retained': text,
              'car_retention': deepcopy(audit)}
        c[FUSION_PROOF] = [cp if p == proof else p for p in c.get(FUSION_PROOF, [])]
        if _proof_valid(cp, c['draft_bullets']):
            finish(c, 'compact_deployment_wording', proof=cp, replaced=[retained],
                   retained=text, allow_fusion_gain=True, car_audit=audit)
    # B2.43.1: a protected requirement is not a ban on a literal partial
    # rewrite. Retain the full metadata, exact witness, CAR and native floors.
    from tailoring.unified_content_quality_b243 import migration_refinements
    def migration_car(sources,text):
        if car is not None:
            return car(sources,text)
        from resume_builder.car_retention import evaluate_car_retention
        return evaluate_car_retention(sources,text)
    for old,witness,text,audit in migration_refinements(
            ts,authorized,meta,lambda t:_prior_owned(row,t),_protected_rewrite,migration_car,log):
        candidate = _remap(row,[text if t==old else t for t in ts],{**meta,text:meta[old]})
        _record_source(candidate,authorized[old]);_record_source(candidate,authorized[witness])
        # _remap must preserve protected flags, requirement links and index.
        m=candidate['bullet_evidence_priorities'][ts.index(old)]
        if any(m.get(k)!=meta[old].get(k) for k in (
                'protect_during_fitting','protected_requirement_ids',
                'supported_requirement_ids','unique_required_core_count')):
            log('b2431_metadata_not_retained',method='compact_generic_migration_overlap',source=old)
            continue
        before_count=len(out)
        finish(candidate,'compact_generic_migration_overlap',replaced=[old],retained=text,witness=witness,
               allow_fusion_gain=True,car_audit=audit)
        if len(out)==before_count:
            log('b2431_proof_or_candidate_gate',method='compact_generic_migration_overlap',source=old)
    # B2.50bc2: use the existing authenticated source and native candidate path.
    from tailoring.claim_wording_b250bc2 import candidates as claim_candidates
    for old,witness,text,method in claim_candidates(ts):
        sources = [old] if witness is None else [witness,old]
        if not set(sources)<=set(authorized) or text in ts:
            continue
        if any(_prior_owned(row,t) or _protected_rewrite(meta[t]) for t in sources):
            continue
        if car is None:
            from resume_builder.car_retention import evaluate_car_retention as car
        audit=car(sources,text if witness is None else witness+' '+text)
        if not audit.get('preserves_minimum'):
            log('car_rejected',method=method,source=old,reasons=audit.get('reasons',[]));continue
        c=_remap(row,[text if t==old else t for t in ts],{**meta,text:meta[old]})
        for source in sources: _record_source(c,authorized[source])
        finish(c,method,replaced=[old],retained=text,witness=witness,allow_fusion_gain=True,car_audit=audit)
    # B2.50bc3: exact source bullet corroborates the retained publication context.
    from tailoring.heading_context_b250bc3 import trim as trim_heading_context
    for old in ts:
        if old not in authorized or _prior_owned(row,old) or _protected_rewrite(meta[old]):
            continue
        text=trim_heading_context(row,old)
        if not text or text in ts: continue
        if car is None:
            from resume_builder.car_retention import evaluate_car_retention as car
        context=' | '.join(row['resume_header_context'])
        audit=car([old],text+' '+context)
        if not audit.get('preserves_minimum'):
            log('car_rejected',method='compact_heading_publication_context',source=old,reasons=audit.get('reasons',[]));continue
        c=_remap(row,[text if t==old else t for t in ts],{**meta,text:meta[old]})
        _record_source(c,authorized[old])
        finish(c,'compact_heading_publication_context',replaced=[old],retained=text,car_audit=audit)
        if out and out[-1][0] is c:
            c[PROOF][-1]['retained_header_context']=list(row['resume_header_context'])
    # A broad summary can be tried for removal when multiple specific source
    # bullets plus authenticated header context cover its recognized facts.
    # This is only a candidate: preserved requirement links, CAR, the native
    # fitter and the normal verification path remain mandatory.
    for old in ts:
        if (old not in authorized or _protected_removal(meta[old]) or _prior_owned(row,old)
                or not is_broad_summary(old)):
            continue
        witnesses=[text for text in ts if text!=old]
        context=[text for text in (row.get('resume_header_context') or []) if isinstance(text,str)]
        relation=group_coverage_relationship(old,witnesses,context=context)
        if relation.get('relationship')!='group_covered_summary':
            continue
        covered_ids=set().union(*(set(meta[text].get('supported_requirement_ids') or []) for text in witnesses)) if witnesses else set()
        if not set(meta[old].get('supported_requirement_ids') or []) <= covered_ids:
            continue
        if car is None:
            from resume_builder.car_retention import evaluate_car_retention as car
        audit=car([old],' '.join([*witnesses,*context]))
        if not audit.get('preserves_minimum'):
            log('car_rejected',method='remove_group_covered_summary',source=old,reasons=audit.get('reasons',[]));continue
        c=_remap(row,witnesses,{text:meta[text] for text in witnesses})
        c['b239b_group_coverage_proof']={
            'version':VERSION,'method':'remove_group_covered_summary','source':old,
            'witnesses':list(witnesses),'context':context,'relationship':relation,
            'car_retention':deepcopy(audit),'requires_native_verification':True,
        }
        finish(c,'remove_group_covered_summary',replaced=[old],witness=witnesses,
               allow_fusion_gain=True,car_audit=audit)
    # Keep one best candidate for each independently constructed text slate;
    # complete source enumeration is cheap; native rendering remains bounded.
    return out


def component_floors(normal, previous, after):
    """Strict component preservation for new quality alternatives."""
    for key in ('deterministic_alignment_score','required_core_coverage_score','preferred_coverage_score','evidence_strength_score'):
        values=[a.get(key) for a in (normal,previous,after)]
        if any(type(v) is not int or not 0 <= v <= 100 for v in values) or values[2]<max(values[:2]):
            return key
    return None


def specific_integration_credit(projects):
    """Credit only reproducible source-preserving lead/detail proof."""
    total=0
    for row in projects.get('recommended_projects',[]):
        ts=row.get('draft_bullets',[])
        valid=set()
        for proof in row.get(NARRATIVE_PROOF,[]):
            src=proof.get('replaced',[]); lead=proof.get('lead'); ret=proof.get('retained')
            if (proof.get('version')==NARRATIVE_VERSION and proof.get('method')=='consolidate_lead_details' and len(src)==2
                    and all(isinstance(t,str) for t in (lead,ret,*src)) and lead in ts and ret in ts
                    and not any(t in ts for t in src) and ret in {query_detail_wording(lead,*src),compact_integration_wording(lead,*src)}):
                valid.add(ret)
        for proof in row.get(PROOF,[]):
            src=proof.get('replaced',[]); lead=proof.get('witness'); ret=proof.get('retained')
            if (proof.get('version')==VERSION and proof.get('method')=='compact_specific_feature_replacement'
                    and len(src) in (2,3) and all(isinstance(t,str) for t in (lead,ret,*src))
                    and lead in ts and ret in ts and not any(t in ts for t in src)
                    and compact_feature_wording(lead,*src[:2])==ret):
                valid.add(ret)
        total+=len(valid)
    return total


def authenticated_quality(fit, expected_sha256, *, marginal_analysis=None):
    """Return quality only for actual one-page saved wording and exact bytes."""
    from pathlib import Path
    from tailoring.evidence_redundancy_audit_b239a import read_fitted_projects
    if not expected_sha256 or fit.get('fit_one_page') is not True or fit.get('page_count') != 1:
        return None
    try:
        _, digest = read_fitted_projects({**fit, 'docx_sha256':expected_sha256}, Path(fit['docx_path']).read_bytes())
        if digest != expected_sha256: return None
        original = quality(fit['tailored_projects_used'])[:5]
        if marginal_analysis is not None:
            from tailoring.space_aware_marginal_b239g1 import scope as marginal_scope, quality as marginal_quality
            # Keep the first two existing overlap/order floors in their exact
            # positions; compare distinct activities before softer tie-breaks.
            from tailoring.content_refinement_b239 import quality as content_quality
            from docx import Document
            from collections import Counter
            from tailoring.joint_gap_campaign_b228d5 import _skill_lines
            actual = Counter(p.text.strip() for p in Document(str(fit['docx_path'])).paragraphs)
            skills = fit.get('tailored_skills_used') or {}
            if any(actual[cat + ': ' + ', '.join(items)] != 1 for cat,items in _skill_lines(skills)):
                return None
            return (content_quality(fit['tailored_projects_used'], skills, marginal_analysis)
                    + original[:2] + marginal_quality(fit['tailored_projects_used'], marginal_scope(marginal_analysis)) + original[2:])
        return original
    except (KeyError, OSError, TypeError, ValueError):
        return None


def prefer_historical_quality(previous_fit, current_fit, previous_decision, current_decision, comparison, previous_analysis, current_analysis):
    """Only an authenticated compatible historical draft with equivalent native evidence."""
    if comparison.get('status') != 'equivalent' or previous_decision.get('eligible') is not True or current_decision.get('eligible') is not True:
        return False
    for field in ('base_docx_sha256','jd_sha256','canonical_requirement_fingerprint','native_identity'):
        if not previous_decision.get(field) or previous_decision[field] != current_decision.get(field): return False
    if component_floors(current_analysis,current_analysis,previous_analysis): return False
    old = authenticated_quality(previous_fit, previous_decision.get('candidate_docx_sha256'))
    new = authenticated_quality(current_fit, current_decision.get('candidate_docx_sha256'))
    return old is not None and new is not None and old > new
