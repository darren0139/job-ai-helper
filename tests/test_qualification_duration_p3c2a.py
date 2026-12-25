from __future__ import annotations
import unittest
from analysis_stability.qualification_duration_p3c2a import (
    qualification_spec, duration_spec, dated_interval, union_months, apply_policy
)

Q="Postgraduate / Tertiary qualification in computer science, engineering, information systems or other quantitative/analytical fields"
D="Min 1-2 years of full stack web app development experience"
BULLET="Built a full-stack IT service request tracker with React, TypeScript, FastAPI, and PostgreSQL, spanning application development, database design, and RESTful APIs."
CI="Automated frontend builds, backend tests, GHCR image publishing, and Trivy security scans with GitHub Actions."
def evidence(profile):
    out=[]
    def add(section,source,text):
        out.append(dict(section=section,source=source,text=text,evidence_id=source))
    for i,e in enumerate(profile.get("education",[])):
        add("education",f"resume_profile.education[{i}]"," — ".join(e.get(k,"") for k in ("degree","school","graduation_date")))
    for section in ("experience","projects"):
        for i,e in enumerate(profile.get(section,[])):
            p=f"resume_profile.{section}[{i}]"
            add(section,p," — ".join(e.get(k,"") for k in ("title","date")))
            for k,b in enumerate(e.get("bullets",[])):
                add(section,f"{p}.bullets[{k}]",b)
    return out

def run(text,profile,raw="",initial="direct"):
    rows=[dict(requirement_id="test",text=text,atomic_focus=text,match_label=initial,
               match_value=1.0,evidence_strength=5,evidence=[{"text":CI}],
               score_eligible=True,evidence_eligible=True,importance="core")]
    def coverage(a,b,c): return (0.5,2)
    audits=apply_policy(rows,evidence(profile),profile,raw,coverage=coverage,
                        similarity=lambda a,b,c:0.5,acronym_map={})
    return rows[0],audits

