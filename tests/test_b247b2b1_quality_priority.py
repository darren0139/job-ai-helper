import unittest
from unittest.mock import patch
from tailoring.candidate_quality_b241b_b239g import pick_wave

class QualityTrial(unittest.TestCase):
    def test_priority_and_once(self):
        base={"metric":(-2,0,0,0,-2,10)}
        good={"strategy":"general_project_narrative","b239b_method":"vary_source_opening_verb","projects":{"metric":(-2,0,0,0,-1,10)},"layout_line_estimate_delta":0}
        other={"strategy":"joint_project_evidence","projects":base,"gap_hits":[{"requirement_id":"r","proposed_label":"direct"}]}
        recovery={**other,"gap_hits":[{"requirement_id":"r","restores_base":True}]}
        analysis={"canonical_requirements":[{"requirement_id":"r","importance":"core","match_label":"none"}]}
        with patch("tailoring.project_narrative_b239b.quality",side_effect=lambda p:p["metric"]), patch("tailoring.project_narrative_b239b.overlap_regression",return_value=False), patch("tailoring.space_aware_marginal_b239g1.scope",return_value=frozenset()):
            wave=pick_wave([other,good,recovery],2,[],analysis,current_projects=base)
            self.assertEqual(wave[0],recovery)
            self.assertTrue(wave[1]["b247b2b1_quality_trial"])
            self.assertNotIn("b247b2b1_quality_trial",good)
            self.assertNotIn("b247b2b1_quality_trial",pick_wave([good],1,wave,analysis,current_projects=base)[0])
            for bad in ({**good,"layout_line_estimate_delta":1},{**good,"projects":{"metric":(-1,0,0,0,-3,10)}}):
                self.assertNotIn("b247b2b1_quality_trial",pick_wave([bad],1,[],analysis,current_projects=base)[0])
            self.assertNotIn("b247b2b1_quality_trial",pick_wave([good],1,[],analysis)[0])
