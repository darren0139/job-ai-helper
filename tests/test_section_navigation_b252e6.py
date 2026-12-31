import unittest

from streamlit.testing.v1 import AppTest


class SectionNavigationTests(unittest.TestCase):
    def test_bookmark_scoped_to_application_across_tracker_return(self):
        app = AppTest.from_string("""
import streamlit as st
from tailoring.session_section_navigation import SectionNavigation, section_bookmark, skill_evidence_details
page = st.radio("Page", ["Sessions", "Tracker"])
if page == "Sessions":
    application = st.radio("Application", [1, 2])
    nav = SectionNavigation(application)
    nav.add("saved-results", "Saved results", marker=True)
    with nav.sidebar:
        section_bookmark(application, nav.sections)
    skill_evidence_details(application, {"unsupported_jd_skills": ["Example"]})
""").run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.json), 0)
        app.selectbox[0].select("saved-results").run()
        app.button[0].click().run()
        app.radio[0].set_value("Tracker").run()
        app.radio[0].set_value("Sessions").run()
        self.assertFalse(app.exception)
        self.assertIn("[Resume Saved results](#saved-results)", [m.value for m in app.markdown])
        app.radio[1].set_value(2).run()
        self.assertNotIn("[Resume Saved results](#saved-results)", [m.value for m in app.markdown])
