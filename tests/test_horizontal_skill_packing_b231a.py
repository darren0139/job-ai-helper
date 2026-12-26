import unittest
from copy import deepcopy
from resume_builder.horizontal_skill_packing_b231a import (
    propose_horizontal_packs, horizontal_layout_preserved, BEAM_LIMIT, supported_horizontal_keys,
    select_restoration_probes,
)


def layout(**capacities):
    return {'pages': [{'skill_categories': {k: {'line_count': 1,
        'last_line': {'width_pt': 100, 'characters': 100, 'right_slack_pt': v+2}}
        for k,v in capacities.items()}}]}


def fixtures(rows):
    candidates=[]
    for i,(cat,label,gain) in enumerate(rows):
        candidates.append(dict(change_index=i, change_key=f'k{i:03d}', quality_gain=gain,
            skills={'items':[label]}, estimated_additional_skill_lines=0,
            change_applied={'restored_skill':label,'category':cat}))
    def restore(skills,index):
        return {'items':skills['items']+[rows[index][1]]}, True
    return candidates,restore


class HorizontalPackingTests(unittest.TestCase):
    def test_restoration_priority_does_not_reward_longer_skill_wording(self):
        from resume_builder.skills_section_compactor import skill_restoration_quality_gain

        short = {'skill_priority_score': 100, 'removed_skill': 'Rust'}
        long = {'skill_priority_score': 100, 'removed_skill': 'Software architecture design'}
        self.assertEqual(skill_restoration_quality_gain(short), skill_restoration_quality_gain(long))

    def test_more_than_three_additions(self):
        c,r=fixtures([('A',str(i),10) for i in range(8)])
        p,d=propose_horizontal_packs(c,layout(A=24),r)
        self.assertEqual(len(p[0]['change_indices']),8)
        self.assertEqual(d['prepared_candidates_screened'],8)
        self.assertEqual(len(p[0]['skills']['items']),8)

    def test_combination_beats_greedy(self):
        c,r=fixtures([('A','abcdefgh',11),('A','abc',7),('A','xyz',7)])
        p,_=propose_horizontal_packs(c,layout(A=10),r)
        self.assertEqual(p[0]['change_indices'],[1,2])
        self.assertEqual(p[0]['quality_gain'],14)

    def test_measured_glyph_advances_distinguish_equal_length_labels(self):
        c, r = fixtures([('A', 'WWW', 20), ('A', 'iii', 9), ('A', 'lll', 8)])
        l = layout(A=10)
        l['pages'][0]['skill_categories']['A']['last_line']['glyph_advances_pt'] = {
            'W': 4, 'i': 0.5, 'l': 0.5, ',': 0.5, ' ': 0.5,
        }
        p, d = propose_horizontal_packs(c, l, r)
        self.assertEqual(p[0]['change_indices'], [1, 2])
        self.assertEqual(d['eligible_zero_line_additions'], 2)

    def test_distinct_requirement_coverage_beats_repeated_priority_gain(self):
        c, r = fixtures([('A', 'abc', 20), ('A', 'def', 19), ('A', 'ghi', 8)])
        c[0]['quality_requirement_ids'] = ['r1']
        c[1]['quality_requirement_ids'] = ['r1']
        c[2]['quality_requirement_ids'] = ['r2']
        packs, _ = propose_horizontal_packs(c, layout(A=10), r)
        self.assertEqual(packs[0]['change_indices'], [0, 2])
        self.assertEqual(packs[0]['quality_requirement_ids'], ['r1', 'r2'])

    def test_vertical_probes_diversify_categories_without_discarding_coverage(self):
        c, _ = fixtures([('A', 'a', 20), ('A', 'b', 19), ('B', 'c', 10), ('C', 'd', 9)])
        for candidate in c:
            candidate['estimated_additional_skill_lines'] = 1
        self.assertEqual(select_restoration_probes(c, [], 3, set()), [c[0], c[2], c[3]])
        self.assertEqual(select_restoration_probes(c, [], 1, {'A'}), [c[2]])
        c[0]['quality_requirement_ids'] = ['r1']
        self.assertEqual(select_restoration_probes(c, [], 1, {'A'}), [c[0]])

    def test_multiple_categories_separate_capacity(self):
        c,r=fixtures([('A','abc',10),('A','xyz',8),('B','abc',7)])
        p,_=propose_horizontal_packs(c,layout(A=5,B=5),r)
        self.assertEqual(p[0]['change_indices'],[0,2])

    def test_missing_geometry_and_new_category_not_packed(self):
        c,r=fixtures([('A','abc',10),('B','xyz',8)])
        self.assertFalse(propose_horizontal_packs(c,{},r)[0])
        self.assertFalse(propose_horizontal_packs(c,layout(A=20),r)[0])

    def test_rejected_pack_advances(self):
        c,r=fixtures([('A',str(i),10-i) for i in range(4)])
        p,_=propose_horizontal_packs(c,layout(A=9),r)
        next_p,_=propose_horizontal_packs(c,layout(A=9),r,[p[0]['change_key']])
        self.assertTrue(next_p)
        self.assertNotEqual(p[0]['change_key'],next_p[0]['change_key'])

    def test_screen_large_pool_bounded_and_deterministic(self):
        c,r=fixtures([('A',f'x{i}',i+1) for i in range(256)])
        p,d=propose_horizontal_packs(c,layout(A=45),r)
        q,e=propose_horizontal_packs(list(reversed(c)),layout(A=45),r)
        self.assertEqual(p,q)
        self.assertEqual(d,e)
        self.assertEqual(d['prepared_candidates_screened'],256)
        self.assertLessEqual(d['local_expansions'],256*BEAM_LIMIT)
        self.assertLessEqual(len(p),2)

    def test_nonzero_line_and_rejected_single_excluded(self):
        c,r=fixtures([('A','a',10),('A','b',9),('A','c',8),('A','d',7)])
        c[0]['estimated_additional_skill_lines']=1
        p,d=propose_horizontal_packs(c,layout(A=30),r,['k001'])
        self.assertEqual(p[0]['change_indices'],[2,3])
        self.assertEqual(d['eligible_zero_line_additions'],2)

    def test_no_mutation_and_restore_failure(self):
        c,r=fixtures([('A','a',10),('A','b',9)])
        snapshot=deepcopy(c)
        p,_=propose_horizontal_packs(c,layout(A=20),r)
        self.assertEqual(c,snapshot)
        self.assertFalse(propose_horizontal_packs(c,layout(A=20),lambda s,i:(s,False))[0])

    def test_horizontal_only_admission(self):
        rows=[dict(skill=k,selection_relevance_band=b,fit_selected_project_support=s,evidence_strength=e)
              for k,b,s,e in [('good',1,True,5),('weak',1,True,3),('unrelated',0,True,5),
                              ('not_retained',1,False,5),('already_shortlisted',1,True,5),('outside',1,True,5)]]
        self.assertEqual(supported_horizontal_keys(rows, ['good','weak','unrelated','not_retained','already_shortlisted'],
                        ['already_shortlisted'],str),{'good'})

    def test_native_layout_gate(self):
        before=layout(A=10,B=15)
        self.assertTrue(horizontal_layout_preserved(before,layout(A=0,B=0)))
        after=deepcopy(before);after['pages'][0]['skill_categories']['A']['line_count']=2
        self.assertFalse(horizontal_layout_preserved(before,after))
        self.assertFalse(horizontal_layout_preserved(before,layout(A=0)))
        self.assertFalse(horizontal_layout_preserved(before,{}))
        self.assertFalse(horizontal_layout_preserved(before,layout(A=1,B=1,C=1)))

    def test_missing_invalid_width_does_not_crash_or_pack(self):
        c,r=fixtures([('A','a',10),('A','b',9)])
        l=layout(A=10);l['pages'][0]['skill_categories']['A']['last_line']['width_pt']=float('nan')
        self.assertFalse(propose_horizontal_packs(c,l,r)[0])

if __name__=='__main__': unittest.main()
