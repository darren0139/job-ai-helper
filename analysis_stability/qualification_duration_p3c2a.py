"""P3c.2a: conservative qualification and full-stack duration witnesses.

Only explicit tertiary/postgraduate qualification alternatives and numeric
full-stack development experience requirements are changed. No clock-dependent
inference, unrelated role aggregation, or score overrides outside those rows.
"""
from __future__ import annotations
import re
from decimal import Decimal
from tailoring.fullstack_direct_evidence_v312a14 import independent_fullstack_implementation

VERSION = "p3c2a-qualification-duration-v1"
LABELS = {"none": (0.0, 0), "weak": (0.20, 2),
          "transferable": (0.55, 3), "direct": (1.0, 5)}

def norm(value):
    return " ".join(str(value or "").casefold().split())

QUAL = re.compile(
    r"^(?:(?:a|an|relevant|recognised|recognized)\s+)?"
    r"(?P<level>postgraduate\s*(?:/|or)\s*tertiary|tertiary\s*(?:/|or)\s*postgraduate|tertiary|postgraduate)"
    r"\s+qualifications?(?:\s+in\s+(?P<fields>.+))?$", re.I
)
FIELDS = {
    "computer science": r"\bcomputer science\b",
    "engineering": r"\bengineering\b",
    "information systems": r"\binformation systems?\b",
    "information technology": r"\binformation technology\b",
    "mathematics": r"\bmathematics\b",
    "statistics": r"\bstatistics\b",
    "data science": r"\bdata science\b",
    "physics": r"\bphysics\b",
}
FIELD_LIST = r"(?:computer science|engineering|information systems?|information technology|mathematics|statistics|data science|physics)"
UNSPECIFIED_FIELD = r"(?:other\s+)?(?:related|relevant|quantitative\s*/\s*analytical|quantitative or analytical)\s+fields?"
INCOMPLETE = re.compile(r"\b(?:expected|anticipated|pursuing|candidate(?: for)?|in progress|ongoing|current(?:ly)?|not completed|incomplete|withdrawn|studying|pending|due to graduate)\b", re.I)
DEGREE = re.compile(r"\b(?:bachelor(?:'s)?|bsc|beng|ba|btech|master(?:'s)?|msc|meng|mba|ph\.?d\.?|doctorate|diploma|postgraduate certificate)\b", re.I)
POSTGRAD = re.compile(r"\b(?:master(?:'s)?|msc|meng|mba|ph\.?d\.?|doctorate|postgraduate\s+(?:diploma|certificate))\b", re.I)
MONTHS = {s.lower(): i for i, s in enumerate(
    ("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"), 1)}
MONTH_DATE = re.compile(r"(?P<month>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+(?P<year>(?:19|20)\d{2})", re.I)
ISO_MONTH = re.compile(r"(?P<year>(?:19|20)\d{2})-(?P<month>0[1-9]|1[0-2])")
FULLSTACK = re.compile(r"\bfull[\s-]*stack\b", re.I)
YEARS = re.compile(r"\b(?P<low>\d+(?:\.\d+)?)\s*(?:(?:[-–—]|to)\s*(?P<high>\d+(?:\.\d+)?)|\+)?\s*years?\b", re.I)
DURATION = re.compile(r"\b(?:for|over|at least|more than)\s+(\d+(?:\.\d+)?)\s+years?\s*$", re.I)
PROFESSIONAL = re.compile(r"\b(?:professional|commercial|industry|employment|work(?:ing)?)\s+(?:experience|full[\s-]*stack)\b", re.I)
ROLE = re.compile(r"\bfull[\s-]*stack\s+(?:software\s+|web\s+|application\s+)?(?:developer|engineer)\b", re.I)
NEGATIVE_SCOPE = re.compile(r"\b(?:preferred|desired|bonus|senior positions?|considered for|up to|less than|no more than|not required|without)\b", re.I)

def qualification_spec(text):
    match = QUAL.fullmatch(norm(text).strip(" .;"))
    if not match:
        return None
    fields = match.group("fields") or ""
    if fields:
        # Admit explicit named alternatives only; do not broaden a conjunctive
        # requirement or award credit for an unidentified related field.
        pieces = re.split(r"\s*(?:,|\bor\b)\s*", fields)
        if not all(re.fullmatch(rf"(?:{FIELD_LIST}|{UNSPECIFIED_FIELD})", p) for p in pieces if p):
            return None
        if not any(re.fullmatch(FIELD_LIST, p) for p in pieces):
            return None
    return {"postgraduate_only": match.group("level") == "postgraduate", "fields": fields}

