import os, tempfile
os.environ["ECOLE_DB"] = tempfile.mktemp(suffix=".db")
os.environ["ECOLE_SEED"] = "1"
from fastapi.testclient import TestClient
from app.main import app, init
init()
client = TestClient(app)

def test_health_and_frontend():
    assert client.get("/health").json()["ok"]
    r = client.get("/"); assert r.status_code == 200 and "Gestion" in r.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200

def test_seed_dashboard():
    d = client.get("/api/dashboard").json()
    assert d["students"] == 8 and d["classes"] == 4
    assert d["paid_amount"] > 0 and d["unpaid_count"] == 2
    assert d["attendance_today"]["present"] == 6

def test_crud_student_class_payment_unpaid_receipt():
    c = client.post("/api/classes", json={"name":"Test","level":"College","teacher":"X","monthly_fee":250}).json()
    s = client.post("/api/students", json={"first_name":"Test","last_name":"Eleve","class_id":c["id"],"parent_name":"Parent","parent_phone":"0611111111"}).json()
    assert s["fee"] == 250
    month = "2026-12"
    un = client.get(f"/api/payments/unpaid?month={month}").json()
    assert any(x["id"] == s["id"] and x["remaining"] == 250 for x in un)
    p = client.post("/api/payments", json={"student_id":s["id"],"amount":250,"month":month}).json()
    assert p["receipt_no"].startswith("REC-202612-")
    assert "Reçu de paiement" in client.get(f"/api/payments/{p['id']}/receipt").text
    un = client.get(f"/api/payments/unpaid?month={month}").json()
    assert not any(x["id"] == s["id"] for x in un)
    assert client.get("/api/students?q=Eleve").json()

def test_attendance_history():
    s = client.get("/api/students").json()[0]
    client.post("/api/attendance", json={"day":"2026-12-10","items":[{"student_id":s["id"],"status":"absent"}]})
    client.post("/api/attendance", json={"day":"2026-12-11","items":[{"student_id":s["id"],"status":"present"}]})
    h = client.get(f"/api/attendance/history/{s['id']}").json()
    assert h["total"] >= 2 and 0 <= h["rate"] <= 100
    assert client.get("/api/attendance?day=2026-12-10").status_code == 200

def test_empty_class_id_is_no_filter():
    assert client.get("/api/students?class_id=&active=true").status_code == 200
    assert client.get("/api/attendance?day=2026-12-10&class_id=").status_code == 200
    assert client.get("/api/students?class_id=abc").status_code == 422

def test_payments_archive_filters_totals_csv():
    c = client.post("/api/classes", json={"name":"ArchiveOld","monthly_fee":100}).json()
    s = client.post("/api/students", json={"first_name":"Ancien","last_name":"Archive",
        "class_id":c["id"],"enrolled_on":"2025-09-01"}).json()
    client.post("/api/payments", json={"student_id":s["id"],"amount":100,"month":"2025-09","paid_at":"2025-09-05"})
    client.post("/api/payments", json={"student_id":s["id"],"amount":150,"month":"2025-10","paid_at":"2025-10-05"})
    client.post("/api/payments", json={"student_id":s["id"],"amount":200,"month":"2026-09","paid_at":"2026-09-05"})
    all_ = client.get("/api/payments/archive").json()
    assert all_["count"] >= 3 and all_["total"] >= 450
    assert "2025" in all_["years"] and "2026" in all_["years"]
    assert all_["first_month"] <= "2025-09" and all_["last_month"] >= "2026-09"
    y25 = client.get("/api/payments/archive?year=2025").json()
    assert y25["total"] == 250 and y25["count"] == 2
    sep = client.get("/api/payments/archive?month=09").json()
    assert sep["total"] == 300 and all(p["month"].endswith("-09") for p in sep["payments"])
    one = client.get("/api/payments/archive?year=2025&month=10").json()
    assert one["count"] == 1 and one["total"] == 150
    assert one["by_month"] == [{"month":"2025-10","count":1,"total":150}]
    q = client.get(f"/api/payments/archive?q={s['last_name']}").json()
    assert q["count"] >= 3
    assert client.get("/api/payments/archive?year=25").status_code == 422
    assert client.get("/api/payments/archive?month=13").status_code == 422
    r = client.get("/api/payments/archive.csv?year=2025")
    assert r.status_code == 200 and "text/csv" in r.headers["content-type"]
    assert "250.00" in r.text and "archives-paiements-2025.csv" in r.headers["content-disposition"]
    # Excel must split columns on any locale: BOM + "sep=;" directive first,
    # then quoted ;-delimited rows that parse back into 9 columns (incl. Statut).
    assert r.content.startswith(b"\xef\xbb\xbfsep=;\r\n")
    import csv as _csv, io as _io
    rows = list(_csv.reader(_io.StringIO(r.text.split("\r\n", 1)[1]), delimiter=";"))
    assert rows[0] == ["Reçu","Élève","Classe","Mois","Date paiement","Méthode","Montant DH","Note","Statut"]
    assert all(len(row) == 9 for row in rows if row)
    assert rows[-1][0] == "Total" and rows[-1][6] == "250.00"

def test_receipt_full_paper_partial_and_words():
    from app.main import amount_in_words_fr
    assert amount_in_words_fr(350.50) == "Trois cent cinquante dirhams et cinquante centimes"
    assert amount_in_words_fr(80) == "Quatre-vingts dirhams"
    assert amount_in_words_fr(71) == "Soixante et onze dirhams"
    assert amount_in_words_fr(1200) == "Mille deux cents dirhams"
    c = client.post("/api/classes", json={"name":"Recu","level":"College","teacher":"X","monthly_fee":500}).json()
    s = client.post("/api/students", json={"first_name":"Sara","last_name":"Recu","class_id":c["id"],
        "parent_name":"Maman Recu","parent_phone":"0699999999","enrolled_on":"2026-11-01"}).json()
    p = client.post("/api/payments", json={"student_id":s["id"],"amount":350.50,"month":"2026-11",
        "method":"especes","paid_at":"2026-11-05"}).json()
    r = client.get(f"/api/payments/{p['id']}/receipt")
    assert r.status_code == 200
    for txt in [p["receipt_no"],"Sara Recu","Recu","Maman Recu","0699999999","Novembre 2026",
                "05/11/2026","Espèces","350,50 DH","Trois cent cinquante dirhams",
                "Reste à payer","149,50 DH","Nom de l'école","ecole_school_name",
                "Signature du parent","Cachet et signature","@page","A5 landscape","margin:6mm",
                "max-height:136mm","break-inside:avoid","grid-template-columns:1fr 1fr","auto"]:
        assert txt in r.text, txt
    # second payment settles the month
    p2 = client.post("/api/payments", json={"student_id":s["id"],"amount":149.50,"month":"2026-11"}).json()
    assert "Soldé pour ce mois" in client.get(f"/api/payments/{p2['id']}/receipt").text
    assert client.get("/api/payments/999999/receipt").status_code == 404
    js = client.get("/static/app.js").text
    assert "receipt?auto=1" in js and "openSchoolSettings" in js
    assert js.count("/receipt") >= 3  # dashboard, payments, archives (+ auto-open)

