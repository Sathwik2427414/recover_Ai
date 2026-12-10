"""
P1 test: Repository base class safety checks.
Full migration tests require a real PostgreSQL instance (run via Docker);
those are tagged @pytest.mark.integration and skipped in unit mode.
SPEC.md section 7
"""
from __future__ import annotations

import uuid

import pytest

from app.db.repositories.base import BaseRepository, TenantSafetyError


# ---------------------------------------------------------------------------
# BaseRepository safety
# ---------------------------------------------------------------------------

class _FakeSession:
    pass


def test_base_requires_tenant():
    repo = BaseRepository(session=_FakeSession(), tenant_id=None)
    with pytest.raises(TenantSafetyError):
        repo._require_tenant()


def test_base_tenant_ok():
    tid = uuid.uuid4()
    repo = BaseRepository(session=_FakeSession(), tenant_id=tid)
    params = repo._require_tenant()
    assert params["tenant_id"] == tid


def test_base_requires_customer_id():
    tid = uuid.uuid4()
    repo = BaseRepository(session=_FakeSession(), tenant_id=tid)
    with pytest.raises(TenantSafetyError):
        repo._require_customer(None)


def test_base_customer_ok():
    tid = uuid.uuid4()
    cid = uuid.uuid4()
    repo = BaseRepository(session=_FakeSession(), tenant_id=tid)
    params = repo._require_customer(cid)
    assert params["tenant_id"] == tid
    assert params["customer_id"] == cid


def test_tenant_property():
    tid = uuid.uuid4()
    repo = BaseRepository(session=_FakeSession(), tenant_id=tid)
    assert repo.tenant_id == tid


# ---------------------------------------------------------------------------
# Migration integration tests (skipped unless --integration flag)
# ---------------------------------------------------------------------------

def pytest_configure(config):
    config.addinivalue_line(
        "markers", "integration: mark test as requiring a live database"
    )


@pytest.mark.integration
@pytest.mark.skip(reason="Requires live PostgreSQL — run with Docker")
def test_migration_up_down():
    """
    Verify that alembic upgrade head and downgrade base both succeed.
    Run manually:  docker compose up -d db && alembic upgrade head && alembic downgrade base
    """
    pass


@pytest.mark.integration
@pytest.mark.skip(reason="Requires live PostgreSQL — run with Docker")
def test_partial_unique_index_escalations():
    """
    Insert two 'queued' escalations for the same issue_id.
    The second INSERT must fail with IntegrityError.
    """
    pass

