from datetime import datetime
from contextlib import contextmanager
import hashlib
import json
import logging
import re
import sqlite3
import shutil
import threading
import uuid
from pathlib import Path

from certificate_service import (
    CertificateRenderer,
    GENERATED_PDF_DIR,
    PDF_HISTORY_DIR,
)
from email_service import send_certificate


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "data" / "distribution.sqlite3"
DEFAULT_EMAIL_SUBJECT = "Your {{COURSE_NAME}} certificate is ready"
DEFAULT_EMAIL_BODY = """Dear {{STUDENT_NAME}},

Congratulations on completing {{COURSE_NAME}}.

Your certificate from {{COLLEGE_NAME}} is attached to this email.

Regards,
Certificate Office"""

logger = logging.getLogger(__name__)
_initialized_paths = set()
_initialize_lock = threading.Lock()
_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CERTIFICATE_DETAIL_KEYS = {
    "event_name",
    "certificate_heading",
    "certificate_subheading",
    "certificate_description",
    "organization_name",
    "college_name",
    "foundation_name",
    "established_year",
    "issue_date",
    # Optional source traceability metadata for Event Manager sync
    "source_system",
    "source_event_id",
    "source_registration_id",
    "prn",
    "department",
    "academic_year",
    "venue",
    "custom_fields_json",
}


class DistributionError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _connect(database_path=DATABASE_PATH):
    database_path = Path(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 30000")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


@contextmanager
def _database(database_path=DATABASE_PATH):
    connection = _connect(database_path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(database_path=DATABASE_PATH):
    resolved_path = str(Path(database_path).resolve())
    with _initialize_lock:
        if resolved_path in _initialized_paths:
            return

        with _database(resolved_path) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS student_lists (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    source_path TEXT NOT NULL DEFAULT '',
                    source_hash TEXT NOT NULL DEFAULT '',
                    uploaded_at TEXT NOT NULL,
                    deleted_at TEXT
                );

                CREATE TABLE IF NOT EXISTS students (
                    id TEXT PRIMARY KEY,
                    list_id TEXT NOT NULL,
                    certificate_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    original_name TEXT NOT NULL DEFAULT '',
                    email TEXT NOT NULL,
                    course TEXT NOT NULL DEFAULT '',
                    certificate_details TEXT NOT NULL DEFAULT '{}',
                    email_status TEXT NOT NULL DEFAULT 'Pending',
                    last_error TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    source_row INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    UNIQUE(list_id, certificate_id)
                );

                CREATE TABLE IF NOT EXISTS app_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS email_templates (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    subject TEXT NOT NULL,
                    body TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS email_jobs (
                    id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    list_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    resend_sent INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    error TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS email_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT,
                    student_id TEXT,
                    student_name TEXT NOT NULL,
                    student_email TEXT NOT NULL,
                    certificate_id TEXT NOT NULL,
                    list_id TEXT NOT NULL DEFAULT '',
                    list_name TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    attempted_at TEXT NOT NULL,
                    completed_at TEXT,
                    error TEXT NOT NULL DEFAULT '',
                    original_name TEXT NOT NULL DEFAULT '',
                    course_name TEXT NOT NULL DEFAULT '',
                    event_name TEXT NOT NULL DEFAULT '',
                    pdf_filename TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS email_job_items (
                    job_id TEXT NOT NULL,
                    student_id TEXT NOT NULL,
                    student_name TEXT NOT NULL DEFAULT '',
                    student_email TEXT NOT NULL DEFAULT '',
                    certificate_id TEXT NOT NULL DEFAULT '',
                    list_id TEXT NOT NULL DEFAULT '',
                    list_name TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'Pending',
                    history_id INTEGER,
                    error TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (job_id, student_id),
                    FOREIGN KEY (job_id) REFERENCES email_jobs(id)
                );

                CREATE INDEX IF NOT EXISTS email_history_recent
                    ON email_history(id DESC);
                CREATE INDEX IF NOT EXISTS email_job_items_status
                    ON email_job_items(job_id, status);
                """
            )

            student_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(students)"
                ).fetchall()
            }
            legacy_list_id = ""
            legacy_filename = ""
            if "list_id" not in student_columns:
                count = connection.execute(
                    "SELECT COUNT(*) AS count FROM students"
                ).fetchone()["count"]
                filename_row = connection.execute(
                    "SELECT value FROM app_metadata "
                    "WHERE key = 'upload_filename'"
                ).fetchone()
                legacy_filename = (
                    filename_row["value"] if filename_row else "Legacy roster"
                )
                legacy_list_id = (
                    "legacy-list" if count or filename_row else ""
                )
                if legacy_list_id:
                    uploaded_at_row = connection.execute(
                        "SELECT MAX(updated_at) AS uploaded_at FROM students"
                    ).fetchone()
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO student_lists
                            (id, filename, uploaded_at)
                        VALUES (?, ?, ?)
                        """,
                        (
                            legacy_list_id,
                            legacy_filename,
                            uploaded_at_row["uploaded_at"] or _now(),
                        ),
                    )
                connection.execute(
                    """
                    CREATE TABLE students_migrated (
                        id TEXT PRIMARY KEY,
                        list_id TEXT NOT NULL,
                        certificate_id TEXT NOT NULL,
                        name TEXT NOT NULL,
                        original_name TEXT NOT NULL DEFAULT '',
                        email TEXT NOT NULL,
                        course TEXT NOT NULL DEFAULT '',
                        certificate_details TEXT NOT NULL DEFAULT '{}',
                        email_status TEXT NOT NULL DEFAULT 'Pending',
                        last_error TEXT NOT NULL DEFAULT '',
                        updated_at TEXT NOT NULL,
                        source_row INTEGER NOT NULL DEFAULT 0,
                        is_active INTEGER NOT NULL DEFAULT 1,
                        UNIQUE(list_id, certificate_id)
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT INTO students_migrated
                        (id, list_id, certificate_id, name, original_name,
                         email, course, certificate_details, email_status,
                         last_error, updated_at, source_row, is_active)
                    SELECT id, ?, certificate_id, name, name, email, course, '{}',
                           email_status, last_error, updated_at, 0,
                           CASE WHEN email_status = 'Sent' THEN 0 ELSE 1 END
                    FROM students
                    """,
                    (legacy_list_id,),
                )
                connection.execute("DROP TABLE students")
                connection.execute(
                    "ALTER TABLE students_migrated RENAME TO students"
                )
                if legacy_list_id:
                    connection.execute(
                        """
                        INSERT INTO app_metadata (key, value)
                        VALUES ('active_list_id', ?)
                        ON CONFLICT(key) DO UPDATE SET value = excluded.value
                        """,
                        (legacy_list_id,),
                    )
            elif "certificate_details" not in student_columns:
                connection.execute(
                    "ALTER TABLE students ADD COLUMN certificate_details "
                    "TEXT NOT NULL DEFAULT '{}'"
                )

            student_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(students)"
                ).fetchall()
            }
            for column, definition in (
                ("original_name", "TEXT NOT NULL DEFAULT ''"),
                ("source_row", "INTEGER NOT NULL DEFAULT 0"),
                ("is_active", "INTEGER NOT NULL DEFAULT 1"),
            ):
                if column not in student_columns:
                    connection.execute(
                        f"ALTER TABLE students ADD COLUMN {column} {definition}"
                    )
            connection.execute(
                "UPDATE students SET original_name = name "
                "WHERE original_name = ''"
            )
            list_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(student_lists)"
                ).fetchall()
            }
            if "deleted_at" not in list_columns:
                connection.execute(
                    "ALTER TABLE student_lists ADD COLUMN deleted_at TEXT"
                )
            if "source_hash" not in list_columns:
                connection.execute(
                    "ALTER TABLE student_lists ADD COLUMN "
                    "source_hash TEXT NOT NULL DEFAULT ''"
                )
            for source in connection.execute(
                """
                SELECT id, source_path FROM student_lists
                WHERE source_hash = '' AND source_path != ''
                """
            ).fetchall():
                source_path = Path(source["source_path"])
                if not source_path.is_file():
                    continue
                digest = hashlib.sha256()
                try:
                    with source_path.open("rb") as workbook_file:
                        for chunk in iter(
                            lambda: workbook_file.read(1024 * 1024),
                            b"",
                        ):
                            digest.update(chunk)
                except OSError:
                    logger.exception(
                        "Could not fingerprint student workbook %s",
                        source_path,
                    )
                    continue
                connection.execute(
                    "UPDATE student_lists SET source_hash = ? WHERE id = ?",
                    (digest.hexdigest(), source["id"]),
                )

            connection.execute(
                "CREATE INDEX IF NOT EXISTS students_by_list "
                "ON students(list_id, certificate_id)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS student_lists_by_source_hash "
                "ON student_lists(source_hash, deleted_at)"
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS certificates (
                    id TEXT PRIMARY KEY,
                    student_id TEXT NOT NULL UNIQUE,
                    certificate_id TEXT NOT NULL,
                    course TEXT NOT NULL DEFAULT '',
                    certificate_details TEXT NOT NULL DEFAULT '{}',
                    generation_status TEXT NOT NULL DEFAULT 'Not generated',
                    generated_pdf TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY(student_id) REFERENCES students(id)
                )
                """
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO certificates
                    (id, student_id, certificate_id, course,
                     certificate_details, generation_status, updated_at)
                SELECT lower(hex(randomblob(16))), id, certificate_id, course,
                       certificate_details, 'Not generated', updated_at
                FROM students
                """
            )
            if not _metadata_value(
                connection,
                "student_records_remain_after_send_v1",
            ):
                connection.execute(
                    """
                    UPDATE students SET is_active = 1
                    WHERE email_status = 'Sent'
                    """
                )
                _set_metadata(
                    connection,
                    "student_records_remain_after_send_v1",
                    "1",
                )

            for table, columns in (
                (
                    "email_jobs",
                    {"list_id": "TEXT NOT NULL DEFAULT ''"},
                ),
                (
                    "email_history",
                    {
                        "list_id": "TEXT NOT NULL DEFAULT ''",
                        "list_name": "TEXT NOT NULL DEFAULT ''",
                        "original_name": "TEXT NOT NULL DEFAULT ''",
                        "course_name": "TEXT NOT NULL DEFAULT ''",
                        "event_name": "TEXT NOT NULL DEFAULT ''",
                        "pdf_filename": "TEXT NOT NULL DEFAULT ''",
                    },
                ),
                (
                    "email_job_items",
                    {
                        "list_id": "TEXT NOT NULL DEFAULT ''",
                        "list_name": "TEXT NOT NULL DEFAULT ''",
                    },
                ),
            ):
                existing_columns = {
                    row["name"]
                    for row in connection.execute(
                        f"PRAGMA table_info({table})"
                    ).fetchall()
                }
                for column, definition in columns.items():
                    if column not in existing_columns:
                        connection.execute(
                            f"ALTER TABLE {table} "
                            f"ADD COLUMN {column} {definition}"
                        )

            if legacy_list_id:
                connection.execute(
                    """
                    UPDATE email_jobs SET list_id = ?
                    WHERE list_id = ''
                    """,
                    (legacy_list_id,),
                )
                connection.execute(
                    """
                    UPDATE email_history
                    SET list_id = ?, list_name = ?
                    WHERE list_id = ''
                    """,
                    (legacy_list_id, legacy_filename),
                )
                connection.execute(
                    """
                    UPDATE email_job_items
                    SET list_id = ?, list_name = ?
                    WHERE list_id = ''
                    """,
                    (legacy_list_id, legacy_filename),
                )

            connection.execute(
                """
                UPDATE email_history
                SET original_name = COALESCE(
                        (SELECT original_name FROM students
                         WHERE students.id = email_history.student_id), ''
                    ),
                    course_name = COALESCE(
                        (SELECT course FROM students
                         WHERE students.id = email_history.student_id), ''
                    ),
                    event_name = COALESCE(
                        (SELECT json_extract(certificate_details, '$.event_name')
                         FROM students
                         WHERE students.id = email_history.student_id), ''
                    )
                WHERE original_name = '' AND course_name = ''
                      AND event_name = ''
                """
            )

            item_columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(email_job_items)"
                ).fetchall()
            }
            for column, definition in (
                ("student_name", "TEXT NOT NULL DEFAULT ''"),
                ("student_email", "TEXT NOT NULL DEFAULT ''"),
                ("certificate_id", "TEXT NOT NULL DEFAULT ''"),
            ):
                if column not in item_columns:
                    connection.execute(
                        f"ALTER TABLE email_job_items ADD COLUMN {column} {definition}"
                    )
            connection.execute(
                """
                INSERT OR IGNORE INTO email_templates
                    (id, subject, body, updated_at)
                VALUES (1, ?, ?, ?)
                """,
                (DEFAULT_EMAIL_SUBJECT, DEFAULT_EMAIL_BODY, _now()),
            )

            active_jobs = connection.execute(
                """
                SELECT id FROM email_jobs
                WHERE status IN ('queued', 'processing')
                """
            ).fetchall()
            for job in active_jobs:
                message = (
                    "Sending was interrupted by a backend restart. "
                    "Retry failed recipients."
                )
                connection.execute(
                    """
                    UPDATE email_history
                    SET status = 'Failed', completed_at = ?, error = ?
                    WHERE job_id = ? AND status = 'Processing'
                    """,
                    (_now(), message, job["id"]),
                )
                connection.execute(
                    """
                    UPDATE email_job_items
                    SET status = 'Failed', error = ?
                    WHERE job_id = ? AND status IN ('Pending', 'Processing')
                    """,
                    (message, job["id"]),
                )
                connection.execute(
                    """
                    INSERT INTO email_history
                        (job_id, student_id, student_name, student_email,
                         certificate_id, status, attempted_at, completed_at, error)
                    SELECT items.job_id, items.student_id, items.student_name,
                           items.student_email, items.certificate_id,
                           'Failed', ?, ?, ?
                    FROM email_job_items AS items
                    WHERE items.job_id = ? AND items.history_id IS NULL
                    """,
                    (_now(), _now(), message, job["id"]),
                )
                connection.execute(
                    """
                    UPDATE students
                    SET email_status = 'Failed', last_error = ?, updated_at = ?
                    WHERE id IN (
                        SELECT student_id FROM email_job_items
                        WHERE job_id = ?
                    ) AND email_status = 'Processing'
                    """,
                    (message, _now(), job["id"]),
                )
                connection.execute(
                    """
                    UPDATE email_jobs
                    SET status = 'failed', updated_at = ?, error = ?
                    WHERE id = ?
                    """,
                    (_now(), message, job["id"]),
                )

        _initialized_paths.add(resolved_path)


