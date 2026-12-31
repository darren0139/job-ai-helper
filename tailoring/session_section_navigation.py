"""Same-document links for the long Application Session workflow."""
import streamlit as st

from tailoring.phase9f_navigation_state import application_view


class SectionNavigation:
    def __init__(self, application_id):
        self.sections = {"application-workflow": "Back to top"}
        self.application_id = application_id
        self.sidebar = st.sidebar.expander("Application sections", expanded=True)
        self.links = self.sidebar.empty()
        self.resume = self.sidebar.empty()
        self.add("application-workflow", "Back to top")

    def add(self, anchor, title, *, marker=False):
        if marker:
            # Only literal application-defined anchors are passed here.
            st.html(f'<span id="{anchor}"></span>')
        self.sections[anchor] = title
        self.links.markdown(" · ".join(f"[{name}](#{key})" for key, name in self.sections.items()))
        if self.application_id is not None:
            saved = application_view(st.session_state, self.application_id).get("last_section")
            if saved in self.sections:
                self.resume.markdown(f"[Resume {self.sections[saved]}](#{saved})")


@st.fragment
def skill_evidence_details(application_id, skills):
    for label, field in (("Evidence-supported additions", "evidence_supported_additions"),
                         ("Unsupported JD skills", "unsupported_jd_skills")):
        panel = st.expander(label, key=f"{field}_{application_id}", on_change="rerun")
        if panel.open:
            panel.json(skills.get(field, []))


@st.fragment
def section_bookmark(application_id, sections):
    view = application_view(st.session_state, application_id)
    anchors = list(sections)
    selected = st.selectbox("Section to resume", anchors, format_func=sections.get,
                            index=anchors.index(view["last_section"]) if view.get("last_section") in anchors else 0,
                            key=f"section_bookmark_{application_id}")
    if st.button("Remember section", key=f"remember_section_{application_id}"):
        view["last_section"] = selected
        st.markdown(f"[Go to {sections[selected]}](#{selected})")
