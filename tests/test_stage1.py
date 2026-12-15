"""Stage 1: security, financial integrity, backup/restore.

Existing regression tests run with ECOLE_AUTH=0 (conftest). These tests
explicitly re-enable authentication. The shared test database is used;
the first test creates the super administrator.
"""
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import backup, restore
from app.main import app, init

init()
client = TestClient(app)
ADMIN = {"username": "admin", "password": "admin-password-123",
         "display_name": "Administrateur"}
_state = {}


@pytest.fixture()
def auth_on(monkeypatch):
    monkeypatch.setenv("ECOLE_AUTH", "1")
    yield


def _login(username, password):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    return c, r


def _admin_client():
    c, r = _login(ADMIN["username"], ADMIN["password"])
    assert r.status_code == 200, r.text
    return c, r.json()["csrf_token"]


def test_setup_login_csrf_and_permissions(auth_on):
    c = TestClient(app)
    st = c.get("/api/auth/status").json()
    assert st["auth_enabled"] is True
    if st["setup_required"]:
        r = c.post("/api/auth/setup", json=ADMIN)
        assert r.status_code == 201, r.text
        assert r.json()["user"]["role"] == "super_admin"
        csrf = r.json()["csrf_token"]
    else:
        c, csrf = _admin_client()
    # Unauthenticated API access is refused.
    anon = TestClient(app)
    assert anon.get("/api/students").status_code == 401
    assert anon.get("/health").status_code == 200
    # Mutation without CSRF token is refused; with token it works.
    assert c.post("/api/classes", json={"name": "NoCsrf", "monthly_fee": 10}).status_code == 403
    r = c.post("/api/classes", json={"name": "AuthClass", "monthly_fee": 100},
               headers={"X-CSRF-Token": csrf})
    assert r.status_code == 201, r.text
    _state["csrf"] = csrf
    # Create secretary + readonly users.
    for username, role in [("secretary1", "secretary"), ("reader1", "readonly")]:
        r = c.post("/api/auth/users",
                   json={"username": username, "password": "user-password-123",
                         "role": role, "display_name": username},
                   headers={"X-CSRF-Token": csrf})
        assert r.status_code in (201, 409), r.text
    # Read-only cannot write; secretary cannot manage users or backups.
    rc, rr = _login("reader1", "user-password-123")
    assert rr.status_code == 200
    rcsrf = rr.json()["csrf_token"]
    assert rc.get("/api/students").status_code == 200
    assert rc.post("/api/students", json={"first_name": "X", "last_name": "Y"},
                   headers={"X-CSRF-Token": rcsrf}).status_code == 403
    sc, sr = _login("secretary1", "user-password-123")
    scsrf = sr.json()["csrf_token"]
    assert sc.get("/api/auth/users").status_code == 403
    assert sc.post("/api/system/backup", headers={"X-CSRF-Token": scsrf}).status_code == 403
    # Login history is recorded.
    hist = c.get("/api/auth/login-history").json()
    assert any(h["username"] == "admin" and h["success"] for h in hist)


def test_brute_force_lockout(auth_on):
    c, csrf = _admin_client()
    c.post("/api/auth/users",
           json={"username": "victim1", "password": "victim-password-123",
                 "role": "readonly"}, headers={"X-CSRF-Token": csrf})
    for _ in range(5):
        _, r = _login("victim1", "wrong-password")
        assert r.status_code == 401
    _, r = _login("victim1", "victim-password-123")
    assert r.status_code == 429


def test_fee_snapshot_history_not_rewritten():
    c = client.post("/api/classes", json={"name": "FeeHist", "monthly_fee": 300}).json()
    s = client.post("/api/students", json={
        "first_name": "Hist", "last_name": "Fee", "class_id": c["id"],
        "enrolled_on": "2026-01-05"}).json()
    p = client.post("/api/payments", json={
        "student_id": s["id"], "amount": 300, "month": "2026-01",
        "paid_at": "2026-01-10"}).json()
    assert p["fee"] == 300 and p["remaining"] == 0
    # Fee rises to 350 from March only.
    client.put(f"/api/classes/{c['id']}", json={
        "name": "FeeHist", "monthly_fee": 350, "fee_effective_month": "2026-03"})
    feb = [x for x in client.get("/api/payments/unpaid?month=2026-02").json()
           if x["id"] == s["id"]]
    mar = [x for x in client.get("/api/payments/unpaid?month=2026-03").json()
           if x["id"] == s["id"]]
    assert feb and feb[0]["fee"] == 300 and feb[0]["remaining"] == 300
    assert mar and mar[0]["fee"] == 350 and mar[0]["remaining"] == 350
    jan = [x for x in client.get("/api/payments/unpaid?month=2026-01").json()
           if x["id"] == s["id"]]
    assert not jan  # January stays settled at the old fee


