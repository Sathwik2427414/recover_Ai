"""
Base repository with tenant/customer safety enforced at query level.
Every concrete repository MUST call _assert_tenant_filter() before
returning any row that belongs to a tenant.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession


class TenantSafetyError(Exception):
    """Raised when a repository method is called without a required filter."""


class BaseRepository:
    """
    Abstract base for all repositories.

    Sub-classes receive a session and the calling tenant_id.
    Every SELECT that touches tenant-owned data MUST include
    ``WHERE tenant_id = :tenant_id`` (and customer_id where applicable).
    This class provides helpers to enforce that invariant.
    """

    def __init__(self, session: AsyncSession, tenant_id: uuid.UUID) -> None:
        self._session = session
        self._tenant_id = tenant_id

    @property
    def tenant_id(self) -> uuid.UUID:
        return self._tenant_id

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _require_tenant(self) -> dict[str, Any]:
        """Return params dict with tenant_id; raise if not set."""
        if self._tenant_id is None:
            raise TenantSafetyError("tenant_id must be provided")
        return {"tenant_id": self._tenant_id}

    def _require_customer(self, customer_id: uuid.UUID) -> dict[str, Any]:
        """Return params dict with both tenant_id and customer_id."""
        params = self._require_tenant()
        if customer_id is None:
            raise TenantSafetyError("customer_id must be provided")
        params["customer_id"] = customer_id
        return params

