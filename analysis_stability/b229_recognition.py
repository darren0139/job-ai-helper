"""Visible, single-witness recognition for data work and Unix-like environments."""
from __future__ import annotations

from dataclasses import dataclass, replace
import re

from analysis_stability import b229_interpersonal
from tailoring.phase9f_scoring_policy_registry_v312b2190 import NATIVE_POLICY_ACTIVE

DATA_VERSION = "v312b229c-data-activity-v1"
ENVIRONMENT_VERSION = "v312b229b-linux-unix-v1"
LABEL_ORDER = {"weak": 1, "transferable": 2, "direct": 3}
EVIDENCE_STRENGTH = {"none": 0, "weak": 2, "transferable": 3, "direct": 5}

_INTEGRATION = re.compile(
    r"\b(?:data integration|data ingestion|integrat(?:e|es|ed|ing) (?:[\w-]+ ){0,3}data|"
    r"ingest(?:s|ed|ing)? (?:[\w-]+ ){0,3}(?:data|records|documents|files))\b", re.I,
)
_ETL = re.compile(r"\b(?:ETL|ELT|extract(?:ion)?[, /-]+transform(?:ation)?[, /-]+load(?:ing)?)\b", re.I)
_PIPELINE = re.compile(r"\bdata (?:processing |ingestion |integration )?pipelines?\b", re.I)
_PIPELINE_OPERATION = re.compile(
    r"\b(?:monitor\w*|troubleshoot\w*|diagnos\w*|alert\w*|observability|data quality)\b", re.I,
)
_FAMILIES = {
    "database": re.compile(r"\b(?:databases?|relational stores?|PostgreSQL|Postgres|SQLite|MySQL|SQL Server|"
                           r"MongoDB|DynamoDB|Amazon RDS|RDS)\b", re.I),
    "api": re.compile(r"\b(?:APIs?|REST endpoints?|webhooks?|GraphQL)\b", re.I),
    "files": re.compile(r"\b(?:files?|documents?|PDFs?|CSVs?|JSON|XML|Parquet|spreadsheets?)\b", re.I),
}
_WAREHOUSE = re.compile(r"\b(?:data warehous(?:e|es|ing)|Snowflake|BigQuery|Redshift)\b", re.I)
_FAMILIARITY = re.compile(r"\b(?:understand(?:ing)?|knowledge|familiarity|familiar|exposure|concepts|basics)\b", re.I)
_ACTION = re.compile(
    r"\b(?:build|built|develop|developed|implement|implemented|design|designed|creat(?:e|ed)|"
    r"writ(?:e|ten)|wrote|maintain(?:ed)?|orchestrat(?:e|ed)|automate(?:d)?|operat(?:e|ed)|"
    r"monitor(?:ed)?|deploy(?:ed)?|configur(?:e|ed)|provision(?:ed)?|set up)\b", re.I,
)
_DATA_FLOW = re.compile(
    r"\b(?:ingest\w*|extract\w*|collect\w*|import\w*|transform\w*|normaliz\w*|normalis\w*|"
    r"pars(?:e|ed|ing)|index(?:ed|ing|es)?|sync(?:ed|hroniz\w*|hronis\w*)?|"
    r"process(?:ed|ing|es)?|stream(?:ed|ing)?|transmit(?:ted|ting)?|send(?:s|ing)?|sent|"
    r"fetch\w*|retriev\w*|load(?:ed|ing)?)\b", re.I,
)
_TRANSFER = re.compile(r"\b(?:migrat\w*|replicat\w*|synchroniz\w*|synchronis\w*|sync(?:ed|ing)?)\b", re.I)
_DATA_OBJECT = re.compile(
    r"\b(?:data|datasets?|records?|rows?|payloads?|events?|metrics|telemetry|responses?|documents?|"
    r"JSON|CSV|XML|PDFs?|Parquet|spreadsheets?)\b", re.I,
)
_DB_WORK = re.compile(
    r"\b(?:schema|migrations?|SQL quer(?:y|ies)|indexed|queries|persistence|stored|persisted|"
    r"CRUD|transactions?|database connectivity|database instances?|database deployment)\b", re.I,
)
_ASSET = re.compile(r"\b(?:game assets?|asset (?:brows\w*|navigation|management)|content browser|pathfinding)\b", re.I)
_GENERIC_FILE = re.compile(r"\b(?:SSH|SFTP|WinSCP|SCP|file (?:transfer|management)|copy(?:ing|ied)? files)\b", re.I)
_EDUCATIONAL = re.compile(r"\b(?:coursework|tutorial|training|learning|studied|familiar with|knowledge of)\b", re.I)
_NEGATED = re.compile(
    r"\b(?:no|without|never)\s+(?:prior |practical |hands-on )?(?:experience|involvement|access)\b|"
    r"\b(?:did not|never|didn['’]t)\s+(?:migrat\w*|integrat\w*|ingest\w*|extract\w*|transform\w*|"
    r"collect\w*|deploy\w*|implement\w*|administ\w*|troubleshoot\w*|use[ds]?)\b", re.I,
)
_LINUX = re.compile(r"\b(?:linux|ubuntu|debian|rhel|red hat enterprise linux|centos|fedora)\b", re.I)
_UNIX = re.compile(r"\b(?:unix|freebsd|openbsd|solaris|aix|hp-ux)\b", re.I)
_ADMIN = re.compile(r"\b(?:administ\w*|system administration|patch(?:ed|ing)?|harden(?:ed|ing)?|"
                    r"provision(?:ed|ing)?|(?:manage|managed|maintain|maintained|operate|operated) (?:\w+ ){0,4}"
                    r"(?:servers?|clusters?|fleet|hosts?|environments?))\b", re.I)