def _clean_certificate_details(details):
    if details is None:
        return {}
    if not isinstance(details, dict):
        raise DistributionError("Certificate details must be an object.")

    cleaned = {}
    for key, value in details.items():
        if key not in _CERTIFICATE_DETAIL_KEYS:
            raise DistributionError(f"Unsupported certificate field: {key}.")
        if not isinstance(value, str):
            raise DistributionError(f"{key.replace('_', ' ').title()} must be text.")
        value = value.strip()
        if len(value) > 500:
            raise DistributionError(f"{key.replace('_', ' ').title()} is too long.")
        cleaned[key] = value
    return cleaned


def _student_dict(row):
    row_keys = set(row.keys())
    certificate_details_value = (
        row["record_certificate_details"]
        if "record_certificate_details" in row_keys
        else row["certificate_details"]
    )
    try:
        certificate_details = json.loads(certificate_details_value or "{}")
    except (json.JSONDecodeError, TypeError):
        logger.exception("Could not decode certificate details for student %s", row["id"])
        certificate_details = {}
    if not isinstance(certificate_details, dict):
        certificate_details = {}

    result = {
        "id": row["id"],
        "list_id": row["list_id"],
        "certificate_id": (
            row["record_certificate_id"]
            if "record_certificate_id" in row_keys
            else row["certificate_id"]
        ),
        "name": row["name"],
        "original_name": row["original_name"],
        "email": row["email"],
        "course": (
            row["record_course"]
            if "record_course" in row_keys
            else row["course"]
        ),
        "certificate_details": certificate_details,
        "event_name": certificate_details.get("event_name", ""),
        "email_status": row["email_status"],
        "last_error": row["last_error"],
        "updated_at": row["updated_at"],
        "is_active": bool(row["is_active"]),
    }
    if "list_filename" in row_keys:
        result["list_filename"] = row["list_filename"] or ""
    if "certificate_record_id" in row_keys:
        result.update(
            certificate_record_id=row["certificate_record_id"],
            certificate_status=row["generation_status"],
            certificate_pdf=row["generated_pdf"],
        )
    return result


def _metadata_value(connection, key):
    row = connection.execute(
        "SELECT value FROM app_metadata WHERE key = ?",
        (key,),
    ).fetchone()
    return row["value"] if row else ""


