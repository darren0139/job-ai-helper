import unittest
from tailoring.paired_witness_p3c2d1b import pairs, losses, requirements
R={'requirement_id':'r','text':'Develop and execute automated tests','importance':'core'}
A='Developed automated unit tests'
B='Automated backend tests with GitHub Actions'
class PairTests(unittest.TestCase):
    def test_pair(self): self.assertEqual(pairs(R,[A,B]),[(A,B)])
    def test_partial(self): self.assertFalse(pairs(R,[A]))
    def test_cross_project(self): self.assertEqual(losses([R],[[A,B]],[[A],[B]]),['r'])
    def test_replacement(self): self.assertEqual(losses([R],[[A,B]],[['Developed automated unit tests and executed tests']]),[])
    def test_excluded(self): self.assertEqual(requirements({'canonical_requirements':[{**R,'tailoring_eligible':False}]}),[])