_DIAGNOSE = re.compile(r"\b(?:troubleshoot\w*|troubleshot|diagnos\w*|debug\w*|resolv\w* (?:\w+ ){0,4}"
                       r"(?:incidents?|outages?|faults?|failures?))\b", re.I)
_OS_SCOPE = re.compile(
    r"\b(?:linux|unix)[ -](?:systems?|environments?|servers?|administration|cli|shell|command line)\b", re.I,
)
_PRODUCTION = re.compile(r"\b(?:production|live service|on.call)\b", re.I)
_NAMED_OS = re.compile(r"\b(?:linux|unix)\b", re.I)


@dataclass(frozen=True)
class Requirement:
    kind: str
    sources: tuple[str, ...] = ()
    require_all: bool = False
    production: bool = False

    @property
    def version(self):
        if self.kind == "interpersonal":
            return b229_interpersonal.VERSION
        return ENVIRONMENT_VERSION if self.kind.startswith("environment") else DATA_VERSION


def _source_terms(text):
    return tuple(name for name, pattern in _FAMILIES.items() if pattern.search(text))


def requirement(row):
    """Retain the parent operation even when the scored row is only a source noun."""
    text = str(row.get("text") or "")
    focus = str(row.get("atomic_focus") or text)
    parent = str(row.get("parent_text") or text)
    if row.get("explicit_only_requirement") or row.get("credential_policy"):
        return None
    if _INTEGRATION.search(parent):
        source_phrase = re.split(r"\b(?:from|across|using)\b", parent, maxsplit=1, flags=re.I)
        parent_sources = _source_terms(source_phrase[1]) if len(source_phrase) > 1 else ()
        if row.get("is_atomic") and focus != parent and not _INTEGRATION.search(focus):
            sources = tuple(source for source in _source_terms(focus) if source in parent_sources)
            if sources:
                return Requirement("integration", sources)
        if _INTEGRATION.search(focus) or not row.get("is_atomic"):
            sources = parent_sources if not row.get("is_atomic") else ()
            return Requirement("integration", sources, bool(re.search(r"\band\b", source_phrase[-1], re.I)
                                                            and not re.search(r"\bor\b|/", source_phrase[-1], re.I)))
    if _ETL.search(focus):
        return Requirement("etl")
    if _PIPELINE.search(focus):
        return Requirement("pipeline_operations" if _PIPELINE_OPERATION.search(focus) else "pipeline")
    if _FAMILIARITY.search(focus) and _FAMILIES["database"].search(focus) and _WAREHOUSE.search(focus):
        return Requirement("database_concepts")
    if _NAMED_OS.search(focus) and (
        _FAMILIARITY.search(focus) or _OS_SCOPE.search(focus) or _ADMIN.search(focus)
        or re.search(r"\bexperience (?:with|using|in)\b", focus, re.I)
        or _DIAGNOSE.search(focus) or re.fullmatch(r"linux(?:\s*[/&]\s*unix)?|unix", focus.strip(), re.I)
    ):
        requested = tuple(name for name, pattern in (("linux", _LINUX), ("unix", _UNIX)) if pattern.search(focus))
        both = bool(re.search(r"\b(?:both|linux\s+(?:and|&)\s+unix|unix\s+(?:and|&)\s+linux)\b", focus, re.I))
        kind = ("environment_admin" if _ADMIN.search(focus) else
                "environment_troubleshooting" if _DIAGNOSE.search(focus) else "environment_familiarity")
        return Requirement(kind, requested, both, bool(_PRODUCTION.search(parent)))
    return None


