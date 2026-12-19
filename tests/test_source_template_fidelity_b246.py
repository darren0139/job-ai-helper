import unittest
import importlib.util
from docx import Document
from docx.shared import Inches
from docx.enum.text import WD_TAB_ALIGNMENT
from resume_builder.source_template_fidelity_b246 import (
    inspect_source,resolve_layout,render_period,set_right_date_tab,
    parse_period,date_fact,audit_rendered_headers)

def source(inline=False,dash=" – "):
    d=Document();d.add_paragraph("EDUCATION")
    d.add_paragraph("School\tSep 2021"+dash+"Jan 2026")
    d.add_paragraph("PROJECTS")
    p=d.add_paragraph("RequestFlow — Tracker")
    if inline:p.add_run(" | Python, Docker").italic=True
    p.add_run("\tJune 2026"+dash+"August 2026")
    if not inline:d.add_paragraph("Python, Docker | Individual")
    d.add_paragraph("• Built the service.")
    d.add_paragraph("SKILLS")
    return d

class FidelityTests(unittest.TestCase):
    def test_auto_layout(self):
        for mode in ("stacked","inline"):
            s=inspect_source(source(mode=="inline"))
            self.assertEqual(resolve_layout("auto",s),mode)
            self.assertEqual(resolve_layout("inline",s),"inline")
            self.assertEqual(resolve_layout("stacked",s),"stacked")
    def test_dates_source_and_library(self):
        s=inspect_source(source())
        self.assertEqual(render_period("June 2026 - Aug 2026","RequestFlow — Tracker",s),"June 2026 – August 2026")
        self.assertEqual(render_period("Jan 2018 - Feb 2018","CyberSphere",s),"Jan 2018 – Feb 2018")
        self.assertEqual(render_period("Jan 2024 - Apr 2024","Forces of Elements",s),"Jan 2024 – Apr 2024")
        self.assertEqual(render_period("June 2026 - Sep 2026","RequestFlow — Tracker",s),"June 2026 – Sep 2026")
        self.assertEqual(render_period("2024 - Present","Other",s),"2024 – Present")
        self.assertEqual(render_period("Spring/Summer 2024","Other",s),"Spring/Summer 2024")
    def test_profile_convention_not_hardcoded(self):
        s=inspect_source(source(dash=" - "))
        self.assertEqual(render_period("Jan 2024 – Apr 2024","Other",s),"Jan 2024 - Apr 2024")
    def test_actual_dates_unchanged(self):
        s=inspect_source(source())
        for period in ("Jan 2018 - Feb 2018","June 2026 - August 2026","2024 - Present"):
            a=parse_period(period);b=parse_period(render_period(period,"Other",s))
            self.assertEqual([date_fact(a[k]) for k in ("a","b")],[date_fact(b[k]) for k in ("a","b")])
    def test_clear_competing_tabs(self):
        d=Document();p=d.add_paragraph("Title\tDate")
        p.paragraph_format.tab_stops.add_tab_stop(Inches(2),WD_TAB_ALIGNMENT.LEFT)
        p.style.paragraph_format.tab_stops.add_tab_stop(Inches(3),WD_TAB_ALIGNMENT.LEFT)
        set_right_date_tab(p,Inches(7))
        stops=list(p.paragraph_format.tab_stops)
        self.assertEqual([(t.position.twips,t.alignment) for t in stops],
                         [(4320,WD_TAB_ALIGNMENT.CLEAR),(10080,WD_TAB_ALIGNMENT.RIGHT)])
    def test_pdf_alignment_gate(self):
        import tempfile
        from pathlib import Path
        try:import pymupdf
        except ImportError:self.skipTest("PyMuPDF unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            d=source(dash=" - ");docx=Path(tmp)/"x.docx"
            for p in d.paragraphs:
                if p.text.startswith("RequestFlow"):p.text=p.text.replace(" — "," - ")
            d.save(docx)
            sec=d.sections[0]
            for good in (True,False):
                pdf=Path(tmp)/("good.pdf" if good else "bad.pdf")
                f=pymupdf.open();page=f.new_page(width=sec.page_width.pt,height=sec.page_height.pt)
                title="RequestFlow - Tracker";date="June 2026 - August 2026"
                page.insert_text((sec.left_margin.pt,100),title,fontsize=10)
                right=page.rect.width-sec.right_margin.pt
                x=right-pymupdf.get_text_length(date,fontsize=10)-(0 if good else 40)
                page.insert_text((x,100 if good else 115),date,fontsize=10)
                f.save(pdf);f.close()
                a=audit_rendered_headers(docx,pdf,"stacked")
                self.assertEqual(a["status"],"passed" if good else "failed",a)

    @unittest.skipUnless(importlib.util.find_spec("resume_builder.docx_projects_skills_replacer"),"requires repository renderer")
    def test_native_renderer_preserves_project_structure_and_dates(self):
        from resume_builder.docx_projects_skills_replacer import replace_projects_section
        d=source()
        payload={"recommended_projects":[
            {"title":"RequestFlow","subtitle":"Tracker","period":"June 2026 - Aug 2026",
             "resume_header_tools":["Python","Docker"],"draft_bullets":["Built the service."]},
            {"title":"CyberSphere","period":"Jan 2018 - Feb 2018",
             "resume_header_tools":["Unity","C#"],"draft_bullets":["Built gameplay features."]},
        ]}
        from copy import deepcopy
        original=deepcopy(payload)
        replace_projects_section(d,payload,max_projects=2,project_header_layout="auto",
                                 spacing_mode="source_template")
        from resume_builder.source_template_fidelity_b246 import project_paragraphs
        ps=list(project_paragraphs(d))
        headers=[p for p in ps if "\t" in p.text]
        self.assertEqual(len(headers),2)
        self.assertEqual(headers[0].text,"RequestFlow — Tracker\tJune 2026 – August 2026")
        self.assertEqual(headers[1].text,"CyberSphere\tJan 2018 – Feb 2018")
        self.assertEqual(ps[ps.index(headers[0])+1].text,"Python, Docker")
        self.assertEqual(payload,original)
