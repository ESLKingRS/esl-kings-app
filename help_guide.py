import streamlit as st


def render_help_guide(audience: str = "all", expanded: bool = False):
    guides = {
        "all": ("Simple Guide — ES'L (اسأل)", "- **Student Portal:** Draft answers, take the 4-minute quiz, view approved logs, and book office hours.\n- **Teacher Portal:** Manage Grade 9 & 10 sections, filter logs/MCQ by student, approve logs, and export 5-sheet Excel & Word reports."),
        "student": ("Student Guide", "1. Submit drafts (up to 3 attempts).\n2. Answer all 15 quiz questions before submitting.\n3. Feedback appears in **Approved Coaching Logs** after teacher approval."),
        "teacher": ("Teacher Guide", "- Manage Grade 9 & 10 sections, filter logs and MCQ reviews by student, grade worksheets (/15), and export 5-sheet Excel reports."),
    }
    title, body = guides.get(audience, guides["all"])
    with st.expander(title, expanded=expanded):
        st.markdown(body)
