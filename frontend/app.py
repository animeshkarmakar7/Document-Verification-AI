import html
from datetime import datetime

import requests
import streamlit as st


API_BASE_URL = "http://localhost:8000/api/v1"
ALLOWED_UPLOAD_TYPES = ["pdf", "png", "jpg", "jpeg"]
MAX_UPLOAD_MB = 10
EXPLAINABLE_STATUSES = {"CLAUSES_SEGMENTED", "CLASSIFIED", "RISK_SCORED", "EXPLAINED"}

st.set_page_config(
    page_title="LegalDoc AI | Document Review",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded",
)

if "document_id" not in st.session_state:
    st.session_state.document_id = None
if "document_info" not in st.session_state:
    st.session_state.document_info = None
if "summary_cache" not in st.session_state:
    st.session_state.summary_cache = {}
if "summary_attempted" not in st.session_state:
    st.session_state.summary_attempted = set()
if "stage_errors" not in st.session_state:
    st.session_state.stage_errors = {}
if "review_view" not in st.session_state or st.session_state.review_view not in {"Summary & Clauses", "Risk Review", "Ask This Document"}:
    st.session_state.review_view = st.session_state.get("last_review_view", "Summary & Clauses")
st.session_state.last_review_view = st.session_state.review_view
if "pending_question" not in st.session_state:
    st.session_state.pending_question = None
if "theme_mode" not in st.session_state or st.session_state.theme_mode not in {"light", "dark"}:
    st.session_state.theme_mode = st.session_state.get("last_theme_mode", "light")
st.session_state.last_theme_mode = st.session_state.theme_mode


THEME_PALETTES = {
    "light": {
        "color_scheme": "light",
        "bg_app": "#F6F7FB",
        "bg_surface": "#FFFFFF",
        "bg_subtle": "#F1F5F9",
        "bg_popover": "#FFFFFF",
        "ink": "#111827",
        "heading": "#18324B",
        "body": "#334155",
        "muted": "#64748B",
        "line": "#CBD5E1",
        "soft_line": "#E2E8F0",
        "accent": "#147D78",
        "accent_hover": "#0F6662",
        "accent_2": "#18324B",
        "accent_soft": "#EBF7F6",
        "accent_text": "#0F5E5A",
        "accent_border": "#BCE3E0",
        "btn_primary_bg": "linear-gradient(135deg, #147D78 0%, #0F6662 100%)",
        "btn_primary_hover": "#0D5855",
        "btn_primary_text": "#FFFFFF",
        "btn_secondary_bg": "#FFFFFF",
        "btn_secondary_hover": "#F8FAFC",
        "btn_secondary_text": "#1E293B",
        "btn_secondary_border": "#CBD5E1",
        "badge_bg": "#18324B",
        "badge_text": "#FFFFFF",
        "status_bg": "#EAF2F7",
        "status_text": "#18324B",
        "status_border": "#CFE0EC",
        "pill_bg": "#F1F5F9",
        "pill_text": "#334155",
        "pill_border": "#E2E8F0",
        "exec_bg": "#FFFFFF",
        "exec_border": "#E2E8F0",
        "exec_accent": "#18324B",
        "clause_bg": "#F8FAFC",
        "clause_border": "#E2E8F0",
        "clause_accent": "#18324B",
        "clause_text": "#1E293B",
        "summary_bg": "#F0FDFA",
        "summary_border": "#CCFBF1",
        "summary_accent": "#147D78",
        "summary_text": "#134E4A",
        "summary_empty_bg": "#F8FAFC",
        "summary_empty_border": "#CBD5E1",
        "summary_empty_text": "#64748B",
        "grounded_text": "#0F5E5A",
        "citation_bg": "#F1F5F9",
        "citation_border": "#CBD5E1",
        "citation_text": "#1E293B",
        "risk_high_bg": "#FEF2F2",
        "risk_high_text": "#B91C1C",
        "risk_high_border": "#FECACA",
        "risk_med_bg": "#FFFBEB",
        "risk_med_text": "#B45309",
        "risk_med_border": "#FDE68A",
        "risk_low_bg": "#ECFDF5",
        "risk_low_text": "#047857",
        "risk_low_border": "#A7F3D0",
        "alert_bg": "#FFFFFF",
        "alert_border": "#E2E8F0",
        "alert_text": "#334155",
        "alert_success": "#15803D",
        "alert_warning": "#B45309",
        "alert_error": "#B91C1C",
        "alert_info": "#0F5E5A",
        "shadow": "0 1px 3px rgba(15, 23, 42, 0.06)",
    },
    "dark": {
        "color_scheme": "dark",
        "bg_app": "#0D091A",
        "bg_surface": "#16102B",
        "bg_subtle": "#21183F",
        "bg_popover": "#1C1436",
        "ink": "#F5F3FF",
        "heading": "#EDE9FE",
        "body": "#DDD6FE",
        "muted": "#B4A9D6",
        "line": "#3D2E6B",
        "soft_line": "#2D2152",
        "accent": "#8B5CF6",
        "accent_hover": "#7C3AED",
        "accent_2": "#A855F7",
        "accent_soft": "rgba(139, 92, 246, 0.20)",
        "accent_text": "#E9D5FF",
        "accent_border": "rgba(167, 139, 250, 0.45)",
        "btn_primary_bg": "linear-gradient(135deg, #7C3AED 0%, #9333EA 100%)",
        "btn_primary_hover": "#6D28D9",
        "btn_primary_text": "#FFFFFF",
        "btn_secondary_bg": "#21183F",
        "btn_secondary_hover": "#2C2052",
        "btn_secondary_text": "#F5F3FF",
        "btn_secondary_border": "#48377D",
        "badge_bg": "linear-gradient(135deg, #7C3AED 0%, #A855F7 100%)",
        "badge_text": "#FFFFFF",
        "status_bg": "rgba(139, 92, 246, 0.22)",
        "status_text": "#EDE9FE",
        "status_border": "rgba(167, 139, 250, 0.48)",
        "pill_bg": "#241A45",
        "pill_text": "#DDD6FE",
        "pill_border": "#3E2F70",
        "exec_bg": "#1A1233",
        "exec_border": "#3D2E6B",
        "exec_accent": "#A855F7",
        "clause_bg": "#120C24",
        "clause_border": "#32245C",
        "clause_accent": "#8B5CF6",
        "clause_text": "#EDE9FE",
        "summary_bg": "#1F153D",
        "summary_border": "#583E9E",
        "summary_accent": "#C084FC",
        "summary_text": "#F5F3FF",
        "summary_empty_bg": "#150F29",
        "summary_empty_border": "#48377D",
        "summary_empty_text": "#B4A9D6",
        "grounded_text": "#C4B5FD",
        "citation_bg": "#1E1538",
        "citation_border": "#453478",
        "citation_text": "#EDE9FE",
        "risk_high_bg": "rgba(239, 68, 68, 0.18)",
        "risk_high_text": "#FCA5A5",
        "risk_high_border": "rgba(248, 113, 113, 0.48)",
        "risk_med_bg": "rgba(245, 158, 11, 0.18)",
        "risk_med_text": "#FCD34D",
        "risk_med_border": "rgba(251, 191, 36, 0.48)",
        "risk_low_bg": "rgba(16, 185, 129, 0.18)",
        "risk_low_text": "#6EE7B7",
        "risk_low_border": "rgba(52, 211, 153, 0.48)",
        "alert_bg": "#1A1233",
        "alert_border": "#3D2E6B",
        "alert_text": "#EDE9FE",
        "alert_success": "#6EE7B7",
        "alert_warning": "#FCD34D",
        "alert_error": "#FCA5A5",
        "alert_info": "#C4B5FD",
        "shadow": "0 4px 16px rgba(5, 2, 14, 0.45)",
    },
}


