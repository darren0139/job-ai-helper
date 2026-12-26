"""Contextual human evidence for interpersonal and ownership requirements."""
from __future__ import annotations

import re

VERSION = "v312b229d-interpersonal-evidence-v2"

# The receiver or collaborator must be human. A network topic in the same
# sentence remains legitimate when the action explicitly involves people.
_PEOPLE = (
    r"(?:[\w-]+ ){0,4}(?:people|peers?|colleagues?|coworkers?|co-workers?|stakeholders?|"
    r"clients?|customers?|users?|managers?|supervisors?|executives?|students?|mentors?|"
    r"developers?|engineers?|designers?|analysts?|scientists?|teammates?|staff|members?|"
    r"teams?|departments?|committees?|volunteers?|contributors?)\b"
)
_ACTOR = r"\b(?:collaborat\w*|coordinat\w*|partner\w*|work(?:ed|ing|s)?|assist\w*|help(?:ed|ing|s)?|"
_ACTOR += r"co-[\w-]+|communicat\w*|present\w*|brief\w*|report(?:ed|ing|s)?|explain\w*|"
_ACTOR += r"writ\w*|wrote|author\w*|led|lead(?:ing|s)?|mentor\w*|supervis\w*|manag\w*|"
_ACTOR += r"join\w*|participat\w*|contribut\w*|own(?:ed|ing|s)?)\b"
_ACTION = re.compile(_ACTOR, re.I)
_COMMUNICATE = re.compile(
    r"\b(?:communicat\w*|present\w*|brief\w*|report(?:ed|ing|s)?|explain\w*|shared|"
    r"discuss\w*|deliver\w* (?:a )?(?:report|presentation)|wrote|writ\w*|author\w*|"
    r"document(?:ed|ing))\b[^.;\n]{0,96}?\b(?:to|with|for)\s+(?P<audience>" + _PEOPLE + ")", re.I,
)
_COLLABORATE = re.compile(
    r"\b(?:collaborat\w*|coordinat\w*|partner\w*|work(?:ed|ing|s)?|liais\w*|"
    r"co-(?:design|develop|author|creat)\w*)\b[^.;\n]{0,70}?\b(?:with|alongside)\s+(?P<audience>" + _PEOPLE + ")"
    r"|\b(?:assist\w*|help(?:ed|ing|s)?)\s+(?P<helped>" + _PEOPLE + ")"
    r"|\b(?:participat\w*|contribut\w*)[^.;\n]{0,45}?\b(?:in|to)\s+(?:[\w-]+ ){0,3}"
    r"(?:team[- ]based|team\s+(?:development|delivery|effort))\b", re.I,
)
_MEMBERSHIP = re.compile(
    r"\b(?:member of|part of|worked in|joined)\s+(?:[\w-]+ ){0,4}(?:team|committee|working group)\b", re.I,
)
_CROSS = re.compile(
    r"\b(?:cross[- ]functional|interdisciplinary|multidisciplinary|cross[- ]departmental|"
    r"different (?:functions|disciplines|departments)|multiple departments|"
    r"engineering and design|design and engineering)\b", re.I,
)
_OFFICE = re.compile(r"\b(?:cross[- ]office|inter[- ]office|different offices|regional offices)\b", re.I)
_ROLES = re.compile(
    r"\b(analyst|scientist|designer|engineer|developer|manager|executive|supervisor|researcher)s?\b", re.I,
)
_STAKEHOLDER = re.compile(r"\b(?:stakeholders?|clients?|customers?|executives?|business owners?)\b", re.I)
_LEAD = re.compile(
    r"\b(?:led|lead(?:ing|s)?|supervis\w*|mentor\w*|managed)\s+"
    r"(?P<audience>(?:(?:a|an|the|our|my)\s+)?"
    r"(?:(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|several|multiple)\s+)?"
    r"(?:(?:junior|senior|new|technical|software|engineering|distributed|remote|"
    r"cross[- ]functional|multidisciplinary)\s+)*"
    r"(?:people|teams?|staff|engineers?|developers?|designers?|analysts?|scientists?|students?|"
    r"colleagues?|volunteers?|contributors?|members?))\b", re.I,
)
_OWN = re.compile(
    r"\b(?:owned|took ownership of|assumed responsibility for|(?:was|were) (?:responsible|accountable) for)"
    r"\s+(?:the\s+)?[\w-]+\s+[\w-]+", re.I,
)
_WRITTEN = re.compile(r"\b(?:wrote|written|writing|authored|documented|emailed|written report)\b", re.I)
_VERBAL = re.compile(r"\b(?:present\w*|brief\w*|spoke|spoken|verbally|discuss\w*)\b", re.I)
_ENDPOINT = re.compile(
    r"\b(?:TCP|UDP|HTTP|TLS|API|RPC|database|server|socket|software|CLI|gRPC)\s+(?:\w+\s+)?clients?\b"
    r"|\busers? of (?:the )?(?:API|service)\b", re.I,
)
_CLIENT_TRANSPORT = re.compile(r"^\s+(?:via|over|using)\s+(?:a[n]?\s+)?(?:TCP|UDP|HTTP|TLS|API|RPC|socket)\b", re.I)
_NEGATED = re.compile(r"\b(?:never|did not|didn['’]t|without having)\s+" + _ACTOR, re.I)
_TECHNICAL_REQUEST = re.compile(
    r"\b(?:inter[- ]process|inter[- ]service|network|wireless|UDP|TCP|API|protocol|serial|socket)"
    r"(?:[- /][\w-]+){0,2}\s+(?:communication|coordination|integration)\b"
    r"|\bcommunication between (?:\w+ ){0,3}(?:components|services|systems|processes|servers)\b", re.I,
)
_TECHNICAL_DELIVERABLE = re.compile(
    r"\b(?:to|on)\s+(?:implement|integrate|build|deploy|troubleshoot|test|design|develop)\b"
    r"|\b(?:systems?|software) integration\b", re.I,
)
_COMM_REQUEST = re.compile(
    r"\b(?:communication|interpersonal|presentation)\s+skills?\b|"
    r"\b(?:verbal|written|oral|interpersonal|stakeholder|effective|clear|strong|excellent|good)\s+communication\b|"
    r"\b(?:communicat\w*|present\w*|explain\w*)\b[^.;\n]{0,90}\b(?:to|with)\s+" + _PEOPLE, re.I,
)
_TEAM_REQUEST = re.compile(
    r"\b(?:teamwork|team player|work(?:ing)? (?:closely )?(?:in|with)(?: a| the)? teams?|"
    r"team[- ]based (?:work|development)|collaboration skills?|collaborat\w*\s+(?:closely\s+)?with\s+" + _PEOPLE + "|"
    r"coordinat\w*[^.;\n]{0,70}\bwith\s+" + _PEOPLE + ")", re.I,
)
_OWN_REQUEST = re.compile(
    r"\b(?:take|takes|taking|demonstrate|demonstrates|demonstrated|strong|sense of)\s+(?:full\s+)?ownership\b"
    r"|\bownership and (?:responsibility|accountability)\b", re.I,
)
_LEAD_REQUEST = re.compile(
    r"\b(?:leadership (?:skills?|experience|ability)|(?:team|people) leadership|"
    r"lead(?:ing)?\s+(?:[\w-]+\s+){0,3}(?:teams?|engineers?|staff)|mentoring skills)\b", re.I,
)
_INNOVATION_REQUEST = re.compile(r"\b(?:innovative|innovation|creative|creativity|novelty)\b", re.I)
_INITIATIVE_REQUEST = re.compile(r"\b(?:proactive|initiative|self[- ]starter|self[- ]motivated)\b", re.I)
_INNOVATION_EVIDENCE = re.compile(
    r"\b(?:innovated|innovating|invented|novel|original approach|new approach|created a new)\b", re.I,
)
_INITIATIVE_EVIDENCE = re.compile(
    r"\b(?:proactiv\w*|took the initiative|took initiative|initiated|anticipated|self[- ]starter)\b", re.I,
)


