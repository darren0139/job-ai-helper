import unittest
from tailoring.technical_evidence_linking_p3c2c1 import evaluate, project_witness, link_value
from analysis_stability.technical_recognition_p3c2d import evaluate as native

class UpstreamRecognition(unittest.TestCase):
    def test_single_witness_parity(self):
        cases = [
            ("Build responsive user interfaces and integrate them with backend services", "Built React frontend with FastAPI backend", "transferable"),
            ("Real-time user interface and graphics technologies", "Built React frontend with FastAPI backend", "none"),
            ("Real-time user interface and graphics technologies", "Developed gameplay and user interfaces in C#", "transferable"),
            ("Real-time user interface and graphics technologies", "Created Unity UI and gameplay systems", "direct"),
            ("Develop and execute automated tests", "Developed automated backend tests", "transferable"),
        ]
        for req, text, label in cases:
            with self.subTest(req=req, text=text):
                row = {"text": req}
                self.assertEqual(evaluate(row,text), native(row,text))
                self.assertEqual(evaluate(row,text)[0],label)
                self.assertEqual(evaluate(row,text,experience=False)[0],"none")
                record = {"source":"resume","kind":"bullet","text":text,"evidence_id":"1"}
                self.assertEqual(project_witness(row,[record])[0],label)
                self.assertEqual(link_value({"requirement_text":req,"match_label":"direct"},text), {"none":0.,"transferable":.55,"direct":1.}[label])
    def test_no_pair_credit_yet(self):
        req={"text":"Develop and execute automated tests"}
        records=[{"source":"resume","kind":"bullet","text":t,"evidence_id":str(i)} for i,t in enumerate(["Developed automated backend tests", "Automated backend tests with GitHub Actions"])]
        self.assertEqual(project_witness(req,records)[0],"transferable")
    def test_unrelated(self):
        self.assertIsNone(evaluate({"text":"Python programming"},"Built React frontend"))
