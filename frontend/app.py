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
def render_message(role: str, content: str, ts: str = "", sources: list = None, escalation: dict = None):
    avatar = "👤" if role == "customer" else "🤖"
    bubble_class = "user" if role == "customer" else "assistant"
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

        if st.session_state.auth == "customer":
            st.markdown("#### Conversations")
            convs = st.session_state.conversations
            if not convs:
                st.info("No conversations yet.")
            else:
                for c in convs:
                    label = f"{c['id'][:8]} · {c.get('status','open')}"
                    if st.button(label, key=f"conv_{c['id']}", use_container_width=True):
                        st.session_state.conversation_id = c["id"]
                        st.session_state.messages = fetch_messages(c["id"])
                        st.rerun()
            if st.button("+ New conversation", use_container_width=True, type="primary"):
                new_conv = create_conversation()
                st.session_state.conversation_id = new_conv["id"]
                st.session_state.messages = []
                st.session_state.conversations = list_conversations()
                st.rerun()

        elif st.session_state.auth == "staff":
            st.markdown("#### Escalation Queue")
            esc_status = st.selectbox("Status", ["queued", "claimed", "all", "resolved"], key="sidebar_esc_status")
            if st.button("Refresh", key="refresh_esc"):
                st.rerun()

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

    # Refresh conversation list
    fresh_convs = list_conversations()
    st.session_state.conversations = fresh_convs

    # New chat button (top right)
    nb1, nb2 = st.columns([6, 1])
    with nb2:
        if st.button("+ New Chat", key="new_conv", type="primary", use_container_width=True):
            new_conv = create_conversation()
            st.session_state.conversation_id = new_conv["id"]
            st.session_state.messages = []
            st.session_state.conversations = list_conversations()
            st.rerun()

    st.write("")

    # Conversation list as buttons (more reliable than selectbox)
    conv_options = {}
    for c in fresh_convs:
        cid = c["id"]
        created = c.get("created_at", "")
        try:
            dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
            date_str = dt.strftime("%b %d, %I:%M %p")
        except Exception:
            date_str = created[:16] if created else "Unknown"
        label = f"{date_str} · {c.get('status','open')}"
        conv_options[cid] = label

    if conv_options:
        # Deduplicate by conversation ID (keep first occurrence)
        seen = set()
        unique_convs = []
        for cid, label in conv_options.items():
            if cid not in seen:
                seen.add(cid)
                unique_convs.append((cid, label))
        conv_options = dict(unique_convs)

        # Ensure current conversation is valid
        current = st.session_state.conversation_id
        if current not in conv_options:
            current = list(conv_options.keys())[0]
            st.session_state.conversation_id = current

        # Show conversation buttons in a grid
        cols = st.columns(3)
        for i, (cid, label) in enumerate(conv_options.items()):
            with cols[i % 3]:
                is_active = (cid == st.session_state.conversation_id)
                btn_type = "primary" if is_active else "secondary"
                safe_key = f"conv_{cid.replace('-', '_')}"
                if st.button(label, key=safe_key, use_container_width=True, type=btn_type):
                    if cid != st.session_state.conversation_id:
                        st.session_state.conversation_id = cid
                        st.session_state.messages = fetch_messages(cid)
                        st.rerun()
    else:
        st.info("No conversations yet. Click '+ New Chat' to start.")

    st.divider()

    conv_id = st.session_state.conversation_id
    if not conv_id:
        st.markdown(
            """
            <div class="empty-state">
                <div class="icon">💬</div>
                <div>Click '+ New Chat' to start a conversation.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.stop()

    # Always load messages for the current conversation
    st.session_state.messages = fetch_messages(conv_id)

    # Render chat history
    st.markdown('<div class="chat-container">', unsafe_allow_html=True)
    for m in st.session_state.messages:
        render_message(
            role=m["role"],
            content=m["content"],
            ts=m.get("created_at",""),
            sources=m.get("sources"),
            escalation=m.get("escalation"),
        )
    st.markdown('</div>', unsafe_allow_html=True)

    # Chat input (no blocking poll — user refreshes to see reply)
    user_input = st.chat_input("Type a message…", key="chat_input")
    if user_input:
        st.session_state.messages.append({
            "role": "customer",
            "content": user_input,
            "created_at": time.strftime("%H:%M"),
        })
        try:
            send_message(conv_id, user_input)
            # Fetch once after short delay for assistant reply
            time.sleep(2)
            st.session_state.messages = fetch_messages(conv_id)
            st.rerun()
        except Exception as exc:
            st.error(str(exc))
            st.session_state.messages.pop()

# ---------------------------------------------------------------------------
# Staff console view
# ---------------------------------------------------------------------------
elif st.session_state.auth == "staff":
    role = ident.get("role", "agent")
    st.markdown(f"#### Staff Console — {role.title()}")

    tab_queue, tab_conv, tab_kb = st.tabs(["Escalation Queue", "Conversations", "Knowledge Base"])

    with tab_queue:
        st.write("Pending escalations awaiting a specialist.")
        status = st.selectbox("Status", ["queued", "claimed", "all", "resolved"], key="esc_status")
        escalations = list_escalations(status)
        if not escalations:
            st.info("No escalations.")
        for esc in escalations:
            with st.expander(
                f"{esc['issue_id'][:8]} · {esc.get('status','')} · {esc.get('priority','normal')}",
                expanded=False,
            ):
                st.write(f"**Reason:** {esc.get('reason','')}")
                st.write(f"**Customer:** {esc['customer_id'][:8]}")
                pkg = esc.get("handoff_package") or {}
                if pkg:
                    st.json(pkg)
                c1, c2, c3 = st.columns(3)
                with c1:
                    if esc["status"] == "queued" and st.button("Claim", key=f"claim_{esc['id']}"):
                        claim_escalation(str(esc["id"]))
                        st.rerun()
                with c2:
                    if esc["status"] == "claimed" and st.button("Resolve", key=f"resolve_{esc['id']}"):
                        resolve_escalation(str(esc["id"]))
                        st.rerun()

    with tab_conv:
        st.write("Post staff replies to customer conversations.")
        conv_id = st.text_input("Conversation ID", key="staff_conv_id")
        reply_text = st.text_area("Reply", key="staff_reply_text", height=100)
        if st.button("Send reply", key="staff_send_reply") and conv_id and reply_text:
            try:
                staff_reply(conv_id, reply_text)
                st.success("Reply sent")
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
                with st.expander(
                    f"{doc['title']} · {doc.get('doc_type','unknown')} · {doc.get('status','')}",
                    expanded=False,
                ):
                    st.write(f"**ID:** {doc['id'][:8]}")
                    st.write(f"**Type:** {doc.get('doc_type','')}")
                    st.write(f"**Status:** {doc.get('status','')}")
                    st.write(f"**Created:** {doc.get('created_at','')}")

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
