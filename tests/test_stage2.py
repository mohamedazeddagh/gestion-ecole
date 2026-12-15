"""Stage 2: academic years + professional finance."""
from datetime import date

from fastapi.testclient import TestClient

from app.main import app, init

init()
client = TestClient(app)
TODAY = date.today().isoformat()
MONTH = TODAY[:7]


def _student(name="Stage2"):
    c = client.post("/api/classes", json={"name": f"Cls{name}", "monthly_fee": 300}).json()
    s = client.post("/api/students", json={
        "first_name": name, "last_name": "Finance", "class_id": c["id"],
        "parent_phone": "0612345678", "guardian2_name": "Tuteur2",
        "emergency_phone": "0699999999", "address": "Taroudant"}).json()
    return c, s


def test_academic_years_reenroll_and_close():
    years = client.get("/api/academic-years").json()
    assert years and any(y["is_current"] for y in years)
    y = client.post("/api/academic-years", json={
        "name": "2099-2100", "start_month": "2099-09", "end_month": "2100-08"})
    assert y.status_code == 201, y.text
    yid = y.json()["id"]
    assert client.post("/api/academic-years", json={
        "name": "2099-2100", "start_month": "2099-09",
        "end_month": "2100-08"}).status_code == 409
    _, s = _student("Reenroll")
    assert s["reference"].startswith("ETU-")
    r = client.post(f"/api/students/{s['id']}/reenroll",
                    json={"academic_year_id": yid, "monthly_fee": 350})
    assert r.status_code == 200, r.text
    hist = client.get(f"/api/students/{s['id']}/history").json()
    assert len(hist["enrollments"]) >= 2
    assert any(e["year_name"] == "2099-2100" for e in hist["enrollments"])
    # Closing preserves history and blocks payments in its months.
    assert client.post(f"/api/academic-years/{yid}/close").status_code == 200
    assert client.post("/api/payments", json={
        "student_id": s["id"], "amount": 350, "month": "2099-09"}).status_code == 409
    years = client.get("/api/academic-years").json()
    closed = [x for x in years if x["id"] == yid][0]
    assert closed["status"] == "closed" and closed["students"] >= 1


def test_fee_items_discounts_refunds_due():
    _, s = _student("DueCalc")
    # Transport +100/month, registration 200 one-time this month,
    # discount -50 this month => due = 300 + 100 + 200 - 50 = 550.
    assert client.post("/api/fee-items", json={
        "student_id": s["id"], "type": "transport", "amount": 100,
        "periodicity": "monthly", "month": MONTH}).status_code == 201
    assert client.post("/api/fee-items", json={
        "student_id": s["id"], "type": "registration", "amount": 200,
        "periodicity": "one_time", "month": MONTH}).status_code == 201
    assert client.post("/api/adjustments", json={
        "student_id": s["id"], "month": MONTH, "type": "discount",
        "amount": 50, "reason": "Fratrie"}).status_code == 201
    unpaid = [u for u in client.get(f"/api/payments/unpaid?month={MONTH}").json()
              if u["id"] == s["id"]]
    assert unpaid and unpaid[0]["fee"] == 550 and unpaid[0]["remaining"] == 550
    p = client.post("/api/payments", json={
        "student_id": s["id"], "amount": 550, "month": MONTH,
        "paid_at": TODAY}).json()
    assert p["fee"] == 550 and p["remaining"] == 0
    # Refund 100 => remaining back to 100; over-refund rejected.
    assert client.post(f"/api/payments/{p['id']}/refund",
                       json={"amount": 100, "reason": "Trop-perçu"}).status_code == 201
    assert client.post(f"/api/payments/{p['id']}/refund",
                       json={"amount": 9999}).status_code == 422
    unpaid = [u for u in client.get(f"/api/payments/unpaid?month={MONTH}").json()
              if u["id"] == s["id"]]
    assert unpaid and unpaid[0]["remaining"] == 100


def test_expenses_cash_and_finance_report():
    _, s = _student("CashRep")
    p = client.post("/api/payments", json={
        "student_id": s["id"], "amount": 300, "month": MONTH,
        "method": "especes", "paid_at": TODAY}).json()
    e = client.post("/api/expenses", json={
        "category": "Fournitures", "description": "Papier", "amount": 80,
        "expense_date": TODAY, "method": "especes", "responsible": "Secrétaire"})
    assert e.status_code == 201, e.text
    lst = client.get(f"/api/expenses?month={MONTH}").json()
    assert lst["total"] >= 80
    # Cash: open (if not already), expected includes today's cash flows.
    r = client.post("/api/cash/open", json={"opening_amount": 500})
    assert r.status_code in (201, 409)
    cash = client.get("/api/cash").json()
    assert cash["cash_payments"] >= 300 and cash["cash_expenses"] >= 80
    assert cash["expected_amount"] == round(
        cash["session"]["opening_amount"] + cash["cash_payments"]
        - cash["cash_refunds"] - cash["cash_expenses"]
        + cash["movements_in"] - cash["movements_out"], 2)
    # Finance report + CSV.
    rep = client.get(f"/api/reports/finance?month={MONTH}").json()
    assert rep["revenue"] >= 300 and rep["expenses"] >= 80
    assert rep["net"] == round(rep["net_revenue"] - rep["expenses"], 2)
    assert rep["by_method"] and rep["expenses_by_category"]
    csv_r = client.get(f"/api/reports/finance.csv?month={MONTH}")
    assert csv_r.status_code == 200 and "Rapport financier" in csv_r.text
    # Cancel expense: excluded from totals, history preserved.
    eid = e.json()["id"]
    assert client.post(f"/api/expenses/{eid}/cancel?reason=Erreur").status_code == 200
    lst2 = client.get(f"/api/expenses?month={MONTH}").json()
    assert any(x["id"] == eid and x["status"] == "cancelled" for x in lst2["expenses"])


def test_closed_period_and_frontend():
    _, s = _student("ClosedPer")
    assert client.post("/api/periods/2020-01/close?reason=Test").status_code == 200
    # Enrolled today, so 2020-01 is also pre-enrollment: either 409 or 422,
    # but never accepted.
    r = client.post("/api/payments", json={
        "student_id": s["id"], "amount": 300, "month": "2020-01"})
    assert r.status_code in (409, 422)
    html = client.get("/").text
    assert "tab-finance" in html and "tab-years" in html
    assert "Années scolaires" in html and "Finance" in html
    js = client.get("/static/app.js").text
    assert "loadFinance" in js and "loadYears" in js and "openExpense" in js
    # WhatsApp preserved.
    assert "waDirectSend" in js and "sendWaReminder" in js
