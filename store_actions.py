import json
import os
import re
from datetime import datetime, timedelta, timezone
import openpyxl
from docx import Document
from db_and_errors import ALL_SECTIONS, GRADE_9_SECTIONS, GRADE_10_SECTIONS, DB_LOCK, DEFAULT_PASSWORD, REPORTS_FOLDER, get_conn, hash_pw


def _safe_sheet(name: str, fallback: str = "Sheet") -> str:
    cleaned = re.sub(r"[\[\]:*?/\\]", "_", (name or fallback).strip())
    return (cleaned or fallback)[:31]


def build_focus_topic_title(skill_focus: str, detail: str = "") -> str:
    detail = (detail or "").strip()
    return f"{skill_focus}: {detail}" if detail else skill_focus


def grade_for_section(section_code: str) -> str:
    if section_code in GRADE_9_SECTIONS:
        return "Grade 9"
    if section_code in GRADE_10_SECTIONS:
        return "Grade 10"
    return "All"


def compute_attempt_weighting(scores: list[float]) -> dict:
    vals = [float(x) for x in (scores or []) if x is not None]
    if not vals:
        return {"weighted_score": 0.0, "best": 0.0}
    if len(vals) == 1:
        w = vals[0]
    elif len(vals) == 2:
        jump = vals[1] - vals[0]
        w = vals[0] * 0.80 + vals[1] * 0.20 if jump >= 5 else vals[0] * 0.65 + vals[1] * 0.35
    else:
        a1, a2, a3 = vals[0], vals[1], vals[2]
        jump = max(a2 - a1, a3 - a1)
        w = a1 * 0.80 + a2 * 0.10 + a3 * 0.10 if jump >= 5 else a1 * 0.50 + a2 * 0.25 + a3 * 0.25
    return {"weighted_score": round(w, 2), "best": max(vals)}


def get_teacher_sections(teacher_name: str) -> list[str]:
    with DB_LOCK:
        conn = get_conn()
        rows = conn.execute(
            "SELECT section_code FROM teacher_sections WHERE teacher_name=? ORDER BY section_code",
            (teacher_name,),
        ).fetchall()
        conn.close()
    return [r[0] for r in rows] or ["A-IG"]


def set_teacher_sections(teacher_name: str, sections: list[str]):
    valid = [s for s in (sections or []) if s in ALL_SECTIONS]
    if not valid:
        return False, "Select at least one valid section."
    with DB_LOCK:
        conn = get_conn()
        conn.execute("DELETE FROM teacher_sections WHERE teacher_name=?", (teacher_name,))
        for s in valid:
            conn.execute(
                "INSERT OR IGNORE INTO teacher_sections (teacher_name, section_code) VALUES (?, ?)",
                (teacher_name, s),
            )
        conn.commit()
        conn.close()
    return True, "Sections updated."


def sign_in_teacher(teacher_name: str, password: str):
    tn = (teacher_name or "").strip()
    with DB_LOCK:
        conn = get_conn()
        row = conn.execute(
            "SELECT id FROM teachers WHERE teacher_name=? AND password_hash=?",
            (tn, hash_pw(password)),
        ).fetchone()
        conn.close()
    return (True, None) if row else (False, "Invalid teacher credentials.")


def register_teacher(teacher_name: str, password: str, confirm: str):
    tn = (teacher_name or "").strip()
    if not tn or len(password) < 3:
        return False, "Enter a valid teacher name and password."
    if password != confirm:
        return False, "Passwords do not match."
    with DB_LOCK:
        conn = get_conn()
        if conn.execute("SELECT 1 FROM teachers WHERE teacher_name=?", (tn,)).fetchone():
            conn.close()
            return False, "Teacher already exists."
        conn.execute(
            "INSERT INTO teachers (teacher_name, password_hash) VALUES (?, ?)",
            (tn, hash_pw(password)),
        )
        conn.execute(
            "INSERT OR IGNORE INTO teacher_sections (teacher_name, section_code) VALUES (?, ?)",
            (tn, "A-IG"),
        )
        conn.commit()
        conn.close()
    return True, None


