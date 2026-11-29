"""Offline B2.22 ownership-scoped recognition candidates. Native scoring is unchanged."""
from dataclasses import dataclass
import re

from tailoring.fullstack_direct_evidence_v312a14 import independent_fullstack_implementation
from tailoring import fullstack_project_evidence_v312b222d4b as previous

FULLSTACK_POLICY = 'v312b222d4b-owned-fullstack-v2-development'
API_POLICY = 'v312b222d4c-owned-api-development-v1-development'
DEPLOYMENT_POLICY = 'v312b222d4d-runtime-deployment-v1-development'

_SPLIT = re.compile(r';|\.(?=\s)|\b(?:but|whereas)\b')
_ADJACENT_HEAD = re.compile(r'\b(?:ci(?:/cd)?|pipelines?|tests?|testing|builds?|audit|regression|'
                            r'mockups?|documentation|packaging|dependency checks?|configuration)\b')
_APPLICATION = re.compile(r'\b(?:applications?|apps?|portals?|sites?|trackers?|products?|systems?)\b')
_API_OBJECT = re.compile(r'\b(?:(?:rest(?:ful)?|graphql|grpc|web|internal|public)\s+)?'
                         r'(?:apis?|endpoints?|request handlers?|graphql resolvers?)\b')
_INSTRUMENTAL = re.compile(r'\b(?:using|via|with|against|by calling|for consuming)\b')
_NON_IMPLEMENTATION_OBJECT = re.compile(
    r'\b(?:applications?|apps?|apis?|endpoints?|backend|frontend|services?)\s+'
    r'(?:test(?:ing|s)?|mocks?|audits?|documentation|configurations?|build pipelines?)\b')
_API_SPAN = re.compile(r'\bspanning\b[^.;]*\b(?:rest(?:ful)?|graphql|grpc) apis?\b')
_GAME_CONTEXT = re.compile(r'\b(?:mobile game|game engine|player progression|unreal engine|unity)\b')
_WEB_CONTEXT = re.compile(r'\b(?:web|react|angular|vue|browser|html|front[ -]?end)\b')
_API_CONSUMPTION = re.compile(r'^(?:i |we )?(?:integrated|consumed|called|connected to)\b')
_EXTERNAL = re.compile(r'\b(?:external|third.party|vendor|public provider|managed provider)\b')
_RELATION = re.compile(r'\b(?:to|with)\b')
_DEPL_ACTION = re.compile(r'^(?:i |we )?(?:deployed|rolled out|released|launched|published)\s+')
_RUNTIME_TARGET = re.compile(r'\b(?:to|onto|on|into) (?:our |a |the )?(?:production|staging|live users|'
                             r'(?:managed )?kubernetes(?: cluster)?|(?:aws )?ecs|cloud run|'
                             r'azure app service|heroku|streamlit community cloud)\b')
_DEPLOYABLE = re.compile(r'\b(?:applications?|apps?|websites?|services?|backends?|apis?|workers?)\b')
_STACK_END = re.compile(r'\b(?:tests?|testing|pipeline|audit|configuration|documentation|container image|'
                        r'build artifact|package|deployment (?:guide|docs?))\b')


@dataclass(frozen=True)
class Recognition:
    label: str
    evidence_ids: tuple[str, ...] = ()


def _clauses(wording):
    text = ' '.join(wording.casefold().split())
    for clause in _SPLIT.split(text):
        clause = clause.strip()
        if clause and not (previous._NON_OWNED.search(clause) or previous.BLOCK.search(clause)):
            yield clause


def _after_head(target, agency):
    obstruction = _ADJACENT_HEAD.search(target)
    return agency is not None and (obstruction is None or agency.start() < obstruction.start())


