# ==============================================================================
# FILE: ui_theme.py (GITHUB / STREAMLIT CLOUD)
# ثيمات الألوان وتنسيق الواجهة وشعار ES'L / اسأل
# ==============================================================================

import streamlit as st

THEMES = {
    "Midnight Navy & Gold": {"banner_grad": "linear-gradient(135deg,#0f172a,#1e293b,#334155)", "primary": "#1e293b", "accent": "#d97706", "shield_fill": "#f59e0b", "shield_stroke": "#fef3c7", "shield_text": "#0f172a", "page_bg": "#e2e8f0", "card_bg": "#ffffff", "border": "#64748b", "text": "#0f172a", "muted": "#334155", "th_bg": "#0f172a", "open_bg": "#dcfce7", "open_fg": "#166534", "book_bg": "#dbeafe", "book_fg": "#1e40af", "done_bg": "#f3e8ff", "done_fg": "#6b21a8"},
    "Emerald Forest & Sand": {"banner_grad": "linear-gradient(135deg,#064e3b,#065f46,#047857)", "primary": "#065f46", "accent": "#0d9488", "shield_fill": "#ecfdf5", "shield_stroke": "#6ee7b7", "shield_text": "#064e3b", "page_bg": "#dcfce7", "card_bg": "#ffffff", "border": "#15803d", "text": "#052e16", "muted": "#14532d", "th_bg": "#064e3b", "open_bg": "#dcfce7", "open_fg": "#166534", "book_bg": "#e0f2fe", "book_fg": "#075985", "done_bg": "#f1f5f9", "done_fg": "#334155"},
    "Royal Slate & Amber": {"banner_grad": "linear-gradient(135deg,#172554,#1e3a8a,#1d4ed8)", "primary": "#1e3a8a", "accent": "#f59e0b", "shield_fill": "#fef3c7", "shield_stroke": "#f59e0b", "shield_text": "#172554", "page_bg": "#eff6ff", "card_bg": "#ffffff", "border": "#3b82f6", "text": "#0f172a", "muted": "#1e3a8a", "th_bg": "#172554", "open_bg": "#dcfce7", "open_fg": "#166534", "book_bg": "#fef3c7", "book_fg": "#92400e", "done_bg": "#e2e8f0", "done_fg": "#1e293b"},
    "Burgundy & Ivory": {"banner_grad": "linear-gradient(135deg,#4c0519,#881337,#9f1239)", "primary": "#881337", "accent": "#e11d48", "shield_fill": "#fff1f2", "shield_stroke": "#fda4af", "shield_text": "#881337", "page_bg": "#fdf2f8", "card_bg": "#ffffff", "border": "#be123c", "text": "#2b1418", "muted": "#881337", "th_bg": "#4c0519", "open_bg": "#dcfce7", "open_fg": "#166534", "book_bg": "#ffe4e6", "book_fg": "#9f1239", "done_bg": "#f3e8ff", "done_fg": "#6b21a8"},
}


def apply_theme(theme_name: str):
    """يحقن CSS الخاص بالثيم المختار."""
    t = THEMES.get(theme_name, THEMES["Midnight Navy & Gold"])
    st.markdown(f"<style>.stApp,[data-testid='stAppViewContainer'],[data-testid='stHeader']{{background:{t['page_bg']}!important;color:{t['text']}!important}}.stButton>button,.stFormSubmitButton>button,.stDownloadButton>button{{background:{t['primary']}!important;color:#fff!important;border-radius:10px!important}}.esl-hero{{background:{t['banner_grad']};border-radius:18px;padding:1.4rem;text-align:center;margin:0.35rem 0 1.25rem 0;border-bottom:4px solid {t['accent']}}}.esl-hero-title{{color:#fff!important;font-size:2.1rem!important;font-weight:800!important}}.esl-hero-sub{{color:#e2e8f0!important;margin:0}}.esl-card{{background:{t['card_bg']};border:1px solid {t['border']};border-top:4px solid {t['accent']};border-radius:14px;padding:1.2rem;margin-bottom:0.85rem}}.esl-approved{{background:{t['card_bg']};border:1px solid {t['border']};border-left:5px solid {t['accent']};border-radius:12px;padding:1rem 1.2rem;margin-bottom:0.85rem}}.esl-table-box{{overflow-x:auto;border-radius:12px;border:1px solid {t['border']};background:{t['card_bg']}}}table.esl-tbl{{width:100%;border-collapse:collapse;font-size:0.92rem}}table.esl-tbl th{{background:{t['th_bg']};color:#fff!important;padding:0.65rem 0.8rem;text-align:left}}table.esl-tbl td{{padding:0.6rem 0.8rem;border-bottom:1px solid {t['border']};color:{t['text']}!important}}.pill{{display:inline-block;padding:0.16rem 0.55rem;border-radius:999px;font-size:0.78rem;font-weight:700}}.pill-open{{background:{t['open_bg']};color:{t['open_fg']}}}.pill-book{{background:{t['book_bg']};color:{t['book_fg']}}}.pill-done{{background:{t['done_bg']};color:{t['done_fg']}}}.esl-footer{{text-align:center;margin-top:2rem;padding:1rem 0;border-top:1px solid {t['border']};color:{t['muted']}!important;font-weight:700}}</style>", unsafe_allow_html=True)


def render_header(on_home_callback=None):
    """يعرض شريط الثيمات، زر الرئيسية، وشعار ES'L / اسأل."""
    names = list(THEMES.keys())
    cur = st.session_state.get("theme", names[0])
    c_l, _, c_r = st.columns([2.5, 3.3, 2.2])
    with c_l:
        st.session_state.theme = st.selectbox("Color Theme", names, index=names.index(cur) if cur in names else 0, key="theme_picker")
    with c_r:
        if st.session_state.get("role") is not None:
            st.write("")
            if st.button("Home Page", key="btn_home", use_container_width=True) and callable(on_home_callback):
                on_home_callback()
    t = THEMES[st.session_state.theme]
    apply_theme(st.session_state.theme)
    svg = f'<svg width="78" height="80" viewBox="0 0 84 86" fill="none" xmlns="http://www.w3.org/2000/svg" style="display:block;margin:0 auto 4px auto;"><path d="M28 15L34 7L42 13L50 7L56 15H28Z" fill="{t["shield_fill"]}" stroke="{t["shield_stroke"]}" stroke-width="2"/><path d="M14 20H70V44C70 61 42 77 42 77C42 77 14 61 14 44V20Z" fill="{t["shield_fill"]}" stroke="{t["shield_stroke"]}" stroke-width="3"/><text x="42" y="48" text-anchor="middle" fill="{t["shield_text"]}" font-weight="800" font-size="15">R &amp; S</text></svg>'
    st.markdown(f'<div class="esl-hero">{svg}<div class="esl-hero-title">ES\'L / اسأل</div><p class="esl-hero-sub">Web application co-pilot assistant for IGCSE ESL assessment • Paper 1 (0510/0511)</p></div>', unsafe_allow_html=True)


def render_footer():
    """يعرض تذييل الصفحة."""
    st.markdown('<div class="esl-footer">Rania and Saed • ES\'L / اسأل</div>', unsafe_allow_html=True)