def apply_theme_css(mode: str):
    p = THEME_PALETTES.get(mode, THEME_PALETTES["light"])
    st.markdown(
        f"""
        <style>
        :root {{
            color-scheme: {p["color_scheme"]};
            --bg-app: {p["bg_app"]};
            --bg-surface: {p["bg_surface"]};
            --bg-subtle: {p["bg_subtle"]};
            --bg-popover: {p["bg_popover"]};
            --ink: {p["ink"]};
            --heading: {p["heading"]};
            --body: {p["body"]};
            --muted: {p["muted"]};
            --line: {p["line"]};
            --soft-line: {p["soft_line"]};
            --accent: {p["accent"]};
            --accent-hover: {p["accent_hover"]};
            --accent-2: {p["accent_2"]};
            --accent-soft: {p["accent_soft"]};
            --accent-text: {p["accent_text"]};
            --accent-border: {p["accent_border"]};
            --shadow: {p["shadow"]};
        }}

        /* App Shell & Backgrounds */
        html, body, [class*="css"] {{
            font-family: 'Aptos', 'Segoe UI', sans-serif;
            color: var(--ink);
        }}
        .stApp,
        [data-testid="stAppViewContainer"],
        [data-testid="stMain"],
        [data-testid="stMainBlockContainer"],
        [data-testid="stHeader"],
        [data-testid="stToolbar"],
        [data-testid="stDecoration"],
        [data-testid="stBottom"],
        [data-testid="stBottom"] > div {{
            background: var(--bg-app) !important;
            color: var(--ink) !important;
        }}

        /* Sidebar */
        section[data-testid="stSidebar"],
        section[data-testid="stSidebar"] > div {{
            background: var(--bg-surface) !important;
            color: var(--ink) !important;
            border-right: 1px solid var(--soft-line) !important;
        }}
        section[data-testid="stSidebar"] .block-container {{
            padding-top: 1.2rem;
        }}
        [data-testid="stSidebarCollapseButton"] svg,
        [data-testid="stHeader"] svg,
        [data-testid="stToolbar"] svg {{
            color: var(--body) !important;
            fill: currentColor !important;
        }}

        /* Typography across all sections */
        h1, h2, h3, h4, h5, h6 {{
            color: var(--heading) !important;
            letter-spacing: -0.02em;
        }}
        h1, h2 {{
            font-family: 'Georgia', serif;
        }}
        p, li, strong, b, label,
        [data-testid="stMarkdownContainer"],
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li,
        [data-testid="stMarkdownContainer"] strong,
        [data-testid="stWidgetLabel"],
        [data-testid="stWidgetLabel"] p {{
            color: var(--body) !important;
        }}
        [data-testid="stCaptionContainer"],
        [data-testid="stCaptionContainer"] *,
        .stCaption,
        small {{
            color: var(--muted) !important;
        }}
        a {{
            color: var(--accent) !important;
        }}
        code, pre {{
            background: var(--bg-subtle) !important;
            color: var(--ink) !important;
            border: 1px solid var(--soft-line);
        }}
        hr {{
            border-color: var(--soft-line) !important;
        }}

        /* Bordered Containers & Metrics */
        [data-testid="stVerticalBlockBorderWrapper"] {{
            background: var(--bg-surface) !important;
            border: 1px solid var(--soft-line) !important;
            border-radius: 12px !important;
            box-shadow: var(--shadow);
        }}
        [data-testid="stMetric"] {{
            background: var(--bg-surface) !important;
            border: 1px solid var(--soft-line) !important;
            border-radius: 12px !important;
            padding: 1rem;
            box-shadow: var(--shadow);
        }}
        [data-testid="stMetricLabel"],
        [data-testid="stMetricLabel"] *,
        [data-testid="stMetricValue"],
        [data-testid="stMetricValue"] * {{
            color: var(--ink) !important;
        }}

        /* Expanders */
        [data-testid="stExpander"] {{
            background: var(--bg-subtle) !important;
            border: 1px solid var(--soft-line) !important;
            border-radius: 10px !important;
        }}
        [data-testid="stExpander"] details,
        [data-testid="stExpander"] summary,
        [data-testid="stExpanderDetails"] {{
            background: transparent !important;
            color: var(--ink) !important;
        }}
        [data-testid="stExpander"] summary *,
        [data-testid="stExpander"] summary svg {{
            color: var(--heading) !important;
            fill: currentColor !important;
        }}

        /* File Uploader */
        [data-testid="stFileUploader"] section,
        [data-testid="stFileUploaderDropzone"] {{
            background: var(--bg-subtle) !important;
            color: var(--body) !important;
            border: 1.5px dashed var(--line) !important;
            border-radius: 10px !important;
        }}
        [data-testid="stFileUploaderDropzone"] *,
        [data-testid="stFileUploaderFile"],
        [data-testid="stFileUploaderFile"] *,
        [data-testid="stFileUploaderFileName"],
        [data-testid="stFileUploaderFileData"] * {{
            color: var(--ink) !important;
        }}

        /* Inputs, Selectboxes, Multiselects & Dropdown Menus */
        [data-baseweb="input"] > div,
        [data-baseweb="base-input"],
        [data-baseweb="textarea"] > div,
        [data-baseweb="select"] > div {{
            background: var(--bg-subtle) !important;
            color: var(--ink) !important;
            border-color: var(--line) !important;
            border-radius: 8px !important;
        }}
        [data-baseweb="input"] input,
        [data-baseweb="textarea"] textarea {{
            color: var(--ink) !important;
            -webkit-text-fill-color: var(--ink) !important;
            background: transparent !important;
        }}
        [data-baseweb="input"] input::placeholder,
        [data-baseweb="textarea"] textarea::placeholder {{
            color: var(--muted) !important;
            -webkit-text-fill-color: var(--muted) !important;
        }}
        [data-baseweb="select"] span,
        [data-baseweb="select"] input,
        [data-baseweb="select"] div {{
            color: var(--ink) !important;
        }}
        [data-baseweb="select"] svg {{
            color: var(--muted) !important;
            fill: currentColor !important;
        }}
        [data-baseweb="popover"],
        [data-baseweb="popover"] > div,
        [data-baseweb="menu"],
        [role="listbox"] {{
            background: var(--bg-popover) !important;
            border: 1px solid var(--line) !important;
            color: var(--ink) !important;
        }}
        [role="option"] {{
            background: transparent !important;
            color: var(--ink) !important;
        }}
        [role="option"] * {{
            color: var(--ink) !important;
        }}
        [role="option"]:hover,
        [role="option"][aria-selected="true"] {{
            background: var(--accent-soft) !important;
            color: var(--accent-text) !important;
        }}
        [data-baseweb="tag"] {{
            background: var(--accent-soft) !important;
            border: 1px solid var(--accent-border) !important;
            color: var(--accent-text) !important;
        }}
        [data-baseweb="tag"] * {{
            color: var(--accent-text) !important;
        }}

        /* Buttons */
        button[kind="primary"],
        [data-testid="stBaseButton-primary"] {{
            background: {p["btn_primary_bg"]} !important;
            color: {p["btn_primary_text"]} !important;
            border: 1px solid var(--accent) !important;
            border-radius: 8px !important;
            font-weight: 600 !important;
        }}
        button[kind="primary"]:hover,
        [data-testid="stBaseButton-primary"]:hover {{
            background: {p["btn_primary_hover"]} !important;
            border-color: var(--accent-hover) !important;
        }}
        button[kind="primary"] *,
        [data-testid="stBaseButton-primary"] * {{
            color: {p["btn_primary_text"]} !important;
        }}

        button[kind="secondary"],
        [data-testid="stBaseButton-secondary"] {{
            background: {p["btn_secondary_bg"]} !important;
            color: {p["btn_secondary_text"]} !important;
            border: 1px solid {p["btn_secondary_border"]} !important;
            border-radius: 8px !important;
        }}
        button[kind="secondary"]:hover,
        [data-testid="stBaseButton-secondary"]:hover {{
            background: {p["btn_secondary_hover"]} !important;
            border-color: var(--accent) !important;
        }}
        button[kind="secondary"] *,
        [data-testid="stBaseButton-secondary"] * {{
            color: {p["btn_secondary_text"]} !important;
        }}

        button[kind="tertiary"],
        [data-testid="stBaseButton-tertiary"] {{
            color: var(--body) !important;
        }}

        /* Segmented Control (Workspace Navigation & Theme Switcher) */
        [data-testid="stButtonGroup"],
        [data-baseweb="button-group"] {{
            background: var(--bg-surface) !important;
            border: 1px solid var(--soft-line) !important;
            border-radius: 10px !important;
            padding: 3px !important;
            gap: 4px !important;
        }}
        button[kind="segmented_control"],
        [data-testid="stBaseButton-segmented_control"] {{
            background: transparent !important;
            color: var(--body) !important;
            border: none !important;
            border-radius: 7px !important;
        }}
        button[kind="segmented_control"] *,
        [data-testid="stBaseButton-segmented_control"] * {{
            color: var(--body) !important;
        }}
        button[kind="segmented_control"]:hover,
        [data-testid="stBaseButton-segmented_control"]:hover {{
            background: var(--accent-soft) !important;
            color: var(--ink) !important;
        }}
        button[kind="segmented_controlActive"],
        [data-testid="stBaseButton-segmented_controlActive"],
        [data-testid="stButtonGroup"] button[aria-pressed="true"] {{
            background: {p["btn_primary_bg"]} !important;
            color: #FFFFFF !important;
            border: none !important;
            border-radius: 7px !important;
            font-weight: 600 !important;
        }}
        button[kind="segmented_controlActive"] *,
        [data-testid="stBaseButton-segmented_controlActive"] *,
        [data-testid="stButtonGroup"] button[aria-pressed="true"] * {{
            color: #FFFFFF !important;
        }}

        /* Alerts & Progress */
        [data-testid="stAlert"] {{
            background: {p["alert_bg"]} !important;
            color: {p["alert_text"]} !important;
            border: 1px solid {p["alert_border"]} !important;
            border-radius: 10px !important;
        }}
        [data-testid="stAlert"] [data-testid="stMarkdownContainer"] p,
        [data-testid="stAlert"] [data-testid="stMarkdownContainer"] strong {{
            color: {p["alert_text"]} !important;
        }}
        [data-testid="stAlertContentSuccess"],
        [data-testid="stAlertContentSuccess"] * {{
            color: {p["alert_success"]} !important;
        }}
        [data-testid="stAlertContentWarning"],
        [data-testid="stAlertContentWarning"] * {{
            color: {p["alert_warning"]} !important;
        }}
        [data-testid="stAlertContentError"],
        [data-testid="stAlertContentError"] * {{
            color: {p["alert_error"]} !important;
        }}
        [data-testid="stAlertContentInfo"],
        [data-testid="stAlertContentInfo"] * {{
            color: {p["alert_info"]} !important;
        }}
        [data-testid="stProgress"] p {{
            color: var(--body) !important;
        }}
        [data-testid="stProgressBar"] > div > div {{
            background: var(--soft-line) !important;
        }}
        [data-testid="stProgressBar"] > div > div > div {{
            background: {p["btn_primary_bg"]} !important;
        }}
        [data-testid="stSpinner"] * {{
            color: var(--ink) !important;
        }}

        /* Chat Section (Ask This Document) */
        [data-testid="stChatMessage"] {{
            background: var(--bg-surface) !important;
            border: 1px solid var(--soft-line) !important;
            border-radius: 12px !important;
            padding: .75rem 1rem !important;
            color: var(--ink) !important;
        }}
        [data-testid="stChatMessage"] * {{
            color: var(--ink) !important;
        }}
        [data-testid="stChatInput"],
        [data-testid="stChatInput"] > div {{
            background: var(--bg-surface) !important;
            border-color: var(--line) !important;
            color: var(--ink) !important;
        }}
        [data-testid="stChatInputTextArea"] {{
            color: var(--ink) !important;
            -webkit-text-fill-color: var(--ink) !important;
        }}
        [data-testid="stChatInputTextArea"]::placeholder {{
            color: var(--muted) !important;
            -webkit-text-fill-color: var(--muted) !important;
        }}
        [data-testid="stChatInputSubmitButton"] {{
            color: var(--accent) !important;
        }}

        /* Custom Components */
        .brand {{ font-weight: 700; font-size: 1.28rem; color: var(--heading); }}
        .brand-sub {{ font-size: .82rem; color: var(--muted); margin: .15rem 0 1rem; }}
        .eyebrow {{ text-transform: uppercase; letter-spacing: .09em; color: var(--muted); font-size: .72rem; font-weight: 700; margin-bottom: .3rem; }}
        .section-header {{ display: flex; align-items: center; gap: .65rem; margin: .25rem 0 .25rem; }}
        .section-badge {{ display: inline-block; background: {p["badge_bg"]}; color: {p["badge_text"]}; font-size: .7rem; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; padding: .22rem .6rem; border-radius: 6px; }}
        .section-title {{ font-family: 'Georgia', serif; font-size: 1.45rem; font-weight: 700; color: var(--heading); margin: 0; }}
        .section-sub {{ color: var(--muted); font-size: .92rem; margin-bottom: .95rem; }}

        .status-chip {{ display: inline-block; border-radius: 999px; padding: .28rem .78rem; background: {p["status_bg"]}; color: {p["status_text"]}; border: 1px solid {p["status_border"]}; font-size: .78rem; font-weight: 700; }}
        .pill {{ display: inline-block; border-radius: 999px; padding: .2rem .65rem; font-size: .75rem; font-weight: 600; margin-right: .35rem; margin-bottom: .2rem; background: {p["pill_bg"]}; color: {p["pill_text"]}; border: 1px solid {p["pill_border"]}; }}
        .pill-teal {{ background: var(--accent-soft); color: var(--accent-text); border-color: var(--accent-border); }}
        .pill-HIGH {{ background: {p["risk_high_bg"]}; color: {p["risk_high_text"]}; border-color: {p["risk_high_border"]}; }}
        .pill-MEDIUM {{ background: {p["risk_med_bg"]}; color: {p["risk_med_text"]}; border-color: {p["risk_med_border"]}; }}
        .pill-LOW {{ background: {p["risk_low_bg"]}; color: {p["risk_low_text"]}; border-color: {p["risk_low_border"]}; }}

        .document-summary {{ background: {p["exec_bg"]}; border: 1px solid {p["exec_border"]}; border-left: 5px solid {p["exec_accent"]}; border-radius: 10px; padding: 1.2rem 1.35rem; color: var(--ink); font-size: 1.03rem; line-height: 1.75; margin-bottom: 1rem; box-shadow: var(--shadow); }}
        .source-quote {{ background: {p["clause_bg"]}; border: 1px solid {p["clause_border"]}; border-left: 4px solid {p["clause_accent"]}; border-radius: 8px; padding: .95rem 1.05rem; color: {p["clause_text"]}; font-family: 'Georgia', serif; font-size: .94rem; line-height: 1.65; white-space: pre-wrap; }}
        .clause-summary-box {{ background: {p["summary_bg"]}; border: 1px solid {p["summary_border"]}; border-left: 4px solid {p["summary_accent"]}; border-radius: 8px; padding: .95rem 1.05rem; color: {p["summary_text"]}; font-size: .96rem; line-height: 1.65; }}
        .clause-summary-empty {{ background: {p["summary_empty_bg"]}; border: 1px dashed {p["summary_empty_border"]}; border-radius: 8px; padding: .95rem 1.05rem; color: {p["summary_empty_text"]}; font-size: .9rem; }}
        .risk-HIGH {{ border-left-color: #EF4444 !important; }}
        .risk-MEDIUM {{ border-left-color: #F59E0B !important; }}
        .risk-LOW {{ border-left-color: #10B981 !important; }}

        .clause-card-title {{ font-size: 1.08rem; font-weight: 700; color: var(--heading); margin-bottom: .35rem; }}
        .grounded-note {{ color: {p["grounded_text"]}; font-size: .8rem; font-weight: 600; margin-top: .5rem; }}
        .citation {{ background: {p["citation_bg"]}; border: 1px solid {p["citation_border"]}; color: {p["citation_text"]}; border-radius: 8px; padding: .85rem; margin: .45rem 0; font-size: .9rem; line-height: 1.55; }}
        .citation strong {{ color: var(--heading) !important; }}
        .workflow-step {{ background: var(--bg-surface); border: 1px solid var(--soft-line); border-radius: 10px; padding: .9rem 1rem; height: 100%; color: var(--body); box-shadow: var(--shadow); }}
        .workflow-step strong {{ color: var(--heading); display: block; margin-bottom: .25rem; }}
        .theme-label {{ text-align: right; font-size: .72rem; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); font-weight: 700; margin-bottom: .25rem; }}
        </style>
        """,
        unsafe_allow_html=True,
    )


