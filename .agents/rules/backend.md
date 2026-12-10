---
glob: backend/**/*.py
---
# Backend Rules

- Layering: api calls services, services call repositories, graph nodes never touch the database directly.
- Every repository query MUST filter by tenant_id and, for customer data, by customer_id.
- async everywhere - use async/await throughout.
- Full type hints and mypy clean.
- No business logic in route handlers - delegate to services.
- Never call datetime.now() - use clock.now() from app.core.clock.
- Never hard-code thresholds - read from config.py.
- Use parameterized queries through the ORM only - no raw SQL string formatting.
- All Pydantic models use v2 syntax.
