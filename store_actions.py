# ==============================================================================
# FILE: store_actions.py (GITHUB / STREAMLIT CLOUD)
# منطق الأعمال، تسجيل الدخول الآمن، الكويز، الساعات المكتبية، وتصدير التقارير
# ==============================================================================

import os
import re
import json
from datetime import datetime, timedelta
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from db_and_errors import DB_LOCK, REPORTS_FOLDER, get_conn, hash_pw, friendly_error, ALL_SECTIONS

SCHOOL_START, SCHOOL_END, MCQ_TIMER_SECONDS = "07:30", "15:00", 240
SKILL_GROUPS = {
    "Grammar & Sentence Structure": ["grammar", "tense", "verb", "agreement", "punctuation", "spelling", "sentence"],
    "Vocabulary Precision": ["vocabulary", "word choice", "lexical", "collocation", "repetitive"],
    "Register & Tone": ["register", "tone", "informal", "formal", "slang", "emoji", "polite"],
    "Cohesion & Task Coverage": ["paragraph", "linking", "cohesive", "content", "word count", "85 words", "omitted", "prompt"],
}


def get_teacher_sections(teacher_name: str) -> list[str]:
    """يرجع الشُعب المسندة للمعلم."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT section_code FROM teacher_sections WHERE lower(trim(teacher_name))=lower(trim(?)) ORDER BY id ASC",
        ((teacher_name or "").strip(),),
    ).fetchall()
    conn.close()
    valid = [r[0] for r in rows if r[0] in ALL_SECTIONS]
    return valid if valid else ["G9-A", "G9-B", "A-IG", "B-IG"]


def set_teacher_sections(teacher_name: str, sections: list[str]) -> tuple[bool, str]:
    """يحفظ الشُعب المختارة للمعلم."""
    chosen = [s.strip() for s in (sections or []) if s.strip() in ALL_SECTIONS]
    if not chosen:
        return False, "Select at least one Grade 9 or Grade 10 section."
    with DB_LOCK:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("DELETE FROM teacher_sections WHERE lower(trim(teacher_name))=lower(trim(?))", ((teacher_name or "").strip(),))
        for s in chosen:
            cur.execute("INSERT OR IGNORE INTO teacher_sections (teacher_name, section_code) VALUES (?, ?)", ((teacher_name or "").strip(), s))
        conn.commit()
        conn.close()
    return True, f"Saved sections: {', '.join(chosen)}"


def build_focus_topic_title(skill_focus: str, focus_detail: str) -> str:
    """يبني عنوان الموضوع التعليمي."""
    focus = (skill_focus or "Ex 6 Formal/Semi-Formal Article").strip()
    detail = (focus_detail or "").strip()
    return f"{focus} — Guided Task" if not detail else (detail if focus.lower() in detail.lower() else f"{focus}: {detail}")


def create_notification(role: str, key: str, ev: str, msg: str):
    """يضيف إشعاراً جديداً لطالب أو معلم."""
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "INSERT INTO notifications (recipient_role, recipient_key, event_type, message, is_read, created_at) VALUES (?, ?, ?, ?, 0, ?)",
            (role.lower(), key.strip(), ev.upper(), msg.strip(), datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
        conn.commit()
        conn.close()


def get_notifications(role: str, key: str, limit: int = 20):
    """يجلب آخر الإشعارات."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, event_type, message, is_read, created_at FROM notifications WHERE lower(recipient_role)=lower(?) AND lower(trim(recipient_key))=lower(trim(?)) ORDER BY id DESC LIMIT ?",
        (role.strip(), key.strip(), int(limit)),
    ).fetchall()
    conn.close()
    return rows


def mark_notification_read(notif_id: int):
    """يعلّم إشعاراً واحداً كمقروء."""
    with DB_LOCK:
        conn = get_conn()
        conn.execute("UPDATE notifications SET is_read=1 WHERE id=?", (int(notif_id),))
        conn.commit()
        conn.close()


def mark_all_notifications_read(role: str, key: str):
    """يعلّم جميع إشعارات المستخدم كمقروءة."""
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "UPDATE notifications SET is_read=1 WHERE lower(recipient_role)=lower(?) AND lower(trim(recipient_key))=lower(trim(?))",
            (role.strip(), key.strip()),
        )
        conn.commit()
        conn.close()


def get_assigned_students_only(teacher_name: str, section_filter: str = "All"):
    """يرجع طلاب المعلم فقط مع فلتر اختياري للشُعبة."""
    conn = get_conn()
    sql = "SELECT username, display_name, assigned_teacher, grade_level, section FROM students WHERE lower(trim(assigned_teacher))=lower(trim(?))"
    params = [(teacher_name or "").strip()]
    if section_filter and section_filter != "All":
        sql += " AND upper(trim(section))=upper(trim(?))"
        params.append(section_filter.strip())
    rows = conn.execute(sql + " ORDER BY grade_level ASC, section ASC, display_name ASC", tuple(params)).fetchall()
    conn.close()
    return rows


