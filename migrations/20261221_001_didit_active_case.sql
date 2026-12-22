-- Resolve existing duplicate open cases manually before applying. Never pick
-- a winner automatically when a provider decision may still arrive.
CREATE UNIQUE INDEX IF NOT EXISTS didit_one_active_case
ON didit_verification_cases (subject_id, entity_type)
WHERE status NOT IN ('EXPIRED', 'ABANDONED', 'KYC_EXPIRED');
