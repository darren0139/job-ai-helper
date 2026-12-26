"""B249d: read actual generated DOCX project paragraphs, never mutate content."""
import hashlib
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile
from docx.opc.exceptions import PackageNotFoundError
from itertools import combinations
from collections import Counter
from docx import Document
from tailoring.phase9f_bullet_redundancy import VERSION as RELATIONSHIP_VERSION, achievement_relationship

VERSION = "project-document-uniqueness-v5-tabless-headings+" + RELATIONSHIP_VERSION

def _is_tabless_project_heading(paragraphs, index, text, bold_heading):
    """Recognize valid bold Normal project headings without tab-separated dates.

    Avoids misclassifying arbitrary bold paragraphs by requiring a non-empty,
    non-heading shape followed by either a project bullet or a non-bold
    metadata/context line (e.g. stacked tools/team/date line).
    """
    if not bold_heading or not text or text.startswith("•") or len(text) > 160:
        return False
    if text.casefold().rstrip(":") in {
        "projects", "skills", "technical skills", "education",
        "employment", "work experience", "experience", "certifications",
        "additional information",
    }:
        return False
    # Look ahead to the next non-empty paragraph.
    for nxt in paragraphs[index + 1:]:
        ntext = " ".join(nxt.text.split())
        if not ntext:
            continue
        if nxt.style.name == "Resume Bullet" or ntext.startswith("•"):
            return True
        nxt_bold = bool(nxt.runs and nxt.runs[0].bold)
        if not nxt_bold and nxt.style.name in {"Normal", "Resume Context"}:
            return True
        return False
    return False


def audit_bytes(data, *, expected_projects=None):
    result = {"version": VERSION, "document_sha256": hashlib.sha256(data).hexdigest(), "confirmed": [], "partial_overlaps": [], "style_warnings": [], "project_count": 0, "bullet_count": 0}
    from tailoring.claim_observations_b250a import analyze_project, VERSION as claim_version
    contexts = {}
    active = False
    projects = []
    current = None
    incomplete = False
    ended = False
    paragraphs = Document(BytesIO(data)).paragraphs
    # Plain Word layout: exact section markers, explicit List Bullet styles.
    plain = any(p.style.name == "Normal" and p.text.strip().casefold() == "projects"
                and not (p.runs and p.runs[0].bold) for p in paragraphs)
    if plain:
        active = False
        seen = False
        for p in paragraphs:
            text = " ".join(p.text.split())
            if not text:
                continue
            style = p.style.name
            if style == "Normal" and text.casefold() == "projects":
                if seen:
                    incomplete = True
                seen = active = True
                continue
            if not active:
                continue
            if style == "Normal" and text.casefold() in {"skills", "education", "employment", "work experience", "certifications"}:
                ended = True
                break
            if style == "List Bullet":
                if current is None:
                    incomplete = True
                else:
                    current[1].append(text)
            elif style == "Normal":
                if current is not None and not current[1]:
                    incomplete = True
                current = (text, [])
                projects.append(current)
                contexts[id(current)] = []
            else:
                incomplete = True
    for idx, p in enumerate([] if plain else paragraphs):
        style = p.style.name
        text = " ".join(p.text.split())
        bold_heading = bool(p.runs and p.runs[0].bold)
        if active and (style == "Resume Section" or (style == "Normal" and bold_heading and text.casefold() in {"skills", "technical skills", "education", "work experience", "certifications", "additional information"})):
            ended = True
            break
        if style == "Resume Section" or (style == "Normal" and bold_heading and text.casefold() == "projects"):
            active = text.casefold() == "projects"
            current = None
        elif active and (
            style == "Resume Entry"
            or (style == "Normal" and bold_heading and "\t" in p.text)
            or (style == "Normal" and _is_tabless_project_heading(paragraphs, idx, text, bold_heading))
        ):
            current = (p.text.split("\t")[0].strip(), [])
            projects.append(current)
            contexts[id(current)] = []
        elif active and (style == "Resume Bullet" or text.startswith("•")):
            if current is None or not text.lstrip("• "):
                incomplete = True
            else:
                current[1].append(text.lstrip("• "))
        elif active and text and (current is None or bold_heading):
            incomplete = True
        elif active and text and current is not None:
            contexts[id(current)].append(text)
    result["claim_observations_b250a"] = {"version": claim_version, "findings": [f for project in projects for f in analyze_project(project[0], contexts.get(id(project), []), project[1])]}
    result["project_count"] = len(projects)
    result["bullet_count"] = sum(len(b) for _, b in projects)
    if expected_projects is not None:
        exp_rows = [r for r in expected_projects if isinstance(r, dict)]
        exp_count = len(exp_rows)
        exp_bullets = sum(len(r.get("draft_bullets") or r.get("bullets") or []) for r in exp_rows)
        result["expected_project_count"] = exp_count
        result["expected_bullet_count"] = exp_bullets
        if result["project_count"] != exp_count or result["bullet_count"] != exp_bullets:
            incomplete = True
            result["readback_mismatch"] = True
    for title, bullets in projects:
        for x, y in combinations(bullets, 2):
            relationship = achievement_relationship(x, y)
            if relationship in {"equivalent", "left_subsumes", "right_subsumes"}:
                result["confirmed"].append({"project": title, "bullets": [x, y],
                                            "kind": "exact" if x == y else "reviewed_equivalent",
                                            "relationship": relationship})
            elif relationship == "partial_overlap":
                result["partial_overlaps"].append({"project": title, "bullets": [x, y]})
        for verb, count in Counter(b.split()[0].casefold() for b in bullets).items():
            if count > 1:
                result["style_warnings"].append({"project": title, "opening_word": verb, "count": count})
    if result["confirmed"]:
        result["status"] = "confirmed_duplicates"
    elif result.get("readback_mismatch"):
        result["status"] = "incomplete_project_readback"
    elif ended and not incomplete and projects and all(b for _, b in projects):
        result["status"] = "checked"
    else:
        result["status"] = "unsupported_layout_or_no_projects"
    return result

