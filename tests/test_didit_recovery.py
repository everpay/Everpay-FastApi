import asyncio
import hmac
import time
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine, text

from app.api.v1.didit import canonicalize_webhook
from app.api.v1.didit_verification import current_kyb, current_kyc, didit_verification_webhook
from app.integrations.didit.config import didit_settings
from app.integrations.didit.client import DiditAPIError
from app.integrations.didit.verification_repository import DiditVerificationRepository
from app.integrations.didit.verification_service import CaseInProgress, DiditVerificationService, SessionRejected

ARGS = dict(subject_id="user", entity_type="individual", workflow_id="workflow", language="en")


@pytest.fixture
def repository(monkeypatch):
    # Exercise the real reservation SQL and partial index without a network database.
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.connection.create_function("now", 0, lambda: "2026-12-21")
        conn.execute(text("""
            CREATE TABLE didit_verification_cases (
                case_id TEXT PRIMARY KEY, subject_id TEXT, entity_type TEXT, vendor_data TEXT,
                workflow_id TEXT, status TEXT, created_at TEXT, updated_at TEXT,
                didit_session_id TEXT, verification_url TEXT, last_event_at TEXT,
                last_error TEXT, decision_summary TEXT
            )
        """))
        conn.execute(text("""
            CREATE TABLE didit_verification_webhook_events (
                event_id TEXT PRIMARY KEY, event_type TEXT, didit_session_id TEXT,
                payload TEXT, processing_status TEXT, received_at TEXT, processed_at TEXT
            )
        """))
        migration = Path(__file__).parents[1] / "migrations/20261221_001_didit_active_case.sql"
        conn.exec_driver_sql(migration.read_text())

    @asynccontextmanager
    async def transaction():
        with engine.begin() as conn:
            wrapper = AsyncMock()
            # SQLite treats JSONB as numeric, so store the serialized summary as text.
            wrapper.execute.side_effect = lambda stmt, args: conn.execute(
                text(str(stmt).replace(" AS JSONB)", " AS TEXT)")), args
            )
            yield wrapper

    class TestEngine:
        begin = connect = staticmethod(transaction)

    repo = DiditVerificationRepository()
    monkeypatch.setattr(repo, "_engine", TestEngine)
    yield repo, engine
    engine.dispose()


def test_repository_reserves_one_case_per_subject_and_entity(repository):
    repo, engine = repository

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


@pytest.mark.parametrize("code", [401, 403, 422])
def test_rejected_create_allows_corrected_retry(repository, code):
    repo, engine = repository
    client = AsyncMock()
    client.create_verification_session.side_effect = [
        DiditAPIError(code, "private provider detail"),
        {"session_id": "retry", "url": "https://verify.didit.me/test"},
    ]
    service = DiditVerificationService(client, repo)

    async def run():
        with pytest.raises(SessionRejected):
            await service.create_session(**ARGS)
        assert (await repo.current_case("user", "individual"))["status"] == "ABANDONED"
        assert (await service.create_session(**ARGS))["session_id"] == "retry"
        assert (await repo.current_case("user", "individual"))["didit_session_id"] == "retry"
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT last_error FROM didit_verification_cases WHERE status='ABANDONED'")) == (
                f"HTTP_{code}: session creation rejected"
            )

    asyncio.run(run())


@pytest.mark.parametrize("code", [400, 409, 429, 500, 504])
def test_ambiguous_create_keeps_reservation(repository, code):
    repo, _ = repository
    client = AsyncMock()
    client.create_verification_session.side_effect = DiditAPIError(code, "unknown outcome")
    service = DiditVerificationService(client, repo)

    async def run():
        with pytest.raises(DiditAPIError):
            await service.create_session(**ARGS)
        assert (await repo.current_case("user", "individual"))["status"] == "RECONCILIATION_REQUIRED"
        with pytest.raises(CaseInProgress):
            await service.create_session(**ARGS)
        client.create_verification_session.assert_awaited_once()

    asyncio.run(run())