def requirement_facets(row):
    """Identify behavioral requests while leaving separate technical tasks intact."""
    if row.get("explicit_only_requirement") or row.get("credential_policy"):
        return ()
    text = str(row.get("atomic_focus") or row.get("text") or "")
    parent = str(row.get("parent_text") or text)
    if _TECHNICAL_DELIVERABLE.search(parent):
        return ()
    communication = bool(_COMM_REQUEST.search(text) or re.search(r"\bcommunication\s+(?:and|or)\s+(?:teamwork|collaboration)\b", text, re.I))
    membership = bool(re.search(r"\b(?:team membership|member of (?:a |the )?team)\b", text, re.I))
    teamwork = bool(_TEAM_REQUEST.search(text) or (
        (_CROSS.search(text) or _OFFICE.search(text) or _STAKEHOLDER.search(text))
        and re.search(r"\b(?:collaboration|coordination)\b", text, re.I)
    ))
    # A transport capability can explicitly use the word communication.
    if _TECHNICAL_REQUEST.search(text) and not re.search(
            r"\b(?:teamwork|interpersonal|stakeholders?|colleagues?)\b", text, re.I):
        return ()
    facets = []
    if communication:
        if _STAKEHOLDER.search(text):
            facets.append("stakeholder_communication")
        explicit_channels = re.search(r"\b(?:written|verbal|oral)\b", text, re.I)
        if explicit_channels:
            if re.search(r"\bwritten\b", text, re.I):
                facets.append("written_communication")
            if re.search(r"\b(?:verbal|oral)\b", text, re.I):
                facets.append("verbal_communication")
        if not _STAKEHOLDER.search(text) and not explicit_channels:
            facets.append("communication")
    if membership:
        facets.append("team_membership")
    if teamwork:
        occupations = tuple(dict.fromkeys(match.group(1).lower() for match in _ROLES.finditer(text)))
        if _CROSS.search(text) or len(occupations) > 1:
            facets.append("cross_functional_collaboration")
        elif _OFFICE.search(text):
            facets.append("cross_office_collaboration")
        elif _STAKEHOLDER.search(text):
            facets.append("stakeholder_collaboration")
        else:
            facets.append("teamwork")
        facets.extend("collaborate_with_" + role for role in occupations)
    if _LEAD_REQUEST.search(text):
        facets.append("leadership")
    if _OWN_REQUEST.search(text):
        facets.append("ownership")
    if _INNOVATION_REQUEST.search(text):
        facets.append("innovation")
    if _INITIATIVE_REQUEST.search(text):
        facets.append("initiative")
    return tuple(facets)


