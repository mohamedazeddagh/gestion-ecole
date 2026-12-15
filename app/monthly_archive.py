"""Monthly Excel archive: backups/archives-YYYY-MM.xlsx.

One human-readable Excel file per month (stdlib only, no openpyxl) with
sheets: Eleves, Classes, Paiements du mois, Archives/activite du mois,
Impayes. Generated for the previous and current month on startup and
hourly, on demand from Reglages > Sauvegarde, and embedded in every
daily/manual backup zip. If the system falls, the data stays readable
in Excel even without the application/database.
"""
import os, re, sqlite3, threading, zipfile
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

BASE = Path(__file__).resolve().parent.parent
_lock = threading.Lock()
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def db_path():
    return Path(os.environ.get("ECOLE_DB", BASE / "ecole.db"))


def backup_dir():
    # Same effective folder as zip backups (Réglages setting included).
    from app import backup
    return backup.backup_dir()


def _prev_month(month):
    y, m = int(month[:4]), int(month[5:7])
    return f"{y - (m == 1):04d}-{12 if m == 1 else m - 1:02d}"


def _tables(c):
    return {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}


def _fee_sql():
    return ("COALESCE(s.monthly_fee,"
            "(SELECT COALESCE(SUM(cl2.monthly_fee),0) FROM student_classes sc "
            "JOIN classes cl2 ON cl2.id=sc.class_id WHERE sc.student_id=s.id),"
            "cl.monthly_fee,0)")


def _class_names_sql():
    return ("COALESCE((SELECT GROUP_CONCAT(name,' + ') FROM "
            "(SELECT cl2.name AS name FROM student_classes sc "
            "JOIN classes cl2 ON cl2.id=sc.class_id WHERE sc.student_id=s.id "
            "ORDER BY sc.is_primary DESC,cl2.name)),cl.name,'')")


def _sheets(c, month):
    tables = _tables(c)
    has_sc = "student_classes" in tables
    fee = _fee_sql() if has_sc else "COALESCE(s.monthly_fee,cl.monthly_fee,0)"
    names = _class_names_sql() if has_sc else "COALESCE(cl.name,'')"
    students = [list(r) for r in c.execute(f"""
        SELECT s.id,s.first_name,s.last_name,{names},s.parent_name,
               s.parent_phone,{fee},
               COALESCE(NULLIF(s.enrolled_on,''),s.enrolled_at,s.created_at,''),
               CASE WHEN s.active=1 THEN 'Actif' ELSE 'Archive' END,
               COALESCE(s.notes,'')
        FROM students s LEFT JOIN classes cl ON cl.id=s.class_id
        ORDER BY s.last_name,s.first_name""")] if "students" in tables else []
    effectif = ("(SELECT COUNT(*) FROM student_classes sc JOIN students st "
                "ON st.id=sc.student_id WHERE sc.class_id=classes.id AND st.active=1)"
                if has_sc else
                "(SELECT COUNT(*) FROM students st WHERE st.class_id=classes.id AND st.active=1)")
    classes = [list(r) for r in c.execute(f"""
        SELECT id,name,level,teacher,monthly_fee,capacity,{effectif},
               CASE WHEN active=1 THEN 'Active' ELSE 'Archivee' END
        FROM classes ORDER BY name""")] if "classes" in tables else []
    payments = [list(r) for r in c.execute(f"""
        SELECT COALESCE(p.receipt_no,''),s.first_name||' '||s.last_name,
               {names},p.month,p.amount,p.method,p.paid_at,
               COALESCE(p.note,''),COALESCE(p.whatsapp_sent_at,'')
        FROM payments p JOIN students s ON s.id=p.student_id
        LEFT JOIN classes cl ON cl.id=s.class_id
        WHERE p.month=? ORDER BY p.paid_at,p.id""", (month,))] \
        if "payments" in tables else []
    if payments:
        payments.append(["", "TOTAL", "", month,
                         round(sum(r[4] or 0 for r in payments), 2), "", "", "", ""])
    activity = []
    if "activity_log" in tables:
        activity = [list(r) for r in c.execute("""
            SELECT created_at,
                   CASE action WHEN 'added' THEN 'Ajout'
                               WHEN 'archived' THEN 'Suppression (archive)'
                               ELSE 'Suppression' END,
                   CASE entity_type WHEN 'student' THEN 'Eleve'
                                    WHEN 'class' THEN 'Classe'
                                    WHEN 'payment' THEN 'Paiement'
                                    ELSE entity_type END,
                   name,COALESCE(class_name,''),amount,COALESCE(details,'')
            FROM activity_log WHERE substr(created_at,1,7)=?
            ORDER BY created_at,id""", (month,))]
    unpaid = []
    if "students" in tables and "payments" in tables:
        for r in c.execute(f"""
            SELECT s.id,s.first_name,s.last_name,{names},s.parent_name,
                   s.parent_phone,{fee},
                   (SELECT COALESCE(SUM(amount),0) FROM payments
                    WHERE student_id=s.id AND month=?)
            FROM students s LEFT JOIN classes cl ON cl.id=s.class_id
            WHERE s.active=1 AND substr(COALESCE(NULLIF(s.enrolled_on,''),
                  NULLIF(s.enrolled_at,''),NULLIF(s.created_at,''),
                  '9999-12-31'),1,7)<=?
            ORDER BY s.last_name,s.first_name""", (month, month)):
            remaining = round(max(0, (r[6] or 0) - (r[7] or 0)), 2)
            if remaining > 0:
                unpaid.append([r[0], r[1], r[2], r[3], r[4], r[5],
                               r[6], r[7], remaining, month])
    return [
        ("Élèves",
         ["ID", "Prénom", "Nom", "Classes / cours", "Parent", "Téléphone",
          "Frais mensuels (DH)", "Date d'inscription", "Statut", "Notes"],
         students),
        ("Classes",
         ["ID", "Nom", "Niveau", "Enseignant", "Frais mensuels (DH)",
          "Capacité", "Effectif actif", "Statut"],
         classes),
        ("Paiements du mois",
         ["Reçu", "Élève", "Classes / cours", "Mois", "Montant (DH)",
          "Méthode", "Date de paiement", "Note", "WhatsApp envoyé le"],
         payments),
        ("Archives activité",
         ["Date et heure", "Action", "Type", "Nom", "Classe",
          "Montant (DH)", "Détails"],
         activity),
        ("Impayés",
         ["ID", "Prénom", "Nom", "Classes / cours", "Parent", "Téléphone",
          "Frais (DH)", "Payé (DH)", "Reste à payer (DH)", "Mois"],
         unpaid),
    ]