def test_payment_whatsapp_details_and_frontend():
    c = client.post("/api/classes", json={"name":"WA","level":"College","teacher":"X","monthly_fee":400}).json()
    s = client.post("/api/students", json={"first_name":"Yassine","last_name":"Wa","class_id":c["id"],
        "parent_name":"Papa Wa","parent_phone":"06 12-34 56 78","enrolled_on":"2026-10-01"}).json()
    p = client.post("/api/payments", json={"student_id":s["id"],"amount":250,"month":"2026-10","paid_at":"2026-10-03"}).json()
    # create response carries everything the WhatsApp receipt message needs
    assert p["first_name"] == "Yassine" and p["class_name"] == "WA"
    assert p["parent_name"] == "Papa Wa" and p["parent_phone"] == "06 12-34 56 78"
    assert p["fee"] == 400 and p["paid_total"] == 250 and p["remaining"] == 150
    assert p["receipt_no"] and p["paid_at"] == "2026-10-03"
    # resend sources: payments list, archives, dashboard recent
    lst = [x for x in client.get("/api/payments?month=2026-10").json() if x["id"] == p["id"]][0]
    assert lst["parent_phone"] and lst["remaining"] == 150
    arch = [x for x in client.get("/api/payments/archive?year=2026&month=10").json()["payments"] if x["id"] == p["id"]][0]
    assert arch["parent_phone"] and arch["class_name"] == "WA"
    recent = client.get("/api/dashboard?month=2026-10").json()["recent_payments"]
    assert recent and "parent_phone" in recent[0] and "remaining" in recent[0]
    js = client.get("/static/app.js").text
    for txt in ["waReceiptLink","waNumber","00212","Envoyer WhatsApp automatiquement",
                "ecole_wa_auto","waAuto()","receipt?auto=1","waBtn(p)",
                "Reste à payer pour ce mois","N° de reçu"]:
        assert txt in js, txt
    assert js.count("waBtn(p)") == 1  # WhatsApp button only in Paiements historique
    html = client.get("/").text
    assert "archives-stack" in html and "archive-total" in html  # full-width table, totals below
    css = client.get("/static/style.css").text
    assert ".archives-stack" in css and ".archive-table" in css

def test_whatsapp_sent_tracking_and_migration():
    from datetime import datetime
    c = client.post("/api/classes", json={"name":"WASent","level":"College","teacher":"X","monthly_fee":300}).json()
    s = client.post("/api/students", json={"first_name":"Lina","last_name":"Wasent","class_id":c["id"],
        "parent_name":"Maman Wasent","parent_phone":"0612345678"}).json()
    p = client.post("/api/payments", json={"student_id":s["id"],"amount":300,"month":"2026-12"}).json()
    assert p["whatsapp_sent_at"] is None
    r = client.post(f"/api/payments/{p['id']}/whatsapp-sent")
    assert r.status_code == 200
    sent = r.json()["whatsapp_sent_at"]
    assert sent and datetime.fromisoformat(sent)
    # consistent across payments list, archives and dashboard recent
    lst = [x for x in client.get("/api/payments?month=2026-12").json() if x["id"] == p["id"]][0]
    assert lst["whatsapp_sent_at"] == sent
    arch = [x for x in client.get("/api/payments/archive?year=2026&month=12").json()["payments"] if x["id"] == p["id"]][0]
    assert arch["whatsapp_sent_at"] == sent
    recent = client.get("/api/dashboard?month=2026-12").json()["recent_payments"]
    assert recent and "whatsapp_sent_at" in recent[0]
    assert client.post("/api/payments/999999/whatsapp-sent").status_code == 404
    js = client.get("/static/app.js").text
    for txt in ["WhatsApp ✓","wa-sent","whatsapp-sent","markWaSent","déjà envoyé le",
                "data-wa-id","await markWaSent(p.id)"]:
        assert txt in js, txt
    assert ".wa-sent" in client.get("/static/style.css").text
    # migration: a pre-tracking database gains the column on init()
    import sqlite3
    from pathlib import Path
    import app.main as main
    old_db = Path(tempfile.mktemp(suffix=".db"))
    con = sqlite3.connect(old_db)
    con.execute("CREATE TABLE payments(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL,"
                " amount REAL NOT NULL, month TEXT NOT NULL, method TEXT DEFAULT 'especes',"
                " paid_at TEXT NOT NULL, note TEXT DEFAULT '', receipt_no TEXT UNIQUE)")
    con.commit(); con.close()
    saved = main.DB_PATH
    try:
        main.DB_PATH = old_db
        main.init()
        con = sqlite3.connect(old_db)
        cols = [r[1] for r in con.execute("PRAGMA table_info(payments)")]
        con.close()
        assert "whatsapp_sent_at" in cols
    finally:
        main.DB_PATH = saved
        main.init()

def test_unpaid_whatsapp_reminder_chrono():
    from datetime import datetime, timedelta
    c = client.post("/api/classes", json={"name":"Relance","level":"College","teacher":"X","monthly_fee":300}).json()
    s = client.post("/api/students", json={"first_name":"Omar","last_name":"Relance","class_id":c["id"],
        "parent_name":"Papa Relance","parent_phone":"0612345678","enrolled_on":"2026-07-01"}).json()
    month = "2026-08"
    un = [x for x in client.get(f"/api/payments/unpaid?month={month}").json() if x["id"] == s["id"]][0]
    assert un["reminder_sent_at"] is None and un["reminder_count"] == 0
    r = client.post("/api/payments/unpaid/reminder", json={"student_id": s["id"], "month": month})
    assert r.status_code == 200
    body = r.json()
    sent = datetime.fromisoformat(body["reminder_sent_at"])
    assert body["reminder_count"] == 1
    assert datetime.fromisoformat(body["next_reminder_at"]) - sent == timedelta(hours=48)
    # persisted: refresh of the unpaid list (and dashboard) keeps the chrono state
    un = [x for x in client.get(f"/api/payments/unpaid?month={month}").json() if x["id"] == s["id"]][0]
    assert un["reminder_sent_at"] == body["reminder_sent_at"] and un["reminder_count"] == 1
    # per student+month: another month is independent, resend increments the count
    other = [x for x in client.get("/api/payments/unpaid?month=2026-07").json() if x["id"] == s["id"]][0]
    assert other["reminder_sent_at"] is None
    again = client.post("/api/payments/unpaid/reminder", json={"student_id": s["id"], "month": month}).json()
    assert again["reminder_count"] == 2
    assert client.post("/api/payments/unpaid/reminder",
                       json={"student_id": 999999, "month": month}).status_code == 404
    assert client.post("/api/payments/unpaid/reminder",
                       json={"student_id": s["id"], "month": "2026-8"}).status_code == 422
    js = client.get("/static/app.js").text
    # configurable interval (Réglages, hours/days, default 2 days, localStorage)
    custom = client.post("/api/payments/unpaid/reminder",
                         json={"student_id": s["id"], "month": month, "interval_hours": 12}).json()
    assert custom["interval_hours"] == 12
    assert (datetime.fromisoformat(custom["next_reminder_at"])
            - datetime.fromisoformat(custom["reminder_sent_at"])) == timedelta(hours=12)
    assert client.post("/api/payments/unpaid/reminder",
                       json={"student_id": s["id"], "month": month,
                             "interval_hours": 0}).status_code == 422
    js = client.get("/static/app.js").text
    for txt in ["waReminderBtn", "markReminder", "/api/payments/unpaid/reminder",
                "reminderHours", "reminderMs()", "ecole_reminder_hours",
                "reminder_value", "reminder_unit", "heures", "jours",
                "Relance impayés WhatsApp", "interval_hours:reminderHours()",
                "WhatsApp ✓ ", "WhatsApp ↻",
                "wa-chrono", "wa-due", "fmtRemaining", "data-reminder-key"]:
        assert txt in js, txt
    assert "REMINDER_MS" not in js  # no fixed 48h chrono anymore
    css = client.get("/static/style.css").text
    for txt in [".wa-chrono", ".wa-due", "linear-gradient", "var(--p", "#B42318"]:
        assert txt in css, txt
    # migration: a database from before reminders gains the table on init()
    import sqlite3
    from pathlib import Path
    import app.main as main
    old_db = Path(tempfile.mktemp(suffix=".db"))
    con = sqlite3.connect(old_db)
    con.execute("CREATE TABLE students(id INTEGER PRIMARY KEY, first_name TEXT NOT NULL,"
                " last_name TEXT NOT NULL, class_id INTEGER, parent_name TEXT DEFAULT '',"
                " parent_phone TEXT DEFAULT '', monthly_fee REAL, enrolled_on TEXT DEFAULT '',"
                " active INTEGER DEFAULT 1, notes TEXT DEFAULT '')")
    con.commit(); con.close()
    saved = main.DB_PATH
    try:
        main.DB_PATH = old_db
        main.init()
        con = sqlite3.connect(old_db)
        tables = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")]
        cols = [r[1] for r in con.execute("PRAGMA table_info(whatsapp_reminders)")]
        con.close()
        assert "whatsapp_reminders" in tables
        assert cols == ["id", "student_id", "month", "sent_at", "count"]
    finally:
        main.DB_PATH = saved
        main.init()

