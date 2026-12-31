"""B2.50a conservative claim observations; never evidence credit or deletion authority."""
import re
from itertools import combinations
from tailoring.phase9f_bullet_redundancy import claim_facets, group_coverage_relationship
VERSION = 'b250a-claim-observations-v1'
RELEASE = re.compile(r'\b(?:published|released) on Google Play\b', re.I)
TEAM_SIZE = re.compile(r"\b(?:team of (?P<digits>\d+|two|three|four|five|six|seven|eight|nine|ten)|(?P<words>two|three|four|five|six|seven|eight|nine|ten)[- ]person)\b", re.I)
TEAM = re.compile(r"^Integrated team members['’] code into a working (?:build|Android application)\b", re.I)
CONNECT = re.compile(r'\bconnect(?:ed|ing) (?:the )?frontend(?: ticket-management features)? (?:to|with) (?:a |the )?(?:secure )?(?:PostgreSQL|database)-backed service\b', re.I)
TEST = re.compile(r'^\w+ automated backend and frontend tests covering (.+)\.$', re.I)
SUMMARY = re.compile(r'\b(?:contribut(?:e|ed|ing)|feature support|workflows?|systems support|small team|gameplay and UI features|gameplay and user.interface features)\b', re.I)
DETAIL = re.compile(r'\b(?:including|such as|asset manager|power[- ]?ups?|environmental hazards?|high[- ]score|sliders?|level.locking|FMOD|C\+\+)\b', re.I)
UNSAFE = re.compile(r'\b(?:not|never|planned|would|without|instead)\b', re.I)

def is_broad_summary(text):
    return bool(isinstance(text,str) and SUMMARY.search(text) and not DETAIL.search(text))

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
    team_sizes=[]
    number_words={'two':'2','three':'3','four':'4','five':'5','six':'6','seven':'7','eight':'8','nine':'9','ten':'10'}
    for section,texts in [('context',[title,*context]),('bullet',bullets)]:
        for i,t in enumerate(texts):
            if UNSAFE.search(t): continue
            for match in TEAM_SIZE.finditer(t):
                raw=match.group('digits') or match.group('words') or ''
                size=number_words.get(raw.casefold(),raw)
                team_sizes.append((size,ref(section,i,match)))
    by_size={}
    for size,occurrence in team_sizes: by_size.setdefault(size,[]).append(occurrence)
    for size,occurrences in by_size.items():
        if len(occurrences)>1 and any(o['section']=='context' for o in occurrences) and any(o['section']=='bullet' for o in occurrences):
            add('team_size_context_repeat',occurrences)
    context_team=[ref('context',i,m) for i,t in enumerate([title,*context])
                  if not UNSAFE.search(t) and (m:=TEAM_SIZE.search(t))]
    small_team=[ref('bullet',i,m) for i,t in enumerate(bullets)
                if not UNSAFE.search(t) and (m:=re.search(r'\bsmall team\b',t,re.I))]
    if context_team and small_team:
        add('team_scope_context_repeat',[*context_team,*small_team])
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
    context_texts=[text for text in context if isinstance(text,str)]
    for i,summary in enumerate(bullets):
        if UNSAFE.search(summary) or not is_broad_summary(summary): continue
        others=[(j,text) for j,text in enumerate(bullets) if j!=i]
        relation=group_coverage_relationship(summary,[text for _,text in others],context=context_texts)
        if relation['relationship'] not in {'group_covered_summary','partial_conceptual_overlap'}: continue
        refs=[ref('bullet',i,re.match(r'.*',summary))]
        refs.extend(ref('bullet',others[j][0],re.match(r'.*',others[j][1]))
                    for j in relation['supporting_bullet_indexes'])
        refs.extend(ref('context',j,re.match(r'.*',text)) for j,text in enumerate(context_texts)
                    if set(relation['context_covered_facets']) & set(claim_facets(text)))
        kind='group_covered_summary' if relation['relationship']=='group_covered_summary' else 'partial_conceptual_overlap'
        findings.append({'kind':kind,'project':title,'occurrences':refs,
                         'relationship':relation,'disposition':'candidate_only'})
    return findings
