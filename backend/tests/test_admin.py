"""Tests for Admin API - SPEC.md section 8.7."""
from unittest.mock import MagicMock
import pytest
from httpx import ASGITransport, AsyncClient

from app.core.security import create_token, STAFF_COOKIE
from app.db.session import get_session
from app.main import app


@pytest.fixture(autouse=True)
def override_db():
    async def _fake_session():
        yield MagicMock()

    app.dependency_overrides[get_session] = _fake_session
    yield
    app.dependency_overrides.pop(get_session, None)


@pytest.fixture
async def client():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac


@pytest.fixture
def admin_token():
    return create_token(
        subject="00000000-0000-0000-0000-000000000010",
        audience="staff",
        tenant_id="00000000-0000-0000-0000-000000000001",
        extra={"role": "admin"},
    )


@pytest.fixture
def supervisor_token():
    return create_token(
        subject="00000000-0000-0000-0000-000000000011",
        audience="staff",
        tenant_id="00000000-0000-0000-0000-000000000001",
        extra={"role": "supervisor"},
    )


@pytest.fixture
def agent_token():
    return create_token(
        subject="00000000-0000-0000-0000-000000000012",
        audience="staff",
        tenant_id="00000000-0000-0000-0000-000000000001",
        extra={"role": "agent"},
    )


@pytest.mark.asyncio
async def test_admin_health_detail(client: AsyncClient, admin_token: str):
    response = await client.get(
        "/admin/health/detail",
        cookies={STAFF_COOKIE: admin_token},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "demo_mode" in data
    assert "time" in data


@pytest.mark.asyncio
async def test_admin_health_forbidden_for_agent(client: AsyncClient, agent_token: str):
    response = await client.get(
        "/admin/health/detail",
        cookies={STAFF_COOKIE: agent_token},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_metrics_summary_accessible_by_supervisor(client: AsyncClient, supervisor_token: str):
    response = await client.get(
        "/admin/metrics/summary",
        cookies={STAFF_COOKIE: supervisor_token},
    )
    assert response.status_code == 200
    data = response.json()
    assert "conversations_today" in data
    assert "total_conversations" in data
    assert "escalations_open" in data
    assert "false_action_rate" in data
    assert "handoff_completeness" in data


@pytest.mark.asyncio
async def test_metrics_alias_accessible(client: AsyncClient, admin_token: str):
    response = await client.get(
        "/admin/metrics",
        cookies={STAFF_COOKIE: admin_token},
    )
    assert response.status_code == 200
    data = response.json()
    assert "total_conversations" in data


@pytest.mark.asyncio
async def test_eval_summary(client: AsyncClient, supervisor_token: str):
    response = await client.get(
        "/admin/eval/summary",
        cookies={STAFF_COOKIE: supervisor_token},
    )
    assert response.status_code == 200
