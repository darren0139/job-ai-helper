"""Diagnostic-only native campaign path; never an adoption authority."""
import math
from hashlib import sha256
from pathlib import Path


def snapshot(fit, digest):
    """Bind geometry to the already verified DOCX and its paired PDF."""
    try:
        page, = fit['layout_geometry']['pages']
        size = page['page_size_pt']
        margins = page['margins_pt']
        body = [*size, *(margins[k] for k in ('left', 'top', 'right', 'bottom'))]
        free = page['unused_bottom_body_pt']
        if len(body) != 6 or any(type(x) not in (int, float) or not math.isfinite(x) or x < 0
                                 for x in [*body, free]):
            return None
        return {'docx_sha256': digest, 'pdf_sha256': sha256(Path(fit['pdf_path']).read_bytes()).hexdigest(),
                'body_box_pt': body, 'free_pt': free}
    except (KeyError, ValueError, TypeError, OSError):
        return None


def extend(path, parent, child, strategy, kind):
    if path is None or parent is None or child is None or parent['body_box_pt'] != child['body_box_pt']:
        return None
    if path and path[-1]['child'] != parent:
        return None
    return [*path, {'parent': parent, 'child': child, 'strategy': strategy, 'kind': kind}]


def summarize(path, initial, target):
    """Fail closed on gaps, changed body boxes or a different terminal artifact."""
    if path is None or initial is None or target is None:
        return None
    previous = initial
    recovered = consumed = 0.0
    for edge in path:
        if edge['parent'] != previous or edge['child']['body_box_pt'] != initial['body_box_pt']:
            return None
        delta = edge['child']['free_pt'] - previous['free_pt']
        recovered += max(0, delta)
        consumed += max(0, -delta)
        previous = edge['child']
    if previous != target:
        return None
    return {'scope': 'current_campaign_best_feasible_path', 'initial': initial, 'terminal': target,
            'transitions': path, 'net_recovered_pt': round(recovered, 2),
            'net_consumed_pt': round(consumed, 2), 'remaining_pt': target['free_pt']}


def _validated_segment(campaign, initial, terminal):
    path = campaign.get('best_feasible_space_path') or {}
    best = campaign.get('best_feasible') or {}
    if (path.get('scope') != 'current_campaign_best_feasible_path'
            or path.get('initial') != initial or path.get('terminal') != terminal
            or best.get('status') != 'verified_feasible'
            or best.get('docx_sha256') != terminal['docx_sha256']
            or best.get('pdf_sha256') != terminal['pdf_sha256']):
        return None
    edges = resume_path(path, initial, terminal, None)
    if edges is None or summarize(edges, initial, terminal) != path:
        return None
    return edges


def _bind_restored_campaign_path(joint, target):
    """Join only current receipts with an exact, two-hash restoration boundary."""
    restoration = joint.get('final_restoration') or {}
    if restoration.get('version') != 'b250ef2-final-density-v2':
        return None
    nested = restoration.get('campaign') or {}
    nested_path = nested.get('best_feasible_space_path') or {}
    middle = nested_path.get('initial')
    if not middle:
        return None
    for key, value in (('pre_restoration_docx_sha256', middle['docx_sha256']),
                       ('pre_restoration_pdf_sha256', middle['pdf_sha256']),
                       ('incumbent_docx_sha256', middle['docx_sha256']),
                       ('incumbent_pdf_sha256', middle['pdf_sha256']),
                       ('final_docx_sha256', target['docx_sha256']),
                       ('final_pdf_sha256', target['pdf_sha256']),
                       ('adopted_docx_sha256', target['docx_sha256']),
                       ('adopted_pdf_sha256', target['pdf_sha256'])):
        if restoration.get(key) != value:
            return None
    tail = _validated_segment(nested, middle, target)
    if tail is None:
        return None
    campaign = joint.get('campaign') or {}
    outer = campaign.get('best_feasible_space_path') or {}
    if campaign.get('best_feasible'):
        initial = outer.get('initial')
        if not initial:
            return None
        head = _validated_segment(campaign, initial, middle)
        if head is None:
            return None
    else:
        # Retained incumbent, followed by an adopted density-only move.
        initial, head = middle, []
    if (joint.get('incumbent_docx_sha256') != initial['docx_sha256']
            or joint.get('incumbent_pdf_sha256') != initial['pdf_sha256']):
        return None
    edges = head + tail
    result = summarize(edges, initial, target)
    return result if result is not None and resume_path(result, initial, target, None) == edges else None