class QualificationDurationTests(unittest.TestCase):
    def test_tertiary_alternative(self):
        p={"education":[{"degree":"Bachelor of Science with Honours in Computer Science","graduation_date":"Jan 2026","school":"Example University"}]}
        row,a=run(Q,p,initial="none")
        self.assertEqual(row["match_label"],"direct")
        self.assertEqual(row["evidence"][0]["section"],"education")
        self.assertEqual(a[0]["previous_label"],"none")
        self.assertEqual(row["importance"],"core")
    def test_postgraduate_only(self):
        p={"education":[{"degree":"Bachelor of Science in Computer Science","graduation_date":"Jan 2026"}]}
        self.assertEqual(run("Postgraduate qualification in computer science",p)[0]["match_label"],"none")
        p["education"][0]["degree"]="Master of Science in Computer Science"
        self.assertEqual(run("Postgraduate qualification in computer science",p)[0]["match_label"],"direct")
    def test_unrelated_degree(self):
        p={"education":[{"degree":"Bachelor of Arts in History","graduation_date":"Jan 2026"}]}
        self.assertEqual(run(Q,p)[0]["match_label"],"none")
    def test_incomplete_or_missing_date(self):
        for date in ("Expected Jan 2027","Present",""):
            p={"education":[{"degree":"Bachelor of Science in Computer Science","graduation_date":date}]}
            self.assertEqual(run(Q,p)[0]["match_label"],"none")
    def test_raw_visibility(self):
        p={"education":[{"degree":"Bachelor of Science in Computer Science","graduation_date":"Jan 2026"}]}
        self.assertEqual(run(Q,p,"Other unrelated text")[0]["match_label"],"none")
        self.assertEqual(run(Q,p,"Bachelor of Science in Computer Science\nExpected Jan 2026")[0]["match_label"],"none")
    def test_ci_only_not_duration(self):
        p={"projects":[{"title":"Project","date":"Jan 2023 – Jan 2026","bullets":[CI]}]}
        row,a=run(D,p)
        self.assertEqual(row["match_label"],"none")
        self.assertEqual(row["evidence"],[])
    def test_app25_actual_activity_partial(self):
        p={"projects":[{"title":"RequestFlow","date":"June 2026 – August 2026","bullets":[CI,BULLET]}]}
        row,a=run(D,p)
        self.assertEqual(row["match_label"],"transferable")
        self.assertEqual(row["evidence"][0]["text"],BULLET)
        self.assertEqual(a[0]["documented_months"],"0")
    def test_dated_role_below_above(self):
        p={"experience":[{"title":"Full-stack developer","date":"Jan 2024 – Jun 2024","bullets":[BULLET]}]}
        self.assertEqual(run(D,p)[0]["match_label"],"transferable")
        p["experience"][0]["date"]="Jan 2023 – Feb 2024"
        self.assertEqual(run(D,p)[0]["match_label"],"direct")
    def test_overlap_not_double_counted(self):
        p={"experience":[{"title":"Full-stack developer","date":"Jan 2024 – Sep 2024","bullets":[BULLET]},
                         {"title":"Full stack engineer","date":"Apr 2024 – Dec 2024","bullets":[BULLET]}]}
        row,a=run(D,p)
        self.assertEqual(row["match_label"],"transferable")
        self.assertEqual(a[0]["documented_months"],"10")
    def test_missing_or_ongoing_dates(self):
        p={"experience":[{"title":"Full-stack developer","date":"2023 – Present","bullets":[BULLET]}]}
        self.assertEqual(run(D,p)[0]["match_label"],"transferable")
    def test_professional_excludes_project(self):
        p={"projects":[{"title":"Project","date":"Jan 2020 – Feb 2024","bullets":[BULLET]}]}
        self.assertEqual(run("Minimum 1 year of professional full stack development experience",p)[0]["match_label"],"none")
    def test_unrelated_and_conditional_unchanged(self):
        for t in ("Full-stack development experience","5 years for consideration for senior positions",
                  "2 years of Python experience","1 year full-stack and cloud experience",
                  "Certification in computer science"):
            row,a=run(t,{})
            self.assertEqual(a,[],t)
            self.assertEqual(row["match_label"],"direct")
    def test_duration_range_and_dates(self):
        self.assertEqual(str(duration_spec(D)["minimum_months"]),"12")
        self.assertEqual(union_months([dated_interval("Jan 2023 – Feb 2024")]),12)
        self.assertIsNone(dated_interval("2023 – 2024"))
    def test_no_project_span_inflation(self):
        p={"projects":[{"title":"Project","date":"Jan 2020 – Feb 2024","bullets":[BULLET]}]}
        self.assertEqual(run(D,p)[0]["match_label"],"transferable")
    def test_native_scorer_hook(self):
        from analysis_stability.stable_evidence_scoring import build_stable_analysis, classify_credential_requirement
        from tailoring.phase9f_scoring_policy_registry_v312b2190 import DEFAULT_NATIVE_SCORER, P3C2A, B229D, P3C2D2, P3C2D3, P3C2D4, policy_path
        self.assertEqual(DEFAULT_NATIVE_SCORER, P3C2D4)
        self.assertEqual(policy_path(P3C2D2, DEFAULT_NATIVE_SCORER), (P3C2D2, P3C2D3, P3C2D4))
        self.assertEqual(policy_path(P3C2D3, DEFAULT_NATIVE_SCORER), (P3C2D3, P3C2D4))
        self.assertEqual(policy_path(B229D,P3C2A),(B229D,P3C2A))
        self.assertEqual(classify_credential_requirement(Q),"explicit_education")
        p={"education":[{"degree":"Bachelor of Science in Computer Science","graduation_date":"Jan 2026"}],
           "projects":[{"title":"RequestFlow","date":"June 2026 – August 2026","bullets":[CI,BULLET]}]}
        result=build_stable_analysis(jd_profile={},keyword_match={},raw_jd_text="Requirements:\n"+Q+"\n"+D,
                                     resume_profile=p,raw_resume_text="Bachelor of Science in Computer Science\nJan 2026\nRequestFlow\nJune 2026 – August 2026\n"+CI+"\n"+BULLET,
                                     retrieval_mode_override="lexical")
        self.assertEqual(result["scoring_version"],DEFAULT_NATIVE_SCORER)
        rows={r["text"]:r for r in result["canonical_requirements"]}
        self.assertEqual(rows[Q]["match_label"],"direct")
        self.assertEqual(rows[D]["match_label"],"transferable")

if __name__=="__main__":
    unittest.main()
