"""SQLite data layer for Smart Attendance AI.

Tables
------
students        one row per student (Student ID is unique, consent is mandatory)
face_encodings  encrypted 128-d face encodings, linked to students (ON DELETE CASCADE)
attendance      one row per student per day (UNIQUE(student_pk, attendance_date))

Biometric protection: face encodings are encrypted with Fernet (AES-128-CBC + HMAC)
before they are written to SQLite. The key lives in database/secret.key.
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from cryptography.fernet import Fernet, InvalidToken

BASE_DIR = Path(__file__).resolve().parent
DB_DIR = BASE_DIR / "database"
DB_PATH = DB_DIR / "attendance.db"
KEY_PATH = DB_DIR / "secret.key"


class DatabaseError(Exception):
    """Any database / storage problem, with a user-friendly message."""


class DuplicateStudentError(DatabaseError):
    """The Student ID is already registered."""


# --------------------------------------------------------------------------- #
# Encryption helpers
# --------------------------------------------------------------------------- #
@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    try:
        DB_DIR.mkdir(parents=True, exist_ok=True)
        if not KEY_PATH.exists():
            KEY_PATH.write_bytes(Fernet.generate_key())
            try:
                os.chmod(KEY_PATH, 0o600)
            except OSError:
                pass
        return Fernet(KEY_PATH.read_bytes().strip())
    except (OSError, ValueError) as exc:
        raise DatabaseError(f"Could not read or create the encryption key: {exc}") from exc


def encrypt_encoding(encoding: np.ndarray) -> bytes:
    return _fernet().encrypt(np.asarray(encoding, dtype=np.float64).tobytes())


def decrypt_encoding(blob: bytes) -> np.ndarray:
    try:
        raw = _fernet().decrypt(bytes(blob))
    except InvalidToken as exc:
        raise DatabaseError(
            "Stored face data cannot be decrypted. database/secret.key does not match "
            "this database."
        ) from exc
    return np.frombuffer(raw, dtype=np.float64).copy()


# --------------------------------------------------------------------------- #
# Connection + schema
# --------------------------------------------------------------------------- #
@contextmanager
def get_connection():
    try:
        DB_DIR.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
    except (sqlite3.Error, OSError) as exc:
        raise DatabaseError(f"Cannot open the database ({DB_PATH}): {exc}") from exc
    try:
        yield conn
        conn.commit()
    except sqlite3.Error as exc:
        conn.rollback()
        raise DatabaseError(f"Database error: {exc}") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id    TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name          TEXT NOT NULL,
    class_name    TEXT NOT NULL,
    semester      TEXT NOT NULL,
    consent_given INTEGER NOT NULL CHECK (consent_given = 1),
    consent_at    TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS face_encodings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    student_pk INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    encoding   BLOB NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_face_student ON face_encodings(student_pk);
CREATE TABLE IF NOT EXISTS attendance (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    student_pk      INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    attendance_date TEXT NOT NULL,
    attendance_time TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'Present' CHECK (status IN ('Present', 'Absent')),
    UNIQUE (student_pk, attendance_date)
);
CREATE INDEX IF NOT EXISTS idx_attendance_date ON attendance(attendance_date);
"""


def init_db() -> None:
    """Create the database, tables and encryption key if they do not exist."""
    _fernet()
    with get_connection() as conn:
        conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# --------------------------------------------------------------------------- #
# Students and face data
# --------------------------------------------------------------------------- #
def student_id_exists(student_id: str) -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM students WHERE student_id = ? COLLATE NOCASE", (student_id,)
        ).fetchone()
    return row is not None


def add_student(
    student_id: str,
    name: str,
    class_name: str,
    semester: str,
    encodings: Iterable[np.ndarray],
) -> int:
    """Insert a student and their encrypted face encodings in one transaction."""
    encodings = list(encodings)
    if not encodings:
        raise DatabaseError("At least one face encoding is required.")
    now = _now()
    blobs = [encrypt_encoding(e) for e in encodings]
    with get_connection() as conn:
        try:
            cur = conn.execute(
                "INSERT INTO students (student_id, name, class_name, semester, "
                "consent_given, consent_at, created_at) VALUES (?, ?, ?, ?, 1, ?, ?)",
                (student_id, name, class_name, semester, now, now),
            )
        except sqlite3.IntegrityError as exc:
            raise DuplicateStudentError(f"Student ID '{student_id}' is already registered.") from exc
        pk = cur.lastrowid
        conn.executemany(
            "INSERT INTO face_encodings (student_pk, encoding, created_at) VALUES (?, ?, ?)",
            [(pk, blob, now) for blob in blobs],
        )
    return int(pk)


STUDENT_COLUMNS = ["pk", "student_id", "name", "class_name", "semester", "created_at",
                   "created_date", "samples"]


def list_students() -> pd.DataFrame:
    with get_connection() as conn:
        df = pd.read_sql_query(
            "SELECT s.id AS pk, s.student_id, s.name, s.class_name, s.semester, s.created_at, "
            "substr(s.created_at, 1, 10) AS created_date, "
            "(SELECT COUNT(*) FROM face_encodings f WHERE f.student_pk = s.id) AS samples "
            "FROM students s ORDER BY s.name COLLATE NOCASE",
            conn,
        )
    return df[STUDENT_COLUMNS] if not df.empty else pd.DataFrame(columns=STUDENT_COLUMNS)


def count_students() -> int:
    with get_connection() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM students").fetchone()[0])


def list_classes() -> list[str]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT DISTINCT class_name FROM students ORDER BY class_name COLLATE NOCASE"
        ).fetchall()
    return [r[0] for r in rows]


def load_face_encodings() -> list[dict]:
    """All decrypted encodings with their owner's details."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT s.id AS student_pk, s.student_id, s.name, s.class_name, f.encoding "
            "FROM face_encodings f JOIN students s ON s.id = f.student_pk ORDER BY s.id, f.id"
        ).fetchall()
    return [
        {
            "student_pk": r["student_pk"],
            "student_id": r["student_id"],
            "name": r["name"],
            "class_name": r["class_name"],
            "encoding": decrypt_encoding(r["encoding"]),
        }
        for r in rows
    ]


# --------------------------------------------------------------------------- #
# Attendance
# --------------------------------------------------------------------------- #
def mark_attendance(student_pk: int, date_str: str, time_str: str) -> bool:
    """Mark a student present. Returns False if already marked for that date."""
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO attendance (student_pk, attendance_date, attendance_time, status) "
            "VALUES (?, ?, ?, 'Present')",
            (student_pk, date_str, time_str),
        )
        return cur.rowcount == 1


def marked_pks(date_str: str) -> set[int]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT student_pk FROM attendance WHERE attendance_date = ? AND status = 'Present'",
            (date_str,),
        ).fetchall()
    return {int(r[0]) for r in rows}


def get_attendance(start: str, end: str) -> pd.DataFrame:
    with get_connection() as conn:
        df = pd.read_sql_query(
            "SELECT student_pk, attendance_date, attendance_time, status FROM attendance "
            "WHERE attendance_date BETWEEN ? AND ?",
            conn,
            params=(start, end),
        )
    df["student_pk"] = df["student_pk"].astype("int64")
    return df


def present_counts(start: str, end: str) -> pd.DataFrame:
    with get_connection() as conn:
        df = pd.read_sql_query(
            "SELECT attendance_date, COUNT(*) AS present FROM attendance "
            "WHERE attendance_date BETWEEN ? AND ? AND status = 'Present' "
            "GROUP BY attendance_date",
            conn,
            params=(start, end),
        )
    return df
