import os
import sqlite3
import hashlib
import threading
from datetime import datetime, timedelta

BASE_HUB = (
    "/content/drive/MyDrive/ESL_Asal_Permanent_Hub"
    if os.path.exists("/content/drive")
    else "./ESL_Asal_Permanent_Hub"
)
DB_FOLDER = os.path.join(BASE_HUB, "01_Database")
CONFIG_FOLDER = os.path.join(BASE_HUB, "02_Rubrics_and_Config")
REPORTS_FOLDER = os.path.join(BASE_HUB, "03_Reports")
EVIDENCE_FOLDER = os.path.join(BASE_HUB, "04_Evidence")

for _d in (BASE_HUB, DB_FOLDER, CONFIG_FOLDER, REPORTS_FOLDER, EVIDENCE_FOLDER):
    os.makedirs(_d, exist_ok=True)

DB_PATH = os.path.join(DB_FOLDER, "esl_asal.db")
DB_LOCK = threading.RLock()

DEFAULT_PASSWORD = "111"
GRADE_9_SECTIONS = ["G9-A", "G9-B", "IG1"]
GRADE_10_SECTIONS = ["A-IG", "B-IG", "IG2"]
ALL_SECTIONS = GRADE_9_SECTIONS + GRADE_10_SECTIONS

TEACHER_SECTIONS_MAP = {
    "Rania_ESL": ["G9-A", "A-IG"],
    "Tariq_ESL": ["B-IG", "IG1"],
    "Nadia_ESL": ["G9-B"],
    "Omar_ESL": ["IG2"],
    "Layla_ESL": ["A-IG"],
}
DEFAULT_TEACHERS = list(TEACHER_SECTIONS_MAP.keys())

DEFAULT_STUDENTS = [
    ("layla_0510", "Layla Mansour", "Rania_ESL", "Grade 10", "A-IG"),
    ("karim_0511", "Karim Zaid", "Rania_ESL", "Grade 9", "G9-A"),
    ("omar_0511", "Omar Haddad", "Tariq_ESL", "Grade 10", "B-IG"),
    ("salma_0510", "Salma Nasser", "Nadia_ESL", "Grade 9", "G9-B"),
    ("nour_0511", "Nour Saleh", "Omar_ESL", "Grade 10", "IG2"),
]


def friendly_error(err: Exception, action: str = "completing your request") -> str:
    low = str(err).lower()
    if "429" in low or "quota" in low or "rate" in low:
        return f"Rate limit reached while {action}. Please wait and try again."
    if "503" in low or "overloaded" in low or "unavailable" in low:
        return f"AI service is busy while {action}. Please try again."
    if "api_key" in low or "401" in low or "403" in low:
        return f"API key issue while {action}. Check GEMINI_API_KEY."
    return f"Issue while {action}: {str(err)[:180]}"


def hash_pw(password: str) -> str:
    return hashlib.sha256(f"esl_asal_salt:{password}".encode("utf-8")).hexdigest()


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=DELETE;")
    return conn


def _ensure_column(cur: sqlite3.Cursor, table: str, col: str, ddl: str):
    existing = {r[1] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()}
    if col not in existing:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def ensure_default_accounts(cur: sqlite3.Cursor):
    pw = hash_pw(DEFAULT_PASSWORD)
    for t in DEFAULT_TEACHERS:
        cur.execute(
            """
            INSERT INTO teachers (teacher_name, password_hash)
            VALUES (?, ?)
            ON CONFLICT(teacher_name) DO UPDATE SET password_hash = excluded.password_hash
            """,
            (t, pw),
        )
        cur.execute("DELETE FROM teacher_sections WHERE teacher_name=?", (t,))
        for s in TEACHER_SECTIONS_MAP.get(t, ["A-IG"]):
            cur.execute(
                "INSERT OR IGNORE INTO teacher_sections (teacher_name, section_code) VALUES (?, ?)",
                (t, s),
            )
    for u, d, t, g, s in DEFAULT_STUDENTS:
        cur.execute(
            """
            INSERT INTO students (username, display_name, password_hash, assigned_teacher, grade_level, section)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(username) DO UPDATE SET
                display_name = excluded.display_name,
                password_hash = excluded.password_hash,
                assigned_teacher = excluded.assigned_teacher,
                grade_level = excluded.grade_level,
                section = excluded.section
            """,
            (u, d, pw, t, g, s),
        )


