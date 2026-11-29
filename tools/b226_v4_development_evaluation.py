"""Evaluate structural V4 against the known reviewed development regression set."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from unittest.mock import patch

from analysis_stability import qualification_first_v4 as candidate
from analysis_stability.qualification_first_v1 import _geometry
from tools import b224a_qualification_holdout as evaluator


def run(packet, output, baseline):
    scopes = {}

    def bind(rows, raw, *, policy):
        scope = candidate.build_scope(rows, raw, policy=policy)
        if scope['original_geometry_sha256'] != _geometry(rows):
            raise ValueError('Structural analysis changed native allocation geometry')
        scopes[scope['jd_sha256']] = scope
        return scope

    with patch.object(evaluator, 'build_scope', bind), patch.object(evaluator, 'POLICY', candidate.POLICY):
        result = evaluator.evaluate(packet)
    sources = json.loads((packet / 'frozen_jd_sources.json').read_bytes())['jobs']
    native = {}
    for source in sources:
        native[source['jd_id']] = scopes[source['raw_jd_sha256']]
    with (packet / 'jd_review.csv').open(encoding='utf-8-sig', newline='') as stream:
        result['full_jd'] = []
        for row in csv.DictReader(stream):
            jd_id = int(row['jd_id'])
            values = native[jd_id]['decisions'].values()
            primary = any(d['applied'] in ('core', 'required', 'deal_breaker') for d in values)
            result['full_jd'].append({'jd_id': jd_id, 'expected': row['candidate_qualifications_in_full_jd'],
                                      'has_applied_primary': primary, 'qualification_blockers': sum(
                                          bool(d.get('blocking')) for d in values)})
    old = json.loads(baseline.read_bytes())
    if any(old[key] != result[key] for key in ('sources_sha256', 'qualification_review_sha256', 'jd_review_sha256')):
        raise ValueError('V3 baseline was evaluated against other sources or adjudications')
    before = {(row['jd_id'], row['requirement_id']): row for row in old['cases']}
    lanes, employers, changes = defaultdict(Counter), defaultdict(Counter), []
    employer_by_job = {s['jd_id']: s.get('company') or s.get('employer') or
                       s.get('employer_group') or 'Unrecorded' for s in sources}
    for row in result['cases']:
        key = row['jd_id'], row['requirement_id']
        previous = before[key]
        for group in (lanes[row['expected']], employers[employer_by_job[row['jd_id']]]):
            group['count'] += 1
            group['v3_correct'] += previous['result'] in ('correct', 'correct_ambiguity')
            group['v4_correct'] += row['result'] in ('correct', 'correct_ambiguity')
            group['v4_abstained'] += row['lane'] == 'ambiguous'
        if (previous['lane'], previous['applied']) != (row['lane'], row['applied']):
            changes.append({'v3': previous, 'v4': row})
    output.mkdir(parents=True, exist_ok=False)
    summary = {'evaluation_kind': 'known_development_regression', 'lane_counts': lanes,
               'employer_counts': employers, 'changed_decisions': changes}
    for name, content in [('evaluation.json', result), ('comparison.json', summary), ('source-trace.json', scopes)]:
        (output / name).write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k not in ('cases', 'full_jd')}))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--packet', type=Path, required=True)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    run(args.packet, args.output, args.baseline)