def change_teacher_password(teacher_name: str, old_pw: str, new_pw: str, confirm_pw: str):
    if new_pw != confirm_pw or len(new_pw) < 3:
        return False, "Invalid new password."
    with DB_LOCK:
        conn = get_conn()
        if not conn.execute(
            "SELECT 1 FROM teachers WHERE teacher_name=? AND password_hash=?",
            (teacher_name, hash_pw(old_pw)),
        ).fetchone():
            conn.close()
            return False, "Current password is incorrect."
        conn.execute(
            "UPDATE teachers SET password_hash=? WHERE teacher_name=?",
            (hash_pw(new_pw), teacher_name),
        )
        conn.commit()
        conn.close()
    return True, "Password updated."


def sign_in_student(username: str, password: str):
    u = (username or "").strip()
    with DB_LOCK:
        conn = get_conn()
        row = conn.execute(
            "SELECT username, display_name, assigned_teacher, grade_level, section FROM students WHERE username=? AND password_hash=?",
            (u, hash_pw(password)),
        ).fetchone()
        conn.close()
    if not row:
        return None, "Invalid student credentials."
    return {
        "username": row[0],
        "display_name": row[1],
        "assigned_teacher": row[2],
        "grade_level": row[3],
        "section": row[4],
    }, None


def change_student_password(username: str, old_pw: str, new_pw: str, confirm_pw: str):
    if new_pw != confirm_pw or len(new_pw) < 3:
        return False, "Invalid new password."
    with DB_LOCK:
        conn = get_conn()
        if not conn.execute(
            "SELECT 1 FROM students WHERE username=? AND password_hash=?",
            (username, hash_pw(old_pw)),
        ).fetchone():
            conn.close()
            return False, "Current password is incorrect."
        conn.execute(
            "UPDATE students SET password_hash=? WHERE username=?",
            (hash_pw(new_pw), username),
        )
        conn.commit()
        conn.close()
    return True, "Password updated."


def get_assigned_students_only(teacher_name: str, section_filter: str = "All", grade_filter: str = "All"):
    with DB_LOCK:
        conn = get_conn()
        sql = "SELECT username, display_name, grade_level, section FROM students WHERE assigned_teacher=?"
        params = [teacher_name]
        if grade_filter and grade_filter != "All":
            sql += " AND grade_level=?"
            params.append(grade_filter)
        if section_filter and section_filter != "All":
            sql += " AND section=?"
            params.append(section_filter)
        sql += " ORDER BY grade_level, section, username"
        rows = conn.execute(sql, params).fetchall()
        conn.close()
    return rows


def provision_student_by_teacher(
    teacher_name: str,
    username: str,
    display_name: str,
    password: str,
    section: str = "A-IG",
    grade_level: str = "Grade 10",
):
    u = (username or "").strip()
    if not u or not (display_name or "").strip():
        return False, "Username and display name are required."
    pw = (password or DEFAULT_PASSWORD).strip()
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            """
            INSERT INTO students (username, display_name, password_hash, assigned_teacher, grade_level, section)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(username) DO UPDATE SET
                display_name=excluded.display_name,
                assigned_teacher=excluded.assigned_teacher,
                grade_level=excluded.grade_level,
                section=excluded.section
            """,
            (u, display_name.strip(), hash_pw(pw), teacher_name, grade_level, section),
        )
        conn.commit()
        conn.close()
    return True, f"Student @{u} saved."


def update_student_section_by_teacher(teacher_name: str, username: str, new_section: str, new_grade: str = "Grade 10"):
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "UPDATE students SET section=?, grade_level=? WHERE username=? AND assigned_teacher=?",
            (new_section, new_grade, username, teacher_name),
        )
        conn.commit()
        conn.close()
    return True, "Section updated."


