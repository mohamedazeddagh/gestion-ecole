"""Stage 4: import/export, health."""
import base64

from fastapi.testclient import TestClient

from app.main import app, init

init()
client = TestClient(app)


def _b64(text):
    return base64.b64encode(text.encode()).decode()


def test_export_and_template():
    r = client.get("/api/export/students?format=csv")
    assert r.status_code == 200 and "first_name" in r.text
    r = client.get("/api/export/students?format=xlsx")
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r = client.get("/api/export/payments?format=csv")
    assert "receipt_no" in r.text
    r = client.get("/api/import/students/template?format=csv")
    assert "class_name" in r.text
    assert client.get("/api/export/unknown").status_code == 404


def test_import_preview_commit_duplicates_errors():
    csv_text = ("prenom;nom;classe;parent;telephone;date_inscription\n"
                "Import;Un;ClsImport;Maman;0699999991;2026-09-01\n"
                "Import;Deux;ClsImport;Papa;0699999992;2026-09-01\n")
    payload = {"filename": "eleves.csv", "content_base64": _b64(csv_text)}
    prev = client.post("/api/import/students/preview", json=payload).json()
    assert prev["summary"] == {"new": 2, "duplicate": 0, "error": 0}
    assert prev["rows"][0]["will_create_class"] is True
    res = client.post("/api/import/students", json=payload).json()
    assert res["created"] == 2 and res["classes_created"] == 1
    assert res["backup_before_import"]
    # Re-import same file: duplicates skipped, nothing created.
    prev2 = client.post("/api/import/students/preview", json=payload).json()
    assert prev2["summary"]["duplicate"] == 2
    res2 = client.post("/api/import/students", json=payload).json()
    assert res2["created"] == 0 and res2["skipped_duplicates"] == 2
    # Update mode touches duplicates.
    res3 = client.post("/api/import/students",
                       json={**payload, "mode": "update"}).json()
    assert res3["updated"] == 2
    # Error row blocks the whole import (rollback semantics).
    bad = ("prenom;nom;classe\n;SansPrenom;ClsImport\n"
           "NeDoitPas;EtreCree;ClsImport\n")
    r = client.post("/api/import/students",
                    json={"filename": "bad.csv", "content_base64": _b64(bad)})
    assert r.status_code == 422
    names = [s["last_name"] for s in client.get("/api/students?active=true&q=EtreCree").json()]
    assert "EtreCree" not in names


def test_import_xlsx_roundtrip_and_health():
    xlsx = client.get("/api/import/students/template?format=xlsx").content
    payload = {"filename": "modele.xlsx",
               "content_base64": base64.b64encode(xlsx).decode()}
    prev = client.post("/api/import/students/preview", json=payload).json()
    assert prev["total"] == 1 and prev["summary"]["error"] == 0
    h = client.get("/api/system/health").json()
    assert h["ok"] is True and h["db_integrity"] == "ok"
    assert h["counts"]["students"] >= 2
    assert h["version"].startswith("2.")
    js = client.get("/static/app.js").text
    assert "previewImport" in js and "runImport" in js
