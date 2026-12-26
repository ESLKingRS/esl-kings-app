# ==============================================================================
# FILE: ai_agents.py (GITHUB / STREAMLIT CLOUD)
# وكلاء الذكاء الاصطناعي مع قائمة PREFERRED_MODELS وتبديل تلقائي عند الفشل
# ==============================================================================

import os
import re
import json
import time
from google import genai
from db_and_errors import friendly_error

# ترتيب النماذج المفضلة للوكلاء في نسخة GitHub
PREFERRED_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-helium",
]

CAIE_PAPER1_RUBRIC = """
SYSTEM ROLE & PERSONA:
You are an official Senior Cambridge IGCSE ESL Examiner for Paper 1 Reading & Writing (Syllabus 0510/0511, 60 Marks, 2 Hours).
Evaluate student submissions with absolute objectivity, positive marking principles, and strict adherence to CAIE standards.

WRITING EVALUATION RULES (EXERCISES 5 & 6 — 15 MARKS EACH):
- Content (Max 6 Marks) & Language (Max 9 Marks) are evaluated separately.
- Word Count Protocol (120–160 words target):
  * Below 85 words: Content automatically capped at 1–2 Marks.
  * Omission of prompts (Ex 5): If 1 or 2 bullet points are omitted, Content is capped at max 2 Marks.
- Style & Register:
  * Ex 5: Informal email to a friend (contractions, friendly greetings, personal tone; no formal jargon or emojis).
  * Ex 6: Formal/Semi-Formal Article, Report, Essay, or Review (structured paragraphs, formal cohesive devices, PEEL/IDEA, zero informal slang).

SOCRATIC GUIDANCE & FEEDBACK PROTOCOL:
1. Never dump direct corrected rewrites immediately.
2. Step 1 - Diagnostic Table: Content /6, Language /9, Total /15.
3. Step 2 - Error Detection: Highlight specific grammatical errors (tense, agreement, prepositions) and register missteps.
4. Step 3 - Socratic Hints: Targeted scaffolded questions asking the student to self-correct or expand.
"""


def _get_gemini_api_key() -> str:
    """يقرأ مفتاح GEMINI_API_KEY من Streamlit Secrets ثم من متغيرات البيئة."""
    try:
        import streamlit as st
        secret_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
        if secret_key:
            return secret_key
    except Exception:
        pass
    return (os.environ.get("GEMINI_API_KEY") or "").strip()


def _extract_json_array(raw: str) -> str:
    """يستخرج مصفوفة JSON من رد النموذج."""
    txt = (raw or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE).strip()
    m = re.search(r"\[.*\]", txt, flags=re.DOTALL)
    return m.group(0) if m else txt


def _ask_gemini(agent_title: str, prompt: str, action: str, model_order: list[str] | None = None) -> tuple[str, float]:
    """يستدعي Gemini عبر PREFERRED_MODELS مع إعادة المحاولة والتبديل التلقائي."""
    t0 = time.perf_counter()
    api_key = _get_gemini_api_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing.")
    client = genai.Client(api_key=api_key)
    models = model_order or PREFERRED_MODELS
    last_err = None

    for model_name in models:
        for attempt in range(2):
            try:
                resp = client.models.generate_content(model=model_name, contents=prompt)
                out = (resp.text or "").strip()
                if not out:
                    raise RuntimeError("Empty response.")
                secs = round(time.perf_counter() - t0, 2)
                return f"[{agent_title} • {model_name} | {secs:.1f}s]\n\n{out}", secs
            except Exception as e:
                last_err = e
                low = str(e).lower()
                if "404" in low or "not found" in low or "unsupported" in low:
                    break
                if ("429" in low or "503" in low or "quota" in low or "overloaded" in low) and attempt == 0:
                    time.sleep(3)
                    continue
                break

    raise RuntimeError(friendly_error(last_err or RuntimeError("All preferred models failed."), action))


def run_examiner(paper: str, skill_focus: str, topic_title: str, draft: str, omitted_bullets: int = 0) -> tuple[str, float]:
    """وكيل المصحح: يبدأ بـ gemini-3.8-flash ثم بقية PREFERRED_MODELS."""
    wc = len((draft or "").split())
    order = ["gemini-3.8-flash", "gemini-helium", "gemini-3.5-flash-lite"]
    return _ask_gemini(
        "Examiner",
        f"{CAIE_PAPER1_RUBRIC}\nTopic: {topic_title} | Skill: {skill_focus} | Words: {wc} | Omitted Ex 5 bullets: {omitted_bullets}\nOutput Step 1 Diagnostic Table (Content /6, Language /9, Total /15). No rewrites.\n\nDraft:\n{draft}",
        "Examiner",
        model_order=order,
    )


