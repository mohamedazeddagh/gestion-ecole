"""Gestion Ecole Privee / Soutien - FastAPI + SQLite (stdlib sqlite3)."""
import base64, binascii, contextlib, contextvars, csv, html, io, json, os, sqlite3, re, urllib.error, urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from app import config as app_config
from app import security as sec
from app.finance import PAYMENT_METHODS, round_money, valid_date, valid_month

_current_user = contextvars.ContextVar("ecole_current_user", default=None)

BASE = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("ECOLE_DB", BASE / "ecole.db"))
STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Gestion Ecole")

@contextlib.contextmanager
def db():
    """Connection that is always closed (Windows locks WAL files held by
    leaked connections, which broke restore there)."""
    _pg_url = os.environ.get("ECOLE_DATABASE_URL", "")
    if _pg_url.startswith(("postgresql://", "postgres://")):
        from app.pg_adapter import PgConnection
        c = PgConnection(_pg_url)
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()
        return
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=30); c.row_factory = sqlite3.Row
    # WAL: readers/writers don't block each other and a crash/power cut
    # leaves a recoverable journal instead of a corrupted database.
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=FULL")
    c.execute("PRAGMA busy_timeout=5000")
    c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()

def _pre_migration_backup():
    """Safety backup before upgrading an existing populated database."""
    if os.environ.get("ECOLE_DATABASE_URL", "").startswith(("postgresql://", "postgres://")):
        return  # PostgreSQL: backups via pg_dump / migration tooling
    try:
        if not DB_PATH.exists() or os.environ.get("ECOLE_BACKUP", "1") == "0":
            return
        c = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        try:
            version = c.execute("PRAGMA user_version").fetchone()[0]
            has_data = bool(c.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='students'").fetchone())
        finally:
            c.close()
        if has_data and version < app_config.SCHEMA_VERSION:
            from app import backup as _backup
            _old_env = os.environ.get("ECOLE_DB")
            os.environ["ECOLE_DB"] = str(DB_PATH)
            try:
                _backup.create_backup("pre-migration", include_monthly=False)
            finally:
                if _old_env is None: os.environ.pop("ECOLE_DB", None)
                else: os.environ["ECOLE_DB"] = _old_env
    except Exception as e:  # never silently migrate without the safety copy
        raise RuntimeError(f"Sauvegarde pré-migration échouée, migration annulée : {e}")

def init():
    _pre_migration_backup()
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS classes(id INTEGER PRIMARY KEY, name TEXT NOT NULL, level TEXT DEFAULT '', teacher TEXT DEFAULT '', monthly_fee REAL NOT NULL DEFAULT 0, capacity INTEGER DEFAULT 30, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS students(id INTEGER PRIMARY KEY, first_name TEXT NOT NULL, last_name TEXT NOT NULL, class_id INTEGER REFERENCES classes(id), parent_name TEXT DEFAULT '', parent_phone TEXT DEFAULT '', monthly_fee REAL, enrolled_on TEXT DEFAULT '', enrolled_at TEXT DEFAULT '', created_at TEXT DEFAULT '', active INTEGER DEFAULT 1, notes TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), amount REAL NOT NULL, month TEXT NOT NULL, method TEXT DEFAULT 'especes', paid_at TEXT NOT NULL, note TEXT DEFAULT '', receipt_no TEXT UNIQUE, whatsapp_sent_at TEXT);
        CREATE TABLE IF NOT EXISTS attendance(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), day TEXT NOT NULL, status TEXT NOT NULL, note TEXT DEFAULT '', UNIQUE(student_id,day));
        CREATE TABLE IF NOT EXISTS whatsapp_reminders(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), month TEXT NOT NULL, sent_at TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 1, UNIQUE(student_id,month));
        CREATE TABLE IF NOT EXISTS student_classes(student_id INTEGER NOT NULL REFERENCES students(id), class_id INTEGER NOT NULL REFERENCES classes(id), is_primary INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(student_id,class_id));
        CREATE TABLE IF NOT EXISTS attendance_archive(id INTEGER PRIMARY KEY, day TEXT NOT NULL, student_id INTEGER, student_name TEXT NOT NULL, class_id INTEGER, class_name TEXT DEFAULT '', status TEXT NOT NULL, note TEXT DEFAULT '', archived_at TEXT NOT NULL, class_ids TEXT DEFAULT '', UNIQUE(day,student_id));
        CREATE INDEX IF NOT EXISTS idx_attendance_archive_day ON attendance_archive(day);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT DEFAULT '', blob BLOB, content_type TEXT DEFAULT '', updated_at TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS deletions(id INTEGER PRIMARY KEY, entity_type TEXT NOT NULL, entity_id INTEGER, name TEXT NOT NULL, details TEXT DEFAULT '', amount REAL, class_name TEXT DEFAULT '', action TEXT NOT NULL DEFAULT 'deleted', deleted_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_deletions_deleted_at ON deletions(deleted_at DESC,id DESC);
        CREATE INDEX IF NOT EXISTS idx_deletions_type ON deletions(entity_type,deleted_at DESC);
        CREATE TABLE IF NOT EXISTS activity_log(id INTEGER PRIMARY KEY, action TEXT NOT NULL, entity_type TEXT NOT NULL, entity_id INTEGER, name TEXT NOT NULL, details TEXT DEFAULT '', amount REAL, class_name TEXT DEFAULT '', created_at TEXT NOT NULL, UNIQUE(action,entity_type,entity_id,created_at,name));
        CREATE INDEX IF NOT EXISTS idx_activity_created ON activity_log(created_at DESC,id DESC);
        CREATE INDEX IF NOT EXISTS idx_activity_action_type ON activity_log(action,entity_type,created_at DESC);
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, display_name TEXT DEFAULT '', password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'readonly', active INTEGER NOT NULL DEFAULT 1, must_change_password INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, last_login_at TEXT);
        CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), token_hash TEXT UNIQUE NOT NULL, csrf_hash TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL, ip TEXT DEFAULT '', user_agent TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS login_history(id INTEGER PRIMARY KEY, username TEXT NOT NULL, user_id INTEGER, success INTEGER NOT NULL, ip TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS fee_assignments(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), effective_month TEXT NOT NULL, fee REAL NOT NULL, reason TEXT DEFAULT '', created_by TEXT DEFAULT '', created_at TEXT NOT NULL, UNIQUE(student_id,effective_month));
        CREATE TABLE IF NOT EXISTS receipt_sequence(id INTEGER PRIMARY KEY CHECK(id=1), next_value INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS communication_log(id INTEGER PRIMARY KEY, channel TEXT NOT NULL, kind TEXT DEFAULT '', phone TEXT DEFAULT '', status TEXT NOT NULL, details TEXT DEFAULT '', username TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS academic_years(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, start_month TEXT NOT NULL, end_month TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'active', created_at TEXT NOT NULL, closed_at TEXT, closed_by TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS enrollments(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), academic_year_id INTEGER NOT NULL REFERENCES academic_years(id), class_ids TEXT DEFAULT '', fee REAL, status TEXT NOT NULL DEFAULT 'active', enrolled_on TEXT, created_at TEXT NOT NULL, UNIQUE(student_id,academic_year_id));
        CREATE TABLE IF NOT EXISTS closed_periods(month TEXT PRIMARY KEY, closed_at TEXT NOT NULL, closed_by TEXT DEFAULT '', reason TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS fee_items(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), academic_year_id INTEGER, type TEXT NOT NULL, name TEXT DEFAULT '', amount REAL NOT NULL, periodicity TEXT NOT NULL DEFAULT 'monthly', month TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1, created_by TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS adjustments(id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id), month TEXT NOT NULL, type TEXT NOT NULL, amount REAL NOT NULL, reason TEXT DEFAULT '', created_by TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS refunds(id INTEGER PRIMARY KEY, payment_id INTEGER NOT NULL REFERENCES payments(id), amount REAL NOT NULL, method TEXT DEFAULT 'especes', refunded_at TEXT NOT NULL, reason TEXT DEFAULT '', created_by TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY, category TEXT NOT NULL, description TEXT DEFAULT '', amount REAL NOT NULL, expense_date TEXT NOT NULL, method TEXT DEFAULT 'especes', responsible TEXT DEFAULT '', note TEXT DEFAULT '', status TEXT NOT NULL DEFAULT 'active', cancelled_at TEXT, cancelled_by TEXT DEFAULT '', cancel_reason TEXT DEFAULT '', created_by TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS cash_sessions(id INTEGER PRIMARY KEY, session_date TEXT UNIQUE NOT NULL, opening_amount REAL NOT NULL DEFAULT 0, counted_amount REAL, expected_amount REAL, difference REAL, status TEXT NOT NULL DEFAULT 'open', opened_by TEXT DEFAULT '', closed_by TEXT DEFAULT '', opened_at TEXT NOT NULL, closed_at TEXT, note TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS cash_movements(id INTEGER PRIMARY KEY, movement_date TEXT NOT NULL, direction TEXT NOT NULL, amount REAL NOT NULL, label TEXT DEFAULT '', created_by TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_fee_items_student ON fee_items(student_id,active);
        CREATE INDEX IF NOT EXISTS idx_adjustments_student_month ON adjustments(student_id,month);
        CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(expense_date,status);
        CREATE INDEX IF NOT EXISTS idx_refunds_payment ON refunds(payment_id);
        CREATE TABLE IF NOT EXISTS teachers(id INTEGER PRIMARY KEY, first_name TEXT NOT NULL, last_name TEXT NOT NULL, phone TEXT DEFAULT '', email TEXT DEFAULT '', specialty TEXT DEFAULT '', employment_type TEXT DEFAULT '', salary REAL, availability TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1, notes TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS subjects(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, coefficient REAL NOT NULL DEFAULT 1, active INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS rooms(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, capacity INTEGER DEFAULT 30, active INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS teacher_subjects(teacher_id INTEGER NOT NULL REFERENCES teachers(id), subject_id INTEGER NOT NULL REFERENCES subjects(id), PRIMARY KEY(teacher_id,subject_id));
        CREATE TABLE IF NOT EXISTS teacher_classes(teacher_id INTEGER NOT NULL REFERENCES teachers(id), class_id INTEGER NOT NULL REFERENCES classes(id), PRIMARY KEY(teacher_id,class_id));
        CREATE TABLE IF NOT EXISTS timetable_slots(id INTEGER PRIMARY KEY, academic_year_id INTEGER, class_id INTEGER NOT NULL REFERENCES classes(id), teacher_id INTEGER REFERENCES teachers(id), subject_id INTEGER REFERENCES subjects(id), room_id INTEGER REFERENCES rooms(id), day_of_week INTEGER NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS assessments(id INTEGER PRIMARY KEY, class_id INTEGER NOT NULL REFERENCES classes(id), subject_id INTEGER REFERENCES subjects(id), subject_name TEXT DEFAULT '', name TEXT NOT NULL, type TEXT DEFAULT 'exam', period TEXT DEFAULT '', coefficient REAL NOT NULL DEFAULT 1, max_score REAL NOT NULL DEFAULT 20, assessment_date TEXT DEFAULT '', created_by TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS grades(id INTEGER PRIMARY KEY, assessment_id INTEGER NOT NULL REFERENCES assessments(id), student_id INTEGER NOT NULL REFERENCES students(id), score REAL, comment TEXT DEFAULT '', created_by TEXT DEFAULT '', updated_at TEXT NOT NULL, UNIQUE(assessment_id,student_id));
        CREATE TABLE IF NOT EXISTS message_templates(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, kind TEXT DEFAULT 'general', body TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_timetable_day ON timetable_slots(day_of_week,start_time);
        CREATE INDEX IF NOT EXISTS idx_grades_student ON grades(student_id);
        CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY, username TEXT DEFAULT '', action TEXT NOT NULL, entity_type TEXT DEFAULT '', entity_id INTEGER, details TEXT DEFAULT '', ip TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_payments_student_month ON payments(student_id,month);
        CREATE INDEX IF NOT EXISTS idx_payments_month ON payments(month);
        CREATE INDEX IF NOT EXISTS idx_students_active_name ON students(active,last_name,first_name);
        CREATE INDEX IF NOT EXISTS idx_students_phone ON students(parent_phone);
        CREATE INDEX IF NOT EXISTS idx_student_classes_class ON student_classes(class_id,student_id);
        CREATE INDEX IF NOT EXISTS idx_sessions_token ON sessions(token_hash);
        CREATE INDEX IF NOT EXISTS idx_login_history_user_time ON login_history(username,created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_fee_assignments_student_month ON fee_assignments(student_id,effective_month DESC);
        """)
        # --- Stage 1 migrations (idempotent) ---
        pay_cols=[r[1] for r in c.execute("PRAGMA table_info(payments)")]
        for col,ddl in [("status","TEXT NOT NULL DEFAULT 'active'"),("cancelled_at","TEXT"),("cancelled_by","TEXT DEFAULT ''"),("cancel_reason","TEXT DEFAULT ''"),("fee_snapshot","REAL"),("remaining_after","REAL"),("idempotency_key","TEXT")]:
            if col not in pay_cols:
                c.execute(f"ALTER TABLE payments ADD COLUMN {col} {ddl}")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_idempotency ON payments(idempotency_key) WHERE idempotency_key IS NOT NULL AND idempotency_key<>''")
        stu_cols=[r[1] for r in c.execute("PRAGMA table_info(students)")]
        for col,ddl in [("reference","TEXT"),("academic_year_id","INTEGER"),("guardian2_name","TEXT DEFAULT ''"),("guardian2_phone","TEXT DEFAULT ''"),("emergency_name","TEXT DEFAULT ''"),("emergency_phone","TEXT DEFAULT ''"),("address","TEXT DEFAULT ''"),("documents","TEXT DEFAULT ''"),("photo","TEXT DEFAULT ''")]:
            if col not in stu_cols: c.execute(f"ALTER TABLE students ADD COLUMN {col} {ddl}")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_students_reference ON students(reference) WHERE reference IS NOT NULL AND reference<>''")
        cls_cols=[r[1] for r in c.execute("PRAGMA table_info(classes)")]
        if "academic_year_id" not in cls_cols: c.execute("ALTER TABLE classes ADD COLUMN academic_year_id INTEGER")
        if "academic_year_id" not in pay_cols: c.execute("ALTER TABLE payments ADD COLUMN academic_year_id INTEGER")
        act_cols=[r[1] for r in c.execute("PRAGMA table_info(activity_log)")]
        for col in ("username",):
            if col not in act_cols:
                c.execute(f"ALTER TABLE activity_log ADD COLUMN {col} TEXT DEFAULT ''")
        # Receipt sequence: monotonic, never reused (backfill from history).
        if not c.execute("SELECT 1 FROM receipt_sequence WHERE id=1").fetchone():
            max_n=0
            for (rn,) in c.execute("SELECT receipt_no FROM payments WHERE receipt_no IS NOT NULL"):
                m=re.search(r"-(\d+)$", str(rn))
                if m: max_n=max(max_n,int(m.group(1)))
            total=c.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
            c.execute("INSERT INTO receipt_sequence(id,next_value) VALUES(1,?)",(max(max_n,total)+1,))

        # Migration: deletions recorded before Historique activité existed.
        c.execute("""INSERT OR IGNORE INTO activity_log(action,entity_type,entity_id,name,details,amount,class_name,created_at)
            SELECT action,entity_type,entity_id,name,details,amount,class_name,deleted_at FROM deletions""")
        # Migration: existing databases created before WhatsApp tracking.
        if "whatsapp_sent_at" not in [r[1] for r in c.execute("PRAGMA table_info(payments)")]:
            c.execute("ALTER TABLE payments ADD COLUMN whatsapp_sent_at TEXT")
        if "class_ids" not in [r[1] for r in c.execute("PRAGMA table_info(attendance_archive)")]:
            c.execute("ALTER TABLE attendance_archive ADD COLUMN class_ids TEXT DEFAULT ''")
        # Migration: date d'inscription. enrolled_on (YYYY-MM-DD) already
        # existed but was never used for unpaid logic; add enrolled_at /
        # created_at and backfill every student so months before inscription
        # never generate impayés. Priority: existing enrolled_on, then
        # enrolled_at, then created timestamp, then earliest payment month,
        # else today. An earlier payment also pulls inscription back to that
        # month (proof the student was already enrolled then).
        student_cols=[r[1] for r in c.execute("PRAGMA table_info(students)")]
        for col in ("enrolled_on","enrolled_at","created_at"):
            if col not in student_cols:
                c.execute(f"ALTER TABLE students ADD COLUMN {col} TEXT DEFAULT ''")
        _today=date.today().isoformat()
        for st in c.execute("SELECT id,enrolled_on,enrolled_at,created_at FROM students").fetchall():
            def _d(v):
                v=str(v or "")[:10]
                try: return date.fromisoformat(v).isoformat()
                except ValueError: return ""
            enrolled=_d(st[1]) or _d(st[2]) or _d(st[3])
            earliest=c.execute("SELECT MIN(month) FROM payments WHERE student_id=?",(st[0],)).fetchone()[0]
            if earliest and re.fullmatch(r"\d{4}-\d{2}",str(earliest)):
                first=earliest+"-01"
                if not enrolled or first[:7]<enrolled[:7]: enrolled=first
            enrolled=enrolled or _today
            c.execute("UPDATE students SET enrolled_on=?,enrolled_at=?,created_at=? WHERE id=?",
                      (enrolled,_d(st[2]) or enrolled,_d(st[3]) or enrolled,st[0]))
        # Migration: multi-class enrolment. Existing students.class_id becomes
        # the primary class in student_classes (idempotent backfill).
        c.execute("""INSERT OR IGNORE INTO student_classes(student_id,class_id,is_primary)
            SELECT s.id,s.class_id,1 FROM students s JOIN classes cl ON cl.id=s.class_id
            WHERE s.class_id IS NOT NULL""")
        # Fee assignments backfill: current fee effective from enrollment
        # month (best possible for pre-Stage-1 data; documented limitation).
        for st in c.execute("SELECT s.id,s.monthly_fee,s.enrolled_on,s.enrolled_at,s.created_at,s.class_id FROM students s").fetchall():
            if c.execute("SELECT 1 FROM fee_assignments WHERE student_id=?",(st[0],)).fetchone():
                continue
            if st[1] is not None:
                fee=float(st[1])
            else:
                fee=c.execute("SELECT COALESCE(SUM(cl.monthly_fee),0) FROM student_classes sc JOIN classes cl ON cl.id=sc.class_id WHERE sc.student_id=?",(st[0],)).fetchone()[0]
                if not fee and st[5]:
                    row=c.execute("SELECT monthly_fee FROM classes WHERE id=?",(st[5],)).fetchone()
                    fee=float(row[0]) if row else 0
            eff=str(st[2] or st[3] or st[4] or date.today().isoformat())[:7]
            if not valid_month(eff): eff=date.today().isoformat()[:7]
            c.execute("INSERT OR IGNORE INTO fee_assignments(student_id,effective_month,fee,reason,created_at) VALUES(?,?,?,?,?)",
                      (st[0],eff,float(fee or 0),"migration-backfill",datetime.now().isoformat(timespec="seconds")))
        # Default academic year (Sep-Aug) + backfill existing records.
        _today=date.today()
        _start_y=_today.year if _today.month>=9 else _today.year-1
        _yname=f"{_start_y}-{_start_y+1}"
        if not c.execute("SELECT 1 FROM academic_years").fetchone():
            c.execute("INSERT INTO academic_years(name,start_month,end_month,status,created_at) VALUES(?,?,?,'active',?)",
                      (_yname,f"{_start_y}-09",f"{_start_y+1}-08",datetime.now().isoformat(timespec="seconds")))
        _cur=c.execute("SELECT value FROM settings WHERE key='current_academic_year_id'").fetchone()
        if not _cur:
            _yid=c.execute("SELECT id FROM academic_years ORDER BY start_month DESC LIMIT 1").fetchone()[0]
            c.execute("INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES('current_academic_year_id',?,?)",
                      (str(_yid),datetime.now().isoformat(timespec="seconds")))
        else:
            _yid=int(_cur[0])
        c.execute("UPDATE students SET academic_year_id=? WHERE academic_year_id IS NULL",(_yid,))
        c.execute("UPDATE classes SET academic_year_id=? WHERE academic_year_id IS NULL",(_yid,))
        for _st in c.execute("SELECT id,class_id,enrolled_on,created_at FROM students").fetchall():
            _cids=[str(r[0]) for r in c.execute("SELECT class_id FROM student_classes WHERE student_id=?",(_st[0],))]
            if not _cids and _st[1]: _cids=[str(_st[1])]
            c.execute("INSERT OR IGNORE INTO enrollments(student_id,academic_year_id,class_ids,enrolled_on,created_at) VALUES(?,?,?,?,?)",
                      (_st[0],_yid,",".join(_cids),_st[2],datetime.now().isoformat(timespec="seconds")))
        for _i,(_sid,) in enumerate(c.execute("SELECT id FROM students WHERE reference IS NULL OR reference='' ORDER BY id").fetchall()):
            _n=c.execute("SELECT COUNT(*) FROM students WHERE reference IS NOT NULL AND reference<>''").fetchone()[0]+1
            c.execute("UPDATE students SET reference=? WHERE id=?",(f"ETU-{_n:04d}",_sid))
        for _pay in c.execute("SELECT id,month FROM payments WHERE academic_year_id IS NULL").fetchall():
            _yr=c.execute("SELECT id FROM academic_years WHERE start_month<=? AND end_month>=? ORDER BY start_month DESC LIMIT 1",(_pay[1],_pay[1])).fetchone()
            c.execute("UPDATE payments SET academic_year_id=? WHERE id=?",((_yr[0] if _yr else _yid),_pay[0]))
        c.execute(f"PRAGMA user_version={app_config.SCHEMA_VERSION}")
        if os.environ.get("ECOLE_SEED","1")=="1" and c.execute("SELECT COUNT(*) FROM classes").fetchone()[0]==0:
            seed(c)

def seed(c):
    classes=[("6eme A","College","Mme Alaoui",300,30),("3eme B","College","M. Benali",350,28),("Bac Sciences","Lycee","M. Idrissi",500,25),("Soutien Maths","Soutien","Mme Alaoui",200,20)]
    ids=[]
    for x in classes: ids.append(c.execute("INSERT INTO classes(name,level,teacher,monthly_fee,capacity) VALUES(?,?,?,?,?)",x).lastrowid)
    students=[("Yasmine","El Amrani",0,"Sara El Amrani","0612345678"),("Omar","Benali",0,"Karim Benali","0623456789"),("Salma","Idrissi",1,"Nadia Idrissi","0634567890"),("Adam","Tazi",1,"Hicham Tazi","0645678901"),("Lina","Berrada",2,"Meryem Berrada","0656789012"),("Youssef","Amrani",2,"Rachid Amrani","0667890123"),("Nour","Haddad",3,"Laila Haddad","0678901234"),("Karim","Sefrioui",3,"Omar Sefrioui","0689012345")]
    sids=[]; today=date.today().isoformat(); month=today[:7]
    for f,l,ci,p,ph in students:
        sid=c.execute("INSERT INTO students(first_name,last_name,class_id,parent_name,parent_phone,enrolled_on,enrolled_at,created_at) VALUES(?,?,?,?,?,?,?,?)",(f,l,ids[ci],p,ph,today,today,today)).lastrowid; sids.append(sid)
        c.execute("INSERT OR IGNORE INTO student_classes(student_id,class_id,is_primary) VALUES(?,?,1)",(sid,ids[ci]))
    fees=[300,300,350,350,500,0,200,0]
    for i,(sid,amt) in enumerate(zip(sids,fees)):
        if amt: c.execute("INSERT INTO payments(student_id,amount,month,method,paid_at,receipt_no) VALUES(?,?,?,?,?,?)",(sid,amt,month,"especes",today,f"REC-{month.replace('-','')}-{i+1:04d}"))
    for i,sid in enumerate(sids):
        c.execute("INSERT INTO attendance(student_id,day,status) VALUES(?,?,?)",(sid,today,"absent" if i in (2,7) else "present"))
    for sid in sids:
        row=c.execute("SELECT COALESCE(s.monthly_fee,(SELECT COALESCE(SUM(cl.monthly_fee),0) FROM student_classes sc JOIN classes cl ON cl.id=sc.class_id WHERE sc.student_id=s.id),0) FROM students s WHERE s.id=?",(sid,)).fetchone()
        c.execute("INSERT OR IGNORE INTO fee_assignments(student_id,effective_month,fee,reason,created_at) VALUES(?,?,?,?,?)",(sid,month,float(row[0] or 0),"seed",today))

@app.on_event("startup")
def startup():
    init()
    from app import backup as _backup
    _backup.start_background()  # integrity check + daily backup, hourly

class ClassIn(BaseModel):
    name:str; level:str=""; teacher:str=""; monthly_fee:float=Field(ge=0); capacity:int=30; active:bool=True; fee_effective_month:str=""
class StudentIn(BaseModel):
    first_name:str; last_name:str; class_id:int|None=None; class_ids:list[int]|None=None; parent_name:str=""; parent_phone:str=""; monthly_fee:float|None=None; enrolled_on:str=""; enrolled_at:str=""; active:bool=True; notes:str=""; override_capacity:bool=False; fee_effective_month:str=""; guardian2_name:str=""; guardian2_phone:str=""; emergency_name:str=""; emergency_phone:str=""; address:str=""; documents:str=""
class PaymentIn(BaseModel):
    student_id:int; amount:float=Field(gt=0); month:str; method:str="especes"; paid_at:str=""; note:str=""; override_closed:bool=False
class AttendanceIn(BaseModel):
    day:str; items:list[dict]
class ReminderIn(BaseModel):
    student_id:int; month:str; interval_hours:float=Field(default=48,gt=0,le=24*365)
class AttendanceArchiveIn(BaseModel):
    day:str=""
class AttendanceAutoArchiveIn(BaseModel):
    archive_time:str="18:00"
class SettingsIn(BaseModel):
    app_name:str=""; school_name:str=""; school_info:str=""
    backup_dir:str|None=None  # None = unchanged, "" = default backups/
class LogoIn(BaseModel):
    data_url:str
class WhatsAppSendIn(BaseModel):
    phone:str; message:str=Field(min_length=1,max_length=4096)
class CancelPaymentIn(BaseModel):
    reason:str=""
class SetupIn(BaseModel):
    username:str; password:str; display_name:str=""
class LoginIn(BaseModel):
    username:str; password:str
class ChangePasswordIn(BaseModel):
    current_password:str; new_password:str
class UserIn(BaseModel):
    username:str; password:str=""; display_name:str=""; role:str="readonly"; active:bool=True
class UserUpdateIn(BaseModel):
    display_name:str=""; role:str="readonly"; active:bool=True
class RestoreIn(BaseModel):
    name:str; restore_whatsapp:bool=False
class AcademicYearIn(BaseModel):
    name:str; start_month:str; end_month:str
class ReenrollIn(BaseModel):
    academic_year_id:int; class_ids:list[int]|None=None; monthly_fee:float|None=None
class FeeItemIn(BaseModel):
    student_id:int; type:str; name:str=""; amount:float=Field(ge=0); periodicity:str="monthly"; month:str=""
class AdjustmentIn(BaseModel):
    student_id:int; month:str; type:str; amount:float=Field(gt=0); reason:str=""
class RefundIn(BaseModel):
    amount:float=Field(gt=0); method:str="especes"; reason:str=""; refunded_at:str=""
class ExpenseIn(BaseModel):
    category:str; description:str=""; amount:float=Field(gt=0); expense_date:str=""; method:str="especes"; responsible:str=""; note:str=""
class CashOpenIn(BaseModel):
    session_date:str=""; opening_amount:float=0; note:str=""
class CashCloseIn(BaseModel):
    counted_amount:float=Field(ge=0); note:str=""
class CashMovementIn(BaseModel):
    movement_date:str=""; direction:str; amount:float=Field(gt=0); label:str=""
class TeacherIn(BaseModel):
    first_name:str; last_name:str; phone:str=""; email:str=""; specialty:str=""; employment_type:str=""; salary:float|None=None; availability:str=""; active:bool=True; notes:str=""; subject_ids:list[int]|None=None; class_ids:list[int]|None=None
class SubjectIn(BaseModel):
    name:str; coefficient:float=1
class RoomIn(BaseModel):
    name:str; capacity:int=30
class TimetableIn(BaseModel):
    class_id:int; teacher_id:int|None=None; subject_id:int|None=None; room_id:int|None=None; day_of_week:int; start_time:str; end_time:str
class AssessmentIn(BaseModel):
    class_id:int; subject_id:int|None=None; subject_name:str=""; name:str; type:str="exam"; period:str=""; coefficient:float=1; max_score:float=20; assessment_date:str=""
class GradeItem(BaseModel):
    student_id:int; score:float|None=None; comment:str=""
class GradesIn(BaseModel):
    assessment_id:int; items:list[GradeItem]
class ModuleIn(BaseModel):
    enabled:bool
class TemplateIn(BaseModel):
    name:str; kind:str="general"; body:str

# --- Authentication / authorization (Stage 1) ---
_PUBLIC_PATHS = {"/", "/health", "/api/auth/status", "/api/auth/setup", "/api/auth/login"}

def _user_dict(u):
    return {"id": u["id"], "username": u["username"],
            "display_name": u["display_name"] or u["username"],
            "role": u["role"], "role_label": sec.ROLES.get(u["role"], u["role"]),
            "active": bool(u["active"]),
            "must_change_password": bool(u["must_change_password"]),
            "permissions": sorted(sec.ROLE_PERMISSIONS.get(u["role"], set()))}

def _audit(c, action, entity_type="", entity_id=None, details="", username=None, ip=""):
    user = _current_user.get()
    c.execute("INSERT INTO audit_log(username,action,entity_type,entity_id,details,ip,created_at) VALUES(?,?,?,?,?,?,?)",
              (username or (user or {}).get("username", ""), action, entity_type,
               entity_id, details or "", ip or "",
               datetime.now().isoformat(timespec="seconds")))

def _session_user(c, request):
    token = request.cookies.get("ecole_session", "")
    if not token:
        return None, None
    row = c.execute("""SELECT s.*,u.username,u.display_name,u.role,u.active,u.must_change_password
        FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?""",
        (sec.hash_token(token),)).fetchone()
    if not row or not row["active"]:
        return None, None
    if row["expires_at"] <= datetime.now().isoformat(timespec="seconds"):
        c.execute("DELETE FROM sessions WHERE id=?", (row["id"],))
        return None, None
    user = {"id": row["user_id"], "username": row["username"],
            "display_name": row["display_name"], "role": row["role"],
            "active": row["active"], "must_change_password": row["must_change_password"]}
    return user, row

@app.middleware("http")
async def security_middleware(request: Request, call_next):
    path = request.url.path
    user = None
    if app_config.auth_enabled() and path.startswith("/api/") and path not in _PUBLIC_PATHS:
        with db() as c:
            user, session = _session_user(c, request)
            if not user:
                return JSONResponse({"detail": "Authentification requise"}, status_code=401)
            perm = sec.permission_for(request.method, path)
            if not sec.has_permission(user["role"], perm):
                return JSONResponse({"detail": "Permission insuffisante"}, status_code=403)
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                csrf = request.headers.get("x-csrf-token", "")
                if not csrf or sec.hash_token(csrf) != session["csrf_hash"]:
                    return JSONResponse({"detail": "Jeton CSRF invalide"}, status_code=403)
    elif not app_config.auth_enabled():
        user = {"id": 0, "username": "system", "display_name": "Système (tests)",
                "role": "super_admin", "active": 1, "must_change_password": 0}
    else:
        # Public page: still resolve the user when a session exists.
        try:
            with db() as c:
                user, _ = _session_user(c, request)
        except Exception:
            user = None
    token_ctx = _current_user.set(user)
    try:
        response = await call_next(request)
    finally:
        _current_user.reset(token_ctx)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; frame-ancestors 'none'")
    if path.startswith("/static/") or path == "/":
        response.headers["Cache-Control"] = "no-cache"
    return response

def _validate_password(password):
    if len(password or "") < 10:
        raise HTTPException(422, "Mot de passe trop court (10 caractères minimum)")

def _create_session(c, user, request):
    token, csrf = sec.new_token(), sec.new_token()
    now = datetime.now()
    expires = now + timedelta(hours=app_config.session_hours())
    c.execute("INSERT INTO sessions(user_id,token_hash,csrf_hash,created_at,expires_at,ip,user_agent) VALUES(?,?,?,?,?,?,?)",
              (user["id"], sec.hash_token(token), sec.hash_token(csrf),
               now.isoformat(timespec="seconds"), expires.isoformat(timespec="seconds"),
               request.client.host if request.client else "",
               request.headers.get("user-agent", "")[:200]))
    return token, csrf, expires

def _login_response(c, user, request, status_code=200):
    token, csrf, expires = _create_session(c, user, request)
    resp = JSONResponse({"user": _user_dict(user), "csrf_token": csrf}, status_code=status_code)
    resp.set_cookie("ecole_session", token, httponly=True, samesite="lax",
                    path="/", max_age=app_config.session_hours() * 3600)
    return resp

@app.get("/api/auth/status")
def auth_status(request: Request):
    with db() as c:
        setup_required = app_config.auth_enabled() and not c.execute(
            "SELECT 1 FROM users").fetchone()
        user, session = _session_user(c, request) if app_config.auth_enabled() else (None, None)
    return {"auth_enabled": app_config.auth_enabled(),
            "setup_required": bool(setup_required),
            "version": app_config.VERSION,
            "user": _user_dict(user) if user else None}

@app.post("/api/auth/setup", status_code=201)
def auth_setup(x: SetupIn, request: Request):
    if not app_config.auth_enabled():
        raise HTTPException(409, "Authentification désactivée (mode test)")
    username = x.username.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,40}", username):
        raise HTTPException(422, "Nom d'utilisateur invalide (3-40 caractères)")
    _validate_password(x.password)
    now = datetime.now().isoformat(timespec="seconds")
    with db() as c:
        if c.execute("SELECT 1 FROM users").fetchone():
            raise HTTPException(409, "Un administrateur existe déjà")
        uid = c.execute("""INSERT INTO users(username,display_name,password_hash,role,active,created_at,updated_at)
            VALUES(?,?,?,'super_admin',1,?,?)""",
            (username, x.display_name.strip() or username,
             sec.hash_password(x.password), now, now)).lastrowid
        _audit(c, "setup_admin", "user", uid, username, username=username,
               ip=request.client.host if request.client else "")
        c.execute("INSERT INTO login_history(username,user_id,success,ip,created_at) VALUES(?,?,1,?,?)",
                  (username, uid, request.client.host if request.client else "", now))
        user = dict(c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())
        return _login_response(c, user, request, status_code=201)

@app.post("/api/auth/login")
def auth_login(x: LoginIn, request: Request):
    username = x.username.strip().lower()
    ip = request.client.host if request.client else ""
    now = datetime.now()
    with db() as c:
        since = (now - timedelta(minutes=15)).isoformat(timespec="seconds")
        failures = c.execute("""SELECT COUNT(*) FROM login_history
            WHERE username=? AND success=0 AND created_at>=?""",
            (username, since)).fetchone()[0]
        if failures >= 5:
            raise HTTPException(429, "Trop de tentatives. Réessayez dans 15 minutes.")
        row = c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        ok = bool(row and row["active"] and sec.verify_password(x.password, row["password_hash"]))
        c.execute("INSERT INTO login_history(username,user_id,success,ip,created_at) VALUES(?,?,?,?,?)",
                  (username, row["id"] if row else None, int(ok), ip,
                   now.isoformat(timespec="seconds")))
        if not ok:
            _audit(c, "login_failed", "user", row["id"] if row else None,
                   username, username=username, ip=ip)
            c.commit()  # persist failure before raising (brute-force counter)
            raise HTTPException(401, "Identifiant ou mot de passe incorrect")
        c.execute("UPDATE users SET last_login_at=? WHERE id=?",
                  (now.isoformat(timespec="seconds"), row["id"]))
        _audit(c, "login", "user", row["id"], username, username=username, ip=ip)
        return _login_response(c, dict(row), request)

@app.post("/api/auth/logout")
def auth_logout(request: Request):
    token = request.cookies.get("ecole_session", "")
    with db() as c:
        if token:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (sec.hash_token(token),))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie("ecole_session", path="/")
    return resp

@app.get("/api/auth/me")
def auth_me(request: Request):
    if not app_config.auth_enabled():
        return {"user": {"id": 0, "username": "system", "display_name": "Système (tests)",
                         "role": "super_admin", "role_label": sec.ROLES["super_admin"],
                         "active": True, "must_change_password": False,
                         "permissions": sorted(sec.ROLE_PERMISSIONS["super_admin"])},
                "csrf_token": ""}
    with db() as c:
        user, session = _session_user(c, request)
        if not user:
            raise HTTPException(401, "Authentification requise")
        # Rotate CSRF token on each /me so the SPA always has a fresh one.
        csrf = sec.new_token()
        c.execute("UPDATE sessions SET csrf_hash=? WHERE id=?",
                  (sec.hash_token(csrf), session["id"]))
    return {"user": _user_dict(user), "csrf_token": csrf}

@app.post("/api/auth/change-password")
def auth_change_password(x: ChangePasswordIn, request: Request):
    _validate_password(x.new_password)
    with db() as c:
        user, session = _session_user(c, request)
        if not user:
            raise HTTPException(401, "Authentification requise")
        row = c.execute("SELECT * FROM users WHERE id=?", (user["id"],)).fetchone()
        if not sec.verify_password(x.current_password, row["password_hash"]):
            raise HTTPException(401, "Mot de passe actuel incorrect")
        now = datetime.now().isoformat(timespec="seconds")
        c.execute("UPDATE users SET password_hash=?,must_change_password=0,updated_at=? WHERE id=?",
                  (sec.hash_password(x.new_password), now, user["id"]))
        c.execute("DELETE FROM sessions WHERE user_id=? AND id<>?", (user["id"], session["id"]))
        _audit(c, "password_changed", "user", user["id"])
    return {"ok": True}

@app.get("/api/auth/users")
def list_users():
    with db() as c:
        return [_user_dict(dict(r)) for r in c.execute("SELECT * FROM users ORDER BY username")]

@app.post("/api/auth/users", status_code=201)
def create_user(x: UserIn):
    username = x.username.strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,40}", username):
        raise HTTPException(422, "Nom d'utilisateur invalide")
    if x.role not in sec.ROLES:
        raise HTTPException(422, "Rôle invalide")
    _validate_password(x.password)
    now = datetime.now().isoformat(timespec="seconds")
    with db() as c:
        if c.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise HTTPException(409, "Utilisateur déjà existant")
        uid = c.execute("""INSERT INTO users(username,display_name,password_hash,role,active,must_change_password,created_at,updated_at)
            VALUES(?,?,?,?,?,1,?,?)""",
            (username, x.display_name.strip() or username, sec.hash_password(x.password),
             x.role, int(x.active), now, now)).lastrowid
        _audit(c, "user_created", "user", uid, f"{username} ({x.role})")
        return _user_dict(dict(c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()))

@app.put("/api/auth/users/{uid}")
def update_user(uid: int, x: UserUpdateIn):
    if x.role not in sec.ROLES:
        raise HTTPException(422, "Rôle invalide")
    now = datetime.now().isoformat(timespec="seconds")
    with db() as c:
        row = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not row:
            raise HTTPException(404, "Utilisateur introuvable")
        if row["role"] == "super_admin" and (x.role != "super_admin" or not x.active):
            others = c.execute("""SELECT COUNT(*) FROM users
                WHERE role='super_admin' AND active=1 AND id<>?""", (uid,)).fetchone()[0]
            if not others:
                raise HTTPException(409, "Impossible de désactiver le dernier super administrateur")
        c.execute("UPDATE users SET display_name=?,role=?,active=?,updated_at=? WHERE id=?",
                  (x.display_name.strip() or row["display_name"], x.role,
                   int(x.active), now, uid))
        if not x.active:
            c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        _audit(c, "user_updated", "user", uid, f"{row['username']} ({x.role}, actif={x.active})")
        return _user_dict(dict(c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()))

@app.post("/api/auth/users/{uid}/reset-password")
def reset_user_password(uid: int):
    """Admin-issued temporary password (local edition; shown once)."""
    temp = sec.new_token()[:16]
    now = datetime.now().isoformat(timespec="seconds")
    with db() as c:
        row = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        if not row:
            raise HTTPException(404, "Utilisateur introuvable")
        c.execute("UPDATE users SET password_hash=?,must_change_password=1,updated_at=? WHERE id=?",
                  (sec.hash_password(temp), now, uid))
        c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        _audit(c, "password_reset", "user", uid, row["username"])
    return {"username": row["username"], "temporary_password": temp,
            "must_change_password": True}

@app.get("/api/auth/login-history")
def login_history(limit: int = 100):
    limit = max(1, min(limit, 500))
    with db() as c:
        return rows(c.execute("SELECT * FROM login_history ORDER BY id DESC LIMIT ?", (limit,)))


def rows(cur): return [dict(r) for r in cur.fetchall()]
# A student may follow courses in 2 or 3 classes (student_classes, many-to-many);
# students.class_id stays as the primary (first) class for backward compat.
def _class_names_sql(ref="s.id"):
    return (f"(SELECT GROUP_CONCAT(name,' + ') FROM (SELECT cl2.name AS name FROM student_classes sc "
            f"JOIN classes cl2 ON cl2.id=sc.class_id WHERE sc.student_id={ref} "
            f"ORDER BY sc.is_primary DESC,cl2.name))")
def _class_ids_sql(ref="s.id"):
    return (f"(SELECT GROUP_CONCAT(id,',') FROM (SELECT cl2.id AS id FROM student_classes sc "
            f"JOIN classes cl2 ON cl2.id=sc.class_id WHERE sc.student_id={ref} "
            f"ORDER BY sc.is_primary DESC,cl2.name))")
def _class_fee_sql(ref="s.id",primary_fee="cl.monthly_fee"):
    return (f"CASE WHEN EXISTS(SELECT 1 FROM student_classes sc WHERE sc.student_id={ref}) "
            f"THEN (SELECT COALESCE(SUM(cl2.monthly_fee),0) FROM student_classes sc "
            f"JOIN classes cl2 ON cl2.id=sc.class_id WHERE sc.student_id={ref}) "
            f"ELSE {primary_fee} END")
def enrich_classes(out):
    """Turn class_ids_csv/class_names_csv SQL columns into lists (in place)."""
    if isinstance(out,dict): out=[out]
    for r in out:
        csv_ids=r.pop("class_ids_csv",None); csv_names=r.pop("class_names_csv",None)
        ids=[int(x) for x in str(csv_ids).split(",") if x] if csv_ids else []
        if not ids and r.get("class_id"): ids=[r["class_id"]]
        r["class_ids"]=ids
        names=[x for x in str(csv_names).split(" + ")] if csv_names else []
        if not names and r.get("class_name"): names=[r["class_name"]]
        r["class_names"]=names
        if names: r["class_name"]=" + ".join(names)
    return out
def resolve_class_ids(c,x):
    """class_ids (new, authoritative) or class_id (legacy single class)."""
    raw=x.class_ids if x.class_ids is not None else ([x.class_id] if x.class_id else [])
    ids=[]
    for cid in raw:
        if cid and cid not in ids: ids.append(cid)
    for cid in ids:
        if not c.execute("SELECT 1 FROM classes WHERE id=?",(cid,)).fetchone():
            raise HTTPException(422,f"Class {cid} not found")
    return ids
def sync_student_classes(c,sid,ids):
    c.execute("DELETE FROM student_classes WHERE student_id=?",(sid,))
    c.executemany("INSERT INTO student_classes(student_id,class_id,is_primary) VALUES(?,?,?)",
                  [(sid,cid,1 if i==0 else 0) for i,cid in enumerate(ids)])
# --- Historical fees: effective-dated assignments (Stage 1) ---
def current_fee(c, sid):
    row = c.execute("SELECT monthly_fee,class_id FROM students WHERE id=?", (sid,)).fetchone()
    if not row:
        return 0.0
    if row[0] is not None:
        return float(row[0])
    fee = c.execute("""SELECT COALESCE(SUM(cl.monthly_fee),0) FROM student_classes sc
        JOIN classes cl ON cl.id=sc.class_id WHERE sc.student_id=?""", (sid,)).fetchone()[0]
    if not fee and row[1]:
        r = c.execute("SELECT monthly_fee FROM classes WHERE id=?", (row[1],)).fetchone()
        fee = float(r[0]) if r else 0
    return float(fee or 0)

def fee_for_month(c, sid, month, fallback=None):
    row = c.execute("""SELECT fee FROM fee_assignments
        WHERE student_id=? AND effective_month<=?
        ORDER BY effective_month DESC,id DESC LIMIT 1""", (sid, month)).fetchone()
    if row:
        return float(row[0])
    row = c.execute("""SELECT fee FROM fee_assignments WHERE student_id=?
        ORDER BY effective_month ASC,id ASC LIMIT 1""", (sid,)).fetchone()
    if row:
        return float(row[0])
    return float(fallback if fallback is not None else current_fee(c, sid))

def due_for_month(c, sid, month, fallback=None):
    """Total due: historical base fee + fee items - discounts/adjustments."""
    base = fee_for_month(c, sid, month, fallback)
    extra = 0.0
    for it in c.execute("SELECT * FROM fee_items WHERE student_id=? AND active=1", (sid,)):
        if it["periodicity"] == "monthly":
            if not it["month"] or month >= it["month"]:
                extra += float(it["amount"])
        elif it["periodicity"] in ("annual", "one_time"):
            if it["month"] == month:
                extra += float(it["amount"])
    adj = 0.0
    for a in c.execute("SELECT * FROM adjustments WHERE student_id=? AND month=?", (sid, month)):
        adj += float(a["amount"]) if a["type"] == "surcharge" else -float(a["amount"])
    return max(0.0, round_money(base + extra + adj))

def refunds_total(c, payment_id=None, month=None):
    sql = "SELECT COALESCE(SUM(r.amount),0) FROM refunds r JOIN payments p ON p.id=r.payment_id WHERE 1=1"
    args = []
    if payment_id: sql += " AND r.payment_id=?"; args.append(payment_id)
    if month: sql += " AND p.month=?"; args.append(month)
    return float(c.execute(sql, args).fetchone()[0] or 0)

def current_year_id(c):
    row = c.execute("SELECT value FROM settings WHERE key='current_academic_year_id'").fetchone()
    if row:
        return int(row[0])
    row = c.execute("SELECT id FROM academic_years ORDER BY start_month DESC LIMIT 1").fetchone()
    return row[0] if row else None

def year_id_for_month(c, month):
    row = c.execute("SELECT id FROM academic_years WHERE start_month<=? AND end_month>=? ORDER BY start_month DESC LIMIT 1",
                    (month, month)).fetchone()
    return row[0] if row else current_year_id(c)

def record_fee(c, sid, effective_month, reason=""):
    eff = effective_month if valid_month(effective_month or "") else date.today().isoformat()[:7]
    fee = round_money(current_fee(c, sid))
    user = (_current_user.get() or {}).get("username", "")
    c.execute("""INSERT INTO fee_assignments(student_id,effective_month,fee,reason,created_by,created_at)
        VALUES(?,?,?,?,?,?)
        ON CONFLICT(student_id,effective_month) DO UPDATE SET
          fee=excluded.fee,reason=excluded.reason,created_by=excluded.created_by,
          created_at=excluded.created_at""",
        (sid, eff, fee, reason, user, datetime.now().isoformat(timespec="seconds")))
    return fee

def check_capacity(c, class_ids, exclude_student_id=None, override=False):
    for cid in class_ids:
        row = c.execute("SELECT name,capacity FROM classes WHERE id=?", (cid,)).fetchone()
        if not row:
            continue
        count = c.execute("""SELECT COUNT(DISTINCT s.id) FROM students s
            WHERE s.active=1 AND s.id<>? AND EXISTS(
              SELECT 1 FROM student_classes sc WHERE sc.student_id=s.id AND sc.class_id=?)""",
            (exclude_student_id or -1, cid)).fetchone()[0]
        if count >= int(row[1] or 0):
            if override:
                user = _current_user.get() or {}
                if sec.has_permission(user.get("role", ""), "capacity_override"):
                    _audit(c, "capacity_override", "class", cid,
                           f"{row['name']}: {count}/{row['capacity']}")
                    continue
                raise HTTPException(403, "Dépassement de capacité réservé aux administrateurs")
            raise HTTPException(409, f"Classe « {row['name']} » complète ({count}/{row['capacity']} élèves)")

def enrich_payment_fees(c, pays):
    for pay in pays:
        fee = pay.get("fee_snapshot")
        if fee is None:
            fee = fee_for_month(c, pay["student_id"], pay["month"], pay.get("fee"))
        pay["fee"] = float(fee or 0)
        pay["remaining"] = max(0.0, round_money(pay["fee"] - float(pay.get("paid_total") or 0)))
    return pays


def month_ok(m):
    if not re.fullmatch(r"\d{4}-\d{2}",m or ""): raise HTTPException(422,"month must be YYYY-MM")
    return m
def enrolled_date(x,fallback=""):
    """Date d'inscription from enrolled_on/enrolled_at (date or datetime)."""
    raw=str(getattr(x,"enrolled_on","") or getattr(x,"enrolled_at","") or fallback or "")[:10]
    if not raw: return date.today().isoformat()
    try: return date.fromisoformat(raw).isoformat()
    except ValueError: raise HTTPException(422,"enrolled_on must be YYYY-MM-DD")
# SQL: student's inscription month; a month only counts from inscription on.
ENROLL_MONTH_SQL="substr(COALESCE(NULLIF(s.enrolled_on,''),NULLIF(s.enrolled_at,''),NULLIF(s.created_at,''),'9999-12-31'),1,7)"
def opt_int(v):
    """Empty string (from an unselected <select>) means no filter."""
    if v is None or v=="": return None
    try: return int(v)
    except (TypeError,ValueError): raise HTTPException(422,"must be an integer")

# --- Archives > Historique activité: ajouts + suppressions (audit) ---
def _ensure_activity(c):
    c.execute("""CREATE TABLE IF NOT EXISTS deletions(id INTEGER PRIMARY KEY, entity_type TEXT NOT NULL,
        entity_id INTEGER, name TEXT NOT NULL, details TEXT DEFAULT '', amount REAL,
        class_name TEXT DEFAULT '', action TEXT NOT NULL DEFAULT 'deleted', deleted_at TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS activity_log(id INTEGER PRIMARY KEY, action TEXT NOT NULL,
        entity_type TEXT NOT NULL, entity_id INTEGER, name TEXT NOT NULL, details TEXT DEFAULT '',
        amount REAL, class_name TEXT DEFAULT '', created_at TEXT NOT NULL,
        UNIQUE(action,entity_type,entity_id,created_at,name))""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_activity_created ON activity_log(created_at DESC,id DESC)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_activity_action_type ON activity_log(action,entity_type,created_at DESC)")
    c.execute("""INSERT OR IGNORE INTO activity_log(action,entity_type,entity_id,name,details,amount,class_name,created_at)
        SELECT action,entity_type,entity_id,name,details,amount,class_name,deleted_at FROM deletions""")
def log_activity(c,action,entity_type,entity_id,name,details="",amount=None,class_name=""):
    """Save an addition/deletion in Archives > Historique activité, with timestamp.
    Called inside the same transaction as the create/delete itself."""
    _ensure_activity(c)
    now=datetime.now().isoformat(timespec="seconds")
    _u=_current_user.get() or {}
    c.execute("""INSERT OR IGNORE INTO activity_log(action,entity_type,entity_id,name,details,amount,class_name,created_at,username)
        VALUES(?,?,?,?,?,?,?,?,?)""",
        (action,entity_type,entity_id,str(name or "-"),details or "",amount,class_name or "",now,_u.get("username","")))
    if action in ("deleted","archived"):  # keep legacy deletions table in sync
        c.execute("""INSERT INTO deletions(entity_type,entity_id,name,details,amount,class_name,action,deleted_at)
            VALUES(?,?,?,?,?,?,?,?)""",
            (entity_type,entity_id,str(name or "-"),details or "",amount,class_name or "",action,now))
def log_deletion(c,entity_type,entity_id,name,details="",amount=None,class_name="",action="deleted"):
    log_activity(c,action,entity_type,entity_id,name,details,amount,class_name)
def _activity_items(c,action="",type="",q="",limit=500):
    if type and type not in ("payment","student","class"):
        raise HTTPException(422,"type must be payment, student or class")
    if action and action not in ("added","deleted","archived","cancelled","suppression"):
        raise HTTPException(422,"action must be added or suppression")
    limit=max(1,min(int(limit or 500),1000))
    sql="SELECT * FROM activity_log WHERE 1=1"; args=[]
    if action=="suppression": sql+=" AND action IN ('deleted','archived','cancelled')"
    elif action: sql+=" AND action=?"; args.append(action)
    if type: sql+=" AND entity_type=?"; args.append(type)
    if q:
        sql+=" AND (name LIKE ? OR details LIKE ? OR class_name LIKE ?)"
        args+=[f"%{q}%"]*3
    _ensure_activity(c)
    items=rows(c.execute(sql+" ORDER BY created_at DESC,id DESC LIMIT ?",args+[limit]))
    for it in items:  # explicit timestamps per kind of action
        it["added_at"]=it["created_at"] if it["action"]=="added" else None
        it["deleted_at"]=it["created_at"] if it["action"] in ("deleted","archived","cancelled") else None
    return items
@app.get("/api/activity")
def list_activity(action:str="",type:str="",q:str="",limit:int=500):
    with db() as c:
        items=_activity_items(c,action,type,q,limit)
        by_action={r[0]:r[1] for r in c.execute("SELECT action,COUNT(*) FROM activity_log GROUP BY action")}
        by_type={r[0]:r[1] for r in c.execute("SELECT entity_type,COUNT(*) FROM activity_log GROUP BY entity_type")}
    return {"activities":items,"count":len(items),
            "counts":{"added":by_action.get("added",0),
                      "suppression":by_action.get("deleted",0)+by_action.get("archived",0)+by_action.get("cancelled",0),
                      "deleted":by_action.get("deleted",0),"archived":by_action.get("archived",0),
                      "payment":by_type.get("payment",0),"student":by_type.get("student",0),
                      "class":by_type.get("class",0),"total":sum(by_action.values())},
            "action":action or None,"type":type or None,"q":q or None}
@app.get("/api/deletions")
def list_deletions(type:str="",q:str="",limit:int=500):
    """Backward compat: suppressions only, from Historique activité."""
    with db() as c:
        items=_activity_items(c,"suppression",type,q,limit)
        counts={r[0]:r[1] for r in c.execute(
            "SELECT entity_type,COUNT(*) FROM activity_log WHERE action IN ('deleted','archived','cancelled') GROUP BY entity_type")}
    return {"deletions":items,"count":len(items),
            "counts":{"payment":counts.get("payment",0),"student":counts.get("student",0),
                      "class":counts.get("class",0),"total":sum(counts.values())},
            "type":type or None,"q":q or None}

@app.get("/health")
def health(): return {"ok":True,"service":"ecole-gestion","version":app_config.VERSION,"auth_enabled":app_config.auth_enabled()}

# --- Sauvegardes automatiques (Réglages > Sauvegarde) ---
@app.get("/api/system/backup")
def backup_status():
    from app import backup as _backup
    return _backup.status()
@app.post("/api/system/backup")
def backup_now():
    from app import backup as _backup
    try:
        return _backup.create_backup("manual")
    except Exception as e:
        raise HTTPException(500,f"Sauvegarde échouée : {e}")
@app.post("/api/system/monthly-archive")
def monthly_archive_now(month:str=""):
    """Generate/refresh backups/archives-YYYY-MM.xlsx (default: current month)."""
    from app import monthly_archive
    try:
        info=monthly_archive.generate_monthly_archive(month or None)
    except ValueError as e:
        raise HTTPException(422,str(e))
    except Exception as e:
        raise HTTPException(500,f"Archive Excel échouée : {e}")
    return {**info,**monthly_archive.status()}

@app.get("/api/system/backups")
def backups_list():
    from app import restore as _restore
    return {"backups": _restore.list_backups()}

@app.post("/api/system/backups/{name}/verify")
def backup_verify(name:str):
    from app import restore as _restore
    try:
        return _restore.verify_backup(name)
    except FileNotFoundError as e:
        raise HTTPException(404,str(e))
    except ValueError as e:
        raise HTTPException(422,str(e))

@app.post("/api/system/backups/restore")
def backup_restore(x:RestoreIn):
    from app import restore as _restore
    try:
        result=_restore.restore_backup(x.name, restore_whatsapp=x.restore_whatsapp)
    except FileNotFoundError as e:
        raise HTTPException(404,str(e))
    except ValueError as e:
        raise HTTPException(422,str(e))
    try:
        init()  # apply migrations to the restored database
        with db() as c:
            _audit(c,"backup_restored","backup",None,x.name)
    except Exception:
        pass
    return result

@app.get("/api/audit")
def audit_list(limit:int=200,action:str="",entity_type:str=""):
    limit=max(1,min(limit,1000))
    sql="SELECT * FROM audit_log WHERE 1=1"; args=[]
    if action: sql+=" AND action=?"; args.append(action)
    if entity_type: sql+=" AND entity_type=?"; args.append(entity_type)
    with db() as c:
        return rows(c.execute(sql+" ORDER BY id DESC LIMIT ?",args+[limit]))

@app.get("/api/communications")
def communications_list(limit:int=200):
    limit=max(1,min(limit,1000))
    with db() as c:
        return rows(c.execute("SELECT * FROM communication_log ORDER BY id DESC LIMIT ?",(limit,)))

# --- Branding / Réglages: nom du site, nom de l'école, logo (persistés en DB) ---
LOGO_MAX_BYTES=2*1024*1024
def _settings_dict(c):
    from app import backup as _backup
    vals={r["key"]:(r["value"] or "") for r in c.execute("SELECT key,value FROM settings")}
    logo=c.execute("SELECT content_type,updated_at,length(blob) n FROM settings WHERE key='logo'").fetchone()
    has=bool(logo and logo["n"])
    return {"app_name":vals.get("app_name") or "Gestion École",
            "school_name":vals.get("school_name",""),
            "school_info":vals.get("school_info",""),
            # From vals (same transaction), not a fresh DB read: an
            # uncommitted update would still show the old folder.
            "backup_dir":(vals.get("backup_dir") or str(_backup.default_backup_dir())),
            "backup_dir_configured":vals.get("backup_dir",""),
            "backup_dir_default":str(_backup.default_backup_dir()),
            "has_logo":has,
            "logo_url":(f"/api/settings/logo?v={logo['updated_at']}" if has else None)}
def _set_setting(c,key,value):
    c.execute("""INSERT INTO settings(key,value,updated_at) VALUES(?,?,?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at""",
        (key,value,datetime.now().isoformat(timespec="seconds")))
@app.get("/api/settings")
def get_settings():
    with db() as c: return _settings_dict(c)
@app.put("/api/settings")
def update_settings(x:SettingsIn):
    app_name=x.app_name.strip()[:80] or "Gestion École"
    backup_value=None
    if x.backup_dir is not None:
        from app import backup as _backup
        raw=x.backup_dir.strip()[:500]
        if raw and raw==str(_backup.default_backup_dir()):
            raw=""  # unchanged default: keep following backups/
        try:
            # Validate + create the folder before saving anything.
            backup_value=str(_backup.validate_backup_dir(raw)) if raw else ""
        except ValueError as e:
            raise HTTPException(422,str(e))
    with db() as c:
        _old=_settings_dict(c)
        _set_setting(c,"app_name",app_name)
        _set_setting(c,"school_name",x.school_name.strip()[:120])
        _set_setting(c,"school_info",x.school_info.strip()[:200])
        if backup_value is not None:
            _set_setting(c,"backup_dir",backup_value)
        _new=_settings_dict(c)
        _audit(c,"settings_updated","settings",None,
               json.dumps({"old":{k:_old.get(k) for k in ("app_name","school_name","school_info","backup_dir")},
                           "new":{k:_new.get(k) for k in ("app_name","school_name","school_info","backup_dir")}},ensure_ascii=False))
        return _new
def _logo_type(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"): return "image/png"
    if data.startswith(b"\xff\xd8\xff"): return "image/jpeg"
    if data[:4]==b"RIFF" and data[8:12]==b"WEBP": return "image/webp"
    if data.startswith((b"GIF87a",b"GIF89a")): return "image/gif"
    return None
@app.post("/api/settings/logo")
def upload_logo(x:LogoIn):
    m=re.fullmatch(r"data:(image/(?:png|jpeg|webp|gif));base64,([A-Za-z0-9+/=\s]+)",x.data_url or "")
    if not m: raise HTTPException(422,"Logo: image PNG, JPG, WebP ou GIF uniquement")
    try: data=base64.b64decode(m.group(2),validate=False)
    except (binascii.Error,ValueError): raise HTTPException(422,"Logo: fichier image invalide")
    if not data: raise HTTPException(422,"Logo: fichier vide")
    if len(data)>LOGO_MAX_BYTES: raise HTTPException(422,"Logo trop grand (max 2 Mo)")
    ctype=_logo_type(data)
    if not ctype or ctype!=m.group(1): raise HTTPException(422,"Logo: contenu image invalide")
    with db() as c:
        c.execute("""INSERT INTO settings(key,value,blob,content_type,updated_at) VALUES('logo','',?,?,?)
            ON CONFLICT(key) DO UPDATE SET blob=excluded.blob,content_type=excluded.content_type,updated_at=excluded.updated_at""",
            (data,ctype,datetime.now().isoformat(timespec="seconds")))
        _audit(c,"logo_updated","settings",None,ctype)
        return _settings_dict(c)
@app.delete("/api/settings/logo")
def delete_logo():
    with db() as c:
        c.execute("DELETE FROM settings WHERE key='logo'")
        return _settings_dict(c)
@app.get("/api/settings/logo")
def get_logo():
    with db() as c:
        r=c.execute("SELECT blob,content_type FROM settings WHERE key='logo'").fetchone()
    if not r or not r["blob"]: raise HTTPException(404,"Aucun logo")
    return Response(bytes(r["blob"]),media_type=r["content_type"] or "image/png",
                    headers={"Cache-Control":"no-cache","X-Content-Type-Options":"nosniff"})

@app.get("/api/classes")
def list_classes():
    with db() as c: return rows(c.execute("""SELECT cl.*,(SELECT COUNT(DISTINCT s.id) FROM students s
        WHERE s.active=1 AND (s.class_id=cl.id OR EXISTS(SELECT 1 FROM student_classes sc
        WHERE sc.student_id=s.id AND sc.class_id=cl.id))) students
        FROM classes cl ORDER BY cl.name"""))
@app.post("/api/classes",status_code=201)
def create_class(x:ClassIn):
    with db() as c:
        i=c.execute("INSERT INTO classes(name,level,teacher,monthly_fee,capacity,active,academic_year_id) VALUES(?,?,?,?,?,?,?)",(x.name,x.level,x.teacher,x.monthly_fee,x.capacity,int(x.active),current_year_id(c))).lastrowid
        details=" · ".join(v for v in [x.level,("Enseignant : "+x.teacher) if x.teacher else "",
            f"Frais : {x.monthly_fee:g} DH/mois",f"Capacité : {x.capacity}"] if v)
        log_activity(c,"added","class",i,x.name,details,amount=x.monthly_fee,class_name=x.name)
        return dict(c.execute("SELECT * FROM classes WHERE id=?",(i,)).fetchone())
@app.put("/api/classes/{cid}")
def update_class(cid:int,x:ClassIn):
    with db() as c:
        old=c.execute("SELECT * FROM classes WHERE id=?",(cid,)).fetchone()
        if not old: raise HTTPException(404)
        c.execute("UPDATE classes SET name=?,level=?,teacher=?,monthly_fee=?,capacity=?,active=? WHERE id=?",(x.name,x.level,x.teacher,x.monthly_fee,x.capacity,int(x.active),cid))
        if float(old["monthly_fee"]) != float(x.monthly_fee):
            # New fee applies from the effective month onward only;
            # earlier months keep their historical assignment.
            for (sid,) in c.execute("""SELECT DISTINCT s.id FROM students s
                JOIN student_classes sc ON sc.student_id=s.id
                WHERE sc.class_id=? AND s.monthly_fee IS NULL""",(cid,)).fetchall():
                record_fee(c,sid,x.fee_effective_month,"class-fee-change")
            _audit(c,"class_fee_changed","class",cid,f"{old['monthly_fee']} -> {x.monthly_fee} dès {x.fee_effective_month or date.today().isoformat()[:7]}")
        _audit(c,"class_updated","class",cid,json.dumps({"old":dict(old),"new":x.model_dump()},ensure_ascii=False,default=str))
        return dict(c.execute("SELECT * FROM classes WHERE id=?",(cid,)).fetchone())
@app.delete("/api/classes/{cid}")
def delete_class(cid:int):
    with db() as c:
        row=c.execute("SELECT * FROM classes WHERE id=?",(cid,)).fetchone()
        if not row: raise HTTPException(404,"Classe introuvable")
        # Only active (enrolled) students block deletion. Counting every
        # historical/archived student made a class showing "0 élèves"
        # undeletable, and the old frontend swallowed the 409 silently.
        enrolled=c.execute("""SELECT COUNT(DISTINCT s.id) FROM students s WHERE s.active=1
            AND (s.class_id=? OR EXISTS(SELECT 1 FROM student_classes sc
            WHERE sc.student_id=s.id AND sc.class_id=?))""",(cid,cid)).fetchone()[0]
        if enrolled:
            raise HTTPException(409,f"Impossible de supprimer la classe « {row['name']} » : "
                f"{enrolled} élève{'s' if enrolled>1 else ''} y {'sont inscrits' if enrolled>1 else 'est inscrit'}. "
                "Déplacez ou supprimez d'abord ces élèves.")
        # Detach archived students so their FK references don't block the
        # delete; their payments/attendance archives keep denormalized names.
        c.execute("""DELETE FROM student_classes WHERE class_id=? AND student_id IN
            (SELECT id FROM students WHERE active=0)""",(cid,))
        c.execute("""UPDATE students SET class_id=(SELECT sc.class_id FROM student_classes sc
            WHERE sc.student_id=students.id ORDER BY sc.is_primary DESC,sc.class_id LIMIT 1)
            WHERE class_id=? AND active=0""",(cid,))
        if not c.execute("DELETE FROM classes WHERE id=?",(cid,)).rowcount: raise HTTPException(404,"Classe introuvable")
        details=" · ".join(x for x in [row["level"],("Enseignant : "+row["teacher"]) if row["teacher"] else "",
            f"Frais : {row['monthly_fee']:g} DH/mois",f"Capacité : {row['capacity']}"] if x)
        log_deletion(c,"class",cid,row["name"],details,amount=row["monthly_fee"],class_name=row["name"])
    return {"deleted":cid}

STUDENT_SQL=f"""SELECT s.*,COALESCE(NULLIF({_class_names_sql()},''),cl.name) class_name,
 {_class_names_sql()} class_names_csv,{_class_ids_sql()} class_ids_csv,
 COALESCE(s.monthly_fee,{_class_fee_sql()},0) fee
 FROM students s LEFT JOIN classes cl ON cl.id=s.class_id"""
@app.get("/api/students/archived")
def list_archived_students():
    with db() as c:
        return enrich_classes(rows(c.execute(STUDENT_SQL+" WHERE s.active=0 ORDER BY s.last_name,s.first_name")))

@app.post("/api/students/{sid}/restore")
def restore_student(sid:int):
    with db() as c:
        row=c.execute("SELECT first_name,last_name,active FROM students WHERE id=?",(sid,)).fetchone()
        if not row: raise HTTPException(404,"Élève introuvable")
        c.execute("UPDATE students SET active=1 WHERE id=?",(sid,))
        _audit(c,"student_restored","student",sid,f"{row[0]} {row[1]}")
        log_activity(c,"added","student",sid,f"{row[0]} {row[1]}","Élève restauré depuis les archives")
        return enrich_classes(dict(c.execute(STUDENT_SQL+" WHERE s.id=?",(sid,)).fetchone()))[0]

@app.get("/api/students")
def list_students(q:str="",class_id:str|None=None,active:bool|None=None,limit:int=0,offset:int=0):
    class_id=opt_int(class_id)
    sql=STUDENT_SQL+" WHERE 1=1"; args=[]
    if q: sql+=" AND (s.first_name||' '||s.last_name||' '||s.parent_name||' '||s.parent_phone LIKE ?)"; args.append(f"%{q}%")
    if class_id: sql+=" AND (s.class_id=? OR EXISTS(SELECT 1 FROM student_classes sc WHERE sc.student_id=s.id AND sc.class_id=?))"; args+=[class_id,class_id]
    if active is not None: sql+=" AND s.active=?"; args.append(int(active))
    sql+=" ORDER BY s.last_name,s.first_name"
    if limit: sql+=f" LIMIT {max(1,min(limit,1000))} OFFSET {max(0,offset)}"
    with db() as c: return enrich_classes(rows(c.execute(sql,args)))
@app.post("/api/students",status_code=201)
def create_student(x:StudentIn):
    with db() as c:
        ids=resolve_class_ids(c,x)
        if x.active: check_capacity(c,ids,override=x.override_capacity)
        enrolled=enrolled_date(x); now=datetime.now().isoformat(timespec="seconds")
        _n=c.execute("SELECT COUNT(*) FROM students WHERE reference IS NOT NULL AND reference<>''").fetchone()[0]+1
        _ref=f"ETU-{_n:04d}"
        while c.execute("SELECT 1 FROM students WHERE reference=?",(_ref,)).fetchone():
            _n+=1; _ref=f"ETU-{_n:04d}"
        _yid=current_year_id(c)
        i=c.execute("INSERT INTO students(first_name,last_name,class_id,parent_name,parent_phone,monthly_fee,enrolled_on,enrolled_at,created_at,active,notes,reference,academic_year_id,guardian2_name,guardian2_phone,emergency_name,emergency_phone,address,documents) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(x.first_name,x.last_name,ids[0] if ids else None,x.parent_name,x.parent_phone,x.monthly_fee,enrolled,enrolled,now,int(x.active),x.notes,_ref,_yid,x.guardian2_name,x.guardian2_phone,x.emergency_name,x.emergency_phone,x.address,x.documents)).lastrowid
        sync_student_classes(c,i,ids)
        c.execute("INSERT OR IGNORE INTO enrollments(student_id,academic_year_id,class_ids,fee,enrolled_on,created_at) VALUES(?,?,?,?,?,?)",(i,_yid,",".join(str(v) for v in ids),x.monthly_fee,enrolled,now))
        record_fee(c,i,x.fee_effective_month or enrolled[:7],"enrollment")
        stu=enrich_classes(dict(c.execute(STUDENT_SQL+" WHERE s.id=?",(i,)).fetchone()))[0]
        details=" · ".join(v for v in [("Parent : "+x.parent_name) if x.parent_name else "",
            x.parent_phone or "",("Inscription : "+enrolled) if enrolled else "",
            f"Frais : {float(stu.get('fee') or 0):g} DH/mois"] if v)
        log_activity(c,"added","student",i,f"{x.first_name} {x.last_name}".strip(),
                     details,amount=stu.get("fee"),class_name=stu.get("class_name") or "")
        return stu
@app.put("/api/students/{sid}")
def update_student(sid:int,x:StudentIn):
    with db() as c:
        ids=resolve_class_ids(c,x)
        cur=c.execute("SELECT * FROM students WHERE id=?",(sid,)).fetchone()
        if not cur: raise HTTPException(404)
        enrolled=enrolled_date(x,cur["enrolled_on"] or cur["enrolled_at"] or cur["created_at"])
        if x.active: check_capacity(c,ids,exclude_student_id=sid,override=x.override_capacity)
        if not c.execute("UPDATE students SET first_name=?,last_name=?,class_id=?,parent_name=?,parent_phone=?,monthly_fee=?,enrolled_on=?,enrolled_at=?,active=?,notes=?,guardian2_name=?,guardian2_phone=?,emergency_name=?,emergency_phone=?,address=?,documents=? WHERE id=?",(x.first_name,x.last_name,ids[0] if ids else None,x.parent_name,x.parent_phone,x.monthly_fee,enrolled,enrolled,int(x.active),x.notes,x.guardian2_name,x.guardian2_phone,x.emergency_name,x.emergency_phone,x.address,x.documents,sid)).rowcount: raise HTTPException(404)
        sync_student_classes(c,sid,ids)
        record_fee(c,sid,x.fee_effective_month,"student-update")
        _audit(c,"student_updated","student",sid,json.dumps({"old":dict(cur) if cur else {},"new":x.model_dump()},ensure_ascii=False,default=str))
        return enrich_classes(dict(c.execute(STUDENT_SQL+" WHERE s.id=?",(sid,)).fetchone()))[0]
@app.delete("/api/students/{sid}")
def delete_student(sid:int):
    with db() as c:
        stu=c.execute(STUDENT_SQL+" WHERE s.id=?",(sid,)).fetchone()
        if not stu: raise HTTPException(404,"Élève introuvable")
        stu=enrich_classes(dict(stu))[0]
        name=f"{stu['first_name']} {stu['last_name']}".strip()
        details=" · ".join(x for x in [
            ("Parent : "+stu["parent_name"]) if stu.get("parent_name") else "",
            stu.get("parent_phone") or "",
            ("Inscription : "+str(stu.get("enrolled_on") or "")[:10]) if stu.get("enrolled_on") else "",
            f"Frais : {float(stu.get('fee') or 0):g} DH/mois"] if x)
        if c.execute("SELECT COUNT(*) FROM payments WHERE student_id=?",(sid,)).fetchone()[0]:
            # Soft delete: archived (history kept). Log once, when it happens.
            if stu.get("active"):
                c.execute("UPDATE students SET active=0 WHERE id=?",(sid,))
                log_deletion(c,"student",sid,name,details,amount=stu.get("fee"),
                             class_name=stu.get("class_name") or "",action="archived")
            return {"archived":sid}
        c.execute("DELETE FROM attendance WHERE student_id=?",(sid,))
        c.execute("DELETE FROM whatsapp_reminders WHERE student_id=?",(sid,))
        c.execute("DELETE FROM student_classes WHERE student_id=?",(sid,))
        c.execute("DELETE FROM fee_assignments WHERE student_id=?",(sid,))
        c.execute("DELETE FROM fee_items WHERE student_id=?",(sid,))
        c.execute("DELETE FROM adjustments WHERE student_id=?",(sid,))
        c.execute("DELETE FROM enrollments WHERE student_id=?",(sid,))
        if not c.execute("DELETE FROM students WHERE id=?",(sid,)).rowcount: raise HTTPException(404)
        log_deletion(c,"student",sid,name,details,amount=stu.get("fee"),
                     class_name=stu.get("class_name") or "")
    return {"deleted":sid}

def unpaid(c,month):
    """Batched (Stage 4): one query per aggregate instead of 4+ per student,
    which made dashboard/unpaid O(N) round-trips at 5k-10k students."""
    students = enrich_classes(rows(c.execute(STUDENT_SQL+f" WHERE s.active=1 AND {ENROLL_MONTH_SQL}<=? ORDER BY s.last_name",(month,))))
    if not students:
        return []
    paid_map = {r[0]: float(r[1]) for r in c.execute(
        "SELECT student_id,COALESCE(SUM(amount),0) FROM payments WHERE month=? AND COALESCE(status,'active')='active' GROUP BY student_id",(month,))}
    refund_map = {r[0]: float(r[1]) for r in c.execute(
        "SELECT p.student_id,COALESCE(SUM(r.amount),0) FROM refunds r JOIN payments p ON p.id=r.payment_id WHERE p.month=? GROUP BY p.student_id",(month,))}
    reminder_map = {r[0]: (r[1], r[2]) for r in c.execute(
        "SELECT student_id,sent_at,count FROM whatsapp_reminders WHERE month=?",(month,))}
    # Historical base fee: latest assignment effective <= month, else earliest.
    fee_map = {}
    for sid, eff, fee in c.execute(
            "SELECT student_id,effective_month,fee FROM fee_assignments ORDER BY student_id,effective_month,id"):
        cur = fee_map.get(sid)
        if eff <= month:
            fee_map[sid] = float(fee)
        elif cur is None:
            fee_map[sid] = float(fee)
    extra_map = {}
    for it in c.execute("SELECT student_id,amount,periodicity,month FROM fee_items WHERE active=1"):
        sid, amount, periodicity, imonth = it[0], float(it[1]), it[2], it[3]
        if periodicity == "monthly":
            if not imonth or month >= imonth:
                extra_map[sid] = extra_map.get(sid, 0.0) + amount
        elif periodicity in ("annual", "one_time") and imonth == month:
            extra_map[sid] = extra_map.get(sid, 0.0) + amount
    adj_map = {}
    for sid, amount, typ in c.execute("SELECT student_id,amount,type FROM adjustments WHERE month=?", (month,)):
        adj_map[sid] = adj_map.get(sid, 0.0) + (float(amount) if typ == "surcharge" else -float(amount))
    out = []
    for s in students:
        sid = s["id"]
        base = fee_map.get(sid, float(s.get("fee") or 0))
        s["fee"] = max(0.0, round_money(base + extra_map.get(sid, 0.0) + adj_map.get(sid, 0.0)))
        paid = paid_map.get(sid, 0.0) - refund_map.get(sid, 0.0)
        remaining = max(0, round_money(s["fee"] - paid))
        if remaining > 0:
            rem = reminder_map.get(sid)
            out.append({**s, "paid": paid, "remaining": remaining, "month": month,
                        "reminder_sent_at": rem[0] if rem else None,
                        "reminder_count": rem[1] if rem else 0})
    return out

PAYMENT_SQL=f"""SELECT p.*,s.first_name,s.last_name,s.parent_name,s.parent_phone,s.class_id,
 COALESCE(NULLIF({_class_names_sql()},''),cl.name) class_name,
 {_class_names_sql()} class_names_csv,{_class_ids_sql()} class_ids_csv,
 COALESCE(s.monthly_fee,{_class_fee_sql()},0) fee,
 (SELECT COALESCE(SUM(amount),0) FROM payments WHERE student_id=p.student_id AND month=p.month AND COALESCE(status,'active')='active') paid_total,
 MAX(0,ROUND(COALESCE(s.monthly_fee,{_class_fee_sql()},0)-(SELECT COALESCE(SUM(amount),0) FROM payments WHERE student_id=p.student_id AND month=p.month AND COALESCE(status,'active')='active'),2)) remaining
 FROM payments p JOIN students s ON s.id=p.student_id LEFT JOIN classes cl ON cl.id=s.class_id"""
@app.get("/api/payments/unpaid")
def list_unpaid(month:str=Query(default_factory=lambda:date.today().isoformat()[:7])):
    month_ok(month)
    with db() as c: return unpaid(c,month)
@app.post("/api/payments/unpaid/reminder")
def mark_unpaid_reminder(x:ReminderIn):
    """Record a WhatsApp relance for one student+month (configurable chrono, default 48h)."""
    month_ok(x.month)
    now=datetime.now().replace(microsecond=0)
    with db() as c:
        st=c.execute("SELECT enrolled_on,enrolled_at,created_at FROM students WHERE id=?",(x.student_id,)).fetchone()
        if not st:
            raise HTTPException(404,"Student not found")
        if x.month < str(st[0] or st[1] or st[2] or "9999-12")[:7]:
            raise HTTPException(422,"Mois antérieur à la date d'inscription de l'élève")
        c.execute("""INSERT INTO whatsapp_reminders(student_id,month,sent_at,count) VALUES(?,?,?,1)
                     ON CONFLICT(student_id,month) DO UPDATE SET sent_at=excluded.sent_at,count=count+1""",
                  (x.student_id,x.month,now.isoformat(timespec="seconds")))
        rem=c.execute("SELECT sent_at,count FROM whatsapp_reminders WHERE student_id=? AND month=?",
                      (x.student_id,x.month)).fetchone()
    return {"student_id":x.student_id,"month":x.month,"reminder_sent_at":rem[0],
            "reminder_count":rem[1],
            "interval_hours":x.interval_hours,
            "next_reminder_at":(now+timedelta(hours=x.interval_hours)).isoformat(timespec="seconds")}
@app.get("/api/payments")
def list_payments(month:str="",student_id:str|None=None,q:str="",limit:int=0,offset:int=0):
    student_id=opt_int(student_id)
    sql=PAYMENT_SQL+f" WHERE p.month>={ENROLL_MONTH_SQL}"; args=[]
    if month: month_ok(month); sql+=" AND p.month=?"; args.append(month)
    if student_id: sql+=" AND p.student_id=?"; args.append(student_id)
    if q: sql+=" AND (s.first_name||' '||s.last_name LIKE ? OR p.receipt_no LIKE ?)"; args += [f"%{q}%",f"%{q}%"]
    sql+=" ORDER BY p.paid_at DESC,p.id DESC"
    if limit: sql+=f" LIMIT {max(1,min(limit,1000))} OFFSET {max(0,offset)}"
    with db() as c: return enrich_payment_fees(c,enrich_classes(rows(c.execute(sql,args))))
def archive_rows(c,year="",month="",q=""):
    """All payments ever recorded, optionally filtered by year and/or month (01-12)."""
    if year and not re.fullmatch(r"\d{4}",year): raise HTTPException(422,"year must be YYYY")
    if month:
        if not re.fullmatch(r"(0[1-9]|1[0-2])",month): raise HTTPException(422,"month must be 01-12")
    sql=PAYMENT_SQL+f" WHERE p.month>={ENROLL_MONTH_SQL}"; args=[]
    if year: sql+=" AND substr(p.month,1,4)=?"; args.append(year)
    if month: sql+=" AND substr(p.month,6,2)=?"; args.append(month)
    if q: sql+=" AND (s.first_name||' '||s.last_name LIKE ? OR p.receipt_no LIKE ?)"; args+=[f"%{q}%",f"%{q}%"]
    return enrich_payment_fees(c,enrich_classes(rows(c.execute(sql+" ORDER BY p.month DESC,p.paid_at DESC,p.id DESC",args))))

@app.get("/api/payments/archive")
def payments_archive(year:str="",month:str="",q:str=""):
    with db() as c:
        pays=archive_rows(c,year,month,q)
        years=[r[0] for r in c.execute(f"SELECT DISTINCT substr(p.month,1,4) FROM payments p JOIN students s ON s.id=p.student_id WHERE p.month>={ENROLL_MONTH_SQL} ORDER BY 1 DESC")]
        span=c.execute(f"SELECT MIN(p.month),MAX(p.month) FROM payments p JOIN students s ON s.id=p.student_id WHERE p.month>={ENROLL_MONTH_SQL}").fetchone()
    by_month={}
    active_pays=[p for p in pays if (p.get("status") or "active")=="active"]
    for p in active_pays:
        m=by_month.setdefault(p["month"],{"month":p["month"],"count":0,"total":0})
        m["count"]+=1; m["total"]=round(m["total"]+p["amount"],2)
    return {"payments":pays,"count":len(active_pays),"cancelled_count":len(pays)-len(active_pays),"total":round(sum(p["amount"] for p in active_pays),2),
            "years":years,"first_month":span[0],"last_month":span[1],
            "by_month":sorted(by_month.values(),key=lambda x:x["month"],reverse=True),
            "year":year or None,"month":month or None}

@app.get("/api/payments/archive.csv")
def payments_archive_csv(year:str="",month:str="",q:str=""):
    with db() as c: pays=archive_rows(c,year,month,q)
    # "sep=;" as the very first line tells Excel the delimiter whatever the
    # Windows regional list separator is ("," on en-US locales made Excel put
    # every row in column A). UTF-8 BOM below keeps accents readable.
    buf=io.StringIO(); buf.write("sep=;\r\n")
    w=csv.writer(buf,delimiter=";",quoting=csv.QUOTE_ALL,lineterminator="\r\n")
    w.writerow(["Reçu","Élève","Classe","Mois","Date paiement","Méthode","Montant DH","Note","Statut"])
    for p in pays:
        w.writerow([p["receipt_no"] or "",f"{p['first_name']} {p['last_name']}",p["class_name"] or "",
                    p["month"],p["paid_at"],p["method"],f"{p['amount']:.2f}",p["note"] or "",
                    "Annulé" if (p.get("status") or "active")!="active" else "Actif"])
    w.writerow([]); w.writerow(["Total","","","","","",f"{sum(p['amount'] for p in pays if (p.get('status') or 'active')=='active'):.2f}","",""])
    name=f"archives-paiements-{year or 'toutes-annees'}{('-'+month) if month else ''}.csv"
    return Response("\ufeff"+buf.getvalue(),media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition":f'attachment; filename="{name}"'})

@app.post("/api/payments",status_code=201)
def create_payment(x:PaymentIn, request:Request):
    month_ok(x.month)
    if x.method not in PAYMENT_METHODS:
        raise HTTPException(422,"Méthode de paiement invalide")
    paid_at=x.paid_at or date.today().isoformat()
    if not valid_date(paid_at):
        raise HTTPException(422,"paid_at must be YYYY-MM-DD")
    amount=round_money(x.amount)
    if amount<=0:
        raise HTTPException(422,"Montant invalide")
    idem=request.headers.get("idempotency-key","").strip()[:200] or None
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            if idem:
                existing=c.execute(PAYMENT_SQL+" WHERE p.idempotency_key=?",(idem,)).fetchone()
                if existing:
                    return enrich_payment_fees(c,enrich_classes([dict(existing)]))[0]
            stu=c.execute("SELECT active,enrolled_on,enrolled_at,created_at FROM students WHERE id=?",(x.student_id,)).fetchone()
            if not stu: raise HTTPException(404,"Student not found")
            if not stu[0]:
                raise HTTPException(422,"Élève archivé : paiement refusé (restaurer l'élève d'abord)")
            enroll_month=str(stu[1] or stu[2] or stu[3] or "9999-12")[:7]
            if x.month < enroll_month:
                raise HTTPException(422,"Mois antérieur à la date d'inscription de l'élève")
            if c.execute("SELECT 1 FROM closed_periods WHERE month=?",(x.month,)).fetchone():
                _u=_current_user.get() or {}
                if not (x.override_closed and sec.has_permission(_u.get("role",""),"finance_admin")):
                    raise HTTPException(409,"Période clôturée : paiement refusé (dérogation administrateur requise)")
                _audit(c,"closed_period_override","payment",None,x.month)
            fee=due_for_month(c,x.student_id,x.month)
            paid_before=c.execute("""SELECT COALESCE(SUM(amount),0) FROM payments
                WHERE student_id=? AND month=? AND COALESCE(status,'active')='active'""",
                (x.student_id,x.month)).fetchone()[0]
            remaining_after=max(0.0,round_money(fee-float(paid_before)-amount))
            seq=c.execute("SELECT next_value FROM receipt_sequence WHERE id=1").fetchone()
            n=int(seq[0]) if seq else c.execute("SELECT COUNT(*) FROM payments").fetchone()[0]+1
            receipt=f"REC-{x.month.replace('-','')}-{n:04d}"
            while c.execute("SELECT 1 FROM payments WHERE receipt_no=?",(receipt,)).fetchone():
                n+=1; receipt=f"REC-{x.month.replace('-','')}-{n:04d}"
            c.execute("INSERT INTO receipt_sequence(id,next_value) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET next_value=excluded.next_value",(n+1,))
            i=c.execute("""INSERT INTO payments(student_id,amount,month,method,paid_at,note,receipt_no,status,fee_snapshot,remaining_after,idempotency_key,academic_year_id)
                VALUES(?,?,?,?,?,?,?,'active',?,?,?,?)""",
                (x.student_id,amount,x.month,x.method,paid_at,x.note,receipt,fee,remaining_after,idem,year_id_for_month(c,x.month))).lastrowid
            pay=enrich_payment_fees(c,enrich_classes([dict(c.execute(PAYMENT_SQL+" WHERE p.id=?",(i,)).fetchone())]))[0]
            details=" · ".join(v for v in [receipt,("Mois : "+x.month),
                _METHODS_FR.get(x.method,x.method or ""),
                ("Payé le "+str(pay.get("paid_at") or "")[:10]) if pay.get("paid_at") else "",
                x.note or ""] if v)
            log_activity(c,"added","payment",i,f"{pay['first_name']} {pay['last_name']}".strip(),
                         details,amount=amount,class_name=pay.get("class_name") or "")
            _audit(c,"payment_created","payment",i,details)
            return pay
        except Exception:
            c.rollback(); raise

def _cancel_payment(c,pid,reason=""):
    pay=c.execute(PAYMENT_SQL+" WHERE p.id=?",(pid,)).fetchone()
    if not pay: raise HTTPException(404,"Paiement introuvable")
    pay=enrich_payment_fees(c,enrich_classes([dict(pay)]))[0]
    if (pay.get("status") or "active")!="active":
        return {"cancelled":pid,"already_cancelled":True}
    user=(_current_user.get() or {}).get("username","")
    now=datetime.now().isoformat(timespec="seconds")
    c.execute("UPDATE payments SET status='cancelled',cancelled_at=?,cancelled_by=?,cancel_reason=? WHERE id=?",
              (now,user,(reason or "")[:500],pid))
    details=" · ".join(v for v in [pay.get("receipt_no") or "",
        ("Mois : "+pay["month"]) if pay.get("month") else "",
        _METHODS_FR.get(pay.get("method"),pay.get("method") or ""),
        ("Raison : "+reason) if reason else ""] if v)
    log_activity(c,"cancelled","payment",pid,f"{pay['first_name']} {pay['last_name']}".strip(),
                 details,amount=pay.get("amount"),class_name=pay.get("class_name") or "")
    _audit(c,"payment_cancelled","payment",pid,details)
    return {"cancelled":pid,"receipt_no":pay.get("receipt_no")}

@app.post("/api/payments/{pid}/cancel")
def cancel_payment(pid:int,x:CancelPaymentIn):
    with db() as c:
        return _cancel_payment(c,pid,x.reason)

@app.post("/api/payments/{pid}/whatsapp-sent")
def mark_whatsapp_sent(pid:int):
    """Record that the receipt WhatsApp message was opened/sent to the parent."""
    with db() as c:
        if not c.execute("UPDATE payments SET whatsapp_sent_at=? WHERE id=? AND COALESCE(status,'active')='active'",
                         (datetime.now().isoformat(timespec="seconds"),pid)).rowcount:
            raise HTTPException(404,"Payment not found")
        return enrich_payment_fees(c,enrich_classes([dict(c.execute(PAYMENT_SQL+" WHERE p.id=?",(pid,)).fetchone())]))[0]

@app.delete("/api/payments/{pid}")
def delete_payment(pid:int,reason:str=""):
    """Backward-compatible: DELETE now cancels (never hard-deletes money)."""
    with db() as c:
        return _cancel_payment(c,pid,reason)

# --- Montant en lettres (français) pour le reçu ---
_UNITS=["zéro","un","deux","trois","quatre","cinq","six","sept","huit","neuf","dix","onze","douze","treize","quatorze","quinze","seize","dix-sept","dix-huit","dix-neuf"]
_TENS={20:"vingt",30:"trente",40:"quarante",50:"cinquante",60:"soixante"}
def _fr_below_100(n):
    if n<20: return _UNITS[n]
    if n<70:
        t,u=divmod(n,10); base=_TENS[t*10]
        if u==0: return base
        return base+(" et un" if u==1 else "-"+_UNITS[u])
    if n<80:  # 70-79 : soixante-dix...
        u=n-60
        return "soixante et onze" if n==71 else "soixante-"+_UNITS[u]
    if n==80: return "quatre-vingts"
    if n<100: return "quatre-vingt-"+_UNITS[n-80]
    raise ValueError(n)
def _fr_below_1000(n):
    h,r=divmod(n,100); parts=[]
    if h:
        parts.append("cent" if h==1 else _UNITS[h]+" cent"+("s" if r==0 else ""))
    if r: parts.append(_fr_below_100(r))
    return " ".join(parts) or "zéro"
def _fr_number(n):
    if n==0: return "zéro"
    parts=[]
    for value,singular,plural in [(10**9,"milliard","milliards"),(10**6,"million","millions"),(10**3,"mille","mille")]:
        q,n=divmod(n,value)
        if q:
            if value==1000:
                parts.append("mille" if q==1 else _fr_below_1000(q)+" mille")
            else:
                parts.append(("un " if q==1 else _fr_below_1000(q)+" ")+(singular if q==1 else plural))
    if n: parts.append(_fr_below_1000(n))
    return " ".join(parts)
def amount_in_words_fr(amount):
    """350.50 -> 'Trois cent cinquante dirhams et cinquante centimes'."""
    cents=int(round(abs(float(amount))*100)); dh,ct=divmod(cents,100)
    txt=_fr_number(dh)+(" dirham" if dh==1 else " dirhams")
    if ct: txt+=" et "+_fr_number(ct)+(" centime" if ct==1 else " centimes")
    return txt[0].upper()+txt[1:]

_MONTHS_FR=["Janvier","Février","Mars","Avril","Mai","Juin","Juillet","Août","Septembre","Octobre","Novembre","Décembre"]
_METHODS_FR={"especes":"Espèces","virement":"Virement","carte":"Carte bancaire","cheque":"Chèque"}
def _fmt_month_fr(m):
    try: return f"{_MONTHS_FR[int(m[5:7])-1]} {m[:4]}"
    except Exception: return m or "-"
def _fmt_date_fr(d):
    try:
        y,m,day=d[:10].split("-"); return f"{day}/{m}/{y}"
    except Exception: return d or "-"
def _money_fr(v): return f"{float(v or 0):,.2f}".replace(","," ").replace(".",",")+" DH"

@app.get("/api/payments/{pid}/receipt",response_class=HTMLResponse)
def receipt(pid:int):
    with db() as c:
        r=c.execute(f"""SELECT p.*,s.first_name,s.last_name,s.parent_name,s.parent_phone,s.class_id,
            COALESCE(NULLIF({_class_names_sql()},''),cl.name) class_name,
            {_class_names_sql()} class_names_csv,{_class_ids_sql()} class_ids_csv,
            cl.level class_level,
            COALESCE(s.monthly_fee,{_class_fee_sql()},0) fee
            FROM payments p JOIN students s ON s.id=p.student_id
            LEFT JOIN classes cl ON cl.id=s.class_id WHERE p.id=?""",(pid,)).fetchone()
        if not r: raise HTTPException(404)
        paid_total=c.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE student_id=? AND month=? AND COALESCE(status,'active')='active'",
                             (r["student_id"],r["month"])).fetchone()[0]
        r=enrich_classes(dict(r))[0]
        fee_snapshot=r.get("fee_snapshot")
        fee=float(fee_snapshot) if fee_snapshot is not None else fee_for_month(c,r["student_id"],r["month"],r.get("fee"))
        branding=_settings_dict(c)
    remaining=max(0.0,round_money(fee-paid_total))
    cancelled_banner=('<p style="background:#B42318;color:#fff;font-weight:800;text-align:center;padding:8px;border-radius:8px">REÇU ANNULÉ'+((' — '+html.escape(str(r.get("cancel_reason")))) if r.get("cancel_reason") else '')+'</p>' if (r.get("status") or "active")!="active" else "")
    e=lambda v: html.escape(str(v if v not in (None,"") else "-"))
    balance=(f'<span class="due">Reste à payer : {_money_fr(remaining)}</span>' if remaining>0
             else '<span class="paid">Soldé pour ce mois ✓</span>')
    note_row=(f'<div class="row"><span>Note</span><b>{e(r["note"])}</b></div>' if r["note"] else "")
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reçu {e(r['receipt_no'])} — {e(r['first_name'])} {e(r['last_name'])}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;font-family:Inter,system-ui,Arial,sans-serif;background:#F8F7F4;color:#18181B;padding:14px;font-size:13px;line-height:1.35}}
.toolbar{{max-width:760px;margin:0 auto 10px;display:flex;gap:6px;flex-wrap:wrap;align-items:center}}
.toolbar input{{padding:7px 10px;border:1px solid #EAE6DF;border-radius:8px;background:#fff;flex:1;min-width:140px;font-size:12px}}
button{{border:0;border-radius:8px;padding:7px 12px;font-weight:700;cursor:pointer;font-size:12px}}
.print{{background:#0F3D2E;color:#fff}}.fmt{{background:#fff;border:1px solid #EAE6DF;color:#0F3D2E}}.fmt.on{{background:#C88A3B;color:#fff;border-color:#C88A3B}}
.sheet{{max-width:760px;margin:auto;background:#fff;border:1px solid #EAE6DF;border-radius:14px;overflow:hidden;box-shadow:0 8px 24px rgba(0,0,0,.06)}}
.head{{background:#0F3D2E;color:#fff;padding:10px 16px;display:flex;justify-content:space-between;gap:12px;align-items:center}}
.head h1{{margin:0;font-size:19px;line-height:1.15}}.head .brand{{display:flex;align-items:center;gap:11px;min-width:0}}.head .brand img{{width:44px;height:44px;object-fit:contain;background:#fff;border-radius:10px;padding:3px;flex:0 0 auto}}.head h1 span{{color:#C88A3B}}.head p{{margin:2px 0 0;color:#D8E4DC;font-size:11px}}
.badge{{background:#C88A3B;color:#fff;border-radius:999px;padding:4px 11px;font-weight:800;white-space:nowrap;font-size:11px}}
.body{{padding:10px 16px 12px}}.meta{{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;color:#71717A;margin-bottom:6px;font-size:11.5px}}
.meta b{{color:#18181B}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:0 26px}}
.row{{display:flex;justify-content:space-between;gap:10px;padding:4.5px 0;border-bottom:1px solid #EAE6DF;align-items:baseline}}
.row span{{color:#71717A;font-weight:600;white-space:nowrap}}.row b{{text-align:right;font-weight:600}}
.bottom{{display:grid;grid-template-columns:1.15fr 1fr;gap:14px;margin-top:10px;align-items:stretch}}
.amount{{background:#F8F7F4;border:1px solid #EAE6DF;border-left:5px solid #C88A3B;border-radius:10px;padding:8px 12px;display:flex;flex-direction:column;justify-content:center}}
.amount .num{{font-size:26px;line-height:1.1;font-weight:800;color:#0F3D2E}}.amount .words{{margin-top:3px;color:#444;font-style:italic;font-size:11px}}
.paid{{color:#0F3D2E;font-weight:800}}.due{{color:#B42318;font-weight:800}}
.sign{{display:grid;grid-template-columns:1fr 1fr;gap:10px}}
.sign div{{text-align:center;color:#71717A;font-size:10.5px}}.sign .line{{height:42px;border:1.5px dashed #C9C2B4;border-radius:8px;margin-bottom:4px;display:grid;place-items:center;color:#B7AE9C;font-size:10px;padding:2px}}
.foot{{margin:7px 0 0;text-align:center;color:#71717A;font-size:10px}}
@page{{size:A5 landscape;margin:6mm}}
@media print{{html,body{{width:198mm;max-height:136mm;overflow:hidden;background:#fff;padding:0}}
.toolbar{{display:none!important}}
.sheet{{box-shadow:none;border:0;border-radius:0;max-width:none;width:198mm;max-height:136mm;page-break-inside:avoid;break-inside:avoid;page-break-after:avoid}}
body.a4 .sheet{{width:194mm;max-height:135mm}}
.head,.badge,.amount{{-webkit-print-color-adjust:exact;print-color-adjust:exact}}}}
</style></head><body>
<div class="toolbar">
<input id="schoolName" value="{e(branding['school_name'])}" placeholder="Nom de l'école (ex. École Al Amal)">
<input id="schoolInfo" value="{e(branding['school_info'])}" placeholder="Adresse / téléphone de l'école">
<button class="fmt on" id="fmtA5" onclick="setFormat('A5')">A5 (½ page)</button>
<button class="fmt" id="fmtA4" onclick="setFormat('A4')">A4 (½ page)</button>
<button class="print" onclick="window.print()">🖨 Imprimer le reçu</button>
</div>
<div class="sheet">
<div class="head"><div class="brand">{('<img src="'+e(branding['logo_url'])+'" alt="Logo">') if branding['has_logo'] else ''}<div><h1 id="schoolTitle">{e(branding['school_name'] or branding['app_name'])}</h1><p id="schoolSub">{e(branding['school_info'] or 'École privée · Soutien')}</p></div></div>
<span class="badge">Reçu de paiement</span></div>
<div class="body">
{cancelled_banner}
<div class="meta"><span>N° de reçu : <b>{e(r['receipt_no'])}</b></span>
<span>Date de paiement : <b>{_fmt_date_fr(r['paid_at'])}</b></span>
<span>Mois payé : <b>{_fmt_month_fr(r['month'])}</b></span></div>
<div class="grid">
<div>
<div class="row"><span>Élève</span><b>{e(r['first_name'])} {e(r['last_name'])}</b></div>
<div class="row"><span>Classe / Groupe</span><b>{e(r['class_name'])}{(' · '+e(r['class_level'])) if r['class_level'] and len(r.get('class_ids') or [])<=1 else ''}</b></div>
<div class="row"><span>Parent / Tuteur</span><b>{e(r['parent_name'])}</b></div>
<div class="row"><span>Téléphone du parent</span><b>{e(r['parent_phone'])}</b></div>
</div>
<div>
<div class="row"><span>Mois concerné</span><b>{_fmt_month_fr(r['month'])}</b></div>
<div class="row"><span>Méthode de paiement</span><b>{e(_METHODS_FR.get(r['method'],r['method']))}</b></div>
<div class="row"><span>Frais du mois</span><b>{_money_fr(fee)}</b></div>
<div class="row"><span>Total payé pour ce mois</span><b>{_money_fr(paid_total)}</b></div>
<div class="row"><span>Solde</span><b>{balance}</b></div>
{note_row}
</div>
</div>
<div class="bottom">
<div class="amount"><div class="num">{_money_fr(r['amount'])}</div>
<div class="words">Arrêté à la somme de : <b>{amount_in_words_fr(r['amount'])}</b></div></div>
<div class="sign"><div><div class="line">Signature du parent</div>Parent / Tuteur</div>
<div><div class="line">Cachet et signature de l'école</div>La direction</div></div>
</div>
<p class="foot">Merci pour votre confiance. Ce reçu fait foi du paiement indiqué ci-dessus.</p>
</div></div>
<script>
const nameIn=document.getElementById('schoolName'),infoIn=document.getElementById('schoolInfo');
function applySchool(){{
  if(!nameIn.value)nameIn.value=localStorage.getItem('ecole_school_name')||'';
  if(!infoIn.value)infoIn.value=localStorage.getItem('ecole_school_info')||'';
  document.getElementById('schoolTitle').textContent=nameIn.value||"Nom de l'école";
  document.getElementById('schoolSub').textContent=infoIn.value||'École privée · Soutien';
}}
nameIn.oninput=()=>{{localStorage.setItem('ecole_school_name',nameIn.value);applySchool()}};
infoIn.oninput=()=>{{localStorage.setItem('ecole_school_info',infoIn.value);applySchool()}};
applySchool();
function setFormat(f){{
  document.getElementById('fmtA5').classList.toggle('on',f==='A5');
  document.getElementById('fmtA4').classList.toggle('on',f==='A4');
  document.body.classList.toggle('a4',f==='A4');
  let st=document.getElementById('pageFmt');
  if(!st){{st=document.createElement('style');st.id='pageFmt';document.head.appendChild(st)}}
  st.textContent='@page{{size:'+(f==='A5'?'A5 landscape':'A4 portrait')+';margin:'+(f==='A5'?'6mm':'8mm')+'}}';
}}
if(new URLSearchParams(location.search).get('auto')==='1')
  window.addEventListener('load',()=>setTimeout(()=>window.print(),350));
</script></body></html>"""
@app.get("/api/attendance")
def get_attendance(day:str=Query(default_factory=lambda:date.today().isoformat()),class_id:str|None=None):
    class_id=opt_int(class_id)
    sql=f"""SELECT s.id student_id,s.first_name,s.last_name,s.class_id,
        COALESCE(NULLIF({_class_names_sql()},''),cl.name) class_name,
        {_class_names_sql()} class_names_csv,{_class_ids_sql()} class_ids_csv,
        a.status,a.note FROM students s LEFT JOIN classes cl ON cl.id=s.class_id
        LEFT JOIN attendance a ON a.student_id=s.id AND a.day=? WHERE s.active=1"""; args=[day]
    if class_id: sql+=" AND (s.class_id=? OR EXISTS(SELECT 1 FROM student_classes sc WHERE sc.student_id=s.id AND sc.class_id=?))"; args+=[class_id,class_id]
    with db() as c: return enrich_classes(rows(c.execute(sql+" ORDER BY class_name,s.last_name",args)))
@app.post("/api/attendance")
def save_attendance(x:AttendanceIn):
    with db() as c:
        for it in x.items:
            if it.get("status") not in ("present","absent","retard","justified"): raise HTTPException(422,"Invalid status")
            c.execute("INSERT INTO attendance(student_id,day,status,note) VALUES(?,?,?,?) ON CONFLICT(student_id,day) DO UPDATE SET status=excluded.status,note=excluded.note",(it["student_id"],x.day,it["status"],it.get("note","")))
    return {"saved":len(x.items),"day":x.day}
@app.get("/api/attendance/history/{sid}")
def attendance_history(sid:int):
    with db() as c:
        hist=rows(c.execute("SELECT * FROM attendance WHERE student_id=? ORDER BY day DESC",(sid,)))
    present=sum(1 for h in hist if h["status"] in ("present","retard"))
    return {"history":hist,"total":len(hist),"present":present,"absent":len(hist)-present,"rate":round(100*present/len(hist),1) if hist else 0}

def day_ok(d):
    try: return date.fromisoformat(d).isoformat()
    except (TypeError,ValueError): raise HTTPException(422,"day must be YYYY-MM-DD")
def archive_time_ok(t):
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d",t or ""):
        raise HTTPException(422,"archive_time must be HH:MM")
    return t
def attendance_archive_summary(c,day):
    r=c.execute("""SELECT COUNT(*) total,
        SUM(status='present') present,SUM(status='retard') retard,SUM(status='absent') absent,
        MAX(archived_at) archived_at FROM attendance_archive WHERE day=?""",(day,)).fetchone()
    total=r["total"] or 0; present=r["present"] or 0; retard=r["retard"] or 0; absent=r["absent"] or 0
    return {"day":day,"archived":total>0,"archived_at":r["archived_at"],"total":total,
            "present":present,"retard":retard,"absent":absent,
            "rate":round(100*(present+retard)/total,1) if total else 0}
def snapshot_attendance(c,day,force=False):
    """Snapshot one day's attendance (all active students, unmarked = present,
    matching the Présence screen default). Idempotent per day: re-archiving
    refreshes the same day's rows instead of duplicating them."""
    existing=attendance_archive_summary(c,day)
    if existing["archived"] and not force:
        return {**existing,"already_archived":True,"created":False}
    now=datetime.now().replace(microsecond=0).isoformat(timespec="seconds")
    c.execute("DELETE FROM attendance_archive WHERE day=?",(day,))
    src=enrich_classes(rows(c.execute(f"""SELECT s.id student_id,s.first_name||' '||s.last_name student_name,
        s.class_id,COALESCE(NULLIF({_class_names_sql()},''),cl.name,'') class_name,
        {_class_names_sql()} class_names_csv,{_class_ids_sql()} class_ids_csv,
        COALESCE(a.status,'present') status,COALESCE(a.note,'') note
        FROM students s LEFT JOIN classes cl ON cl.id=s.class_id
        LEFT JOIN attendance a ON a.student_id=s.id AND a.day=?
        WHERE s.active=1 ORDER BY class_name,s.last_name,s.first_name""",(day,))))
    c.executemany("""INSERT INTO attendance_archive(day,student_id,student_name,class_id,class_name,status,note,archived_at,class_ids)
        VALUES(?,?,?,?,?,?,?,?,?)""",
        [(day,r["student_id"],r["student_name"],r["class_id"],r["class_name"] or "",r["status"],r["note"],now,
          ",".join(str(x) for x in r["class_ids"])) for r in src])
    return {**attendance_archive_summary(c,day),"already_archived":existing["archived"],"created":not existing["archived"]}
@app.post("/api/attendance/archive")
def archive_attendance(x:AttendanceArchiveIn):
    """Manual 'Archiver maintenant' (refreshes that day's snapshot)."""
    day=day_ok(x.day) if x.day else date.today().isoformat()
    with db() as c: return snapshot_attendance(c,day,force=True)
@app.post("/api/attendance/archive/auto")
def auto_archive_attendance(x:AttendanceAutoArchiveIn):
    """Archive today once the configured 'Heure d'archivage présence' has passed."""
    archive_time_ok(x.archive_time)
    now=datetime.now().replace(microsecond=0); today=now.date().isoformat()
    due=now.strftime("%H:%M")>=x.archive_time
    with db() as c:
        if not due:
            return {"due":False,"archive_time":x.archive_time,**attendance_archive_summary(c,today)}
        return {"due":True,"archive_time":x.archive_time,**snapshot_attendance(c,today,force=False)}
@app.get("/api/attendance/archive")
def attendance_archive(day:str="",year:str="",month:str="",class_id:str|None=None):
    class_id=opt_int(class_id)
    if day: day=day_ok(day)
    if year and not re.fullmatch(r"\d{4}",year): raise HTTPException(422,"year must be YYYY")
    if month and not re.fullmatch(r"(0[1-9]|1[0-2])",month): raise HTTPException(422,"month must be 01-12")
    where=" WHERE 1=1"; args=[]
    if day: where+=" AND day=?"; args.append(day)
    if year: where+=" AND substr(day,1,4)=?"; args.append(year)
    if month: where+=" AND substr(day,6,2)=?"; args.append(month)
    if class_id:
        where+=(" AND (class_id=? OR instr(','||COALESCE(class_ids,'')||',',','||?||',')>0"
                " OR EXISTS(SELECT 1 FROM student_classes sc WHERE sc.student_id=attendance_archive.student_id AND sc.class_id=?))")
        args+=[class_id,class_id,class_id]
    with db() as c:
        archived=rows(c.execute("SELECT * FROM attendance_archive"+where+" ORDER BY day DESC,class_name,student_name",args))
        for r in archived:  # class_ids stored as CSV in the snapshot
            r["class_ids"]=[int(x) for x in str(r.get("class_ids") or "").split(",") if x] or ([r["class_id"]] if r.get("class_id") else [])
            r["class_names"]=[x for x in str(r.get("class_name") or "").split(" + ") if x]
        days=rows(c.execute("""SELECT day,COUNT(*) total,SUM(status='present') present,
            SUM(status='retard') retard,SUM(status='absent') absent,MAX(archived_at) archived_at
            FROM attendance_archive"""+where+" GROUP BY day ORDER BY day DESC",args))
        years=[r[0] for r in c.execute("SELECT DISTINCT substr(day,1,4) FROM attendance_archive ORDER BY 1 DESC")]
        span=c.execute("SELECT MIN(day),MAX(day) FROM attendance_archive").fetchone()
    for d in days:
        for k in ("present","retard","absent"): d[k]=d[k] or 0
        d["rate"]=round(100*(d["present"]+d["retard"])/d["total"],1) if d["total"] else 0
    counts={k:sum(1 for r in archived if r["status"]==k) for k in ("present","retard","absent")}
    counts["total"]=len(archived)
    counts["rate"]=round(100*(counts["present"]+counts["retard"])/len(archived),1) if archived else 0
    return {"rows":archived,"days":days,"counts":counts,"years":years,
            "first_day":span[0],"last_day":span[1],
            "day":day or None,"year":year or None,"month":month or None,"class_id":class_id}

@app.get("/api/dashboard")
def dashboard(month:str=Query(default_factory=lambda:date.today().isoformat()[:7])):
    month_ok(month); today=date.today().isoformat()
    with db() as c:
        students=c.execute(f"SELECT COUNT(*) FROM students s WHERE s.active=1 AND {ENROLL_MONTH_SQL}<=?",(month,)).fetchone()[0]
        classes=c.execute("SELECT COUNT(*) FROM classes WHERE active=1").fetchone()[0]
        pay=c.execute(f"SELECT COALESCE(SUM(p.amount),0),COUNT(*) FROM payments p JOIN students s ON s.id=p.student_id WHERE p.month=? AND COALESCE(p.status,'active')='active' AND p.month>={ENROLL_MONTH_SQL}",(month,)).fetchone()
        att=c.execute("SELECT status,COUNT(*) FROM attendance WHERE day=? GROUP BY status",(today,)).fetchall()
        un=unpaid(c,month)
        recent=enrich_payment_fees(c,enrich_classes(rows(c.execute(PAYMENT_SQL+f" WHERE COALESCE(p.status,'active')='active' AND p.month>={ENROLL_MONTH_SQL} ORDER BY p.id DESC LIMIT 6"))))
    a={r[0]:r[1] for r in att}; marked=sum(a.values())
    return {"students":students,"classes":classes,"month":month,"paid_amount":pay[0],"payments_count":pay[1],"unpaid_count":len(un),"unpaid_amount":round(sum(x["remaining"] for x in un),2),"attendance_today":{"present":a.get("present",0),"absent":a.get("absent",0),"retard":a.get("retard",0),"rate":round(100*(a.get("present",0)+a.get("retard",0))/marked,1) if marked else 0},"recent_payments":recent,"unpaid":un[:8]}


# --- Stage 2: academic years, finance, expenses, cash, reports ---
@app.get("/api/academic-years")
def list_academic_years():
    with db() as c:
        cur = current_year_id(c)
        out = rows(c.execute("SELECT * FROM academic_years ORDER BY start_month DESC"))
        for y in out:
            y["is_current"] = y["id"] == cur
            y["students"] = c.execute("SELECT COUNT(*) FROM enrollments WHERE academic_year_id=?", (y["id"],)).fetchone()[0]
            y["payments_total"] = float(c.execute("""SELECT COALESCE(SUM(amount),0) FROM payments
                WHERE academic_year_id=? AND COALESCE(status,'active')='active'""", (y["id"],)).fetchone()[0])
        return out

@app.post("/api/academic-years", status_code=201)
def create_academic_year(x: AcademicYearIn):
    if not valid_month(x.start_month) or not valid_month(x.end_month) or x.end_month < x.start_month:
        raise HTTPException(422, "Mois de début/fin invalides")
    with db() as c:
        if c.execute("SELECT 1 FROM academic_years WHERE name=?", (x.name.strip(),)).fetchone():
            raise HTTPException(409, "Année scolaire déjà existante")
        yid = c.execute("INSERT INTO academic_years(name,start_month,end_month,status,created_at) VALUES(?,?,?,'active',?)",
                        (x.name.strip(), x.start_month, x.end_month,
                         datetime.now().isoformat(timespec="seconds"))).lastrowid
        _audit(c, "academic_year_created", "academic_year", yid, x.name)
        return dict(c.execute("SELECT * FROM academic_years WHERE id=?", (yid,)).fetchone())

@app.post("/api/academic-years/{yid}/set-current")
def set_current_year(yid: int):
    with db() as c:
        y = c.execute("SELECT * FROM academic_years WHERE id=?", (yid,)).fetchone()
        if not y: raise HTTPException(404, "Année introuvable")
        if y["status"] == "closed": raise HTTPException(409, "Année clôturée")
        _set_setting(c, "current_academic_year_id", str(yid))
        _audit(c, "academic_year_current", "academic_year", yid, y["name"])
        return {"current_academic_year_id": yid, "name": y["name"]}

@app.post("/api/academic-years/{yid}/close")
def close_academic_year(yid: int):
    """Close a year: preserve history, close all its months to payments."""
    with db() as c:
        y = c.execute("SELECT * FROM academic_years WHERE id=?", (yid,)).fetchone()
        if not y: raise HTTPException(404, "Année introuvable")
        now = datetime.now().isoformat(timespec="seconds")
        user = (_current_user.get() or {}).get("username", "")
        c.execute("UPDATE academic_years SET status='closed',closed_at=?,closed_by=? WHERE id=?",
                  (now, user, yid))
        y0, m0 = map(int, y["start_month"].split("-"))
        y1, m1 = map(int, y["end_month"].split("-"))
        cur_y, cur_m = y0, m0
        while (cur_y, cur_m) <= (y1, m1):
            c.execute("INSERT OR IGNORE INTO closed_periods(month,closed_at,closed_by,reason) VALUES(?,?,?,?)",
                      (f"{cur_y:04d}-{cur_m:02d}", now, user, f"Clôture {y['name']}"))
            cur_m += 1
            if cur_m > 12: cur_m = 1; cur_y += 1
        _audit(c, "academic_year_closed", "academic_year", yid, y["name"])
        return {"closed": yid, "name": y["name"]}

@app.post("/api/students/{sid}/reenroll")
def reenroll_student(sid: int, x: ReenrollIn):
    with db() as c:
        stu = c.execute("SELECT * FROM students WHERE id=?", (sid,)).fetchone()
        if not stu: raise HTTPException(404, "Élève introuvable")
        y = c.execute("SELECT * FROM academic_years WHERE id=?", (x.academic_year_id,)).fetchone()
        if not y: raise HTTPException(404, "Année introuvable")
        if y["status"] == "closed": raise HTTPException(409, "Année clôturée")
        ids = x.class_ids or [r[0] for r in c.execute(
            "SELECT class_id FROM student_classes WHERE student_id=?", (sid,))]
        check_capacity(c, ids, exclude_student_id=sid)
        now = datetime.now().isoformat(timespec="seconds")
        c.execute("""INSERT INTO enrollments(student_id,academic_year_id,class_ids,fee,enrolled_on,created_at)
            VALUES(?,?,?,?,?,?) ON CONFLICT(student_id,academic_year_id)
            DO UPDATE SET class_ids=excluded.class_ids,fee=excluded.fee,status='active'""",
            (sid, x.academic_year_id, ",".join(str(v) for v in ids), x.monthly_fee,
             date.today().isoformat(), now))
        c.execute("UPDATE students SET academic_year_id=?,active=1,class_id=?,monthly_fee=? WHERE id=?",
                  (x.academic_year_id, ids[0] if ids else stu["class_id"],
                   x.monthly_fee if x.monthly_fee is not None else stu["monthly_fee"], sid))
        sync_student_classes(c, sid, ids)
        record_fee(c, sid, y["start_month"], "reenrollment")
        _audit(c, "student_reenrolled", "student", sid, y["name"])
        return enrich_classes(dict(c.execute(STUDENT_SQL + " WHERE s.id=?", (sid,)).fetchone()))[0]

@app.get("/api/students/{sid}/history")
def student_history(sid: int):
    with db() as c:
        if not c.execute("SELECT 1 FROM students WHERE id=?", (sid,)).fetchone():
            raise HTTPException(404, "Élève introuvable")
        return {
            "enrollments": rows(c.execute("""SELECT e.*,y.name AS year_name FROM enrollments e
                JOIN academic_years y ON y.id=e.academic_year_id
                WHERE e.student_id=? ORDER BY y.start_month""", (sid,))),
            "payments": enrich_payment_fees(c, enrich_classes(rows(c.execute(
                PAYMENT_SQL + " WHERE p.student_id=? ORDER BY p.month DESC,p.id DESC", (sid,))))),
            "fee_items": rows(c.execute("SELECT * FROM fee_items WHERE student_id=? ORDER BY id DESC", (sid,))),
            "adjustments": rows(c.execute("SELECT * FROM adjustments WHERE student_id=? ORDER BY month DESC", (sid,))),
        }

@app.post("/api/periods/{month}/close")
def close_period(month: str, reason: str = ""):
    month_ok(month)
    with db() as c:
        now = datetime.now().isoformat(timespec="seconds")
        user = (_current_user.get() or {}).get("username", "")
        c.execute("INSERT OR REPLACE INTO closed_periods(month,closed_at,closed_by,reason) VALUES(?,?,?,?)",
                  (month, now, user, reason))
        _audit(c, "period_closed", "period", None, month)
        return {"closed": month}

@app.get("/api/periods/closed")
def closed_periods():
    with db() as c:
        return rows(c.execute("SELECT * FROM closed_periods ORDER BY month DESC"))

@app.get("/api/fee-items")
def list_fee_items(student_id: int = 0):
    with db() as c:
        if student_id:
            return rows(c.execute("SELECT * FROM fee_items WHERE student_id=? ORDER BY id DESC", (student_id,)))
        return rows(c.execute("SELECT * FROM fee_items ORDER BY id DESC LIMIT 500"))

@app.post("/api/fee-items", status_code=201)
def create_fee_item(x: FeeItemIn):
    if x.type not in ("monthly","annual","registration","exam","transport","other"):
        raise HTTPException(422, "Type de frais invalide")
    if x.periodicity not in ("monthly","annual","one_time"):
        raise HTTPException(422, "Périodicité invalide")
    if x.periodicity in ("annual","one_time") and not valid_month(x.month):
        raise HTTPException(422, "Mois d'échéance requis (YYYY-MM)")
    with db() as c:
        if not c.execute("SELECT 1 FROM students WHERE id=?", (x.student_id,)).fetchone():
            raise HTTPException(404, "Élève introuvable")
        iid = c.execute("""INSERT INTO fee_items(student_id,academic_year_id,type,name,amount,periodicity,month,created_by,created_at)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (x.student_id, current_year_id(c), x.type, x.name, round_money(x.amount),
             x.periodicity, x.month, (_current_user.get() or {}).get("username",""),
             datetime.now().isoformat(timespec="seconds"))).lastrowid
        _audit(c, "fee_item_created", "student", x.student_id, f"{x.type} {x.amount} DH {x.periodicity} {x.month}")
        return dict(c.execute("SELECT * FROM fee_items WHERE id=?", (iid,)).fetchone())

@app.delete("/api/fee-items/{iid}")
def deactivate_fee_item(iid: int):
    with db() as c:
        if not c.execute("UPDATE fee_items SET active=0 WHERE id=?", (iid,)).rowcount:
            raise HTTPException(404)
        _audit(c, "fee_item_deactivated", "fee_item", iid)
        return {"deactivated": iid}

@app.post("/api/adjustments", status_code=201)
def create_adjustment(x: AdjustmentIn):
    month_ok(x.month)
    if x.type not in ("discount","scholarship","exemption","adjustment","surcharge"):
        raise HTTPException(422, "Type d'ajustement invalide")
    with db() as c:
        if not c.execute("SELECT 1 FROM students WHERE id=?", (x.student_id,)).fetchone():
            raise HTTPException(404, "Élève introuvable")
        aid = c.execute("""INSERT INTO adjustments(student_id,month,type,amount,reason,created_by,created_at)
            VALUES(?,?,?,?,?,?,?)""",
            (x.student_id, x.month, x.type, round_money(x.amount), x.reason,
             (_current_user.get() or {}).get("username",""),
             datetime.now().isoformat(timespec="seconds"))).lastrowid
        _audit(c, "adjustment_created", "student", x.student_id,
               f"{x.type} {x.amount} DH {x.month} {x.reason}")
        return dict(c.execute("SELECT * FROM adjustments WHERE id=?", (aid,)).fetchone())

@app.post("/api/payments/{pid}/refund", status_code=201)
def refund_payment(pid: int, x: RefundIn):
    if x.method not in PAYMENT_METHODS:
        raise HTTPException(422, "Méthode invalide")
    with db() as c:
        pay = c.execute("SELECT * FROM payments WHERE id=?", (pid,)).fetchone()
        if not pay: raise HTTPException(404, "Paiement introuvable")
        if (pay["status"] or "active") != "active":
            raise HTTPException(409, "Paiement annulé : remboursement impossible")
        already = refunds_total(c, payment_id=pid)
        if round_money(already + x.amount) > float(pay["amount"]):
            raise HTTPException(422, "Remboursement supérieur au montant payé")
        rid = c.execute("""INSERT INTO refunds(payment_id,amount,method,refunded_at,reason,created_by,created_at)
            VALUES(?,?,?,?,?,?,?)""",
            (pid, round_money(x.amount), x.method, x.refunded_at or date.today().isoformat(),
             x.reason, (_current_user.get() or {}).get("username",""),
             datetime.now().isoformat(timespec="seconds"))).lastrowid
        _audit(c, "payment_refunded", "payment", pid, f"{x.amount} DH {x.reason}")
        return dict(c.execute("SELECT * FROM refunds WHERE id=?", (rid,)).fetchone())

@app.get("/api/expenses")
def list_expenses(month: str = "", category: str = ""):
    sql = "SELECT * FROM expenses WHERE 1=1"; args = []
    if month: sql += " AND substr(expense_date,1,7)=?"; args.append(month)
    if category: sql += " AND category=?"; args.append(category)
    with db() as c:
        items = rows(c.execute(sql + " ORDER BY expense_date DESC,id DESC", args))
        total = round_money(sum(e["amount"] for e in items if e["status"] == "active"))
        return {"expenses": items, "total": total, "count": len(items)}

@app.post("/api/expenses", status_code=201)
def create_expense(x: ExpenseIn):
    if x.method not in PAYMENT_METHODS:
        raise HTTPException(422, "Méthode invalide")
    exp_date = x.expense_date or date.today().isoformat()
    if not valid_date(exp_date):
        raise HTTPException(422, "expense_date must be YYYY-MM-DD")
    with db() as c:
        eid = c.execute("""INSERT INTO expenses(category,description,amount,expense_date,method,responsible,note,created_by,created_at)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (x.category.strip()[:80], x.description, round_money(x.amount), exp_date,
             x.method, x.responsible, x.note, (_current_user.get() or {}).get("username",""),
             datetime.now().isoformat(timespec="seconds"))).lastrowid
        _audit(c, "expense_created", "expense", eid, f"{x.category} {x.amount} DH")
        return dict(c.execute("SELECT * FROM expenses WHERE id=?", (eid,)).fetchone())

@app.post("/api/expenses/{eid}/cancel")
def cancel_expense(eid: int, reason: str = ""):
    with db() as c:
        if not c.execute("""UPDATE expenses SET status='cancelled',cancelled_at=?,cancelled_by=?,cancel_reason=?
            WHERE id=? AND status='active'""",
            (datetime.now().isoformat(timespec="seconds"),
             (_current_user.get() or {}).get("username",""), reason, eid)).rowcount:
            raise HTTPException(404, "Dépense introuvable ou déjà annulée")
        _audit(c, "expense_cancelled", "expense", eid, reason)
        return {"cancelled": eid}

def _cash_expected(c, day, opening):
    cash_in = float(c.execute("""SELECT COALESCE(SUM(amount),0) FROM payments
        WHERE paid_at=? AND method='especes' AND COALESCE(status,'active')='active'""", (day,)).fetchone()[0])
    refunds = float(c.execute("""SELECT COALESCE(SUM(amount),0) FROM refunds
        WHERE refunded_at=? AND method='especes'""", (day,)).fetchone()[0])
    expenses = float(c.execute("""SELECT COALESCE(SUM(amount),0) FROM expenses
        WHERE expense_date=? AND method='especes' AND status='active'""", (day,)).fetchone()[0])
    moves_in = float(c.execute("SELECT COALESCE(SUM(amount),0) FROM cash_movements WHERE movement_date=? AND direction='in'", (day,)).fetchone()[0])
    moves_out = float(c.execute("SELECT COALESCE(SUM(amount),0) FROM cash_movements WHERE movement_date=? AND direction='out'", (day,)).fetchone()[0])
    expected = round_money(opening + cash_in - refunds - expenses + moves_in - moves_out)
    return expected, {"cash_payments": cash_in, "cash_refunds": refunds,
                      "cash_expenses": expenses, "movements_in": moves_in,
                      "movements_out": moves_out}

@app.get("/api/cash")
def cash_status(day: str = ""):
    day = day or date.today().isoformat()
    with db() as c:
        sess = c.execute("SELECT * FROM cash_sessions WHERE session_date=?", (day,)).fetchone()
        opening = float(sess["opening_amount"]) if sess else 0
        expected, detail = _cash_expected(c, day, opening)
        return {"date": day, "session": dict(sess) if sess else None,
                "expected_amount": expected, **detail}

@app.post("/api/cash/open", status_code=201)
def cash_open(x: CashOpenIn):
    day = x.session_date or date.today().isoformat()
    if not valid_date(day): raise HTTPException(422, "Date invalide")
    with db() as c:
        if c.execute("SELECT 1 FROM cash_sessions WHERE session_date=?", (day,)).fetchone():
            raise HTTPException(409, "Caisse déjà ouverte pour ce jour")
        cid = c.execute("""INSERT INTO cash_sessions(session_date,opening_amount,status,opened_by,opened_at,note)
            VALUES(?,?,'open',?,?,?)""",
            (day, round_money(x.opening_amount), (_current_user.get() or {}).get("username",""),
             datetime.now().isoformat(timespec="seconds"), x.note)).lastrowid
        _audit(c, "cash_opened", "cash", cid, f"{day} ouverture {x.opening_amount} DH")
        return dict(c.execute("SELECT * FROM cash_sessions WHERE id=?", (cid,)).fetchone())

@app.post("/api/cash/{day}/close")
def cash_close(day: str, x: CashCloseIn):
    with db() as c:
        sess = c.execute("SELECT * FROM cash_sessions WHERE session_date=?", (day,)).fetchone()
        if not sess: raise HTTPException(404, "Caisse non ouverte ce jour")
        if sess["status"] == "closed": raise HTTPException(409, "Caisse déjà clôturée")
        expected, detail = _cash_expected(c, day, float(sess["opening_amount"]))
        diff = round_money(x.counted_amount - expected)
        c.execute("""UPDATE cash_sessions SET counted_amount=?,expected_amount=?,difference=?,
            status='closed',closed_by=?,closed_at=?,note=? WHERE id=?""",
            (round_money(x.counted_amount), expected, diff,
             (_current_user.get() or {}).get("username",""),
             datetime.now().isoformat(timespec="seconds"), x.note, sess["id"]))
        _audit(c, "cash_closed", "cash", sess["id"],
               f"{day} compté {x.counted_amount} attendu {expected} écart {diff}")
        return {**dict(c.execute("SELECT * FROM cash_sessions WHERE id=?", (sess["id"],)).fetchone()), **detail}

@app.post("/api/cash/movements", status_code=201)
def cash_movement(x: CashMovementIn):
    if x.direction not in ("in", "out"):
        raise HTTPException(422, "Direction invalide (in/out)")
    day = x.movement_date or date.today().isoformat()
    with db() as c:
        mid = c.execute("""INSERT INTO cash_movements(movement_date,direction,amount,label,created_by,created_at)
            VALUES(?,?,?,?,?,?)""",
            (day, x.direction, round_money(x.amount), x.label,
             (_current_user.get() or {}).get("username",""),
             datetime.now().isoformat(timespec="seconds"))).lastrowid
        _audit(c, "cash_movement", "cash", mid, f"{x.direction} {x.amount} DH {x.label}")
        return dict(c.execute("SELECT * FROM cash_movements WHERE id=?", (mid,)).fetchone())

@app.get("/api/reports/finance")
def finance_report(month: str = ""):
    month = month or date.today().isoformat()[:7]
    month_ok(month)
    with db() as c:
        revenue = float(c.execute("""SELECT COALESCE(SUM(amount),0) FROM payments
            WHERE month=? AND COALESCE(status,'active')='active'""", (month,)).fetchone()[0])
        refunds = refunds_total(c, month=month)
        by_method = rows(c.execute("""SELECT method,COUNT(*) AS count,SUM(amount) AS total
            FROM payments WHERE month=? AND COALESCE(status,'active')='active'
            GROUP BY method ORDER BY total DESC""", (month,)))
        by_class = rows(c.execute("""SELECT COALESCE(cl.name,'Sans classe') AS class_name,
            COUNT(*) AS count,SUM(p.amount) AS total FROM payments p
            JOIN students s ON s.id=p.student_id LEFT JOIN classes cl ON cl.id=s.class_id
            WHERE p.month=? AND COALESCE(p.status,'active')='active'
            GROUP BY class_name ORDER BY total DESC""", (month,)))
        exp_total = float(c.execute("""SELECT COALESCE(SUM(amount),0) FROM expenses
            WHERE substr(expense_date,1,7)=? AND status='active'""", (month,)).fetchone()[0])
        exp_by_cat = rows(c.execute("""SELECT category,COUNT(*) AS count,SUM(amount) AS total
            FROM expenses WHERE substr(expense_date,1,7)=? AND status='active'
            GROUP BY category ORDER BY total DESC""", (month,)))
        unpaid_list = unpaid(c, month)
        due_total = 0.0
        for s in enrich_classes(rows(c.execute(STUDENT_SQL + " WHERE s.active=1"))):
            enroll = str(s.get("enrolled_on") or s.get("enrolled_at") or "9999-12")[:7]
            if month >= enroll:
                due_total += due_for_month(c, s["id"], month, s.get("fee"))
        net_revenue = round_money(revenue - refunds)
        return {"month": month, "revenue": round_money(revenue), "refunds": round_money(refunds),
                "net_revenue": net_revenue, "expenses": round_money(exp_total),
                "net": round_money(net_revenue - exp_total),
                "by_method": by_method, "by_class": by_class,
                "expenses_by_category": exp_by_cat,
                "due_total": round_money(due_total),
                "collection_rate": round(100 * net_revenue / due_total, 1) if due_total else None,
                "unpaid_count": len(unpaid_list),
                "unpaid_total": round_money(sum(u["remaining"] for u in unpaid_list))}

@app.get("/api/reports/finance.csv")
def finance_report_csv(month: str = ""):
    r = finance_report(month)
    buf = io.StringIO(); w = csv.writer(buf, delimiter=";", quoting=csv.QUOTE_ALL)
    w.writerow(["Rapport financier", r["month"]])
    w.writerow(["Recettes", f"{r['revenue']:.2f}"])
    w.writerow(["Remboursements", f"{r['refunds']:.2f}"])
    w.writerow(["Recettes nettes", f"{r['net_revenue']:.2f}"])
    w.writerow(["Dépenses", f"{r['expenses']:.2f}"])
    w.writerow(["Résultat net", f"{r['net']:.2f}"])
    w.writerow(["Total dû", f"{r['due_total']:.2f}"])
    w.writerow(["Taux de recouvrement %", r["collection_rate"] if r["collection_rate"] is not None else ""])
    w.writerow(["Impayés (nombre)", r["unpaid_count"]])
    w.writerow(["Impayés (montant)", f"{r['unpaid_total']:.2f}"])
    w.writerow([]); w.writerow(["Méthode", "Nombre", "Total"])
    for x in r["by_method"]: w.writerow([x["method"], x["count"], f"{x['total']:.2f}"])
    w.writerow([]); w.writerow(["Classe", "Nombre", "Total"])
    for x in r["by_class"]: w.writerow([x["class_name"], x["count"], f"{x['total']:.2f}"])
    w.writerow([]); w.writerow(["Catégorie dépense", "Nombre", "Total"])
    for x in r["expenses_by_category"]: w.writerow([x["category"], x["count"], f"{x['total']:.2f}"])
    return Response("\ufeffsep=;\r\n" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="rapport-financier-{r["month"]}.csv"'})


# --- Stage 3: teachers, timetable, grades, optional attendance ---
def _teacher_dict(c, t):
    t = dict(t)
    t["subjects"] = rows(c.execute("""SELECT s.* FROM subjects s
        JOIN teacher_subjects ts ON ts.subject_id=s.id WHERE ts.teacher_id=?""", (t["id"],)))
    t["classes"] = rows(c.execute("""SELECT cl.id,cl.name FROM classes cl
        JOIN teacher_classes tc ON tc.class_id=cl.id WHERE tc.teacher_id=?""", (t["id"],)))
    t["weekly_hours"] = float(c.execute("""SELECT COALESCE(SUM(
        (strftime('%s','2000-01-01 '||end_time)-strftime('%s','2000-01-01 '||start_time))/3600.0),0)
        FROM timetable_slots WHERE teacher_id=?""", (t["id"],)).fetchone()[0] or 0)
    return t

@app.get("/api/teachers")
def list_teachers(active: bool | None = None):
    with db() as c:
        sql = "SELECT * FROM teachers"
        if active is not None: sql += f" WHERE active={int(active)}"
        return [_teacher_dict(c, t) for t in c.execute(sql + " ORDER BY last_name,first_name")]

@app.post("/api/teachers", status_code=201)
def create_teacher(x: TeacherIn):
    with db() as c:
        tid = c.execute("""INSERT INTO teachers(first_name,last_name,phone,email,specialty,employment_type,salary,availability,active,notes,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (x.first_name, x.last_name, x.phone, x.email, x.specialty, x.employment_type,
             x.salary, x.availability, int(x.active), x.notes,
             datetime.now().isoformat(timespec="seconds"))).lastrowid
        for sid_ in (x.subject_ids or []):
            c.execute("INSERT OR IGNORE INTO teacher_subjects VALUES(?,?)", (tid, sid_))
        for cid_ in (x.class_ids or []):
            c.execute("INSERT OR IGNORE INTO teacher_classes VALUES(?,?)", (tid, cid_))
        _audit(c, "teacher_created", "teacher", tid, f"{x.first_name} {x.last_name}")
        return _teacher_dict(c, c.execute("SELECT * FROM teachers WHERE id=?", (tid,)).fetchone())

@app.put("/api/teachers/{tid}")
def update_teacher(tid: int, x: TeacherIn):
    with db() as c:
        old = c.execute("SELECT * FROM teachers WHERE id=?", (tid,)).fetchone()
        if not old: raise HTTPException(404, "Enseignant introuvable")
        c.execute("""UPDATE teachers SET first_name=?,last_name=?,phone=?,email=?,specialty=?,
            employment_type=?,salary=?,availability=?,active=?,notes=? WHERE id=?""",
            (x.first_name, x.last_name, x.phone, x.email, x.specialty, x.employment_type,
             x.salary, x.availability, int(x.active), x.notes, tid))
        if x.subject_ids is not None:
            c.execute("DELETE FROM teacher_subjects WHERE teacher_id=?", (tid,))
            for sid_ in x.subject_ids:
                c.execute("INSERT OR IGNORE INTO teacher_subjects VALUES(?,?)", (tid, sid_))
        if x.class_ids is not None:
            c.execute("DELETE FROM teacher_classes WHERE teacher_id=?", (tid,))
            for cid_ in x.class_ids:
                c.execute("INSERT OR IGNORE INTO teacher_classes VALUES(?,?)", (tid, cid_))
        _audit(c, "teacher_updated", "teacher", tid,
               json.dumps({"old": dict(old), "new": x.model_dump()}, ensure_ascii=False, default=str))
        return _teacher_dict(c, c.execute("SELECT * FROM teachers WHERE id=?", (tid,)).fetchone())

@app.delete("/api/teachers/{tid}")
def archive_teacher(tid: int):
    with db() as c:
        if not c.execute("UPDATE teachers SET active=0 WHERE id=?", (tid,)).rowcount:
            raise HTTPException(404)
        _audit(c, "teacher_archived", "teacher", tid)
        return {"archived": tid}

@app.get("/api/subjects")
def list_subjects():
    with db() as c:
        return rows(c.execute("SELECT * FROM subjects WHERE active=1 ORDER BY name"))

@app.post("/api/subjects", status_code=201)
def create_subject(x: SubjectIn):
    with db() as c:
        if c.execute("SELECT 1 FROM subjects WHERE name=?", (x.name.strip(),)).fetchone():
            raise HTTPException(409, "Matière déjà existante")
        sid_ = c.execute("INSERT INTO subjects(name,coefficient) VALUES(?,?)",
                         (x.name.strip(), x.coefficient)).lastrowid
        return dict(c.execute("SELECT * FROM subjects WHERE id=?", (sid_,)).fetchone())

@app.get("/api/rooms")
def list_rooms():
    with db() as c:
        return rows(c.execute("SELECT * FROM rooms WHERE active=1 ORDER BY name"))

@app.post("/api/rooms", status_code=201)
def create_room(x: RoomIn):
    with db() as c:
        if c.execute("SELECT 1 FROM rooms WHERE name=?", (x.name.strip(),)).fetchone():
            raise HTTPException(409, "Salle déjà existante")
        rid = c.execute("INSERT INTO rooms(name,capacity) VALUES(?,?)",
                        (x.name.strip(), x.capacity)).lastrowid
        return dict(c.execute("SELECT * FROM rooms WHERE id=?", (rid,)).fetchone())

_SLOT_SQL = """SELECT t.*,cl.name AS class_name,
    (te.first_name||' '||te.last_name) AS teacher_name,s.name AS subject_name,r.name AS room_name
    FROM timetable_slots t JOIN classes cl ON cl.id=t.class_id
    LEFT JOIN teachers te ON te.id=t.teacher_id
    LEFT JOIN subjects s ON s.id=t.subject_id
    LEFT JOIN rooms r ON r.id=t.room_id"""

@app.get("/api/timetable")
def list_timetable(class_id: int = 0, teacher_id: int = 0, room_id: int = 0):
    sql = _SLOT_SQL + " WHERE 1=1"; args = []
    if class_id: sql += " AND t.class_id=?"; args.append(class_id)
    if teacher_id: sql += " AND t.teacher_id=?"; args.append(teacher_id)
    if room_id: sql += " AND t.room_id=?"; args.append(room_id)
    with db() as c:
        return rows(c.execute(sql + " ORDER BY t.day_of_week,t.start_time", args))

@app.post("/api/timetable", status_code=201)
def create_timetable_slot(x: TimetableIn):
    if not (1 <= x.day_of_week <= 7):
        raise HTTPException(422, "Jour invalide (1=lundi … 7=dimanche)")
    if not re.fullmatch(r"\d{2}:\d{2}", x.start_time) or not re.fullmatch(r"\d{2}:\d{2}", x.end_time) or x.end_time <= x.start_time:
        raise HTTPException(422, "Horaires invalides (HH:MM, fin > début)")
    with db() as c:
        # Conflict detection: overlapping slot same day for class/teacher/room.
        conflicts = []
        for label, col, val in [("classe", "class_id", x.class_id),
                                ("enseignant", "teacher_id", x.teacher_id),
                                ("salle", "room_id", x.room_id)]:
            if not val: continue
            hit = c.execute(f"""SELECT id,start_time,end_time FROM timetable_slots
                WHERE day_of_week=? AND {col}=? AND start_time<? AND end_time>?""",
                (x.day_of_week, val, x.end_time, x.start_time)).fetchone()
            if hit:
                conflicts.append(f"{label} déjà occupé {hit[1]}-{hit[2]}")
        if conflicts:
            raise HTTPException(409, "Conflit d'emploi du temps : " + "; ".join(conflicts))
        tid = c.execute("""INSERT INTO timetable_slots(academic_year_id,class_id,teacher_id,subject_id,room_id,day_of_week,start_time,end_time,created_at)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (current_year_id(c), x.class_id, x.teacher_id, x.subject_id, x.room_id,
             x.day_of_week, x.start_time, x.end_time,
             datetime.now().isoformat(timespec="seconds"))).lastrowid
        _audit(c, "timetable_slot_created", "timetable", tid,
               f"classe {x.class_id} jour {x.day_of_week} {x.start_time}-{x.end_time}")
        return dict(c.execute(_SLOT_SQL + " WHERE t.id=?", (tid,)).fetchone())

@app.delete("/api/timetable/{tid}")
def delete_timetable_slot(tid: int):
    with db() as c:
        if not c.execute("DELETE FROM timetable_slots WHERE id=?", (tid,)).rowcount:
            raise HTTPException(404)
        _audit(c, "timetable_slot_deleted", "timetable", tid)
        return {"deleted": tid}

@app.get("/api/assessments")
def list_assessments(class_id: int = 0, period: str = ""):
    sql = """SELECT a.*,cl.name AS class_name,COALESCE(s.name,a.subject_name) AS subject_label,
        (SELECT COUNT(*) FROM grades g WHERE g.assessment_id=a.id AND g.score IS NOT NULL) AS graded_count
        FROM assessments a JOIN classes cl ON cl.id=a.class_id
        LEFT JOIN subjects s ON s.id=a.subject_id WHERE 1=1"""; args = []
    if class_id: sql += " AND a.class_id=?"; args.append(class_id)
    if period: sql += " AND a.period=?"; args.append(period)
    with db() as c:
        return rows(c.execute(sql + " ORDER BY a.assessment_date DESC,a.id DESC", args))

@app.post("/api/assessments", status_code=201)
def create_assessment(x: AssessmentIn):
    if x.max_score <= 0 or x.coefficient <= 0:
        raise HTTPException(422, "Note max et coefficient doivent être positifs")
    with db() as c:
        aid = c.execute("""INSERT INTO assessments(class_id,subject_id,subject_name,name,type,period,coefficient,max_score,assessment_date,created_by,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (x.class_id, x.subject_id, x.subject_name, x.name, x.type, x.period,
             x.coefficient, x.max_score, x.assessment_date,
             (_current_user.get() or {}).get("username",""),
             datetime.now().isoformat(timespec="seconds"))).lastrowid
        _audit(c, "assessment_created", "assessment", aid, x.name)
        return dict(c.execute("SELECT * FROM assessments WHERE id=?", (aid,)).fetchone())

@app.post("/api/grades")
def save_grades(x: GradesIn):
    with db() as c:
        a = c.execute("SELECT * FROM assessments WHERE id=?", (x.assessment_id,)).fetchone()
        if not a: raise HTTPException(404, "Évaluation introuvable")
        now = datetime.now().isoformat(timespec="seconds")
        saved = 0
        for item in x.items:
            if item.score is not None and not (0 <= item.score <= a["max_score"]):
                raise HTTPException(422, f"Note hors barème (0-{a['max_score']})")
            c.execute("""INSERT INTO grades(assessment_id,student_id,score,comment,created_by,updated_at)
                VALUES(?,?,?,?,?,?) ON CONFLICT(assessment_id,student_id)
                DO UPDATE SET score=excluded.score,comment=excluded.comment,updated_at=excluded.updated_at""",
                (x.assessment_id, item.student_id, item.score, item.comment,
                 (_current_user.get() or {}).get("username",""), now))
            saved += 1
        _audit(c, "grades_saved", "assessment", x.assessment_id, f"{saved} notes")
        return {"saved": saved, "assessment_id": x.assessment_id}

@app.get("/api/grades")
def list_grades(assessment_id: int = 0, student_id: int = 0):
    sql = """SELECT g.*,a.name AS assessment_name,a.period,a.coefficient,a.max_score,
        COALESCE(s.name,a.subject_name) AS subject_label
        FROM grades g JOIN assessments a ON a.id=g.assessment_id
        LEFT JOIN subjects s ON s.id=a.subject_id WHERE 1=1"""; args = []
    if assessment_id: sql += " AND g.assessment_id=?"; args.append(assessment_id)
    if student_id: sql += " AND g.student_id=?"; args.append(student_id)
    with db() as c:
        return rows(c.execute(sql + " ORDER BY a.period,a.id", args))

def _student_averages(c, sid, period=""):
    sql = """SELECT COALESCE(s.name,a.subject_name,'Sans matière') AS subject,
        g.score,a.max_score,a.coefficient,a.period,a.name AS assessment_name
        FROM grades g JOIN assessments a ON a.id=g.assessment_id
        LEFT JOIN subjects s ON s.id=a.subject_id
        WHERE g.student_id=? AND g.score IS NOT NULL"""
    args = [sid]
    if period: sql += " AND a.period=?"; args.append(period)
    by_subject = {}
    total_w = total = 0.0
    for r in c.execute(sql, args):
        norm = float(r[1]) / float(r[2]) * 20.0  # normalized /20
        w = float(r[3])
        agg = by_subject.setdefault(r[0], {"subject": r[0], "weighted": 0.0, "weights": 0.0, "grades": []})
        agg["weighted"] += norm * w; agg["weights"] += w
        agg["grades"].append({"assessment": r[5], "score": r[1], "max_score": r[2],
                              "coefficient": r[3], "period": r[4]})
        total += norm * w; total_w += w
    subjects = []
    for agg in by_subject.values():
        subjects.append({"subject": agg["subject"],
                         "average_20": round(agg["weighted"] / agg["weights"], 2) if agg["weights"] else None,
                         "grades": agg["grades"]})
    return {"subjects": sorted(subjects, key=lambda z: z["subject"]),
            "general_average_20": round(total / total_w, 2) if total_w else None}

@app.get("/api/students/{sid}/averages")
def student_averages(sid: int, period: str = ""):
    with db() as c:
        if not c.execute("SELECT 1 FROM students WHERE id=?", (sid,)).fetchone():
            raise HTTPException(404, "Élève introuvable")
        return {"student_id": sid, "period": period, **_student_averages(c, sid, period)}

@app.get("/api/students/{sid}/report-card", response_class=HTMLResponse)
def report_card(sid: int, period: str = ""):
    with db() as c:
        stu = c.execute(STUDENT_SQL + " WHERE s.id=?", (sid,)).fetchone()
        if not stu: raise HTTPException(404, "Élève introuvable")
        stu = enrich_classes(dict(stu))[0]
        avg = _student_averages(c, sid, period)
        branding = _settings_dict(c)
    rows_html = "".join(
        f"<tr><td>{html.escape(s['subject'])}</td><td>{s['average_20'] if s['average_20'] is not None else '-'}/20</td>"
        f"<td>{html.escape(', '.join(str(g['score'])+'/'+str(g['max_score']) for g in s['grades']))}</td></tr>"
        for s in avg["subjects"]) or '<tr><td colspan="3">Aucune note</td></tr>'
    gen = avg["general_average_20"]
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<title>Bulletin {html.escape(stu['first_name'])} {html.escape(stu['last_name'])}</title>
<style>body{{font-family:Arial,sans-serif;margin:32px;color:#0F172A}}h1{{color:#143D2B}}
table{{width:100%;border-collapse:collapse}}th,td{{border:1px solid #CBD5E1;padding:9px;text-align:left}}
th{{background:#143D2B;color:#fff}}.gen{{font-size:22px;font-weight:800;color:#143D2B}}
@media print{{button{{display:none}}}}</style></head><body>
<h1>{html.escape(branding.get('school_name') or branding.get('app_name') or 'Gestion École')}</h1>
<h2>Bulletin de notes {('— ' + html.escape(period)) if period else ''}</h2>
<p><b>Élève :</b> {html.escape(stu['first_name'])} {html.escape(stu['last_name'])}
{f"({html.escape(stu.get('reference') or '')})" if stu.get('reference') else ''}<br>
<b>Classe :</b> {html.escape(stu.get('class_name') or '-')}</p>
<table><thead><tr><th>Matière</th><th>Moyenne</th><th>Notes</th></tr></thead>
<tbody>{rows_html}</tbody></table>
<p class="gen">Moyenne générale : {gen if gen is not None else '-'}/20</p>
<p>Signature de la direction : ______________________</p>
<button onclick="window.print()">Imprimer / PDF</button></body></html>"""

@app.get("/api/modules")
def list_modules():
    with db() as c:
        row = c.execute("SELECT value FROM settings WHERE key='attendance_enabled'").fetchone()
        return {"attendance_enabled": bool(row and row[0] == "1"),
                "grades_enabled": True, "timetable_enabled": True}

@app.post("/api/modules/attendance")
def set_attendance_module(x: ModuleIn):
    """Attendance UI is optional and OFF by default (owner removed it).
    Only an administrator can activate it."""
    with db() as c:
        _set_setting(c, "attendance_enabled", "1" if x.enabled else "0")
        _audit(c, "attendance_module_" + ("enabled" if x.enabled else "disabled"), "module", None)
        return {"attendance_enabled": x.enabled}

@app.get("/api/attendance/report")
def attendance_report(day: str = "", class_id: int = 0):
    day = day or date.today().isoformat()
    with db() as c:
        sql = """SELECT s.id,s.first_name,s.last_name,a.status FROM students s
            LEFT JOIN attendance a ON a.student_id=s.id AND a.day=?
            WHERE s.active=1"""; args = [day]
        if class_id:
            sql += " AND EXISTS(SELECT 1 FROM student_classes sc WHERE sc.student_id=s.id AND sc.class_id=?)"
            args.append(class_id)
        items = rows(c.execute(sql + " ORDER BY s.last_name,s.first_name", args))
        counts = {}
        for it in items:
            counts[it["status"] or "unmarked"] = counts.get(it["status"] or "unmarked", 0) + 1
        return {"day": day, "counts": counts, "students": items}

@app.get("/api/message-templates")
def list_templates():
    with db() as c:
        return rows(c.execute("SELECT * FROM message_templates WHERE active=1 ORDER BY name"))

@app.post("/api/message-templates", status_code=201)
def create_template(x: TemplateIn):
    with db() as c:
        if c.execute("SELECT 1 FROM message_templates WHERE name=?", (x.name.strip(),)).fetchone():
            raise HTTPException(409, "Modèle déjà existant")
        tid = c.execute("INSERT INTO message_templates(name,kind,body,created_at) VALUES(?,?,?,?)",
                        (x.name.strip(), x.kind, x.body,
                         datetime.now().isoformat(timespec="seconds"))).lastrowid
        _audit(c, "template_created", "template", tid, x.name)
        return dict(c.execute("SELECT * FROM message_templates WHERE id=?", (tid,)).fetchone())


# --- Stage 4: import / export / health ---
from . import data_io as _data_io
import base64 as _b64

class ImportIn(BaseModel):
    filename: str = "eleves.csv"
    content_base64: str
    mode: str = "skip"            # skip | update duplicates
    create_missing_classes: bool = True
    default_class_id: int | None = None

def _export_rows(kind):
    with db() as c:
        if kind == "students":
            rows_ = rows(c.execute("""SELECT s.reference,s.first_name,s.last_name,
                (SELECT GROUP_CONCAT(cl.name,' + ') FROM student_classes sc JOIN classes cl ON cl.id=sc.class_id WHERE sc.student_id=s.id) class_name,
                s.parent_name,s.parent_phone,s.enrolled_on,s.monthly_fee,s.active,s.notes
                FROM students s ORDER BY s.last_name,s.first_name"""))
            return ["reference","first_name","last_name","class_name","parent_name","parent_phone","enrolled_on","monthly_fee","active","notes"], rows_
        if kind == "classes":
            rows_ = rows(c.execute("SELECT id,name,monthly_fee,capacity,active FROM classes ORDER BY name"))
            return ["id","name","monthly_fee","capacity","active"], rows_
        if kind == "payments":
            rows_ = rows(c.execute("""SELECT p.receipt_no,p.month,p.amount,p.method,p.paid_at,p.status,
                s.first_name||' '||s.last_name student,s.reference
                FROM payments p JOIN students s ON s.id=p.student_id ORDER BY p.id"""))
            return ["receipt_no","month","amount","method","paid_at","status","student","reference"], rows_
        if kind == "teachers":
            rows_ = rows(c.execute("SELECT first_name,last_name,specialty,phone,email,active FROM teachers ORDER BY last_name"))
            return ["first_name","last_name","specialty","phone","email","active"], rows_
    raise HTTPException(404, "Export inconnu")

@app.get("/api/export/{kind}")
def export_data(kind: str, format: str = "csv"):
    headers, data = _export_rows(kind)
    matrix = [[r.get(h) for h in headers] for r in data]
    if format == "xlsx":
        import tempfile
        from .monthly_archive import _write_xlsx
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / f"{kind}.xlsx"
            _write_xlsx(p, [(kind[:31], headers, matrix)])
            content = p.read_bytes()
        return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{kind}.xlsx"'})
    return Response(_data_io.csv_bytes(headers, matrix), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{kind}.csv"'})

@app.get("/api/import/students/template")
def import_template(format: str = "csv"):
    headers = _data_io.STUDENT_COLUMNS
    example = [["Yasmine", "El Amrani", "6ème A", "Mme El Amrani", "0612345678", "", "2026-09-01", "", "", ""]]
    if format == "xlsx":
        import tempfile
        from .monthly_archive import _write_xlsx
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "modele-eleves.xlsx"
            _write_xlsx(p, [("Élèves", headers, example)])
            content = p.read_bytes()
        return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": 'attachment; filename="modele-eleves.xlsx"'})
    return Response(_data_io.csv_bytes(headers, example), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="modele-eleves.csv"'})

def _parse_import(x: ImportIn):
    try:
        raw = _b64.b64decode(x.content_base64, validate=True)
    except Exception:
        raise HTTPException(422, "Fichier illisible (base64 invalide)")
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(422, "Fichier trop grand (max 10 Mo)")
    try:
        return _data_io.parse_import(x.filename, raw)
    except Exception as e:
        raise HTTPException(422, f"Fichier illisible: {e}")

def _import_plan(parsed, create_missing=True):
    """Validate rows; classify new / duplicate / error. No writes."""
    import unicodedata as _ud
    def norm(s):
        s = _ud.normalize("NFKD", str(s or "").strip().lower())
        return "".join(ch for ch in s if not _ud.combining(ch))
    with db() as c:
        classes = {norm(r["name"]): r["id"] for r in c.execute("SELECT id,name FROM classes WHERE active=1")}
        existing = {}
        for r in c.execute("SELECT id,first_name,last_name,parent_phone,reference FROM students"):
            existing[(norm(r["first_name"]), norm(r["last_name"]), (r["parent_phone"] or "").strip())] = r["id"]
            if r["reference"]:
                existing[("ref", r["reference"])] = r["id"]
    plan = []
    seen = set()
    for i, r in enumerate(parsed, start=2):
        errors = []
        if not r.get("first_name"): errors.append("prénom manquant")
        if not r.get("last_name"): errors.append("nom manquant")
        fee = None
        if r.get("monthly_fee"):
            try: fee = float(str(r["monthly_fee"]).replace(",", "."))
            except ValueError: errors.append("frais mensuel invalide")
        enrolled = r.get("enrolled_on") or date.today().isoformat()
        try: date.fromisoformat(enrolled[:10])
        except ValueError: errors.append("date d'inscription invalide")
        class_id = classes.get(norm(r.get("class_name")))
        will_create_class = bool(r.get("class_name")) and class_id is None
        if will_create_class and not create_missing:
            errors.append(f"classe inconnue: {r.get('class_name')}")
        key = (norm(r.get("first_name")), norm(r.get("last_name")), (r.get("parent_phone") or "").strip())
        dup_id = existing.get(("ref", r.get("reference"))) if r.get("reference") else existing.get(key)
        if key in seen: errors.append("doublon dans le fichier")
        seen.add(key)
        plan.append({"line": i, "row": r, "errors": errors, "fee": fee,
                     "enrolled_on": enrolled[:10], "class_id": class_id,
                     "will_create_class": will_create_class,
                     "duplicate_student_id": dup_id,
                     "status": "error" if errors else ("duplicate" if dup_id else "new")})
    return plan

@app.post("/api/import/students/preview")
def import_preview(x: ImportIn):
    plan = _import_plan(_parse_import(x), x.create_missing_classes)
    summary = {k: sum(1 for p in plan if p["status"] == k) for k in ("new", "duplicate", "error")}
    return {"total": len(plan), "summary": summary,
            "rows": [{"line": p["line"], "status": p["status"], "errors": p["errors"],
                      "first_name": p["row"].get("first_name"), "last_name": p["row"].get("last_name"),
                      "class_name": p["row"].get("class_name"),
                      "will_create_class": p["will_create_class"]} for p in plan[:200]]}

@app.post("/api/import/students")
def import_students(x: ImportIn, request: Request):
    if x.mode not in ("skip", "update"):
        raise HTTPException(422, "mode doit être skip ou update")
    plan = _import_plan(_parse_import(x), x.create_missing_classes)
    errors = [p for p in plan if p["status"] == "error"]
    if errors:
        raise HTTPException(422, f"{len(errors)} ligne(s) en erreur — rien n'a été importé. Corrigez le fichier puis réessayez.")
    # Safety backup before any bulk write.
    from . import backup as _backup
    bk = _backup.create_backup("pre-import")
    created = updated = skipped = classes_created = 0
    now = datetime.now().isoformat(timespec="seconds")
    with db() as c:
        yid = current_year_id(c)
        for p in plan:
            r = p["row"]
            class_id = p["class_id"] or x.default_class_id
            if p["will_create_class"]:
                class_id = c.execute("INSERT INTO classes(name,monthly_fee,active) VALUES(?,?,1)",
                                     (r["class_name"].strip(), p["fee"] or 0)).lastrowid
                classes_created += 1
                for q in plan:
                    if q["row"].get("class_name") == r["class_name"] and q["class_id"] is None:
                        q["class_id"] = class_id; q["will_create_class"] = False
            if p["duplicate_student_id"]:
                if x.mode == "skip":
                    skipped += 1; continue
                sid = p["duplicate_student_id"]
                c.execute("UPDATE students SET parent_name=?,parent_phone=?,notes=?,monthly_fee=COALESCE(?,monthly_fee) WHERE id=?",
                          (r.get("parent_name", ""), r.get("parent_phone", ""), r.get("notes", ""), p["fee"], sid))
                updated += 1
            else:
                n = c.execute("SELECT COUNT(*) FROM students WHERE reference IS NOT NULL AND reference<>''").fetchone()[0] + 1
                ref = f"ETU-{n:04d}"
                while c.execute("SELECT 1 FROM students WHERE reference=?", (ref,)).fetchone():
                    n += 1; ref = f"ETU-{n:04d}"
                sid = c.execute("""INSERT INTO students(first_name,last_name,class_id,parent_name,parent_phone,
                    monthly_fee,enrolled_on,enrolled_at,created_at,active,notes,reference,academic_year_id)
                    VALUES(?,?,?,?,?,?,?,?,?,1,?,?,?)""",
                    (r["first_name"].strip(), r["last_name"].strip(), class_id,
                     r.get("parent_name", ""), r.get("parent_phone", ""), p["fee"],
                     p["enrolled_on"], p["enrolled_on"], now, r.get("notes", ""), ref, yid)).lastrowid
                created += 1
            if class_id:
                c.execute("INSERT OR IGNORE INTO student_classes(student_id,class_id) VALUES(?,?)", (sid, class_id))
                c.execute("UPDATE students SET class_id=COALESCE(class_id,?) WHERE id=?", (class_id, sid))
    result = {"created": created, "updated": updated, "skipped_duplicates": skipped,
              "classes_created": classes_created, "backup_before_import": bk.get("last_backup")}
    with db() as c:
        _audit(c, "import", "students", None, str(result))
    return result

@app.get("/api/system/health")
def system_health():
    import shutil as _sh
    with db() as c:
        integrity = c.execute("PRAGMA quick_check").fetchone()[0]
        counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                  for t in ("students", "classes", "payments", "teachers")}
    from . import backup as _backup
    st = _backup.status()
    disk = _sh.disk_usage(str(DB_PATH.parent))
    return {"ok": integrity == "ok", "version": app_config.VERSION, "schema_version": app_config.SCHEMA_VERSION,
            "db_integrity": integrity, "counts": counts,
            "db_size_bytes": DB_PATH.stat().st_size if DB_PATH.exists() else 0,
            "disk_free_bytes": disk.free,
            "last_backup": st.get("last_backup"), "last_backup_age_hours": st.get("age_hours"),
            "backup_count": st.get("count"), "last_failure": st.get("last_failure")}

# --- WhatsApp direct (Baileys): proxy to local Node service on 127.0.0.1:8011 ---
WHATSAPP_URL=os.environ.get("ECOLE_WHATSAPP_URL","http://127.0.0.1:8011").rstrip("/")
WHATSAPP_UNAVAILABLE=("Service WhatsApp direct non démarré. Installez Node.js LTS "
    "(nodejs.org), relancez l'installation, puis scannez le QR code dans Réglages > WhatsApp. "
    "En attendant, les boutons ouvrent le lien wa.me.")
def _whatsapp_request(method,path,payload=None,timeout=5):
    """Call the Baileys service; returns (status_code, dict). Raises OSError if unreachable."""
    data=json.dumps(payload).encode() if payload is not None else None
    req=urllib.request.Request(WHATSAPP_URL+path,data=data,method=method,
        headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=timeout) as r:
            return r.status,json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try: return e.code,json.loads(e.read().decode() or "{}")
        except Exception: return e.code,{"detail":str(e)}
def _whatsapp_unavailable():
    return {"connected":False,"status":"unavailable","available":False,"me":None,
            "qr":None,"error":WHATSAPP_UNAVAILABLE}
@app.get("/api/whatsapp/status")
def whatsapp_status():
    try:
        _,d=_whatsapp_request("GET","/status",timeout=3)
        return {**d,"available":True}
    except OSError:
        return _whatsapp_unavailable()
@app.get("/api/whatsapp/qr")
def whatsapp_qr():
    try:
        _,d=_whatsapp_request("GET","/qr",timeout=3)
        return {**d,"available":True}
    except OSError:
        return _whatsapp_unavailable()
@app.post("/api/whatsapp/send")
def whatsapp_send(x:WhatsAppSendIn):
    phone=re.sub(r"\D","",x.phone or "")
    if phone.startswith("00212"): phone=phone[2:]
    elif phone.startswith("0"): phone="212"+phone[1:]
    elif re.fullmatch(r"[67]\d{8}",phone): phone="212"+phone
    if not re.fullmatch(r"\d{8,15}",phone):
        raise HTTPException(422,"Numéro WhatsApp du parent invalide")
    try:
        code,d=_whatsapp_request("POST","/send",{"phone":phone,"message":x.message},timeout=20)
    except OSError:
        with db() as c:
            c.execute("INSERT INTO communication_log(channel,kind,phone,status,details,username,created_at) VALUES('whatsapp_direct','message',?,'failed',?,?,?)",
                      (phone,"service unavailable",(_current_user.get() or {}).get("username",""),datetime.now().isoformat(timespec="seconds")))
        raise HTTPException(503,WHATSAPP_UNAVAILABLE)
    if code>=400 or d.get("sent") is not True:
        with db() as c:
            c.execute("INSERT INTO communication_log(channel,kind,phone,status,details,username,created_at) VALUES('whatsapp_direct','message',?,'failed',?,?,?)",
                      (phone,str(d.get("detail") or "send failed")[:300],(_current_user.get() or {}).get("username",""),datetime.now().isoformat(timespec="seconds")))
        # Never let the frontend mark a receipt/reminder as sent on failure.
        raise HTTPException(code if code>=400 else 502,
                            d.get("detail") or "Envoi WhatsApp échoué")
    with db() as c:
        c.execute("INSERT INTO communication_log(channel,kind,phone,status,details,username,created_at) VALUES('whatsapp_direct','message',?,'sent_confirmed',?,?,?)",
                  (phone,str(d.get("id") or ""),(_current_user.get() or {}).get("username",""),datetime.now().isoformat(timespec="seconds")))
    return d
@app.post("/api/whatsapp/logout")
def whatsapp_logout():
    try:
        code,d=_whatsapp_request("POST","/logout",{},timeout=15)
    except OSError:
        raise HTTPException(503,WHATSAPP_UNAVAILABLE)
    if code>=400:
        raise HTTPException(code,d.get("detail") or "Déconnexion WhatsApp échouée")
    return {**d,"available":True}

@app.get("/")
def index(): return FileResponse(STATIC/"index.html")
app.mount("/static",StaticFiles(directory=STATIC),name="static")
