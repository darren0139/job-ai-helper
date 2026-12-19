"""P3c.2 staged native corrections. Classification proposals do not change scope."""
import re
from copy import deepcopy

VERSION = "p3c2-context-stack-v1"
NEG = re.compile(r"\b(?:not|never|without|planned|proposed|would|tutorial|simulated|familiarity|learning|teammate|someone else)\b",re.I)
BUILD = re.compile(r"^(?:co[- ]?)?(?:built|developed|implemented|engineered|created|delivered)\s+(?:an?\s+|the\s+)?full[- ]stack\b",re.I)
PRODUCT = re.compile(r"\b(?:apps?|applications?|trackers?|platforms?|portals?|workflows?|systems?|services?|websites?)\b",re.I)
FEATURE = re.compile(r"\b(?:authentication|authorization|role[- ]based access control|jwt|rbac|database[- ]backed|postgresql|supabase|rest(?:ful)? apis?|backend|front[- ]?end)\b",re.I)
TEST = re.compile(r"\b(?:tests?|testing|test suites?|pipelines?|scans?|checks?)\b",re.I)
STACK = {"Java":r"\bjava\b","Spring Boot":r"\bspring[\s-]+boot\b","Maven":r"\bmaven\b"}

def contextual_activity(text):
    """Literal affirmative build of a full-stack product with implementation detail.
    No project dates or skill-list aggregation, no new direct-duration proof."""
    text=" ".join(str(text or "").split())
    first=text.split(";")[0]
    m=BUILD.match(first)
    if not m or NEG.search(first): return False
    product=PRODUCT.search(first,m.end())
    tests=TEST.search(first,m.end())
    return bool(product and product.start()-m.end()<90 and
                not (tests and tests.start()<product.start()) and FEATURE.search(first,product.end()))

def required_stack(text):
    # Only the reviewed explicit conjunction; never treat examples or alternatives as mandatory.
    text=str(text or "")
    if re.search(r"\b(?:such as|e\.g\.|for example|or equivalent|or similar|preferred|advantageous)\b",text,re.I):
        return ()
    m=re.search(r"\busing\s+([^.;]+)",text,re.I)
    if not m: return ()
    stack=m.group(1).strip()
    return tuple(STACK) if re.fullmatch(r"(?:Java|Spring Boot|Maven)\s*,\s*(?:Java|Spring Boot|Maven)\s*(?:,\s*)?and\s+(?:Java|Spring Boot|Maven)",stack,re.I) and all(re.search(p,stack,re.I) for p in STACK.values()) else ()

def classification_proposals(rows):
    out=[]
    for r in rows:
        text=str(r.get("text") or "").strip(" .")
        if r.get("score_eligible") is False: continue
        if re.fullmatch(r"(?:applicants|candidates)\s+with\s+more than\s+\d+\s+years[’']?\s+(?:relevant\s+)?experience\s+will be considered for more senior positions",text,re.I):
            proposed="seniority_context_exclude"
        elif r.get("importance") in {"core","required","deal_breaker"} and re.search(r"\bwill be an added bonus$",text,re.I):
            proposed="preferred_or_bonus_review"
        else: continue
        out.append({"requirement_id":r.get("requirement_id"),"text":text,"current_importance":r.get("importance"),"proposal":proposed,"requires_scope_review":True})
    return out

def apply_stack_cap(rows, evidence_index, raw, *, coverage, similarity, acronym_map):
    """Cap only erroneous Direct credit on the reviewed named stack.
    Retain actual application witnesses, never combine separate skills."""
    from analysis_stability.qualification_duration_p3c2a import visible
    from tailoring.fullstack_direct_evidence_v312a14 import independent_fullstack_implementation
    audit=[]
    for row in rows:
        text=row.get("atomic_focus") or row.get("text") or ""
        stack=required_stack(text)
        if not stack or row.get("match_label")!="direct" or row.get("score_eligible") is False or row.get("evidence_eligible") is False: continue
        witnesses=[e for e in evidence_index if e.get("section") in {"projects","experience"} and ".bullets[" in str(e.get("source",""))
                   and visible(e.get("text",""),raw) and (contextual_activity(e.get("text","")) or independent_fullstack_implementation(e.get("text","")))]
        if any(all(re.search(STACK[k],e["text"],re.I) for k in stack) for e in witnesses): continue
        proof=[deepcopy(witnesses[0])] if witnesses else []
        label="transferable" if proof else "none"
        reason="named_stack_not_demonstrated_in_application_witness"
        for e in proof:
            e["reason"]=reason
            e["evidence_similarity"]=f"{coverage(row['text'],e['text'],acronym_map)[0]:.3f}"
        joined=" ".join(e["text"] for e in proof)
        cov,overlap=coverage(row["text"],joined,acronym_map) if proof else (0,0)
        receipt={"policy_version":VERSION,"requirement_id":row.get("requirement_id"),"previous_label":"direct","result":label,"reason":reason,"required_stack":list(stack)}
        for key in ("capability_evidence_reselection","capability_none_recovery","v312a17_policy_audit","v312a14_candidate_audit","v312b219b_policy_audit","v312b219c_policy_audit","b229_recognition"): row.pop(key,None)
        row.update(match_label=label,match_value=.55 if proof else 0.,evidence_strength=3 if proof else 0,
                   evidence=proof,match_source=VERSION if proof else "missing",match_coverage=round(cov,3),match_overlap_count=overlap,
                   match_similarity=round(similarity(row["text"],joined,acronym_map),3) if proof else 0.,p3c2_context_stack=receipt)
        audit.append(receipt)
    return audit