def get_teacher_roster_rows(teacher_name: str, section_filter: str = "All", grade_filter: str = "All"):
    students = get_assigned_students_only(teacher_name, section_filter=section_filter, grade_filter=grade_filter)
    out = []
    with DB_LOCK:
        conn = get_conn()
        for u, dn, gr, sec in students:
            log_r = conn.execute("SELECT MAX(score_total), COUNT(*) FROM logs WHERE username=?", (u,)).fetchone()
            ws_r = conn.execute(
                "SELECT indoor_score FROM indoor_worksheets WHERE username=? ORDER BY id DESC LIMIT 1",
                (u,),
            ).fetchone()
            out.append({
                "Username": u,
                "Student": dn,
                "Grade": gr,
                "Section": sec,
                "Attempts": log_r[1] if log_r else 0,
                "Best Writing (/15)": log_r[0] if (log_r and log_r[0] is not None) else 0,
                "Worksheet (/15)": ws_r[0] if ws_r else 0,
            })
        conn.close()
    return out


def get_notifications(role: str, key_id: str, limit: int = 20):
    with DB_LOCK:
        conn = get_conn()
        rows = conn.execute(
            "SELECT id, event_type, message, is_read, created_at FROM notifications WHERE recipient_role=? AND recipient_key=? ORDER BY id DESC LIMIT ?",
            (role, key_id, int(limit)),
        ).fetchall()
        conn.close()
    return [(r[0], r[1], r[2], r[3], r[4]) for r in rows]


def mark_notification_read(nid: int):
    with DB_LOCK:
        conn = get_conn()
        conn.execute("UPDATE notifications SET is_read=1 WHERE id=?", (int(nid),))
        conn.commit()
        conn.close()


def mark_all_notifications_read(role: str, key_id: str):
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "UPDATE notifications SET is_read=1 WHERE recipient_role=? AND recipient_key=?",
            (role, key_id),
        )
        conn.commit()
        conn.close()


def create_weekly_topic(
    teacher_name: str,
    paper: str,
    skill_focus: str,
    assessment_mode: str,
    detail: str,
    prompt_text: str,
    weeks: int = 1,
    target_grade: str = "All",
    target_section: str = "All",
):
    base_title = build_focus_topic_title(skill_focus, detail)
    scope_tag = ""
    if target_grade != "All" and target_section != "All":
        scope_tag = f" ({target_grade} / {target_section})"
    elif target_grade != "All":
        scope_tag = f" ({target_grade})"
    elif target_section != "All":
        scope_tag = f" ({target_section})"
    title = f"{base_title}{scope_tag}" if scope_tag and scope_tag not in base_title else base_title
    today = datetime.now().strftime("%Y-%m-%d")
    due = (datetime.now() + timedelta(days=int(weeks) * 7)).strftime("%Y-%m-%d")
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "INSERT INTO topics (teacher_name, paper, skill_focus, assessment_mode, target_grade, target_section, title, prompt_text, duration_days, start_date, due_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (teacher_name, paper, skill_focus, assessment_mode, target_grade, target_section, title, prompt_text.strip(), int(weeks) * 7, today, due),
        )
        conn.commit()
        conn.close()


def list_topics_for_teacher(teacher_name: str, grade_filter: str = "All", section_filter: str = "All"):
    with DB_LOCK:
        conn = get_conn()
        rows = conn.execute(
            "SELECT id, teacher_name, paper, assessment_mode, title, prompt_text, skill_focus, target_grade, target_section FROM topics WHERE teacher_name=? ORDER BY id DESC",
            (teacher_name,),
        ).fetchall()
        conn.close()
    if grade_filter == "All" and section_filter == "All":
        return rows
    filtered = []
    for r in rows:
        tg = r[7] or "All"
        ts = r[8] or "All"
        g_ok = (grade_filter == "All") or (tg == "All") or (tg == grade_filter)
        s_ok = (section_filter == "All") or (ts == "All") or (ts == section_filter)
        if g_ok and s_ok:
            filtered.append(r)
    return filtered or rows


