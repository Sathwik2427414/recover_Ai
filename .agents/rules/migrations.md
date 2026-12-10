---
glob: backend/migrations/**
---
# Migration Rules

- Alembic only - no manual DDL, no raw SQL executed outside migrations.
- Every migration must be reversible (both upgrade and downgrade must work).
- Embedding dimension changes require a new migration AND a full re-embedding step.
- Document any destructive changes in docs/DECISIONS.md before applying.
- Never modify existing migration files - always create a new one.

