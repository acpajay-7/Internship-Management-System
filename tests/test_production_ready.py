import hashlib
import json
from pathlib import Path
import sqlite3
from db import (
    apply_audit_schema,
    batch_transition_applications_idempotent,
    fetch_audit_logs,
    submit_application_idempotent,
    transition_application_status_idempotent,
)


def make_test_conn():
  conn = sqlite3.connect(":memory:")
  conn.row_factory = sqlite3.Row
  conn.executescript("""
        CREATE TABLE applications(
          id INTEGER PRIMARY KEY, application_id TEXT UNIQUE NOT NULL, full_name TEXT NOT NULL,
          email TEXT NOT NULL, phone TEXT, college TEXT, education TEXT, skills TEXT,
          preferred_domain TEXT, resume_path TEXT, resume_hash TEXT DEFAULT '', status TEXT, admin_notes TEXT, created_at TEXT
        );
    """)
  apply_audit_schema(conn, "non_existent_fallback.sql")
  return conn


def test_duplicate_email_phone_and_resume_hash():
  conn = make_test_conn()
  hash_a = hashlib.sha256(b"%PDF-1.4 RESUME_A").hexdigest()
  hash_b = hashlib.sha256(b"%PDF-1.4 RESUME_B").hexdigest()

  first = submit_application_idempotent(
      "Ajay Kumar",
      "ajay@example.com",
      "9876543210",
      "AITD",
      "B.Tech",
      "Python",
      "AI/ML",
      resume_hash=hash_a,
      conn=conn,
  )
  assert first["status"] == "created"

  # 1. Same email, different name
  dup_email = submit_application_idempotent(
      "Ajay Verma",
      "  AJAY@example.com ",
      "9111122222",
      "AITD",
      "B.Tech",
      "Python",
      "AI/ML",
      resume_hash=hash_b,
      conn=conn,
  )
  assert dup_email["status"] == "duplicate_ignored"
  assert dup_email["reason"] == "duplicate_email"

  # 2. Same normalized phone, different email
  dup_phone = submit_application_idempotent(
      "Rohan",
      "rohan@example.com",
      "+91 98765-43210",
      "AITD",
      "B.Tech",
      "SQL",
      "Data Analytics",
      resume_hash=hash_b,
      conn=conn,
  )
  assert dup_phone["status"] == "duplicate_ignored"
  assert dup_phone["reason"] == "duplicate_phone"

  # 3. Same resume PDF hash, different email & phone
  dup_pdf = submit_application_idempotent(
      "Clone User",
      "clone@example.com",
      "9000011111",
      "AITD",
      "B.Tech",
      "ML",
      "AI/ML",
      resume_hash=hash_a,
      conn=conn,
  )
  assert dup_pdf["status"] == "duplicate_ignored"
  assert dup_pdf["reason"] == "duplicate_resume_hash"

  assert conn.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 1


def test_double_click_and_full_pipeline_audit_trail():
  conn = make_test_conn()
  app1 = submit_application_idempotent(
      "Ajay",
      "ajay@reincrew.in",
      "9876543210",
      "AITD",
      "B.Tech",
      "Python",
      "AI/ML",
      conn=conn,
  )
  app2 = submit_application_idempotent(
      "Nitin",
      "nitin@reincrew.in",
      "9888877777",
      "AITD",
      "B.Tech",
      "Python",
      "AI/ML",
      conn=conn,
  )
  id1, id2 = app1["application_id"], app2["application_id"]

  # Full lifecycle + double-click idempotency
  transition_application_status_idempotent(
      id1, "APPLIED", "hr@reincrew.local", "hr", conn=conn
  )
  s1 = transition_application_status_idempotent(
      id1, "SCREENED", "hr@reincrew.local", "hr", conn=conn
  )
  s2 = transition_application_status_idempotent(
      id1, "SCREENED", "hr@reincrew.local", "hr", conn=conn
  )  # Double-click
  assert s1["idempotent"] is False
  assert s2["idempotent"] is True

  transition_application_status_idempotent(
      id2, "SCREENED", "hr@reincrew.local", "hr", conn=conn
  )

  # Double-click batch move
  b1 = batch_transition_applications_idempotent(
      [id1, id2], "ROUND1_INVITED", "hr@reincrew.local", "hr", conn=conn
  )
  b2 = batch_transition_applications_idempotent(
      [id1, id2], "ROUND1_INVITED", "hr@reincrew.local", "hr", conn=conn
  )
  assert b1["moved_count"] == 2
  assert b2["moved_count"] == 0

  transition_application_status_idempotent(
      id1, "SUBMITTED", "ajay@reincrew.in", "candidate", conn=conn
  )
  transition_application_status_idempotent(
      id1, "SCORED", "ai-scorer@reincrew.local", "system", conn=conn
  )

  logs = fetch_audit_logs(limit=50, conn=conn)
  Path("audit_logs_test_evidence.json").write_text(
      json.dumps(logs, indent=2), encoding="utf-8"
  )
  id1_transitions = [
      f"{l['old_value']['status']} -> {l['new_value']['status']}"
      for l in reversed(logs)
      if l["target_id"] == id1 and l["action_type"] == "STATUS_CHANGE"
  ]
  assert id1_transitions == [
      "Received -> APPLIED",
      "APPLIED -> SCREENED",
      "SCREENED -> ROUND1_INVITED",
      "ROUND1_INVITED -> SUBMITTED",
      "SUBMITTED -> SCORED",
  ]