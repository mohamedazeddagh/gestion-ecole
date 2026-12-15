"""Load test: seed N students + payments in a TEMP database and time the
main endpoints. Never touches the production database.

Usage: python tools/load_test.py [200 1000 5000 10000]
"""
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def run(n):
    tmp = tempfile.mkdtemp(prefix=f"ecole-load-{n}-")
    os.environ["ECOLE_DB"] = str(Path(tmp) / "ecole.db")
    os.environ["ECOLE_BACKUP_DIR"] = str(Path(tmp) / "backups")
    os.environ["ECOLE_AUTH"] = "0"
    os.environ["ECOLE_SEED"] = "0"
    for mod in list(sys.modules):
        if mod.startswith("app"):
            del sys.modules[mod]
    from app.main import app, init
    init()
    c = sqlite3.connect(os.environ["ECOLE_DB"])
    now = "2026-09-01T08:00:00"
    c.execute("INSERT INTO classes(id,name,monthly_fee,active) VALUES(1,'Load',300,1)")
    students = [(i, f"Prenom{i}", f"Nom{i:05d}", 1, "Parent", f"06{i:08d}",
                 "2026-09-01", "2026-09-01", now, 1, f"ETU-{i:04d}")
                for i in range(1, n + 1)]
    c.executemany("""INSERT INTO students(id,first_name,last_name,class_id,parent_name,
        parent_phone,enrolled_on,enrolled_at,created_at,active,reference)
        VALUES(?,?,?,?,?,?,?,?,?,?,?)""", students)
    c.executemany("INSERT INTO student_classes(student_id,class_id) VALUES(?,1)",
                  [(i,) for i in range(1, n + 1)])
    payments = [(i, "2026-12", 300, "especes", "2026-12-05", f"REC-202612-{i:04d}",
                 "paid", 300, 0) for i in range(1, n // 2 + 1)]
    c.executemany("""INSERT INTO payments(student_id,month,amount,method,paid_at,
        receipt_no,status,fee_snapshot,remaining_after) VALUES(?,?,?,?,?,?,?,?,?)""",
        payments)
    c.commit(); c.close()

    from fastapi.testclient import TestClient
    client = TestClient(app)
    results = {}
    for name, url in [
        ("students_page", "/api/students?active=true&limit=100&offset=0"),
        ("students_search", "/api/students?active=true&q=Nom001"),
        ("dashboard", "/api/dashboard?month=2026-12"),
        ("unpaid", "/api/payments/unpaid?month=2026-12"),
        ("export_students_csv", "/api/export/students?format=csv"),
        ("health", "/api/system/health"),
    ]:
        t0 = time.perf_counter()
        r = client.get(url)
        results[name] = (round((time.perf_counter() - t0) * 1000), r.status_code)
    db_mb = round(Path(os.environ["ECOLE_DB"]).stat().st_size / 1e6, 2)
    print(f"N={n} db={db_mb}MB " + " ".join(f"{k}={v[0]}ms/{v[1]}" for k, v in results.items()))
    return results


if __name__ == "__main__":
    for n in [int(x) for x in sys.argv[1:]] or [200, 1000, 5000, 10000]:
        run(n)
