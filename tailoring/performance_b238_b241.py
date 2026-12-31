"""Bounded exact-input verification memo and conservative search stopping.
No persisted approval receipt; cache lives only inside one frozen verifier.
"""
import hashlib,json
from pathlib import Path
from copy import deepcopy
from collections import OrderedDict
from functools import lru_cache

VERSION="b238-b241-performance-v1"

def json_bytes(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")

def file_digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

class ExactVerificationMemo:
    def __init__(self,limit=12):
        self.limit=limit
        self.entries=OrderedDict()
        self.stats={"hits":0,"misses":0,"uncacheable":0,"rejected_results":0}

    def key(self,baseline,contract,artifact,generation):
        try:
            fit=generation["fit_result"]
            if fit.get("fit_one_page") is not True or fit.get("page_count")!=1:
                return None
            doc=file_digest(fit["docx_path"])
            pdf=file_digest(fit["pdf_path"])
            raw=artifact["artifact_bytes"]
            if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=artifact["sha256"]:
                return None
            context={k:v for k,v in artifact.items() if k!="artifact_bytes"}
            # Full immutable baseline, contract, source identity, generation and
            # exact document bytes. No semantic equivalence or path-only reuse.
            digest=hashlib.sha256(json_bytes([baseline,contract,context,generation,doc,pdf])).hexdigest()
            return digest,doc,pdf
        except (TypeError,ValueError,KeyError,OSError,OverflowError):
            return None

    def verify(self,baseline,contract,artifact,generation,compute):
        key=self.key(baseline,contract,artifact,generation)
        if key is None:
            self.stats["uncacheable"]+=1
            return compute()
        if key in self.entries:
            self.stats["hits"]+=1
            self.entries.move_to_end(key)
            return deepcopy(self.entries[key])
        self.stats["misses"]+=1
        result=compute()
        try:
            receipt,jd=result
            fit=generation["fit_result"]
            valid=((receipt.get("document_analysis") or {}).get("final_document_sha256")==key[1]
                   and str(receipt.get("generation_id"))==str(generation["generation_id"])
                   and str(receipt.get("application_id"))==str(generation["application_id"])
                   and receipt.get("approval_ready") is True
                   and self.key(baseline,contract,artifact,generation)==key)
        except (TypeError,ValueError,KeyError,OSError,AttributeError):
            valid=False
        if not valid:
            self.stats["rejected_results"]+=1
            return result
        self.entries[key]=deepcopy(result)
        self.entries.move_to_end(key)
        while len(self.entries)>self.limit: self.entries.popitem(last=False)
        return result

def native_hint_memo(evaluate):
    return lru_cache(maxsize=8192)(evaluate)


def evaluate_native_hint(row_json,text,experience,policy,active):
    # Exact row JSON includes scope/provenance/eligibility. Match-dependent
    # recovery and ranking remain outside this cache. Process-local only.
    from tailoring.technical_evidence_linking_p3c2c1 import evaluate
    from analysis_stability import b229_recognition
    row=json.loads(row_json)
    technical=evaluate(row,text,experience=experience) if active else None
    if technical is not None: return True, technical
    return False, b229_recognition.evaluate(b229_recognition.evidence_requirement(row),text,experience=experience)


native_hint = native_hint_memo(evaluate_native_hint)

def dominated_estimate(candidate):
    """Defer only no-hit, non-saving candidates with a known quality loss.
    Never record the estimate as a native rejection."""
    if candidate.get("gap_hits") or candidate.get("b234_consolidation") or candidate.get("b239b_method") or candidate.get("b239g1_marginal"):
        return False
    if candidate.get("layout_line_estimate_delta",0)<0 or candidate.get("horizontal_fit_hint")==0: return False
    q=tuple(candidate.get("b239_content_quality_delta") or ())
    # A real, negative first difference is required; missing info is not proof.
    return bool(q and q<(0,)*len(q))

def lane(candidate):
    hard=tuple(sorted({h["requirement_id"] for h in candidate.get("gap_hits",[]) if h.get("requirement_id") and h.get("importance") in {"core","required","deal_breaker"}}))
    return str(candidate.get("strategy") or ""),hard

def should_stop(pending,probes,stagnant,has_verified_best):
    """A bounded convergence heuristic, not an optimality claim.
    Preserve every pending exact recovery and untried hard/quality family.
    """
    if not has_verified_best or stagnant<4 or len(probes)<12 or not pending:
        return False
    if any(h.get("restores_base") for c in pending for h in c.get("gap_hits",[])):
        return False
    # Require conclusive native comparisons, not just renderer failures.
    tried={lane(p) for p in probes if (p.get("normal_fit_comparison") or {}).get("status") in {"equivalent","improved","regressed"}}
    for c in pending:
        if c.get("b239g1_marginal") or c.get("b239_content") or c.get("b234_consolidation") or c.get("b239b_method"):
            # Positive new quality alternatives may still be valuable.
            return False
        if c.get("layout_line_estimate_delta",0)<0: return False
        if lane(c) not in tried: return False
    return True