def _col(n):
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _clean(v):
    return "".join(ch for ch in str(v) if ch in "\t\n\r" or ord(ch) >= 32)


def _sheet_xml(headers, rows):
    widths = []
    for i, h in enumerate(headers):
        longest = max([len(str(h))] + [len(str(r[i])) if i < len(r) and r[i] is not None else 0
                                        for r in rows[:500]])
        widths.append(min(42, max(11, longest + 2)))
    cols = "".join(f'<col min="{i+1}" max="{i+1}" width="{w}" customWidth="1"/>'
                   for i, w in enumerate(widths))
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
           f"<cols>{cols}</cols>",
           '<sheetViews><sheetView workbookViewId="0">'
           '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
           "</sheetView></sheetViews>",
           f'<autoFilter ref="A1:{_col(len(headers))}{len(rows)+1}"/>',
           "<sheetData>"]
    for ri, row in enumerate([headers] + rows, 1):
        cells = []
        for ci, v in enumerate(row, 1):
            ref = f"{_col(ci)}{ri}"
            style = ' s="1"' if ri == 1 else ""
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                cells.append(f'<c r="{ref}"{style}><v>{v}</v></c>')
            elif v is None or v == "":
                cells.append(f'<c r="{ref}"{style}/>')
            else:
                cells.append(f'<c r="{ref}"{style} t="inlineStr"><is>'
                             f'<t xml:space="preserve">{escape(_clean(v))}</t></is></c>')
        out.append(f'<row r="{ri}">{"".join(cells)}</row>')
    out.append("</sheetData></worksheet>")
    return "".join(out)


def _write_xlsx(path, sheets):
    n = len(sheets)
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                  'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                  for i in range(1, n + 1)) + "</Types>")
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>")
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                  for i in range(1, n + 1))
        + f'<Relationship Id="rId{n+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>")
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
        + "".join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>'
                  for i, (name, _, _) in enumerate(sheets, 1))
        + "</sheets></workbook>")
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="3"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF0F3D2E"/></patternFill></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>'
        "</styleSheet>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        z.writestr("xl/styles.xml", styles)
        for i, (_, headers, rows) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(headers, rows))


def generate_monthly_archive(month=None, source_db=None, out_dir=None):
    """Generate (or refresh) backups/archives-YYYY-MM.xlsx. Returns info dict."""
    month = month or date.today().isoformat()[:7]
    if not MONTH_RE.fullmatch(str(month)):
        raise ValueError("month must be YYYY-MM")
    src = Path(source_db or db_path())
    if not src.exists():
        raise FileNotFoundError(f"Base introuvable: {src}")
    d = Path(out_dir or backup_dir()); d.mkdir(parents=True, exist_ok=True)
    final = d / f"archives-{month}.xlsx"
    tmp = d / (final.name + ".tmp")
    with _lock:
        c = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
        try:
            sheets = _sheets(c, month)
        finally:
            c.close()
        try:
            _write_xlsx(tmp, sheets)
            os.replace(tmp, final)  # atomic; fails cleanly if open in Excel
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
    return {"month": month, "file": final.name, "path": str(final),
            "size": final.stat().st_size,
            "generated_at": datetime.fromtimestamp(final.stat().st_mtime)
                            .isoformat(timespec="seconds"),
            "sheets": {name: len(rows) for name, _, rows in sheets}}


def ensure_monthly_archives(source_db=None, out_dir=None):
    """Previous month (final, if missing) + current month (refreshed).

    Called on startup and hourly. Returns list of info dicts created.
    """
    if os.environ.get("ECOLE_BACKUP", "1") == "0":
        return []
    current = date.today().isoformat()[:7]
    d = Path(out_dir or backup_dir())
    out = []
    prev = _prev_month(current)
    if not (d / f"archives-{prev}.xlsx").exists():
        out.append(generate_monthly_archive(prev, source_db, out_dir))
    out.append(generate_monthly_archive(current, source_db, out_dir))
    return out


def list_monthly_archives(out_dir=None):
    d = Path(out_dir or backup_dir())
    if not d.exists():
        return []
    return sorted(d.glob("archives-*.xlsx"))


def status(out_dir=None):
    files = list_monthly_archives(out_dir)
    last = files[-1] if files else None
    return {"monthly_archives": [p.name for p in files],
            "monthly_archive_count": len(files),
            "last_monthly_archive": last.name if last else None,
            "last_monthly_archive_at": (
                datetime.fromtimestamp(last.stat().st_mtime)
                .isoformat(timespec="seconds") if last else None)}