apply_theme_css(st.session_state.theme_mode)


class APIError(RuntimeError):
    pass


def api_request(method: str, path: str, *, json_payload=None, files=None):
    # Summary generation can run over many clauses; chat also loads local models.
    timeout = 600 if path.rstrip("/").endswith(("/chat", "/summary")) else 180
    try:
        response = requests.request(
            method,
            f"{API_BASE_URL}/{path.lstrip('/')}",
            json=json_payload,
            files=files,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        raise APIError(f"Could not reach the document service: {exc}") from exc

    if not response.ok:
        detail = response.text
        try:
            body = response.json()
            detail = body.get("detail") or body.get("message") or detail
        except ValueError:
            pass
        raise APIError(f"API returned {response.status_code}: {detail}")

    if not response.content:
        return None
    try:
        return response.json()
    except ValueError as exc:
        raise APIError("The API returned a response that was not valid JSON.") from exc


def get(path: str):
    return api_request("GET", path)


def post(path: str, *, json_payload=None, files=None):
    return api_request("POST", path, json_payload=json_payload, files=files)


def format_size(size: int | None) -> str:
    size = int(size or 0)
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} B"


def format_date(value: str | None) -> str:
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%b %d, %Y")
    except (TypeError, ValueError):
        return value


def human_status(value: str | None) -> str:
    return (value or "UNKNOWN").replace("_", " ").title()