def get_attempt_stats(username: str, topic_id: int) -> dict:
    with DB_LOCK:
        conn = get_conn()
        rows = conn.execute(
            "SELECT score_total, weaknesses_text, socratic_questions FROM logs WHERE username=? AND topic_id=? ORDER BY id ASC",
            (username, int(topic_id)),
        ).fetchall()
        conn.close()
    scores = [int(r[0] or 0) for r in rows]
    used = len(scores)
    w = compute_attempt_weighting(scores)
    best = w["best"]
    quiz_unlocked = (used >= 1 and best >= 13) or (used >= 2)
    case_label = "High Achiever" if best >= 13 else ("2nd Attempt" if used == 2 else "3rd Attempt")
    return {
        "used": used,
        "best": best,
        "can_submit": used < 3,
        "weighting": w,
        "quiz_unlocked": quiz_unlocked,
        "case_label": case_label,
        "content_q_count": 6,
        "language_q_count": 9,
        "all_weaknesses": " | ".join(r[1] for r in rows if r[1]),
        "all_socratic": " | ".join(r[2] for r in rows if r[2]),
    }


def save_attempt_log(
    username: str,
    display_name: str,
    teacher: str,
    topic_id: int,
    topic_title: str,
    attempt_number: int,
    paper: str,
    skill: str,
    draft: str,
    diagnostic_note: str,
    socratic_questions: str,
    summary_note: str,
    omitted_bullets: int = 0,
):
    wc = len((draft or "").split())
    content_cap = 2 if (wc < 85 or ("Ex 5" in skill and omitted_bullets >= 1)) else 6
    content_score = min(content_cap, 4 if wc >= 40 else 2)
    language_score = 5 if wc >= 40 else 3
    score_total = content_score + language_score
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            """
            INSERT INTO logs (username, display_name, teacher, topic_id, topic_title, attempt_number, paper, skill, draft, diagnostic_note, socratic_questions, summary_note, content_score, language_score, score_total, weaknesses_text, approved)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Grammar & Sentence Structure, Register & Tone', 0)
            """,
            (
                username, display_name, teacher, int(topic_id), topic_title, int(attempt_number),
                paper, skill, draft, diagnostic_note, socratic_questions, summary_note,
                content_score, language_score, score_total,
            ),
        )
        conn.execute(
            "INSERT INTO notifications (recipient_role, recipient_key, event_type, message) VALUES ('teacher', ?, 'SUBMISSION', ?)",
            (teacher, f"{display_name} (@{username}) submitted Attempt #{attempt_number} for {topic_title}."),
        )
        conn.commit()
        conn.close()


def get_student_logs(username: str):
    with DB_LOCK:
        conn = get_conn()
        rows = conn.execute(
            "SELECT id, teacher, username, topic_title, attempt_number, paper, skill, draft, diagnostic_note, socratic_questions, summary_note, score_total, weaknesses_text, approved, created_at FROM logs WHERE username=? ORDER BY id DESC",
            (username,),
        ).fetchall()
        conn.close()
    return rows


def get_teacher_logs(teacher_name: str, student_filter: str = "All", allowed_usernames: set[str] | None = None):
    with DB_LOCK:
        conn = get_conn()
        if student_filter and student_filter != "All":
            rows = conn.execute(
                "SELECT id, username, display_name, teacher, topic_id, topic_title, attempt_number, paper, skill, draft, diagnostic_note, socratic_questions, summary_note, score_total, weaknesses_text, approved, created_at FROM logs WHERE teacher=? AND username=? ORDER BY id DESC",
                (teacher_name, student_filter),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, username, display_name, teacher, topic_id, topic_title, attempt_number, paper, skill, draft, diagnostic_note, socratic_questions, summary_note, score_total, weaknesses_text, approved, created_at FROM logs WHERE teacher=? ORDER BY id DESC",
                (teacher_name,),
            ).fetchall()
        conn.close()
    if allowed_usernames is not None:
        rows = [r for r in rows if r[1] in allowed_usernames]
    return rows