def _set_metadata(connection, key, value):
    connection.execute(
        """
        INSERT INTO app_metadata (key, value)
        VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )


def _active_list_id(connection):
    active_id = _metadata_value(connection, "active_list_id")
    if active_id and connection.execute(
        "SELECT 1 FROM student_lists WHERE id = ? AND deleted_at IS NULL",
        (active_id,),
    ).fetchone():
        return active_id
    row = connection.execute(
        """
        SELECT id FROM student_lists
        WHERE deleted_at IS NULL
        ORDER BY uploaded_at DESC, rowid DESC LIMIT 1
        """
    ).fetchone()
    return row["id"] if row else ""


def _student_list_dict(row):
    row_keys = set(row.keys())
    return {
        "id": row["id"],
        "filename": row["filename"],
        "uploaded_at": row["uploaded_at"],
        "student_count": row["student_count"],
        "remaining_count": row["remaining_count"],
        "sent_count": row["sent_count"],
        "pending_count": row["pending_count"],
        "failed_count": row["failed_count"],
        "skipped_count": row["skipped_count"] if "skipped_count" in row_keys else 0,
        "generated_count": row["generated_count"] if "generated_count" in row_keys else 0,
    }


def get_student_lists(database_path=DATABASE_PATH):
    initialize_database(database_path)
    with _database(database_path) as connection:
        rows = connection.execute(
            """
            SELECT lists.id, lists.filename, lists.uploaded_at,
                   COUNT(students.id) AS student_count,
                   COALESCE(SUM(students.is_active = 1
                                AND students.email_status != 'Sent'), 0)
                       AS remaining_count,
                   COALESCE(SUM(students.email_status = 'Sent'), 0)
                       AS sent_count,
                   COALESCE(SUM(students.is_active = 1
                                AND students.email_status = 'Pending'), 0)
                       AS pending_count,
                   COALESCE(SUM(students.is_active = 1
                                AND students.email_status = 'Failed'), 0)
                       AS failed_count,
                   COALESCE(SUM(students.is_active = 1
                                AND students.email_status = 'Skipped'), 0)
                       AS skipped_count,
                   COALESCE(SUM(students.is_active = 1
                                AND certificates.generation_status = 'Generated'), 0)
                       AS generated_count
            FROM student_lists AS lists
            LEFT JOIN students ON students.list_id = lists.id
            LEFT JOIN certificates ON certificates.student_id = students.id
            WHERE lists.deleted_at IS NULL
            GROUP BY lists.id
            ORDER BY lists.uploaded_at DESC, lists.rowid DESC
            """
        ).fetchall()
        active_id = _active_list_id(connection)
    lists = [_student_list_dict(row) for row in rows]
    totals = {
        "batches": len(lists),
        "students": sum(item["student_count"] for item in lists),
        "remaining": sum(item["remaining_count"] for item in lists),
        "sent": sum(item["sent_count"] for item in lists),
        "pending": sum(item["pending_count"] for item in lists),
        "failed": sum(item["failed_count"] for item in lists),
        "skipped": sum(item["skipped_count"] for item in lists),
        "generated": sum(item["generated_count"] for item in lists),
    }
    return {
        "lists": lists,
        "active_list_id": active_id,
        "totals": totals,
    }


def get_students(
    database_path=DATABASE_PATH,
    list_id=None,
    include_inactive=False,
):
    if not isinstance(include_inactive, bool):
        raise DistributionError("The include-inactive option must be a boolean.")
    initialize_database(database_path)
    with _database(database_path) as connection:
        if isinstance(list_id, str) and list_id.strip().casefold() == "all":
            active_filter = "" if include_inactive else "AND students.is_active = 1"
            rows = connection.execute(
                f"""
                SELECT students.*,
                       student_lists.filename AS list_filename,
                       certificates.id AS certificate_record_id,
                       certificates.certificate_id AS record_certificate_id,
                       certificates.course AS record_course,
                       certificates.certificate_details
                           AS record_certificate_details,
                       certificates.generation_status,
                       certificates.generated_pdf
                FROM students
                INNER JOIN student_lists
                    ON student_lists.id = students.list_id
                   AND student_lists.deleted_at IS NULL
                LEFT JOIN certificates ON certificates.student_id = students.id
                WHERE 1 = 1 {active_filter}
                ORDER BY student_lists.uploaded_at DESC,
                         student_lists.rowid DESC,
                         certificates.certificate_id
                """
            ).fetchall()
            return {
                "students": [_student_dict(row) for row in rows],
                "filename": "All batches",
                "list_id": "all",
            }

        selected_list_id = list_id or _active_list_id(connection)
        if not selected_list_id:
            return {"students": [], "filename": "", "list_id": ""}

        list_row = connection.execute(
            """
            SELECT id, filename FROM student_lists
            WHERE id = ? AND deleted_at IS NULL
            """,
            (selected_list_id,),
        ).fetchone()
        if not list_row:
            raise DistributionError("Student list not found.", 404)

        active_filter = (
            ""
            if include_inactive
            else "AND students.is_active = 1"
        )
        rows = connection.execute(
            f"""
            SELECT students.*,
                   student_lists.filename AS list_filename,
                   certificates.id AS certificate_record_id,
                   certificates.certificate_id AS record_certificate_id,
                   certificates.course AS record_course,
                   certificates.certificate_details
                       AS record_certificate_details,
                   certificates.generation_status,
                   certificates.generated_pdf
            FROM students
            INNER JOIN student_lists
                ON student_lists.id = students.list_id
            LEFT JOIN certificates ON certificates.student_id = students.id
            WHERE students.list_id = ? {active_filter}
            ORDER BY certificates.certificate_id
            """,
            (selected_list_id,),
        ).fetchall()
    return {
        "students": [_student_dict(row) for row in rows],
        "filename": list_row["filename"],
        "list_id": selected_list_id,
    }


def get_students_by_ids(
    student_ids,
    database_path=DATABASE_PATH,
    include_inactive=False,
):
    if not isinstance(student_ids, list) or not student_ids:
        raise DistributionError("Select at least one student.")
    unique_ids = list(dict.fromkeys(student_ids))
    if any(not isinstance(item, str) or not item for item in unique_ids):
        raise DistributionError("Invalid student selection.")
    initialize_database(database_path)
    placeholders = ",".join("?" for _ in unique_ids)
    active_filter = "" if include_inactive else "AND students.is_active = 1"
    with _database(database_path) as connection:
        rows = connection.execute(
            f"""
            SELECT students.*,
                   student_lists.filename AS list_filename,
                   certificates.id AS certificate_record_id,
                   certificates.certificate_id AS record_certificate_id,
                   certificates.course AS record_course,
                   certificates.certificate_details
                       AS record_certificate_details,
                   certificates.generation_status,
                   certificates.generated_pdf
            FROM students
            INNER JOIN student_lists
                ON student_lists.id = students.list_id
               AND student_lists.deleted_at IS NULL
            LEFT JOIN certificates ON certificates.student_id = students.id
            WHERE students.id IN ({placeholders}) {active_filter}
            """,
            tuple(unique_ids),
        ).fetchall()
    by_id = {row["id"]: _student_dict(row) for row in rows}
    if len(by_id) != len(unique_ids):
        raise DistributionError(
            "One or more selected students are no longer available."
        )
    return [by_id[student_id] for student_id in unique_ids]


def mark_certificate_generated(
    student_id,
    list_id,
    generated_pdf,
    database_path=DATABASE_PATH,
):
    initialize_database(database_path)
    with _database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        student = connection.execute(
            """
            SELECT id FROM students
            WHERE id = ? AND list_id = ? AND is_active = 1
            """,
            (student_id, list_id),
        ).fetchone()
        if not student:
            raise DistributionError("Student not found in this list.", 404)
        cursor = connection.execute(
            """
            UPDATE certificates
            SET generation_status = 'Generated', generated_pdf = ?,
                updated_at = ?
            WHERE student_id = ?
            """,
            (generated_pdf, _now(), student_id),
        )
        if cursor.rowcount != 1:
            raise DistributionError("Certificate record not found.", 404)


def get_student_list_source_path(list_id, database_path=DATABASE_PATH):
    initialize_database(database_path)
    with _database(database_path) as connection:
        row = connection.execute(
            """
            SELECT source_path FROM student_lists
            WHERE id = ? AND deleted_at IS NULL
            """,
            (list_id,),
        ).fetchone()
    if not row:
        raise DistributionError("Student list not found.", 404)
    return row["source_path"]


def set_active_student_list(list_id, database_path=DATABASE_PATH):
    initialize_database(database_path)
    with _database(database_path) as connection:
        if not connection.execute(
            "SELECT 1 FROM student_lists WHERE id = ? AND deleted_at IS NULL",
            (list_id,),
        ).fetchone():
            raise DistributionError("Student list not found.", 404)
        _set_metadata(connection, "active_list_id", list_id)
        filename = connection.execute(
            """
            SELECT filename FROM student_lists
            WHERE id = ? AND deleted_at IS NULL
            """,
            (list_id,),
        ).fetchone()["filename"]
        _set_metadata(connection, "upload_filename", filename)
    return get_students(database_path, list_id)


def create_student_list(
    students,
    filename,
    source_path="",
    database_path=DATABASE_PATH,
    list_id=None,
    source_hash="",
):
    initialize_database(database_path)
    if not isinstance(students, list):
        raise DistributionError("Student records must be a list.")
    if not isinstance(filename, str) or not filename.strip():
        raise DistributionError("A workbook filename is required.")

    list_id = list_id or uuid.uuid4().hex
    now = _now()
    reused_list_id = ""
    with _database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing = None
        if source_hash:
            existing = connection.execute(
                """
                SELECT id, filename FROM student_lists
                WHERE source_hash = ? AND deleted_at IS NULL
                ORDER BY uploaded_at DESC LIMIT 1
                """,
                (source_hash,),
            ).fetchone()
        if existing:
            reused_list_id = existing["id"]
            list_id = reused_list_id
            filename = existing["filename"]
            _set_metadata(connection, "active_list_id", list_id)
            _set_metadata(connection, "upload_filename", filename)
        else:
            connection.execute(
                """
                INSERT INTO student_lists
                    (id, filename, source_path, source_hash, uploaded_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    list_id,
                    filename.strip(),
                    str(source_path or ""),
                    source_hash,
                    now,
                ),
            )
            for index, student in enumerate(students, start=1):
                if not isinstance(student, dict):
                    raise DistributionError("Invalid student record.")
                name = str(student.get("name", "")).strip()
                original_name = str(
                    student.get("original_name", student.get("name", ""))
                )
                email = str(student.get("email", "")).strip()
                course = str(student.get("course", "")).strip()
                validation_error = str(student.get("validation_error", "")).strip()
                if not name and not validation_error:
                    validation_error = "Student name is required."
                if not email and not validation_error:
                    validation_error = "Student email address is required."
                details = _clean_certificate_details(
                    student.get("certificate_details", {})
                )
                for key in _CERTIFICATE_DETAIL_KEYS:
                    if key in student and key not in details:
                        details.update(
                            _clean_certificate_details({key: student[key]})
                        )
                student_id = uuid.uuid4().hex
                certificate_id = f"{list_id[:8].upper()}-{index:04d}"
                student_updated_at = _now()
                connection.execute(
                    """
                    INSERT INTO students
                        (id, list_id, certificate_id, name, original_name,
                         email, course, certificate_details, email_status,
                         last_error, updated_at, source_row, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                    """,
                    (
                        student_id,
                        list_id,
                        certificate_id,
                        name,
                        original_name,
                        email,
                        course,
                        json.dumps(details, ensure_ascii=False),
                        "Skipped" if validation_error else "Pending",
                        validation_error,
                        student_updated_at,
                        int(student.get("source_row", 0) or 0),
                    )
                )
                connection.execute(
                    """
                    INSERT INTO certificates
                        (id, student_id, certificate_id, course,
                         certificate_details, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        uuid.uuid4().hex,
                        student_id,
                        certificate_id,
                        course,
                        json.dumps(details, ensure_ascii=False),
                        student_updated_at,
                    ),
                )
            _set_metadata(connection, "active_list_id", list_id)
            _set_metadata(connection, "upload_filename", filename.strip())

    return {
        "list": next(
            item
            for item in get_student_lists(database_path)["lists"]
            if item["id"] == list_id
        ),
        **get_students(database_path, list_id),
        "reused_existing": bool(reused_list_id),
    }


def _ensure_list_is_idle(connection, list_id):
    active = connection.execute(
        """
        SELECT id FROM email_jobs
        WHERE list_id = ? AND status IN ('queued', 'processing')
        LIMIT 1
        """,
        (list_id,),
    ).fetchone()
    if active:
        raise DistributionError(
            "This student list cannot be changed while email sending is active.",
            409,
        )


def update_student(student_id, list_id, updates, database_path=DATABASE_PATH):
    if not isinstance(updates, dict):
        raise DistributionError("Student updates must be an object.")

    allowed = {"name", "email", "course", "certificate_details"}
    if set(updates) - allowed:
        raise DistributionError("Unsupported student update field.")

    initialize_database(database_path)
    with _database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _ensure_list_is_idle(connection, list_id)
        row = connection.execute(
            """
            SELECT * FROM students
            WHERE id = ? AND list_id = ? AND is_active = 1
            """,
            (student_id, list_id),
        ).fetchone()
        if not row:
            raise DistributionError("Student not found in this list.", 404)

        name = updates.get("name", row["name"])
        email = updates.get("email", row["email"])
        course = updates.get("course", row["course"])
        for field, value in (("name", name), ("email", email), ("course", course)):
            if not isinstance(value, str) or len(value.strip()) > 500:
                raise DistributionError(f"Invalid student {field}.")
        name = name.strip()
        email = email.strip()
        course = course.strip()
        if not name:
            raise DistributionError("Student name cannot be empty.")
        if not _EMAIL_PATTERN.fullmatch(email):
            raise DistributionError("Student email address is invalid.")
        if email.casefold() != row["email"].casefold():
            duplicate = connection.execute(
                """
                SELECT 1 FROM students
                WHERE list_id = ? AND is_active = 1
                  AND id != ? AND lower(email) = lower(?)
                LIMIT 1
                """,
                (list_id, student_id, email),
            ).fetchone()
            if duplicate:
                raise DistributionError(
                    "Another active student in this batch already uses this email address.",
                    409,
                )

        details = json.loads(row["certificate_details"] or "{}")
        detail_updates = _clean_certificate_details(
            updates.get("certificate_details", {})
        )
        details.update(detail_updates)
        identity_changed = name != row["name"] or email != row["email"]
        certificate_changed = (
            name != row["name"]
            or course != row["course"]
            or details != json.loads(row["certificate_details"] or "{}")
        )
        status = (
            "Pending"
            if identity_changed or certificate_changed
            else row["email_status"]
        )
        last_error = (
            ""
            if identity_changed or certificate_changed
            else row["last_error"]
        )
        is_active = (
            1
            if identity_changed or certificate_changed
            else row["is_active"]
        )
        now = _now()
        connection.execute(
            """
            UPDATE students
            SET name = ?, email = ?, course = ?, certificate_details = ?,
                email_status = ?, last_error = ?, is_active = ?, updated_at = ?
            WHERE id = ? AND list_id = ?
            """,
            (
                name,
                email,
                course,
                json.dumps(details, ensure_ascii=False),
                status,
                last_error,
                is_active,
                now,
                student_id,
                list_id,
            ),
        )
        connection.execute(
            """
            UPDATE certificates
            SET course = ?, certificate_details = ?,
                generation_status = CASE WHEN ? THEN 'Not generated'
                                         ELSE generation_status END,
                generated_pdf = CASE WHEN ? THEN '' ELSE generated_pdf END,
                updated_at = ?
            WHERE student_id = ?
            """,
            (
                course,
                json.dumps(details, ensure_ascii=False),
                int(certificate_changed),
                int(certificate_changed),
                now,
                student_id,
            ),
        )
        updated = connection.execute(
            """
            SELECT students.*,
                   student_lists.filename AS list_filename,
                   certificates.id AS certificate_record_id,
                   certificates.certificate_id AS record_certificate_id,
                   certificates.course AS record_course,
                   certificates.certificate_details
                       AS record_certificate_details,
                   certificates.generation_status,
                   certificates.generated_pdf
            FROM students
            INNER JOIN student_lists ON student_lists.id = students.list_id
            LEFT JOIN certificates ON certificates.student_id = students.id
            WHERE students.id = ? AND students.list_id = ?
            """,
            (student_id, list_id),
        ).fetchone()
    return _student_dict(updated)


def update_student_list_details(
    list_id,
    fields,
    student_ids=None,
    apply_to_all=False,
    database_path=DATABASE_PATH,
):
    if not isinstance(apply_to_all, bool):
        raise DistributionError("The all-students option must be a boolean.")
    if not isinstance(fields, dict) or not fields:
        raise DistributionError("Enter at least one certificate detail.")
    if "name" in fields or "email" in fields:
        raise DistributionError("Group edits cannot change student identity.")
    allowed = _CERTIFICATE_DETAIL_KEYS | {"course"}
    if set(fields) - allowed:
        raise DistributionError("Unsupported certificate detail field.")
    cleaned_details = _clean_certificate_details(
        {key: value for key, value in fields.items() if key != "course"}
    )
    if "course" in fields:
        course = fields["course"]
        if not isinstance(course, str) or len(course.strip()) > 500:
            raise DistributionError("Course name is invalid.")
        fields = {**fields, "course": course.strip()}
    if not apply_to_all and (
        not isinstance(student_ids, list) or not student_ids
    ):
        raise DistributionError("Select students or choose all students in this list.")
    if not apply_to_all and any(
        not isinstance(student_id, str) or not student_id
        for student_id in student_ids
    ):
        raise DistributionError("Invalid student selection.")
    if apply_to_all and student_ids:
        raise DistributionError("Choose either selected students or all students.")

    initialize_database(database_path)
    with _database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _ensure_list_is_idle(connection, list_id)
        list_exists = connection.execute(
            "SELECT 1 FROM student_lists WHERE id = ? AND deleted_at IS NULL",
            (list_id,),
        ).fetchone()
        if not list_exists:
            raise DistributionError("Student list not found.", 404)

        if apply_to_all:
            rows = connection.execute(
                """
                SELECT * FROM students
                WHERE list_id = ? AND is_active = 1
                """,
                (list_id,),
            ).fetchall()
        else:
            unique_ids = list(dict.fromkeys(student_ids))
            selected_ids = set(unique_ids)
            rows = [
                row
                for row in connection.execute(
                    """
                    SELECT * FROM students
                    WHERE list_id = ? AND is_active = 1
                    ORDER BY certificate_id
                    """,
                    (list_id,),
                ).fetchall()
                if row["id"] in selected_ids
            ]
            if len(rows) != len(unique_ids):
                raise DistributionError(
                    "One or more selected students are not in this list."
                )
        if not rows:
            raise DistributionError("There are no students to update.")

        now = _now()
        for row in rows:
            details = json.loads(row["certificate_details"] or "{}")
            details.update(cleaned_details)
            course = fields.get("course", row["course"])
            certificate_changed = (
                course != row["course"]
                or details != json.loads(row["certificate_details"] or "{}")
            )
            connection.execute(
                """
                UPDATE students
                SET course = ?, certificate_details = ?,
                    email_status = CASE WHEN ? THEN 'Pending'
                                        ELSE email_status END,
                    last_error = CASE WHEN ? THEN '' ELSE last_error END,
                    is_active = CASE WHEN ? THEN 1 ELSE is_active END,
                    updated_at = ?
                WHERE id = ? AND list_id = ?
                """,
                (
                    course,
                    json.dumps(details, ensure_ascii=False),
                    int(certificate_changed),
                    int(certificate_changed),
                    int(certificate_changed),
                    now,
                    row["id"],
                    list_id,
                ),
            )
            connection.execute(
                """
                UPDATE certificates
                SET course = ?, certificate_details = ?,
                    generation_status = CASE WHEN ? THEN 'Not generated'
                                             ELSE generation_status END,
                    generated_pdf = CASE WHEN ? THEN '' ELSE generated_pdf END,
                    updated_at = ?
                WHERE student_id = ?
                """,
                (
                    course,
                    json.dumps(details, ensure_ascii=False),
                    int(certificate_changed),
                    int(certificate_changed),
                    now,
                    row["id"],
                ),
            )
    return get_students(database_path, list_id)


def remove_students(list_id, student_ids, database_path=DATABASE_PATH):
    if not isinstance(student_ids, list) or not student_ids:
        raise DistributionError("Select at least one student to remove.")
    if any(not isinstance(student_id, str) or not student_id for student_id in student_ids):
        raise DistributionError("Invalid student selection.")

    initialize_database(database_path)
    with _database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _ensure_list_is_idle(connection, list_id)
        if not connection.execute(
            "SELECT 1 FROM student_lists WHERE id = ? AND deleted_at IS NULL",
            (list_id,),
        ).fetchone():
            raise DistributionError("Student list not found.", 404)

        unique_ids = list(dict.fromkeys(student_ids))
        placeholders = ",".join("?" for _ in unique_ids)
        rows = connection.execute(
            f"""
            SELECT id FROM students
            WHERE list_id = ? AND is_active = 1
              AND id IN ({placeholders})
            """,
            (list_id, *unique_ids),
        ).fetchall()
        if len(rows) != len(unique_ids):
            raise DistributionError(
                "One or more selected students are no longer active."
            )
        connection.execute(
            f"""
            UPDATE students
            SET is_active = 0, updated_at = ?
            WHERE list_id = ? AND is_active = 1
              AND id IN ({placeholders})
            """,
            (_now(), list_id, *unique_ids),
        )
    return get_students(database_path, list_id)


def delete_student_list(list_id, database_path=DATABASE_PATH):
    initialize_database(database_path)
    with _database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        _ensure_list_is_idle(connection, list_id)
        list_row = connection.execute(
            """
            SELECT * FROM student_lists
            WHERE id = ? AND deleted_at IS NULL
            """,
            (list_id,),
        ).fetchone()
        if not list_row:
            raise DistributionError("Student list not found.", 404)

        was_active = _metadata_value(connection, "active_list_id") == list_id
        now = _now()
        connection.execute(
            """
            UPDATE students SET is_active = 0, updated_at = ?
            WHERE list_id = ?
            """,
            (now, list_id),
        )
        connection.execute(
            "UPDATE student_lists SET deleted_at = ? WHERE id = ?",
            (now, list_id),
        )
        next_active = _active_list_id(connection) if was_active else _metadata_value(
            connection, "active_list_id"
        )
        if was_active:
            _set_metadata(connection, "active_list_id", next_active)
            next_filename = ""
            if next_active:
                next_filename = connection.execute(
                    """
                    SELECT filename FROM student_lists
                    WHERE id = ? AND deleted_at IS NULL
                    """,
                    (next_active,),
                ).fetchone()["filename"]
            if next_filename:
                _set_metadata(connection, "upload_filename", next_filename)
            else:
                connection.execute(
                    "DELETE FROM app_metadata WHERE key = 'upload_filename'"
                )
    return {
        "source_path": list_row["source_path"],
        "active_list_id": next_active,
    }


def get_email_template(database_path=DATABASE_PATH):
    initialize_database(database_path)
    with _database(database_path) as connection:
        row = connection.execute(
            "SELECT subject, body, updated_at FROM email_templates WHERE id = 1"
        ).fetchone()
    return dict(row)


def save_email_template(subject, body, database_path=DATABASE_PATH):
    if not isinstance(subject, str) or not subject.strip():
        raise DistributionError("Email subject cannot be empty.")
    if len(subject) > 200 or "\r" in subject or "\n" in subject:
        raise DistributionError("Email subject must be under 200 characters and on one line.")
    if not isinstance(body, str) or not body.strip():
        raise DistributionError("Email body cannot be empty.")
    if len(body) > 10000:
        raise DistributionError("Email body must be under 10,000 characters.")

    initialize_database(database_path)
    with _database(database_path) as connection:
        connection.execute(
            """
            UPDATE email_templates
            SET subject = ?, body = ?, updated_at = ?
            WHERE id = 1
            """,
            (subject.strip(), body.strip(), _now()),
        )
    return get_email_template(database_path)


def get_email_history(limit=100, database_path=DATABASE_PATH, list_id=None):
    initialize_database(database_path)
    limit = max(1, min(int(limit), 500))
    with _database(database_path) as connection:
        if list_id:
            rows = connection.execute(
                """
                SELECT email_history.id, email_history.student_id,
                       email_history.student_name, email_history.original_name,
                       email_history.student_email, email_history.certificate_id,
                       email_history.course_name, email_history.event_name,
                       email_history.pdf_filename, email_history.list_id,
                       email_history.list_name, email_history.status,
                       email_history.attempted_at, email_history.completed_at,
                       email_history.error,
                       students.id AS current_student_id,
                       students.email_status AS current_email_status
                FROM email_history
                LEFT JOIN students ON students.id = email_history.student_id
                WHERE email_history.list_id = ?
                ORDER BY email_history.id DESC
                LIMIT ?
                """,
                (list_id, limit),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT email_history.id, email_history.student_id,
                       email_history.student_name, email_history.original_name,
                       email_history.student_email, email_history.certificate_id,
                       email_history.course_name, email_history.event_name,
                       email_history.pdf_filename, email_history.list_id,
                       email_history.list_name, email_history.status,
                       email_history.attempted_at, email_history.completed_at,
                       email_history.error,
                       students.id AS current_student_id,
                       students.email_status AS current_email_status
                FROM email_history
                LEFT JOIN students ON students.id = email_history.student_id
                ORDER BY email_history.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
    return [dict(row) for row in rows]


def get_email_history_item(history_id, database_path=DATABASE_PATH):
    initialize_database(database_path)
    with _database(database_path) as connection:
        row = connection.execute(
            """
            SELECT id, student_id, student_name, original_name,
                   student_email, certificate_id, course_name, event_name,
                   pdf_filename, list_id, list_name, status, attempted_at,
                   completed_at, error
            FROM email_history
            WHERE id = ?
            """,
            (history_id,),
        ).fetchone()
    return dict(row) if row else None


def _job_summary(connection, job_id):
    job = connection.execute(
        "SELECT * FROM email_jobs WHERE id = ?", (job_id,)
    ).fetchone()
    if not job:
        return None

    counts = {
        row["status"]: row["count"]
        for row in connection.execute(
            """
            SELECT status, COUNT(*) AS count
            FROM email_job_items
            WHERE job_id = ?
            GROUP BY status
            """,
            (job_id,),
        ).fetchall()
    }
    total = sum(counts.values())
    sent = counts.get("Sent", 0)
    failed = counts.get("Failed", 0)
    skipped = counts.get("Skipped", 0)
    remaining = counts.get("Pending", 0) + counts.get("Processing", 0)
    completed = sent + failed + skipped
    progress = round((completed / total) * 100) if total else 100

    return {
        "id": job["id"],
        "mode": job["mode"],
        "list_id": job["list_id"],
        "status": job["status"],
        "total": total,
        "sent": sent,
        "failed": failed,
        "skipped": skipped,
        "remaining": remaining,
        "progress": progress,
        "error": job["error"],
        "created_at": job["created_at"],
        "updated_at": job["updated_at"],
    }


def get_email_job(job_id, database_path=DATABASE_PATH):
    initialize_database(database_path)
    with _database(database_path) as connection:
        return _job_summary(connection, job_id)


def create_email_job(
    mode,
    student_ids=None,
    resend_sent=False,
    database_path=DATABASE_PATH,
    list_id=None,
):
    initialize_database(database_path)
    if mode not in {"single", "selected", "all", "pending", "failed"}:
        raise DistributionError("Invalid sending mode.")
    if not isinstance(resend_sent, bool):
        raise DistributionError("The resend option must be a boolean.")

    with _database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        active = connection.execute(
            """
            SELECT id FROM email_jobs
            WHERE status IN ('queued', 'processing')
            LIMIT 1
            """
        ).fetchone()
        if active:
            raise DistributionError(
                "A certificate email job is already running.",
                409,
            )

        is_all_batches = (
            isinstance(list_id, str) and list_id.strip().casefold() == "all"
        )
        if is_all_batches and mode == "single":
            raise DistributionError(
                "Specify the student's batch for an individual send."
            )

        selected_list_id = (
            "all" if is_all_batches else (list_id or _active_list_id(connection))
        )
        list_row = None
        if not is_all_batches:
            list_row = connection.execute(
                """
                SELECT id, filename, deleted_at FROM student_lists
                WHERE id = ?
                """,
                (selected_list_id,),
            ).fetchone()
            if not list_row:
                raise DistributionError("Student list not found.", 404)
            if list_row["deleted_at"] and not (
                mode == "single" and resend_sent
            ):
                raise DistributionError("Student list not found.", 404)

        if mode in {"all", "pending", "failed"}:
            statuses = ("Failed",) if mode == "failed" else ("Pending", "Failed")
            placeholders = ",".join("?" for _ in statuses)
            if is_all_batches:
                rows = connection.execute(
                    f"""
                    SELECT students.*, student_lists.filename AS list_filename
                    FROM students
                    INNER JOIN student_lists
                        ON student_lists.id = students.list_id
                       AND student_lists.deleted_at IS NULL
                    WHERE students.is_active = 1
                      AND students.email_status IN ({placeholders})
                    ORDER BY student_lists.uploaded_at DESC,
                             students.certificate_id
                    """,
                    statuses,
                ).fetchall()
            else:
                rows = connection.execute(
                    f"""
                    SELECT students.*, student_lists.filename AS list_filename
                    FROM students
                    INNER JOIN student_lists
                        ON student_lists.id = students.list_id
                    WHERE students.list_id = ? AND students.is_active = 1
                      AND students.email_status IN ({placeholders})
                    ORDER BY students.certificate_id
                    """,
                    (selected_list_id, *statuses),
                ).fetchall()
        else:
            requested_ids = student_ids or []
            if not isinstance(requested_ids, list) or not requested_ids:
                raise DistributionError("Select at least one student.")
            if any(not isinstance(item, str) for item in requested_ids):
                raise DistributionError("Invalid student selection.")
            unique_ids = list(dict.fromkeys(requested_ids))
            selected_ids = set(unique_ids)
            allow_inactive = mode == "single" and resend_sent
            active_filter = "" if allow_inactive else "AND students.is_active = 1"
            if is_all_batches:
                placeholders = ",".join("?" for _ in unique_ids)
                rows = connection.execute(
                    f"""
                    SELECT students.*, student_lists.filename AS list_filename
                    FROM students
                    INNER JOIN student_lists
                        ON student_lists.id = students.list_id
                       AND student_lists.deleted_at IS NULL
                    WHERE students.id IN ({placeholders}) {active_filter}
                    ORDER BY student_lists.uploaded_at DESC,
                             students.certificate_id
                    """,
                    tuple(unique_ids),
                ).fetchall()
            else:
                rows = connection.execute(
                    f"""
                    SELECT students.*, student_lists.filename AS list_filename
                    FROM students
                    INNER JOIN student_lists
                        ON student_lists.id = students.list_id
                    WHERE students.list_id = ? {active_filter}
                    ORDER BY students.certificate_id
                    """,
                    (selected_list_id,),
                ).fetchall()
                rows = [row for row in rows if row["id"] in selected_ids]
            if len(rows) != len(unique_ids):
                if mode == "single" and not resend_sent:
                    prior_sent = connection.execute(
                        """
                        SELECT 1 FROM students
                        WHERE list_id = ? AND id = ?
                          AND email_status = 'Sent'
                        """,
                        (selected_list_id, unique_ids[0]),
                    ).fetchone()
                    if prior_sent:
                        raise DistributionError(
                            "This certificate was already sent. Confirm an explicit resend.",
                            409,
                        )
                raise DistributionError(
                    "One or more selected students are no longer in the roster."
                )

            if (
                mode == "single"
                and rows[0]["email_status"] == "Sent"
                and not resend_sent
            ):
                raise DistributionError(
                    "This certificate was already sent. Confirm an explicit resend.",
                    409,
                )
            if mode == "single" and rows[0]["email_status"] == "Skipped":
                raise DistributionError(
                    "Correct the student's name or email before retrying this certificate."
                )

        if not rows:
            raise DistributionError("There are no eligible recipients.")
        if mode == "single" and len(rows) != 1:
            raise DistributionError("An individual send requires one student.")

        now = _now()
        job_id = uuid.uuid4().hex
        connection.execute(
            """
            INSERT INTO email_jobs
                (id, mode, list_id, status, resend_sent, created_at, updated_at)
            VALUES (?, ?, ?, 'queued', ?, ?, ?)
            """,
            (
                job_id,
                mode,
                selected_list_id,
                int(resend_sent),
                now,
                now,
            ),
        )
        connection.executemany(
            """
            INSERT INTO email_job_items
                (job_id, student_id, student_name, student_email,
                 certificate_id, list_id, list_name, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'Pending')
            """,
            [
                (
                    job_id,
                    row["id"],
                    row["name"],
                    row["email"],
                    row["certificate_id"],
                    row["list_id"],
                    row["list_filename"],
                )
                for row in rows
            ],
        )
        connection.commit()

    return get_email_job(job_id, database_path)


def _certificate_course_name(student, settings):
    details = student.get("certificate_details", {})
    course_name = student.get("course") or settings.get("default_course", "Course")
    event_name = details.get("event_name", "")
    if event_name and event_name.casefold() != course_name.casefold():
        course_name = f"{course_name} — {event_name}" if course_name else event_name
    return course_name


def _render_email_text(value, student, settings):
    details = student.get("certificate_details", {})
    course_name = _certificate_course_name(student, settings)
    replacements = {
        "{{STUDENT_NAME}}": student.get("name", ""),
        "{{COURSE_NAME}}": course_name,
        "{{COLLEGE_NAME}}": (
            details.get("college_name") or settings.get("college_name", "")
        ),
    }
    for placeholder, replacement in replacements.items():
        value = value.replace(placeholder, str(replacement))
    return value


def _finish_item(
    connection,
    job_id,
    student,
    status,
    error="",
    history_id=None,
    preserve_student_status=False,
    pdf_filename="",
):
    now = _now()
    item = connection.execute(
        """
        SELECT list_id, list_name FROM email_job_items
        WHERE job_id = ? AND student_id = ?
        """,
        (job_id, student["id"]),
    ).fetchone()
    list_id = item["list_id"] if item else ""
    list_name = item["list_name"] if item else ""
    if history_id is not None:
        connection.execute(
            """
            UPDATE email_history
            SET status = ?, completed_at = ?, error = ?,
                pdf_filename = CASE WHEN ? != '' THEN ? ELSE pdf_filename END
            WHERE id = ?
            """,
            (status, now, error[:1000], pdf_filename, pdf_filename, history_id),
        )
    else:
        details = student.get("certificate_details", {})
        cursor = connection.execute(
            """
            INSERT INTO email_history
                (job_id, student_id, student_name, original_name,
                 student_email, certificate_id, course_name, event_name,
                 pdf_filename, list_id, list_name, status, attempted_at,
                 completed_at, error)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                student["id"],
                student["name"],
                student.get("original_name", student["name"]),
                student["email"],
                student["certificate_id"],
                student.get("course", ""),
                details.get("event_name", ""),
                pdf_filename,
                list_id,
                list_name,
                status,
                now,
                now,
                error[:1000],
            ),
        )
        history_id = cursor.lastrowid

    connection.execute(
        """
        UPDATE email_job_items
        SET status = ?, history_id = ?, error = ?
        WHERE job_id = ? AND student_id = ?
        """,
        (status, history_id, error[:1000], job_id, student["id"]),
    )
    if not preserve_student_status:
        connection.execute(
            """
            UPDATE students
            SET email_status = ?, last_error = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, error[:1000], now, student["id"]),
        )


def process_email_job(
    job_id,
    get_certificate_settings,
    database_path=DATABASE_PATH,
):
    initialize_database(database_path)
    with _database(database_path) as connection:
        connection.execute(
            """
            UPDATE email_jobs
            SET status = 'processing', updated_at = ?
            WHERE id = ? AND status = 'queued'
            """,
            (_now(), job_id),
        )

    try:
        settings, signatories = get_certificate_settings()
        email_template = get_email_template(database_path)
        with CertificateRenderer() as renderer:
            while True:
                with _database(database_path) as connection:
                    item = connection.execute(
                        """
                        SELECT items.student_id, items.student_name,
                               items.student_email,
                               items.certificate_id AS item_certificate_id,
                               items.list_id AS item_list_id,
                               items.list_name,
                               items.history_id, items.status AS item_status,
                               students.id, students.list_id, students.name,
                               students.original_name, students.email,
                               students.course, students.certificate_id,
                               students.certificate_details,
                               certificates.id AS certificate_record_id,
                               certificates.certificate_id
                                   AS record_certificate_id,
                               certificates.course AS record_course,
                               certificates.certificate_details
                                   AS record_certificate_details,
                               certificates.generation_status,
                               certificates.generated_pdf,
                               students.email_status, students.last_error,
                               students.updated_at, students.is_active
                        FROM email_job_items AS items
                        LEFT JOIN students ON students.id = items.student_id
                        LEFT JOIN certificates
                            ON certificates.student_id = students.id
                        WHERE items.job_id = ? AND items.status = 'Pending'
                        ORDER BY certificates.certificate_id
                        LIMIT 1
                        """,
                        (job_id,),
                    ).fetchone()

                    if not item:
                        break

                    if not item["id"]:
                        missing_student = {
                            "id": item["student_id"],
                            "name": item["student_name"],
                            "original_name": item["student_name"],
                            "email": item["student_email"],
                            "certificate_id": item["item_certificate_id"],
                            "course": "",
                            "certificate_details": {},
                        }
                        connection.execute(
                            """
                            UPDATE email_job_items
                            SET status = 'Skipped',
                                error = 'Student no longer exists in the roster.'
                            WHERE job_id = ? AND student_id = ?
                            """,
                            (job_id, item["student_id"]),
                        )
                        _finish_item(
                            connection,
                            job_id,
                            missing_student,
                            "Skipped",
                            "Student no longer exists in the roster.",
                        )
                        continue

                    student = _student_dict(item)
                    job = connection.execute(
                        "SELECT resend_sent FROM email_jobs WHERE id = ?",
                        (job_id,),
                    ).fetchone()
                    if student["email_status"] == "Sent" and not job["resend_sent"]:
                        _finish_item(
                            connection,
                            job_id,
                            student,
                            "Skipped",
                            "Already sent; explicit resend was not requested.",
                            preserve_student_status=True,
                        )
                        continue

                    if student["email_status"] == "Skipped" and student["last_error"]:
                        _finish_item(
                            connection,
                            job_id,
                            student,
                            "Skipped",
                            student["last_error"],
                        )
                        continue

                    if not student["name"].strip():
                        _finish_item(
                            connection,
                            job_id,
                            student,
                            "Skipped",
                            "Student name is required.",
                        )
                        continue

                    if not _EMAIL_PATTERN.fullmatch(student["email"]):
                        _finish_item(
                            connection,
                            job_id,
                            student,
                            "Skipped",
                            "Invalid student email address.",
                        )
                        continue

                    history_course_name = _certificate_course_name(
                        student,
                        settings,
                    )
                    now = _now()
                    history_cursor = connection.execute(
                        """
                        INSERT INTO email_history
                            (job_id, student_id, student_name, original_name,
                             student_email, certificate_id, course_name,
                             event_name, list_id, list_name, status,
                             attempted_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Processing', ?)
                        """,
                        (
                            job_id,
                            student["id"],
                            student["name"],
                            student["original_name"],
                            student["email"],
                            student["certificate_id"],
                            history_course_name,
                            student["event_name"],
                            item["item_list_id"],
                            item["list_name"],
                            now,
                        ),
                    )
                    history_id = history_cursor.lastrowid
                    connection.execute(
                        """
                        UPDATE email_job_items SET status = 'Processing'
                        WHERE job_id = ? AND student_id = ?
                        """,
                        (job_id, student["id"]),
                    )
                    connection.execute(
                        """
                        UPDATE students
                        SET email_status = 'Processing', last_error = '',
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (now, student["id"]),
                    )

                try:
                    pdf_filename = ""
                    PDF_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
                    GENERATED_PDF_DIR.mkdir(parents=True, exist_ok=True)
                    history_pdf_path = PDF_HISTORY_DIR / f"history-{history_id}.pdf"
                    generated_pdf_path = GENERATED_PDF_DIR / f"{student['id']}.pdf"
                    renderer.render_pdf(
                        student,
                        student["certificate_id"],
                        settings,
                        signatories,
                        output_path=generated_pdf_path,
                    )
                    mark_certificate_generated(
                        student["id"],
                        student["list_id"],
                        generated_pdf_path.name,
                        database_path,
                    )
                    shutil.copyfile(generated_pdf_path, history_pdf_path)
                    pdf_filename = history_pdf_path.name
                    pdf_path = history_pdf_path
                    subject = _render_email_text(
                        email_template["subject"], student, settings
                    )
                    body = _render_email_text(
                        email_template["body"], student, settings
                    )
                    send_certificate(
                        receiver_email=student["email"],
                        student_name=student["name"],
                        pdf_path=pdf_path,
                        subject=subject,
                        body=body,
                    )
                    status = "Sent"
                    error = ""
                except Exception as exception:
                    logger.exception(
                        "Certificate email attempt failed for student %s",
                        student["id"],
                    )
                    status = "Failed"
                    error = str(exception) or exception.__class__.__name__

                with _database(database_path) as connection:
                    _finish_item(
                        connection,
                        job_id,
                        student,
                        status,
                        error,
                        history_id,
                        pdf_filename=pdf_filename,
                    )

    except Exception as exception:
        logger.exception("Email job %s could not be completed", job_id)
        error = (
            "Email job could not continue: "
            f"{str(exception) or exception.__class__.__name__}"
        )
        with _database(database_path) as connection:
            pending = connection.execute(
                """
                SELECT items.student_id, items.history_id,
                       items.student_name, items.student_email,
                       items.certificate_id AS item_certificate_id,
                       items.list_id AS item_list_id,
                       items.list_name,
                       students.id, students.list_id, students.name,
                       students.original_name, students.email,
                       students.course, students.certificate_id,
                       students.certificate_details,
                       certificates.id AS certificate_record_id,
                       certificates.certificate_id AS record_certificate_id,
                       certificates.course AS record_course,
                       certificates.certificate_details
                           AS record_certificate_details,
                       certificates.generation_status,
                       certificates.generated_pdf,
                       students.email_status, students.last_error,
                       students.updated_at, students.is_active
                FROM email_job_items AS items
                LEFT JOIN students ON students.id = items.student_id
                LEFT JOIN certificates
                    ON certificates.student_id = students.id
                WHERE items.job_id = ? AND items.status IN ('Pending', 'Processing')
                """,
                (job_id,),
            ).fetchall()
            for row in pending:
                if row["id"]:
                    _finish_item(
                        connection,
                        job_id,
                        _student_dict(row),
                        "Failed",
                        error,
                        row["history_id"],
                    )
                else:
                    missing_student = {
                        "id": row["student_id"],
                        "name": row["student_name"],
                        "original_name": row["student_name"],
                        "email": row["student_email"],
                        "certificate_id": row["item_certificate_id"],
                        "course": "",
                        "certificate_details": {},
                    }
                    _finish_item(
                        connection,
                        job_id,
                        missing_student,
                        "Failed",
                        error,
                        row["history_id"],
                    )

    with _database(database_path) as connection:
        summary = _job_summary(connection, job_id)
        final_status = (
            "completed_with_errors"
            if summary["failed"] or summary["skipped"]
            else "completed"
        )
        connection.execute(
            """
            UPDATE email_jobs SET status = ?, updated_at = ?
            WHERE id = ?
            """,
            (final_status, _now(), job_id),
        )


# --------------------------------------------------
# CENTRALIZED COLLEGE ERP INTEGRATION HELPERS
# --------------------------------------------------

def get_dashboard_stats(database_path=DATABASE_PATH):
    """Lightweight aggregate metrics for the unified College ERP Dashboard."""
    initialize_database(database_path)
    with _database(database_path) as connection:
        batches = connection.execute(
            "SELECT COUNT(*) AS cnt FROM student_lists WHERE deleted_at IS NULL"
        ).fetchone()["cnt"]
        total_students = connection.execute(
            """
            SELECT COUNT(*) AS cnt FROM students s
            JOIN student_lists l ON l.id = s.list_id
            WHERE l.deleted_at IS NULL AND s.is_active = 1
            """
        ).fetchone()["cnt"]
        generated = connection.execute(
            """
            SELECT COUNT(*) AS cnt FROM certificates c
            JOIN students s ON s.id = c.student_id
            JOIN student_lists l ON l.id = s.list_id
            WHERE l.deleted_at IS NULL AND s.is_active = 1
              AND c.generation_status = 'Generated'
            """
        ).fetchone()["cnt"]
        status_rows = connection.execute(
            """
            SELECT s.email_status, COUNT(*) AS cnt FROM students s
            JOIN student_lists l ON l.id = s.list_id
            WHERE l.deleted_at IS NULL AND s.is_active = 1
            GROUP BY s.email_status
            """
        ).fetchall()
        status_counts = {row["email_status"]: row["cnt"] for row in status_rows}
        recent_rows = connection.execute(
            """
            SELECT id, student_name, student_email, certificate_id, list_name,
                   status, attempted_at, event_name, course_name
            FROM email_history
            ORDER BY id DESC
            LIMIT 6
            """
        ).fetchall()

    return {
        "batches": batches,
        "students": total_students,
        "generated": generated,
        "sent": status_counts.get("Sent", 0),
        "pending": status_counts.get("Pending", 0),
        "failed": status_counts.get("Failed", 0),
        "skipped": status_counts.get("Skipped", 0),
        "recent_history": [dict(row) for row in recent_rows],
    }


def get_student_certificates_by_email(email, database_path=DATABASE_PATH):
    """Return ONLY generated/sent certificates matching the verified student email."""
    normalized = (email or "").strip().lower()
    if not normalized:
        return []
    initialize_database(database_path)
    with _database(database_path) as connection:
        rows = connection.execute(
            """
            SELECT
                s.id,
                s.list_id,
                s.certificate_id,
                s.name,
                s.email,
                s.course,
                s.certificate_details,
                s.email_status,
                s.updated_at,
                l.filename AS batch_name,
                COALESCE(c.generation_status, 'Not generated') AS generation_status,
                COALESCE(c.generated_pdf, '') AS generated_pdf,
                (
                    SELECT h.pdf_filename FROM email_history h
                    WHERE h.student_id = s.id AND h.pdf_filename != ''
                    ORDER BY h.id DESC LIMIT 1
                ) AS history_pdf
            FROM students s
            JOIN student_lists l ON l.id = s.list_id
            LEFT JOIN certificates c ON c.student_id = s.id
            WHERE l.deleted_at IS NULL
              AND s.is_active = 1
              AND lower(s.email) = ?
              AND (COALESCE(c.generation_status, '') = 'Generated' OR s.email_status = 'Sent')
            ORDER BY s.updated_at DESC
            """,
            (normalized,),
        ).fetchall()

    items = []
    for row in rows:
        try:
            details = json.loads(row["certificate_details"] or "{}")
            if not isinstance(details, dict):
                details = {}
        except (json.JSONDecodeError, TypeError):
            details = {}
        has_pdf = bool(row["generated_pdf"] or row["history_pdf"])
        items.append({
            "id": row["id"],
            "list_id": row["list_id"],
            "certificate_id": row["certificate_id"],
            "student_name": row["name"],
            "student_email": row["email"],
            "course": row["course"],
            "event_name": details.get("event_name") or row["course"] or row["batch_name"],
            "organization_name": details.get("organization_name") or "",
            "issue_date": details.get("issue_date") or "",
            "prn": details.get("prn") or "",
            "department": details.get("department") or "",
            "generation_status": row["generation_status"],
            "email_status": row["email_status"],
            "updated_at": row["updated_at"],
            "has_pdf": has_pdf,
        })
    return items


def get_student_certificate_pdf_record(student_id, email, database_path=DATABASE_PATH):
    """Fetch a student's PDF filename strictly verifying ownership by email."""
    normalized = (email or "").strip().lower()
    if not student_id or not normalized:
        return None
    initialize_database(database_path)
    with _database(database_path) as connection:
        row = connection.execute(
            """
            SELECT
                s.id,
                s.certificate_id,
                s.email,
                COALESCE(c.generation_status, 'Not generated') AS generation_status,
                COALESCE(c.generated_pdf, '') AS generated_pdf,
                (
                    SELECT h.pdf_filename FROM email_history h
                    WHERE h.student_id = s.id AND h.pdf_filename != ''
                    ORDER BY h.id DESC LIMIT 1
                ) AS history_pdf
            FROM students s
            JOIN student_lists l ON l.id = s.list_id
            LEFT JOIN certificates c ON c.student_id = s.id
            WHERE s.id = ?
              AND l.deleted_at IS NULL
              AND s.is_active = 1
              AND lower(s.email) = ?
              AND (COALESCE(c.generation_status, '') = 'Generated' OR s.email_status = 'Sent')
            LIMIT 1
            """,
            (student_id, normalized),
        ).fetchone()
    return dict(row) if row else None


def sync_event_manager_batch(
    event_id,
    event_name,
    students,
    synced_by="",
    database_path=DATABASE_PATH,
):
    """Idempotently create or update a Certificate Automation batch from Event Manager.

    - Reuses one dedicated batch per Event Manager event_id (keyed by source_hash).
    - Adds ONLY newly eligible participants (matched by normalized email or source_registration_id).
    - Preserves existing certificate IDs, generated PDFs, and email_status='Sent'.
    """
    initialize_database(database_path)
    try:
        event_id_int = int(event_id)
    except (TypeError, ValueError) as exc:
        raise DistributionError("Invalid Event Manager event ID.") from exc
    if event_id_int <= 0:
        raise DistributionError("Event Manager event ID must be positive.")

    source_key = f"event-manager-event:{event_id_int}"
    safe_label = re.sub(r"[^A-Za-z0-9 _-]+", "", (event_name or f"Event {event_id_int}")).strip()[:80]
    batch_filename = f"Event Manager — {safe_label or f'Event {event_id_int}'}"
    now = _now()

    imported_count = 0
    skipped_existing_count = 0
    invalid_count = 0

    with _database(database_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        existing_list = connection.execute(
            """
            SELECT id, filename FROM student_lists
            WHERE source_hash = ? AND deleted_at IS NULL
            ORDER BY uploaded_at DESC LIMIT 1
            """,
            (source_key,),
        ).fetchone()

        if existing_list:
            list_id = existing_list["id"]
            _ensure_list_is_idle(connection, list_id)
            connection.execute(
                "UPDATE student_lists SET filename = ? WHERE id = ?",
                (batch_filename, list_id),
            )
        else:
            list_id = f"em-event-{event_id_int}-{uuid.uuid4().hex[:8]}"
            connection.execute(
                """
                INSERT INTO student_lists
                    (id, filename, source_path, source_hash, uploaded_at)
                VALUES (?, ?, '', ?, ?)
                """,
                (list_id, batch_filename, source_key, now),
            )

        existing_rows = connection.execute(
            "SELECT email, certificate_details FROM students WHERE list_id = ?",
            (list_id,),
        ).fetchall()
        existing_emails = set()
        existing_reg_ids = set()
        for row in existing_rows:
            if row["email"]:
                existing_emails.add(row["email"].strip().casefold())
            try:
                d = json.loads(row["certificate_details"] or "{}")
                reg_id = str(d.get("source_registration_id") or "").strip()
                if reg_id:
                    existing_reg_ids.add(reg_id)
            except (json.JSONDecodeError, TypeError):
                pass

        next_seq = len(existing_rows) + 1
        seen_in_payload = set()

        for student in students or []:
            if not isinstance(student, dict):
                continue
            name = str(student.get("name", "")).strip()
            original_name = str(student.get("original_name", name))
            email = str(student.get("email", "")).strip()
            email_key = email.casefold()
            course = str(student.get("course", "")).strip()
            details = _clean_certificate_details(student.get("certificate_details", {}))
            reg_id = str(details.get("source_registration_id") or "").strip()
            validation_error = str(student.get("validation_error", "")).strip()

            if (reg_id and reg_id in existing_reg_ids) or (email_key and email_key in existing_emails):
                skipped_existing_count += 1
                continue
            if email_key and email_key in seen_in_payload:
                skipped_existing_count += 1
                continue

            if not name and not validation_error:
                validation_error = "Student name is required."
            if not email and not validation_error:
                validation_error = "Student email address is required."
            if validation_error:
                invalid_count += 1

            student_id = uuid.uuid4().hex
            certificate_id = f"EM{event_id_int:04d}-{next_seq:04d}"
            next_seq += 1

            connection.execute(
                """
                INSERT INTO students
                    (id, list_id, certificate_id, name, original_name,
                     email, course, certificate_details, email_status,
                     last_error, updated_at, source_row, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    student_id,
                    list_id,
                    certificate_id,
                    name,
                    original_name,
                    email,
                    course,
                    json.dumps(details, ensure_ascii=False),
                    "Skipped" if validation_error else "Pending",
                    validation_error,
                    now,
                    int(student.get("source_row", 0) or 0),
                ),
            )
            connection.execute(
                """
                INSERT INTO certificates
                    (id, student_id, certificate_id, course,
                     certificate_details, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    uuid.uuid4().hex,
                    student_id,
                    certificate_id,
                    course,
                    json.dumps(details, ensure_ascii=False),
                    now,
                ),
            )
            if email_key:
                existing_emails.add(email_key)
                seen_in_payload.add(email_key)
            if reg_id:
                existing_reg_ids.add(reg_id)
            imported_count += 1

        _set_metadata(connection, "active_list_id", list_id)
        _set_metadata(connection, "upload_filename", batch_filename)
        _set_metadata(
            connection,
            f"em_sync_{event_id_int}",
            json.dumps({
                "event_id": event_id_int,
                "list_id": list_id,
                "synced_by": synced_by,
                "synced_at": now,
                "imported_count": imported_count,
                "skipped_existing_count": skipped_existing_count,
                "invalid_count": invalid_count,
                "total_eligible": len(students or []),
            }),
        )

    batch_list = next(
        item
        for item in get_student_lists(database_path)["lists"]
        if item["id"] == list_id
    )
    return {
        "list": batch_list,
        "imported_count": imported_count,
        "skipped_existing_count": skipped_existing_count,
        "invalid_count": invalid_count,
        "total_eligible": len(students or []),
        "reused_batch": bool(existing_list),
    }


def rename_student_list(list_id, new_name, database_path=DATABASE_PATH):
    cleaned = str(new_name or "").strip()
    if not cleaned:
        raise DistributionError("Batch name cannot be empty.")
    if len(cleaned) > 150:
        raise DistributionError("Batch name must be 150 characters or fewer.")
    initialize_database(database_path)
    with _database(database_path) as connection:
        row = connection.execute(
            "SELECT id FROM student_lists WHERE id = ? AND deleted_at IS NULL",
            (list_id,),
        ).fetchone()
        if not row:
            raise DistributionError("Student list not found.", 404)
        connection.execute(
            "UPDATE student_lists SET filename = ? WHERE id = ?",
            (cleaned, list_id),
        )
    batch_list = next(
        item
        for item in get_student_lists(database_path)["lists"]
        if item["id"] == list_id
    )
    return {"list": batch_list}


def get_event_manager_batch(event_id, database_path=DATABASE_PATH):
    """Return the Certificate Automation batch synced for an Event Manager event, if any."""
    try:
        event_id_int = int(event_id)
    except (TypeError, ValueError):
        return {"list": None, "students": []}
    source_key = f"event-manager-event:{event_id_int}"
    initialize_database(database_path)
    with _database(database_path) as connection:
        row = connection.execute(
            """
            SELECT id FROM student_lists
            WHERE source_hash = ? AND deleted_at IS NULL
            ORDER BY uploaded_at DESC LIMIT 1
            """,
            (source_key,),
        ).fetchone()
    if not row:
        return {"list": None, "students": []}
    list_id = row["id"]
    batch_list = next(
        (item for item in get_student_lists(database_path)["lists"] if item["id"] == list_id),
        None,
    )
    roster = get_students(database_path, list_id, include_inactive=False)
    return {"list": batch_list, "students": roster["students"]}