def provision_student_by_teacher(teacher_name: str, username: str, display_name: str, password: str, section: str = "G9-A", grade_level: str = "Grade 9"):
    """ينشئ حساب طالب جديد."""
    u, d, pw, sec = (username or "").strip(), (display_name or "").strip(), (password or "").strip(), (section or "G9-A").strip()
    if len(u) < 3 or not d or not pw or sec not in ALL_SECTIONS:
        return False, "Enter valid student details and section."
    try:
        with DB_LOCK:
            conn = get_conn()
            cur = conn.cursor()
            if cur.execute("SELECT 1 FROM students WHERE lower(username)=lower(?)", (u,)).fetchone():
                conn.close()
                return False, f"Username @{u} already exists."
            cur.execute(
                "INSERT INTO students (username, display_name, password_hash, assigned_teacher, grade_level, section) VALUES (?, ?, ?, ?, ?, ?)",
                (u, d, hash_pw(pw), teacher_name.strip(), grade_level, sec),
            )
            conn.commit()
            conn.close()
        return True, f"Created {d} (@{u}) in {grade_level} — {sec}."
    except Exception as e:
        return False, friendly_error(e, "creating student account")


def update_student_section_by_teacher(teacher_name: str, username: str, new_section: str, new_grade: str = "Grade 10"):
    """يحدّث صف وشُعبة الطالب."""
    if new_section not in ALL_SECTIONS:
        return False, "Invalid section."
    with DB_LOCK:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute(
            "UPDATE students SET section=?, grade_level=? WHERE lower(trim(username))=lower(trim(?)) AND lower(trim(assigned_teacher))=lower(trim(?))",
            (new_section, new_grade, username.strip(), teacher_name.strip()),
        )
        conn.commit()
        ok = cur.rowcount > 0
        conn.close()
    return (True, f"Updated @{username} to {new_grade} — {new_section}.") if ok else (False, "Student not found.")


def sign_in_student(username: str, password: str):
    """يتحقق من بيانات دخول الطالب."""
    conn = get_conn()
    row = conn.execute(
        "SELECT username, display_name, password_hash, assigned_teacher, grade_level, section FROM students WHERE lower(trim(username))=lower(trim(?))",
        ((username or "").strip(),),
    ).fetchone()
    conn.close()
    if not row or hash_pw((password or "").strip()) != row[2]:
        return None, "Incorrect username or password."
    return {"username": row[0], "display_name": row[1], "assigned_teacher": row[3], "grade_level": row[4], "section": row[5]}, None


def change_student_password(username: str, old_pw: str, new_pw: str, confirm_pw: str) -> tuple[bool, str]:
    """يغيّر كلمة مرور الطالب."""
    if len((new_pw or "").strip()) < 4 or new_pw != confirm_pw:
        return False, "Passwords must match (min 4 chars)."
    with DB_LOCK:
        conn = get_conn()
        cur = conn.cursor()
        row = cur.execute("SELECT password_hash FROM students WHERE lower(trim(username))=lower(trim(?))", (username.strip(),)).fetchone()
        if not row or hash_pw(old_pw) != row[0]:
            conn.close()
            return False, "Current password is incorrect."
        cur.execute("UPDATE students SET password_hash=? WHERE lower(trim(username))=lower(trim(?))", (hash_pw(new_pw.strip()), username.strip()))
        conn.commit()
        conn.close()
    return True, "Password updated!"


def register_teacher(teacher_name: str, password: str, confirm_password: str):
    """ينشئ حساب معلم جديد."""
    t = (teacher_name or "").strip()
    if len(t) < 2 or len((password or "").strip()) < 4 or password != confirm_password:
        return False, "Enter teacher name and matching passwords (min 4 chars)."
    with DB_LOCK:
        conn = get_conn()
        cur = conn.cursor()
        if cur.execute("SELECT 1 FROM teachers WHERE lower(trim(teacher_name))=lower(trim(?))", (t,)).fetchone():
            conn.close()
            return False, f"Teacher {t} already exists."
        cur.execute("INSERT INTO teachers (teacher_name, password_hash) VALUES (?, ?)", (t, hash_pw(password.strip())))
        for s in ("G9-A", "G9-B", "A-IG", "B-IG"):
            cur.execute("INSERT OR IGNORE INTO teacher_sections (teacher_name, section_code) VALUES (?, ?)", (t, s))
        conn.commit()
        conn.close()
    return True, f"Teacher {t} created."


def sign_in_teacher(teacher_name: str, password: str):
    """يتحقق من دخول المعلم مع تجاهل الأحرف الكبيرة/الصغيرة والمسافات الزائدة."""
    conn = get_conn()
    row = conn.execute(
        "SELECT password_hash FROM teachers WHERE lower(trim(teacher_name))=lower(trim(?))",
        ((teacher_name or "").strip(),),
    ).fetchone()
    conn.close()
    if not row or hash_pw((password or "").strip()) != row[0]:
        return False, "Incorrect teacher name or password."
    return True, None


def change_teacher_password(teacher_name: str, old_pw: str, new_pw: str, confirm_pw: str) -> tuple[bool, str]:
    """يغيّر كلمة مرور المعلم."""
    if len((new_pw or "").strip()) < 4 or new_pw != confirm_pw:
        return False, "Passwords must match (min 4 chars)."
    with DB_LOCK:
        conn = get_conn()
        cur = conn.cursor()
        row = cur.execute("SELECT password_hash FROM teachers WHERE lower(trim(teacher_name))=lower(trim(?))", (teacher_name.strip(),)).fetchone()
        if not row or hash_pw(old_pw) != row[0]:
            conn.close()
            return False, "Current password is incorrect."
        cur.execute("UPDATE teachers SET password_hash=? WHERE lower(trim(teacher_name))=lower(trim(?))", (hash_pw(new_pw.strip()), teacher_name.strip()))
        conn.commit()
        conn.close()
    return True, "Teacher password updated!"


