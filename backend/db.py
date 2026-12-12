"""SQLite access. Every write runs in BEGIN IMMEDIATE, so writers are serialized and
every seat claim is one atomic conditional UPDATE (never read-then-write)."""
import contextlib
import contextvars
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config

_path_var = contextvars.ContextVar("db_path", default=None)
FMT = "%Y-%m-%d %H:%M:%S"


def now():
    return datetime.now(ZoneInfo(config.TZ)).replace(tzinfo=None, microsecond=0)


def ts(dt):
    return dt.strftime(FMT) if dt else None


def pdt(s):
    return datetime.strptime(s, FMT) if s else None


def current_path():
    return _path_var.get() or config.DB_PATH


@contextlib.contextmanager
def use_db(path):
    token = _path_var.set(str(path))
    try:
        yield
    finally:
        _path_var.reset(token)


def connect():
    path = current_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


@contextlib.contextmanager
def read():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


@contextlib.contextmanager
def tx():
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, roll_number TEXT UNIQUE, email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL, role TEXT NOT NULL, semester INTEGER DEFAULT 1,
  department TEXT DEFAULT 'Computer Science', is_defaulter INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_users_roll ON users(roll_number);
CREATE INDEX IF NOT EXISTS ix_users_email ON users(email);

CREATE TABLE IF NOT EXISTS courses(
  id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, title TEXT NOT NULL, credit_hours INTEGER NOT NULL DEFAULT 3,
  semester INTEGER NOT NULL, department TEXT DEFAULT 'Computer Science', total_seats INTEGER NOT NULL,
  enrolled_count INTEGER NOT NULL DEFAULT 0, teacher_id INTEGER REFERENCES users(id),
  CHECK(enrolled_count >= 0), CHECK(total_seats >= 0));
CREATE INDEX IF NOT EXISTS ix_courses_code ON courses(code);
CREATE INDEX IF NOT EXISTS ix_courses_sem ON courses(semester);

CREATE TABLE IF NOT EXISTS registrations(
  id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES users(id),
  course_id INTEGER NOT NULL REFERENCES courses(id), status TEXT NOT NULL DEFAULT 'registered',
  created_at TEXT NOT NULL, UNIQUE(student_id, course_id));
CREATE INDEX IF NOT EXISTS ix_reg_student ON registrations(student_id);
CREATE INDEX IF NOT EXISTS ix_reg_course ON registrations(course_id, status);

CREATE TABLE IF NOT EXISTS challans(
  id INTEGER PRIMARY KEY, challan_number TEXT UNIQUE NOT NULL, student_id INTEGER NOT NULL REFERENCES users(id),
  amount INTEGER NOT NULL, due_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'generated',
  verification_code TEXT, paid_at TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_challan_number ON challans(challan_number);
CREATE INDEX IF NOT EXISTS ix_challan_student ON challans(student_id);
CREATE INDEX IF NOT EXISTS ix_challan_status ON challans(status);

CREATE TABLE IF NOT EXISTS registration_windows(
  id INTEGER PRIMARY KEY, semester INTEGER UNIQUE NOT NULL, start_time TEXT, end_time TEXT, is_open INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS exams(
  id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL REFERENCES courses(id), title TEXT NOT NULL, type TEXT NOT NULL,
  starts_at TEXT NOT NULL, duration_minutes INTEGER NOT NULL DEFAULT 60, room TEXT NOT NULL,
  total_marks INTEGER NOT NULL DEFAULT 100, is_online INTEGER DEFAULT 0, opens_at TEXT, closes_at TEXT,
  is_datesheet_published INTEGER DEFAULT 0, revised INTEGER DEFAULT 0, is_result_published INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_exam_course ON exams(course_id);

CREATE TABLE IF NOT EXISTS questions(
  id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id) ON DELETE CASCADE, text TEXT NOT NULL,
  option_a TEXT NOT NULL, option_b TEXT NOT NULL, option_c TEXT NOT NULL, option_d TEXT NOT NULL,
  correct_option TEXT NOT NULL, marks INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS ix_q_exam ON questions(exam_id);

CREATE TABLE IF NOT EXISTS exam_attempts(
  id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id), student_id INTEGER NOT NULL REFERENCES users(id),
  started_at TEXT NOT NULL, submitted_at TEXT, answers TEXT DEFAULT '{}', score INTEGER,
  status TEXT DEFAULT 'in progress', UNIQUE(exam_id, student_id));

CREATE TABLE IF NOT EXISTS results(
  id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id), student_id INTEGER NOT NULL REFERENCES users(id),
  semester INTEGER NOT NULL, marks INTEGER NOT NULL, total_marks INTEGER NOT NULL, grade TEXT, published_at TEXT,
  UNIQUE(exam_id, student_id));
CREATE INDEX IF NOT EXISTS ix_result_student ON results(student_id);

CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), message TEXT NOT NULL,
  created_at TEXT NOT NULL, is_read INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_notif_user ON notifications(user_id, is_read);

CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL,
  prev_hash TEXT NOT NULL, hash TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS sessions(
  jti TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires_at TEXT NOT NULL);
"""

TABLES = ["sessions", "audit_log", "notifications", "results", "exam_attempts", "questions", "exams",
          "registration_windows", "challans", "registrations", "courses", "users"]


def init_db():
    with read() as c:
        c.executescript(SCHEMA)


def reset_db():
    """Drop all data and recreate the schema (used by seed and 'Reset demo')."""
    with read() as c:
        c.execute("PRAGMA foreign_keys=OFF")
        for t in TABLES:
            c.execute(f"DROP TABLE IF EXISTS {t}")
        c.execute("PRAGMA foreign_keys=ON")
        c.executescript(SCHEMA)