def bind_selected_campaign_path(fit):
    """Recompute a diagnostic path only for the exact adopted, saved artifact.

    Current restoration receipts are joined only at an exact compatible
    endpoint. Historical missing boundaries remain unknown. Diagnostic
    failure cannot alter selection or approval.
    """
    try:
        joint = fit.get('b228_live_joint') or {}
        if (joint.get('adopted') is not True or fit.get('retained_selected_base')
                or fit.get('fit_one_page') is not True or fit.get('page_count') != 1):
            return None
        target = snapshot(fit, sha256(Path(fit['docx_path']).read_bytes()).hexdigest())
        if (target is None or joint.get('adopted_docx_sha256') != target['docx_sha256']
                or joint.get('adopted_pdf_sha256') != target['pdf_sha256']):
            return None
        if (joint.get('final_restoration') or {}).get('adopted') is True:
            result = _bind_restored_campaign_path(joint, target)
            return ({**result, 'scope': 'selected_fit_current_campaign_segment',
                     'generation_id': fit.get('generation_id')} if result is not None else None)
        campaign = joint.get('campaign') or {}
        path = campaign.get('best_feasible_space_path') or {}
        if path.get('scope') != 'current_campaign_best_feasible_path' or target != path.get('terminal'):
            return None
        if (joint.get('incumbent_docx_sha256') != path['initial']['docx_sha256']
                or (joint.get('incumbent_pdf_sha256') is not None and
                    joint['incumbent_pdf_sha256'] != path['initial']['pdf_sha256'])):
            return None
        best = campaign.get('best_feasible') or {}
        if (best.get('status') != 'verified_feasible'
                or best.get('docx_sha256') != target['docx_sha256']
                or best.get('pdf_sha256') != target['pdf_sha256']):
            return None
        transitions = path['transitions']
        if not isinstance(transitions, list) or not transitions:
            return None
        for node in [path['initial'], target, *(edge['child'] for edge in transitions)]:
            if any(type(node[k]) is not str or len(node[k]) != 64
                   or any(c not in '0123456789abcdef' for c in node[k])
                   for k in ('docx_sha256', 'pdf_sha256')):
                return None
            if type(node['free_pt']) not in (int, float) or not math.isfinite(node['free_pt']) or node['free_pt'] < 0:
                return None
        result = summarize(transitions, path['initial'], target)
        if result is None:
            return None
        return {**result, 'scope': 'selected_fit_current_campaign_segment',
                'generation_id': fit.get('generation_id')}
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError, OverflowError):
        return None


def resume_path(saved, initial, target, fallback):
    """Reuse a checkpoint path only after native re-verification of its endpoint.

    The checkpoint is diagnostic evidence, never a selection authority. A changed
    root (including a warm start) cannot authenticate the earlier segment.
    """
    try:
        if (not isinstance(saved, dict) or saved.get('initial') != initial
                or saved.get('terminal') != target or initial is None or target is None):
            return fallback
        edges = saved['transitions']
        if not isinstance(edges, list) or not edges:
            return fallback
        seen = {(initial['docx_sha256'], initial['pdf_sha256'])}
        for edge in edges:
            child = edge['child']
            identity = (child['docx_sha256'], child['pdf_sha256'])
            if identity in seen:
                return fallback
            seen.add(identity)
            if any(not isinstance(h, str) or len(h) != 64 or
                   any(c not in '0123456789abcdef' for c in h) for h in identity):
                return fallback
            if type(child['free_pt']) not in (int, float) or not math.isfinite(child['free_pt']) or child['free_pt'] < 0:
                return fallback
        checked = summarize(edges, initial, target)
        return edges if checked is not None else fallback
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return fallback