def has_activity(text):
    return bool(_ACTION.search(text) or _MEMBERSHIP.search(text))


def _human_match(pattern, clause):
    for match in pattern.finditer(clause):
        audience = match.groupdict().get("audience") or match.groupdict().get("helped") or ""
        if _ENDPOINT.search(audience) or (re.search(r"\bclients?\b", audience, re.I)
                                        and _CLIENT_TRANSPORT.search(clause[match.end():])):
            continue
        return match
    return None


def evaluate(facets, text, *, experience):
    if not experience:
        return None
    requested = set(facets)
    best = None
    for clause in re.split(r"[;\n]|\.(?=\s+[A-Z])", text):
        if _NEGATED.search(clause):
            continue
        matches = set()
        related = set()
        communication = _human_match(_COMMUNICATE, clause)
        collaboration = _human_match(_COLLABORATE, clause)
        if communication:
            matches.add("communication")
            if _STAKEHOLDER.search(communication.group("audience")):
                matches.add("stakeholder_communication")
            if _WRITTEN.search(communication.group(0)):
                matches.add("written_communication")
            if _VERBAL.search(communication.group(0)):
                matches.add("verbal_communication")
            related.update({"stakeholder_communication", "written_communication", "verbal_communication"})
        member = bool(_MEMBERSHIP.search(clause))
        if member or collaboration:
            matches.add("team_membership")
        if collaboration:
            matches.add("teamwork")
            audience = collaboration.group("audience") or collaboration.group("helped") or ""
            occupations = {match.group(1).lower() for match in _ROLES.finditer(audience)}
            matches.update("collaborate_with_" + role for role in occupations)
            if _CROSS.search(clause) or len(occupations) > 1:
                matches.add("cross_functional_collaboration")
            if _OFFICE.search(clause):
                matches.add("cross_office_collaboration")
            if _STAKEHOLDER.search(audience):
                matches.add("stakeholder_collaboration")
            related.update({"cross_functional_collaboration", "cross_office_collaboration", "stakeholder_collaboration"})
        if _human_match(_LEAD, clause):
            matches.add("leadership")
        if _OWN.search(clause):
            matches.add("ownership")
        if _INNOVATION_EVIDENCE.search(clause):
            matches.add("innovation")
        if _INITIATIVE_EVIDENCE.search(clause):
            matches.add("initiative")
        if requested <= matches:
            return "direct", "demonstrated_requested_interpersonal_action"
        if requested & matches:
            best = (1, "transferable", "demonstrated_part_of_interpersonal_requirement")
        elif best is None and (requested & related or ("teamwork" in requested and member)):
            best = (0, "weak", "related_human_activity_or_expressed_membership")
    return best[1:] if best else None

