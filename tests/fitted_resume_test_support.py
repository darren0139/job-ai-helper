"""Structured Word fixtures for tests that exercise real fitted-document approval."""

from pathlib import Path
from typing import Any

from docx import Document

from tailoring.phase8_verification import build_resume_text_from_profile


def write_fitted_fixture_docx(path: Path, profile: dict[str, Any]) -> None:
    """Render the fixture's evidence as project headings and actual Word bullets."""
    document = Document()
    introduction = build_resume_text_from_profile({**profile, "projects": [], "skills": {}})
    for line in introduction.splitlines():
        document.add_paragraph(line)

    document.add_paragraph("Projects")
    for project in profile["projects"]:
        document.add_paragraph(project["title"])
        for bullet in project["bullets"]:
            document.add_paragraph(bullet, style="List Bullet")

    document.add_paragraph("Skills")
    skills = build_resume_text_from_profile({"skills": profile.get("skills", {})})
    for line in skills.splitlines():
        document.add_paragraph(line)
    document.save(path)