def evidence_requirement(row, *, include_interpersonal=True, include_unmarked_data=False):
    """Resolve evidence policy without altering the canonical requirement geometry."""
    existing = requirement(row) if include_unmarked_data or row.get("b229_context_version") else None
    if existing is not None or not include_interpersonal or not NATIVE_POLICY_ACTIVE:
        return existing
    facets = b229_interpersonal.requirement_facets(row)
    return Requirement("interpersonal", facets) if facets else None


def _data_support(spec, text, experience):
    sources = set(_source_terms(text))
    database_work = bool("database" in sources and experience and _ACTION.search(text)
                         and (_DB_WORK.search(text) or re.search(r"\b(?:deploy\w*|provision\w*|set up|migrat\w*)\b", text, re.I)))
    if spec.kind == "database_concepts":
        warehouse = bool(_WAREHOUSE.search(text))
        database = "database" in sources
        if warehouse and database and (database_work or _FAMILIARITY.search(text)):
            return "direct", "database_and_warehouse_evidence"
        if database_work or (warehouse and experience and _ACTION.search(text)):
            return "transferable", "one_database_knowledge_component"
        if database or warehouse:
            return "weak", "named_database_or_warehouse_only"
        return None

    if not experience:
        if spec.kind in {"pipeline", "etl"} and (
                _ETL.search(text) or re.fullmatch(r"(?:python )?pandas|data pipelines?", text, re.I)):
            return "weak", "data_tool_familiarity_only"
        return None

    meaningful_flow = bool(_DATA_FLOW.search(text) and _DATA_OBJECT.search(text))
    direct_pipeline = bool(_ACTION.search(text) and (_ETL.search(text) or _PIPELINE.search(text)))
    transform = bool(re.search(r"\b(?:transform\w*|normaliz\w*|normalis\w*|clean(?:ed|ing)?|"
                               r"aggregat\w*|enrich\w*)\b", text, re.I))
    if spec.kind == "etl":
        if (_ACTION.search(text) and _ETL.search(text)) or (meaningful_flow and transform
                and re.search(r"\b(?:load\w*|wrote|persist\w*|stored)\b", text, re.I)):
            return "direct", "implemented_extract_transform_load"
        if meaningful_flow or direct_pipeline:
            return "transferable", "data_flow_without_demonstrated_transformation"
        return None

    named_integration = bool(_INTEGRATION.search(text) and _ACTION.search(text))
    if _ASSET.search(text) and not (named_integration or (meaningful_flow and re.search(
            r"\b(?:ingest\w*|transform\w*|extract\w*|index(?:ed|ing))\b", text, re.I))):
        return None
    if _GENERIC_FILE.search(text) and not re.search(
            r"\b(?:ingest\w*|transform\w*|extract\w*|pars(?:e|ed|ing)|index(?:ed|ing))\b", text, re.I):
        return None
    if spec.kind == "pipeline_operations":
        if _PIPELINE.search(text) and _PIPELINE_OPERATION.search(text):
            return "direct", "demonstrated_data_pipeline_operation"
        if direct_pipeline or meaningful_flow:
            return "transferable", "related_pipeline_implementation"
        return None
    if spec.kind == "pipeline":
        if direct_pipeline:
            return "direct", "implemented_data_pipeline"
        if meaningful_flow and re.search(r"\b(?:pipeline|stream\w*|transmit\w*|transfor[m]\w*|automat\w*)\b", text, re.I):
            return "transferable", "implemented_data_flow"
        return None

    proven_sources = set()
    if meaningful_flow or named_integration or direct_pipeline:
        proven_sources = sources.copy()
    if "database" in sources and _TRANSFER.search(text) and (
        _DATA_OBJECT.search(text)
        or re.search(r"\bmigrat\w* from\b.{0,70}\bto\b", text, re.I)
    ):
        proven_sources.add("database")
    if "api" in proven_sources and not re.search(
            r"\b(?:API responses?|(?:from|through|via|via a|via the)\s+(?:REST\s+)?(?:APIs?|endpoints?)|"
            r"webhooks?|send|sent|transmit\w*|fetch\w*)\b", text, re.I):
        proven_sources.discard("api")
    if "files" in proven_sources and not re.search(
            r"\b(?:ingest\w*|index(?:ed|ing|es)?|pars(?:e|ed|ing)|extract\w*|import\w*|"
            r"load\w*|process\w*|from (?:\w+ ){0,4}(?:files?|documents?))\b", text, re.I):
        proven_sources.discard("files")
    required = set(spec.sources)
    if required:
        matching = required & proven_sources
        if matching and (not spec.require_all or required <= proven_sources):
            return "direct", "data_activity_on_requested_source"
        if matching or ("database" in required and database_work):
            return "transferable", "partial_source_coverage_or_database_implementation"
        return None
    if proven_sources or named_integration or direct_pipeline:
        return "direct", "demonstrated_data_integration"
    if meaningful_flow or database_work:
        return "transferable", "related_data_flow_or_database_implementation"
    return None


