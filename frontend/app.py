import html
from datetime import datetime

import requests
import streamlit as st


API_BASE_URL = "http://localhost:8000/api/v1"
ALLOWED_UPLOAD_TYPES = ["pdf", "png", "jpg", "jpeg"]
MAX_UPLOAD_MB = 10

st.set_page_config(
    page_title="LegalDoc AI | Document Review",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    :root { --ink: #1D2939; --body: #344054; --muted: #667085; --line: #D0D5DD; --paper: #F7F8FA; --navy: #18324B; --teal: #147D78; --white: #FFFFFF; }
    html, body, [class*="css"] { font-family: 'Aptos', 'Segoe UI', sans-serif; color: var(--ink); }
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] { background: var(--paper) !important; color: var(--ink) !important; }
    [data-testid="stHeader"], [data-testid="stToolbar"] { background: var(--paper) !important; color: var(--ink) !important; }
    section[data-testid="stSidebar"], section[data-testid="stSidebar"] > div { background: var(--white) !important; color: var(--ink) !important; border-right: 1px solid var(--line); }
    section[data-testid="stSidebar"] .block-container { padding-top: 1.2rem; }
    [data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] p, [data-testid="stWidgetLabel"], [data-testid="stWidgetLabel"] p, label, .stCaption, small { color: var(--body); }
    h1, h2, h3 { color: var(--navy) !important; letter-spacing: -0.02em; }
    h1, h2 { font-family: 'Georgia', serif; }
    [data-testid="stMetric"] { background: var(--white) !important; border: 1px solid var(--line); border-radius: 12px; padding: 1rem; }
    [data-testid="stMetricLabel"], [data-testid="stMetricValue"] { color: var(--ink) !important; }
    [data-testid="stFileUploader"] section { background: var(--white) !important; color: var(--body) !important; border: 1px dashed #98A2B3 !important; }
    [data-testid="stFileUploader"] section *, [data-testid="stFileUploader"] label, [data-testid="stFileUploader"] small { color: var(--body) !important; }
    [data-baseweb="select"] > div { background: var(--white) !important; color: var(--ink) !important; border-color: var(--line) !important; }
    [data-baseweb="select"] *, [role="listbox"] *, [role="option"] { color: var(--ink) !important; }
    [data-baseweb="input"] > div, [data-baseweb="textarea"] > div { background: var(--white) !important; border-color: var(--line) !important; }
    [data-baseweb="input"] input, [data-baseweb="textarea"] textarea { color: var(--ink) !important; -webkit-text-fill-color: var(--ink) !important; }
    [data-baseweb="input"] input::placeholder, [data-baseweb="textarea"] textarea::placeholder { color: var(--muted) !important; -webkit-text-fill-color: var(--muted) !important; }
    [data-testid="stRadio"] label, [data-testid="stRadio"] label p, [data-testid="stRadio"] [role="radiogroup"] { color: var(--body) !important; }
    [data-testid="stRadio"] input { accent-color: var(--teal) !important; }
    button[kind="primary"], [data-testid="stBaseButton-primary"] { background: var(--teal) !important; color: #FFFFFF !important; border: 1px solid var(--teal) !important; }
    button[kind="primary"] *, [data-testid="stBaseButton-primary"] * { color: #FFFFFF !important; }
    button[kind="secondary"], [data-testid="stBaseButton-secondary"] { background: var(--white) !important; color: var(--ink) !important; border: 1px solid var(--line) !important; }
    button[kind="secondary"] *, [data-testid="stBaseButton-secondary"] * { color: var(--ink) !important; }
    [data-testid="stAlert"] { background: #FFFFFF !important; color: var(--body) !important; border: 1px solid var(--line) !important; }
    [data-testid="stAlert"] [data-testid="stMarkdownContainer"] p { color: var(--body) !important; }
    [data-testid="stAlert"] [data-testid="stAlertContentSuccess"] { color: #166534 !important; }
    [data-testid="stAlert"] [data-testid="stAlertContentWarning"] { color: #854D0E !important; }
    [data-testid="stAlert"] [data-testid="stAlertContentError"] { color: #991B1B !important; }
    [data-testid="stDataFrame"] { background: var(--white) !important; }
    hr { border-color: var(--line) !important; }
    .brand { font-weight: 700; font-size: 1.25rem; color: var(--navy); }
    .brand-sub { font-size: .82rem; color: var(--muted); margin: .15rem 0 1rem; }
    .source-quote { background: #FFFFFF; border: 1px solid var(--line); border-left: 4px solid var(--teal); border-radius: 8px; padding: .9rem 1rem; color: #344054; font-family: 'Georgia', serif; line-height: 1.65; white-space: pre-wrap; }
    .document-summary { background: #FFFFFF; border: 1px solid var(--line); border-left: 4px solid var(--navy); border-radius: 10px; padding: 1.1rem 1.25rem; color: var(--ink); font-size: 1.05rem; line-height: 1.8; }
    .risk-HIGH { border-left-color: #B42318; }
    .risk-MEDIUM { border-left-color: #B54708; }
    .risk-LOW { border-left-color: #147D78; }
    .citation { background: #F2F6F8; border: 1px solid #D9E4E9; border-radius: 8px; padding: .8rem; margin: .4rem 0; font-size: .9rem; }
    .eyebrow { text-transform: uppercase; letter-spacing: .09em; color: var(--muted); font-size: .74rem; font-weight: 700; }
    .status-chip { display: inline-block; border-radius: 999px; padding: .25rem .65rem; background: #EAF2F7; color: var(--navy); font-size: .78rem; font-weight: 700; }
    </style>
    """,
    unsafe_allow_html=True,
)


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


def render_source(text: str, *, risk_level: str | None = None):
    risk_class = f" risk-{risk_level}" if risk_level in {"HIGH", "MEDIUM", "LOW"} else ""
    st.markdown(
        f'<div class="source-quote{risk_class}">{html.escape(text or "Source text unavailable.")}</div>',
        unsafe_allow_html=True,
    )


def render_summary_items(title: str, items: list):
    st.subheader(title)
    if not items:
        st.caption("No verified items were returned for this section.")
        return
    for item in items:
        if isinstance(item, dict):
            statement = item.get("statement") or ""
            location = item.get("source_location") or "Source location unavailable"
            proof = item.get("verbatim_proof") or ""
            st.write(statement)
            st.caption(location)
            if proof:
                render_source(proof)
        else:
            st.markdown(f"- {item}")


def render_api_error(error: Exception, *, title: str = "Request failed"):
    st.error(f"{title}: {error}")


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
if "review_view" not in st.session_state:
    st.session_state.review_view = "Overview"
if "pending_question" not in st.session_state:
    st.session_state.pending_question = None


with st.sidebar:
    st.markdown('<div class="brand">⚖ LegalDoc AI</div>', unsafe_allow_html=True)
    st.markdown('<div class="brand-sub">Document review and evidence workspace</div>', unsafe_allow_html=True)

    st.subheader("Add a document")
    uploaded_file = st.file_uploader(
        "PDF or image",
        type=ALLOWED_UPLOAD_TYPES,
        max_upload_size=MAX_UPLOAD_MB,
        help=f"PDF, PNG, or JPEG. Maximum size: {MAX_UPLOAD_MB} MB.",
    )
    if uploaded_file and st.button("Upload and process", type="primary", use_container_width=True):
        with st.spinner("Uploading document and starting processing…"):
            try:
                uploaded = post(
                    "commands/documents/upload",
                    files={"file": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type or "application/pdf")},
                )
                st.session_state.document_id = uploaded["document_id"]
                st.session_state.document_info = uploaded
                st.session_state.review_view = "Overview"
                st.success("Upload accepted. Processing continues in the background.")
                st.rerun()
            except Exception as exc:
                render_api_error(exc, title="Upload could not be started")

    st.divider()
    st.subheader("Recent documents")
    try:
        recent_documents = get("queries/documents?limit=50") or []
    except Exception as exc:
        recent_documents = []
        st.caption("Saved document list is unavailable from this API instance.")
        st.caption(str(exc))

    if recent_documents:
        document_ids = [item["document_id"] for item in recent_documents]
        current_id = st.session_state.document_id
        selected_index = document_ids.index(current_id) if current_id in document_ids else 0
        selected_id = st.selectbox(
            "Open a saved document",
            options=document_ids,
            index=selected_index,
            format_func=lambda value: next(
                (
                    f"{item['original_filename']} · {human_status(item.get('status'))}"
                    for item in recent_documents
                    if item["document_id"] == value
                ),
                value,
            ),
            label_visibility="collapsed",
        )
        if selected_id != st.session_state.document_id:
            st.session_state.document_id = selected_id
            st.session_state.document_info = next(
                item for item in recent_documents if item["document_id"] == selected_id
            )
            st.session_state.review_view = "Overview"
            st.rerun()
    elif st.session_state.document_id:
        info = st.session_state.document_info or {}
        st.caption(info.get("original_filename", "Current session document"))
    else:
        st.caption("Uploaded documents will appear here.")

    if st.session_state.document_id and st.button("Back to document library", use_container_width=True):
        st.session_state.document_id = None
        st.session_state.document_info = None
        st.session_state.review_view = "Overview"
        st.rerun()

    st.divider()
    st.caption("Automated analysis is informational and is not legal advice. Verify important findings against the source document.")


st.title("Document review")
st.caption("Understand the document, inspect its clauses, and verify every finding against source text.")

if not st.session_state.document_id:
    st.subheader("Your documents")
    if recent_documents:
        st.dataframe(
            [
                {
                    "Document": item.get("original_filename", "Untitled document"),
                    "Status": human_status(item.get("status")),
                    "Uploaded": format_date(item.get("created_at")),
                    "Size": format_size(item.get("file_size")),
                }
                for item in recent_documents
            ],
            use_container_width=True,
            hide_index=True,
        )
        st.info("Choose a document in the left panel to open its review workspace.")
    else:
        st.info("Upload a PDF or image from the left panel to begin a review.")
        st.markdown("**Review workflow**  ·  Upload → Process → Inspect clauses and risk → Ask evidence-backed questions")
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
header_left, header_right = st.columns([4, 1])
with header_left:
    st.markdown('<div class="eyebrow">Active document</div>', unsafe_allow_html=True)
    st.header(filename)
    st.caption(f"{format_size((st.session_state.document_info or {}).get('file_size'))}  ·  Added {format_date(document.get('created_at'))}  ·  ID {document_id}")
with header_right:
    st.markdown(f'<div class="status-chip">{html.escape(human_status(status_value))}</div>', unsafe_allow_html=True)
    if st.button("Refresh status", use_container_width=True):
        st.rerun()


job_status = pipeline.get("job_status")
failed_shards = int(pipeline.get("failed_shards") or 0)
if pipeline.get("is_complete") or status_value == "EXPLAINED":
    st.success("Analysis is complete. Review the findings below and verify them against source text.")
elif pipeline.get("is_failed") or failed_shards:
    failure = pipeline.get("job_error_message") or pipeline.get("error_message")
    st.error("Processing needs attention." + (f" Details: {failure}" if failure else " The worker reported a failed page shard."))
elif status_value in {"UPLOADED", "QUEUED", "PROCESSING", "OCR_COMPLETE"} or job_status in {"queued", "sharded"}:
    stage = pipeline.get("stage") or human_status(status_value)
    shard_count = pipeline.get("total_shards")
    shard_done = pipeline.get("completed_shards")
    detail = f" · {shard_done or 0} of {shard_count} page groups complete" if shard_count else ""
    st.info(f"Processing is in progress: **{stage}**{detail}. Refresh this page to check for updates.")
elif status_value != "EXPLAINED":
    st.warning(f"Analysis is partially complete at **{human_status(status_value)}**. Completed results remain available below.")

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
    action = ("Generate clause explanations", f"commands/documents/{document_id}/explain")

if action:
    with st.container(border=True):
        st.markdown(f"**Next available step:** {action[0]}")
        st.caption("This runs only the next analysis step. If it fails, earlier results stay available.")
        if st.button(action[0], type="primary", key=f"run_{status_value}"):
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
views = ["Overview", "Clauses", "Risk review", "Ask this document"]
current_view = st.radio(
    "Review sections",
    views,
    horizontal=True,
    key="review_view",
    label_visibility="collapsed",
)


if current_view == "Overview":
    m1, m2, m3 = st.columns(3)
    m1.metric("Processing status", human_status(status_value))
    m2.metric("Pages", pipeline.get("page_count") if pipeline.get("page_count") is not None else "—")
    m3.metric("Clauses found", pipeline.get("clause_count", 0))

    st.subheader("What this document is about")
    cached_summary = st.session_state.summary_cache.get(document_id)
    summary_ready = bool(pipeline.get("clause_count")) and status_value in {"CLAUSES_SEGMENTED", "CLASSIFIED", "RISK_SCORED", "EXPLAINED"}
    if not cached_summary and summary_ready and document_id not in st.session_state.summary_attempted:
        st.session_state.summary_attempted.add(document_id)
        with st.spinner("Preparing a full document summary from its extracted clauses…"):
            try:
                cached_summary = get(f"queries/documents/{document_id}/summary")
                st.session_state.summary_cache[document_id] = cached_summary
            except Exception as exc:
                render_api_error(exc, title="Summary is unavailable")
    if not cached_summary:
        st.info("The full summary will appear here when document extraction and clause segmentation finish.")
        if st.button("Retry full summary", type="primary", disabled=not summary_ready):
            st.session_state.summary_cache.pop(document_id, None)
            st.session_state.summary_attempted.discard(document_id)
            st.rerun()
    else:
        for warning in cached_summary.get("summary_warnings", []):
            st.warning(warning)
        st.markdown(f"### {html.escape(cached_summary.get('title') or filename)}")
        st.caption(f"{cached_summary.get('document_type') or 'Document'} · {cached_summary.get('total_clauses', 0)} clauses")
        summary_text = " ".join((cached_summary.get("executive_summary") or "No executive overview was returned.").split())
        st.markdown(f'<div class="document-summary">{html.escape(summary_text)}</div>', unsafe_allow_html=True)
        with st.expander("Key points and source quotes"):
            left, right = st.columns(2)
            with left:
                render_summary_items("Key points", cached_summary.get("key_points", []))
                render_summary_items("Dates and fees", cached_summary.get("important_dates_fees", []))
            with right:
                render_summary_items("Obligations", cached_summary.get("user_obligations", []))
                render_summary_items("Rights", cached_summary.get("user_rights", []))
        if st.button("Refresh summary"):
            st.session_state.summary_cache.pop(document_id, None)
            st.rerun()

    # Keep the main review in one continuous flow: document summary, then
    # categorized clauses with the complete source wording and page citation.
    st.divider()
    st.subheader("Clauses in this document")
    try:
        clause_response = get(f"queries/documents/{document_id}/clauses?limit=500")
        clauses = clause_response.get("clauses", [])
        class_response = get(f"queries/documents/{document_id}/classifications")
        classifications = {item["clause_id"]: item.get("category", "OTHER") for item in class_response.get("classifications", [])}
        explanation_response = get(f"queries/documents/{document_id}/explanations")
        explanations = {item["clause_id"]: item for item in explanation_response}
        if not clauses:
            st.info("Clauses will appear here after segmentation completes.")
        else:
            by_category = {}
            for clause in clauses:
                category = classifications.get(clause["clause_id"], "Unclassified")
                by_category.setdefault(category, []).append(clause)
            for category, category_clauses in by_category.items():
                st.markdown(f"### {human_status(category)}")
                for clause in category_clauses:
                    clause_id = clause["clause_id"]
                    heading = clause.get("heading") or f"Clause {clause.get('order_index', '—')}"
                    page_start, page_end = clause.get("page_start"), clause.get("page_end")
                    page_label = (f"Page {page_start}" if page_start == page_end else f"Pages {page_start}–{page_end}") if page_start else "Page unavailable"
                    st.markdown(f"#### {heading}")
                    st.caption(f"{page_label} · {human_status(category)}")
                    render_source(clause.get("text", ""))
                    explanation = explanations.get(clause_id)
                    st.markdown("**Plain-language clause summary**")
                    if explanation:
                        st.write(explanation.get("plain_summary", "Summary unavailable."))
                        if not explanation.get("is_grounded") or float(explanation.get("confidence") or 0) < 0.65:
                            st.warning("This explanation has limited grounding confidence. Use the source clause as the authority.")
                    else:
                        st.caption("Clause summary is not available yet. Complete risk review and explanation generation.")
    except Exception as exc:
        render_api_error(exc, title="Clauses could not be loaded")


elif current_view == "Clauses":
    st.subheader("Clause review")
    try:
        clause_response = get(f"queries/documents/{document_id}/clauses?limit=500")
        clauses = clause_response.get("clauses", [])
        class_response = get(f"queries/documents/{document_id}/classifications")
        classifications = {item["clause_id"]: item.get("category", "OTHER") for item in class_response.get("classifications", [])}
        explanation_response = get(f"queries/documents/{document_id}/explanations")
        explanations = {item["clause_id"]: item for item in explanation_response}

        if not clauses:
            st.info("No clauses are available yet. Check the processing status above.")
        else:
            categories = sorted({classifications.get(item["clause_id"], "Unclassified") for item in clauses})
            f1, f2 = st.columns([2, 1])
            with f1:
                clause_query = st.text_input("Find text in clauses", placeholder="Search for termination, payment, notice…")
            with f2:
                selected_category = st.selectbox("Category", ["All categories", *categories])
            visible = []
            for clause in clauses:
                category = classifications.get(clause["clause_id"], "Unclassified")
                matches_query = not clause_query or clause_query.casefold() in (clause.get("text", "") + " " + (clause.get("heading") or "")).casefold()
                matches_category = selected_category == "All categories" or category == selected_category
                if matches_query and matches_category:
                    visible.append((clause, category))
            st.caption(f"Showing {len(visible)} of {clause_response.get('total', len(clauses))} clauses")
            if visible and not explanations and status_value == "RISK_SCORED":
                st.info("Clause summaries have not been generated for this document yet.")
                if st.button("Generate summaries for these clauses", type="primary", key="generate_clause_summaries"):
                    with st.spinner("Writing source-grounded summaries for each clause…"):
                        try:
                            post(f"commands/documents/{document_id}/explain")
                            st.session_state.stage_errors.pop(document_id, None)
                            st.rerun()
                        except Exception as exc:
                            st.session_state.stage_errors[document_id] = str(exc)
                            render_api_error(exc, title="Clause summaries could not be generated")

            # Keep source order inside category sections so related legal terms
            # are reviewed together without losing their position in the source.
            by_category = {}
            for clause, category in visible:
                by_category.setdefault(category, []).append(clause)
            for category, category_clauses in by_category.items():
                st.markdown(f"### {human_status(category)}")
                for clause in category_clauses:
                    clause_id = clause["clause_id"]
                    span = clause.get("source_text_span") or {}
                    heading = clause.get("heading") or f"Clause {clause.get('order_index', '—')}"
                    st.markdown(f"#### {heading}")
                    page_start, page_end = clause.get("page_start"), clause.get("page_end")
                    page_label = (f"Page {page_start}" if page_start == page_end else f"Pages {page_start}–{page_end}") if page_start else "Page unavailable"
                    st.caption(f"{page_label} · Type: {human_status(category)}")
                    render_source(clause.get("text", ""))
                    explanation = explanations.get(clause_id)
                    st.markdown("**Plain-language clause summary**")
                    if explanation:
                        st.write(explanation.get("plain_summary", "Summary unavailable."))
                        if not explanation.get("is_grounded") or float(explanation.get("confidence") or 0) < 0.65:
                            st.warning("This explanation has limited grounding confidence. Use the source clause as the authority.")
                    else:
                        st.caption("No saved summary is available for this clause yet.")
    except Exception as exc:
        render_api_error(exc, title="Clauses could not be loaded")


elif current_view == "Risk review":
    st.subheader("Risk review")
    try:
        dashboard = get(f"queries/documents/{document_id}/risk-dashboard")
        risks = dashboard.get("clauses", [])
        if not risks:
            st.info("Risk results are not available yet. The source clauses remain accessible in Clause review.")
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
                    title_col, level_col = st.columns([4, 1])
                    title_col.write(title)
                    level_col.markdown(f"**{level} · {score_pct}%**")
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
    st.subheader("Ask this document")
    st.caption("Answers are generated from retrieved clauses. Check the cited clause and quote before relying on an answer.")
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
            if question_columns[index].button(question, key=f"suggested_{index}", use_container_width=True):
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