def _stack_observations(wording):
    for clause in _clauses(wording):
        build = previous._BUILD.match(clause)
        bridge = previous._BRIDGE.match(clause)
        action = build or bridge
        if not action:
            continue
        target = action['object']
        feature = previous._FEATURE.search(target)
        application = _APPLICATION.search(target)
        # The object must be actual functionality before adjacent CI or test wording.
        anchors = [anchor for anchor in (feature, application) if anchor]
        first = min(anchors, key=lambda anchor: anchor.start()) if anchors else None
        adjacent = _NON_IMPLEMENTATION_OBJECT.search(target)
        if not _after_head(target, first) or (adjacent and adjacent.start() <= first.start()):
            continue
        # Later mentions can describe integration or testing. Bound their effect
        # to the initial owned clause, and never borrow a vendor-owned side.
        if build and not _EXTERNAL.search(target) and independent_fullstack_implementation(clause):
            yield 'direct', set()
        if not feature:
            continue
        front, back = bool(previous._FRONT.search(target)), bool(previous._BACK.search(target))
        terms = previous._feature_terms(target) - {'built', 'app', 'software', 'page', 'editing', 'controls'}
        if bridge and front and back and _RELATION.search(target) and not _EXTERNAL.search(target):
            yield 'bridge', terms
        elif build and front != back:
            yield 'frontend' if front else 'backend', terms


def fullstack_project(project_id, records, *, actual_document_only=False):
    """Use an explicit implemented relationship across one resolved project."""
    if not project_id:
        return Recognition('none')
    owned = [row for row in records if row.project_id == project_id
             and (not actual_document_only or row.source == 'resume')]
    if len({row.evidence_id for row in owned}) != len(owned):
        raise ValueError('Project evidence IDs are duplicated')
    game_context = any(_GAME_CONTEXT.search(row.text.casefold()) for row in owned)
    observations = [(kind, terms, row.evidence_id) for row in owned
                    for kind, terms in _stack_observations(row.text)
                    if kind != 'frontend' or not game_context or _WEB_CONTEXT.search(row.text.casefold())]
    direct = next((item for item in observations if item[0] == 'direct'), None)
    if direct:
        return Recognition('direct', (direct[2],))
    fronts = [item for item in observations if item[0] == 'frontend']
    backs = [item for item in observations if item[0] == 'backend']
    for kind, terms, key in observations:
        if kind != 'bridge':
            continue
        for _, left, front_id in fronts:
            for _, right, back_id in backs:
                if len({key, front_id, back_id}) == 3 and terms & left & right:
                    return Recognition('direct', (front_id, back_id, key))
    return Recognition('transferable', (observations[0][2],)) if observations else Recognition('none')


def api_development(wording):
    transferable = False
    for clause in _clauses(wording):
        build = previous._BUILD.match(clause)
        if (build and _API_SPAN.search(clause) and independent_fullstack_implementation(clause)
                and not _EXTERNAL.search(clause) and not _NON_IMPLEMENTATION_OBJECT.search(clause)):
            return 'direct'
        api = _API_OBJECT.search(build['object']) if build else None
        if (build and api and not _INSTRUMENTAL.search(build['object'][:api.start()])
                and not _NON_IMPLEMENTATION_OBJECT.search(build['object']) and _after_head(build['object'], api)):
            if not (_EXTERNAL.search(build['object']) or re.search(r'\b(?:client|adapter|wrapper|consumer)\b',
                                                                  build['object'])):
                return 'direct'
        if _API_CONSUMPTION.search(clause) and _API_OBJECT.search(clause) and previous._FEATURE.search(clause):
            transferable = True
    return 'transferable' if transferable else 'none'


def deployment(wording):
    for clause in _clauses(wording):
        action = _DEPL_ACTION.match(clause)
        if not action:
            continue
        body = clause[action.end():]
        service, destination = _DEPLOYABLE.search(body), _RUNTIME_TARGET.search(body)
        obstruction = _STACK_END.search(body)
        if (service and destination and service.start() < destination.start()
                and (obstruction is None or obstruction.start() > destination.start())):
            return 'direct'
    return 'none'
