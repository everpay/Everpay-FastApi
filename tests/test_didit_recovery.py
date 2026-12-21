import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text

from app.api.v1.didit_verification import current_kyb, current_kyc
from app.integrations.didit.client import DiditAPIError
from app.integrations.didit.verification_repository import DiditVerificationRepository
from app.integrations.didit.verification_service import CaseInProgress, DiditVerificationService

ARGS = dict(subject_id="user", entity_type="individual", workflow_id="workflow", language="en")


def test_repository_reserves_one_case_per_subject_and_entity(monkeypatch):
    # Exercise the real reservation SQL and partial index without a network database.
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.connection.create_function("now", 0, lambda: "2026-12-21")
        conn.execute(text("""
            CREATE TABLE didit_verification_cases (
                case_id TEXT PRIMARY KEY, subject_id TEXT, entity_type TEXT, vendor_data TEXT,
                workflow_id TEXT, status TEXT, created_at TEXT, updated_at TEXT,
                didit_session_id TEXT, verification_url TEXT, last_event_at TEXT
            )
        """))
        migration = Path(__file__).parents[1] / "migrations/20261221_001_didit_active_case.sql"
        conn.exec_driver_sql(migration.read_text())

    @asynccontextmanager
    async def transaction():
        with engine.begin() as conn:
            wrapper = AsyncMock()
            wrapper.execute.side_effect = conn.execute
            yield wrapper

    class TestEngine:
        begin = connect = staticmethod(transaction)

    repo = DiditVerificationRepository()
    monkeypatch.setattr(repo, "_engine", TestEngine)

    async def run():
        async def reserve(case_id, kind="individual"):
            return await repo.reserve_case(case_id=case_id, subject_id="owner", entity_type=kind,
                                           vendor_data=case_id, workflow_id="workflow")

        assert await reserve("business", "business")
        assert await reserve("initial")
        assert not await reserve("parallel")
        await repo.attach_session("initial", {"session_id": "session", "url": "https://verify.didit.me/test"})
        assert (await repo.current_case("owner", "individual"))["didit_session_id"] == "session"
        assert (await repo.current_case("owner", "business"))["case_id"] == "business"
        assert await repo.current_case("other", "individual") is None
        for status in ("RECONCILIATION_REQUIRED", "IN_PROGRESS", "IN_REVIEW", "APPROVED", "DECLINED"):
            with engine.begin() as conn:
                conn.execute(text("UPDATE didit_verification_cases SET status=:s WHERE case_id='initial'"), {"s": status})
            assert not await reserve("duplicate")
        with engine.begin() as conn:
            conn.execute(text("UPDATE didit_verification_cases SET status='EXPIRED' WHERE case_id='initial'"))
        assert await reserve("replacement")
        assert (await repo.current_case("owner", "individual"))["case_id"] == "replacement"

    asyncio.run(run())
    engine.dispose()


def test_current_routes_use_authenticated_subject_and_check_business_access():
    user = {"id": "owner"}
    business = UUID("00000000-0000-0000-0000-000000000001")
    with patch.object(DiditVerificationRepository, "current_case", new_callable=AsyncMock) as read:
        asyncio.run(current_kyc(user))
        read.assert_awaited_once_with("owner", "individual")
        with patch("app.api.v1.didit_verification._authorize_business", new_callable=AsyncMock) as check:
            check.side_effect = HTTPException(403)
            with pytest.raises(HTTPException):
                asyncio.run(current_kyb(business, user))
            assert read.await_count == 1
            check.side_effect = None
            asyncio.run(current_kyb(business, user))
            check.assert_awaited_with(user, str(business))
            read.assert_awaited_with(str(business), "business")


def test_timeout_blocks_next_submission_until_reconciled():
    repo, client = AsyncMock(), AsyncMock()
    service = DiditVerificationService(client, repo)
    repo.reserve_case.side_effect = [True, False]
    repo.current_case.return_value = {"status": "RECONCILIATION_REQUIRED"}
    client.create_verification_session.side_effect = DiditAPIError(504, "timeout")
    with pytest.raises(DiditAPIError):
        asyncio.run(service.create_session(**ARGS))
    repo.mark_uncertain.assert_awaited_once()
    with pytest.raises(CaseInProgress):
        asyncio.run(service.create_session(**ARGS))
    client.create_verification_session.assert_awaited_once()


def test_repeated_create_returns_existing_session():
    repo, client = AsyncMock(), AsyncMock()
    repo.reserve_case.return_value = False
    repo.current_case.return_value = {
        "case_id": "original", "status": "IN_PROGRESS", "didit_session_id": "session",
        "verification_url": "https://verify.didit.me/test",
    }
    result = asyncio.run(DiditVerificationService(client, repo).create_session(**ARGS))
    repo.current_case.assert_awaited_once_with("user", "individual")
    assert result["case_id"] == "original"
    client.create_verification_session.assert_not_awaited()