def approve_log(log_id: int, teacher_name: str = ""):
    with DB_LOCK:
        conn = get_conn()
        row = conn.execute("SELECT username, topic_title FROM logs WHERE id=?", (int(log_id),)).fetchone()
        conn.execute("UPDATE logs SET approved=1 WHERE id=?", (int(log_id),))
        if row:
            conn.execute(
                "INSERT INTO notifications (recipient_role, recipient_key, event_type, message) VALUES ('student', ?, 'APPROVED', ?)",
                (row[0], f"Log #{log_id} ({row[1]}) approved by {teacher_name or 'Teacher'}."),
            )
        conn.commit()
        conn.close()


def save_indoor_worksheet_grade(username: str, topic_id: int, teacher_name: str, indoor_score: int, note: str = ""):
    sc = max(0, min(15, int(indoor_score)))
    now = datetime.now(timezone.utc).isoformat()
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            """
            INSERT INTO indoor_worksheets (username, topic_id, teacher_name, indoor_score, teacher_note, graded_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(username, topic_id) DO UPDATE SET
                teacher_name=excluded.teacher_name,
                indoor_score=excluded.indoor_score,
                teacher_note=excluded.teacher_note,
                graded_at=excluded.graded_at
            """,
            (username, int(topic_id), teacher_name, sc, note, now),
        )
        conn.commit()
        conn.close()


def get_indoor_worksheet_grade(username: str, topic_id: int):
    with DB_LOCK:
        conn = get_conn()
        row = conn.execute(
            "SELECT indoor_score, teacher_note, graded_at FROM indoor_worksheets WHERE username=? AND topic_id=? ORDER BY id DESC LIMIT 1",
            (username, int(topic_id)),
        ).fetchone()
        conn.close()
    return row


def save_auto_mcq_quiz(username: str, topic_id: int, questions: list, quiz_mode: str = "Standard"):
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "INSERT OR IGNORE INTO mcq_quizzes (username, topic_id, quiz_mode, questions_json, total_questions) VALUES (?, ?, ?, ?, ?)",
            (username, int(topic_id), quiz_mode, json.dumps(questions), len(questions)),
        )
        conn.commit()
        conn.close()


def get_mcq_quiz(username: str, topic_id: int):
    with DB_LOCK:
        conn = get_conn()
        row = conn.execute(
            "SELECT questions_json, total_questions, correct_count, started_at, completed_at FROM mcq_quizzes WHERE username=? AND topic_id=?",
            (username, int(topic_id)),
        ).fetchone()
        conn.close()
    if not row:
        return None
    return {
        "questions": json.loads(row[0] or "[]"),
        "total": row[1],
        "correct": row[2],
        "started_at": row[3],
        "completed_at": row[4],
    }


def start_mcq_timer_if_needed(username: str, topic_id: int) -> int:
    now_ts = int(datetime.now(timezone.utc).timestamp())
    with DB_LOCK:
        conn = get_conn()
        row = conn.execute(
            "SELECT started_at FROM mcq_quizzes WHERE username=? AND topic_id=?",
            (username, int(topic_id)),
        ).fetchone()
        start_ts = int(row[0]) if (row and str(row[0]).isdigit()) else now_ts
        if not row or not str(row[0]).isdigit():
            conn.execute(
                "UPDATE mcq_quizzes SET started_at=? WHERE username=? AND topic_id=?",
                (str(start_ts), username, int(topic_id)),
            )
            conn.commit()
        conn.close()
    return max(0, 240 - (now_ts - start_ts))


def submit_mcq_answers(username: str, topic_id: int, picked: dict, timed_out: bool = False):
    quiz = get_mcq_quiz(username, topic_id) or {"questions": []}
    qs = quiz["questions"]
    correct = sum(1 for i, q in enumerate(qs) if picked.get(i) == q.get("answer"))
    done_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M") + (" (Timed Out)" if timed_out else "")
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "UPDATE mcq_quizzes SET answers_json=?, correct_count=?, completed_at=? WHERE username=? AND topic_id=?",
            (json.dumps(picked), correct, done_at, username, int(topic_id)),
        )
        conn.commit()
        conn.close()


