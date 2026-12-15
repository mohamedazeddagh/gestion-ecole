"""Import/export helpers (Stage 4): CSV + XLSX with the standard library.

XLSX reading parses the first worksheet (shared strings + inline strings),
which covers files produced by Excel/LibreOffice and by this app.
"""
import csv
import io
import re
import unicodedata
import zipfile
import xml.etree.ElementTree as ET

ALIASES = {
    "first_name": ["first_name", "prenom", "prénom", "firstname"],
    "last_name": ["last_name", "nom", "lastname"],
    "class_name": ["class_name", "classe", "class", "groupe"],
    "parent_name": ["parent_name", "parent", "tuteur", "guardian"],
    "parent_phone": ["parent_phone", "telephone", "téléphone", "phone", "tel"],
    "birth_date": ["birth_date", "date_naissance", "naissance"],
    "enrolled_on": ["enrolled_on", "date_inscription", "inscription"],
    "monthly_fee": ["monthly_fee", "frais_mensuel", "frais", "mensualite", "mensualité"],
    "notes": ["notes", "note", "remarques"],
    "reference": ["reference", "référence", "ref"],
}
REVERSE = {a: k for k, vals in ALIASES.items() for a in vals}
STUDENT_COLUMNS = list(ALIASES)


def _norm_header(h):
    h = unicodedata.normalize("NFKD", str(h or "").strip().lower())
    h = "".join(c for c in h if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", h).strip("_")


def _rows_to_dicts(matrix):
    if not matrix:
        return []
    headers = [REVERSE.get(_norm_header(h), _norm_header(h)) for h in matrix[0]]
    out = []
    for raw in matrix[1:]:
        if not any(str(v).strip() for v in raw):
            continue
        out.append({headers[i]: (str(raw[i]).strip() if i < len(raw) else "")
                    for i in range(len(headers))})
    return out


def parse_csv(data: bytes):
    text = data.decode("utf-8-sig", errors="replace")
    sample = text[:2048]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    return _rows_to_dicts(list(csv.reader(io.StringIO(text), delimiter=delim)))


def _col_index(ref):
    letters = re.match(r"([A-Z]+)", ref or "")
    if not letters:
        return 0
    n = 0
    for ch in letters.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def parse_xlsx(data: bytes):
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter(
                    "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")))
        sheet_name = sorted(n for n in names
                            if re.match(r"xl/worksheets/sheet\d+\.xml$", n))[0]
        root = ET.fromstring(z.read(sheet_name))
    matrix = []
    for row in root.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row"):
        cells = {}
        for c in row.findall("m:c", ns):
            idx = _col_index(c.get("r", ""))
            t = c.get("t")
            v = c.find("m:v", ns)
            if t == "s" and v is not None:
                val = shared[int(v.text)] if v.text and int(v.text) < len(shared) else ""
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(
                    "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"))
            else:
                val = v.text if v is not None and v.text is not None else ""
            cells[idx] = val
        width = max(cells) + 1 if cells else 0
        matrix.append([cells.get(i, "") for i in range(width)])
    return _rows_to_dicts(matrix)


def parse_import(filename: str, data: bytes):
    if filename.lower().endswith(".xlsx"):
        return parse_xlsx(data)
    return parse_csv(data)


def csv_bytes(headers, rows):
    buf = io.StringIO()
    buf.write("\ufeff")
    w = csv.writer(buf, delimiter=";")
    w.writerow(headers)
    for r in rows:
        w.writerow(["" if v is None else v for v in r])
    return buf.getvalue().encode("utf-8")
