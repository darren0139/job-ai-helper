"""B2.50a conservative claim observations; never evidence credit or deletion authority."""
import re
from itertools import combinations
VERSION = 'b250a-claim-observations-v1'
RELEASE = re.compile(r'\b(?:published|released) on Google Play\b', re.I)
TEAM = re.compile(r"^Integrated team members['’] code into a working (?:build|Android application)\b", re.I)
CONNECT = re.compile(r'\bconnect(?:ed|ing) (?:the )?frontend(?: ticket-management features)? (?:to|with) (?:a |the )?(?:secure )?(?:PostgreSQL|database)-backed service\b', re.I)
TEST = re.compile(r'^\w+ automated backend and frontend tests covering (.+)\.$', re.I)
UNSAFE = re.compile(r'\b(?:not|never|planned|would|without|instead)\b', re.I)

def analyze_project(title, context, bullets):
    """Return exact spans and locations, not a claim of semantic equivalence."""
    findings = []
    def add(kind, refs):
        findings.append({'kind':kind,'project':title,'occurrences':refs,'disposition':'candidate_only'})
    def ref(section,index,match):
        return {'section':section,'index':index,'span':list(match.span()),'text':match.group()}
    release=[]
    for section, texts in [('context', [title,*context]),('bullet',bullets)]:
        for i,t in enumerate(texts):
            if not UNSAFE.search(t):
                release.extend(ref(section,i,m) for m in RELEASE.finditer(t))
    if len(release)>1: add('publication_context_repeat',release)
    for kind,pattern in [('team_integration_overlap',TEAM),('frontend_service_overlap',CONNECT)]:
        for i,j in combinations(range(len(bullets)),2):
            a,b=bullets[i],bullets[j]
            if UNSAFE.search(a) or UNSAFE.search(b): continue
            x,y=pattern.search(a),pattern.search(b)
            if x and y: add(kind,[ref('bullet',i,x),ref('bullet',j,y)])
    for i,t in enumerate(bullets):
        m=TEST.fullmatch(t)
        if not m or UNSAFE.search(t): continue
        # Broad and specific test targets are related, not interchangeable.
        for broad,specific in [('authentication','authentication pages'),('requests','request forms')]:
            matches=[]
            for term in (broad,specific):
                p=re.search(r'(?:^|, )('+re.escape(term)+r')(?=,|$)',m.group(1),re.I)
                if p:
                    start=m.start(1)+p.start(1); end=m.start(1)+p.end(1)
                    matches.append({'section':'bullet','index':i,'span':[start,end],'text':t[start:end]})
            if len(matches)==2: add('nested_test_scope',matches)
    return findings