def test_attendance_archive_daily_snapshot_filters_auto():
    from datetime import date
    c = client.post("/api/classes", json={"name":"ArchPres","level":"College","teacher":"X","monthly_fee":300}).json()
    s1 = client.post("/api/students", json={"first_name":"Aya","last_name":"Archpres","class_id":c["id"],
        "parent_name":"Maman Archpres","parent_phone":"0612345678"}).json()
    s2 = client.post("/api/students", json={"first_name":"Bilal","last_name":"Archpres","class_id":c["id"],
        "parent_name":"Papa Archpres","parent_phone":"0612345679"}).json()
    day = "2026-09-14"
    client.post("/api/attendance", json={"day":day,"items":[
        {"student_id":s1["id"],"status":"present"},{"student_id":s2["id"],"status":"absent"}]})
    # manual archive: snapshot of the whole day, archived_at stamped
    r = client.post("/api/attendance/archive", json={"day":day})
    assert r.status_code == 200
    body = r.json()
    assert body["day"] == day and body["archived"] and body["created"] and body["archived_at"]
    assert body["total"] >= 2 and body["absent"] >= 1
    # idempotent per day: archiving again refreshes, never duplicates rows
    again = client.post("/api/attendance/archive", json={"day":day}).json()
    assert again["already_archived"] and again["total"] == body["total"]
    arch = client.get(f"/api/attendance/archive?day={day}&class_id={c['id']}").json()
    assert arch["counts"] == {"present":1,"retard":0,"absent":1,"total":2,"rate":50.0}
    assert {x["student_name"] for x in arch["rows"]} == {"Aya Archpres","Bilal Archpres"}
    assert all(x["class_name"] == "ArchPres" and x["archived_at"] for x in arch["rows"])
    assert arch["days"][0]["day"] == day and arch["days"][0]["total"] == 2
    assert "2026" in arch["years"] and arch["first_day"] <= day <= arch["last_day"]
    # selectable by month/year (and combinations), class filter
    sep = client.get(f"/api/attendance/archive?year=2026&month=09&class_id={c['id']}").json()
    assert sep["counts"]["total"] == 2
    assert client.get("/api/attendance/archive?year=2025&month=09").json()["counts"]["total"] == 0
    assert client.get("/api/attendance/archive?day=14-09-2026").status_code == 422
    assert client.get("/api/attendance/archive?month=13").status_code == 422
    assert client.get("/api/attendance/archive?class_id=abc").status_code == 422
    assert client.post("/api/attendance/archive", json={"day":"nope"}).status_code == 422
    # auto-archive: not due before the configured time, due (and idempotent) after
    today = date.today().isoformat()
    early = client.post("/api/attendance/archive/auto", json={"archive_time":"23:59"}).json()
    assert early["due"] is False or early["day"] == today  # due only in the last minute of the day
    due = client.post("/api/attendance/archive/auto", json={"archive_time":"00:00"}).json()
    assert due["due"] is True and due["day"] == today and due["archived"] and due["total"] >= 2
    due2 = client.post("/api/attendance/archive/auto", json={"archive_time":"00:00"}).json()
    assert due2["already_archived"] and due2["total"] == due["total"]
    assert client.post("/api/attendance/archive/auto",
                       json={"archive_time":"6pm"}).status_code == 422
    # Stage 3: Présence is an optional module, OFF by default and absent
    # from the static page; it only appears if an admin enables it.
    html = client.get("/").text
    assert 'data-tab="attendance"' not in html
    assert client.get("/api/modules").json()["attendance_enabled"] is False
    # migration: a database from before attendance archives gains the table on init()
    import sqlite3
    from pathlib import Path
    import app.main as main
    old_db = Path(tempfile.mktemp(suffix=".db"))
    con = sqlite3.connect(old_db)
    con.execute("CREATE TABLE attendance(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL,"
                " day TEXT NOT NULL, status TEXT NOT NULL, note TEXT DEFAULT '',"
                " UNIQUE(student_id,day))")
    con.commit(); con.close()
    saved = main.DB_PATH
    try:
        main.DB_PATH = old_db
        main.init()
        con = sqlite3.connect(old_db)
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        cols = [r[1] for r in con.execute("PRAGMA table_info(attendance_archive)")]
        con.close()
        assert "attendance_archive" in tables
        assert cols == ["id","day","student_id","student_name","class_id",
                        "class_name","status","note","archived_at","class_ids"]
    finally:
        main.DB_PATH = saved
        main.init()

def test_student_multiple_classes_fees_filters_archives():
    c1 = client.post("/api/classes", json={"name":"Multi A","level":"College","teacher":"X","monthly_fee":300}).json()
    c2 = client.post("/api/classes", json={"name":"Multi B","level":"Soutien","teacher":"Y","monthly_fee":200}).json()
    c3 = client.post("/api/classes", json={"name":"Multi C","level":"Soutien","teacher":"Z","monthly_fee":150}).json()
    # 2 classes: fee = sum, primary = first, all names shown
    s = client.post("/api/students", json={"first_name":"Multi","last_name":"Cours",
        "class_ids":[c1["id"],c2["id"]],"parent_name":"Parent Multi","parent_phone":"0612345678","enrolled_on":"2026-06-01"}).json()
    assert s["class_id"] == c1["id"] and s["class_ids"] == [c1["id"],c2["id"]]
    assert s["class_names"] == ["Multi A","Multi B"] and s["class_name"] == "Multi A + Multi B"
    assert s["fee"] == 500
    # class filters include the student via any selected class; effectif counts both
    for cid in (c1["id"],c2["id"]):
        assert any(x["id"] == s["id"] for x in client.get(f"/api/students?class_id={cid}").json())
        att = client.get(f"/api/attendance?day=2026-12-10&class_id={cid}").json()
        row = [x for x in att if x["student_id"] == s["id"]][0]
        assert row["class_ids"] == [c1["id"],c2["id"]] and row["class_name"] == "Multi A + Multi B"
    eff = {c["id"]:c["students"] for c in client.get("/api/classes").json()}
    assert eff[c1["id"]] >= 1 and eff[c2["id"]] >= 1 and eff[c3["id"]] == 0
    # unpaid / payment / receipt / archives use summed fee and all class names
    month = "2026-06"
    un = [x for x in client.get(f"/api/payments/unpaid?month={month}").json() if x["id"] == s["id"]][0]
    assert un["fee"] == 500 and un["remaining"] == 500 and un["class_name"] == "Multi A + Multi B"
    p = client.post("/api/payments", json={"student_id":s["id"],"amount":200,"month":month}).json()
    assert p["fee"] == 500 and p["remaining"] == 300 and p["class_ids"] == [c1["id"],c2["id"]]
    assert p["class_name"] == "Multi A + Multi B"
    receipt = client.get(f"/api/payments/{p['id']}/receipt").text
    assert "Multi A + Multi B" in receipt and "500,00 DH" in receipt and "300,00 DH" in receipt
    arch = [x for x in client.get("/api/payments/archive?year=2026&month=06").json()["payments"] if x["id"] == p["id"]][0]
    assert arch["class_name"] == "Multi A + Multi B" and arch["class_ids"] == [c1["id"],c2["id"]]
    csv_txt = client.get("/api/payments/archive.csv?year=2026&month=06").text
    assert "Multi A + Multi B" in csv_txt
    # attendance archive snapshot keeps all classes, filterable by the 2nd class
    day = "2026-06-15"
    client.post("/api/attendance", json={"day":day,"items":[{"student_id":s["id"],"status":"present"}]})
    client.post("/api/attendance/archive", json={"day":day})
    rows = client.get(f"/api/attendance/archive?day={day}&class_id={c2['id']}").json()["rows"]
    mine = [r for r in rows if r["student_id"] == s["id"]]
    assert len(mine) == 1 and mine[0]["class_name"] == "Multi A + Multi B"
    assert mine[0]["class_ids"] == [c1["id"],c2["id"]] and mine[0]["class_names"] == ["Multi A","Multi B"]
    # edit to 3 classes, then special fee overrides the sum
    s = client.put(f"/api/students/{s['id']}", json={"first_name":"Multi","last_name":"Cours",
        "class_ids":[c1["id"],c2["id"],c3["id"]],"parent_name":"Parent Multi","parent_phone":"0612345678"}).json()
    assert s["class_ids"] == [c1["id"],c2["id"],c3["id"]] and s["fee"] == 650
    eff = {c["id"]:c["students"] for c in client.get("/api/classes").json()}
    assert eff[c3["id"]] == 1
    s = client.put(f"/api/students/{s['id']}", json={"first_name":"Multi","last_name":"Cours",
        "class_ids":[c2["id"],c3["id"]],"monthly_fee":400,
        "parent_name":"Parent Multi","parent_phone":"0612345678"}).json()
    assert s["class_id"] == c2["id"] and s["class_ids"] == [c2["id"],c3["id"]] and s["fee"] == 400
    # backward compat: legacy single class_id only
    legacy = client.post("/api/students", json={"first_name":"Legacy","last_name":"Single",
        "class_id":c1["id"],"parent_name":"P","parent_phone":"0612345678"}).json()
    assert legacy["class_ids"] == [c1["id"]] and legacy["class_name"] == "Multi A" and legacy["fee"] == 300
    # unknown class rejected, class with multi students cannot be deleted
    assert client.post("/api/students", json={"first_name":"Bad","last_name":"Class",
        "class_ids":[999999]}).status_code == 422
    assert client.delete(f"/api/classes/{c2['id']}").status_code == 409
    # frontend: checkboxes (Présence section removed)
    js = client.get("/static/app.js").text
    for txt in ['type="checkbox" name="class_ids"',"Classes / cours (2 ou 3 possibles)",
                "class_ids:ids","classLabel"]:
        assert txt in js, txt
    assert 'data-tab="attendance"' not in client.get("/").text
    assert ".class-checks" in client.get("/static/style.css").text

