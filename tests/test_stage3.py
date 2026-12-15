"""Stage 3: teachers, timetable, grades, optional attendance."""
from datetime import date

from fastapi.testclient import TestClient

from app.main import app, init

init()
client = TestClient(app)
TODAY = date.today().isoformat()


def test_teachers_subjects_rooms_timetable_conflicts():
    subj = client.post("/api/subjects", json={"name": "MathsStage3", "coefficient": 3})
    assert subj.status_code == 201, subj.text
    room = client.post("/api/rooms", json={"name": "SalleStage3", "capacity": 25}).json()
    cls = client.post("/api/classes", json={"name": "ClsStage3", "monthly_fee": 300}).json()
    teacher = client.post("/api/teachers", json={
        "first_name": "Sara", "last_name": "Prof", "specialty": "Mathématiques",
        "phone": "0611111111", "subject_ids": [subj.json()["id"]],
        "class_ids": [cls["id"]]}).json()
    assert teacher["subjects"][0]["name"] == "MathsStage3"
    assert teacher["classes"][0]["name"] == "ClsStage3"
    slot = client.post("/api/timetable", json={
        "class_id": cls["id"], "teacher_id": teacher["id"],
        "subject_id": subj.json()["id"], "room_id": room["id"],
        "day_of_week": 1, "start_time": "08:00", "end_time": "09:00"})
    assert slot.status_code == 201, slot.text
    # Same teacher overlapping -> conflict.
    other_cls = client.post("/api/classes", json={"name": "ClsStage3B", "monthly_fee": 300}).json()
    conflict = client.post("/api/timetable", json={
        "class_id": other_cls["id"], "teacher_id": teacher["id"],
        "day_of_week": 1, "start_time": "08:30", "end_time": "09:30"})
    assert conflict.status_code == 409
    # Same room overlapping -> conflict.
    conflict2 = client.post("/api/timetable", json={
        "class_id": other_cls["id"], "room_id": room["id"],
        "day_of_week": 1, "start_time": "08:15", "end_time": "08:45"})
    assert conflict2.status_code == 409
    # Adjacent slot is fine.
    ok = client.post("/api/timetable", json={
        "class_id": cls["id"], "teacher_id": teacher["id"],
        "day_of_week": 1, "start_time": "09:00", "end_time": "10:00"})
    assert ok.status_code == 201
    listed = client.get(f"/api/timetable?teacher_id={teacher['id']}").json()
    assert len(listed) == 2
    teachers = client.get("/api/teachers?active=true").json()
    me = [t for t in teachers if t["id"] == teacher["id"]][0]
    assert me["weekly_hours"] == 2.0


def test_grades_averages_report_card():
    cls = client.post("/api/classes", json={"name": "ClsNotes", "monthly_fee": 300}).json()
    stu = client.post("/api/students", json={
        "first_name": "Nora", "last_name": "Notes", "class_id": cls["id"]}).json()
    a1 = client.post("/api/assessments", json={
        "class_id": cls["id"], "subject_name": "Maths", "name": "Contrôle 1",
        "period": "Trimestre 1", "coefficient": 2, "max_score": 20,
        "assessment_date": TODAY}).json()
    a2 = client.post("/api/assessments", json={
        "class_id": cls["id"], "subject_name": "Français", "name": "Dictée",
        "period": "Trimestre 1", "coefficient": 1, "max_score": 10,
        "assessment_date": TODAY}).json()
    assert client.post("/api/grades", json={
        "assessment_id": a1["id"],
        "items": [{"student_id": stu["id"], "score": 16}]}).status_code == 200
    assert client.post("/api/grades", json={
        "assessment_id": a2["id"],
        "items": [{"student_id": stu["id"], "score": 7}]}).status_code == 200
    # Out-of-range grade rejected.
    assert client.post("/api/grades", json={
        "assessment_id": a1["id"],
        "items": [{"student_id": stu["id"], "score": 25}]}).status_code == 422
    avg = client.get(f"/api/students/{stu['id']}/averages?period=Trimestre 1").json()
    # Maths 16/20 coef2, Français 7/10=14/20 coef1 => (32+14)/3 = 15.33
    assert avg["general_average_20"] == 15.33
    card = client.get(f"/api/students/{stu['id']}/report-card?period=Trimestre 1")
    assert card.status_code == 200
    assert "Bulletin de notes" in card.text and "15.33" in card.text


def test_attendance_optional_module_and_templates():
    # Off by default, absent from static HTML.
    assert client.get("/api/modules").json()["attendance_enabled"] is False
    assert 'data-tab="attendance"' not in client.get("/").text
    # Admin enables -> report works with justified status.
    assert client.post("/api/modules/attendance",
                       json={"enabled": True}).json()["attendance_enabled"] is True
    stu = client.get("/api/students?active=true").json()[0]
    r = client.post("/api/attendance", json={
        "day": TODAY, "items": [{"student_id": stu["id"], "status": "justified"}]})
    assert r.status_code == 200, r.text
    rep = client.get(f"/api/attendance/report?day={TODAY}").json()
    assert rep["counts"].get("justified", 0) >= 1
    # Disable again for other tests / default state.
    assert client.post("/api/modules/attendance",
                       json={"enabled": False}).json()["attendance_enabled"] is False
    # Message templates.
    t = client.post("/api/message-templates", json={
        "name": "Rappel paiement Stage3", "kind": "payment_reminder",
        "body": "Bonjour {parent}, rappel pour {eleve}."})
    assert t.status_code == 201
    assert any(x["name"] == "Rappel paiement Stage3"
               for x in client.get("/api/message-templates").json())
    # Frontend pages present, WhatsApp preserved.
    html = client.get("/").text
    assert "tab-teachers" in html and "tab-timetable" in html and "tab-grades" in html
    js = client.get("/static/app.js").text
    assert "loadTeachers" in js and "loadTimetable" in js and "loadGrades" in js
    assert "waDirectSend" in js
