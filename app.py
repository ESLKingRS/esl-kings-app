import os
from datetime import date
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from db_and_errors import ALL_SECTIONS, GRADE_9_SECTIONS, GRADE_10_SECTIONS, DEFAULT_STUDENTS, DEFAULT_TEACHERS, TEACHER_SECTIONS_MAP, EVIDENCE_FOLDER, friendly_error, init_db
from ui_theme import render_header, render_footer
from help_guide import render_help_guide
from store_actions import (
    get_teacher_sections, set_teacher_sections, build_focus_topic_title, grade_for_section,
    get_assigned_students_only, provision_student_by_teacher, update_student_section_by_teacher,
    change_student_password, change_teacher_password, get_teacher_roster_rows,
    get_notifications, mark_notification_read, mark_all_notifications_read,
    sign_in_student, register_teacher, sign_in_teacher,
    create_weekly_topic, list_topics_for_teacher, get_attempt_stats,
    save_attempt_log, get_student_logs, get_teacher_logs, approve_log,
    save_auto_mcq_quiz, get_mcq_quiz, start_mcq_timer_if_needed, submit_mcq_answers,
    get_submitted_mcq_submissions, export_mcq_word_doc,
    save_indoor_worksheet_grade, get_indoor_worksheet_grade,
    add_office_slot, get_open_slots, book_slot, get_teacher_meetings, flag_meeting_done,
    export_excel_report,
)
from ai_agents import run_examiner, run_linguistics, run_socratic, run_summary, generate_tailored_mcqs

init_db()

PAPER_1_OPTIONS = ["Paper 1 (Reading & Writing — 0510/0511)"]
PAPER_1_SKILL_FOCUSES = [
    "Ex 5 Informal Email",
    "Ex 6 Formal/Semi-Formal Article",
    "Ex 6 Formal/Semi-Formal Review",
    "Ex 6 Formal/Semi-Formal Report",
    "Ex 1–4 Reading & Note-Making",
]
ASSESSMENT_MODES = ["Formative", "Summative"]

SAMPLE_JURY_ARTICLE = (
    "Secondary school is very important for teenagers life because it teach them many stuff "
    "about future. In my school every student go to class and study hard for exams, however "
    "some students doesnt like waking up early in the morning. Education is the heart of "
    "secondary years because you learn math, science, and how to talk with friends properly. "
    "Last year my teacher tell us that good habits makes big success later. Also we have clubs "
    "which is fun and help us to be confident. To be honest, school are stressful sometimes, "
    "but without secondary education teenagers will not find good jobs or understand the world "
    "good enough. So we should always try our best."
)

st.set_page_config(page_title="ES'L / اسأل", layout="wide")


def _clear_student_widget_state():
    for k in [k for k in st.session_state.keys() if k.startswith(("qa_", "quiz_", "dr_", "bq_", "bs_"))]:
        del st.session_state[k]


def _sync_query_params():
    qp = st.query_params
    if st.session_state.get("role") is None and qp.get("role") in ("student", "teacher", "roadmap", "evidence"):
        st.session_state.role = qp.get("role")
    if st.session_state.get("teacher") is None and qp.get("teacher"):
        st.session_state.teacher = str(qp.get("teacher"))


def _set_role(new_role: str | None):
    _clear_student_widget_state()
    st.session_state.role, st.session_state.submitting = new_role, False
    if new_role:
        st.query_params["role"] = new_role
    else:
        st.session_state.student = st.session_state.teacher = None
        for k in ("role", "teacher"):
            st.query_params.pop(k, None)
    st.rerun()


for k, v in [("role", None), ("student", None), ("teacher", None), ("theme", "Midnight Navy & Gold"), ("submitting", False)]:
    st.session_state.setdefault(k, v)
_sync_query_params()


def _password_box(role: str, key_id: str):
    with st.expander("Change Account Password"):
        with st.form(f"pw_{role}_{key_id}"):
            o = st.text_input("Current Password", type="password")
            n = st.text_input("New Password", type="password")
            r = st.text_input("Confirm New Password", type="password")
            if st.form_submit_button("Update Password"):
                ok, msg = (change_student_password if role == "student" else change_teacher_password)(key_id, o, n, r)
                (st.success if ok else st.error)(msg)