def init_db():
    with DB_LOCK:
        conn = get_conn()
        cur = conn.cursor()

        cur.execute("CREATE TABLE IF NOT EXISTS teachers (id INTEGER PRIMARY KEY AUTOINCREMENT, teacher_name TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL)")
        cur.execute("CREATE TABLE IF NOT EXISTS teacher_sections (id INTEGER PRIMARY KEY AUTOINCREMENT, teacher_name TEXT NOT NULL, section_code TEXT NOT NULL, UNIQUE(teacher_name, section_code))")
        cur.execute("CREATE TABLE IF NOT EXISTS students (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL, password_hash TEXT NOT NULL, assigned_teacher TEXT NOT NULL, grade_level TEXT NOT NULL DEFAULT 'Grade 10', section TEXT NOT NULL DEFAULT 'A-IG')")
        cur.execute("CREATE TABLE IF NOT EXISTS topics (id INTEGER PRIMARY KEY AUTOINCREMENT, teacher_name TEXT NOT NULL, paper TEXT NOT NULL, skill_focus TEXT NOT NULL DEFAULT 'Ex 5 Informal Email', assessment_mode TEXT NOT NULL DEFAULT 'Formative', target_grade TEXT NOT NULL DEFAULT 'All', target_section TEXT NOT NULL DEFAULT 'All', title TEXT NOT NULL, prompt_text TEXT NOT NULL, duration_days INTEGER DEFAULT 7, start_date TEXT NOT NULL, due_date TEXT NOT NULL)")
        _ensure_column(cur, "topics", "target_grade", "TEXT NOT NULL DEFAULT 'All'")
        _ensure_column(cur, "topics", "target_section", "TEXT NOT NULL DEFAULT 'All'")

        cur.execute("CREATE TABLE IF NOT EXISTS logs (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, display_name TEXT NOT NULL, teacher TEXT NOT NULL, topic_id INTEGER NOT NULL, topic_title TEXT NOT NULL, attempt_number INTEGER NOT NULL, paper TEXT NOT NULL, skill TEXT NOT NULL, draft TEXT NOT NULL, diagnostic_note TEXT NOT NULL, socratic_questions TEXT NOT NULL, summary_note TEXT NOT NULL, content_score INTEGER DEFAULT 0, language_score INTEGER DEFAULT 0, score_total INTEGER NOT NULL, weaknesses_text TEXT NOT NULL, approved INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        cur.execute("CREATE TABLE IF NOT EXISTS mcq_quizzes (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, topic_id INTEGER NOT NULL, quiz_mode TEXT NOT NULL DEFAULT 'Standard', questions_json TEXT NOT NULL, answers_json TEXT DEFAULT '{}', total_questions INTEGER DEFAULT 15, correct_count INTEGER DEFAULT -1, started_at TEXT DEFAULT '', completed_at TEXT DEFAULT '', UNIQUE(username, topic_id))")
        cur.execute("CREATE TABLE IF NOT EXISTS indoor_worksheets (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, topic_id INTEGER NOT NULL, teacher_name TEXT NOT NULL, indoor_score INTEGER NOT NULL, teacher_note TEXT DEFAULT '', graded_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(username, topic_id))")
        cur.execute("CREATE TABLE IF NOT EXISTS office_hours (id INTEGER PRIMARY KEY AUTOINCREMENT, teacher_name TEXT NOT NULL, slot_date TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL, meeting_mode TEXT NOT NULL, is_booked INTEGER DEFAULT 0, booked_by_username TEXT DEFAULT '', booked_by_name TEXT DEFAULT '', topic_title TEXT DEFAULT '', score_total INTEGER DEFAULT 0, weaknesses_text TEXT DEFAULT '', prepared_questions TEXT DEFAULT '', meeting_done INTEGER DEFAULT 0, done_at TEXT DEFAULT '')")
        cur.execute("CREATE TABLE IF NOT EXISTS notifications (id INTEGER PRIMARY KEY AUTOINCREMENT, recipient_role TEXT NOT NULL, recipient_key TEXT NOT NULL, event_type TEXT NOT NULL, message TEXT NOT NULL, is_read INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP)")

        ensure_default_accounts(cur)

        if cur.execute("SELECT COUNT(*) FROM topics").fetchone()[0] == 0:
            today = datetime.now()
            due = (today + timedelta(days=7)).strftime("%Y-%m-%d")
            t_str = today.strftime("%Y-%m-%d")
            cur.executemany(
                "INSERT INTO topics (teacher_name, paper, skill_focus, assessment_mode, target_grade, target_section, title, prompt_text, duration_days, start_date, due_date) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 7, ?, ?)",
                [
                    (
                        "Rania_ESL",
                        "Paper 1 (Reading & Writing — 0510/0511)",
                        "Ex 6 Formal/Semi-Formal Article",
                        "Formative",
                        "Grade 9",
                        "G9-A",
                        "Ex 6 Article (Grade 9 / G9-A): Heart of Secondary Education",
                        "Write an article (120-160 words) about the heart of secondary education for Grade 9.",
                        t_str,
                        due,
                    ),
                    (
                        "Rania_ESL",
                        "Paper 1 (Reading & Writing — 0510/0511)",
                        "Ex 5 Informal Email",
                        "Formative",
                        "Grade 10",
                        "A-IG",
                        "Ex 5 Informal Email (Grade 10 / A-IG): School Exchange Update",
                        "Write an informal email (120-160 words) updating a friend on your Grade 10 coursework.",
                        t_str,
                        due,
                    ),
                ],
            )

        if cur.execute("SELECT COUNT(*) FROM office_hours").fetchone()[0] == 0:
            base = datetime.now()
            slots = [
                ("Rania_ESL", (base + timedelta(days=i)).strftime("%Y-%m-%d"), st_t, en_t, md)
                for i in range(1, 6)
                for st_t, en_t, md in [("08:30", "08:50", "Online / Zoom"), ("11:00", "11:20", "In-Person / Classroom")]
            ]
            cur.executemany(
                "INSERT INTO office_hours (teacher_name, slot_date, start_time, end_time, meeting_mode, is_booked, meeting_done) VALUES (?, ?, ?, ?, ?, 0, 0)",
                slots,
            )

        conn.commit()
        conn.close()


init_db()
