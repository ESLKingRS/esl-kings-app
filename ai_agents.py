import os
import re
import json
import time
from google import genai
from google.genai import types
from db_and_errors import friendly_error, sync_secrets_to_env

CAIE_PAPER1_RUBRIC = (
    "Cambridge IGCSE ESL (0510/0511) Paper 1: Content /6 + Language /9 = Total /15. "
    "Caps: <85 words -> Content 1-2; Ex 5 omitted bullets -> Content <=2. "
    "3-step Socratic protocol; NO full rewrites."
)

PREFERRED_MODELS = [
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-helium",
]

_RESOLVED_MODEL_CACHE: str | None = None


def _get_api_key() -> str:
    sync_secrets_to_env()
    return (os.environ.get("GEMINI_API_KEY") or "").strip()


def _normalize_model_id(name: str) -> str:
    n = (name or "").strip()
    return n.split("models/", 1)[1] if n.startswith("models/") else n


def _resolve_model_id(client: genai.Client, force_refresh: bool = False) -> str:
    global _RESOLVED_MODEL_CACHE
    if _RESOLVED_MODEL_CACHE and not force_refresh:
        return _RESOLVED_MODEL_CACHE

    available: list[str] = []
    try:
        for m in client.models.list():
            mid = _normalize_model_id(getattr(m, "name", "") or "")
            methods = getattr(m, "supported_actions", None) or getattr(m, "supported_generation_methods", None) or []
            methods_str = " ".join(str(x).lower() for x in methods)
            if mid and ("generate" in methods_str or not methods):
                available.append(mid)
    except Exception:
        available = []

    for pref in PREFERRED_MODELS:
        for avail in available:
            if avail == pref or avail.startswith(pref):
                _RESOLVED_MODEL_CACHE = avail
                return avail

    for avail in available:
        if "gemini" in avail and ("flash" in avail or "pro" in avail or "helium" in avail):
            _RESOLVED_MODEL_CACHE = avail
            return avail

    if available:
        _RESOLVED_MODEL_CACHE = available[0]
        return available[0]

    return PREFERRED_MODELS[0]