def _notifications_box(role: str, key_id: str):
    rows = get_notifications(role, key_id, limit=20)
    unread = sum(1 for r in rows if int(r[3] or 0) == 0)
    with st.expander(f"Notifications ({unread} Unread)", expanded=(unread > 0)):
        if not rows:
            st.caption("No notifications yet.")
            return
        if unread > 0 and st.button("Mark All Read", key=f"all_{role}_{key_id}"):
            mark_all_notifications_read(role, key_id)
            st.rerun()
        for nid, ev, msg, ir, ts in rows:
            c1, c2 = st.columns([6, 1])
            c1.write(f"**[{'NEW' if ir == 0 else 'Read'} • {ev}]** {msg} — *{ts}*")
            if ir == 0 and c2.button("Read", key=f"one_{role}_{nid}"):
                mark_notification_read(int(nid))
                st.rerun()


def _schedule_table(meetings, hide_others: bool = False, current_user: str = ""):
    if not meetings:
        st.info("No office-hour slots added yet.")
        return
    body = []
    for sl_id, d_s, st_t, en_t, md, bk, bu, bn, tt, sc, wk, q, done, _ in meetings:
        pill = (
            ('<span class="pill pill-book">YOUR BOOKING</span>' if bk and (bu or "").lower() == current_user.lower() else ('<span class="pill pill-book">UNAVAILABLE</span>' if bk else '<span class="pill pill-open">AVAILABLE</span>'))
            if hide_others
            else ('<span class="pill pill-done">COMPLETED</span>' if done else ('<span class="pill pill-book">BOOKED</span>' if bk else '<span class="pill pill-open">OPEN</span>'))
        )
        extra = "" if hide_others else f"<td>{f'{bn} (@{bu})' if bk else '-'}</td><td>{tt if bk else '-'}</td><td>{q if bk else '-'}</td>"
        body.append(f"<tr><td>#{sl_id}</td><td>{d_s}</td><td>{st_t}-{en_t}</td><td>{md}</td><td>{pill}</td>{extra}</tr>")
    hdr = "<th>Slot</th><th>Date</th><th>Time</th><th>Format</th><th>Status</th>" + ("" if hide_others else "<th>Student</th><th>Topic</th><th>Question</th>")
    st.markdown(f"<div class='esl-table-box'><table class='esl-tbl'><thead><tr>{hdr}</tr></thead><tbody>{''.join(body)}</tbody></table></div>", unsafe_allow_html=True)


def _approved_logs_section(username: str):
    st.subheader("Approved Coaching Logs")
    approved = [r for r in get_student_logs(username) if int(r[13] or 0) == 1]
    if not approved:
        st.info("No approved coaching logs yet. Feedback appears here after your teacher approves your submission.")
        return
    for lid, tea, _, tt, att, _, _, _, diag, soc, summ, tot, _, _, _ in approved:
        st.markdown(
            f"<div class='esl-approved'><strong>{tt} — Attempt #{att}/3 (Log #{lid})</strong> • <strong>{tot}/15</strong> ({tea})<br/>{diag}<br/>{soc}<br/>{summ}</div>",
            unsafe_allow_html=True,
        )