def render_section_header(badge: str, title: str, subtitle: str):
    st.markdown(
        f"""
        <div class="section-header">
            <span class="section-badge">{html.escape(badge)}</span>
            <h2 class="section-title">{html.escape(title)}</h2>
        </div>
        <div class="section-sub">{html.escape(subtitle)}</div>
        """,
        unsafe_allow_html=True,
    )


def render_source(text: str, *, risk_level: str | None = None):
    risk_class = f" risk-{risk_level}" if risk_level in {"HIGH", "MEDIUM", "LOW"} else ""
    st.markdown(
        f'<div class="source-quote{risk_class}">{html.escape(text or "Source text unavailable.")}</div>',
        unsafe_allow_html=True,
    )


def render_summary_items(title: str, items: list):
    with st.container(border=True):
        st.markdown(f"#### {html.escape(title)}")
        if not items:
            st.caption("No verified items were found in this category.")
            return
        for idx, item in enumerate(items):
            if idx > 0:
                st.divider()
            if isinstance(item, dict):
                statement = item.get("statement") or ""
                location = item.get("source_location") or "Page unknown"
                proof = item.get("verbatim_proof") or ""
                st.markdown(f"**•** {statement}")
                st.markdown(f'<span class="pill">{html.escape(location)}</span>', unsafe_allow_html=True)
                if proof:
                    with st.expander("View source quote"):
                        render_source(proof)
            else:
                st.markdown(f"- {item}")


