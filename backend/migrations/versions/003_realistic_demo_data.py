"""Realistic demo data: refunds table + richer order/payment/ticket fields.

Revision ID: 003_realistic_demo_data
Revises: 002_p5_memory_fields
Create Date: 2026-12-05
"""
from __future__ import annotations

from alembic import op


revision = "003_realistic_demo_data"
down_revision = "002_p5_memory_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # mock_biz.orders: address + tracking + lifecycle timestamps
    # ------------------------------------------------------------------
    op.execute("""
        ALTER TABLE mock_biz.orders
        ADD COLUMN IF NOT EXISTS shipping_address JSONB NOT NULL DEFAULT '{}'::jsonb,
        ADD COLUMN IF NOT EXISTS tracking_events  JSONB NOT NULL DEFAULT '[]'::jsonb,
        ADD COLUMN IF NOT EXISTS delivered_at     TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS cancelled_at     TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS cancel_reason    TEXT
    """)

    # ------------------------------------------------------------------
    # mock_biz.payments: method + gateway reference + partial refunds
    # ------------------------------------------------------------------
    op.execute("""
        ALTER TABLE mock_biz.payments
        ADD COLUMN IF NOT EXISTS method          TEXT,
        ADD COLUMN IF NOT EXISTS gateway_ref     TEXT,
        ADD COLUMN IF NOT EXISTS refunded_amount NUMERIC(12,2) NOT NULL DEFAULT 0
    """)

    # ------------------------------------------------------------------
    # mock_biz.tickets: lifecycle columns
    # ------------------------------------------------------------------
    op.execute("""
        ALTER TABLE mock_biz.tickets
        ADD COLUMN IF NOT EXISTS updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
        ADD COLUMN IF NOT EXISTS resolved_at     TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS resolution_note TEXT
    """)

    # ------------------------------------------------------------------
    # mock_biz.refunds
    # ------------------------------------------------------------------
    op.execute("""
        CREATE TABLE IF NOT EXISTS mock_biz.refunds (
            refund_id       TEXT PRIMARY KEY,
            payment_id      TEXT NOT NULL REFERENCES mock_biz.payments(payment_id),
            order_id        TEXT NOT NULL REFERENCES mock_biz.orders(order_id),
            customer_email  TEXT NOT NULL,
            amount          NUMERIC(12,2) NOT NULL,
            status          TEXT NOT NULL DEFAULT 'requested'
                                CHECK (status IN ('requested','approved','processing','completed','rejected')),
            reason          TEXT,
            method          TEXT,
            requested_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            eta_date        DATE,
            idempotency_key TEXT UNIQUE
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_mock_refunds_order ON mock_biz.refunds (order_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mock_refunds_email ON mock_biz.refunds (customer_email)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mock_refunds_payment ON mock_biz.refunds (payment_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS mock_biz.refunds")

    op.execute("""
        ALTER TABLE mock_biz.tickets
        DROP COLUMN IF EXISTS updated_at,
        DROP COLUMN IF EXISTS resolved_at,
        DROP COLUMN IF EXISTS resolution_note
    """)
    op.execute("""
        ALTER TABLE mock_biz.payments
        DROP COLUMN IF EXISTS method,
        DROP COLUMN IF EXISTS gateway_ref,
        DROP COLUMN IF EXISTS refunded_amount
    """)
    op.execute("""
        ALTER TABLE mock_biz.orders
        DROP COLUMN IF EXISTS shipping_address,
        DROP COLUMN IF EXISTS tracking_events,
        DROP COLUMN IF EXISTS delivered_at,
        DROP COLUMN IF EXISTS cancelled_at,
        DROP COLUMN IF EXISTS cancel_reason
    """)
