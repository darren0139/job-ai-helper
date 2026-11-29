"""Offline structural qualification analysis with source-bound V3 fallback."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass
from fractions import Fraction
from html import unescape
from html.parser import HTMLParser
import re

from analysis_stability import qualification_first_v1 as v1
from analysis_stability import qualification_first_v2 as v2
from analysis_stability import qualification_first_v3 as v3

POLICY = 'b221-qualification-first-v4-structure-development-v1'

# These roles describe sections of a job posting, independently of native lanes.
HEADINGS = {
    'required': r'(?:must[- ]have (?:requirements|qualifications|skills)|(?:minimum|required) (?:requirements|qualifications|skills)|essential (?:requirements|qualifications|skills))',
    'preferred': r'(?:(?:preferred|desirable|optional|nice[- ]to[- ]have)(?: (?:skills|qualifications|requirements|experience|competencies))?(?:[/ &]+experience| (?:and|&) (?:qualifications|skills|experience|competencies))?(?: \(optional\))?)',
    'core': r'(?:qualifications?(?: (?:and|&) (?:requirements|experience))?|(?:job )?requirements|(?:functional[/ ]technical |technical )?competencies|(?:skills|qualities) we value|what you (?:bring|need))',
    'supporting': r'(?:(?:key |job |role |main )?(?:responsibilities|duties)(?: (?:and|&) (?:responsibilities|duties))?|what (?:you[’\x27]ll|you will) do)',
    'non_assessable': r'(?:about (?:us|the company|the role)|(?:company|role|job) (?:overview|summary|description)|benefits|what we offer|how to apply|location)',
}
HEADING_PATTERNS = {lane: re.compile(pattern, re.I) for lane, pattern in HEADINGS.items()}
UMBRELLA = re.compile(r'\b(?:in|of|from) the following(?: (?:areas|fields|skills|domains|technologies))?(?: is required)?\s*[:.]?$', re.I)
INVITATION = re.compile(r'\b(?:fresh graduates?|applicants changing careers|early[- ]career (?:candidates|developers))\b.{0,90}\b(?:welcome(?:d| to apply)?|encouraged to apply)\b', re.I)
COMPANY_CONTEXT = re.compile(r'^(?:we are (?:seeking|looking for|hiring)|we (?:offer|provide|believe|bring|work with|use)|this role is (?:suitable|ideal)|as an? .{0,70}, you will work alongside)\b', re.I)
EXTERNAL = re.compile(r'\b(?:available|able) to start\b|\b(?:work authori[sz]ation|visa sponsorship|security clearance)\b', re.I)
PROFICIENCY = re.compile(r'\b(?:basic|working|intermediate|advanced|strong|deep|expert|good|solid) (?:knowledge|understanding|proficiency|foundation|skills?)\b', re.I)
OPTIONAL = re.compile(v1.PREFERRED.pattern + r'|\b(?:is an advantage|is beneficial|would be an advantage|optional)\b', re.I)
PRIOR_CANDIDATE = re.compile(r'\b(?:you (?:have|hold|possess|understand|know|are (?:comfortable|proficient|familiar))|applicants? (?:with|must have)|candidates? (?:with|should have))\b', re.I)
TIER = re.compile(r'\b(?:for (?:junior|senior|lead|entry[- ]level)|depending on (?:grade|level|seniority)|if applying for)\b|\((?:junior|senior|lead|entry[- ]level)(?: [^)]+)?\)', re.I)
THRESHOLD = re.compile(r'\b(?:(?:at least|minimum(?: of)?)\s+)?\d+\s*(?:\+|[-–]\s*\d+)?\s+years?\b', re.I)
BLOCK = frozenset({'p', 'li', 'div', 'ul', 'ol', 'br', 'section', 'article', 'tr', 'td', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'})
HIDDEN = frozenset({'script', 'style', 'noscript'})


@dataclass(frozen=True)
class SourceBlock:
    text: str
    raw_start: int
    raw_end: int
    line: int
    heading_level: int | None = None
    list_item: bool = False


class SourceHTML(HTMLParser):
    """Source offsets refer to unchanged Python string indices, including entities."""
    def __init__(self, raw):
        super().__init__(convert_charrefs=False)
        self.raw = raw
        self.line_starts = [0, *(m.end() for m in re.finditer('\n', raw))]
        self.fragments = []
        self.blocks = []
        self.heading_level = None
        self.list_item = False
        self.hidden = None

    def _position(self):
        line, column = self.getpos()
        return self.line_starts[line - 1] + column

    def _flush(self):
        if self.fragments:
            text = ' '.join(''.join(part[0] for part in self.fragments).split())
            if text:
                _, start, _, line = self.fragments[0]
                self.blocks.append(SourceBlock(text, start, self.fragments[-1][2], line,
                                               self.heading_level, self.list_item))
            self.fragments.clear()

    def handle_starttag(self, tag, attrs):
        if tag in HIDDEN:
            self._flush()
            self.hidden = tag
        elif not self.hidden and tag in BLOCK:
            self._flush()
            if tag.startswith('h'):
                self.heading_level = int(tag[1:])
            if tag == 'li':
                self.list_item = True

    def handle_endtag(self, tag):
        if self.hidden:
            if self.hidden == tag:
                self.hidden = None
        elif tag in BLOCK:
            self._flush()
            if tag.startswith('h'):
                self.heading_level = None
            if tag == 'li':
                self.list_item = False

    def _data(self, text, length):
        if text and not self.hidden:
            start = self._position()
            self.fragments.append((text, start, start + length, self.getpos()[0]))

    def handle_data(self, data):
        self._data(data, len(data))

    def _entity(self, entity):
        self._data(unescape(entity), len(entity))

    def handle_entityref(self, name):
        self._entity('&'+name+(';' if self.raw[self._position()+1+len(name):].startswith(';') else ''))

    def handle_charref(self, name):
        self.handle_entityref('#'+name)


def source_blocks(raw):
    if re.search(r'<(?:div|p|li|h[1-6]|section|article|ul|ol|strong|br)\b[^>]*>', raw, re.I):
        parser = SourceHTML(raw)
        parser.feed(raw)
        parser.close()
        parser._flush()
        return parser.blocks
    blocks = []
    offset = 0
    for line, text in enumerate(raw.splitlines(keepends=True), 1):
        marker = re.match(r'\s*(?:[-–—•·*►▪]|\d+[.)])\s+', text)
        begin = marker.end() if marker else len(text) - len(text.lstrip())
        end = len(text.rstrip())
        if begin < end:
            blocks.append(SourceBlock(text[begin:end], offset+begin, offset+end, line, list_item=bool(marker)))
        offset += len(text)
    return blocks


def heading_role(text):
    name = text.strip().rstrip(':').strip()
    return next((lane for lane, pattern in HEADING_PATTERNS.items() if pattern.fullmatch(name)), None)


def structured_source(raw):
    """Track explicit hierarchy and local parent introductions."""
    stack, output = [], []
    umbrella = None
    for block in source_blocks(raw):
        role = heading_role(block.text)
        is_heading = block.heading_level is not None or role is not None
        if is_heading:
            level = block.heading_level or (2 if stack and stack[-1][1] == 'core'
                                            and role in ('required', 'preferred') else 1)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, role, block.text))
            umbrella = None
        elif umbrella and not block.list_item:
            umbrella = None
        output.append((block, tuple(stack), is_heading, umbrella))
        if not is_heading and UMBRELLA.search(block.text):
            umbrella = block
    return output


def clause_relationship(text, parent_fraction=Fraction(1)):
    """Expose exact semicolon facets and a witness relationship, without allocating native score."""
    parts = []
    for match in re.finditer(r'[^;]+', text):
        part = match.group().strip()
        if part:
            start = match.start() + len(match.group()) - len(match.group().lstrip())
            parts.append((part, start, start+len(part)))
    fraction = parent_fraction / len(parts) if parts else Fraction()
    relation = ('alternative' if re.search(r'\b(?:either .+ or|one of the following|or equivalent)\b', text, re.I)
                else 'all' if re.search(r'\b(?:both .+ and|all of the following)\b', text, re.I)
                else 'unresolved')
    return {'relationship': relation, 'facets': [
        {'text': part, 'start': start, 'end': end, 'fraction': [fraction.numerator, fraction.denominator]}
        for part, start, end in parts]}


def classify_source(text, section, *, is_heading=False, umbrella=None):
    surface = v2.surface(text)
    explicit = bool(v2._explicit_mandatory(surface) or re.search(r'\b(?:is|are) a must\b|\bmust be (?:comfortable|proficient|able)\b', surface))
    optional = bool(OPTIONAL.search(surface))
    external = bool(v1.ELIGIBILITY.search(surface) or EXTERNAL.search(surface))
    threshold = THRESHOLD.findall(surface)
    aptitude = PROFICIENCY.search(surface)
    candidate = bool(v1.QUALIFICATION.search(surface) or v1.FAMILIARITY.search(surface)
                     or v3._COMPETENCY.search(surface) or v2.CANDIDATE_SKILL.search(surface)
                     or PRIOR_CANDIDATE.search(surface))
    duty = bool(v1.FUTURE.search(surface) or (section == 'supporting' and not candidate and v3._duty_verb(surface)))
    if is_heading or UMBRELLA.search(surface):
        lane, reason = 'non_assessable', 'heading_or_umbrella_introduction'
    elif external:
        lane, reason = ('non_assessable', 'optional_external_condition') if optional and not explicit else (
            ('ambiguous', 'mixed_external_condition') if optional else ('eligibility', 'external_applicant_condition'))
    elif len(threshold) > 1 or (threshold and TIER.search(surface)):
        lane, reason = 'ambiguous', 'conditional_experience_threshold'
    elif (v1.CONTEXT.search(surface) or COMPANY_CONTEXT.search(surface)
          or (INVITATION.search(surface) and (not explicit or re.match(r'^0[-–]\d+ years?', surface)))):
        lane, reason = 'non_assessable', 'employer_context_or_open_invitation'
    elif threshold and re.search(r'\b(?:encouraged|welcome) to apply\b', surface) and not explicit:
        lane, reason = 'ambiguous', 'nonbinding_experience_invitation'
    elif explicit and optional:
        lane, reason = 'ambiguous', 'mixed_mandatory_and_optional'
    elif explicit and not v1.FUTURE.search(surface):
        lane, reason = 'required', 'explicit_mandatory'
    elif optional or (section == 'preferred' and candidate):
        lane, reason = 'preferred', 'explicit_preference_or_preferred_section'
    elif duty:
        lane, reason = 'supporting', 'prospective_role_duty'
    elif section == 'non_assessable':
        lane, reason = 'non_assessable', 'context_section'
    elif candidate and re.search(r'\band (?:enjoy|love|are passionate about)\b', surface):
        lane, reason = 'ambiguous', 'mixed_competency_and_personal_preference'
    elif candidate:
        if section == 'required' or (umbrella and v2._explicit_mandatory(v2.surface(umbrella.text))):
            lane, reason = 'required', 'inherited_explicit_minimum'
        else:
            lane, reason = 'core', 'candidate_competency'
    else:
        lane, reason = 'ambiguous', 'candidate_modality_unresolved'
    return {'lane': lane, 'reason': reason, 'expectation': aptitude.group() if aptitude else None,
            'assessability': ('external' if external else 'context' if lane == 'non_assessable'
                              else 'unresolved' if lane == 'ambiguous' else 'resume_evidence_candidate'),
            'thresholds': threshold}


def build_scope(rows, raw_jd, *, policy=POLICY):
    """Source-bound overlay for investigation. The native evidence geometry is immutable."""
    if policy != POLICY:
        raise ValueError('Incorrect structural qualification policy')
    scope = v3.build_scope(rows, raw_jd)
    decisions = deepcopy(scope['decisions'])
    index = defaultdict(list)
    for block, headings, is_heading, umbrella in structured_source(raw_jd):
        index[block.line].append((block, headings, is_heading, umbrella))
    traces = {}
    for row in rows:
        rid = row['requirement_id']
        previous = decisions[rid]
        if previous['reason'] in ('invalid_atomic_weight', 'native_non_scoring'):
            continue
        origins = [p for p in row.get('source_provenance', ()) if p.get('contributes_scoring_allocation')]
        if len(origins) != 1:
            continue
        origin = origins[0]
        ground = origin.get('grounding') or {}
        wording = v2.surface(row['text'])
        matches = [record for record in index[ground.get('line_index')]
                   if v2.surface(record[0].text) == wording]
        if len(matches) != 1:
            continue
        block, headings, is_heading, umbrella = matches[0]
        section = next((role for _, role, _ in reversed(headings) if role), None)
        diagnostic = classify_source(block.text, section, is_heading=is_heading, umbrella=umbrella)
        traces[rid] = {'block': asdict(block), 'headings': headings,
                       'umbrella': asdict(umbrella) if umbrella else None,
                       'clause_structure': clause_relationship(block.text), **diagnostic}
        lane, reason = diagnostic['lane'], diagnostic['reason']
        facet_lanes = {classify_source(part['text'], section, umbrella=umbrella)['lane']
                       for part in traces[rid]['clause_structure']['facets']}
        if len(facet_lanes) > 1:
            continue
        if lane == 'ambiguous':
            if reason in ('conditional_experience_threshold', 'mixed_mandatory_and_optional', 'mixed_external_condition'):
                decisions[rid] = {'lane': lane, 'applied': 'unresolved', 'reason': reason, 'blocking': True}
            continue
        if previous['blocking'] and lane not in ('required', 'non_assessable', 'eligibility'):
            continue
        if row['importance'] == 'deal_breaker' and lane != 'required':
            continue
        # Safe new context, explicit modality, and otherwise unresolved competency.
        # Exact source is required to revise a legacy hard lane.
        optional_heading = lane == 'preferred' and section == 'preferred' and previous['lane'] == 'core'
        if lane in ('required', 'non_assessable', 'eligibility') or optional_heading or previous['lane'] == 'ambiguous':
            lane = 'deal_breaker' if row['importance'] == 'deal_breaker' else lane
            decisions[rid] = {'lane': lane, 'applied': lane, 'reason': reason, 'blocking': False}
    result = {**scope, 'policy': POLICY, 'decisions': decisions, 'structural_provenance': traces}
    del result['scope_sha256']
    return {**result, 'scope_sha256': v1._hash(result)}