def month_index(value):
    value = str(value or "").strip()
    m = MONTH_DATE.fullmatch(value)
    if m:
        return int(m.group("year"))*12 + MONTHS[m.group("month")[:3].lower()]-1
    m = ISO_MONTH.fullmatch(value)
    if m:
        return int(m.group("year"))*12 + int(m.group("month"))-1
    return None

def dated_interval(value):
    value = str(value or "").strip()
    # ISO dates contain hyphens; require a range separator between full dates.
    parts = re.split(r"\s+(?:-|–|—|to)\s+|\s*[–—]\s*", value, maxsplit=1, flags=re.I)
    if len(parts) != 2:
        return None
    start, end = (month_index(part) for part in parts)
    if start is None or end is None or end <= start:
        return None
    # Month precision: exclude both boundary months from proven elapsed time.
    # Never infer a current end date from the system clock.
    return (start+1, end) if end > start+1 else None

def union_months(intervals):
    total = 0
    end = -1
    for a,b in sorted(intervals):
        if b > end:
            total += max(0, b-max(a,end))
            end = b
    return total

def duration_spec(text):
    value = norm(text)
    if not (FULLSTACK.search(value) and re.search(r"\b(?:experience|development|developer)\b",value)):
        return None
    if NEGATIVE_SCOPE.search(value) or re.search(r"\b(?:and|plus|as well as|or)\b", value):
        return None
    matches = list(YEARS.finditer(value))
    if len(matches) != 1:
        return None
    m = matches[0]
    low = Decimal(m.group("low"))
    if low <= 0 or low > 50 or (m.group("high") and Decimal(m.group("high")) < low):
        return None
    # The lower bound of an explicit range is the minimum. Strict > is not >=.
    strict = bool(re.search(r"(?:more than|over|greater than|>)\s*$", value[:m.start()]))
    return {"minimum_months": low*12, "strict": strict, "professional_only": bool(PROFESSIONAL.search(value))}

def visible(value, raw):
    # A structured row must be traceable to the printed document when available.
    # Line wrapping is harmless, punctuation and word order are not invented.
    def clean(s):
        return " ".join(re.findall(r"[\w+#]+", norm(s)))
    v=clean(value)
    return bool(v) and (not raw or v in clean(raw))

def education_witness(spec, profile, index, raw):
    wanted = {name for name, pattern in FIELDS.items() if re.search(pattern, spec["fields"])}
    for i, item in enumerate(profile.get("education") or []):
        if not isinstance(item,dict):
            continue
        degree = str(item.get("degree") or "")
        date = str(item.get("graduation_date") or "")
        if not DEGREE.search(degree) or INCOMPLETE.search(degree+" "+date):
            continue
        if spec["postgraduate_only"] and not POSTGRAD.search(degree):
            continue
        if wanted and not any(re.search(FIELDS[name],degree,re.I) for name in wanted):
            continue
        if not visible(degree,raw):
            continue
        # A degree title by itself is not attendance/completion evidence.
        # Accept the document's stated graduation date or explicit completion.
        if not (month_index(date) is not None or re.fullmatch(r"(?:19|20)\d{2}",date.strip())
                or re.search(r"\b(?:awarded|graduated|completed|conferred)\b", degree+" "+date,re.I)):
            continue
        if date and not visible(date,raw):
            continue
        # Check the printed degree neighbourhood for an explicit future/
        # incomplete qualifier that a structured extraction might have omitted.
        if raw:
            compact=norm(raw)
            loc=compact.find(norm(degree))
            if loc>=0 and INCOMPLETE.search(compact[max(0,loc-45):loc+len(norm(degree))+45]):
                continue
        row=index.get(f"resume_profile.education[{i}]")
        if row:
            return row
    return None