def format_clause_heading(clause: dict) -> str:
    order_index = clause.get("order_index")
    raw_heading = (clause.get("heading") or "").strip()
    if raw_heading and order_index is not None:
        prefix = f"Clause {order_index}"
        if raw_heading.lower().startswith((f"clause {order_index}", f"{order_index}.", f"{order_index} ")):
            return raw_heading
        return f"{prefix} · {raw_heading}"
    if raw_heading:
        return raw_heading
    return f"Clause {order_index if order_index is not None else '—'}"


def format_page_label(clause: dict) -> str:
    page_start = clause.get("page_start")
    page_end = clause.get("page_end")
    if not page_start:
        return "Page unavailable"
    if page_end and page_end != page_start:
        return f"Pages {page_start}–{page_end}"
    return f"Page {page_start}"


def render_clause_card(clause: dict, category: str, explanation: dict | None, risk_info: dict | None):
    heading = format_clause_heading(clause)
    page_label = format_page_label(clause)
    risk_level = (risk_info or {}).get("risk_level")

    pills = [
        f'<span class="pill">{html.escape(page_label)}</span>',
        f'<span class="pill pill-teal">{html.escape(human_status(category))}</span>',
    ]
    if risk_level in {"HIGH", "MEDIUM", "LOW"}:
        pills.append(f'<span class="pill pill-{risk_level}">{html.escape(risk_level)} RISK</span>')

    with st.container(border=True):
        st.markdown(f'<div class="clause-card-title">{html.escape(heading)}</div>', unsafe_allow_html=True)
        st.markdown("".join(pills), unsafe_allow_html=True)
        st.write("")

        col_clause, col_summary = st.columns([1.15, 1], gap="large")
        with col_clause:
            st.markdown('<div class="eyebrow">Clause</div>', unsafe_allow_html=True)
            render_source(clause.get("text", ""), risk_level=risk_level)

        with col_summary:
            st.markdown('<div class="eyebrow">Clause summary</div>', unsafe_allow_html=True)
            if explanation:
                summary_text = explanation.get("plain_summary") or "Summary unavailable."
                st.markdown(
                    f'<div class="clause-summary-box">{html.escape(summary_text)}</div>',
                    unsafe_allow_html=True,
                )
                confidence = float(explanation.get("confidence") or 0)
                if explanation.get("is_grounded") and confidence >= 0.65:
                    st.markdown(
                        f'<div class="grounded-note">✓ Grounded in clause text · {round(confidence * 100)}% confidence</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.warning("Limited grounding confidence. Rely on the original clause text on the left.")
            else:
                st.markdown(
                    '<div class="clause-summary-empty">Clause summary is not generated yet. Use the button above to generate plain-language summaries for the clauses.</div>',
                    unsafe_allow_html=True,
                )


def render_api_error(error: Exception, *, title: str = "Request failed"):
    st.error(f"{title}: {error}")


def open_document(doc_id: str, doc_info: dict | None = None):
    st.session_state.document_id = doc_id
    st.session_state.document_info = doc_info
    st.session_state.review_view = "Summary & Clauses"
    st.session_state.last_review_view = "Summary & Clauses"
    st.rerun()


with st.sidebar:
    st.markdown('<div class="brand">⚖ LegalDoc AI</div>', unsafe_allow_html=True)
    st.markdown('<div class="brand-sub">Full document summary & clause review</div>', unsafe_allow_html=True)

    st.subheader("Add a document")
    uploaded_file = st.file_uploader(
        "PDF or image",
        type=ALLOWED_UPLOAD_TYPES,
        max_upload_size=MAX_UPLOAD_MB,
        help=f"PDF, PNG, or JPEG. Maximum size: {MAX_UPLOAD_MB} MB.",
    )
    if uploaded_file and st.button("Upload and process", type="primary", width="stretch"):
        with st.spinner("Uploading document and starting processing…"):
            try:
                uploaded = post(
                    "commands/documents/upload",
                    files={"file": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type or "application/pdf")},
                )
                st.success("Upload accepted. Processing continues in the background.")
                open_document(uploaded["document_id"], uploaded)
            except Exception as exc:
                render_api_error(exc, title="Upload could not be started")

    st.divider()
    st.subheader("Saved documents")
    try:
        recent_documents = get("queries/documents?limit=50") or []
    except Exception as exc:
        recent_documents = []
        st.caption("Saved document list is unavailable from this API instance.")
        st.caption(str(exc))

    if recent_documents:
        doc_by_id = {item["document_id"]: item for item in recent_documents}
        document_ids = list(doc_by_id.keys())
        current_id = st.session_state.document_id
        options = [None, *document_ids]
        selected_index = (document_ids.index(current_id) + 1) if current_id in doc_by_id else 0
        selected_id = st.selectbox(
            "Open a saved document",
            options=options,
            index=selected_index,
            format_func=lambda value: (
                "— Select a document —"
                if value is None
                else f"{doc_by_id[value]['original_filename']} · {human_status(doc_by_id[value].get('status'))}"
            ),
            label_visibility="collapsed",
        )
        if selected_id != st.session_state.document_id:
            if selected_id is None:
                st.session_state.document_id = None
                st.session_state.document_info = None
                st.session_state.review_view = "Summary & Clauses"
                st.session_state.last_review_view = "Summary & Clauses"
                st.rerun()
            else:
                open_document(selected_id, doc_by_id[selected_id])
    elif st.session_state.document_id:
        info = st.session_state.document_info or {}
        st.caption(info.get("original_filename", "Current session document"))
    else:
        st.caption("Uploaded documents will appear here.")

    if st.session_state.document_id and st.button("Back to document library", width="stretch"):
        st.session_state.document_id = None
        st.session_state.document_info = None
        st.session_state.review_view = "Summary & Clauses"
        st.session_state.last_review_view = "Summary & Clauses"
        st.rerun()

    st.divider()
    st.caption("Automated analysis is informational and is not legal advice. Verify important findings against the source document.")


