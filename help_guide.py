import streamlit as st


def render_help_guide(audience: str = "all", expanded: bool = False):
    guides = {
        "all": ("Simple Guide — ES'L (اسأل)", "- **Student Portal:** Draft answers, take the 4-minute quiz, view approved logs, and book office hours.\n- **Teacher Portal:** Filter by Grade 9 or Grade 10 and section, scope topics/Excel exports per cohort, approve logs, and export Word reviews.\n- **Judges Roadmap:** Walkthrough with default accounts and a sample article.\n- **Evidence:** Visual proof of progress bar, agents, sample log, MCQ sample, and Excel report."),
        "student": ("Student Guide", "1. Submit drafts (up to 3 attempts).\n2. Answer all 15 quiz questions before submitting.\n3. Feedback appears in **Approved Coaching Logs** after teacher approval."),
        "teacher": ("Teacher Guide", "- Use **Active Grade & Section Context** so Grade 9 and Grade 10 rosters, topics, and Excel reports stay separated."),
    }
    title, body = guides.get(audience, guides["all"])
    with st.expander(title, expanded=expanded):
        st.markdown(body)
