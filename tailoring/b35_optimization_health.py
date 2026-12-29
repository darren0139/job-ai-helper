"""Read-only health projection of the selected fit, not acceptance authority."""
import math


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _number(value):
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def _ratio(hits, requests):
    h, r = _number(hits), _number(requests)
    return h / r if h is not None and r and h <= r else None


def probe_space_observations(campaign):
    """Independent native probe deltas, never a cumulative selected-fit ledger."""
    probes = campaign.get('probes')
    if not isinstance(probes, list):
        return None
    rows = []
    for probe in probes:
        probe = _mapping(probe)
        delta = probe.get('space_consumed_vs_round_incumbent_pt')
        measured = (probe.get('status') in ('verified_feasible', 'verified_intermediate')
                    and type(delta) in (int, float) and math.isfinite(delta)
                    and _number(probe.get('unused_bottom_body_pt')) is not None)
        rows.append({'strategy': probe.get('strategy'), 'status': probe.get('status'),
                     'packing': packing_readback(probe), 'reason': probe.get('reason'), 'docx_sha256': probe.get('docx_sha256'),
                     'pdf_sha256': probe.get('pdf_sha256'),
                     'remaining_pt': probe.get('unused_bottom_body_pt') if measured else None,
                     'net_recovered_pt': max(0, -delta) if measured else None,
                     'net_consumed_pt': max(0, delta) if measured else None})
    return {'scope': 'independent_round_incumbent_comparisons', 'probes': rows,
            'measured_count': sum(row['remaining_pt'] is not None for row in rows),
            'stop_reason': campaign.get('stop_reason')}


def selected_space_readback(fit):
    from tailoring.b35_space_ledger import bind_selected_campaign_path
    saved = fit.get('b35_selected_space_path')
    if not isinstance(saved, dict):
        return None
    checked = bind_selected_campaign_path(fit)
    return checked if checked is not None and checked == saved else None


def packing_readback(probe):
    observation = _mapping(probe.get('b35_packing_observation'))
    child = _mapping(observation.get('child'))
    if (probe.get('status') not in ('verified_feasible', 'verified_intermediate')
            or observation.get('scope') != 'independent_verified_probe'
            or not child.get('docx_sha256') or not child.get('pdf_sha256')
            or child.get('docx_sha256') != probe.get('docx_sha256')
            or child.get('pdf_sha256') != probe.get('pdf_sha256')):
        return None
    return observation


def optimization_health(fit):
    fit = _mapping(fit)
    joint = _mapping(fit.get('b228_live_joint'))
    campaign = _mapping(joint.get('campaign'))
    report = _mapping(campaign.get('b35_optimization_health') or campaign.get('b35_screening_profile'))
    attempts = []
    for item in (report.get('attempts') or [])[:3]:
        item = _mapping(item)
        evidence = _mapping(item.get('evidence_profile_reuse'))
        counts = _mapping(evidence.get('counts'))
        registry = _mapping(item.get('technology_registry_preparation'))
        for name, stats, hits, requests, warnings in (
            ('Evidence relevance', evidence, counts.get('cache_hits', 0) if 'requests' in counts else None,
             counts.get('requests'), evidence.get('warnings') or []),
            ('Technology registry', registry, registry.get('hits'), registry.get('requests'),
             [key for key in ('capacity_bypasses', 'review_bypasses') if registry.get(key)]),
        ):
            rate = _ratio(hits, requests)
            status = ('Not measured' if not stats or requests is None else 'Not invoked' if requests == 0
                      else 'Degraded' if warnings or rate == 0 else 'Reuse observed' if rate is not None else 'Not measured')
            attempts.append({'attempt': len(attempts)//2+1, 'layer': name, 'status': status,
                             'outcome': item.get('outcome'), 'requests': requests, 'hits': hits,
                             'hit_rate': rate, 'warnings': warnings, 'details': stats})
    geometry = _mapping(fit.get('layout_geometry'))
    pages = geometry.get('pages') or []
    page = _mapping(pages[0]) if geometry.get('status') == 'measured' and len(pages) == 1 else {}
    packing = _mapping(fit.get('b231a_horizontal_packing'))
    return {'version': 2, 'scheduling': _mapping(joint.get('joint_scheduling')) or None, 'checkpoint_revisit': _mapping(campaign.get('checkpoint_revisit')) or None, 'selected_space': selected_space_readback(fit),
            'restoration': _mapping(joint.get('b35_restoration_observation')) or None, 'probe_space': probe_space_observations(campaign), 'attempts': attempts, 'omitted_attempts': report.get('omitted_attempts'),
            'search': {key: campaign.get(key) for key in ('stop_reason', 'elapsed_limit_seconds', 'elapsed_seconds',
                       'screening_seconds', 'constructed_candidate_count', 'cheap_evaluation_count', 'actual_renders',
                       'challenger_native_verifications', 'unexplored_shortlist_count', 'space_reinvestment_requests')},
            'layout': {'page_count': fit.get('page_count'), 'page_fill_ratio': fit.get('page_fill_ratio'),
                       'mean_horizontal_line_utilization': page.get('mean_horizontal_line_utilization'),
                       'unused_bottom_body_pt': page.get('unused_bottom_body_pt'),
                       'restored_change_count': fit.get('restored_change_count'),
                       'admitted_pool_count': packing.get('admitted_pool_count'),
                       'ranked_pool_count': packing.get('ranked_pool_count'),
                       'recovered_space_pt': None, 'reinvested_space_pt': None}}