title_col, theme_col = st.columns([4.5, 1.5], vertical_alignment="center")
with title_col:
    st.title("Legal Document Review")
    st.caption("Review the full document summary first, then inspect each extracted clause alongside its plain-language summary.")
with theme_col:
    st.markdown('<div class="theme-label">Theme</div>', unsafe_allow_html=True)
    st.segmented_control(
        "Theme",
        options=["light", "dark"],
        format_func=lambda mode: "☀️ Light" if mode == "light" else "🌙 Dark",
        key="theme_mode",
        label_visibility="collapsed",
    )

if not st.session_state.document_id:
    w1, w2, w3, w4 = st.columns(4)
    w1.markdown('<div class="workflow-step"><strong>1. Upload</strong>PDF or scanned image</div>', unsafe_allow_html=True)
    w2.markdown('<div class="workflow-step"><strong>2. Full Summary</strong>Executive overview & key terms</div>', unsafe_allow_html=True)
    w3.markdown('<div class="workflow-step"><strong>3. Clauses & Summaries</strong>Clause text paired with summary</div>', unsafe_allow_html=True)
    w4.markdown('<div class="workflow-step"><strong>4. Risk & Q&A</strong>Risk flags & cited answers</div>', unsafe_allow_html=True)

    st.write("")
    st.subheader("Your documents")
    if recent_documents:
        for item in recent_documents:
            doc_id = item["document_id"]
            with st.container(border=True):
                c1, c2, c3, c4 = st.columns([3.5, 1.5, 1.2, 1], vertical_alignment="center")
                c1.markdown(f"**{html.escape(item.get('original_filename', 'Untitled document'))}**")
                c1.caption(f"ID: {doc_id}")
                c2.markdown(f'<span class="status-chip">{html.escape(human_status(item.get("status")))}</span>', unsafe_allow_html=True)
                c3.caption(f"{format_date(item.get('created_at'))} · {format_size(item.get('file_size'))}")
                if c4.button("Open", key=f"open_{doc_id}", type="primary", width="stretch"):
                    open_document(doc_id, item)
    else:
        st.info("Upload a PDF or image from the left panel to generate a full document summary and clause-by-clause breakdown.")
    st.stop()


document_id = st.session_state.document_id
try:
    document = get(f"queries/documents/{document_id}")
    pipeline = get(f"queries/documents/{document_id}/pipeline-status")
except Exception as exc:
    render_api_error(exc, title="Could not load this document")
    st.stop()


status_value = document.get("status") or pipeline.get("status") or "UNKNOWN"
filename = document.get("original_filename") or (st.session_state.document_info or {}).get("original_filename") or "Document"
library_match = next((d for d in recent_documents if d["document_id"] == document_id), None)
file_size = (st.session_state.document_info or {}).get("file_size") or (library_match or {}).get("file_size")

meta_parts = []
if file_size:
    meta_parts.append(format_size(file_size))
meta_parts.append(f"Added {format_date(document.get('created_at'))}")
if pipeline.get("page_count") is not None:
    meta_parts.append(f"{pipeline.get('page_count')} pages")
meta_parts.append(f"{pipeline.get('clause_count', 0)} clauses")
meta_parts.append(f"ID {document_id}")

header_left, header_right = st.columns([4, 1])
with header_left:
    st.markdown('<div class="eyebrow">Active document</div>', unsafe_allow_html=True)
    st.header(filename)
    st.caption("  ·  ".join(meta_parts))
with header_right:
    st.markdown(f'<div class="status-chip">{html.escape(human_status(status_value))}</div>', unsafe_allow_html=True)
    st.write("")
    if st.button("Refresh status", width="stretch"):
        st.rerun()


job_status = pipeline.get("job_status")
failed_shards = int(pipeline.get("failed_shards") or 0)
if pipeline.get("is_complete") or status_value == "EXPLAINED":
    st.success("Analysis is complete. Review the full document summary and clause breakdown below.")
elif pipeline.get("is_failed") or failed_shards:
    failure = pipeline.get("job_error_message") or pipeline.get("error_message")
    st.error("Processing needs attention." + (f" Details: {failure}" if failure else " The worker reported a failed page shard."))
elif status_value in {"UPLOADED", "QUEUED", "PROCESSING"} or job_status in {"queued", "sharded"}:
    stage = pipeline.get("stage") or human_status(status_value)
    progress = int(pipeline.get("progress_percent") or 15)
    shard_count = pipeline.get("total_shards")
    shard_done = pipeline.get("completed_shards")
    detail = f" · {shard_done or 0} of {shard_count} page groups complete" if shard_count else ""
    st.progress(max(5, min(progress, 100)), text=f"{stage}{detail}")
    st.info("Processing is running in the background. Click **Refresh status** to update.")
elif status_value != "EXPLAINED":
    st.warning(f"Analysis is at **{human_status(status_value)}**. Available summary and clauses are shown below.")

if st.session_state.stage_errors.get(document_id):
    st.error(f"Last analysis step failed: {st.session_state.stage_errors[document_id]}")


action = None
if status_value == "OCR_COMPLETE":
    action = ("Segment clauses", f"commands/documents/{document_id}/clauses/segment")
elif status_value == "CLAUSES_SEGMENTED":
    action = ("Classify clauses", f"commands/documents/{document_id}/classify")
elif status_value == "CLASSIFIED":
    action = ("Run risk review", f"commands/documents/{document_id}/score-risk")
elif status_value == "RISK_SCORED":
    action = ("Generate clause summaries", f"commands/documents/{document_id}/explain")

if action:
    with st.container(border=True):
        a1, a2 = st.columns([3.5, 1.2], vertical_alignment="center")
        a1.markdown(f"**Next available step:** {action[0]}")
        a1.caption("Runs the next pipeline stage while keeping all completed results intact.")
        if a2.button(action[0], type="primary", key=f"run_{status_value}", width="stretch"):
            with st.spinner(f"{action[0]} in progress…"):
                try:
                    post(action[1])
                    st.session_state.stage_errors.pop(document_id, None)
                    st.success(f"{action[0]} completed.")
                    st.rerun()
                except Exception as exc:
                    st.session_state.stage_errors[document_id] = str(exc)
                    render_api_error(exc, title=f"{action[0]} needs attention")


