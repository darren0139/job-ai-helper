"""Summarize preserved B2.24a outputs under the original gate definitions."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

from tools.b224a_frozen_evaluation import digest, json_file

CORRECT = {'correct', 'correct_ambiguity'}
PRIMARY = {'core', 'required', 'deal_breaker'}


def summarize(output):
    integrity = json.loads((output/'integrity.json').read_bytes())
    packet = output/'reviewed-input'
    with (packet/'requirement_review.csv').open(encoding='utf-8-sig', newline='') as f:
        reviewed = {(int(row['jd_id']), row['requirement_id']): row for row in csv.DictReader(f)}
    with (packet/'jd_review.csv').open(encoding='utf-8-sig', newline='') as f:
        judgments = {int(row['jd_id']): row['candidate_qualifications_in_full_jd'] for row in csv.DictReader(f)}
    sources = {row['jd_id']: row['raw_jd_sha256'] for row in
               json.loads((packet/'frozen_jd_sources.json').read_bytes())['jobs']}
    strict_ids = {(row[1], row[2]) for row in integrity['mandatory_audit']['row_ids']}
    summary, sampled = {}, {}
    for mode in ('v2', 'v3'):
        result_file = output/(mode+'-initial.json')
        result = json.loads(result_file.read_bytes())
        support = json.loads((output/(mode+'-scopes.json')).read_bytes())
        confusion = defaultdict(Counter)
        totals, correct = Counter(), Counter()
        mandatory = Counter()
        for row in result['cases']:
            expected = row['expected']
            actual = 'required' if row['lane'] == 'deal_breaker' else row['lane']
            confusion[expected][actual] += 1
            totals[expected] += 1
            correct[expected] += row['result'] in CORRECT
            if (row['jd_id'], row['requirement_id']) in strict_ids:
                mandatory[row['result']] += 1
        jd_calls = {}
        for job, answer in judgments.items():
            scope = support['scopes'][sources[job]]
            has_primary = any(row['applied'] in PRIMARY for row in scope['decisions'].values())
            jd_calls[job] = {'reviewed': answer, 'prediction': 'yes' if has_primary else 'no',
                             'blocking_atoms': sum(d['blocking'] for d in scope['decisions'].values())}
        counts = result['counts']
        gates = {
            'agreement_at_least_90_percent': result['agreement'] >= .9,
            'abstention_at_most_10_percent': result['abstentions'] <= .1,
            'no_unresolved_mandatory': counts.get('unresolved_mandatory', 0) == 0,
            'no_unsafe_mandatory_demotion': counts.get('unsafe_mandatory_demotion', 0) == 0,
            'no_unjustified_required': counts.get('unjustified_required', 0) == 0,
            'no_primary_denominator_leakage': not result['no_primary_leakage'],
            'no_optional_to_primary_leakage': not result['denominator_leakage'],
            'valid_parent_allocation': not result['atomic_weight_blockers'],
        }
        if all(gates.values()) != result['classification_gate_passed']:
            raise ValueError('Supplementary gate display differs from pinned evaluator')
        summary[mode] = {
            'checkpoint': integrity['commits'][mode], 'policy': result['policy'], 'native_scorer': support['scorer'],
            'initial_sha256': digest(result_file.read_bytes()), 'gates': gates,
            'gate_passed': result['classification_gate_passed'], 'category_counts': counts,
            'requirements': {'correct': sum(correct.values()), 'total': len(result['cases']),
                             'agreement': result['agreement'], 'abstention': result['abstentions'],
                             'abstention_count': sum(row['lane'] == 'ambiguous' for row in result['cases'])},
            'per_lane': {key: {'correct': correct[key], 'total': totals[key]} for key in totals},
            'confusion_matrix': {key: dict(value) for key, value in confusion.items()},
            'strict_mandatory': {'total': len(strict_ids), 'outcomes': dict(mandatory)},
            'full_jd': {'correct': sum(row['reviewed'] == row['prediction'] for row in jd_calls.values()),
                        'total': len(jd_calls), 'rows': jd_calls, 'no_primary_control': jd_calls[2012]},
            'denominator_leakage': result['denominator_leakage'],
            'no_primary_leakage': result['no_primary_leakage'], 'invalid_parent_allocations': result['atomic_weight_blockers'],
        }
        sampled[mode] = {(row['jd_id'], row['requirement_id']): row for row in result['cases']}
    changes = []
    disagreements = []
    for key, meta in reviewed.items():
        a, b = (sampled[mode][key] for mode in ('v2', 'v3'))
        entry = {'jd_id': key[0], 'requirement_id': key[1], 'wording': meta['wording'],
                 'heading': meta['heading'], 'source_parent': meta['source_parent'],
                 'expected_lane': meta['expected_lane'], 'v2': a, 'v3': b}
        good_a, good_b = a['result'] in CORRECT, b['result'] in CORRECT
        if good_a != good_b:
            changes.append({**entry, 'effect': 'improved' if good_b else 'regressed'})
        if not (good_a and good_b):
            disagreements.append(entry)
    summary['paired_changes'] = changes
    summary['disagreements'] = disagreements
    return summary


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    summary = summarize(args.output)
    json_file(args.output/'comparison.json', summary)
    for mode in ('v2', 'v3'):
        row = summary[mode]
        print(mode, row['requirements'], row['category_counts'], row['strict_mandatory'],
              'full JD', row['full_jd']['correct'], '/', row['full_jd']['total'], row['gates'])
    print('Paired changes:', Counter(r['effect'] for r in summary['paired_changes']))


if __name__ == '__main__':
    main()
