"""
P5 migration: add last_contact_at and last_reply_fingerprint to issues table.
Also adds handoff_package column to escalations for the full package.
"""
from alembic import op
import sqlalchemy as sa


revision = "002_p5_memory_fields"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # issues: last_contact_at, last_reply_fingerprint
    op.execute("""
        ALTER TABLE issues
        ADD COLUMN IF NOT EXISTS last_contact_at TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS last_reply_fingerprint TEXT
    """)
    # escalations: handoff_package (if not exists from initial)
    op.execute("""
        ALTER TABLE escalations
        ADD COLUMN IF NOT EXISTS handoff_package JSONB DEFAULT '{}'
    """)
    # escalations: queued_at
    op.execute("""
        ALTER TABLE escalations
        ADD COLUMN IF NOT EXISTS queued_at TIMESTAMPTZ
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE issues
        DROP COLUMN IF EXISTS last_contact_at,
        DROP COLUMN IF EXISTS last_reply_fingerprint
    """)
    op.execute("""
        ALTER TABLE escalations
        DROP COLUMN IF EXISTS handoff_package,
        DROP COLUMN IF EXISTS queued_at
    """)

