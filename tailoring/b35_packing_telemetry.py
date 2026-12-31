"""Read-only packing and restoration observations; not acceptance authority."""
import math


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def packing_observation(before, after, parent, child):
    """Compare exact verified endpoints; never sum competing probes."""
    try:
        if not parent or not child or parent['body_box_pt'] != child['body_box_pt']:
            return None
        old, new = (fit['layout_geometry']['pages'][0] for fit in (before, after))
        def skills(fit):
            return {str(item).strip().casefold() for row in fit['tailored_skills_used']['skill_lines']
                    for item in row['items']}
        added, removed = skills(after) - skills(before), skills(before) - skills(after)
        from resume_builder.horizontal_skill_packing_b231a import horizontal_layout_preserved
        old_categories, new_categories = old.get('skill_categories'), new.get('skill_categories')
        preserved = (horizontal_layout_preserved(before['layout_geometry'], after['layout_geometry'])
                     if old_categories and new_categories else None)
        a, b = (number(page.get('mean_horizontal_line_utilization')) for page in (old, new))
        x, y = (number(page.get('line_count')) for page in (old, new))
        delta = round(child['free_pt'] - parent['free_pt'], 2)
        return {'scope': 'independent_verified_probe', 'parent': parent, 'child': child,
                'net_vertical_delta_pt': delta, 'recovered_pt': max(0, delta),
                'consumed_pt': max(0, -delta), 'horizontal_utilization_before': a,
                'horizontal_utilization_after': b, 'line_count_delta': y-x if x is not None and y is not None else None,
                'skills_added': len(added), 'skills_removed': len(removed),
                'skill_category_lines_preserved': preserved,
                'line_neutral_added_skills': len(added) if preserved is True and not removed else None}
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError):
        return None


def restoration_observation(campaign, restoration, callback_available, requested, effective):
    """Read the shared envelope when instrumented; historical observations remain unknown."""
    limit = number(campaign.get('elapsed_limit_seconds'))
    elapsed = number(campaign.get('elapsed_seconds'))
    scheduling = campaign.get('joint_scheduling') or {}
    remaining = (scheduling.get('remaining_seconds') if scheduling else
                 max(0, round(limit-elapsed, 3)) if limit is not None and elapsed is not None else None)
    reason = campaign.get('stop_reason')
    r = restoration or {}
    return {'campaign_limit_seconds': limit, 'campaign_elapsed_seconds': elapsed,
            'campaign_remaining_at_return_seconds': remaining,
            'shared_restoration_deadline_seconds': scheduling.get('envelope_seconds'),
            'campaign_stop_reason': reason, 'callback_available': callback_available,
            'requested_mode': requested, 'effective_mode_before': effective,
            'outcome': ('adopted' if r.get('adopted') is True else
                        'attempted_not_adopted' if r.get('campaign') else
                        'skipped' if r else 'not_recorded'),
            'reason': r.get('reason'), 'render_requests': r.get('render_requests')}
