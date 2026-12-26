"""B2.39 content quality: literal project representation and conservative compaction.
All changes are proposals. Native verification and existing proof gates own adoption.
"""
from collections import Counter
from functools import lru_cache
import re

VERSION="b239-content-refinement-v1"
NEG=re.compile(r"\b(?:not|never|without|planned|would|will|third.party|someone else|tutorial)\b",re.I)
LEAD=re.compile(r"^(?P<verb>Built|Developed|Created|Implemented) (?P<subject>(?:a|an|the) full[- ]stack [^.;,]{3,75}?) with (?P<detail>[^;]+)\.$",re.I)
FEATURE=re.compile(r"^(?:JWT(?:-based)? authentication|role[- ]based access control|authentication|authorization|login|registration|user management|access control)\b",re.I)
RAG=re.compile(r"\b(?:rag|retrieval[- ]augmented generation)\b",re.I)
ACTION=re.compile(r"^(?:Built|Developed|Created|Implemented|Integrated|Engineered|Designed|Co-developed)\b",re.I)
RETRIEVAL=re.compile(r"\b(?:retrieval|retrieved|vector search|semantic search|embeddings?|document indexing)\b",re.I)
ANSWERS=re.compile(r"\b(?:answers?|answer generation|LLM|question answering|Q&A)\b",re.I)
FULLSTACK=re.compile(r"\bfull[- ]stack\b",re.I)

def lead_detail_wording(lead, detail):
    if any(not isinstance(t,str) or NEG.search(t) for t in (lead,detail)): return None
    a,b=LEAD.fullmatch(lead),LEAD.fullmatch(detail)
    if not a or not b or a["subject"].casefold()!=b["subject"].casefold(): return None
    if FEATURE.search(a["detail"]) or not FEATURE.search(b["detail"]): return None
    # Keep action verb and complete detail verbatim; the surviving lead
    # establishes the shared product context in the same project.
    return b["verb"]+" "+b["detail"]+"."

def compact_deployment_wording(original):
    if not isinstance(original,str) or NEG.search(original): return None
    if original.count(";")!=1: return None
    a,b=original.split(";")
    if not re.match(r"^Containerized .+ with Docker, ",a) or not re.fullmatch(r" deployed [^.;]+ using Docker and Kubernetes with [^.;]+\.",b): return None
    if original.count("Docker")!=2: return None
    # Both assertions remain: containerized with Docker, deployed on K8s.
    return a+";"+b.replace(" using Docker and Kubernetes with "," on Kubernetes with ",1)

@lru_cache(maxsize=8192)
def representative_score(title,text):
    if not isinstance(text,str) or NEG.search(text) or not ACTION.search(text): return 0
    if RAG.search(title):
        if RAG.search(text) and re.search(r"\b(?:assistant|application|system|pipeline|Q&A)\b",text,re.I) and (RETRIEVAL.search(text) or ANSWERS.search(text)): return 4
        if RETRIEVAL.search(text) and ANSWERS.search(text): return 3
        if RETRIEVAL.search(text): return 2
    return 0

def rows(p): return p.get("recommended_projects",[])
def title(row): return str(row.get("display_title") or row.get("title") or "")
def _key(t): return re.sub(r"[^a-z0-9+#]+"," ",str(t).casefold()).strip()
def _contains(term,body):
    t=_key(term); b=_key(body)
    return bool(t and re.search(r"(?<![a-z0-9+#])"+re.escape(t)+r"(?![a-z0-9+#])",b))

def visible_skills(skills):
    return [str(t) for group in skills.get("skill_lines",[]) for t in group.get("items",[]) if t]

def skill_quality(projects,skills,analysis):
    # Only penalize unsupported-by-JD standalone copies of printed project
    # header tools. Unknown semantic relevance alone is not a removal signal.
    reqs=[r for r in analysis.get("canonical_requirements",[]) if r.get("score_eligible") is not False and r.get("evidence_eligible") is not False]
    requested=[str(r.get("text") or "") for r in reqs]
    witnesses={_key(e.get("text")) for r in reqs for e in r.get("evidence",[]) if e.get("section")=="skills"}
    headers=[str(t) for row in rows(projects) for t in (row.get("resume_header_tools") or row.get("header_tools") or []) if isinstance(t,str)]
    good=0; repeated=0
    for t in set(visible_skills(skills)):
        if _key(t) in witnesses or any(_contains(t,r) for r in requested):
            good+=1
        elif any(_key(t)==_key(h) for h in headers):
            repeated+=1
    return good,-repeated

def quality(projects,skills,analysis):
    from tailoring.unified_content_quality_b243 import quality as shared_quality
    return shared_quality(projects,skills,analysis)


def representative_items(row,items,metadata,witnesses,proof_texts):
    """Allow a sole supporting feature to be challenged, never delete a project."""
    ts=row.get("draft_bullets",[])
    if len(ts)!=1 or not metadata or ts[0] not in metadata: return []
    from tailoring.unified_content_quality_b243 import representative as shared_representative
    old=ts[0]; m=metadata[old]
    if old in witnesses or old in proof_texts or m.get("protect_during_fitting") or m.get("protected_requirement_ids") or m.get("unique_required_core_count") or m.get("lead_first_policy_version"): return []
    out=[]
    for item in items:
        t=item.get("text"); new=item.get("metadata")
        if item.get("admission")!="eligible" or not item.get("sources") or not isinstance(t,str) or not isinstance(new,dict) or new.get("bullet_text")!=t: continue
        if shared_representative(title(row),t)<=shared_representative(title(row),old): continue
        # Do not discard the outgoing row's associated requirements. The
        # original actual native floor is independently checked after rendering.
        ids=set(m.get("supported_requirement_ids") or [])
        if not ids or not ids<=set(new.get("supported_requirement_ids") or []): continue
        out.append(item)
    return sorted(out,key=lambda i:(-shared_representative(title(row),i["text"]),len(i["text"]),i["text"]))[:3]
