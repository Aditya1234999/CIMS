import sys, os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import psycopg2
from config import DB_CONFIG
from werkzeug.security import generate_password_hash

conn = psycopg2.connect(**DB_CONFIG)
cur = conn.cursor()

print("Applying migrations for Faculty and Attendance...")

# 1. Update faculty table
# Ensure sequence for faculty_id
cur.execute("CREATE SEQUENCE IF NOT EXISTS faculty_faculty_id_seq;")
cur.execute("ALTER TABLE faculty ALTER COLUMN faculty_id SET DEFAULT nextval('faculty_faculty_id_seq');")

# Add missing columns to faculty
cur.execute("ALTER TABLE faculty ADD COLUMN IF NOT EXISTS username VARCHAR(100) UNIQUE;")
cur.execute("ALTER TABLE faculty ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255);")
cur.execute("ALTER TABLE faculty ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;")
try:
    cur.execute("ALTER TABLE faculty ALTER COLUMN contact TYPE VARCHAR(25);")
except Exception as e:
    conn.rollback()
    print("Could not alter contact type, proceeding:", e)
else:
    conn.commit()

# Ensure faculty account with username 'faculty' and password '123'
pw_hash = generate_password_hash("123")
cur.execute("""
    INSERT INTO faculty (faculty_id, faculty_name, specialization, contact, username, password_hash)
    VALUES (1, 'Faculty Instructor', 'Computer Education & GCC-TBC Typing', '9876543210', 'faculty', %s)
    ON CONFLICT (username) DO UPDATE 
    SET password_hash = EXCLUDED.password_hash,
        faculty_name = EXCLUDED.faculty_name;
""", (pw_hash,))
conn.commit()
print("Faculty account created/updated with username 'faculty' and password '123'.")

# 2. Update attendance table
# Drop obsolete foreign key if pointing to legacy student table
cur.execute("""
    SELECT constraint_name 
    FROM information_schema.table_constraints 
    WHERE table_name = 'attendance' AND constraint_type = 'FOREIGN KEY';
""")
fks = cur.fetchall()
for fk in fks:
    print(f"Dropping old attendance FK: {fk[0]}")
    cur.execute(f"ALTER TABLE attendance DROP CONSTRAINT IF EXISTS {fk[0]};")
conn.commit()

# Ensure sequence for attendance_id
cur.execute("CREATE SEQUENCE IF NOT EXISTS attendance_attendance_id_seq;")
cur.execute("ALTER TABLE attendance ALTER COLUMN attendance_id SET DEFAULT nextval('attendance_attendance_id_seq');")

# Add columns to attendance if not present
cur.execute("ALTER TABLE attendance ADD COLUMN IF NOT EXISTS marked_by VARCHAR(100) DEFAULT 'faculty';")
cur.execute("ALTER TABLE attendance ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;")

# Re-link student_id to students(id)
cur.execute("""
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM information_schema.table_constraints 
            WHERE constraint_name = 'attendance_student_fk'
        ) THEN
            ALTER TABLE attendance 
            ADD CONSTRAINT attendance_student_fk 
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE;
        END IF;
    END $$;
""")

# Add unique constraint for (student_id, date) to allow clean idempotent day-wise marking
cur.execute("""
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM information_schema.table_constraints 
            WHERE constraint_name = 'attendance_student_date_unique'
        ) THEN
            ALTER TABLE attendance 
            ADD CONSTRAINT attendance_student_date_unique 
            UNIQUE (student_id, date);
        END IF;
    END $$;
""")
conn.commit()

print("Attendance table successfully updated with sequence, FK to students(id), and unique constraint.")

# Check faculty rows
cur.execute("SELECT faculty_id, faculty_name, username, specialization FROM faculty;")
print("Faculty accounts:", cur.fetchall())

conn.close()
print("Migration completed successfully!")