def get_submitted_mcq_submissions(teacher_name: str, student_filter: str = "All", case_filter: str = "All"):
    with DB_LOCK:
        conn = get_conn()
        rows = conn.execute(
            "SELECT username, topic_id, quiz_mode, correct_count, total_questions, completed_at FROM mcq_quizzes WHERE correct_count >= 0"
        ).fetchall()
        conn.close()
    return rows


def add_office_slot(teacher_name: str, slot_date: str, start_time: str, end_time: str, meeting_mode: str):
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "INSERT INTO office_hours (teacher_name, slot_date, start_time, end_time, meeting_mode, is_booked, meeting_done) VALUES (?, ?, ?, ?, ?, 0, 0)",
            (teacher_name, slot_date, start_time, end_time, meeting_mode),
        )
        conn.commit()
        conn.close()
    return True, "Slot added."


def get_open_slots(teacher_name: str):
    with DB_LOCK:
        conn = get_conn()
        rows = conn.execute(
            "SELECT id, slot_date, start_time, end_time, meeting_mode FROM office_hours WHERE teacher_name=? AND is_booked=0 ORDER BY slot_date, start_time",
            (teacher_name,),
        ).fetchall()
        conn.close()
    return rows


def book_slot(slot_id: int, teacher_name: str, username: str, display_name: str, topic_title: str, score_total: int, weaknesses: str, question: str):
    if len((question or "").strip()) < 6:
        return False, "Enter a question with at least 6 characters."
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "UPDATE office_hours SET is_booked=1, booked_by_username=?, booked_by_name=?, topic_title=?, score_total=?, weaknesses_text=?, prepared_questions=? WHERE id=? AND teacher_name=? AND is_booked=0",
            (username, display_name, topic_title, score_total, weaknesses, question.strip(), int(slot_id), teacher_name),
        )
        conn.commit()
        conn.close()
    return True, "Slot booked."


def get_teacher_meetings(teacher_name: str):
    with DB_LOCK:
        conn = get_conn()
        rows = conn.execute(
            "SELECT id, slot_date, start_time, end_time, meeting_mode, is_booked, booked_by_username, booked_by_name, topic_title, score_total, weaknesses_text, prepared_questions, meeting_done, done_at FROM office_hours WHERE teacher_name=? ORDER BY slot_date, start_time",
            (teacher_name,),
        ).fetchall()
        conn.close()
    return rows


def flag_meeting_done(slot_id: int, teacher_name: str):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with DB_LOCK:
        conn = get_conn()
        conn.execute(
            "UPDATE office_hours SET meeting_done=1, done_at=? WHERE id=? AND teacher_name=?",
            (now, int(slot_id), teacher_name),
        )
        conn.commit()
        conn.close()


