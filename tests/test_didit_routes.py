from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.v1.didit_verification import DiditVerificationRepository, DiditVerificationService
from app.core.config import settings
from app.integrations.didit.config import didit_settings
from app.main import app

BASE = "/v1/compliance/didit"
BUSINESS = "00000000-0000-0000-0000-000000000001"
CASE = "00000000-0000-0000-0000-000000000002"
KYB = f"/kyb/businesses/{BUSINESS}"
AUTH = {"Authorization": "Bearer synthetic"}


@pytest.mark.parametrize("method,path", [
    ("GET", "/kyc/current"), ("GET", f"{KYB}/current"),
    ("POST", "/kyc/sessions"), ("POST", f"{KYB}/sessions"),
    ("GET", f"/verification-cases/{CASE}"), ("GET", f"{KYB}/cases/{CASE}"),
    ("POST", f"/verification-cases/{CASE}/refresh"), ("POST", f"{KYB}/cases/{CASE}/refresh"),
])
def test_verification_requires_authentication(method, path):
    with TestClient(app) as client:
        response = client.request(method, BASE + path, json={})
    assert response.status_code == 401


@pytest.fixture
def owner(monkeypatch):
    monkeypatch.setattr(settings, "supabase_url", "https://synthetic.invalid")
    monkeypatch.setattr(settings, "supabase_anon_key", "fixture")
    rows = []

    async def lookup(self, url, *, headers, params=None):
        assert headers["Authorization"] == AUTH["Authorization"]
        assert headers["apikey"] == "fixture"
        if url.endswith("/auth/v1/user"):
            return httpx.Response(200, json={"id": "owner", "app_metadata": {"business_id": BUSINESS}})
        assert url.endswith("/rest/v1/merchants")
        assert params["id"] == f"eq.{BUSINESS}"
        assert params["user_id"] == "eq.owner"
        return httpx.Response(200, json=rows)

    monkeypatch.setattr(httpx.AsyncClient, "get", lookup)
    return rows


def test_business_routes_require_current_ownership_even_with_old_metadata(owner, monkeypatch):
    read = AsyncMock(return_value=None)
    monkeypatch.setattr(DiditVerificationRepository, "current_case", read)
    with TestClient(app, headers=AUTH) as client:
        for method, suffix in [("GET", "current"), ("POST", "sessions"),
                               ("GET", f"cases/{CASE}"), ("POST", f"cases/{CASE}/refresh")]:
            assert client.request(method, f"{BASE}{KYB}/{suffix}", json={}).status_code == 403
        read.assert_not_awaited()
        owner.append({"id": BUSINESS})
        result = client.get(f"{BASE}{KYB}/current")
        assert result.status_code == 200 and result.json() is None
        assert "no-store" in result.headers["cache-control"]
        read.assert_awaited_once_with(BUSINESS, "business")


def test_individual_cannot_read_or_refresh_business_case(owner, monkeypatch):
    read = AsyncMock(return_value={"entity_type": "business", "didit_session_id": "session"})
    refresh = AsyncMock()
    monkeypatch.setattr(DiditVerificationRepository, "get_case", read)
    monkeypatch.setattr(DiditVerificationService, "reconcile_session", refresh)
    with TestClient(app, headers=AUTH) as client:
        path = f"{BASE}/verification-cases/{CASE}"
        assert client.get(path).status_code == 404
        assert client.post(path + "/refresh").status_code == 404
    read.assert_awaited_with(CASE, "owner")
    refresh.assert_not_awaited()

@pytest.mark.parametrize("path,subject,kind,workflow", [
    ("/kyc", "owner", "individual", "kyc-only"),
    (KYB, BUSINESS, "business", "kyb-only"),
])
def test_owner_can_create_resume_and_refresh(owner, monkeypatch, path, subject, kind, workflow):
    owner.append({"id": BUSINESS})
    monkeypatch.setattr(didit_settings, "didit_kyc_workflow_id", "kyc-only")
    monkeypatch.setattr(didit_settings, "didit_kyb_workflow_id", "kyb-only")
    monkeypatch.setattr(didit_settings, "didit_api_key", "fixture")
    case = {"case_id": CASE, "entity_type": kind, "didit_session_id": "session",
            "verification_url": "https://verify.didit.me/test", "status": "IN_PROGRESS"}
    create = AsyncMock(return_value={"case_id": CASE})
    current = AsyncMock(return_value=case)
    lookup = AsyncMock(return_value=case)
    refresh = AsyncMock(return_value={"status": "APPROVED"})
    monkeypatch.setattr(DiditVerificationService, "create_session", create)
    monkeypatch.setattr(DiditVerificationService, "reconcile_session", refresh)
    monkeypatch.setattr(DiditVerificationRepository, "current_case", current)
    monkeypatch.setattr(DiditVerificationRepository, "get_case", lookup)
    case_path = "/verification-cases" if kind == "individual" else KYB + "/cases"
    with TestClient(app, headers=AUTH) as client:
        assert client.post(BASE + path + "/sessions", json={"language": "en"}).status_code == 200
        create.assert_awaited_once_with(subject_id=subject, entity_type=kind, workflow_id=workflow, language="en")
        assert client.get(BASE + path + "/current").json() == case
        current.assert_awaited_once_with(subject, kind)
        assert client.get(f"{BASE}{case_path}/{CASE}").json() == case
        assert client.post(f"{BASE}{case_path}/{CASE}/refresh").json()["status"] == "APPROVED"
        lookup.assert_awaited_with(CASE, subject)
        refresh.assert_awaited_once_with("session")
