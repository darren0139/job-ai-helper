import unittest
from analysis_stability.technical_recognition_p3c2d import evaluate
class Recognition(unittest.TestCase):
 def test_rules(self):
  tests={'text':'Develop and execute automated tests to ensure application quality and reliability'}
  ui={'text':'Build responsive user interfaces and integrate them with backend services and APIs'}
  graphics={'text':'Equivalent real-time user interface and graphics technologies'}
  for req,t,want in [(tests,'Added automated unit tests, with CI running the full test suite.','direct'),(tests,'Developed automated backend and frontend tests covering authentication.','transferable'),(tests,'Configured GitHub Actions CI workflow.','none'),(tests,'Planned automated tests.','none'),(ui,'Built a full-stack application with React and FastAPI.','transferable'),(ui,'Built responsive user interfaces with React and integrated backend APIs.','direct'),(graphics,'Implemented React and Supabase login.','none'),(graphics,'Created Unity UI and integrated gameplay systems.','direct')]:
   with self.subTest(t=t): self.assertEqual(evaluate(req,t)[0],want)
 def test_unrelated(self):
  self.assertIsNone(evaluate({'text':'Hands-on experience with test automation and CI/CD workflow'},'Automated tests'))

 def test_pairs(self):
  from analysis_stability.technical_recognition_p3c2d import paired_hits
  req={'text':'Develop and execute automated tests to ensure application quality and reliability'}
  a={'section':'projects','source':'projects[0].bullets[0]','text':'Developed automated backend and frontend tests covering authentication.'}
  b={'section':'projects','source':'projects[0].bullets[1]','text':'Automated backend tests, frontend tests, production builds with GitHub Actions.'}
  self.assertEqual(len(list(paired_hits(req,[a,b]))),1)
  self.assertFalse(list(paired_hits(req,[a,dict(b,source='projects[1].bullets[1]')])))
  self.assertFalse(list(paired_hits(req,[a,dict(b,text='Planned automated backend tests with GitHub Actions.')])))
 def test_game(self):
  req={'text':'Equivalent real-time user interface and graphics technologies'}
  self.assertEqual(evaluate(req,'Developed gameplay mechanics and user-interface features in C# for a research game published on Google Play.')[0],'transferable')
  self.assertEqual(evaluate(req,'Developed React UI for ticket management.')[0],'none')
