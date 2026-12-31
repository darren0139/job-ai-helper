import unittest,tempfile,hashlib
from pathlib import Path
from tailoring.performance_b238_b241 import ExactVerificationMemo, dominated_estimate, should_stop, file_digest

class PerfTests(unittest.TestCase):
    def test_exact_verification_memo(self):
        with tempfile.TemporaryDirectory() as d:
            doc=Path(d)/"a.docx";pdf=Path(d)/"a.pdf"
            doc.write_bytes(b"doc");pdf.write_bytes(b"pdf")
            base={"jd":"a"}; contract={}; artifact={"artifact_bytes":b"base","sha256":hashlib.sha256(b"base").hexdigest()}
            gen={"application_id":25,"generation_id":"g","fit_result":{"fit_one_page":True,"page_count":1,"docx_path":str(doc),"pdf_path":str(pdf)}}
            m=ExactVerificationMemo();calls=[]
            def compute():
                calls.append(1)
                return ({"application_id":25,"generation_id":"g","approval_ready":True,"document_analysis":{"final_document_sha256":file_digest(doc)}},"a")
            out=m.verify(base,contract,artifact,gen,compute)
            out[0]["approval_ready"]=False
            self.assertTrue(m.verify(base,contract,artifact,gen,compute)[0]["approval_ready"])
            self.assertEqual(len(calls),1)
            doc.write_bytes(b"changed")
            m.verify(base,contract,artifact,gen,compute)
            pdf.write_bytes(b"changed pdf")
            m.verify(base,contract,artifact,gen,compute)
            m.verify({"jd":"b"},contract,artifact,gen,compute)
            self.assertEqual(len(calls),4)
            self.assertEqual(m.stats["hits"],1)
            def bad(): return ({"approval_ready":True,"document_analysis":{"final_document_sha256":"bad"}},"a")
            self.assertEqual(m.verify({"jd":"c"},contract,artifact,gen,bad)[0]["document_analysis"]["final_document_sha256"],"bad")
            self.assertEqual(m.stats["rejected_results"],1)
    def test_no_hit_dominated_only(self):
        c={"layout_line_estimate_delta":1,"b239_content_quality_delta":[0,-1,0]}
        self.assertTrue(dominated_estimate(c))
        for changes in ({"gap_hits":[{"restores_base":True}]},{"layout_line_estimate_delta":-1},{"b234_consolidation":[{}]},{"horizontal_fit_hint":0},{"b239_content_quality_delta":[0,1,0]}):
            self.assertFalse(dominated_estimate({**c,**changes}))
    def test_conservative_stop(self):
        p={"strategy":"exchange_bullet","gap_hits":[{"requirement_id":"x","importance":"core"}]}
        probes=[{**p,"normal_fit_comparison":{"status":"equivalent"}} for _ in range(12)]
        self.assertTrue(should_stop([p],probes,4,True))
        self.assertFalse(should_stop([p],probes,3,True))
        self.assertFalse(should_stop([p],probes,4,False))
        for changes in ({"b239_content":True},{"b239g1_marginal":True},{"gap_hits":[{"restores_base":True}]},{"strategy":"untried"},{"layout_line_estimate_delta":-1}):
            self.assertFalse(should_stop([{**p,**changes}],probes,4,True))
        self.assertFalse(should_stop([p],[p]*12,4,True))