def create_weekly_topic(teacher_name: str, paper: str, skill_focus: str, assessment_mode: str, focus_detail: str, prompt_text: str, weeks: int = 1):
    """ينشئ موضوعاً بوضع Formative أو Summative."""
    mode = assessment_mode if assessment_mode in ("Formative", "Summative") else "Formative"
    title = build_focus_topic_title(skill_focus, focus_detail)
    days = max(1, int(weeks)) * 7
    now = datetime.now()
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "INSERT INTO topics (teacher_name, paper, skill_focus, assessment_mode, title, prompt_text, duration_days, start_date, due_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (teacher_name.strip(), paper, skill_focus, mode, title, prompt_text.strip(), days, now.strftime("%Y-%m-%d"), (now + timedelta(days=days)).strftime("%Y-%m-%d")),
        )
        conn.commit()
        conn.close()


def list_topics_for_teacher(teacher_name: str):
    """يرجع مواضيع المعلم."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, paper, skill_focus, assessment_mode, title, prompt_text, duration_days, start_date, due_date FROM topics WHERE lower(trim(teacher_name))=lower(trim(?)) ORDER BY id DESC",
        ((teacher_name or "").strip(),),
    ).fetchall()
    conn.close()
    return rows


def compute_attempt_weighting(scores: list[int]) -> dict:
    """يحسب الوزن (50/25/25 أو 80/10/10 عند قفزة >= 5)."""
    if not scores:
        return {"weighted_score": 0.0}
    a1 = scores[0]
    a2 = scores[1] if len(scores) >= 2 else a1
    a3 = scores[2] if len(scores) >= 3 else a2
    gap = max(scores[1:]) - a1 if len(scores) > 1 else 0
    w1, w2, w3 = (1.0, 0.0, 0.0) if len(scores) == 1 else ((0.80, 0.10, 0.10) if gap >= 5 else (0.50, 0.25, 0.25))
    return {"weighted_score": round(a1 * w1 + a2 * w2 + a3 * w3, 2)}


def get_attempt_stats(username: str, topic_id: int) -> dict:
    """يحسب إحصاءات محاولات الطالب وتوزيع أسئلة الكويز."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT attempt_number, content_score, language_score, score_total, weaknesses_text, socratic_questions FROM logs WHERE lower(trim(username))=lower(trim(?)) AND topic_id=? ORDER BY attempt_number ASC",
        ((username or "").strip(), int(topic_id)),
    ).fetchall()
    conn.close()
    scores = [int(r[3] or 0) for r in rows]
    c_scores, l_scores = [int(r[1] or 0) for r in rows], [int(r[2] or 0) for r in rows]
    used = len(scores)
    a1, a2, a3 = (scores[0] if used >= 1 else 0), (scores[1] if used >= 2 else 0), (scores[2] if used >= 3 else 0)
    is_high = (a1 >= 13) or (a2 >= 12)
    avg_c = (sum(c_scores) / len(c_scores)) / 6.0 if c_scores else 0.5
    avg_l = (sum(l_scores) / len(l_scores)) / 9.0 if l_scores else 0.5
    c_q, l_q = (9, 6) if avg_c < avg_l - 0.12 else ((4, 11) if avg_l < avg_c - 0.12 else (6, 9))
    return {
        "used": used,
        "scores": scores,
        "best": max(scores, default=0),
        "can_submit": used < 3,
        "weighting": compute_attempt_weighting(scores),
        "quiz_unlocked": is_high or (used >= 2),
        "case_label": "High Achiever Challenge" if is_high else ("Low Achiever (<12 on Attempt 3)" if used >= 3 and a3 < 12 else f"{used} Attempt(s)"),
        "content_q_count": c_q,
        "language_q_count": l_q,
        "all_weaknesses": "; ".join(r[4] for r in rows if r[4]),
        "all_socratic": "\n".join(r[5] for r in rows if r[5]),
    }


def parse_marks_and_weaknesses(text: str, draft_words: int = 120, omitted_bullets: int = 0) -> tuple[int, int, int, list[str]]:
    """يستخرج درجات Content/Language ويطبق حدود CAIE الرسمية."""
    low = (text or "").lower()
    mc = re.search(r"content[^0-9]*(\d+)\s*/\s*6", low)
    ml = re.search(r"language[^0-9]*(\d+)\s*/\s*9", low)
    c_mark = max(0, min(6, int(mc.group(1)))) if mc else 3
    l_mark = max(0, min(9, int(ml.group(1)))) if ml else 5
    if draft_words < 85 or omitted_bullets in (1, 2):
        c_mark = min(c_mark, 2)
    total = max(0, min(15, c_mark + l_mark))
    weaknesses = [k for k, kws in SKILL_GROUPS.items() if any(w in low for w in kws)] or ["Grammar & Sentence Structure"]
    return c_mark, l_mark, total, weaknesses


def save_attempt_log(username, display_name, teacher, topic_id, topic_title, attempt_number, paper, skill, draft, diagnostic_note, socratic_questions, summary_note, omitted_bullets: int = 0):
    """يحفظ المحاولة بانتظار اعتماد المعلم ويرسل إشعاراً."""
    c_mark, l_mark, score, weaknesses = parse_marks_and_weaknesses(
        f"{diagnostic_note}\n{summary_note}",
        draft_words=len((draft or "").split()),
        omitted_bullets=omitted_bullets,
    )
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "INSERT INTO logs (username, display_name, teacher, topic_id, topic_title, attempt_number, paper, skill, draft, diagnostic_note, socratic_questions, summary_note, content_score, language_score, score_total, weaknesses_text, approved) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
            (username.strip(), display_name.strip(), teacher.strip(), int(topic_id), topic_title.strip(), int(attempt_number), paper, skill, draft.strip(), diagnostic_note, socratic_questions, summary_note, c_mark, l_mark, score, ", ".join(weaknesses)),
        )
        conn.commit()
        conn.close()
    create_notification("teacher", teacher, "SUBMISSION", f"{display_name} (@{username}) submitted Attempt #{attempt_number}/3 ({score}/15).")
    return score, weaknesses