def _quiz_section(username, topic_id, title, skill, att_num, case_label, cq, lq, wk, soc):
    st.divider()
    st.subheader(f"15-Question Quiz ({case_label}) — 4-Minute Timer")
    quiz = get_mcq_quiz(username, topic_id)
    if not quiz:
        with st.spinner(f"Preparing tailored 15-question quiz for @{username}..."):
            qs = generate_tailored_mcqs(username, title, skill, att_num, case_label, wk, soc, cq, lq)
            save_auto_mcq_quiz(username, topic_id, qs, f"Attempt #{att_num} — {case_label}")
        quiz = get_mcq_quiz(username, topic_id)
    if not quiz:
        return
    if quiz["correct"] >= 0:
        st.success(f"Quiz Score for @{username}: **{quiz['correct']}/{quiz['total']}** — {quiz['completed_at']}")
        return

    rem = start_mcq_timer_if_needed(username, topic_id)
    components.html(
        f"""<div id="esl_timer_{username}_{topic_id}" style="padding:10px;border-radius:10px;background:#fef3c7;color:#92400e;font-weight:700;">Time Left: --:--</div>
        <script>
        let sec = {rem};
        const el = document.getElementById("esl_timer_{username}_{topic_id}");
        function tick() {{
            const m = String(Math.floor(sec / 60)).padStart(2, "0");
            const s = String(sec % 60).padStart(2, "0");
            el.innerText = sec > 0 ? "Time Left: " + m + ":" + s : "Time Left: 00:00 (Submit now)";
            if (sec > 0) sec -= 1;
        }}
        tick();
        setInterval(tick, 1000);
        </script>""",
        height=56,
    )

    err_box = st.empty()
    with st.form(f"quiz_{username}_{topic_id}"):
        picked = {}
        for i, q in enumerate(quiz["questions"]):
            opts = list((q.get("options") or {}).keys())
            key = f"qa_{username}_{topic_id}_{i}"
            picked[i] = st.radio(
                f"Q{i+1}. {q.get('question','')}",
                opts,
                index=None,
                format_func=lambda k, o=q.get("options", {}): f"{k}) {o.get(k,'')}",
                key=key,
            )
        if st.form_submit_button("Submit Quiz"):
            missing = [i + 1 for i in range(len(quiz["questions"])) if not picked.get(i)]
            if missing:
                err_box.error(f"You cannot submit yet. Please answer all 15 questions. Unanswered: Q{', Q'.join(map(str, missing))}")
            else:
                now_rem = start_mcq_timer_if_needed(username, topic_id)
                submit_mcq_answers(username, topic_id, picked, timed_out=(now_rem <= 0))
                st.rerun()


