import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4
from app.integrations.didit.client import DiditAPIError, DiditClient
from app.integrations.didit.verification_repository import DiditVerificationRepository


class CaseInProgress(RuntimeError):
    """No new submission while a decision or reconciliation is outstanding."""


class SessionRejected(RuntimeError):
    """The provider rejected the request before creating a session."""


class DiditVerificationService:
    STATUS_EVENTS = {"status.updated", "business.status.updated"}
    RESUMABLE = {"NOT_STARTED", "IN_PROGRESS", "AWAITING_USER"}

    def __init__(self, client: DiditClient | None = None,
                 repository: DiditVerificationRepository | None = None):
        self.client = client or DiditClient()
        self.repository = repository or DiditVerificationRepository()

    async def create_session(self, *, subject_id: str, entity_type: str,
                             workflow_id: str, language: str | None) -> dict[str, Any]:
        if not workflow_id:
            raise RuntimeError(f"Didit {entity_type} verification workflow is not configured")
        case_id = str(uuid4())
        prefix = "epu_" if entity_type == "individual" else "epb_"
        vendor_data = prefix + hashlib.sha256(case_id.encode("utf-8")).hexdigest()[:40]
        reserved = await self.repository.reserve_case(
            case_id=case_id, subject_id=subject_id, entity_type=entity_type,
            vendor_data=vendor_data, workflow_id=workflow_id,
        )
        if not reserved:
            current = await self.repository.current_case(subject_id, entity_type)
            if current and current.get("didit_session_id"):
                # Retry a pending lookup if the first replay failed after attachment.
                if await self.replay_pending_events(current["didit_session_id"]):
                    current = await self.repository.current_case(subject_id, entity_type)
            if (current and current.get("didit_session_id") and not current.get("verification_url")
                    and current["status"] in self.RESUMABLE | {"RECONCILIATION_REQUIRED"}):
                await self.reconcile_session(current["didit_session_id"])
                current = await self.repository.current_case(subject_id, entity_type)
            if (current and current["status"] in self.RESUMABLE
                    and current["didit_session_id"] and current["verification_url"]):
                return {"case_id": str(current["case_id"]), "session_id": current["didit_session_id"],
                        "verification_url": current["verification_url"], "status": current["status"],
                        "provider": "didit", "entity_type": entity_type}
            raise CaseInProgress("Check the existing verification case before retrying")
        payload: dict[str, Any] = {"workflow_id": workflow_id, "vendor_data": vendor_data}
        # Didit webhooks are configured as a destination in the Didit application.
        # Never use a browser-supplied redirect URL as a webhook destination.
        if language:
            payload["language"] = language
        # The provider's workflow owns the checks; do not accept client-supplied feature lists.
        try:
            result = await self.client.create_verification_session(payload)
        except DiditAPIError as exc:
            # Only explicit auth/validation failures establish that no session was created.
            if exc.status_code in {401, 403, 422}:
                if await self.repository.release_rejected_case(case_id, exc.status_code):
                    raise SessionRejected("Didit rejected session creation") from exc
            await self.repository.mark_uncertain(case_id, f"HTTP_{exc.status_code}: ambiguous session create outcome")
            raise
        try:
            await self.repository.attach_session(case_id, result)
        except Exception:
            await self.repository.mark_uncertain(case_id, "Didit returned an incomplete/unpersisted session response")
            raise
        await self.replay_pending_events(str(result["session_id"]))
        stored = await self.repository.get_case(case_id, subject_id)
        return {"case_id": case_id, "session_id": result["session_id"],
                "verification_url": result["url"], "status": stored["status"],
                "provider": "didit", "entity_type": entity_type}

    async def replay_pending_events(self, session_id: str) -> int:
        events = await self.repository.pending_events(session_id)
        if any(kind in self.STATUS_EVENTS for _, kind in events):
            await self.reconcile_session(session_id)
        for event_id, _ in events:
            await self.repository.mark_webhook_processed(event_id)
        return len(events)

    async def reconcile_session(self, session_id: str) -> dict[str, Any]:
        # Use last_event_at as a per-session revision. Never hold a DB lock during HTTP.
        for _ in range(3):
            previous = await self.repository.decision_version(session_id)
            decision = await self.client.get_verification_decision(session_id)
            if decision.get("session_id") != session_id or not decision.get("status"):
                raise DiditAPIError(502, "Invalid Didit session decision")
            url = decision.get("session_url")
            if url is not None:
                try:
                    parsed = urlsplit(url) if isinstance(url, str) else None
                    if not parsed or parsed.scheme != "https" or not parsed.hostname or len(url) > 2048:
                        raise ValueError
                except ValueError as exc:
                    raise DiditAPIError(502, "Invalid Didit session URL") from exc
            version = datetime.now(timezone.utc)
            if previous is not None:
                prior = datetime.fromisoformat(previous) if isinstance(previous, str) else previous
                version = max(version, prior + timedelta(microseconds=1))
            if await self.repository.apply_decision(
                session_id, decision, expected_version=previous, version=version
            ):
                return decision
        raise DiditAPIError(503, "Concurrent Didit decision updates; retry refresh")