def get_student_logs(username: str):
    """يجلب سجلات الطالب."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, teacher, topic_id, topic_title, attempt_number, paper, skill, draft, diagnostic_note, socratic_questions, summary_note, score_total, weaknesses_text, approved, created_at FROM logs WHERE lower(trim(username))=lower(trim(?)) ORDER BY id DESC",
        ((username or "").strip(),),
    ).fetchall()
    conn.close()
    return rows


def get_teacher_logs(teacher_name: str, student_filter: str = "All"):
    """يجلب سجلات المعلم مع فلتر الطالب."""
    conn = get_conn()
    sql = "SELECT id, username, display_name, teacher, topic_id, topic_title, attempt_number, paper, skill, draft, diagnostic_note, socratic_questions, summary_note, score_total, weaknesses_text, approved, created_at FROM logs WHERE lower(trim(teacher))=lower(trim(?))"
    params = [(teacher_name or "").strip()]
    if student_filter and student_filter != "All":
        sql += " AND lower(trim(username))=lower(trim(?))"
        params.append(student_filter.strip())
    rows = conn.execute(sql + " ORDER BY id DESC", tuple(params)).fetchall()
    conn.close()
    return rows


def approve_log(log_id: int, teacher_name: str):
    """يعتمد محاولة الطالب ويُشعره."""
    with DB_LOCK:
        conn = get_conn()
        cur = conn.cursor()
        row = cur.execute(
            "SELECT username, topic_title, attempt_number, score_total FROM logs WHERE id=? AND lower(trim(teacher))=lower(trim(?))",
            (int(log_id), teacher_name.strip()),
        ).fetchone()
        if row:
            cur.execute("UPDATE logs SET approved=1 WHERE id=? AND lower(trim(teacher))=lower(trim(?))", (int(log_id), teacher_name.strip()))
            conn.commit()
        conn.close()
    if row:
        create_notification("student", row[0], "LOG_APPROVED", f"Approved Attempt #{row[2]}/3 ({row[3]}/15) on '{row[1]}'.")


def save_auto_mcq_quiz(username: str, topic_id: int, questions: list[dict], quiz_mode: str = "Standard"):
    """يحفظ الكويز المخصص للطالب والموضوع."""
    if not questions:
        return
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "INSERT INTO mcq_quizzes (username, topic_id, quiz_mode, questions_json, answers_json, total_questions, correct_count, started_at, completed_at) VALUES (?, ?, ?, ?, '{}', ?, -1, '', '') ON CONFLICT(username, topic_id) DO NOTHING",
            (username.strip(), int(topic_id), quiz_mode, json.dumps(questions, ensure_ascii=False), len(questions)),
        )
        conn.commit()
        conn.close()


def start_mcq_timer_if_needed(username: str, topic_id: int) -> int:
    """يبدأ مؤقت 240 ثانية ويُرجع الثواني المتبقية."""
    now = datetime.now()
    with DB_LOCK:
        conn = get_conn()
        cur = conn.cursor()
        row = cur.execute(
            "SELECT started_at, correct_count FROM mcq_quizzes WHERE lower(trim(username))=lower(trim(?)) AND topic_id=?",
            (username.strip(), int(topic_id)),
        ).fetchone()
        if not row or int(row[1]) >= 0:
            conn.close()
            return 0 if row else MCQ_TIMER_SECONDS
        started = (row[0] or "").strip()
        if not started:
            started = now.isoformat()
            cur.execute("UPDATE mcq_quizzes SET started_at=? WHERE lower(trim(username))=lower(trim(?)) AND topic_id=?", (started, username.strip(), int(topic_id)))
            conn.commit()
        conn.close()
    try:
        elapsed = (now - datetime.fromisoformat(started)).total_seconds()
        return max(0, int(round(MCQ_TIMER_SECONDS - elapsed)))
    except ValueError:
        return MCQ_TIMER_SECONDS


def get_mcq_quiz(username: str, topic_id: int):
    """يسترجع الكويز الخاص بالطالب."""
    conn = get_conn()
    row = conn.execute(
        "SELECT id, quiz_mode, questions_json, answers_json, total_questions, correct_count, started_at, completed_at FROM mcq_quizzes WHERE lower(trim(username))=lower(trim(?)) AND topic_id=?",
        (username.strip(), int(topic_id)),
    ).fetchone()
    conn.close()
    if not row:
        return None
    return {
        "id": row[0],
        "quiz_mode": row[1],
        "questions": json.loads(row[2]),
        "answers": json.loads(row[3] or "{}"),
        "total": row[4],
        "correct": row[5],
        "started_at": row[6] or "",
        "completed_at": row[7] or "",
    }


def submit_mcq_answers(username: str, topic_id: int, selected_answers: dict[int, str], timed_out: bool = False) -> tuple[int, int]:
    """يصحح الكويز ويحفظ النتيجة."""
    quiz = get_mcq_quiz(username, topic_id)
    if not quiz or quiz["correct"] >= 0:
        return (quiz["correct"], quiz["total"]) if quiz else (0, 0)
    correct, ans_map = 0, {}
    for i, q in enumerate(quiz["questions"]):
        chosen = (selected_answers.get(i) or "").strip().upper()
        scheme = (q.get("answer") or "").strip().upper()
        ans_map[str(i)] = chosen or "Unanswered"
        if chosen and chosen == scheme:
            correct += 1
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M") + (" (Time up)" if timed_out else "")
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "UPDATE mcq_quizzes SET correct_count=?, answers_json=?, completed_at=? WHERE lower(trim(username))=lower(trim(?)) AND topic_id=?",
            (correct, json.dumps(ans_map, ensure_ascii=False), stamp, username.strip(), int(topic_id)),
        )
        conn.commit()
        conn.close()
    return correct, quiz["total"]


def get_submitted_mcq_submissions(teacher_name: str, student_filter: str = "All", case_filter: str = "All") -> list[dict]:
    """يرجع الكويزات المكتملة للمعلم مع الفلاتر."""
    conn = get_conn()
    sql = "SELECT q.username, s.display_name, s.section, t.title, q.quiz_mode, q.questions_json, q.answers_json, q.correct_count, q.total_questions, q.completed_at FROM mcq_quizzes q JOIN students s ON lower(trim(q.username))=lower(trim(s.username)) JOIN topics t ON q.topic_id=t.id WHERE lower(trim(s.assigned_teacher))=lower(trim(?)) AND q.correct_count>=0"
    params = [teacher_name.strip()]
    if student_filter and student_filter != "All":
        sql += " AND lower(trim(q.username))=lower(trim(?))"
        params.append(student_filter.strip())
    rows = conn.execute(sql + " ORDER BY s.display_name ASC, t.id DESC", tuple(params)).fetchall()
    conn.close()
    out = []
    for u, d, sec, tt, qm, qj, aj, cc, tq, ca in rows:
        if case_filter != "All" and case_filter.lower() not in (qm or "").lower():
            continue
        qs, am = json.loads(qj or "[]"), json.loads(aj or "{}")
        items = [
            {
                "q_num": i + 1,
                "question": q.get("question", ""),
                "student_answer": str(am.get(str(i), "Unanswered")),
                "mark": "Correct" if str(am.get(str(i), "")).upper() == str(q.get("answer", "")).upper() else "Incorrect",
                "correct_answer": str(q.get("answer", "")),
                "explanation": q.get("explanation", ""),
            }
            for i, q in enumerate(qs)
        ]
        out.append({"student_name": d, "username": u, "section": sec, "topic": tt, "case": qm, "score": f"{cc}/{tq}", "submitted_at": ca, "items": items})
    return out


def export_mcq_word_doc(teacher_name: str, student_filter: str = "All", case_filter: str = "All", filename: str = "esl_kings_mcq_review.docx") -> str:
    """يصدّر ملف Word لمراجعة الكويز."""
    out_path = os.path.join(REPORTS_FOLDER, filename)
    subs = get_submitted_mcq_submissions(teacher_name, student_filter, case_filter)
    doc = Document()
    doc.add_heading("ES'L / اسأل — Post-Submission MCQ Review", level=1).alignment = WD_ALIGN_PARAGRAPH.CENTER
    for idx, sub in enumerate(subs):
        if idx > 0:
            doc.add_page_break()
        doc.add_heading(f"{sub['student_name']} (@{sub['username']}) — {sub['section']}", level=2)
        doc.add_paragraph(f"Topic: {sub['topic']} | Score: {sub['score']} | Submitted: {sub['submitted_at']}")
        for it in sub["items"]:
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(6)
            p.add_run(f"Q{it['q_num']}: ").bold = True
            p.add_run(it["question"])
            tbl = doc.add_table(rows=4, cols=2)
            tbl.style = "Table Grid"
            for r_i, (k, v) in enumerate([("Student", it["student_answer"]), ("Mark", it["mark"]), ("Key", it["correct_answer"]), ("Explanation", it["explanation"])]):
                tbl.cell(r_i, 0).width, tbl.cell(r_i, 1).width = Inches(1.5), Inches(5.0)
                tbl.cell(r_i, 0).paragraphs[0].add_run(k).bold = True
                run = tbl.cell(r_i, 1).paragraphs[0].add_run(str(v))
                if k == "Mark":
                    run.bold = True
                    run.font.color.rgb = RGBColor(0x16, 0x65, 0x34) if it["mark"] == "Correct" else RGBColor(0x99, 0x1B, 0x1B)
    doc.save(out_path)
    return out_path


def save_indoor_worksheet_grade(username: str, topic_id: int, teacher_name: str, indoor_score: int, note: str = ""):
    """يحفظ درجة ورقة العمل الصفية."""
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "INSERT INTO indoor_worksheets (username, topic_id, teacher_name, indoor_score, teacher_note, graded_at) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(username, topic_id) DO UPDATE SET indoor_score=excluded.indoor_score, teacher_note=excluded.teacher_note, graded_at=excluded.graded_at",
            (username, int(topic_id), teacher_name, max(0, min(15, int(indoor_score))), note.strip(), datetime.now().strftime("%Y-%m-%d %H:%M")),
        )
        conn.commit()
        conn.close()


def get_indoor_worksheet_grade(username: str, topic_id: int):
    """يجلب درجة ورقة العمل الصفية."""
    conn = get_conn()
    row = conn.execute(
        "SELECT indoor_score, teacher_note, graded_at FROM indoor_worksheets WHERE lower(trim(username))=lower(trim(?)) AND topic_id=?",
        (username.strip(), int(topic_id)),
    ).fetchone()
    conn.close()
    return row


def _norm_hhmm(t_str: str) -> str:
    """ينسق الوقت بصيغة HH:MM."""
    parts = (t_str or "").strip().split(":")
    if len(parts) != 2:
        return ""
    try:
        h, m = int(parts[0]), int(parts[1])
        return f"{h:02d}:{m:02d}" if 0 <= h <= 23 and 0 <= m <= 59 else ""
    except ValueError:
        return ""


def cleanup_office_slots():
    """يحذف المواعيد غير المحجوزة المنتهية."""
    now = datetime.now()
    today_s, now_s = now.strftime("%Y-%m-%d"), now.strftime("%H:%M")
    with DB_LOCK:
        conn = get_conn()
        cur = conn.cursor()
        rows = cur.execute("SELECT id, slot_date, start_time, end_time FROM office_hours WHERE is_booked=0").fetchall()
        bad = [
            (r[0],)
            for r in rows
            if not _norm_hhmm(r[2])
            or not _norm_hhmm(r[3])
            or _norm_hhmm(r[2]) < SCHOOL_START
            or _norm_hhmm(r[3]) > SCHOOL_END
            or _norm_hhmm(r[2]) >= _norm_hhmm(r[3])
            or r[1] < today_s
            or (r[1] == today_s and _norm_hhmm(r[3]) <= now_s)
        ]
        if bad:
            cur.executemany("DELETE FROM office_hours WHERE id=? AND is_booked=0", bad)
            conn.commit()
        conn.close()


def add_office_slot(teacher_name: str, slot_date: str, start_time: str, end_time: str, mode: str):
    """يضيف موعد ساعة مكتبية ضمن 07:30-15:00."""
    st_n, en_n = _norm_hhmm(start_time), _norm_hhmm(end_time)
    if slot_date < datetime.now().strftime("%Y-%m-%d") or not st_n or not en_n or st_n >= en_n or st_n < SCHOOL_START or en_n > SCHOOL_END:
        return False, "Use today/future date and time between 07:30 and 15:00."
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "INSERT INTO office_hours (teacher_name, slot_date, start_time, end_time, meeting_mode, is_booked, meeting_done, done_at) VALUES (?, ?, ?, ?, ?, 0, 0, '')",
            (teacher_name, slot_date, st_n, en_n, mode),
        )
        conn.commit()
        conn.close()
    return True, f"Added slot {slot_date} ({st_n}-{en_n})."


def get_open_slots(teacher_name: str):
    """يرجع المواعيد المتاحة."""
    cleanup_office_slots()
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, slot_date, start_time, end_time, meeting_mode FROM office_hours WHERE lower(trim(teacher_name))=lower(trim(?)) AND is_booked=0 AND slot_date>=? ORDER BY slot_date ASC, start_time ASC",
        (teacher_name.strip(), datetime.now().strftime("%Y-%m-%d")),
    ).fetchall()
    conn.close()
    return rows


def book_slot(slot_id: int, teacher_name: str, username: str, display_name: str, topic_title: str, score_total: int, weaknesses: str, questions: str):
    """يحجز موعداً للطالب."""
    if len((questions or "").strip()) < 6:
        return False, "Write a question (min 6 chars)."
    with DB_LOCK:
        conn = get_conn()
        cur = conn.cursor()
        cur.execute(
            "UPDATE office_hours SET is_booked=1, booked_by_username=?, booked_by_name=?, topic_title=?, score_total=?, weaknesses_text=?, prepared_questions=?, meeting_done=0, done_at='' WHERE id=? AND lower(trim(teacher_name))=lower(trim(?)) AND is_booked=0",
            (username, display_name, topic_title, int(score_total), weaknesses, questions.strip(), int(slot_id), teacher_name.strip()),
        )
        conn.commit()
        ok = cur.rowcount > 0
        conn.close()
    if ok:
        create_notification("teacher", teacher_name, "BOOKING", f"{display_name} booked Slot #{slot_id}.")
    return (True, "Booking confirmed!") if ok else (False, "Slot unavailable.")


def get_teacher_meetings(teacher_name: str):
    """يرجع كل مواعيد المعلم."""
    cleanup_office_slots()
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, slot_date, start_time, end_time, meeting_mode, is_booked, booked_by_username, booked_by_name, topic_title, score_total, weaknesses_text, prepared_questions, meeting_done, done_at FROM office_hours WHERE lower(trim(teacher_name))=lower(trim(?)) ORDER BY slot_date ASC, start_time ASC",
        (teacher_name.strip(),),
    ).fetchall()
    conn.close()
    return rows


def flag_meeting_done(slot_id: int, teacher_name: str) -> tuple[bool, str]:
    """يعلّم الموعد كمكتمل."""
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "UPDATE office_hours SET meeting_done=1, done_at=? WHERE id=? AND lower(trim(teacher_name))=lower(trim(?)) AND is_booked=1",
            (datetime.now().strftime("%Y-%m-%d %H:%M"), int(slot_id), teacher_name.strip()),
        )
        conn.commit()
        conn.close()
    return True, f"Marked Slot #{slot_id} completed."


def _safe_sheet_name(prefix: str, username: str) -> str:
    """ينظف اسم شيت الطالب ليتوافق مع حد 31 حرفاً في Excel."""
    cleaned = re.sub(r'[\\/*?:\[\]]', '_', (username or "student").strip())
    return f"{prefix}{cleaned}"[:31]


def _style_header(ws):
    """ينسق صف العناوين في شيتات Excel."""
    fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    font = Font(bold=True, color="FFFFFF")
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center")


def get_teacher_roster_rows(teacher_name: str, section_filter: str = "All") -> list[dict]:
    """يجهز صفوف المتابعة مع Mode وQuiz وWorksheet."""
    conn = get_conn()
    students = get_assigned_students_only(teacher_name, section_filter)
    topics = list_topics_for_teacher(teacher_name)
    topic_modes = {t[0]: t[3] for t in topics}
    out = []
    for u, d, t_ass, g, s in students:
        pairs = conn.execute(
            "SELECT DISTINCT topic_id, topic_title FROM logs WHERE lower(trim(username))=lower(trim(?)) ORDER BY topic_id DESC",
            (u,),
        ).fetchall() or ([(topics[0][0], topics[0][4])] if topics else [(0, "No Topic Yet")])
        for tid, tt in pairs:
            lrows = conn.execute(
                "SELECT attempt_number, score_total, weaknesses_text FROM logs WHERE lower(trim(username))=lower(trim(?)) AND topic_id=? ORDER BY attempt_number ASC",
                (u, int(tid)),
            ).fetchall()
            by_att, scores, wk = {}, [], []
            for a_no, sc, wt in lrows:
                scores.append(int(sc or 0))
                by_att[int(a_no or 1)] = int(sc or 0)
                for p in (wt or "").split(","):
                    if p.strip() and p.strip() not in wk:
                        wk.append(p.strip())
            w_info = compute_attempt_weighting(scores)
            mcq = conn.execute(
                "SELECT correct_count, total_questions, quiz_mode FROM mcq_quizzes WHERE lower(trim(username))=lower(trim(?)) AND topic_id=? AND correct_count>=0",
                (u, int(tid)),
            ).fetchone()
            ind = conn.execute(
                "SELECT indoor_score FROM indoor_worksheets WHERE lower(trim(username))=lower(trim(?)) AND topic_id=?",
                (u, int(tid)),
            ).fetchone()
            marks = [x for x in [w_info["weighted_score"] if scores else None, int(mcq[0]) if mcq else None, int(ind[0]) if ind else None] if x is not None]
            quiz_disp = f"{mcq[0]}/{mcq[1]} ({mcq[2]})" if mcq else "Pending"
            out.append({
                "Student Name": d,
                "Username": u,
                "Grade": g,
                "Section": s,
                "Topic": tt,
                "Mode": topic_modes.get(tid, "Formative"),
                "Teacher": t_ass,
                "Attempt 1 (/15)": by_att.get(1, ""),
                "Attempt 2 (/15)": by_att.get(2, ""),
                "Attempt 3 (/15)": by_att.get(3, ""),
                "Weighted Writing (/15)": w_info["weighted_score"] if scores else "",
                "Quiz Score (/15)": quiz_disp,
                "Quiz Raw": int(mcq[0]) if mcq else "",
                "Class Worksheet (/15)": f"{ind[0]}/15" if ind else "Pending",
                "Worksheet Raw": int(ind[0]) if ind else "",
                "Average (/15)": round(sum(marks) / len(marks), 1) if marks else "",
                "Weaknesses": ", ".join(wk) or "None",
            })
    conn.close()
    return out


def export_excel_report(teacher_name: str, section_filter: str = "All", filename: str = "esl_kings_report.xlsx") -> str:
    """يصدّر ملف الإكسل ذو الـ 5 شيتات."""
    out_path = os.path.join(REPORTS_FOLDER, filename)
    wb = openpyxl.Workbook()
    roster_rows = get_teacher_roster_rows(teacher_name, section_filter)

    ws_sum = wb.active
    ws_sum.title = "Class_Summary"
    ws_sum.append([
        "Student Name", "Username", "Grade", "Section", "Topic", "Mode",
        "Attempt 1 (/15)", "Attempt 2 (/15)", "Attempt 3 (/15)",
        "Score Jump", "Weighted Writing (/15)", "Quiz Score (/15)",
        "Class Worksheet (/15)", "Average (/15)", "Check Status",
    ])
    _style_header(ws_sum)
    for r_idx, row in enumerate(roster_rows, start=2):
        ws_sum.append([
            row["Student Name"], row["Username"], row["Grade"], row["Section"],
            row["Topic"], row["Mode"],
            row["Attempt 1 (/15)"], row["Attempt 2 (/15)"], row["Attempt 3 (/15)"],
            f'=IF(G{r_idx}="","",MAX(G{r_idx}:I{r_idx})-G{r_idx})',
            row["Weighted Writing (/15)"], row["Quiz Raw"], row["Worksheet Raw"],
            f'=IF(COUNT(K{r_idx}:M{r_idx})=0,"",ROUND(AVERAGE(K{r_idx}:M{r_idx}),1))',
            f'=IF(OR(L{r_idx}="",M{r_idx}=""),"Waiting for Quiz/Worksheet",IF(ABS(K{r_idx}-M{r_idx})>=4,"Check Difference","Scores Match"))',
        ])

    ws_ros = wb.create_sheet("Teacher_Students_Roster")
    ws_ros.append([
        "Student Name", "Username", "Grade", "Section", "Topic", "Teacher",
        "Attempt 1 (/15)", "Attempt 2 (/15)", "Attempt 3 (/15)",
        "Weighted Writing (/15)", "Quiz Score (/15)", "Class Worksheet (/15)",
        "Average (/15)", "Weaknesses",
    ])
    _style_header(ws_ros)
    for row in roster_rows:
        ws_ros.append([
            row["Student Name"], row["Username"], row["Grade"], row["Section"],
            row["Topic"], row["Teacher"],
            row["Attempt 1 (/15)"], row["Attempt 2 (/15)"], row["Attempt 3 (/15)"],
            row["Weighted Writing (/15)"], row["Quiz Score (/15)"],
            row["Class Worksheet (/15)"], row["Average (/15)"], row["Weaknesses"],
        ])

    ws_oh = wb.create_sheet("Office_Hours_Bookings")
    ws_oh.append([
        "Slot ID", "Date", "Start Time", "End Time", "Format", "Status",
        "Student Name", "Username", "Topic", "Score (/15)",
        "Student Question", "Completed", "Completed At",
    ])
    _style_header(ws_oh)
    for sl_id, d_s, st_t, en_t, md, bk, bu, bn, tt, sc, wk, q, done, done_at in get_teacher_meetings(teacher_name):
        ws_oh.append([
            sl_id, d_s, st_t, en_t, md,
            "Booked" if bk else "Open",
            bn if bk else "-", bu if bk else "-", tt if bk else "-",
            sc if bk else None, q if bk else "-",
            "Yes" if done else "-", done_at if done_at else "-",
        ])

    conn = get_conn()
    all_students = get_assigned_students_only(teacher_name, section_filter)
    for u, d, _, _, _ in all_students:
        ws_stu = wb.create_sheet(_safe_sheet_name("Stu_", u))
        ws_stu.append([
            "Record Type", "Topic", "Attempt / Quiz Mode",
            "Content (/6)", "Language (/9)", "Score (/15)",
            "Weighted (/15)", "Approved / Status", "Focus / Notes", "Date / Time",
        ])
        _style_header(ws_stu)

        lrows = conn.execute(
            "SELECT topic_title, attempt_number, content_score, language_score, score_total, approved, weaknesses_text, summary_note, created_at FROM logs WHERE lower(trim(username))=lower(trim(?)) ORDER BY id ASC",
            (u,),
        ).fetchall()
        scores_seen = []
        for tt, att_no, c_sc, l_sc, tot, app_f, wk_t, sum_n, cr_at in lrows:
            scores_seen.append(int(tot or 0))
            w_val = compute_attempt_weighting(scores_seen)["weighted_score"]
            ws_stu.append([
                "Writing Attempt", tt, f"Attempt #{att_no}/3",
                c_sc, l_sc, tot, w_val,
                "Approved" if int(app_f or 0) == 1 else "Pending",
                f"{wk_t} | {sum_n}", cr_at,
            ])

        qrows = conn.execute(
            "SELECT t.title, q.quiz_mode, q.correct_count, q.total_questions, q.completed_at FROM mcq_quizzes q JOIN topics t ON q.topic_id=t.id WHERE lower(trim(q.username))=lower(trim(?)) AND q.correct_count>=0 ORDER BY q.id ASC",
            (u,),
        ).fetchall()
        for tt, qm, cc, tq, ca in qrows:
            ws_stu.append([
                "15-Q MCQ", tt, qm, "-", "-", f"{cc}/{tq}", "-",
                "Submitted", "4-minute MCQ assessment", ca,
            ])
    conn.close()

    ws_guide = wb.create_sheet("Guide_Sheets_and_Columns")
    ws_guide.append(["Sheet Name", "Column / Item", "Simple Meaning", "Action to Take"])
    _style_header(ws_guide)
    guide_rows = [
        ("Class_Summary", "Mode", "Formative (Socratic hints active) or Summative (no hints during attempt).", "Verify Formative is used for coaching drafts and Summative for formal checks."),
        ("Class_Summary", "Score Jump", "Difference between highest score and Attempt 1 score.", "Review jumps >= 5 where 80/10/10 weighting applies to verify consistent progress."),
        ("Class_Summary", "Weighted Writing (/15)", "Weighted writing mark out of 15 across attempts (50/25/25 or 80/10/10).", "Use as the primary weighted writing mark for reporting and guidance."),
        ("Class_Summary", "Quiz Score (/15)", "Score on the 4-minute 15-question multiple-choice quiz.", "Inspect missed items in the MCQ Mark Scheme export if score < 11/15."),
        ("Class_Summary", "Class Worksheet (/15)", "Teacher-entered score out of 15 for the in-class worksheet.", "Enter worksheet marks promptly to complete multi-source averages."),
        ("Class_Summary", "Average (/15)", "Mean score out of 15 across available assessment components.", "Flag students below 9/15 for targeted feedback or office-hour support."),
        ("Class_Summary", "Check Status", "Flags score differences >= 4 between weighted writing and class worksheet.", "When 'Check Difference' appears, compare drafting conditions vs. in-class performance."),
        ("Teacher_Students_Roster", "Section", "Grade 9 or Grade 10 section (G9-A, G9-B, IG1, IG2, A-IG, B-IG).", "Group students by section for pacing and targeted tasks."),
        ("Teacher_Students_Roster", "Weaknesses", "Detected IGCSE ESL focus areas from diagnostic and summary notes.", "Plan mini-lessons around recurring focus areas across the class."),
        ("Office_Hours_Bookings", "Status & Student Question", "Shows whether slot is Open or Booked and the student's prepared question.", "Read the student's question before the slot and guide with Socratic prompts."),
        ("Office_Hours_Bookings", "Completed", "Shows whether the teacher marked the coaching session completed.", "Mark completed once the session finishes so follow-up tracking stays accurate."),
        ("Stu_<username>", "Record Type & Score (/15)", "Individual student history of Writing Attempts and 15-Q MCQs (auto-added for every new student).", "Use each student's sheet during 1-on-1 conferences or progress reviews."),
    ]
    for gr in guide_rows:
        ws_guide.append(list(gr))

    wb.save(out_path)
    return out_path