@pytest.mark.parametrize("closed", ["EXPIRED", "ABANDONED", "KYC_EXPIRED"])
def test_superseded_decision_is_recorded_without_reactivating_case(repository, closed):
    repo, engine = repository

    def at(seconds):
        return datetime.fromtimestamp(seconds, tz=timezone.utc)

    async def run():
        async def reserve(case_id):
            return await repo.reserve_case(case_id=case_id, subject_id="user", entity_type="individual",
                                           vendor_data=case_id, workflow_id="workflow")

        assert await reserve("old")
        await repo.attach_session("old", {"session_id": "first", "url": "https://verify.didit.me/first"})
        assert not await repo.release_rejected_case("old", 401)
        assert await repo.apply_decision("first", {"status": closed}, expected_version=None, version=at(10))
        assert await reserve("replacement")
        assert await repo.apply_decision("first", {"status": "IN_PROGRESS"}, expected_version=at(10), version=at(11))
        event = {"data": {"status": "APPROVED", "vendor_data": "old"}, "timestamp": 12}
        assert await repo.record_webhook_event("late", "status.updated", "first", event) == "received"
        client = AsyncMock()
        client.get_verification_decision.return_value = {"session_id": "first", "status": "APPROVED"}
        assert await DiditVerificationService(client, repo).replay_pending_events("first") == 1
        assert await repo.record_webhook_event("late", "status.updated", "first", event) == "duplicate"
        assert not await repo.apply_decision("first", {"status": "DECLINED"}, expected_version=at(10), version=at(12))
        previous = await repo.decision_version("first")
        assert await repo.apply_decision("first", {"status": closed}, expected_version=previous, version=at(13))
        current = await repo.current_case("user", "individual")
        assert (current["case_id"], current["status"]) == ("replacement", "SUBMITTING")
        assert not await reserve("third")
        with engine.connect() as conn:
            row = conn.execute(text("""
                SELECT status, last_error, decision_summary FROM didit_verification_cases WHERE case_id='old'
            """)).one()
            assert row.status == closed
            assert row.last_error.startswith("RECONCILIATION_REQUIRED")
            assert json.loads(row.decision_summary)["status"] == "APPROVED"

    asyncio.run(run())


def test_current_routes_use_authenticated_subject_and_check_business_access():
    user = {"id": "owner"}
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="fixture")
    business = UUID("00000000-0000-0000-0000-000000000001")
    with patch.object(DiditVerificationRepository, "current_case", new_callable=AsyncMock) as read:
        asyncio.run(current_kyc(user))
        read.assert_awaited_once_with("owner", "individual")
        with patch("app.api.v1.didit_verification._authorize_business", new_callable=AsyncMock) as check:
            check.side_effect = HTTPException(403)
            with pytest.raises(HTTPException):
                asyncio.run(current_kyb(business, user, credentials))
            assert read.await_count == 1
            check.side_effect = None
            asyncio.run(current_kyb(business, user, credentials))
            check.assert_awaited_with(user, str(business), credentials)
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
    repo.pending_events.return_value = []
    repo.current_case.return_value = {
        "case_id": "original", "status": "IN_PROGRESS", "didit_session_id": "session",
        "verification_url": "https://verify.didit.me/test",
    }
    result = asyncio.run(DiditVerificationService(client, repo).create_session(**ARGS))
    repo.current_case.assert_awaited_once_with("user", "individual")
    assert result["case_id"] == "original"
    client.create_verification_session.assert_not_awaited()


async def deliver(repo, service, event):
    request = AsyncMock()
    request.body.return_value = json.dumps(event).encode()
    signature = hmac.digest(b"fixture", canonicalize_webhook(event), "sha256").hex()
    with patch.object(didit_settings, "didit_verification_webhook_secret", "fixture"), \
         patch("app.api.v1.didit_verification.DiditVerificationRepository", return_value=repo), \
         patch("app.integrations.didit.verification_service.DiditClient", return_value=service.client):
        return await didit_verification_webhook(request, signature)


def test_late_delivery_and_replay_use_current_decision(repository):
    repo, _ = repository
    client = AsyncMock()
    service = DiditVerificationService(client, repo)
    client.create_verification_session.return_value = {"session_id": "s", "url": "https://verify.didit.me/s"}
    client.get_verification_decision.return_value = {"session_id": "s", "status": "Approved"}

    async def run():
        event = {"session_id": "s", "webhook_type": "status.updated", "status": "In Progress",
                 "event_id": "early", "timestamp": int(time.time())}
        assert (await deliver(repo, service, event))["outcome"] == "pending"
        assert (await service.create_session(**ARGS))["status"] == "APPROVED"
        event.update(event_id="late", timestamp=event["timestamp"] + 1)
        assert (await deliver(repo, service, event))["outcome"] == "processed"
        assert (await deliver(repo, service, event))["outcome"] == "duplicate"
        assert (await repo.current_case("user", "individual"))["status"] == "APPROVED"
        assert client.get_verification_decision.await_count == 2

    asyncio.run(run())