def run_linguistics(draft: str, examiner_note: str) -> tuple[str, float]:
    """وكيل اللغويات: يستخدم PREFERRED_MODELS."""
    return _ask_gemini(
        "Linguistics",
        f"{CAIE_PAPER1_RUBRIC}\nOutput Step 2 Error Detection (tense consistency, subject-verb agreement, prepositions, register). No rewrites.\n\n{examiner_note}\n\nDraft:\n{draft}",
        "Linguistics",
        model_order=PREFERRED_MODELS,
    )


def run_socratic(draft: str, diagnostic_note: str, assessment_mode: str = "Formative") -> tuple[str, float]:
    """وكيل سقراط: مفعّل في Formative ومتوقف في Summative."""
    if assessment_mode == "Summative":
        return "[Socratic | Summative Mode]\n\nNo Socratic hints during Summative mode.", 0.0
    order = ["gemini-helium", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
    return _ask_gemini(
        "Socratic",
        f"{CAIE_PAPER1_RUBRIC}\nOutput Step 3 Socratic Hints (3 guiding questions, no full rewrites).\n\n{diagnostic_note}\n\nDraft:\n{draft}",
        "Socratic",
        model_order=order,
    )


def run_summary(student_name: str, username: str, teacher_name: str, topic_title: str, attempt_no: int, examiner_note: str, linguistics_note: str, socratic_q: str) -> tuple[str, float]:
    """وكيل الملخص: يبدأ بـ gemini-3.5-flash-lite للسرعة."""
    order = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-helium"]
    return _ask_gemini(
        "Summary",
        f"Write a 3-line wrap-up for {student_name} (@{username}) on '{topic_title}' (Attempt #{attempt_no}/3). No rewrites.\n{examiner_note}\n{linguistics_note}\n{socratic_q}",
        "Summary",
        model_order=order,
    )


def _fallback_mcqs(topic_title: str, skill_focus: str) -> list[dict]:
    """بنك أسئلة احتياطي لضمان عدم تعطيل الطالب."""
    qs = []
    for i in range(15):
        pillar = "Content" if i < 6 else "Language"
        qs.append({
            "pillar": pillar,
            "difficulty": "Core" if i < 10 else "Extended",
            "question": f"({skill_focus}) For '{topic_title}', which choice best fits CAIE Paper 1 item #{i+1}?",
            "options": {"A": "Clear audience-matched point", "B": "Off-topic slang", "C": "Missing bullet coverage", "D": "Unchecked fragment"},
            "answer": "A",
            "explanation": "CAIE Paper 1 rewards direct task coverage and appropriate register.",
        })
    return qs


def generate_tailored_mcqs(username: str, topic_title: str, skill_focus: str, attempt_number: int, student_level: str, all_weaknesses: str, socratic_history: str, content_q_count: int = 6, language_q_count: int = 9) -> list[dict]:
    """يولّد 15 سؤال MCQ مخصصاً عبر PREFERRED_MODELS مع بديل احتياطي."""
    api_key = _get_gemini_api_key()
    if not api_key:
        return _fallback_mcqs(topic_title, skill_focus)
    prompt = f"{CAIE_PAPER1_RUBRIC}\nCreate 15 MCQs for @{username} on '{topic_title}' ({skill_focus}), level={student_level}, weaknesses={all_weaknesses or 'General'}. Split: {content_q_count} Content, {language_q_count} Language. Return ONLY JSON array: [{{pillar,difficulty,question,options:{{A,B,C,D}},answer,explanation}}]."
    client = genai.Client(api_key=api_key)
    for model_name in PREFERRED_MODELS:
        try:
            resp = client.models.generate_content(model=model_name, contents=prompt)
            data = json.loads(_extract_json_array(resp.text or ""))
            if isinstance(data, list) and len(data) >= 5:
                return (data + _fallback_mcqs(topic_title, skill_focus))[:15]
        except Exception:
            time.sleep(1)
    return _fallback_mcqs(topic_title, skill_focus)