def evaluate(spec, text, *, experience=True):
    """Evaluate one literal evidence row, without joining tool and activity mentions."""
    if spec is None or not text:
        return None
    text = str(text)
    if _NEGATED.search(text):
        return None
    if spec.kind == "interpersonal":
        return b229_interpersonal.evaluate(spec.sources, text, experience=experience)
    if spec.kind.startswith("environment"):
        present = {name for name, pattern in (("linux", _LINUX), ("unix", _UNIX)) if pattern.search(text)}
        requested = set(spec.sources)
        if not present:
            return None
        covers = requested <= present if spec.require_all else bool(requested & present)
        if spec.kind == "environment_familiarity":
            return ("direct", "requested_environment_familiarity") if covers else (
                ("transferable", "partial_requested_environment_coverage") if requested & present else None)
        work = _ADMIN if spec.kind == "environment_admin" else _DIAGNOSE
        if covers and experience and work.search(text) and not _EDUCATIONAL.search(text):
            if spec.production and not _PRODUCTION.search(text):
                return "transferable", "environment_operation_without_production_context"
            return "direct", "demonstrated_requested_environment_operation"
        return ("weak", "environment_familiarity_only") if requested & present else None
    hits = [
        result for clause in re.split(r";|\.(?=\s+[A-Z])", text)
        if (result := _data_support(spec, clause, experience and not _EDUCATIONAL.search(clause)))
    ]
    return max(hits, key=lambda result: LABEL_ORDER[result[0]], default=None)


def resume_witness(spec, evidence_index, raw_resume_text):
    """Use project/work bullets, visible skills or literal action-led raw text."""
    from tailoring.technology_database_evidence_v312b219b import visible

    best = []
    for evidence in evidence_index:
        section = evidence["section"]
        source = evidence["source"]
        text = evidence["text"]
        experience = (section in {"projects", "experience"} and ".bullets[" in source
                      or section == "raw_text" and bool(_ACTION.search(text) or _DATA_FLOW.search(text)
                           or (spec.kind == "interpersonal" and b229_interpersonal.has_activity(text))))
        if not (experience or section in {"skills", "raw_text"}):
            continue
        if raw_resume_text and not visible(evidence, raw_resume_text):
            continue
        hit = evaluate(spec, text, experience=experience)
        if hit:
            best.append((hit, evidence))
    return min(best, key=lambda pair: (-LABEL_ORDER[pair[0][0]], pair[1]["section"] == "raw_text",
                                      pair[1]["evidence_id"]), default=None)


def resume_witnesses(spec, evidence_index, raw_resume_text):
    """Check explicit multi-environment requirements against each visible environment."""
    selected = resume_witness(spec, evidence_index, raw_resume_text)
    if spec.kind.startswith("environment") and spec.require_all and len(spec.sources) > 1:
        if not selected or selected[0][0] != "direct":
            separate = [
                resume_witness(replace(spec, sources=(source,), require_all=False),
                               evidence_index, raw_resume_text)
                for source in spec.sources
            ]
            if all(hit and hit[0][0] == "direct" for hit in separate):
                return ("direct", "verified_each_requested_environment"), tuple(hit[1] for hit in separate)
    return (selected[0], (selected[1],)) if selected else None