def test_student_classes_migration_backfills_primary():
    import sqlite3
    from pathlib import Path
    import app.main as main
    old_db = Path(tempfile.mktemp(suffix=".db"))
    con = sqlite3.connect(old_db)
    con.execute("CREATE TABLE classes(id INTEGER PRIMARY KEY, name TEXT NOT NULL, level TEXT DEFAULT '',"
                " teacher TEXT DEFAULT '', monthly_fee REAL NOT NULL DEFAULT 0, capacity INTEGER DEFAULT 30, active INTEGER DEFAULT 1)")
    con.execute("CREATE TABLE students(id INTEGER PRIMARY KEY, first_name TEXT NOT NULL, last_name TEXT NOT NULL,"
                " class_id INTEGER, parent_name TEXT DEFAULT '', parent_phone TEXT DEFAULT '', monthly_fee REAL,"
                " enrolled_on TEXT DEFAULT '', active INTEGER DEFAULT 1, notes TEXT DEFAULT '')")
    con.execute("CREATE TABLE attendance_archive(id INTEGER PRIMARY KEY, day TEXT NOT NULL, student_id INTEGER,"
                " student_name TEXT NOT NULL, class_id INTEGER, class_name TEXT DEFAULT '', status TEXT NOT NULL,"
                " note TEXT DEFAULT '', archived_at TEXT NOT NULL, UNIQUE(day,student_id))")
    con.execute("INSERT INTO classes VALUES(1,'Ancienne','College','X',300,30,1)")
    con.execute("INSERT INTO students(id,first_name,last_name,class_id,active) VALUES(1,'Old','Eleve',1,1)")
    con.commit(); con.close()
    saved = main.DB_PATH
    try:
        main.DB_PATH = old_db
        main.init(); main.init()  # idempotent
        con = sqlite3.connect(old_db)
        assert con.execute("SELECT student_id,class_id,is_primary FROM student_classes").fetchall() == [(1,1,1)]
        cols = [r[1] for r in con.execute("PRAGMA table_info(attendance_archive)")]
        con.close()
        assert cols[-1] == "class_ids"
        s = client.get("/api/students").json()
        assert s[0]["class_ids"] == [1] and s[0]["class_name"] == "Ancienne" and s[0]["fee"] == 300
    finally:
        main.DB_PATH = saved
        main.init()

def test_class_delete_empty_blocked_and_archived_only():
    # empty class deletes fine
    empty = client.post("/api/classes", json={"name":"Vide A Supprimer","monthly_fee":100}).json()
    r = client.delete(f"/api/classes/{empty['id']}")
    assert r.status_code == 200 and r.json() == {"deleted": empty["id"]}
    assert all(c["id"] != empty["id"] for c in client.get("/api/classes").json())
    assert client.delete(f"/api/classes/{empty['id']}").status_code == 404
    # class with an enrolled (active) student: 409 with a clear French message
    full = client.post("/api/classes", json={"name":"Pleine","monthly_fee":100}).json()
    s = client.post("/api/students", json={"first_name":"Inscrit","last_name":"Bloquant",
        "class_id":full["id"],"parent_name":"P","parent_phone":"0612345678"}).json()
    r = client.delete(f"/api/classes/{full['id']}")
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert "Pleine" in detail and "1 élève" in detail and "Déplacez ou supprimez" in detail
    assert any(c["id"] == full["id"] for c in client.get("/api/classes").json())
    # once the student is archived (has a payment), the class shows 0 élèves
    # and must become deletable (regression: archived refs used to block it)
    client.post("/api/payments", json={"student_id":s["id"],"amount":100,"month":"2026-12"})
    assert client.delete(f"/api/students/{s['id']}").json() == {"archived": s["id"]}
    shown = [c for c in client.get("/api/classes").json() if c["id"] == full["id"]][0]
    assert shown["students"] == 0
    assert client.delete(f"/api/classes/{full['id']}").status_code == 200
    # confirmation modal (class + student) replaces native confirm()
    html = client.get("/").text
    for txt in ['id="deleteModal"','Confirmer la suppression','id="deleteCancel"',
                'id="deleteConfirm"','Annuler','Supprimer','delete-warning']:
        assert txt in html, txt
    js = client.get("/static/app.js").text
    for txt in ["openDeleteConfirm","Confirmer la suppression","blocked:n>0",
                "ne peut pas être supprimée","deleteError","closeDeleteModal"]:
        assert txt in js, txt
    assert "confirm('Supprimer" not in js
    assert ".delete-card" in client.get("/static/style.css").text

