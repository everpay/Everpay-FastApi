from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.didit import DiditRepository, get_current_user, router


def test_screening_status_serializes_timestamp_and_preserves_owner_scope(monkeypatch):
    app = FastAPI()
    app.include_router(router, prefix="/v1")
    app.dependency_overrides[get_current_user] = lambda: {"id": "owner"}
    record = {
        "transaction_id": "local-id",
        "status": "IN_REVIEW",
        "action_required": None,
        "travel_rule_status": None,
        "updated_at": datetime(2026, 12, 21, 12, 30, 45, 123456, timezone(timedelta(hours=1))),
    }
    lookup = AsyncMock(return_value=record)
    monkeypatch.setattr(DiditRepository, "get_user_screening", lookup)

    with TestClient(app) as client:
        response = client.get("/v1/compliance/didit/transactions/local-id")

    lookup.assert_awaited_once_with("local-id", "owner")
    assert response.status_code == 200
    assert response.json() == {**record, "updated_at": "2026-12-21T12:30:45.123456+01:00"}
    assert response.headers["cache-control"] == "no-store, private"
    assert response.headers["pragma"] == "no-cache"