def test_payment_integrity_idempotency_cancel_receipt_sequence():
    c = client.post("/api/classes", json={"name": "PayInt", "monthly_fee": 200,
                                          "capacity": 1}).json()
    s = client.post("/api/students", json={
        "first_name": "Pay", "last_name": "Integrity", "class_id": c["id"],
        "enrolled_on": "2026-09-01"}).json()
    # Capacity: class full (1/1).
    r = client.post("/api/students", json={
        "first_name": "Second", "last_name": "Student", "class_id": c["id"]})
    assert r.status_code == 409
    # Pre-enrollment and invalid method rejected.
    assert client.post("/api/payments", json={
        "student_id": s["id"], "amount": 200, "month": "2026-08"}).status_code == 422
    assert client.post("/api/payments", json={
        "student_id": s["id"], "amount": 200, "month": "2026-09",
        "method": "bitcoin"}).status_code == 422
    # Idempotency: same key returns the same payment, no duplicate.
    h = {"Idempotency-Key": "test-key-payint-1"}
    p1 = client.post("/api/payments", json={
        "student_id": s["id"], "amount": 200, "month": "2026-09"}, headers=h)
    p2 = client.post("/api/payments", json={
        "student_id": s["id"], "amount": 200, "month": "2026-09"}, headers=h)
    assert p1.status_code == p2.status_code == 201
    assert p1.json()["id"] == p2.json()["id"]
    pays = client.get(f"/api/payments?month=2026-09&student_id={s['id']}").json()
    assert len(pays) == 1
    # Cancel: record preserved, excluded from totals, receipt marked.
    receipt_no = p1.json()["receipt_no"]
    r = client.post(f"/api/payments/{p1.json()['id']}/cancel",
                    json={"reason": "Erreur de saisie"})
    assert r.json()["cancelled"] == p1.json()["id"]
    arch = client.get("/api/payments/archive?year=2026&month=09&q=Integrity").json()
    assert arch["count"] == 0 and arch["cancelled_count"] == 1
    assert "ANNULÉ" in client.get(f"/api/payments/{p1.json()['id']}/receipt").text
    # Receipt number never reused after cancellation.
    p3 = client.post("/api/payments", json={
        "student_id": s["id"], "amount": 200, "month": "2026-09"}).json()
    assert p3["receipt_no"] != receipt_no
    # Archived student: payment refused, then restore works.
    client.delete(f"/api/students/{s['id']}")  # has payments -> archived
    assert client.post("/api/payments", json={
        "student_id": s["id"], "amount": 200, "month": "2026-10"}).status_code == 422
    archived = client.get("/api/students/archived").json()
    assert any(x["id"] == s["id"] for x in archived)
    assert client.post(f"/api/students/{s['id']}/restore").status_code == 200


def test_backup_checksums_verify_and_restore():
    status = backup.create_backup("manual")
    name = status["last_backup"]
    assert name
    check = restore.verify_backup(name)
    assert check["ok"], check
    assert check["manifest"]["files"]["ecole.db"]["sha256"]
    # Corrupted archive is detected.
    d = backup.backup_dir()
    corrupt = d / "ecole-backup-20990101-000000-manual.zip"
    with zipfile.ZipFile(corrupt, "w") as z:
        z.writestr("ecole.db", b"not a database")
        z.writestr("manifest.json", "{}")
    try:
        assert restore.verify_backup(corrupt.name)["ok"] is False
        with pytest.raises(ValueError):
            restore.restore_backup(corrupt.name)
    finally:
        corrupt.unlink()
    # Restore round-trip: marker created after backup disappears.
    marker = client.post("/api/classes", json={"name": "RestoreMarker",
                                               "monthly_fee": 1}).json()
    result = restore.restore_backup(name)
    assert result["ok"] and result["safety_backup"]
    init()
    names = [c["name"] for c in client.get("/api/classes").json()]
    assert "RestoreMarker" not in names


def test_encrypted_backup_and_second_destination(monkeypatch, tmp_path):
    monkeypatch.setenv("ECOLE_BACKUP_PASSWORD", "backup-password-123")
    monkeypatch.setenv("ECOLE_BACKUP_DIR2", str(tmp_path / "offsite"))
    status = backup.create_backup("manual")
    name = status["last_backup"]
    assert name.endswith(".zip.enc"), name
    assert (tmp_path / "offsite" / name).exists()
    check = restore.verify_backup(name)
    assert check["ok"], check
    # Wrong password cannot verify.
    monkeypatch.setenv("ECOLE_BACKUP_PASSWORD", "wrong-password")
    assert restore.verify_backup(name)["ok"] is False


def test_localhost_default_and_frontend_auth():
    from app import config
    assert config.host() == "127.0.0.1"
    html = client.get("/").text
    assert "authOverlay" in html and "Connexion" in html
    assert "Présence" not in html.split("tab-dashboard")[0].split("<nav")[1]
    js = client.get("/static/app.js").text
    assert "bootstrapAuth" in js and "X-CSRF-Token" in js
    assert "restoreBackup" in js and "refreshUsers" in js
    # WhatsApp features preserved in frontend.
    assert "waDirectSend" in js and "sendWaReminder" in js and "waAuto" in js