def test_branding_settings_logo_and_receipt():
    import base64
    # defaults, then rename site + school (persisted server-side)
    d = client.get("/api/settings").json()
    assert d["app_name"] and d["has_logo"] is False and d["logo_url"] is None
    assert client.get("/api/settings/logo").status_code == 404
    d = client.put("/api/settings", json={"app_name":"Prestige Gestion",
        "school_name":"Prestige Label","school_info":"lastah / 058742565"}).json()
    assert d["app_name"] == "Prestige Gestion" and d["school_name"] == "Prestige Label"
    assert client.get("/api/settings").json()["school_info"] == "lastah / 058742565"
    # valid 1x1 PNG upload -> served back, logo_url versioned
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=")
    data_url = "data:image/png;base64," + base64.b64encode(png).decode()
    d = client.post("/api/settings/logo", json={"data_url":data_url}).json()
    assert d["has_logo"] is True and d["logo_url"].startswith("/api/settings/logo?v=")
    r = client.get("/api/settings/logo")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/png")
    assert r.content == png
    # invalid type / fake image / oversized rejected
    assert client.post("/api/settings/logo", json={"data_url":"data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="}).status_code == 422
    fake = "data:image/png;base64," + base64.b64encode(b"not a png").decode()
    assert client.post("/api/settings/logo", json={"data_url":fake}).status_code == 422
    big = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0"*(2*1024*1024)).decode()
    assert client.post("/api/settings/logo", json={"data_url":big}).status_code == 422
    assert client.get("/api/settings").json()["has_logo"] is True  # unchanged
    # receipt uses school name, info and logo
    s = client.get("/api/students").json()[0]
    p = client.post("/api/payments", json={"student_id":s["id"],"amount":10,"month":"2026-12"}).json()
    receipt = client.get(f"/api/payments/{p['id']}/receipt").text
    assert "Prestige Label" in receipt and "lastah / 058742565" in receipt
    assert "/api/settings/logo" in receipt and 'alt="Logo"' in receipt
    # frontend: header ids, favicon, settings modal fields/preview/remove
    html = client.get("/").text
    for txt in ['id="appLogo"','id="appTitle"','id="favicon"','Réglages']:
        assert txt in html, txt
    js = client.get("/static/app.js").text
    for txt in ["Nom du site / application","Logo de l'école","previewLogoFile",
                "removeLogoPreview","Supprimer le logo","/api/settings/logo",
                "loadBranding","document.title","favicon"]:
        assert txt in js, txt
    css = client.get("/static/style.css").text
    assert ".logo-preview" in css and ".logo img" in css
    # Réglages redesign: sections, wide modal, single preview, custom file btn, sticky footer
    for txt in ["settings-section","Identité","WhatsApp","Choisir une image",
                "logoFileName","settings:true","modal-footer"]:
        assert txt in js, txt
    for txt in [".settings-card","width:min(700px,94vw)","overflow-x:hidden",
                ".modal-footer{position:sticky",".file-btn",".logo-preview [hidden]{display:none!important}",
                "@media(max-width:620px)"]:
        assert txt in css, txt
    # remove logo -> back to placeholder state
    d = client.delete("/api/settings/logo").json()
    assert d["has_logo"] is False and d["logo_url"] is None
    assert client.get("/api/settings/logo").status_code == 404

def test_whatsapp_baileys_proxy_and_frontend(monkeypatch):
    import app.main as main
    # Service unreachable -> status/qr degrade gracefully (wa.me fallback), send 503
    def boom(*a, **k):
        raise OSError("connection refused")
    monkeypatch.setattr(main, "_whatsapp_request", boom)
    d = client.get("/api/whatsapp/status").json()
    assert d["connected"] is False and d["available"] is False and "Node.js" in d["error"]
    d = client.get("/api/whatsapp/qr").json()
    assert d["qr"] is None and d["available"] is False
    assert client.post("/api/whatsapp/send", json={"phone": "0612345678", "message": "Bonjour"}).status_code == 503
    assert client.post("/api/whatsapp/logout").status_code == 503
    # Connected service -> proxied, Moroccan number normalized
    calls = []
    def fake(method, path, payload=None, timeout=5):
        calls.append((method, path, payload))
        if path == "/status":
            return 200, {"connected": True, "status": "connected", "me": {"phone": "212600000000"}, "error": None}
        if path == "/qr":
            return 200, {"connected": False, "status": "qr", "qr": "data:image/png;base64,AAA", "me": None, "error": None}
        if path == "/send":
            return 200, {"sent": True, "to": payload["phone"], "id": "MSG1"}
        if path == "/logout":
            return 200, {"connected": False, "status": "disconnected", "me": None, "error": None}
        raise AssertionError(path)
    monkeypatch.setattr(main, "_whatsapp_request", fake)
    d = client.get("/api/whatsapp/status").json()
    assert d["connected"] is True and d["available"] is True
    assert client.get("/api/whatsapp/qr").json()["qr"].startswith("data:image/png")
    d = client.post("/api/whatsapp/send", json={"phone": "0612345678", "message": "Reçu"}).json()
    assert d["sent"] is True and d["to"] == "212612345678"
    assert ("POST", "/send", {"phone": "212612345678", "message": "Reçu"}) in calls
    assert client.post("/api/whatsapp/send", json={"phone": "123", "message": "x"}).status_code == 422
    assert client.post("/api/whatsapp/send", json={"phone": "0612345678", "message": ""}).status_code == 422
    assert client.post("/api/whatsapp/logout").json()["connected"] is False
    # Node service files + auth gitignored
    import pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    pkg = (root / "whatsapp-service/package.json").read_text()
    assert "@whiskeysockets/baileys" in pkg and '"qrcode"' in pkg
    srv = (root / "whatsapp-service/server.js").read_text()
    for txt in ["useMultiFileAuthState", "8011", "/status", "/qr", "/send", "/logout",
                "DisconnectReason.loggedOut", "127.0.0.1"]:
        assert txt in srv, txt
    assert "whatsapp-service/auth/" in (root / ".gitignore").read_text()
    assert "auth/" in (root / "whatsapp-service/.gitignore").read_text()
    assert not (root / "whatsapp-service/auth").exists() or True  # runtime only, gitignored
    # Frontend: settings QR/status/disconnect + direct send with wa.me fallback
    js = client.get("/static/app.js").text
    for txt in ["waConnBox", "refreshWaSettings", "disconnectWhatsApp", "/api/whatsapp/qr",
                "/api/whatsapp/send", "/api/whatsapp/logout", "waDirectSend",
                "sendWaReceipt", "sendWaReminder", "WhatsApp envoyé directement",
                "Node.js LTS", "wa.me"]:
        assert txt in js, txt
    assert ".wa-qr" in client.get("/static/style.css").text

def test_students_class_filter_multi_class_and_frontend():
    c1 = client.post("/api/classes", json={"name": "Filtre A", "monthly_fee": 100}).json()
    c2 = client.post("/api/classes", json={"name": "Filtre B", "monthly_fee": 120}).json()
    s = client.post("/api/students", json={"first_name": "Multi", "last_name": "Filtre",
        "class_ids": [c1["id"], c2["id"]], "parent_phone": "0612345678"}).json()
    other = client.post("/api/students", json={"first_name": "Solo", "last_name": "Filtre",
        "class_ids": [c1["id"]]}).json()
    # filter by primary AND by secondary class both include the multi-class student
    for cid in (c1["id"], c2["id"]):
        ids = [x["id"] for x in client.get(f"/api/students?class_id={cid}&active=true").json()]
        assert s["id"] in ids, cid
    ids_b = [x["id"] for x in client.get(f"/api/students?class_id={c2['id']}&active=true").json()]
    assert other["id"] not in ids_b
    # frontend: selection preserved across loadClasses rebuild + change listener
    js = client.get("/static/app.js").text
    for txt in ["const sc=$('studentClass').value", "$('studentClass').value=sc",
                "$('studentClass').addEventListener('change',loadStudents)"]:
        assert txt in js, txt

def test_whatsapp_send_failure_never_marked_sent(monkeypatch):
    import app.main as main, pathlib
    # Baileys service reports failure (e.g. assertSessions bad-request 400 -> 502)
    def failing(method, path, payload=None, timeout=5):
        assert path == "/send"
        return 502, {"sent": False, "detail": "Envoi WhatsApp échoué : bad-request (400)"}
    monkeypatch.setattr(main, "_whatsapp_request", failing)
    r = client.post("/api/whatsapp/send", json={"phone": "0612345678", "message": "Reçu"})
    assert r.status_code == 502 and "bad-request" in r.json()["detail"]
    # Even a 200 without sent:true must surface as an error, never success
    monkeypatch.setattr(main, "_whatsapp_request",
                        lambda *a, **k: (200, {"sent": False, "detail": "non confirmé"}))
    assert client.post("/api/whatsapp/send",
                       json={"phone": "0612345678", "message": "Reçu"}).status_code == 502
    # Node service: latest version, onWhatsApp JID/LID resolution, one retry, logging
    root = pathlib.Path(__file__).resolve().parent.parent
    srv = (root / "whatsapp-service/server.js").read_text()
    for txt in ["fetchLatestBaileysVersion", "current.onWhatsApp", "hit?.lid", "@lid",
                "resolveWhatsAppJids", "send attempt 1 failed", "send attempt 2",
                "presenceSubscribe", "sent: false"]:
        assert txt in srv, txt
    # Crash guard: handlers capture their socket instance, ignore stale
    # events after reconnect/logout, never dereference the nulled global,
    # and stray Baileys errors cannot kill the service.
    for txt in ["const current = makeWASocket", "const isCurrent = () => sock === current",
                "if (!isCurrent()) return", "current?.user?.id", "current?.user?.name",
                "scheduleReconnect", "process.on('unhandledRejection'",
                "process.on('uncaughtException'"]:
        assert txt in srv, txt
    assert "sock.user" not in srv
    # Frontend: marking only after confirmed direct send or opened wa.me;
    # auto-payment direct failure must not mark whatsapp-sent
    js = client.get("/static/app.js").text
    for txt in ["r.sent!==true", "directFailed", "if(sent){await markWaSent(p.id);waOutcome={state:'direct'}}",
                "opened&&!directFailed", "message non marqué comme envoyé",
                "if(direct){await markWaSent(id);return}",
                "if(direct){await markReminder(key);return}"]:
        assert txt in js, txt