def audit_path(path, expected_sha, *, expected_projects=None):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha:
        raise ValueError("Final DOCX changed before uniqueness audit")
    return audit_bytes(data, expected_projects=expected_projects)


def audit_fit(fit, *, expected_projects=None):
    """Read exact fitted bytes, with an explicit unavailable result on read failure."""
    try:
        data = Path(fit["docx_path"]).read_bytes()
        if fit.get("docx_sha256") and hashlib.sha256(data).hexdigest() != fit["docx_sha256"]:
            raise ValueError("Fitted DOCX identity changed")
        if expected_projects is None:
            proj_payload = fit.get("tailored_projects_used") or {}
            expected_projects = proj_payload.get("recommended_projects") if isinstance(proj_payload, dict) else None
        return audit_bytes(data, expected_projects=expected_projects)
    except (OSError, KeyError, TypeError, ValueError, BadZipFile, PackageNotFoundError) as exc:
        return {"version": VERSION, "status": "unavailable", "confirmed": [], "reason": str(exc)}

def fitted_document(generation):
    fit = generation.get("fit_result") or {}
    if fit.get("docx_path"):
        return fit
    path = generation.get("docx_path") or generation.get("stored_docx_path")
    return {**fit, "docx_path": path} if path else fit


def receipt_policy_is_current(verification, generation):
    """A fitted document receipt must bind the current uniqueness policy and exact bytes."""
    fit = fitted_document(generation)
    authority = verification.get("document_analysis") or {}
    if not (authority or fit.get("docx_path")):
        return True
    audit = verification.get("b249d_uniqueness") or {}
    digest = audit.get("document_sha256")
    if (audit.get("version") != VERSION
            or audit.get("status") not in {"checked", "confirmed_duplicates", "unsupported_layout_or_no_projects"}
            or not isinstance(digest, str) or len(digest) != 64
            or (authority and digest != authority.get("final_document_sha256"))):
        return False
    try:
        return hashlib.sha256(Path(fit["docx_path"]).read_bytes()).hexdigest() == digest
    except (OSError, KeyError, TypeError):
        return False