def export_excel_report(
    teacher_name: str,
    section_filter: str = "All",
    grade_filter: str = "All",
    filename: str | None = None,
) -> str:
    os.makedirs(REPORTS_FOLDER, exist_ok=True)
    if not filename:
        g_slug = grade_filter.replace(" ", "_") if grade_filter != "All" else "AllGrades"
        s_slug = section_filter if section_filter != "All" else "AllSections"
        filename = f"esl_asal_report_{g_slug}_{s_slug}.xlsx"
    out_path = os.path.join(REPORTS_FOLDER, filename)
    with DB_LOCK:
        conn = get_conn()
        students = get_assigned_students_only(teacher_name, section_filter=section_filter, grade_filter=grade_filter)
        topics = conn.execute(
            "SELECT id, title, assessment_mode FROM topics WHERE teacher_name=? ORDER BY id DESC",
            (teacher_name,),
        ).fetchall()
        default_topic_title = topics[0][1] if topics else "Ex 6 Formal/Semi-Formal Article"
        default_mode = topics[0][2] if topics else "Formative"

        wb = openpyxl.Workbook()
        ws_sum = wb.active
        ws_sum.title = _safe_sheet("Class_Summary")
        ws_sum.append([
            "Cohort Grade", "Cohort Section", "Student Name", "Username", "Grade", "Section",
            "Topic", "Mode", "Attempt 1 (/15)", "Attempt 2 (/15)", "Attempt 3 (/15)", "Score Jump",
            "Weighted Writing (/15)", "Quiz Score (/15)", "Class Worksheet (/15)",
            "Average (/15)", "Check Status",
        ])

        ws_rost = wb.create_sheet(title=_safe_sheet("Teacher_Students_Roster"))
        ws_rost.append([
            "Student Name", "Username", "Grade", "Section", "Topic", "Teacher",
            "Attempt 1 (/15)", "Attempt 2 (/15)", "Attempt 3 (/15)",
            "Weighted Writing (/15)", "Quiz Score (/15)", "Class Worksheet (/15)",
            "Average (/15)", "Weaknesses",
        ])

        ws_oh = wb.create_sheet(title=_safe_sheet("Office_Hours_Bookings"))
        ws_oh.append([
            "Slot ID", "Date", "Start Time", "End Time", "Format", "Status",
            "Student Name", "Username", "Topic", "Score (/15)",
            "Student Question", "Completed", "Completed At",
        ])

        row_idx = 2
        for u, dn, gr, sec in students:
            attempts = conn.execute(
                "SELECT attempt_number, score_total, content_score, language_score, approved, weaknesses_text, summary_note, topic_title, created_at "
                "FROM logs WHERE username=? ORDER BY attempt_number ASC, id ASC",
                (u,),
            ).fetchall()
            att_scores = [None, None, None]
            weaknesses = []
            for a_no, sc_tot, _, _, _, wk_txt, _, _, _ in attempts:
                if 1 <= int(a_no or 0) <= 3:
                    att_scores[int(a_no) - 1] = sc_tot
                if wk_txt:
                    weaknesses.append(wk_txt)

            valid_atts = [x for x in att_scores if x is not None]
            weighted = compute_attempt_weighting(valid_atts)["weighted_score"] if valid_atts else ""

            mcq = conn.execute(
                "SELECT correct_count, total_questions FROM mcq_quizzes WHERE username=? AND correct_count >= 0 ORDER BY id DESC LIMIT 1",
                (u,),
            ).fetchone()
            quiz_val = mcq[0] if mcq else ""
            quiz_roster = f"{mcq[0]}/{mcq[1]}" if mcq else "Pending"

            ws_row = conn.execute(
                "SELECT indoor_score FROM indoor_worksheets WHERE username=? ORDER BY id DESC LIMIT 1",
                (u,),
            ).fetchone()
            ws_val = ws_row[0] if ws_row else ""
            ws_roster = f"{ws_row[0]}/15" if ws_row else "Pending"

            topic_lbl = attempts[-1][7] if attempts else default_topic_title
            ws_sum.append([
                grade_filter, section_filter, dn, u, gr, sec, topic_lbl, default_mode,
                att_scores[0], att_scores[1], att_scores[2],
                f'=IF(I{row_idx}="","",MAX(I{row_idx}:K{row_idx})-I{row_idx})',
                weighted, quiz_val, ws_val,
                f'=IF(COUNT(M{row_idx}:O{row_idx})=0,"",ROUND(AVERAGE(M{row_idx}:O{row_idx}),1))',
                f'=IF(OR(N{row_idx}="",O{row_idx}=""),"Waiting for Quiz/Worksheet",IF(ABS(M{row_idx}-O{row_idx})>=4,"Check Difference","Scores Match"))',
            ])

            avg_vals = [v for v in (weighted, quiz_val, ws_val) if isinstance(v, (int, float))]
            avg_roster = round(sum(avg_vals) / len(avg_vals), 1) if avg_vals else ""
            ws_rost.append([
                dn, u, gr, sec, topic_lbl, teacher_name,
                att_scores[0], att_scores[1], att_scores[2],
                weighted, quiz_roster, ws_roster, avg_roster,
                ", ".join(dict.fromkeys(weaknesses)),
            ])

            ws_stu = wb.create_sheet(title=_safe_sheet(f"Stu_{u}"))
            ws_stu.append([
                "Record Type", "Topic", "Attempt / Quiz Mode", "Content (/6)",
                "Language (/9)", "Score (/15)", "Weighted (/15)",
                "Approved / Status", "Focus / Notes", "Date / Time",
            ])
            for a_no, sc_tot, c_sc, l_sc, app_f, wk_txt, sum_txt, t_tit, dt_s in attempts:
                ws_stu.append([
                    "Writing Attempt", t_tit, f"Attempt #{a_no}/3", c_sc, l_sc,
                    sc_tot, weighted, "Approved" if app_f == 1 else "Pending",
                    f"{wk_txt} | {sum_txt}".strip(" |"), dt_s,
                ])
            if ws_row:
                ws_stu.append([
                    "Class Worksheet", topic_lbl, default_mode, "", "",
                    ws_row[0], ws_row[0], "Saved", "Teacher worksheet mark", "",
                ])
            row_idx += 1

        slots = conn.execute(
            "SELECT id, slot_date, start_time, end_time, meeting_mode, is_booked, booked_by_name, booked_by_username, topic_title, score_total, prepared_questions, meeting_done, done_at "
            "FROM office_hours WHERE teacher_name=? ORDER BY slot_date, start_time",
            (teacher_name,),
        ).fetchall()
        for sl in slots:
            ws_oh.append([
                sl[0], sl[1], sl[2], sl[3], sl[4],
                "Booked" if sl[5] else "Open",
                sl[6] or "-", sl[7] or "-", sl[8] or "-",
                sl[9] if sl[5] else "", sl[10] or "-",
                "Yes" if sl[11] else "-", sl[12] or "-",
            ])

        ws_guide = wb.create_sheet(title=_safe_sheet("Guide_Sheets_and_Columns"))
        ws_guide.append(["Sheet Name", "Column / Item", "Simple Meaning", "Action to Take"])
        for item in [
            ("Class_Summary", "Cohort Grade / Section", "Shows the grade/section filter used to generate this workbook (Grade 9 and Grade 10 are separated).", "Verify the exported file matches the cohort before sharing."),
            ("Class_Summary", "Score Jump", "Difference between highest score and Attempt 1 score.", "Review jumps >= 5 where 80/10/10 weighting applies."),
            ("Class_Summary", "Weighted Writing (/15)", "Weighted writing mark out of 15 across attempts (50/25/25 or 80/10/10).", "Use as the primary weighted writing mark."),
            ("Class_Summary", "Check Status", "Flags score differences >= 4 between weighted writing and class worksheet.", "Compare drafting conditions vs. in-class performance."),
            ("Teacher_Students_Roster", "Section", "Filtered Grade 9 or Grade 10 section assigned to the teacher.", "Group students by section for pacing."),
            ("Office_Hours_Bookings", "Status & Student Question", "Shows Open/Booked slots and the student's prepared question.", "Review the question before the slot."),
            ("Stu_<username>", "Record Type & Score (/15)", "Individual student history of Writing Attempts, Worksheets, and 15-Q MCQs.", "Use during 1-on-1 conferences."),
        ]:
            ws_guide.append(list(item))

        conn.close()
        wb.save(out_path)
    return out_path


def export_mcq_word_doc(teacher_name: str, student_filter: str = "All", case_filter: str = "All", filename: str = "esl_asal_mcq_review.docx") -> str:
    os.makedirs(REPORTS_FOLDER, exist_ok=True)
    out_path = os.path.join(REPORTS_FOLDER, filename)
    doc = Document()
    doc.add_heading("ES'L / اسأل — Paper 1 Review", level=1)
    for row in get_teacher_logs(teacher_name, student_filter):
        doc.add_paragraph(f"Log #{row[0]} | {row[2]} (@{row[1]}) | {row[13]}/15")
    doc.save(out_path)
    return out_path
