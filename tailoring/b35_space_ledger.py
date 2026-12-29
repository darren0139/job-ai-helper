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
