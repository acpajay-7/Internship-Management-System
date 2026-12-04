CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_application
ON applications (lower(email))
WHERE status IN ('Received', 'Under Review', 'Shortlisted', 'Interview Scheduled', 'Selected');

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_phone
ON applications (phone)
WHERE phone IS NOT NULL AND phone != ''
  AND status IN ('Received', 'Under Review', 'Shortlisted', 'Interview Scheduled', 'Selected');

CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_resume_hash
ON applications (resume_hash)
WHERE resume_hash IS NOT NULL AND resume_hash != ''
  AND status IN ('Received', 'Under Review', 'Shortlisted', 'Interview Scheduled', 'Selected');

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_email TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    action_type TEXT NOT NULL CHECK (action_type IN ('CREATE', 'STATUS_CHANGE', 'DOC_GENERATED', 'DELETE')),
    target_entity TEXT NOT NULL,
    target_id TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);