"""
ResolveAI customer support frontend — Streamlit.

Modern chat UI with custom CSS, message bubbles, sidebar navigation,
and role-based views (customer / staff / admin).

Talks to the FastAPI backend over HTTP. Auth is cookie-based
(resolveai_customer / resolveai_staff), kept in a requests.Session.

Run locally:
    BACKEND_URL=http://localhost:8000 streamlit run frontend/app.py
"""
from __future__ import annotations

import os
import time
from datetime import datetime
from typing import Optional

import requests
import streamlit as st

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000").rstrip("/")

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="ResolveAI Support",
    page_icon="💬",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Custom CSS — modern chat UI
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
    /* Hide Streamlit chrome */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    .stDeployButton {visibility: hidden;}

    /* App background */
    .stApp {
        background: #f7f9fc;
    }

    /* Sidebar styling */
    [data-testid="stSidebar"] {
        background: #ffffff;
        border-right: 1px solid #e5e7eb;
    }
    [data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 {
        color: #111827;
    }

    /* Chat message bubbles */
    .chat-container {
        display: flex;
        flex-direction: column;
        gap: 10px;
        padding: 20px;
        max-height: 60vh;
        overflow-y: auto;
    }
    .msg {
        display: flex;
        align-items: flex-end;
        gap: 10px;
        max-width: 80%;
        animation: fadeIn 0.2s ease-out;
    }
    @keyframes fadeIn {
        from {opacity: 0; transform: translateY(5px);}
        to {opacity: 1; transform: translateY(0);}
    }
    .msg.user {
        flex-direction: row-reverse;
        margin-left: auto;
    }
    .msg.assistant {
        margin-right: auto;
    }
    .msg .avatar {
        width: 32px;
        height: 32px;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 18px;
        flex-shrink: 0;
    }
    .msg.user .avatar {
        background: #2563eb;
        color: #fff;
    }
    .msg.assistant .avatar {
        background: #e5e7eb;
        color: #374151;
    }
    .msg .bubble {
        padding: 10px 14px;
        border-radius: 16px;
        font-size: 14px;
        line-height: 1.5;
        white-space: pre-wrap;
    }
    .msg.user .bubble {
        background: #2563eb;
        color: #fff;
        border-bottom-right-radius: 4px;
    }
    .msg.assistant .bubble {
        background: #ffffff;
        color: #111827;
        border: 1px solid #e5e7eb;
        border-bottom-left-radius: 4px;
        box-shadow: 0 1px 2px rgba(0,0,0,0.04);
    }
    .msg .meta {
        font-size: 11px;
        color: #6b7280;
        margin-top: 4px;
        margin-left: 2px;
    }
    .msg.user .meta {
        margin-left: 0;
        margin-right: 2px;
        text-align: right;
    }

    /* Sources / escalation cards */
    .info-card {
        background: #f3f4f6;
        border: 1px solid #e5e7eb;
        border-radius: 8px;
        padding: 10px 12px;
        margin-top: 8px;
        font-size: 13px;
        color: #374151;
    }
    .info-card b {
        color: #111827;
    }

    /* Input area */
    .stChatInput {
        position: sticky;
        bottom: 0;
        background: #f7f9fc;
        padding-top: 10px;
    }

    /* Status badge */
    .badge {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 10px;
        font-size: 11px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }
    .badge.ok {background: #dcfce7; color: #166534;}
    .badge.warn {background: #fef3c7; color: #92400e;}
    .badge.err {background: #fee2e2; color: #991b1b;}

    /* Login card */
    .login-card {
        max-width: 400px;
        margin: 60px auto;
        padding: 32px;
        background: #ffffff;
        border: 1px solid #e5e7eb;
        border-radius: 12px;
        box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05);
    }
    .login-card h1 {
        margin: 0 0 8px 0;
        color: #111827;
        font-size: 24px;
    }
    .login-card p {
        color: #6b7280;
        margin: 0 0 24px 0;
        font-size: 14px;
    }

    /* Empty state */
    .empty-state {
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        height: 40vh;
        color: #6b7280;
        text-align: center;
    }
    .empty-state .icon {
        font-size: 48px;
        margin-bottom: 16px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------------------------------------------------------------------
# HTTP session (persists cookies across reruns)
# ---------------------------------------------------------------------------
if "http" not in st.session_state:
    st.session_state.http = requests.Session()
if "auth" not in st.session_state:
    st.session_state.auth = None  # "customer" | "staff" | None
if "identity" not in st.session_state:
    st.session_state.identity = None
if "conversation_id" not in st.session_state:
    st.session_state.conversation_id = None
if "messages" not in st.session_state:
    st.session_state.messages = []
if "conversations" not in st.session_state:
    st.session_state.conversations = []
if "show_sources" not in st.session_state:
    st.session_state.show_sources = True

http: requests.Session = st.session_state.http


def api(path: str, method: str = "GET", **kwargs):
    url = f"{BACKEND_URL}{path}"
    headers = kwargs.pop("headers", {}) or {}
    headers["X-Requested-With"] = "resolveai"
    try:
        resp = http.request(method, url, timeout=30, headers=headers, **kwargs)
    except requests.RequestException as exc:
        raise RuntimeError(f"Backend unreachable at {BACKEND_URL}: {exc}") from exc
    return resp


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def logout():
    st.session_state.auth = None
    st.session_state.identity = None
    st.session_state.conversation_id = None
    st.session_state.messages = []
    st.session_state.conversations = []
    st.session_state.http = requests.Session()


def customer_login(email: str, secret: str):
    resp = api("/auth/customer/verify", "POST", json={"email": email, "secret": secret})
    if resp.status_code != 200:
        raise RuntimeError(resp.json().get("detail", "Login failed"))
    data = resp.json()
    st.session_state.auth = "customer"
    st.session_state.identity = {
        "id": data["customer_id"],
        "display_name": data["display_name"],
        "email": email,
    }


def staff_login(email: str, password: str):
    resp = api("/auth/staff/login", "POST", json={"email": email, "password": password})
    if resp.status_code != 200:
        raise RuntimeError(resp.json().get("detail", "Login failed"))
    data = resp.json()
    st.session_state.auth = "staff"
    st.session_state.identity = {
        "id": data["staff_id"],
        "display_name": data["display_name"],
        "role": data["role"],
        "email": email,
    }


# ---------------------------------------------------------------------------
# Customer API
# ---------------------------------------------------------------------------
def list_conversations():
    resp = api("/conversations")
    if resp.status_code != 200:
        return []
    return resp.json()


def create_conversation():
    resp = api("/conversations", "POST")
    if resp.status_code not in (200, 201):
        raise RuntimeError(resp.json().get("detail", "Failed to create conversation"))
    return resp.json()


def send_message(conversation_id: str, content: str):
    resp = api(
        f"/conversations/{conversation_id}/messages",
        "POST",
        json={"content": content},
    )
    if resp.status_code != 202:
        raise RuntimeError(resp.json().get("detail", "Failed to send message"))
    return resp.json()


def fetch_messages(conversation_id: str, limit: int = 50):
    resp = api(f"/conversations/{conversation_id}/messages", params={"limit": limit})
    if resp.status_code != 200:
        return []
    return resp.json()


# ---------------------------------------------------------------------------
# Staff API
# ---------------------------------------------------------------------------
def list_escalations(status: str = "queued"):
    resp = api("/staff/escalations", params={"status": status})
    if resp.status_code != 200:
        return []
    return resp.json()


def claim_escalation(escalation_id: str):
    resp = api(f"/staff/escalations/{escalation_id}/claim", "POST")
    if resp.status_code != 200:
        raise RuntimeError(resp.json().get("detail", "Failed to claim"))
    return resp.json()


def resolve_escalation(escalation_id: str):
    resp = api(f"/staff/escalations/{escalation_id}/resolve", "POST")
    if resp.status_code != 200:
        raise RuntimeError(resp.json().get("detail", "Failed to resolve"))
    return resp.json()


def staff_reply(conversation_id: str, content: str):
    resp = api(
        f"/staff/conversations/{conversation_id}/reply",
        "POST",
        json={"content": content},
    )
    if resp.status_code != 200:
        raise RuntimeError(resp.json().get("detail", "Failed to post reply"))
    return resp.json()


# ---------------------------------------------------------------------------
# Knowledge Base API
# ---------------------------------------------------------------------------
def list_kb_documents():
    resp = api("/kb/documents")
    if resp.status_code != 200:
        return []
    return resp.json()


def upload_kb_document(title: str, doc_type: str, file) -> dict:
    files = {"file": (file.name, file.getvalue(), file.type)}
    data = {"title": title, "doc_type": doc_type}
    resp = api("/kb/documents", "POST", data=data, files=files)
    if resp.status_code not in (200, 201, 202):
        raise RuntimeError(resp.json().get("detail", "Failed to upload document"))
    return resp.json()


# ---------------------------------------------------------------------------
# Admin API
# ---------------------------------------------------------------------------
def metrics_summary():
    resp = api("/admin/metrics/summary")
    if resp.status_code != 200:
        return {}
    return resp.json()


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------
def fmt_dt(value) -> str:
    """Friendly 'Mon DD, HH:MM AM' label from an ISO timestamp."""
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.strftime("%b %d, %I:%M %p")
    except Exception:
        return str(value)[:16]


def fmt_pct(value) -> str:
    try:
        return f"{float(value) * 100:.0f}%"
    except Exception:
        return "—"


def render_message(role: str, content: str, ts: str = "", sources: list = None, escalation: dict = None):
    if role == "customer":
        avatar, bubble_class = "👤", "user"
    elif role == "staff":
        avatar, bubble_class = "🧑‍💼", "assistant"
    else:
        avatar, bubble_class = "🤖", "assistant"
    st.markdown(
        f"""
        <div class="msg {bubble_class}">
            <div class="avatar">{avatar}</div>
            <div>
                <div class="bubble">{content}</div>
                <div class="meta">{ts}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if sources and st.session_state.show_sources:
        with st.expander("📚 Sources", expanded=False):
            for s in sources:
                st.markdown(
                    f"<div class='info-card'><b>{s.get('title','Source')}</b>: "
                    f"{s.get('excerpt','')[:200]}...</div>",
                    unsafe_allow_html=True,
                )
    if escalation:
        st.markdown(
            f"<div class='info-card'><b>🚨 Escalated:</b> "
            f"{escalation.get('reason','Escalated to support')}</div>",
            unsafe_allow_html=True,
        )


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 💬 ResolveAI")
    st.caption("AI Customer Support")

    if st.session_state.auth is None:
        st.write("---")
        st.write("Please sign in to continue.")
    else:
        ident = st.session_state.identity
        st.write(f"**{ident['display_name']}**")
        st.caption(f"{st.session_state.auth} • {ident.get('role','')}")
        st.write("---")

        st.write("---")
        if st.button("Sign out", use_container_width=True):
            logout()
            st.rerun()

# ---------------------------------------------------------------------------
# Login view
# ---------------------------------------------------------------------------
if st.session_state.auth is None:
    st.markdown(
        """
        <div class="login-card">
            <h1>💬 ResolveAI</h1>
            <p>AI-powered customer support. Sign in to continue.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    tab_customer, tab_staff = st.tabs(["Customer", "Staff Agent"])

    with tab_customer:
        st.write("**Customer login** — email + verification secret")
        c_email = st.text_input("Email", value="alice@example.com", key="c_email")
        c_secret = st.text_input("Secret", value="ALICE123", type="password", key="c_secret")
        if st.button("Verify customer", key="c_login", use_container_width=True, type="primary"):
            try:
                customer_login(c_email, c_secret)
                st.session_state.conversations = list_conversations()
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
        st.caption("Demo: alice@example.com / ALICE123 · bob@example.com / BOB456")

    with tab_staff:
        st.write("**Staff login** — email + password")
        s_email = st.text_input("Email", value="agent@resolveai.demo", key="s_email")
        s_password = st.text_input("Password", value="staffpass", type="password", key="s_pass")
        if st.button("Login staff", key="s_login", use_container_width=True, type="primary"):
            try:
                staff_login(s_email, s_password)
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
        st.caption("Demo: agent@resolveai.demo / staffpass · admin@resolveai.demo / adminpass")

    st.stop()

# ---------------------------------------------------------------------------
# Header bar (logged in)
# ---------------------------------------------------------------------------
ident = st.session_state.identity
h1, h2, h3 = st.columns([6, 1, 1])
with h1:
    role_txt = f" · {ident.get('role','agent')}" if st.session_state.auth == "staff" else ""
    st.markdown(f"### {ident['display_name']} ({st.session_state.auth}){role_txt}")
with h3:
    if st.button("Sign out", key="logout_top"):
        logout()
        st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# Customer chat view
# ---------------------------------------------------------------------------
if st.session_state.auth == "customer":
    st.markdown("#### Conversations")

    cbtn1, cbtn2 = st.columns([1, 1])
    with cbtn1:
        if st.button("+ New Chat", key="btn_new_chat", type="primary", use_container_width=True):
            new_conv = create_conversation()
            st.session_state.conversation_id = new_conv["id"]
            st.session_state.messages = []
    with cbtn2:
        if st.button("🔄 Refresh", key="btn_refresh", use_container_width=True):
            st.rerun()

    st.divider()

    # Load conversations and dedupe by id
    seen = set()
    convs = []
    for c in list_conversations():
        if c["id"] not in seen:
            seen.add(c["id"])
            convs.append(c)

    if not convs:
        st.info("No conversations yet. Click '+ New Chat' to start.")
        st.stop()

    # Default to the most recent conversation only when nothing is selected.
    # Never override an explicitly-selected (e.g. just-created) conversation.
    if not st.session_state.conversation_id:
        st.session_state.conversation_id = convs[0]["id"]

    # Conversation switch buttons — integer keys can never collide
    cols = st.columns(3)
    for i, c in enumerate(convs):
        cid = c["id"]
        created = c.get("created_at", "")
        try:
            dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
            date_str = dt.strftime("%b %d, %I:%M %p")
        except Exception:
            date_str = created[:16] if created else "Unknown"
        label = f"{date_str} · {c.get('status','open')}"
        is_active = (cid == st.session_state.conversation_id)
        with cols[i % 3]:
            if st.button(
                ("● " if is_active else "") + label,
                key=f"conv_btn_{i}",
                use_container_width=True,
                type="primary" if is_active else "secondary",
            ):
                st.session_state.conversation_id = cid
                st.session_state.messages = []

    st.divider()

    conv_id = st.session_state.conversation_id
    st.session_state.messages = fetch_messages(conv_id)

    # Render chat history
    st.markdown('<div class="chat-container">', unsafe_allow_html=True)
    for m in st.session_state.messages:
        render_message(
            role=m["role"],
            content=m["content"],
            ts=fmt_dt(m.get("created_at")),
            sources=m.get("sources"),
            escalation=m.get("escalation"),
        )
    st.markdown('</div>', unsafe_allow_html=True)

    # Chat input
    user_input = st.chat_input("Type a message…", key="chat_input")
    if user_input:
        try:
            send_message(conv_id, user_input)
            time.sleep(2)
            st.session_state.messages = fetch_messages(conv_id)
            st.rerun()
        except Exception as exc:
            st.error(str(exc))

# ---------------------------------------------------------------------------
# Staff console view
# ---------------------------------------------------------------------------
elif st.session_state.auth == "staff":
    role = ident.get("role", "agent")
    st.markdown(f"#### Staff Console — {role.title()}")

    tab_queue, tab_kb = st.tabs(["Support Cases", "Knowledge Base"])

    with tab_queue:
        status = st.selectbox(
            "Show cases",
            ["all", "queued", "claimed", "resolved"],
            key="esc_status",
            help="Filter support cases by status",
        )
        escalations = list_escalations(status)
        if not escalations:
            st.info("No support cases in this view.")

        for esc in escalations:
            pkg = esc.get("handoff_package") or {}
            esc_id = str(esc.get("id"))
            summary = pkg.get("issue_summary") or esc.get("reason") or "Support case"
            email = esc.get("customer_email") or pkg.get("customer_email") or "Unknown customer"
            priority = str(esc.get("priority", "normal")).title()
            cstatus = str(esc.get("status", "")).title()
            conv_id = pkg.get("conversation_id")

            with st.container(border=True):
                st.markdown(f"#### {summary}")
                st.caption(
                    f"👤 {email} · Priority {priority} · Status {cstatus} · "
                    f"Opened {fmt_dt(esc.get('created_at'))}"
                )

                m1, m2, m3 = st.columns(3)
                m1.metric("Contacts", pkg.get("contact_count", "—"))
                m2.metric("Progress", fmt_pct(pkg.get("progress_score")))
                m3.metric("Risk", fmt_pct(pkg.get("risk_score")))

                reason = pkg.get("escalate_reason") or esc.get("reason")
                if reason:
                    st.markdown(f"**Why escalated:** {reason}")

                history = pkg.get("conversation_history") or []
                with st.expander(f"💬 What the customer said ({len(history)} messages)", expanded=False):
                    if not history:
                        st.caption("No conversation transcript available.")
                    for turn in history:
                        who = "👤 Customer" if turn.get("role") == "customer" else "🤖 AI"
                        st.markdown(f"**{who}:** {turn.get('content','')}")

                nxt = pkg.get("recommended_next_step")
                if nxt:
                    st.info(f"**Recommended next step:** {nxt}")

                status_now = esc.get("status")
                if status_now == "resolved":
                    st.success("✅ This case is resolved.")
                elif status_now == "queued":
                    if st.button("✅ Claim this case", key=f"claim_{esc_id}", type="primary"):
                        try:
                            claim_escalation(esc_id)
                            st.success("Case claimed. The customer has been notified.")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))
                elif status_now == "claimed":
                    if conv_id:
                        reply = st.text_area(
                            "Reply to customer",
                            key=f"reply_{esc_id}",
                            height=80,
                            placeholder="Type your reply…",
                        )
                        if st.button(
                            "📨 Send reply",
                            key=f"send_{esc_id}",
                            type="primary",
                            disabled=not reply.strip(),
                        ):
                            try:
                                staff_reply(conv_id, reply)
                                st.success("Reply sent to the customer.")
                                st.rerun()
                            except Exception as exc:
                                st.error(str(exc))
                    else:
                        st.caption(
                            "This case isn't linked to a live chat, so there's no one "
                            "to reply to — you can still resolve it."
                        )
                    if st.button("🏁 Resolve case", key=f"resolve_{esc_id}"):
                        try:
                            resolve_escalation(esc_id)
                            st.success("Case resolved and closed.")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

    with tab_kb:
        st.write("Knowledge base documents.")
        kb_docs = list_kb_documents()
        if not kb_docs:
            st.info("No knowledge base documents yet.")
        else:
            for doc in kb_docs:
                with st.expander(f"📄 {doc['title']}", expanded=False):
                    st.caption(
                        f"Type: {str(doc.get('doc_type','unknown')).title()} · "
                        f"Status: {str(doc.get('status','')).title()} · "
                        f"Added {fmt_dt(doc.get('created_at'))}"
                    )

        st.divider()
        st.write("Upload a new document to the knowledge base.")
        kb_title = st.text_input("Title", key="kb_title")
        kb_type = st.selectbox(
            "Document type",
            ["manual", "faq", "policy", "other"],
            key="kb_type",
        )
        kb_file = st.file_uploader("Choose a file", type=["txt", "md", "pdf"], key="kb_file")
        if st.button("Upload document", key="kb_upload") and kb_title and kb_file:
            try:
                result = upload_kb_document(kb_title, kb_type, kb_file)
                st.success(f"Document uploaded: {result.get('message','')}")
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

# ---------------------------------------------------------------------------
# Admin metrics
# ---------------------------------------------------------------------------
if ident.get("role") in ("admin", "supervisor"):
    st.divider()
    st.markdown("#### Admin Metrics")
    m = metrics_summary()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Conversations today", m.get("conversations_today", 0))
    c2.metric("Escalations open", m.get("escalations_open", 0))
    c3.metric("False-action rate", f"{m.get('false_action_rate', 0)*100:.0f}%")
    c4.metric("Issue match precision", f"{m.get('issue_match_precision', 0)*100:.0f}%")
    st.caption("Eval benchmarks from SPEC section 18")
