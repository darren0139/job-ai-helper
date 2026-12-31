"""Read-only visual presentation; never opens cache storage."""
import math


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def meter(st, label, used, limit, unit='', *, warn=False):
    if not number(used) or not number(limit) or limit == 0:
        st.caption(f'{label}: Not measured')
        return
    ratio = used / limit
    st.markdown(f'**{label}** — {used:,.2f} / {limit:,.2f} {unit} ({ratio:.1%})')
    st.progress(min(ratio, 1.0))
    if ratio > 1:
        st.warning(f'{label}: exceeded limit by {used-limit:,.2f} {unit}')
    elif warn and ratio >= .9:
        st.warning(f'{label}: approaching limit')


def metrics(st, rows):
    for start in range(0, len(rows), 3):
        batch = rows[start:start+3]
        for col, (label, value, suffix) in zip(st.columns(len(batch)), batch):
            col.metric(label, f'{value:,.2f}{suffix}' if number(value) and type(value) is float else
                       f'{value:,}{suffix}' if number(value) else 'Not measured')


def render_health(st, health):
    if not health:
        return
    st.markdown('**Optimization health — selected execution**')
    st.caption('Historical measurements, not live inventory. Cache reuse alone does not prove time saved or quality.')
    search, layout = health['search'], health['layout']
    if not health.get('selected_space') and not health.get('restoration') and not health['attempts'] and not any(value is not None for value in (*search.values(), *layout.values())):
        st.caption('No optimization measurements available for this execution.')
        with st.expander('Advanced optimization diagnostics', expanded=False):
            st.json(health)
        return
    reason = search.get('stop_reason')
    if reason == 'elapsed_time_budget_exhausted':
        st.warning('Search time budget exhausted. The best possible result may not have been explored.')
    elif reason:
        st.caption('Search stopped: ' + str(reason).replace('_', ' '))
    scheduling = health.get('scheduling')
    if scheduling:
        meter(st, 'Shared joint/restoration envelope', scheduling.get('elapsed_seconds'), scheduling.get('envelope_seconds'), 's')
        metrics(st, [('Restoration opportunity reserved', scheduling.get('restoration_reservation_seconds'), ' s'),
                     ('Restoration elapsed', scheduling.get('restoration_elapsed_seconds'), ' s'),
                     ('Released reservation', scheduling.get('released_reservation_seconds'), ' s')])
        revisit = health.get('checkpoint_revisit') or {}
        metrics(st, [('Checkpoint candidates revalidated', revisit.get('revalidated'), ''),
                     ('Checkpoint candidates revisited', revisit.get('revisited'), '')])
    meter(st, 'Search time budget', search.get('elapsed_seconds'), search.get('elapsed_limit_seconds'), 's', warn=True)
    meter(st, 'Time spent screening', search.get('screening_seconds'), search.get('elapsed_seconds'), 's')
    metrics(st, [('Candidates constructed', search.get('constructed_candidate_count'), ''),
                 ('Challengers verified', search.get('challenger_native_verifications'), ''),
                 ('Candidate renders', search.get('actual_renders'), '')])
    st.markdown('**Execution-local cache capacity and reuse**')
    if not health['attempts']:
        st.caption('Execution-local cache health: Not measured')
    for row in health['attempts']:
        st.markdown(f"**Attempt {row['attempt']} · {row['layer']}**")
        st.caption(f"{row['status']} · {row.get('outcome') or 'Outcome not recorded'}")
        meter(st, 'Cache hits / requests', row['hits'], row['requests'], 'requests')
        details = row['details']
        st.caption('Recorded effective capacity source: ' + str(details.get('capacity_source') or 'Not measured'))
        if row['layer'] == 'Evidence relevance':
            limits = details.get('limits') or {}
            counts = details.get('counts') or {}
            metrics(st, [('Cache hits', counts.get('cache_hits'), ''), ('Cache misses', counts.get('cache_misses'), ''), ('Capacity evictions', counts.get('cache_evictions'), ''), ('Payload capacity bypasses', counts.get('oversize_bypasses'), '')])
            meter(st, 'Peak cached entries', details.get('peak_entries'), limits.get('entries'), 'entries', warn=True)
            meter(st, 'Largest input / individual input limit', details.get('max_key_chars'), limits.get('payload_bytes'), 'bytes', warn=True)
            st.caption('Input size is not total cache memory. Limits shown are those recorded for this attempt.')
        else:
            misses = row['requests'] - row['hits'] if number(row['requests']) and number(row['hits']) and row['requests'] >= row['hits'] else None
            metrics(st, [('Cache hits', row['hits'], ''), ('Cache misses', misses, ''), ('Capacity bypasses', details.get('capacity_bypasses'), ''), ('Registry rebuilds', details.get('builds'), '')])
            meter(st, 'Registry labels examined / preparation limit', details.get('max_labels'), details.get('label_limit'), 'labels', warn=True)
        for warning in row['warnings']:
            st.warning({'payload_limit_bypasses':'Inputs exceeded the cache input limit; reuse was bypassed.',
                        'no_effective_reuse':'No cache hits were recorded.',
                        'capacity_evictions':'Cache capacity caused entries to be cleared.',
                        'capacity_bypasses':'Registry exceeded its preparation limit.',
                        'review_bypasses':'Review mode bypassed normal registry reuse.'}.get(warning, str(warning)))
    if health['omitted_attempts']:
        st.caption(f"Additional attempts not recorded: {health['omitted_attempts']}")
    st.markdown('**Layout and space utilization**')
    for label, key in [('Vertical page fill', 'page_fill_ratio'), ('Mean horizontal line utilization', 'mean_horizontal_line_utilization')]:
        value = layout.get(key)
        meter(st, label, value*100 if number(value) else None, 100, '%')
    metrics(st, [('Pages', layout.get('page_count'), ''), ('Unused bottom space', layout.get('unused_bottom_body_pt'), ' pt'),
                 ('Restored changes', layout.get('restored_change_count'), ''), ('Space recovered', layout.get('recovered_space_pt'), ' pt'),
                 ('Space reinvested', layout.get('reinvested_space_pt'), ' pt')])
    meter(st, 'Eligible / ranked Skills pool', layout.get('admitted_pool_count'), layout.get('ranked_pool_count'), 'items')
    st.caption('Page fill is not a quality score. Restored changes do not establish physical space reinvestment.')
    st.markdown('**Selected campaign segment — exact artifact readback**')
    selected = health.get('selected_space')
    if selected is None:
        st.caption('Selected space ledger: Not measured or not authenticated')
    else:
        metrics(st, [('Selected net recovered', selected['net_recovered_pt'], ' pt'),
                     ('Selected net consumed', selected['net_consumed_pt'], ' pt'),
                     ('Selected remaining', selected['remaining_pt'], ' pt')])
        st.caption('Verified endpoint and saved chain; current campaign segment only, not whole lifecycle or meaningful evidence gain.')
    restoration = health.get('restoration')
    st.markdown('**Recorded restoration outcome**')
    if restoration is None:
        st.caption('Restoration: Not recorded')
    else:
        st.caption(str(restoration.get('outcome') or 'Not recorded') + ' · ' + str(restoration.get('reason') or 'Reason not recorded'))
        metrics(st, [('Campaign remaining at return', restoration.get('campaign_remaining_at_return_seconds'), ' s'),
                     ('Restoration render requests', restoration.get('render_requests'), '')])
        if restoration.get('shared_restoration_deadline_seconds') is None:
            st.caption('Historical campaign observation; no shared restoration deadline established.')
        else:
            st.caption('Search and final restoration share the recorded joint execution envelope.')
    observations = health.get('probe_space')
    if observations is not None:
        with st.expander('Native probe space observations', expanded=False):
            st.caption('Independent comparisons against each round incumbent; alternatives must not be summed. Verified probes are not necessarily adopted. Net geometry changes do not establish meaningful evidence reinvestment.')
            st.caption(f"Measured probes: {observations['measured_count']} / {len(observations['probes'])}")
            for probe in observations['probes']:
                st.caption(f"{probe['strategy'] or 'Unknown strategy'} · {probe['status'] or 'Unknown status'}")
                metrics(st, [('Net recovered', probe['net_recovered_pt'], ' pt'),
                             ('Net consumed', probe['net_consumed_pt'], ' pt'),
                             ('Remaining space', probe['remaining_pt'], ' pt')])
                packing = probe.get('packing')
                if packing:
                    metrics(st, [('Skills added', packing.get('skills_added'), ''),
                                 ('Skills removed', packing.get('skills_removed'), ''),
                                 ('Line-neutral additions', packing.get('line_neutral_added_skills'), '')])
                    for label, key in [('Before horizontal utilization', 'horizontal_utilization_before'),
                                       ('After horizontal utilization', 'horizontal_utilization_after')]:
                        value = packing.get(key)
                        meter(st, label, value*100 if number(value) else None, 100, '%')
    with st.expander('Advanced optimization diagnostics', expanded=False):
        st.json(health)