st.divider()
nav_options = ["Summary & Clauses", "Risk Review", "Ask This Document"]
current_view = st.segmented_control(
    "Workspace sections",
    options=nav_options,
    key="review_view",
    label_visibility="collapsed",
)
if current_view not in nav_options:
    current_view = "Summary & Clauses"


if current_view == "Summary & Clauses":
    # ─── SECTION 1: FULL DOCUMENT SUMMARY ─────────────────────────────────────
    render_section_header(
        "Section 1",
        "Full Document Summary",
        "Complete executive overview, key takeaways, dates, fees, obligations, and rights verified against the document.",
    )

    clause_count = int(pipeline.get("clause_count") or 0)
    summary_ready = clause_count > 0 and status_value in EXPLAINABLE_STATUSES
    summary_cache_key = f"{document_id}:{status_value}:{clause_count}"
    cached_entry = st.session_state.summary_cache.get(document_id)
    cached_summary = cached_entry["data"] if cached_entry and cached_entry.get("key") == summary_cache_key else None

    if not cached_summary and summary_ready and summary_cache_key not in st.session_state.summary_attempted:
        st.session_state.summary_attempted.add(summary_cache_key)
        with st.spinner("Preparing the full document summary…"):
            try:
                cached_summary = get(f"queries/documents/{document_id}/summary")
                st.session_state.summary_cache[document_id] = {"key": summary_cache_key, "data": cached_summary}
            except Exception as exc:
                render_api_error(exc, title="Full document summary is unavailable")

    if not cached_summary:
        st.info("The full document summary will appear here once text extraction and clause segmentation complete.")
        if st.button("Generate / Retry full summary", type="primary", disabled=not summary_ready):
            st.session_state.summary_cache.pop(document_id, None)
            st.session_state.summary_attempted.discard(summary_cache_key)
            st.rerun()
    else:
        for warning in cached_summary.get("summary_warnings", []):
            st.warning(warning)

        s_left, s_right = st.columns([4, 1], vertical_alignment="center")
        with s_left:
            doc_title = cached_summary.get("title") or filename
            doc_type = cached_summary.get("document_type") or "Document"
            total_clauses = cached_summary.get("total_clauses", clause_count)
            st.markdown(f"### {html.escape(doc_title)}")
            st.markdown(
                f'<span class="pill pill-teal">{html.escape(doc_type)}</span>'
                f'<span class="pill">{total_clauses} clauses analyzed</span>',
                unsafe_allow_html=True,
            )
        with s_right:
            if st.button("Refresh summary", width="stretch"):
                st.session_state.summary_cache.pop(document_id, None)
                st.session_state.summary_attempted.discard(summary_cache_key)
                st.rerun()

        st.write("")
        summary_text = " ".join((cached_summary.get("executive_summary") or "No executive overview was returned.").split())
        st.markdown(f'<div class="document-summary">{html.escape(summary_text)}</div>', unsafe_allow_html=True)

        col_left, col_right = st.columns(2, gap="medium")
        with col_left:
            render_summary_items("Key points", cached_summary.get("key_points", []))
            render_summary_items("Important dates & fees", cached_summary.get("important_dates_fees", []))
        with col_right:
            render_summary_items("User obligations", cached_summary.get("user_obligations", []))
            render_summary_items("User rights", cached_summary.get("user_rights", []))

    # ─── SECTION 2: CLAUSES & THEIR SUMMARIES ─────────────────────────────────
    st.divider()
    render_section_header(
        "Section 2",
        "Clauses & Clause Summaries",
        "Each extracted clause is presented side-by-side with its plain-language summary.",
    )

    try:
        clause_response = get(f"queries/documents/{document_id}/clauses?limit=500")
        clauses = clause_response.get("clauses", [])
        class_response = get(f"queries/documents/{document_id}/classifications")
        classifications = {item["clause_id"]: item.get("category", "OTHER") for item in class_response.get("classifications", [])}
        explanation_response = get(f"queries/documents/{document_id}/explanations")
        explanations = {item["clause_id"]: item for item in explanation_response}

        risk_by_clause = {}
        if status_value in {"RISK_SCORED", "EXPLAINED"}:
            try:
                risk_dashboard = get(f"queries/documents/{document_id}/risk-dashboard")
                risk_by_clause = {item["clause_id"]: item for item in risk_dashboard.get("clauses", [])}
            except Exception:
                risk_by_clause = {}

        if not clauses:
            st.info("Clauses will appear here after segmentation completes.")
        else:
            categories = sorted({classifications.get(item["clause_id"], "Unclassified") for item in clauses})
            f1, f2, f3 = st.columns([2.2, 1.2, 1.1])
            with f1:
                clause_query = st.text_input(
                    "Search clauses or summaries",
                    placeholder="Search for termination, payment, notice…",
                )
            with f2:
                selected_category = st.selectbox(
                    "Category",
                    ["All categories", *categories],
                    format_func=lambda val: val if val == "All categories" else human_status(val),
                )
            with f3:
                order_mode = st.selectbox("Order", ["Document order", "Group by category"])

            visible = []
            query_norm = clause_query.strip().casefold()
            for clause in clauses:
                cid = clause["clause_id"]
                category = classifications.get(cid, "Unclassified")
                expl = explanations.get(cid)
                searchable = " ".join([
                    clause.get("text", ""),
                    clause.get("heading") or "",
                    (expl or {}).get("plain_summary", ""),
                ]).casefold()
                matches_query = not query_norm or query_norm in searchable
                matches_category = selected_category == "All categories" or category == selected_category
                if matches_query and matches_category:
                    visible.append((clause, category))

            explained_count = sum(1 for c in clauses if c["clause_id"] in explanations)
            st.caption(
                f"Showing {len(visible)} of {clause_response.get('total', len(clauses))} clauses  ·  "
                f"{explained_count} of {len(clauses)} clause summaries ready"
            )

            if clauses and explained_count < len(clauses) and status_value in EXPLAINABLE_STATUSES:
                with st.container(border=True):
                    g1, g2 = st.columns([3.5, 1.3], vertical_alignment="center")
                    g1.markdown("**Clause summaries are missing for some or all clauses.**")
                    g1.caption("Generate plain-language summaries grounded in each clause's exact wording.")
                    if g2.button("Generate clause summaries", type="primary", key="generate_clause_summaries", width="stretch"):
                        with st.spinner("Generating plain-language summaries for every clause…"):
                            try:
                                post(f"commands/documents/{document_id}/explain?force={'true' if explained_count else 'false'}")
                                st.session_state.stage_errors.pop(document_id, None)
                                st.rerun()
                            except Exception as exc:
                                st.session_state.stage_errors[document_id] = str(exc)
                                render_api_error(exc, title="Clause summaries could not be generated")

            if not visible:
                st.info("No clauses match the current search or category filter.")
            elif order_mode == "Document order":
                for clause, category in visible:
                    cid = clause["clause_id"]
                    render_clause_card(clause, category, explanations.get(cid), risk_by_clause.get(cid))
            else:
                by_category = {}
                for clause, category in visible:
                    by_category.setdefault(category, []).append(clause)
                for category, category_clauses in by_category.items():
                    st.markdown(f"### {human_status(category)} ({len(category_clauses)})")
                    for clause in category_clauses:
                        cid = clause["clause_id"]
                        render_clause_card(clause, category, explanations.get(cid), risk_by_clause.get(cid))
    except Exception as exc:
        render_api_error(exc, title="Clauses could not be loaded")


