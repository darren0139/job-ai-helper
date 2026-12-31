"""Scoped pair retrieval; never grants native score or approval authority."""
from itertools import permutations
from analysis_stability.technical_recognition_p3c2d import kind, test_pair, evaluate

def requirements(analysis):
    return [r for r in analysis.get('canonical_requirements', []) if kind(r)=='tests' and r.get('requirement_id') and all(r.get(k) is not False for k in ('score_eligible','evidence_eligible','tailoring_eligible'))]

def pairs(req, texts):
    return [(a,b) for a,b in permutations(dict.fromkeys(texts),2) if test_pair(req,a,b)]

def covered(req, texts):
    return any(evaluate(req,t)[0]=='direct' for t in texts) or bool(pairs(req,texts))

def losses(reqs, before, after):
    # Each list represents a distinct project. Never join across projects.
    return [r['requirement_id'] for r in reqs if any(pairs(r,t) for t in before) and not any(covered(r,t) for t in after)]