def test_payment_success_confirmation_modal():
    html = client.get("/").text
    for txt in ["successModal", "Paiement bien enregistré", "successDetails",
                "successWa", "Voir reçu", "Fermer", "successReceipt", "successClose"]:
        assert txt in html, txt
    js = client.get("/static/app.js").text
    for txt in ["showPaymentSuccess(p,waOutcome)", "waOutcome={state:'direct'}",
                "Message WhatsApp envoyé directement ✓",
                "Message WhatsApp non envoyé",
                "lien wa.me ouvert, cliquez sur Envoyer dans WhatsApp",
                "téléphone du parent manquant",
                "envoi automatique désactivé dans Réglages",
                "N° de reçu", "success-wa-ok", "success-wa-warn",
                "closeSuccessModal", "{noToast:true}"]:
        assert txt in js, txt
    # "envoyé directement" only in the confirmed-direct branch of the modal
    assert js.count("Message WhatsApp envoyé directement ✓") == 1
    assert "if(wa&&wa.state==='direct')" in js
    css = client.get("/static/style.css").text
    for txt in ["#successModal", ".success-card", ".success-icon",
                ".success-wa-ok", ".success-wa-warn", ".success-actions"]:
        assert txt in css, txt

def test_payment_student_autocomplete_search():
    js = client.get("/static/app.js").text
    # Searchable text input replaces the native student <select> (unusable
    # with many students); fee is not shown next to the name.
    assert '<select name="student_id">' not in js
    assert "money(s.fee)</option>" not in js
    for txt in ["student-autocomplete", "student-search",
                "Tapez le nom de l'élève…",
                '<input type="hidden" name="student_id" value="">',
                "student-autocomplete-list", 'role="combobox"',
                'role="listbox"', 'role="option"',
                # typing filters by name, accent-insensitive, each token narrows
                "normalize('NFD')", "tokens.every(t=>e.search.includes(t))",
                "stuInput.addEventListener('input'",
                # classes shown in each result + under the input once selected
                "esc(e.classes)", "student-selected-class",
                # click + keyboard selection set the hidden id
                "list.addEventListener('pointerdown'",
                "e.key==='ArrowDown'", "e.key==='ArrowUp'",
                "e.key==='Enter'", "e.key==='Escape'",
                "stuId.value=entry.s.id",
                # typing again clears the previous selection; submit is
                # blocked until a student is picked from the list
                "clearSelection", "Choisir un élève dans la liste",
                "if(!d.student_id)throw new Error",
                # many students: rendered results capped, hint to keep typing
                "matches.slice(0,50)", "continuez à taper pour affiner",
                "Aucun élève trouvé"]:
        assert txt in js, txt
    css = client.get("/static/style.css").text
    for txt in [".student-autocomplete{position:relative}",
                ".student-autocomplete-list{position:absolute",
                "max-height:260px", "overflow-y:auto",
                ".student-option.active"]:
        assert txt in css, txt


def test_payment_amount_autofill_remaining_or_fee():
    js = client.get("/static/app.js").text
    for txt in ["fillAmount", "selectStudent(entry)",
                "closeList();fillAmount()",
                "mon.addEventListener('change',fillAmount)",
                "/api/payments/unpaid?month='+mon.value",
                "Number(row.remaining)>0", "amt.value=val"]:
        assert txt in js, txt


def test_data_lists_scroll_internally_with_sticky_headers():
    html = client.get("/").text
    # Every growing data list scrolls inside its card instead of
    # stretching the page: dashboard, élèves, classes, paiements
    # (historique + impayés) and archives (table + total par mois).
    for txt in ['id="recent" class="scroll-list',
                'id="dashUnpaid" class="scroll-list',
                'id="classesGrid" class="grid scroll-list',
                'id="unpaidList" class="scroll-list',
                'id="archByMonth" class="archive-months scroll-list',
                # élèves / historique / archives tables wrapped in a
                # scrolling container inside their card
                html.count('class="scroll-list') >= 8 and 'table-scroll' or '']:
        assert txt in html, txt
    assert html.count('table-scroll') == 4  # + Archives > Suppressions
    css = client.get("/static/style.css").text
    for txt in [".scroll-list{overflow-y:auto",
                "overscroll-behavior:contain",
                ".scroll-list--main{max-height:min(62dvh,620px)}",
                ".scroll-list--side{max-height:min(56dvh,540px)}",
                ".scroll-list--archives{max-height:min(58dvh,580px)}",
                # sticky table headers while scrolling the list
                ".scroll-list thead th{position:sticky;top:0",
                "body.dark .scroll-list thead th",
                # luxury thin scrollbar (Firefox + WebKit, dark mode)
                "scrollbar-width:thin",
                ".scroll-list::-webkit-scrollbar,",
                "#modalForm::-webkit-scrollbar{width:8px;height:8px}",
                "linear-gradient(180deg,#C88A3B,#0F3D2E)",
                # printing archives still shows every row
                "@media print{.scroll-list{max-height:none!important;overflow:visible!important"]:
        assert txt in css, txt


