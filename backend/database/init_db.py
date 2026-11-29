import os
import sys

from werkzeug.security import generate_password_hash

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import get_db


def ensure_schema():
    """Ensure all required PostgreSQL tables, columns, and default records exist."""
    schema_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")
    with open(schema_path, "r", encoding="utf-8") as f:
        schema_sql = f.read()

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute(schema_sql)

        # Backfill columns on pre-existing local schemas if needed
        cur.execute("""
            ALTER TABLE courses ADD COLUMN IF NOT EXISTS duration VARCHAR(50) DEFAULT '3 Months';
            ALTER TABLE courses ADD COLUMN IF NOT EXISTS description TEXT;
            ALTER TABLE students ADD COLUMN IF NOT EXISTS email VARCHAR(100);
            ALTER TABLE students ADD COLUMN IF NOT EXISTS gender VARCHAR(20) DEFAULT 'Not Specified';
            ALTER TABLE students ADD COLUMN IF NOT EXISTS student_code VARCHAR(50);
            ALTER TABLE admissions ADD COLUMN IF NOT EXISTS batch_timing VARCHAR(50);
            ALTER TABLE student_accounts ADD COLUMN IF NOT EXISTS student_id INT REFERENCES students(id) ON DELETE CASCADE;
            ALTER TABLE student_accounts ADD COLUMN IF NOT EXISTS email VARCHAR(100);
            ALTER TABLE student_accounts ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255);
            ALTER TABLE student_accounts ADD COLUMN IF NOT EXISTS role VARCHAR(20) DEFAULT 'student';
            ALTER TABLE faculty ADD COLUMN IF NOT EXISTS username VARCHAR(100) UNIQUE;
            ALTER TABLE faculty ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255);
            ALTER TABLE faculty ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;
            ALTER TABLE attendance ADD COLUMN IF NOT EXISTS marked_by VARCHAR(100) DEFAULT 'faculty';
            ALTER TABLE attendance ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;
        """)

        # Seed default faculty account only if it does not already exist
        cur.execute("SELECT 1 FROM faculty WHERE LOWER(username) = 'faculty' LIMIT 1")
        if not cur.fetchone():
            cur.execute(
                """
                INSERT INTO faculty (faculty_name, specialization, contact, username, password_hash)
                VALUES ('Faculty Instructor', 'Computer Education & GCC-TBC Typing', '9876543210', 'faculty', %s)
                ON CONFLICT (username) DO NOTHING
                """,
                (generate_password_hash("123"),),
            )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    ensure_schema()
    print("Database schema verified/initialized successfully.")
