"""Customer repository - SPEC.md section 7."""
from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import text

from app.db.repositories.base import BaseRepository


class CustomerRepository(BaseRepository):

    async def get_by_id(self, customer_id: uuid.UUID) -> Optional[dict]:
        params = self._require_tenant()
        params["customer_id"] = customer_id
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, email, display_name, verified_at, created_at
                FROM customers
                WHERE id = :customer_id AND tenant_id = :tenant_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def get_by_email(self, email: str) -> Optional[dict]:
        params = self._require_tenant()
        params["email"] = email
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, email, display_name, verified_at, created_at
                FROM customers
                WHERE email = :email AND tenant_id = :tenant_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def get_by_email_with_secret(self, email: str) -> Optional[dict]:
        """Include verification_secret_hash — only used by auth code."""
        params = self._require_tenant()
        params["email"] = email
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, email, display_name,
                       verification_secret_hash, verified_at, created_at
                FROM customers
                WHERE email = :email AND tenant_id = :tenant_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def mark_verified(self, customer_id: uuid.UUID, verified_at) -> None:
        params = self._require_tenant()
        params["customer_id"] = customer_id
        params["verified_at"] = verified_at
        await self._session.execute(
            text("""
                UPDATE customers
                SET verified_at = :verified_at
                WHERE id = :customer_id AND tenant_id = :tenant_id
            """),
            params,
        )
        await self._session.commit()

    async def create(
        self,
        *,
        email: str,
        display_name: str,
        verification_secret_hash: Optional[str] = None,
    ) -> dict:
        params = self._require_tenant()
        params.update(
            id=uuid.uuid4(),
            email=email,
            display_name=display_name,
            verification_secret_hash=verification_secret_hash,
        )
        await self._session.execute(
            text("""
                INSERT INTO customers
                    (id, tenant_id, email, display_name, verification_secret_hash)
                VALUES
                    (:id, :tenant_id, :email, :display_name, :verification_secret_hash)
            """),
            params,
        )
        await self._session.commit()
        return await self.get_by_id(params["id"])

