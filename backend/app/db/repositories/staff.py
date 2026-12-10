"""Staff user repository - SPEC.md section 7."""
from __future__ import annotations

import uuid
from typing import Optional

from sqlalchemy import text

from app.db.repositories.base import BaseRepository


class StaffRepository(BaseRepository):

    async def get_by_email_with_hash(self, email: str) -> Optional[dict]:
        params = self._require_tenant()
        params["email"] = email
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, email, display_name, role, password_hash, created_at
                FROM staff_users
                WHERE email = :email AND tenant_id = :tenant_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def get_by_id(self, staff_id: uuid.UUID) -> Optional[dict]:
        params = self._require_tenant()
        params["staff_id"] = staff_id
        result = await self._session.execute(
            text("""
                SELECT id, tenant_id, email, display_name, role, created_at
                FROM staff_users
                WHERE id = :staff_id AND tenant_id = :tenant_id
            """),
            params,
        )
        row = result.mappings().first()
        return dict(row) if row else None

    async def create(
        self,
        *,
        email: str,
        display_name: str,
        role: str,
        password_hash: str,
    ) -> dict:
        params = self._require_tenant()
        params["id"] = uuid.uuid4()
        params["email"] = email
        params["display_name"] = display_name
        params["role"] = role
        params["password_hash"] = password_hash
        await self._session.execute(
            text("""
                INSERT INTO staff_users
                    (id, tenant_id, email, display_name, role, password_hash)
                VALUES
                    (:id, :tenant_id, :email, :display_name, :role, :password_hash)
            """),
            params,
        )
        await self._session.commit()
        return await self.get_by_id(params["id"])

    async def list_all(self) -> list[dict]:
        params = self._require_tenant()
        result = await self._session.execute(
            text("""
                SELECT id, email, display_name, role, created_at
                FROM staff_users
                WHERE tenant_id = :tenant_id
                ORDER BY created_at
            """),
            params,
        )
        return [dict(r) for r in result.mappings()]

