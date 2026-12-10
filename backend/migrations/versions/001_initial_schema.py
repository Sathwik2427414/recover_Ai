"""Initial schema - all tables per SPEC.md section 7.

Revision ID: 001
Revises: (none)
Create Date: 2026-11-21
"""
from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ----------------------------------------------------------------
    # Extensions
    # ----------------------------------------------------------------
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    # ----------------------------------------------------------------
    # Schema for mock business data
    # ----------------------------------------------------------------
    op.execute("CREATE SCHEMA IF NOT EXISTS mock_biz")

    # ----------------------------------------------------------------
    # tenants
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE tenants (
            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            name        TEXT NOT NULL
        )
    """)

    # ----------------------------------------------------------------
    # customers
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE customers (
            id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id                UUID NOT NULL REFERENCES tenants(id),
            email                    TEXT NOT NULL,
            display_name             TEXT NOT NULL,
            verification_secret_hash TEXT,
            verified_at              TIMESTAMPTZ,
            created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_customers_tenant_email UNIQUE (tenant_id, email)
        )
    """)
    op.execute("CREATE INDEX ix_customers_tenant_id ON customers (tenant_id)")

    # ----------------------------------------------------------------
    # staff_users
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE staff_users (
            id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id     UUID NOT NULL REFERENCES tenants(id),
            email         TEXT NOT NULL UNIQUE,
            display_name  TEXT NOT NULL,
            role          TEXT NOT NULL CHECK (role IN ('agent','supervisor','admin')),
            password_hash TEXT NOT NULL,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_staff_users_tenant_id ON staff_users (tenant_id)")

    # ----------------------------------------------------------------
    # conversations
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE conversations (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id       UUID NOT NULL REFERENCES tenants(id),
            customer_id     UUID NOT NULL REFERENCES customers(id),
            channel         TEXT NOT NULL DEFAULT 'web',
            status          TEXT NOT NULL DEFAULT 'open'
                                CHECK (status IN ('open','closed','escalated')),
            last_message_at TIMESTAMPTZ,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_conversations_tenant_customer ON conversations (tenant_id, customer_id)")
    op.execute("CREATE INDEX ix_conversations_last_message_at ON conversations (last_message_at)")

    # ----------------------------------------------------------------
    # messages
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE messages (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            conversation_id UUID NOT NULL REFERENCES conversations(id),
            tenant_id       UUID NOT NULL REFERENCES tenants(id),
            customer_id     UUID NOT NULL REFERENCES customers(id),
            seq             INTEGER NOT NULL,
            role            TEXT NOT NULL CHECK (role IN ('customer','assistant','staff')),
            content         TEXT NOT NULL,
            content_redacted TEXT,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_messages_conv_seq UNIQUE (conversation_id, seq)
        )
    """)
    op.execute("CREATE INDEX ix_messages_conversation_id ON messages (conversation_id)")
    op.execute("CREATE INDEX ix_messages_tenant_customer ON messages (tenant_id, customer_id)")

    # ----------------------------------------------------------------
    # message_embeddings  (vector column via raw SQL)
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE message_embeddings (
            message_id  UUID PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
            embedding   vector(384) NOT NULL
        )
    """)
    op.execute("""
        CREATE INDEX ix_message_embeddings_hnsw
        ON message_embeddings
        USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)

    # ----------------------------------------------------------------
    # issues
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE issues (
            id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id         UUID NOT NULL REFERENCES tenants(id),
            customer_id       UUID NOT NULL REFERENCES customers(id),
            summary           TEXT NOT NULL,
            summary_embedding vector(384),
            status            TEXT NOT NULL DEFAULT 'open'
                                  CHECK (status IN ('open','resolved','escalated')),
            contact_count     INTEGER NOT NULL DEFAULT 1,
            progress_score    NUMERIC(4,3) NOT NULL DEFAULT 0,
            priority_score    NUMERIC(4,3) NOT NULL DEFAULT 0,
            entities          JSONB NOT NULL DEFAULT '{}',
            first_seen_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_seen_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            resolved_at       TIMESTAMPTZ
        )
    """)
    op.execute("""
        CREATE INDEX ix_issues_summary_embedding_hnsw
        ON issues
        USING hnsw (summary_embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)
    op.execute("CREATE INDEX ix_issues_tenant_customer ON issues (tenant_id, customer_id)")
    op.execute("CREATE INDEX ix_issues_entities_gin ON issues USING gin (entities)")
    op.execute("CREATE INDEX ix_issues_status ON issues (status)")

    # ----------------------------------------------------------------
    # issue_messages  (junction table)
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE issue_messages (
            issue_id    UUID NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
            message_id  UUID NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
            PRIMARY KEY (issue_id, message_id)
        )
    """)

    # ----------------------------------------------------------------
    # actions
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE actions (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id       UUID NOT NULL REFERENCES tenants(id),
            customer_id     UUID NOT NULL REFERENCES customers(id),
            conversation_id UUID NOT NULL REFERENCES conversations(id),
            message_id      UUID REFERENCES messages(id),
            tool_name       TEXT NOT NULL,
            tool_input      JSONB NOT NULL DEFAULT '{}',
            tool_result     JSONB,
            fingerprint     TEXT,
            status          TEXT NOT NULL DEFAULT 'pending'
                                CHECK (status IN ('pending','success','error')),
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_actions_conversation_id ON actions (conversation_id)")
    op.execute("CREATE INDEX ix_actions_tenant_customer ON actions (tenant_id, customer_id)")

    # ----------------------------------------------------------------
    # case_events
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE case_events (
            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id   UUID NOT NULL REFERENCES tenants(id),
            customer_id UUID NOT NULL REFERENCES customers(id),
            issue_id    UUID REFERENCES issues(id),
            event_type  TEXT NOT NULL,
            payload     JSONB NOT NULL DEFAULT '{}',
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_case_events_issue_id ON case_events (issue_id)")
    op.execute("CREATE INDEX ix_case_events_tenant_customer ON case_events (tenant_id, customer_id)")

    # ----------------------------------------------------------------
    # escalations   (partial unique index via raw SQL)
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE escalations (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id       UUID NOT NULL REFERENCES tenants(id),
            customer_id     UUID NOT NULL REFERENCES customers(id),
            issue_id        UUID NOT NULL REFERENCES issues(id),
            reason          TEXT NOT NULL,
            handoff_package JSONB NOT NULL DEFAULT '{}',
            status          TEXT NOT NULL DEFAULT 'queued'
                                CHECK (status IN ('queued','claimed','resolved','cancelled')),
            claimed_by      UUID REFERENCES staff_users(id),
            claimed_at      TIMESTAMPTZ,
            resolved_at     TIMESTAMPTZ,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_escalations_issue_id ON escalations (issue_id)")
    op.execute("CREATE INDEX ix_escalations_tenant_id ON escalations (tenant_id)")
    # Partial unique: at most one active escalation per issue
    op.execute("""
        CREATE UNIQUE INDEX uq_escalations_issue_active
        ON escalations (issue_id)
        WHERE status IN ('queued', 'claimed')
    """)

    # ----------------------------------------------------------------
    # kb_documents
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE kb_documents (
            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id   UUID NOT NULL REFERENCES tenants(id),
            title       TEXT NOT NULL,
            source_path TEXT,
            doc_type    TEXT NOT NULL DEFAULT 'unknown',
            status      TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending','processing','ready','error')),
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            processed_at TIMESTAMPTZ
        )
    """)
    op.execute("CREATE INDEX ix_kb_documents_tenant_id ON kb_documents (tenant_id)")

    # ----------------------------------------------------------------
    # kb_chunks   (vector + tsvector via raw SQL)
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE kb_chunks (
            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id   UUID NOT NULL REFERENCES tenants(id),
            document_id UUID NOT NULL REFERENCES kb_documents(id) ON DELETE CASCADE,
            chunk_index INTEGER NOT NULL,
            content     TEXT NOT NULL,
            tsv         tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
            embedding   vector(384),
            metadata    JSONB NOT NULL DEFAULT '{}',
            created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        CREATE INDEX ix_kb_chunks_embedding_hnsw
        ON kb_chunks
        USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)
    op.execute("CREATE INDEX ix_kb_chunks_tsv ON kb_chunks USING gin (tsv)")
    op.execute("CREATE INDEX ix_kb_chunks_document_id ON kb_chunks (document_id)")
    op.execute("CREATE INDEX ix_kb_chunks_tenant_id ON kb_chunks (tenant_id)")

    # ----------------------------------------------------------------
    # feedback
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE feedback (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id       UUID NOT NULL REFERENCES tenants(id),
            customer_id     UUID NOT NULL REFERENCES customers(id),
            conversation_id UUID NOT NULL REFERENCES conversations(id),
            message_id      UUID NOT NULL REFERENCES messages(id),
            rating          SMALLINT CHECK (rating BETWEEN 1 AND 5),
            comment         TEXT,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_feedback_conversation_id ON feedback (conversation_id)")

    # ----------------------------------------------------------------
    # turn_audit
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE turn_audit (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id       UUID NOT NULL REFERENCES tenants(id),
            conversation_id UUID NOT NULL REFERENCES conversations(id),
            message_id      UUID REFERENCES messages(id),
            graph_state     JSONB NOT NULL DEFAULT '{}',
            guard_flags     JSONB NOT NULL DEFAULT '{}',
            latency_ms      INTEGER,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_turn_audit_conversation_id ON turn_audit (conversation_id)")

    # ----------------------------------------------------------------
    # mock_biz.orders
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE mock_biz.orders (
            order_id       TEXT PRIMARY KEY,
            customer_email TEXT NOT NULL,
            status         TEXT NOT NULL DEFAULT 'processing',
            items          JSONB NOT NULL DEFAULT '[]',
            total          NUMERIC(12,2) NOT NULL,
            placed_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            eta            DATE,
            carrier        TEXT,
            tracking_id    TEXT
        )
    """)
    op.execute("CREATE INDEX ix_mock_orders_email ON mock_biz.orders (customer_email)")

    # ----------------------------------------------------------------
    # mock_biz.payments
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE mock_biz.payments (
            payment_id     TEXT PRIMARY KEY,
            order_id       TEXT NOT NULL REFERENCES mock_biz.orders(order_id),
            customer_email TEXT NOT NULL,
            amount         NUMERIC(12,2) NOT NULL,
            status         TEXT NOT NULL DEFAULT 'pending',
            updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_mock_payments_order ON mock_biz.payments (order_id)")
    op.execute("CREATE INDEX ix_mock_payments_email ON mock_biz.payments (customer_email)")

    # ----------------------------------------------------------------
    # mock_biz.tickets
    # ----------------------------------------------------------------
    op.execute("""
        CREATE TABLE mock_biz.tickets (
            ticket_id        TEXT PRIMARY KEY,
            customer_email   TEXT NOT NULL,
            subject          TEXT NOT NULL,
            category         TEXT NOT NULL,
            priority         TEXT NOT NULL DEFAULT 'normal',
            body             TEXT NOT NULL,
            status           TEXT NOT NULL DEFAULT 'open',
            linked_order_id  TEXT,
            idempotency_key  TEXT UNIQUE,
            created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ix_mock_tickets_email ON mock_biz.tickets (customer_email)")


def downgrade() -> None:
    # Drop in reverse order
    op.execute("DROP TABLE IF EXISTS mock_biz.tickets")
    op.execute("DROP TABLE IF EXISTS mock_biz.payments")
    op.execute("DROP TABLE IF EXISTS mock_biz.orders")
    op.execute("DROP SCHEMA IF EXISTS mock_biz CASCADE")

    op.execute("DROP TABLE IF EXISTS turn_audit")
    op.execute("DROP TABLE IF EXISTS feedback")
    op.execute("DROP TABLE IF EXISTS kb_chunks")
    op.execute("DROP TABLE IF EXISTS kb_documents")
    op.execute("DROP TABLE IF EXISTS escalations")
    op.execute("DROP TABLE IF EXISTS case_events")
    op.execute("DROP TABLE IF EXISTS actions")
    op.execute("DROP TABLE IF EXISTS issue_messages")
    op.execute("DROP TABLE IF EXISTS issues")
    op.execute("DROP TABLE IF EXISTS message_embeddings")
    op.execute("DROP TABLE IF EXISTS messages")
    op.execute("DROP TABLE IF EXISTS conversations")
    op.execute("DROP TABLE IF EXISTS staff_users")
    op.execute("DROP TABLE IF EXISTS customers")
    op.execute("DROP TABLE IF EXISTS tenants")

    op.execute("DROP EXTENSION IF EXISTS vector")
    op.execute("DROP EXTENSION IF EXISTS pg_trgm")
    op.execute("DROP EXTENSION IF EXISTS pgcrypto")