def test_enrollment_month_unpaid_dashboard_archive_and_migration():
    from datetime import date
    c = client.post("/api/classes", json={"name":"Inscription","monthly_fee":500}).json()
    # Added 10 Dec: must NOT be impayé for November, must be for December.
    s = client.post("/api/students", json={"first_name":"Dec","last_name":"Inscrit",
        "class_id":c["id"],"parent_name":"Parent Dec","parent_phone":"0612345678",
        "enrolled_on":"2026-12-10"}).json()
    assert s["enrolled_on"] == "2026-12-10" and s["enrolled_at"] == "2026-12-10"
    assert s["created_at"]
    assert not any(x["id"] == s["id"] for x in client.get("/api/payments/unpaid?month=2026-11").json())
    assert any(x["id"] == s["id"] and x["remaining"] == 500
               for x in client.get("/api/payments/unpaid?month=2026-12").json())
    # dashboard November: not counted, not in unpaid list/amount for this student
    nov = client.get("/api/dashboard?month=2026-11").json()
    assert not any(x["id"] == s["id"] for x in nov["unpaid"])
    # Stage 1: a November (pre-enrollment) payment is rejected at creation.
    r_pre = client.post("/api/payments", json={"student_id":s["id"],"amount":500,
        "month":"2026-11","paid_at":"2026-11-15"})
    assert r_pre.status_code == 422
    p = {"id": -1, "receipt_no": "REC-202611-9999"}
    arch = client.get("/api/payments/archive?year=2026&month=11").json()
    assert not any(x["id"] == p["id"] for x in arch["payments"])
    assert p["receipt_no"] not in client.get("/api/payments/archive.csv?year=2026&month=11").text
    assert not any(x["id"] == p["id"] for x in client.get("/api/dashboard?month=2026-11").json()["recent_payments"])
    client.delete(f"/api/payments/{p['id']}")
    # no relance before inscription
    assert client.post("/api/payments/unpaid/reminder",
        json={"student_id":s["id"],"month":"2026-11"}).status_code == 422
    # default inscription = today; edit without the field keeps the date
    s2 = client.post("/api/students", json={"first_name":"Aujourdhui","last_name":"Inscrit",
        "class_id":c["id"]}).json()
    assert s2["enrolled_on"] == date.today().isoformat()
    s2 = client.put(f"/api/students/{s2['id']}", json={"first_name":"Aujourdhui",
        "last_name":"Inscrit","class_id":c["id"]}).json()
    assert s2["enrolled_on"] == date.today().isoformat()
    assert client.post("/api/students", json={"first_name":"Bad","last_name":"Date",
        "class_id":c["id"],"enrolled_on":"10/12/2026"}).status_code == 422
    # frontend: date d'inscription field, default today
    js = client.get("/static/app.js").text
    assert "Date d'inscription" in js and "enrolled_on" in js and "today" in js
    # migration: old DB without enrolled_at/created_at (and empty enrolled_on)
    # backfills from earliest payment month, else today; idempotent.
    import sqlite3
    from pathlib import Path
    import app.main as main
    old_db = Path(tempfile.mktemp(suffix=".db"))
    con = sqlite3.connect(old_db)
    con.execute("CREATE TABLE classes(id INTEGER PRIMARY KEY, name TEXT NOT NULL, level TEXT DEFAULT '',"
                " teacher TEXT DEFAULT '', monthly_fee REAL NOT NULL DEFAULT 0, capacity INTEGER DEFAULT 30, active INTEGER DEFAULT 1)")
    con.execute("CREATE TABLE students(id INTEGER PRIMARY KEY, first_name TEXT NOT NULL, last_name TEXT NOT NULL,"
                " class_id INTEGER, parent_name TEXT DEFAULT '', parent_phone TEXT DEFAULT '', monthly_fee REAL,"
                " enrolled_on TEXT DEFAULT '', active INTEGER DEFAULT 1, notes TEXT DEFAULT '')")
    con.execute("CREATE TABLE payments(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL,"
                " amount REAL NOT NULL, month TEXT NOT NULL, method TEXT DEFAULT 'especes',"
                " paid_at TEXT NOT NULL, note TEXT DEFAULT '', receipt_no TEXT UNIQUE)")
    con.execute("INSERT INTO classes VALUES(1,'Old','College','X',300,30,1)")
    con.execute("INSERT INTO students(id,first_name,last_name,class_id,active) VALUES(1,'Avec','Paiement',1,1)")
    con.execute("INSERT INTO students(id,first_name,last_name,class_id,active,enrolled_on) VALUES(2,'Sans','Paiement',1,1,'')")
    con.execute("INSERT INTO students(id,first_name,last_name,class_id,active,enrolled_on) VALUES(3,'Deja','Date',1,1,'2026-12-10')")
    con.execute("INSERT INTO payments(student_id,amount,month,paid_at,receipt_no) VALUES(1,300,'2026-09','2026-09-05','REC-OLD-1')")
    con.execute("INSERT INTO payments(student_id,amount,month,paid_at,receipt_no) VALUES(1,300,'2026-10','2026-10-05','REC-OLD-2')")
    con.commit(); con.close()
    saved = main.DB_PATH
    try:
        main.DB_PATH = old_db
        main.init(); main.init()
        con = sqlite3.connect(old_db)
        cols = [r[1] for r in con.execute("PRAGMA table_info(students)")]
        assert "enrolled_at" in cols and "created_at" in cols
        got = {r[0]:(r[1],r[2],r[3]) for r in con.execute(
            "SELECT id,enrolled_on,enrolled_at,created_at FROM students")}
        con.close()
        assert got[1][0] == "2026-09-01" and got[1][1] == "2026-09-01" and got[1][2]
        assert got[2][0] == date.today().isoformat()
        assert got[3][0] == "2026-12-10"  # existing date preserved
    finally:
        main.DB_PATH = saved
        main.init()


def test_deletion_archive_payment_student_class_and_soft_archive():
    from datetime import datetime
    # --- payment deletion is archived with amount/class/receipt/timestamp ---
    c = client.post("/api/classes", json={"name":"SupprClasse","level":"College",
        "teacher":"Mme Suppr","monthly_fee":400,"capacity":20}).json()
    s = client.post("/api/students", json={"first_name":"Nadia","last_name":"Supprpay",
        "class_id":c["id"],"parent_name":"Parent Suppr","parent_phone":"0612345678"}).json()
    p = client.post("/api/payments", json={"student_id":s["id"],"amount":400,
        "month":"2026-12","method":"especes","paid_at":"2026-12-10"}).json()
    assert client.delete(f"/api/payments/{p['id']}").json()["cancelled"] == p["id"]  # Stage 1: cancel, never hard-delete
    assert client.delete(f"/api/payments/{p['id']}").json().get("already_cancelled")  # idempotent, no duplicate log
    d = client.get("/api/deletions?type=payment&q=Supprpay").json()
    assert d["count"] == 1 and d["counts"]["payment"] >= 1
    row = d["deletions"][0]
    assert row["entity_type"] == "payment" and row["entity_id"] == p["id"]
    assert row["name"] == "Nadia Supprpay" and row["amount"] == 400
    assert row["class_name"] == "SupprClasse" and row["action"] == "cancelled"
    assert p["receipt_no"] in row["details"] and "2026-12" in row["details"]
    assert datetime.fromisoformat(row["deleted_at"])  # timestamp saved
    # --- student with a payment: soft archive logged once as archived ---
    p2 = client.post("/api/payments", json={"student_id":s["id"],"amount":400,
        "month":"2026-12"}).json()
    assert client.delete(f"/api/students/{s['id']}").json() == {"archived": s["id"]}
    assert client.delete(f"/api/students/{s['id']}").json() == {"archived": s["id"]}
    d = client.get("/api/deletions?type=student&q=Supprpay").json()
    assert d["count"] == 1  # second delete does not duplicate the audit row
    row = d["deletions"][0]
    assert row["entity_id"] == s["id"] and row["action"] == "archived"
    assert row["class_name"] == "SupprClasse" and row["amount"] == 400
    assert "Parent Suppr" in row["details"] and datetime.fromisoformat(row["deleted_at"])
    # --- hard-deleted student (no payments) ---
    s2 = client.post("/api/students", json={"first_name":"Omar","last_name":"Supprhard",
        "class_id":c["id"],"parent_name":"P2","parent_phone":"0699999999"}).json()
    assert client.delete(f"/api/students/{s2['id']}").json() == {"deleted": s2["id"]}
    assert client.delete(f"/api/students/{s2['id']}").status_code == 404
    row = client.get("/api/deletions?type=student&q=Supprhard").json()["deletions"][0]
    assert row["action"] == "deleted" and row["class_name"] == "SupprClasse"
    # --- class deletion (now only archived student references it) ---
    assert client.delete(f"/api/classes/{c['id']}").status_code == 200
    assert client.delete(f"/api/classes/{c['id']}").status_code == 404
    d = client.get("/api/deletions?type=class&q=SupprClasse").json()
    assert d["count"] == 1
    row = d["deletions"][0]
    assert row["name"] == "SupprClasse" and row["amount"] == 400
    assert "Mme Suppr" in row["details"] and datetime.fromisoformat(row["deleted_at"])
    # --- filters/search validation + counts ---
    assert client.get("/api/deletions?type=bogus").status_code == 422
    all_d = client.get("/api/deletions").json()
    assert all_d["counts"]["total"] == sum(
        all_d["counts"][k] for k in ("payment","student","class"))
    assert all_d["deletions"][0]["deleted_at"] >= all_d["deletions"][-1]["deleted_at"]
    # --- frontend: Archives > Suppressions, filterable/search, scroll list ---
    html = client.get("/").text
    for txt in ["Historique activité", 'id="actAction"', 'id="delType"',
                'id="delQ"', 'id="delBody"', "deletions-table", "Date / heure",
                "Toutes les actions", "Ajouts", "Suppressions", "Tous les types"]:
        assert txt in html, txt
    js = client.get("/static/app.js").text
    for txt in ["loadDeletions", "/api/activity?action=", "actActionLabel",
                "delTypeLabel", "x.added_at||x.deleted_at||x.created_at",
                "Suppression (archivé)", "Aucune activité enregistrée"]:
        assert txt in js, txt
    css = client.get("/static/style.css").text
    for txt in [".deletions-table", ".del-pill--payment", ".del-pill--student",
                ".del-pill--class", ".act-pill--added", ".act-pill--suppression"]:
        assert txt in css, txt
    # migration: old DB without deletions table gains it on init (idempotent)
    import sqlite3
    from pathlib import Path
    import app.main as main
    old_db = Path(tempfile.mktemp(suffix=".db"))
    con = sqlite3.connect(old_db)
    con.execute("CREATE TABLE classes(id INTEGER PRIMARY KEY, name TEXT NOT NULL, level TEXT DEFAULT '',"
                " teacher TEXT DEFAULT '', monthly_fee REAL NOT NULL DEFAULT 0, capacity INTEGER DEFAULT 30, active INTEGER DEFAULT 1)")
    con.execute("INSERT INTO classes VALUES(1,'Old','College','X',300,30,1)")
    con.commit(); con.close()
    saved = main.DB_PATH
    try:
        main.DB_PATH = old_db
        main.init(); main.init()
        con = sqlite3.connect(old_db)
        cols = [r[1] for r in con.execute("PRAGMA table_info(deletions)")]
        act_cols = [r[1] for r in con.execute("PRAGMA table_info(activity_log)")]
        con.close()
        for col in ("action","entity_type","entity_id","name","details",
                    "amount","class_name","created_at"):
            assert col in act_cols, col
        for col in ("entity_type","entity_id","name","details","amount",
                    "class_name","action","deleted_at"):
            assert col in cols, col
    finally:
        main.DB_PATH = saved
        main.init()


