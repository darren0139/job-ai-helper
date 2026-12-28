import unittest
from unittest.mock import patch
from tailoring import unified_content_quality_b243 as q
from tests.test_unified_content_quality_b243 import project, skills, LEAD, DETAIL, TESTING


class QualityContextReuseTests(unittest.TestCase):
    def test_requested_and_coverage_parity(self):
        analysis={'canonical_requirements':[
            {'text':'C++ and C#; React','id':'a'},
            {'atomic_focus':'SQL Server','evidence':[{'section':'skills','text':'Python'}]},
            {'text':'Lua','score_eligible':False},
            {'text':'React','id':'b','tailoring_eligible':True},
        ]}
        prepared=q._prepare_requests(analysis)
        for term in ('C','C++','C#','React','SQL','Python','Lua','', 'reactive'):
            self.assertEqual(q.requested(term,analysis),prepared.requested(term))
        self.assertEqual(prepared.coverage('React'),{'a','b'})
        self.assertEqual(prepared.coverage('Python'),{'requirement-1'})
        self.assertEqual(prepared.coverage('Lua'),set())
        self.assertIs(prepared.coverage('React'),prepared.coverage('react'))

    def test_full_audit_equivalence_and_changed_context(self):
        analysis={'canonical_requirements':[{'text':'Python React','id':'a'}]}
        for bullets in ([LEAD],[LEAD,DETAIL,TESTING]):
            for items in (['Python','Lua'],['React','ImGui'],['Python','Software development']):
                sk=skills(items)
                sk['deterministic_skill_ranking'].extend({'skill':t,'sources':['base']} for t in items)
                p=project(bullets)
                expected=q.audit(p,sk,analysis)
                with patch.object(q,'_prepare_requests',return_value=None):
                    self.assertEqual(expected,q.audit(p,sk,analysis))
        old=q._prepare_requests(analysis)
        analysis['canonical_requirements'][0]['text']='Lua'
        self.assertTrue(old.requested('Python'))
        self.assertFalse(q._prepare_requests(analysis).requested('Python'))

    def test_bounded_key_and_match_cache(self):
        q._key_text.cache_clear()
        self.assertEqual(q.key(' C++ / C# '),'c++ c#')
        q.key(' C++ / C# ')
        self.assertEqual(q._key_text.cache_info().hits,1)
        q.key('x'*4097)
        self.assertEqual(q._key_text.cache_info().currsize,1)
        prepared=q._prepare_requests({'canonical_requirements':[]})
        for i in range(600):
            prepared.coverage(str(i))
        self.assertEqual(len(prepared.matches),512)
