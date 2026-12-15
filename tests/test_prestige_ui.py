"""Prestige 2026 UI redesign: design system present, features preserved."""
from fastapi.testclient import TestClient
from app.main import app, init
init()
client = TestClient(app)

def test_prestige_design_system():
    html = client.get("/").text
    for txt in ["nav-group", "GESTION SCOLAIRE", "FINANCES", "quick-actions",
                "chartPaidUnpaid", "chartMethods", "collapseBtn", "langToggle"]:
        assert txt in html, txt
    assert "🗑" not in html and "⚙" not in html
    css = client.get("/static/style.css").text
    for token in ["#064E3B", "#047857", "#C8A45D", "#F7F8FA", "prefers-reduced-motion",
                  "sidebar-collapsed", "toast-error"]:
        assert token in css, token
    js = client.get("/static/app.js").text
    for fn in ["toggleSidebar", "loadCharts", "barChart", "createBackupNow", "I18N_AR"]:
        assert fn in js, fn
    # Presence stays out of static HTML (optional module only).
    assert 'data-tab="attendance"' not in html

def test_showtab_tolerates_absent_attendance_section():
    js = client.get("/static/app.js").text
    assert "const el=$('tab-'+t);if(el)el.hidden" in js

def test_fixed_sidebar_layout():
    css = client.get("/static/style.css").text
    assert ".app-shell{height:100dvh" in css
    assert ".content{min-height:0;overflow-y:auto" in css
    assert ".sidebar nav#tabs{flex:1 1 auto;min-height:0;overflow-y:auto" in css