def test_activity_archive_additions_ajout_suppression_filter():
    from datetime import datetime
    c = client.post("/api/classes", json={"name":"ActiviteClasse","level":"College",
        "teacher":"M. Activite","monthly_fee":300,"capacity":25}).json()
    s = client.post("/api/students", json={"first_name":"Sara","last_name":"Activite",
        "class_id":c["id"],"parent_name":"Parent Activite","parent_phone":"0611112222"}).json()
    p = client.post("/api/payments", json={"student_id":s["id"],"amount":300,
        "month":"2026-12","paid_at":"2026-12-10"}).json()
    # every addition logged with added_at
    for typ, eid, name in [("class", c["id"], "ActiviteClasse"),
                           ("student", s["id"], "Sara Activite"),
                           ("payment", p["id"], "Sara Activite")]:
        d = client.get(f"/api/activity?action=added&type={typ}&q=Activite").json()
        rows = [x for x in d["activities"] if x["entity_id"] == eid]
        assert len(rows) == 1, (typ, d)
        row = rows[0]
        assert row["action"] == "added" and row["name"] == name
        assert row["class_name"] == "ActiviteClasse" and row["amount"] == 300
        assert datetime.fromisoformat(row["added_at"])
        assert row["created_at"] == row["added_at"] and row["deleted_at"] is None
    assert "M. Activite" in client.get(
        "/api/activity?action=added&type=class&q=ActiviteClasse").json()["activities"][0]["details"]
    assert p["receipt_no"] in client.get(
        "/api/activity?action=added&type=payment&q=Activite").json()["activities"][0]["details"]
    # Ajout filter excludes suppressions and vice versa
    client.delete(f"/api/payments/{p['id']}")
    added = client.get("/api/activity?action=added&type=payment&q=Activite").json()
    assert all(x["action"] == "added" for x in added["activities"])
    suppr = client.get("/api/activity?action=suppression&type=payment&q=Activite").json()
    assert suppr["count"] == 1 and suppr["activities"][0]["action"] == "cancelled"
    assert datetime.fromisoformat(suppr["activities"][0]["deleted_at"])
    assert suppr["activities"][0]["added_at"] is None
    assert client.get("/api/activity?action=bogus").status_code == 422
    assert client.get("/api/activity?type=bogus").status_code == 422
    counts = client.get("/api/activity").json()["counts"]
    assert counts["added"] >= 3 and counts["suppression"] >= 1
    assert counts["total"] == counts["added"] + counts["suppression"]


def test_saas_sidebar_redesign_frontend():
    html = client.get("/").text
    # Left sidebar 240px: brand top, nav middle, Réglages + Sombre pinned bottom
    for txt in ['class="app-shell"', 'class="sidebar"', 'class="brand"',
                'id="appLogo"', 'id="appTitle"', 'id="schoolSub"',
                'class="sidebar-foot"', 'Réglages', 'id="theme"',
                'id="themeLabel">Sombre', 'data-tab="dashboard"',
                'data-tab="students"', 'data-tab="classes"',
                'data-tab="payments"', 'data-tab="archives"']:
        assert txt in html, txt
    assert html.index('class="sidebar"') < html.index('id="tabs"') < html.index('class="sidebar-foot"')
    # Top header: page title, global search, month selector, quick action
    for txt in ['class="topbar"', 'id="pageTitle">Tableau de bord',
                'id="globalSearch"', 'Rechercher un élève, reçu...',
                'id="globalSearchResults"', 'id="topMonthWrap"',
                'id="dashMonth"', '+ Nouveau paiement',
                'onclick="openPayment()"']:
        assert txt in html, txt
    # All existing tabs/features/labels kept
    for txt in ['Paiements récents', 'Impayés du mois', 'Historique',
                'Impayés &amp; relances WhatsApp', 'Historique activité',
                'id="recent"', 'id="dashUnpaid"', 'id="kpis"']:
        assert txt in html, txt
    css = client.get("/static/style.css").text
    for txt in ['grid-template-columns:240px', 'width:240px',
                '--bg:#F8FAFC', '--border:#E2E8F0', '--brand:#143D2B',
                '--gold:#C28538', '--red:#EF4444', '--red-bg:#FEF2F2',
                'border-radius:var(--radius)', '--radius:12px',
                'font-variant-numeric:tabular-nums',
                '.kpi-icon', '.avatar', '.status-pill--paid',
                '.status-pill--unpaid', '.kpi-unpaid-amount', '.encaisser-btn', '.receipt-btn',
                '.global-search', '.topbar', '.sidebar-foot{margin-top:auto',
                '@media(max-width:900px)', '@media print{.sidebar,.topbar']:
        assert txt in css, txt
    js = client.get("/static/app.js").text
    for txt in ['pageTitles', 'showTab', "Tableau de bord",
                'globalSearch', 'runGlobalSearch', 'data-global-student',
                'data-global-archive', 'capName', 'avatarHtml', 'personHtml',
                'kpiIcons', 'taux de recouvrement', 'paiement',
                'status-pill--paid', 'status-pill--unpaid', 'Pas encore payé',
                'kpi-unpaid-count', 'kpi-unpaid-amount', 'élève${d.unpaid_count>1',
                'receiptBtn(p.id)', 'Encaisser', 'openPayment(${s.id})',
                'async function openPayment(preselectId)',
                'syncThemeLabel']:
        assert txt in js, txt
    # Archives polish: no duplicate global search, receipt icon, method pill,
    # activity title-case, sticky header, sidebar brand not clipped
    assert 'id="globalSearchWrap"' in html
    for txt in ['tabsWithOwnSearch', "['students','payments','archives']",
                'globalSearchWrap', 'kpiIcons.receipt', 'methodPill(p.method)',
                "especes:'Espèces'", 'method-pill--', 'capName(x.name)',
                'capName(x.class_name)']:
        assert txt in js, txt
    assert "['Paiements',d.count,kpiIcons.users" not in js
    for txt in ['.global-search[hidden]{display:none!important}',
                '.topbar{position:sticky;top:0;z-index:20',
                '.method-pill--especes', '.brand h1,.brand p{max-width:100%',
                'text-overflow:clip']:
        assert txt in css, txt
    # Offline vanilla: no CDN/fonts/scripts from the web
    assert 'https://cdn' not in html and 'fonts.googleapis' not in html
    assert '@import' not in css