def _roadmap_page():
    st.markdown("<div class='esl-card'><h2>Hello Judges, kindly follow the instructions to use ES'L / اسأل</h2><p>Default accounts use password <code>111</code>. Teachers are scoped to their own sections, and Grade 9 / Grade 10 reports are generated separately.</p></div>", unsafe_allow_html=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Default Teachers (5 Accounts — Password: `111`)**")
        st.table(pd.DataFrame([{"Teacher": t, "Sections": ", ".join(TEACHER_SECTIONS_MAP[t])} for t in DEFAULT_TEACHERS]))
    with c2:
        st.markdown("**Default Students (5 Accounts — Password: `111`)**")
        st.table(pd.DataFrame([{"Username": s[0], "Name": s[1], "Teacher": s[2], "Grade": s[3], "Section": s[4]} for s in DEFAULT_STUDENTS]))

    st.subheader("Part 1 — Teacher Walkthrough")
    st.info("**Default Teacher Account:** `Rania_ESL`  |  **Password:** `111`  |  **Sections:** `G9-A` (Grade 9), `A-IG` (Grade 10)")
    st.markdown(
        """
1. Click **Home Page**, open **Teacher Portal**, and sign in as `Rania_ESL` / `111`.
2. In **Active Grade & Section Context**, choose **Grade 9** and **`G9-A`** so topics, roster, and Excel export apply strictly to Grade 9.
3. Select **`Ex 6 Formal/Semi-Formal Article`** under **Defined Focus**, enter **`Heart of Secondary Education`**, and click **Save Topic**.
4. Add an office-hour slot during school hours (`07:30–15:00`, today or future date).
5. After student submission, approve the log, save the worksheet score (`/15`), and build the **Grade 9 Excel report**.
        """
    )

    st.divider()
    st.subheader("Part 2 — Student Instructions")
    st.info("**Default Student Account (assigned to `Rania_ESL`):** `karim_0511`  |  **Password:** `111`  |  Grade 9 — `G9-A`")
    st.markdown(
        """
6. Sign out from the teacher portal, open **Student Portal**, and sign in as `karim_0511` / `111`.
7. Paste the sample article below into **Write Your Paper 1 Answer** and click **Submit Attempt**:
        """
    )
    st.code(SAMPLE_JURY_ARTICLE, language=None)
    st.markdown(
        """
8. Up to **3 attempts** per topic are supported (`50/25/25`, or `80/10/10` on jumps &ge; 5), unlocking the 15-question 4-minute quiz when eligible.
9. Return to `Rania_ESL` / `111` to **Approve Log**, export the cohort **Excel report**, and review **Approved Coaching Logs** as `karim_0511`.
        """
    )

    if st.button("Back to Home Page", key="roadmap_back_home", use_container_width=True):
        _set_role(None)


def _evidence_page():
    st.markdown("<div class='esl-card'><h2>ES'L / اسأل — Live Evidence Showcase</h2><p>Visual proof of the evaluation progress bar, multi-agent workflow, sample log, MCQ sample, and Excel report.</p></div>", unsafe_allow_html=True)

    ev_dirs = [EVIDENCE_FOLDER, "./evidence", "."]
    ev_map = {
        "Progress Bar": ["progress_bar.png", "progress.png"],
        "Agents Working": ["agents_working.png", "agents.png"],
        "Sample Log": ["log_sample.png", "sample_log.png", "log.png"],
        "MCQ Sample": ["mcq_sample.png", "mcq.png"],
        "Excel Sample": ["excel_sample.png", "excel.png"],
    }
    found_any = False
    for label, candidates in ev_map.items():
        for d in ev_dirs:
            for fn in candidates:
                fp = os.path.join(d, fn)
                if os.path.exists(fp):
                    st.subheader(label)
                    st.image(fp, use_container_width=True)
                    found_any = True
                    break
            else:
                continue
            break

    st.subheader("1. Progress Bar & Active Agents Workflow")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Agent 1: Examiner", "10% → 35%", "CAIE /15 Rubric")
    c2.metric("Agent 2: Linguistics", "35% → 65%", "Error Detection")
    c3.metric("Agent 3: Socratic", "65% → 88%", "3 Guiding Hints")
    c4.metric("Agent 4: Summary", "88% → 100%", "Pending Approval")
    st.progress(100, text="100% — Submitted for Teacher Approval (4-Role Pipeline Complete)")

    st.subheader("2. Sample Coaching Log (Pending / Approved Preview)")
    st.markdown(
        """<div class='esl-approved'><strong>Ex 6 Formal/Semi-Formal Article: Heart of Secondary Education — Attempt #1/3 (Log #1)</strong> • <strong>9/15</strong> (Rania_ESL)<br/>
        [Examiner] Content: 4/6 | Language: 5/9 | Total: 9/15 (Word count check &amp; register note).<br/>
        [Linguistics] Subject-verb agreement (<em>it teach &rarr; it teaches</em>) and informal phrasing (<em>stuff</em>).<br/>
        [Socratic] 1) How can you replace <em>many stuff</em> with formal vocabulary? 2) Which verbs need past tense in your narrative example?</div>""",
        unsafe_allow_html=True,
    )

    st.subheader("3. Sample Tailored 15-Question MCQ Item")
    st.markdown(
        """<div class='esl-approved'><strong>Q1 (Language — Subject-Verb Agreement):</strong> In <em>"Secondary school is very important because it teach them many stuff"</em>, which revision fits Cambridge IGCSE ESL (0510/0511)?<br/>
        • A) <code>it teaches them many things</code> &nbsp;• B) <code>it teaching them stuff</code> &nbsp;• C) <code>it teach many stuff</code> &nbsp;• D) <code>it are teaching stuff</code><br/>
        <strong>Answer Key:</strong> A &nbsp;|&nbsp; <strong>Explanation:</strong> Singular <em>it</em> requires <em>teaches</em>, and formal/semi-formal articles avoid slang like <em>stuff</em>.</div>""",
        unsafe_allow_html=True,
    )

    st.subheader("4. Sample Excel Report (`Class_Summary` — Separated by Grade)")
    sample_df = pd.DataFrame([
        {"Cohort Grade": "Grade 9", "Student": "Karim Zaid (@karim_0511)", "Section": "G9-A", "Mode": "Formative", "Attempt 1 (/15)": 9, "Weighted (/15)": 10.5, "Quiz (/15)": "12/15", "Worksheet (/15)": "11/15", "Check Status": "Scores Match"},
        {"Cohort Grade": "Grade 10", "Student": "Layla Mansour (@layla_0510)", "Section": "A-IG", "Mode": "Formative", "Attempt 1 (/15)": 13, "Weighted (/15)": 13.0, "Quiz (/15)": "14/15", "Worksheet (/15)": "13/15", "Check Status": "Scores Match"},
    ])
    st.dataframe(sample_df, use_container_width=True)
    if not found_any:
        st.caption("Tip: Place `progress_bar.png`, `agents_working.png`, `log_sample.png`, `mcq_sample.png`, and `excel_sample.png` into `evidence/` or `04_Evidence` to display screenshot images above the cards.")

    if st.button("Back to Home Page", key="evidence_back_home", use_container_width=True):
        _set_role(None)


def _home_page():
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Student Portal", use_container_width=True):
            _set_role("student")
    with c2:
        if st.button("Teacher Portal", use_container_width=True):
            _set_role("teacher")

    c3, c4 = st.columns(2)
    with c3:
        if st.button("Judges Roadmap", use_container_width=True):
            _set_role("roadmap")
    with c4:
        if st.button("Evidence", use_container_width=True):
            _set_role("evidence")

    st.divider()
    render_help_guide("all", False)


def _student_portal():
    if st.session_state.student is None:
        with st.form("stu_login"):
            u, p = st.text_input("Username"), st.text_input("Password", type="password")
            if st.form_submit_button("Sign In"):
                obj, err = sign_in_student(u, p)
                if err:
                    st.error(err)
                else:
                    _clear_student_widget_state()
                    st.session_state.student = obj
                    st.rerun()
        render_help_guide("student", False)
        return

    stu = st.session_state.student
    busy = bool(st.session_state.get("submitting", False))
    a, b = st.columns([4, 1])
    a.success(f"Student: **{stu['display_name']} (@{stu['username']})** | **{stu['grade_level']} — {stu['section']}** | Teacher: **{stu['assigned_teacher']}**")
    if b.button("Sign Out", disabled=busy):
        _clear_student_widget_state()
        st.session_state.student = None
        st.rerun()

    render_help_guide("student", False)
    _password_box("student", stu["username"])
    _notifications_box("student", stu["username"])

    topics = list_topics_for_teacher(stu["assigned_teacher"], grade_filter=stu["grade_level"], section_filter=stu["section"])
    slots = get_open_slots(stu["assigned_teacher"])
    if topics:
        idx = st.selectbox("Select Topic", range(len(topics)), format_func=lambda i: f"#{topics[i][0]} [{topics[i][3]}] {topics[i][4]}", key=f"top_{stu['username']}", disabled=busy)
        tid, tpap, tskill, tmode, ttit, tprm, *_ = topics[idx]
        st.info(f"**{ttit}** ({tmode} • {tskill})\n\n{tprm}")
        if tmode == "Formative":
            st.caption("🟢 **Formative Mode:** Socratic coaching hints are active after submission (once approved by your teacher).")
        else:
            st.caption("🟠 **Summative Mode:** Formal check — no Socratic hints during this attempt.")
        stats = get_attempt_stats(stu["username"], tid)
        st.write(f"Attempts: **{stats['used']}/3** | Best: **{stats['best']}/15** | Weighted Writing: **{stats['weighting']['weighted_score']}/15**")
        draft = st.text_area("Write Your Paper 1 Answer", height=160, key=f"dr_{stu['username']}_{tid}", disabled=busy)
        omitted = st.number_input("Omitted Bullet Points (Ex 5 only)", min_value=0, max_value=2, value=0, key=f"om_{stu['username']}_{tid}", disabled=busy) if "Ex 5" in tskill else 0
        if st.button("Submit Attempt", disabled=(not stats["can_submit"]) or busy):
            if len(draft.strip().split()) < 5:
                st.warning("Write at least 5 words.")
            else:
                st.session_state.submitting = True
                box, prog = st.empty(), st.progress(10, text="10% — Running Agent: Examiner...")
                box.info("Working Agent: **Examiner**")
                try:
                    att = stats["used"] + 1
                    ex, _ = run_examiner(tpap, tskill, ttit, draft.strip(), omitted_bullets=int(omitted))
                    prog.progress(35, text="35% — Running Agent: Linguistics...")
                    box.info("Working Agent: **Linguistics**")
                    li, _ = run_linguistics(draft.strip(), ex)
                    prog.progress(65, text="65% — Running Agent: Socratic...")
                    box.info("Working Agent: **Socratic**")
                    so, _ = run_socratic(draft.strip(), f"{ex}\n{li}", assessment_mode=tmode)
                    prog.progress(88, text="88% — Running Agent: Summary...")
                    box.info("Working Agent: **Summary**")
                    su, _ = run_summary(stu["display_name"], stu["username"], stu["assigned_teacher"], ttit, att, ex, li, so)
                    save_attempt_log(stu["username"], stu["display_name"], stu["assigned_teacher"], tid, ttit, att, tpap, tskill, draft.strip(), f"{ex}\n\n{li}", so, su, omitted_bullets=int(omitted))
                    prog.progress(100, text="100% — Submitted for Teacher Approval")
                    box.success("Submitted! Feedback will appear in **Approved Coaching Logs** after teacher approval.")
                    st.session_state.submitting = False
                except Exception as e:
                    prog.empty()
                    box.empty()
                    st.session_state.submitting = False
                    st.error(friendly_error(e, "submitting attempt"))
        if stats["quiz_unlocked"]:
            _quiz_section(stu["username"], tid, ttit, tskill, max(1, stats["used"]), stats["case_label"], stats["content_q_count"], stats["language_q_count"], stats["all_weaknesses"], stats["all_socratic"])
        ind = get_indoor_worksheet_grade(stu["username"], tid)
        if ind:
            st.success(f"Classroom Worksheet Score: **{ind[0]}/15**")

    st.divider()
    st.subheader("Office-Hour Schedule")
    _schedule_table(get_teacher_meetings(stu["assigned_teacher"]), hide_others=True, current_user=stu["username"])
    st.divider()
    _approved_logs_section(stu["username"])
    st.divider()
    st.subheader("Book an Office-Hour Slot (Attempt 3 < 12/15)")
    for lid, ltea, _, lttit, latt, _, _, _, _, _, _, ltot, lwk, _, _ in get_student_logs(stu["username"]):
        if latt >= 3 and ltot < 12 and slots:
            with st.container(border=True):
                st.write(f"**{lttit}** — Attempt **{latt}/3** | **{ltot}/15**")
                q_in = st.text_input("Question (min 6 chars)", key=f"bq_{stu['username']}_{lid}", disabled=busy)
                si = st.selectbox("Open Slots", range(len(slots)), format_func=lambda i: f"#{slots[i][0]} | {slots[i][1]} | {slots[i][2]}-{slots[i][3]}", key=f"bs_{stu['username']}_{lid}", disabled=busy)
                if st.button("Book This Slot", key=f"bb_{stu['username']}_{lid}", disabled=busy):
                    ok, msg = book_slot(slots[si][0], ltea, stu["username"], stu["display_name"], lttit, ltot, lwk, q_in)
                    (st.success if ok else st.warning)(msg)
                    if ok:
                        st.rerun()


def _teacher_portal():
    if st.session_state.teacher is None:
        mode = st.radio("Choose Action", ["Sign In", "Sign Up"], horizontal=True)
        with st.form("tea_auth"):
            tn, pw = st.text_input("Teacher Name"), st.text_input("Password", type="password")
            pw2 = st.text_input("Confirm Password", type="password") if mode == "Sign Up" else ""
            if st.form_submit_button(mode):
                ok, err = sign_in_teacher(tn, pw) if mode == "Sign In" else register_teacher(tn, pw, pw2)
                if ok:
                    st.session_state.teacher = st.query_params["teacher"] = tn.strip()
                    st.rerun()
                else:
                    st.error(err)
        render_help_guide("teacher", False)
        return

    tea = st.session_state.teacher
    st.query_params["teacher"] = tea
    secs = get_teacher_sections(tea)
    avail_grades = sorted({grade_for_section(s) for s in secs if grade_for_section(s) != "All"})
    a, b = st.columns([4, 1])
    a.success(f"Teacher: **{tea}** | Sections: **{', '.join(secs)}**")
    if b.button("Sign Out"):
        st.session_state.teacher = None
        st.query_params.pop("teacher", None)
        st.rerun()

    render_help_guide("teacher", False)
    with st.expander("My Taught Sections (Grade 9 & 10)"):
        picked = st.multiselect("Sections", ALL_SECTIONS, default=secs)
        if st.button("Save My Sections"):
            ok, msg = set_teacher_sections(tea, picked)
            (st.success if ok else st.warning)(msg)
            if ok:
                st.rerun()
    _password_box("teacher", tea)
    _notifications_box("teacher", tea)

    st.subheader("Active Grade & Section Context")
    f_col1, f_col2 = st.columns(2)
    grade_pick = f_col1.selectbox("Active Grade", ["All"] + avail_grades, key="ctx_grade")
    grade_secs = [s for s in secs if grade_pick == "All" or grade_for_section(s) == grade_pick] or secs
    sec_pick = f_col2.selectbox("Active Section", ["All"] + grade_secs, key="ctx_sec")

    all_stu = get_assigned_students_only(tea, section_filter=sec_pick, grade_filter=grade_pick)
    allowed_usernames = {r[0] for r in all_stu}

    c1, c2 = st.columns(2)
    with c1:
        with st.form("add_stu"):
            fn, un = st.text_input("Full Name"), st.text_input("Username")
            gr = st.selectbox("Grade", ["Grade 9", "Grade 10"], index=0 if grade_pick == "Grade 9" else 1)
            sc = st.selectbox("Section", secs)
            ip = st.text_input("Initial Password", value="111")
            if st.form_submit_button("Create Student"):
                ok, msg = provision_student_by_teacher(tea, un, fn, ip, section=sc, grade_level=gr)
                (st.success if ok else st.error)(msg)
                if ok:
                    st.rerun()
    with c2:
        if all_stu:
            with st.form("upd_sec"):
                up = st.selectbox("Student", [r[0] for r in all_stu])
                gr2, sp = st.selectbox("New Grade", ["Grade 9", "Grade 10"], key="gr2"), st.selectbox("New Section", secs, key="sp2")
                if st.form_submit_button("Update Section"):
                    ok, msg = update_student_section_by_teacher(tea, up, sp, new_grade=gr2)
                    (st.success if ok else st.error)(msg)
                    if ok:
                        st.rerun()

    st.divider()
    md = st.radio("Assessment Mode", ASSESSMENT_MODES, horizontal=True)
    if md == "Formative":
        st.info("**Formative (التكويني):** Socratic coaching hints are **ON** — students receive guided questions after attempting (once approved) to improve their draft without auto-rewriting.")
    else:
        st.warning("**Summative (الختامي):** Socratic coaching hints are **OFF** — formal assessment mode with no hints during the attempt.")

    sk = st.selectbox("Defined Focus", PAPER_1_SKILL_FOCUSES, index=1)
    fd = st.text_input("Focus Topic Detail")
    topic_grade = grade_pick if grade_pick != "All" else (grade_for_section(sec_pick) if sec_pick != "All" else "All")
    topic_sec = sec_pick
    st.caption(f"Title: **{build_focus_topic_title(sk, fd)}** • Scope: **{topic_grade} / {topic_sec}**")
    with st.form("topic_f"):
        pap, wks, prm = st.selectbox("Paper", PAPER_1_OPTIONS), st.number_input("Weeks", 1, 4, 1), st.text_area("Prompt Instructions", height=75)
        if st.form_submit_button("Save Topic") and prm.strip():
            create_weekly_topic(tea, pap, sk, md, fd, prm, int(wks), target_grade=topic_grade, target_section=topic_sec)
            st.success("Saved topic.")
            st.rerun()

    topics = list_topics_for_teacher(tea, grade_filter=grade_pick, section_filter=sec_pick)
    if topics and all_stu:
        with st.form("ws_f"):
            su = st.selectbox("Student", [r[0] for r in all_stu], key="ws_s")
            ti = st.selectbox("Topic", [t[0] for t in topics], format_func=lambda i: next((t[4] for t in topics if t[0] == i), str(i)), key="ws_t")
            sc_in = st.number_input("Worksheet (/15)", 0, 15, 10)
            if st.form_submit_button("Save Worksheet Score"):
                save_indoor_worksheet_grade(su, int(ti), tea, int(sc_in))
                st.success("Saved worksheet score.")
                st.rerun()

    st.divider()
    meetings = get_teacher_meetings(tea)
    _schedule_table(meetings, hide_others=False)
    with st.form("slot_f"):
        d_in, st_in, en_in, fmt_in = st.date_input("Date", value=date.today(), min_value=date.today()), st.text_input("Start", "09:00"), st.text_input("End", "09:20"), st.selectbox("Format", ["Online / Zoom", "In-Person / Classroom", "Microsoft Teams"])
        if st.form_submit_button("Add Slot"):
            ok, msg = add_office_slot(tea, d_in.strftime("%Y-%m-%d"), st_in, en_in, fmt_in)
            (st.success if ok else st.error)(msg)
            if ok:
                st.rerun()
    for sl_id, _, _, _, _, bk, _, bn, _, _, _, _, done, _ in meetings:
        if bk and not done and st.button(f"Mark Slot #{sl_id} ({bn}) Completed", key=f"md_{sl_id}"):
            flag_meeting_done(sl_id, tea)
            st.rerun()

    st.divider()
    roster = get_teacher_roster_rows(tea, section_filter=sec_pick, grade_filter=grade_pick)
    if roster:
        st.dataframe(roster, use_container_width=True)

    mf1, mf2 = st.columns(2)
    sel_mcq_stu = mf1.selectbox("MCQ Review Filter — Student", ["All"] + [r[0] for r in all_stu], key="mcq_stu_f")
    sel_mcq_case = mf2.selectbox("MCQ Review Filter — Case", ["All", "High Achiever", "2nd Attempt", "3rd Attempt", "Low Achiever"], key="mcq_case_f")
    if get_submitted_mcq_submissions(tea, student_filter=sel_mcq_stu, case_filter=sel_mcq_case):
        with open(export_mcq_word_doc(tea, student_filter=sel_mcq_stu, case_filter=sel_mcq_case), "rb") as df:
            st.download_button("Download MCQ Review (.docx)", data=df.read(), file_name="esl_asal_mcq_review.docx")
    if st.button("Build Excel Report"):
        xls_path = export_excel_report(tea, section_filter=sec_pick, grade_filter=grade_pick)
        with open(xls_path, "rb") as f:
            st.download_button("Download Excel Report (.xlsx)", data=f.read(), file_name=os.path.basename(xls_path))

    st.divider()
    st.subheader("Student Submissions & Approvals")
    log_stu_filter = st.selectbox("Filter Logs by Student", ["All"] + [r[0] for r in all_stu], key="log_stu_f")
    for lid, un, dn, _, _, tt, att, _, _, _, diag, soc, summ, tot, _, app_f, _ in get_teacher_logs(tea, log_stu_filter, allowed_usernames=allowed_usernames):
        with st.container(border=True):
            st.markdown(f"**Log #{lid}** | **{dn} (@{un})** | *{tt}* | Attempt **{att}/3** | **{tot}/15**")
            st.write(diag)
            st.write(soc)
            st.write(summ)
            if app_f != 1 and st.button(f"Approve Log #{lid}", key=f"ap_{lid}"):
                approve_log(lid, tea)
                st.rerun()


render_header(on_home_callback=lambda: _set_role(None))
if st.session_state.role is None:
    _home_page()
elif st.session_state.role == "student":
    _student_portal()
elif st.session_state.role == "teacher":
    _teacher_portal()
elif st.session_state.role == "roadmap":
    _roadmap_page()
elif st.session_state.role == "evidence":
    _evidence_page()
render_footer()