elif current_view == "Risk Review":
    render_section_header(
        "Risk",
        "Risk Review",
        "Automated risk scoring and mitigation notes. Always verify flagged findings against the source clause.",
    )
    try:
        dashboard = get(f"queries/documents/{document_id}/risk-dashboard")
        risks = dashboard.get("clauses", [])
        if not risks:
            st.info("Risk results are not available yet. Clauses and summaries remain available in Summary & Clauses.")
            if status_value == "CLASSIFIED" and st.button("Run risk review", type="primary", key="risk_review_retry"):
                with st.spinner("Evaluating clause risks…"):
                    try:
                        post(f"commands/documents/{document_id}/score-risk")
                        st.session_state.stage_errors.pop(document_id, None)
                        st.rerun()
                    except Exception as exc:
                        st.session_state.stage_errors[document_id] = str(exc)
                        render_api_error(exc, title="Risk review could not be completed")
        else:
            score = dashboard.get("overall_risk_score")
            high_count = dashboard.get("high_risk_count", 0)
            medium_count = dashboard.get("medium_risk_count", 0)
            low_count = dashboard.get("low_risk_count", 0)
            metric1, metric2, metric3, metric4 = st.columns(4)
            metric1.metric("Overall score", f"{score}/100" if score is not None else "—")
            metric2.metric("High", high_count)
            metric3.metric("Medium", medium_count)
            metric4.metric("Low", low_count)
            st.caption("Risk scores are automated assessments. Review the clause and source text before acting.")

            level_filter = st.multiselect("Show severity", ["HIGH", "MEDIUM", "LOW"], default=["HIGH", "MEDIUM", "LOW"])
            order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
            for risk in sorted(risks, key=lambda item: order.get(item.get("risk_level", "LOW"), 3)):
                level = risk.get("risk_level", "LOW")
                if level not in level_filter:
                    continue
                score_value = float(risk.get("risk_score") or 0)
                score_pct = round(score_value * 100) if score_value <= 1 else round(score_value)
                title = risk.get("section_heading") or risk.get("clause_id", "Clause")
                with st.container(border=True):
                    title_col, level_col = st.columns([4, 1], vertical_alignment="center")
                    title_col.markdown(f"**{html.escape(title)}**")
                    level_col.markdown(f'<span class="pill pill-{level}">{html.escape(level)} · {score_pct}%</span>', unsafe_allow_html=True)
                    st.caption(f"{risk.get('risk_category', 'Uncategorized')} · {risk.get('flag_type', '').replace('_', ' ')} · {risk.get('clause_id', '')}")
                    st.markdown("**Why it was flagged**")
                    st.write(risk.get("risk_reason") or "No explanation was returned.")
                    if risk.get("suggested_mitigation"):
                        st.markdown("**Suggested mitigation**")
                        st.write(risk["suggested_mitigation"])
                    quote = risk.get("verbatim_text")
                    if quote:
                        with st.expander("Inspect source clause"):
                            render_source(quote, risk_level=level)
    except Exception as exc:
        render_api_error(exc, title="Risk results could not be loaded")


else:
    render_section_header(
        "Q&A",
        "Ask This Document",
        "Answers are generated from retrieved clauses. Check the cited clause and quote before relying on an answer.",
    )
    try:
        history = get(f"queries/documents/{document_id}/chat-history").get("messages", [])
    except Exception as exc:
        history = []
        render_api_error(exc, title="Chat history could not be loaded")

    for message in history:
        role = message.get("role", "user")
        with st.chat_message(role):
            st.markdown(message.get("content", ""))
            for citation in message.get("citations") or []:
                source_id = citation.get("clause_id", "Source unavailable")
                page = citation.get("page_number")
                if page is not None:
                    source_id += f" · Page {page}"
                st.markdown(
                    f'<div class="citation"><strong>{html.escape(source_id)}</strong><br>{html.escape(citation.get("quoted_text", ""))}</div>',
                    unsafe_allow_html=True,
                )

    try:
        questions = get(f"queries/documents/{document_id}/suggested-questions") or []
    except Exception:
        questions = []
    if not history and questions:
        st.markdown("**Suggested questions**")
        question_columns = st.columns(min(3, len(questions)))
        for index, question in enumerate(questions[:3]):
            if question_columns[index].button(question, key=f"suggested_{index}", width="stretch"):
                st.session_state.pending_question = question
                st.rerun()

    pending = st.session_state.pop("pending_question", None)
    user_question = st.chat_input("Ask about an obligation, date, payment, or clause…")
    question_to_send = pending or user_question
    if question_to_send:
        with st.chat_message("user"):
            st.markdown(question_to_send)
        with st.chat_message("assistant"):
            with st.spinner("Retrieving clauses and preparing a cited answer…"):
                try:
                    answer = post(
                        f"commands/documents/{document_id}/chat",
                        json_payload={"query": question_to_send, "top_k": 4},
                    )
                    st.markdown(answer.get("answer", ""))
                    for citation in answer.get("citations", []):
                        source_id = citation.get("clause_id", "Source unavailable")
                        page = citation.get("page_number")
                        if page is not None:
                            source_id += f" · Page {page}"
                        st.markdown(
                            f'<div class="citation"><strong>{html.escape(source_id)}</strong><br>{html.escape(citation.get("quoted_text", ""))}</div>',
                            unsafe_allow_html=True,
                        )
                    st.rerun()
                except Exception as exc:
                    render_api_error(exc, title="Answer could not be generated")