def experience_witnesses(spec, profile, index, raw):
    witnesses=[]
    intervals=[]
    explicit_months=Decimal(0)
    for section in ("experience","projects"):
        if section=="projects" and spec["professional_only"]:
            continue
        for i,item in enumerate(profile.get(section) or []):
            if not isinstance(item,dict):
                continue
            prefix=f"resume_profile.{section}[{i}]"
            title=str(item.get("title") or "")
            date=str(item.get("date") or "")
            # A CI/CD pipeline, isolated frontend/back-end mentions, and a
            # skills list cannot substitute for implementing an application.
            found=[]
            for k,bullet in enumerate(item.get("bullets") or []):
                if not isinstance(bullet,str) or not independent_fullstack_implementation(bullet) or not visible(bullet,raw):
                    continue
                witness=index.get(f"{prefix}.bullets[{k}]")
                if witness:
                    found.append(witness)
                duration_text=bullet.rstrip(" .")
                duration=DURATION.search(duration_text) if len(re.split(r"[.;]",duration_text))==1 else None
                if duration and witness:
                    explicit_months=max(explicit_months, Decimal(duration.group(1))*12)
            if not found:
                continue
            witnesses.extend(found[:1])
            # Dated project windows are useful context but do not prove
            # continuous full-stack work for the whole period. Only a clearly
            # full-stack employment role with a dated heading can establish an
            # interval here; academic/project work can establish duration via
            # an explicit activity-duration witness above.
            heading=index.get(prefix)
            interval=dated_interval(date)
            if section=="experience" and ROLE.search(title) and heading and interval and visible(title,raw) and visible(date,raw):
                intervals.append(interval)
                witnesses.append(heading)
    # Contextual witnesses establish activity only, never duration.
    if not witnesses:
        from analysis_stability.context_stack_p3c2 import contextual_activity
        for section in ("experience","projects"):
            if section == "projects" and spec["professional_only"]:
                continue
            for i,item in enumerate(profile.get(section) or []):
                if not isinstance(item,dict):
                    continue
                for k,bullet in enumerate(item.get("bullets") or []):
                    if isinstance(bullet,str) and visible(bullet,raw) and contextual_activity(bullet):
                        witness=index.get(f"resume_profile.{section}[{i}].bullets[{k}]")
                        if witness:
                            witnesses.append(witness)
                            break
    months=max(Decimal(union_months(intervals)),explicit_months)
    direct=(months>spec["minimum_months"] if spec["strict"] else months>=spec["minimum_months"])
    if direct and witnesses:
        return "direct",witnesses,months
    return ("transferable" if witnesses else "none"),witnesses,months

def apply_policy(rows, evidence_index, profile, raw, *, coverage, similarity, acronym_map):
    index={r["source"]:r for r in evidence_index if r.get("source")}
    audit=[]
    for row in rows:
        if row.get("score_eligible") is False or row.get("evidence_eligible") is False:
            continue
        text=row.get("atomic_focus") or row.get("text") or ""
        q=qualification_spec(text)
        d=duration_spec(text)
        if q:
            witness=education_witness(q,profile or {},index,raw)
            label,witnesses=("direct",[witness]) if witness else ("none",[])
            reason="stated_relevant_qualification" if witness else "qualification_level_field_or_completion_not_established"
            details={"kind":"qualification","postgraduate_only":q["postgraduate_only"]}
        elif d:
            label,witnesses,months=experience_witnesses(d,profile or {},index,raw)
            reason={"direct":"documented_scoped_duration","transferable":"fullstack_activity_without_sufficient_duration","none":"no_independent_fullstack_activity_witness"}[label]
            details={"kind":"fullstack_duration","minimum_months":str(d["minimum_months"]),"documented_months":str(months),"professional_only":d["professional_only"],"strict_minimum":d["strict"]}
        else:
            continue
        previous=row.get("match_label","none")
        # Replace incompatible upstream evidence rather than just capping the
        # old CI/CD witness. Preserve canonical identity and requirement weight.
        proof=[{**w,"reason":reason} for w in witnesses]
        joined=" ".join(w["text"] for w in proof)
        cov,overlap=coverage(row["text"],joined,acronym_map) if proof else (0.0,0)
        sim=similarity(row["text"],joined,acronym_map) if proof else 0.0
        for w in proof:
            w["evidence_similarity"]=f"{coverage(row['text'],w['text'],acronym_map)[0]:.3f}"
        for key in ("capability_evidence_reselection","capability_none_recovery","capability_taxonomy_cap_reason",
                    "v312a17_policy_audit","v312a14_candidate_audit","v312b219b_policy_audit",
                    "v312b219c_policy_audit","b229_recognition"):
            row.pop(key,None)
        receipt={"policy_version":VERSION,"requirement_id":row.get("requirement_id"),
                 "previous_label":previous,"result":label,"reason":reason,**details,
                 "witness_ids":[w["evidence_id"] for w in proof]}
        row.update(match_label=label,match_value=LABELS[label][0],evidence_strength=LABELS[label][1],
                   evidence=proof,match_source=VERSION if proof else "missing",
                   match_coverage=round(cov,3),match_overlap_count=overlap,match_similarity=round(sim,3),
                   p3c2a_qualification_duration=receipt)
        audit.append(receipt)
    return audit