def _extract_json_array(raw: str) -> str:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*|\s*```\$", "", txt, flags=re.IGNORECASE).strip()
    m = re.search(r"\[.*\]", txt, flags=re.DOTALL)
    return m.group(0) if m else txt


def _extract_json_object(raw: str) -> dict:
    txt = (raw or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE).strip()
    m = re.search(r"\{.*\}", txt, flags=re.DOTALL)
    candidate = m.group(0) if m else txt
    data = json.loads(candidate)
    return data if isinstance(data, dict) else {}


def _generate_with_auto_model(client: genai.Client, prompt: str, config: types.GenerateContentConfig):
    model_id = _resolve_model_id(client, force_refresh=False)
    delays = (2.0, 5.0, 10.0)
    candidate_queue = [model_id] + [m for m in PREFERRED_MODELS if m != model_id]
    queue_idx = 0

    for attempt_idx in range(len(delays) + 3):
        current_model = candidate_queue[min(queue_idx, len(candidate_queue) - 1)]
        try:
            resp = client.models.generate_content(model=current_model, contents=prompt, config=config)
            globals()["_RESOLVED_MODEL_CACHE"] = current_model
            return resp, current_model
        except Exception as e:
            msg = str(e).lower()
            if "404" in msg or "not_found" in msg or "no longer available" in msg:
                if queue_idx + 1 < len(candidate_queue):
                    queue_idx += 1
                    continue
                refreshed = _resolve_model_id(client, force_refresh=True)
                if refreshed and refreshed != current_model:
                    candidate_queue.append(refreshed)
                    queue_idx += 1
                    continue
            is_transient = any(
                k in msg
                for k in ("429", "resource_exhausted", "503", "unavailable", "overloaded", "deadline")
            )
            if is_transient and attempt_idx < len(delays):
                time.sleep(delays[attempt_idx])
                continue
            raise


def _ask_gemini(agent_title: str, prompt: str, action: str, max_tokens: int = 450) -> tuple[str, float]:
    t0 = time.perf_counter()
    api_key = _get_api_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing.")
    client = genai.Client(api_key=api_key)
    cfg = types.GenerateContentConfig(max_output_tokens=max_tokens)
    try:
        resp, _ = _generate_with_auto_model(client, prompt, cfg)
        out = (resp.text or "").strip()
        if not out:
            raise RuntimeError("Empty response.")
        secs = round(time.perf_counter() - t0, 2)
        return f"[{agent_title} | {secs:.1f}s]\n\n{out}", secs
    except Exception as e:
        raise RuntimeError(friendly_error(e, action))


def run_attempt_bundle(
    student_name: str,
    username: str,
    teacher_name: str,
    paper: str,
    skill_focus: str,
    topic_title: str,
    attempt_no: int,
    draft: str,
    omitted_bullets: int = 0,
    assessment_mode: str = "Formative",
) -> dict:
    """Runs Examiner, Linguistics, Socratic, and Summary in a single Gemini API request."""
    t0 = time.perf_counter()
    api_key = _get_api_key()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing.")

    wc = len((draft or "").split())
    socratic_rule = (
        "No Socratic hints during Summative mode."
        if assessment_mode == "Summative"
        else "Output Step 3 Socratic Hints (3 guiding questions, no rewrites)."
    )
    prompt = (
        f"{CAIE_PAPER1_RUBRIC}\n"
        f"Student: {student_name} (@{username}) | Teacher: {teacher_name}\n"
        f"Paper: {paper} | Topic: {topic_title} | Skill: {skill_focus} | Attempt: #{attempt_no}/3\n"
        f"Mode: {assessment_mode} | Words: {wc} | Omitted Ex 5 bullets: {omitted_bullets}\n"
        f"Socratic rule: {socratic_rule}\n"
        "Return ONLY valid JSON with keys: "
        '{"examiner": "...", "linguistics": "...", "socratic": "...", "summary": "..."}\n'
        "Keep each field concise; NO full rewrites.\n\n"
        f"Draft:\n{draft}"
    )

    client = genai.Client(api_key=api_key)
    cfg = types.GenerateContentConfig(
        max_output_tokens=1050,
        response_mime_type="application/json",
    )
    try:
        resp, used_model = _generate_with_auto_model(client, prompt, cfg)
        raw = (resp.text or "").strip()
        if not raw:
            raise RuntimeError("Empty response.")
        parsed = _extract_json_object(raw)
        secs = round(time.perf_counter() - t0, 2)
        ex_txt = str(parsed.get("examiner") or raw).strip()
        li_txt = str(parsed.get("linguistics") or "No additional linguistics notes.").strip()
        so_txt = str(
            parsed.get("socratic")
            or (
                "No Socratic hints during Summative mode."
                if assessment_mode == "Summative"
                else "Review your thesis and supporting examples."
            )
        ).strip()
        su_txt = str(parsed.get("summary") or "Attempt evaluated.").strip()
        return {
            "examiner": f"[Examiner | {used_model} | {secs:.1f}s]\n\n{ex_txt}",
            "linguistics": f"[Linguistics | {used_model} | {secs:.1f}s]\n\n{li_txt}",
            "socratic": f"[Socratic | {used_model} | {secs:.1f}s]\n\n{so_txt}",
            "summary": f"[Summary | {used_model} | {secs:.1f}s]\n\n{su_txt}",
            "seconds": secs,
        }
    except Exception as e:
        raise RuntimeError(friendly_error(e, "submitting attempt"))


def run_examiner(paper: str, skill_focus: str, topic_title: str, draft: str, omitted_bullets: int = 0) -> tuple[str, float]:
    wc = len((draft or "").split())
    return _ask_gemini(
        "Examiner",
        f"{CAIE_PAPER1_RUBRIC}\nTopic: {topic_title} | Skill: {skill_focus} | Words: {wc} | Omitted Ex 5 bullets: {omitted_bullets}\nOutput Step 1 Diagnostic Table (Content /6, Language /9, Total /15). No rewrites.\n\nDraft:\n{draft}",
        "Examiner",
        max_tokens=350,
    )


def run_linguistics(draft: str, examiner_note: str) -> tuple[str, float]:
    return _ask_gemini(
        "Linguistics",
        f"{CAIE_PAPER1_RUBRIC}\nOutput Step 2 Error Detection (tense, agreement, prepositions, register). No rewrites.\n\n{examiner_note}\n\nDraft:\n{draft}",
        "Linguistics",
        max_tokens=350,
    )


def run_socratic(draft: str, diagnostic_note: str, assessment_mode: str = "Formative") -> tuple[str, float]:
    if assessment_mode == "Summative":
        return "[Socratic | Summative Mode]\n\nNo Socratic hints during Summative mode.", 0.0
    return _ask_gemini(
        "Socratic",
        f"{CAIE_PAPER1_RUBRIC}\nOutput Step 3 Socratic Hints (3 guiding questions, no rewrites).\n\n{diagnostic_note}\n\nDraft:\n{draft}",
        "Socratic",
        max_tokens=280,
    )


def run_summary(student_name: str, username: str, teacher_name: str, topic_title: str, attempt_no: int, examiner_note: str, linguistics_note: str, socratic_q: str) -> tuple[str, float]:
    return _ask_gemini(
        "Summary",
        f"Write a 3-line wrap-up for {student_name} (@{username}) on '{topic_title}' (Attempt #{attempt_no}/3). No rewrites.\n{examiner_note}\n{linguistics_note}\n{socratic_q}",
        "Summary",
        max_tokens=200,
    )


def _fallback_mcqs(topic_title: str, skill_focus: str) -> list[dict]:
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
    api_key = _get_api_key()
    if not api_key:
        return _fallback_mcqs(topic_title, skill_focus)
    prompt = f"{CAIE_PAPER1_RUBRIC}\nCreate 15 MCQs for @{username} on '{topic_title}' ({skill_focus}), level={student_level}, weaknesses={all_weaknesses or 'General'}. Split: {content_q_count} Content, {language_q_count} Language. Return ONLY JSON array: [{{pillar,difficulty,question,options:{{A,B,C,D}},answer,explanation}}]."
    client = genai.Client(api_key=api_key)
    try:
        resp, _ = _generate_with_auto_model(
            client,
            prompt,
            types.GenerateContentConfig(max_output_tokens=1600),
        )
        data = json.loads(_extract_json_array(resp.text or ""))
        if isinstance(data, list) and len(data) >= 5:
            return (data + _fallback_mcqs(topic_title, skill_focus))[:15]
    except Exception:
        pass
    return _fallback_mcqs(topic_title, skill_focus)