def test_refresh_discards_response_if_webhook_committed_during_lookup(repository):
    repo, _ = repository
    client = AsyncMock()
    service = DiditVerificationService(client, repo)
    client.create_verification_session.return_value = {"session_id": "s", "url": "https://verify.didit.me/s"}

    async def lookup(session_id):
        if client.get_verification_decision.await_count == 1:
            event = {"session_id": session_id, "webhook_type": "status.updated",
                     "status": "Declined", "timestamp": int(time.time())}
            assert (await deliver(repo, service, event))["outcome"] == "processed"
            return {"session_id": session_id, "status": "Approved"}
        return {"session_id": session_id, "status": "Declined"}

    async def run():
        await service.create_session(**ARGS)
        client.get_verification_decision.side_effect = lookup
        assert (await service.reconcile_session("s"))["status"] == "Declined"
        assert (await repo.current_case("user", "individual"))["status"] == "DECLINED"
        assert client.get_verification_decision.await_count == 3

    asyncio.run(run())


@pytest.mark.parametrize("kind", ["individual", "business"])
def test_timeout_recovers_original_url_without_second_submission(repository, kind):
    repo, _ = repository
    client = AsyncMock()
    service = DiditVerificationService(client, repo)
    client.create_verification_session.side_effect = DiditAPIError(504, "timeout")
    args = dict(ARGS, entity_type=kind)
    url = "https://verify.didit.me/session/original"
    client.get_verification_decision.return_value = {
        "session_id": "s", "status": "Not Started", "session_url": url,
    }

    async def run():
        with pytest.raises(DiditAPIError):
            await service.create_session(**args)
        payload = client.create_verification_session.call_args.args[0]
        event = {"session_id": "s", "vendor_data": payload["vendor_data"], "timestamp": int(time.time()),
                 "webhook_type": "status.updated" if kind == "individual" else "data.updated"}
        assert (await deliver(repo, service, event))["outcome"] == "processed"
        resumed = await service.create_session(**args)
        assert resumed["verification_url"] == url
        assert resumed["session_id"] == "s"
        assert (await repo.current_case("user", kind))["verification_url"] == url
        client.create_verification_session.assert_awaited_once()
        client.get_verification_decision.assert_awaited_once_with("s")

    asyncio.run(run())


def test_failed_replay_retries_without_duplicate_session(repository):
    repo, _ = repository
    client = AsyncMock()
    service = DiditVerificationService(client, repo)
    client.create_verification_session.return_value = {"session_id": "s", "url": "https://verify.didit.me/s"}
    client.get_verification_decision.side_effect = [
        DiditAPIError(504, "timeout"),
        {"session_id": "s", "status": "Declined"},
    ]

    async def run():
        await repo.record_webhook_event("pending", "status.updated", "s", {"status": "Approved"})
        with pytest.raises(DiditAPIError):
            await service.create_session(**ARGS)
        assert len(await repo.pending_events("s")) == 1
        with pytest.raises(CaseInProgress):
            await service.create_session(**ARGS)
        assert (await repo.current_case("user", "individual"))["status"] == "DECLINED"
        assert not await repo.pending_events("s")
        client.create_verification_session.assert_awaited_once()

    asyncio.run(run())


@pytest.mark.parametrize("session_id,url", [
    ("other", "https://verify.didit.me/other"), ("s", "http://example.invalid/s"),
])
def test_recovery_rejects_mismatched_session_or_insecure_url(repository, session_id, url):
    repo, _ = repository
    client = AsyncMock()
    service = DiditVerificationService(client, repo)
    client.get_verification_decision.return_value = {
        "session_id": session_id, "status": "Not Started", "session_url": url,
    }

    async def run():
        await repo.reserve_case(case_id="case", subject_id="user", entity_type="individual",
                                vendor_data="vendor", workflow_id="workflow")
        await repo.record_webhook_event("event", "status.updated", "s", {"vendor_data": "vendor"})
        with pytest.raises(DiditAPIError):
            await service.create_session(**ARGS)
        assert (await repo.current_case("user", "individual"))["verification_url"] is None
        client.create_verification_session.assert_not_awaited()

    asyncio.run(run())
