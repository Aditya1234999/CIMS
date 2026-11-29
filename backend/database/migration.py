import sys, os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import psycopg2
from config import DB_CONFIG

def run_migration():
    print("Connecting to PostgreSQL...")
    conn = psycopg2.connect(**DB_CONFIG)
    cur = conn.cursor()
    
    try:
        # 1. Update courses table with duration and description
        print("Migrating courses table...")
        cur.execute("""
            ALTER TABLE courses ADD COLUMN IF NOT EXISTS duration VARCHAR(50) DEFAULT '3 Months';
            ALTER TABLE courses ADD COLUMN IF NOT EXISTS description TEXT;
        """)

        cur.execute("""
            UPDATE courses SET duration = '3 Months', description = 'MS-CIT is an Information Technology literacy course encompassing basic computer concepts, MS Office, internet and digital skills.' WHERE course_name = 'MSCIT';
            UPDATE courses SET duration = '6 Months', description = 'Government recognized Computer Typing course in English, Marathi, and Hindi (30 wpm, 40 wpm, 50 wpm).' WHERE course_name = 'Computer Typing';
            UPDATE courses SET duration = '3 Months', description = 'Comprehensive Accounting with TallyPrime including GST, Inventory, Payroll, and Financial Accounting.' WHERE course_name = 'Tally';
            UPDATE courses SET duration = '3 Months', description = 'Advanced Excel covering VLOOKUP, XLOOKUP, Pivot Tables, Power Query, Macros, and Data Dashboards.' WHERE course_name = 'Advance Excel';
        """)

        # 2. Update students table
        print("Migrating students table...")
        cur.execute("""
            ALTER TABLE students ADD COLUMN IF NOT EXISTS email VARCHAR(100);
            ALTER TABLE students ADD COLUMN IF NOT EXISTS gender VARCHAR(20) DEFAULT 'Not Specified';
            ALTER TABLE students ADD COLUMN IF NOT EXISTS student_code VARCHAR(50);
        """)

        # Assign unique student_code for existing students if not set
        cur.execute("SELECT id FROM students WHERE student_code IS NULL OR student_code = ''")
        existing_students = cur.fetchall()
        for (sid,) in existing_students:
            code = f"BCE-{sid:04d}"
            cur.execute("UPDATE students SET student_code = %s WHERE id = %s", (code, sid))

        # 3. Update student_accounts table
        print("Migrating student_accounts table...")
        cur.execute("""
            ALTER TABLE student_accounts ADD COLUMN IF NOT EXISTS student_id INT REFERENCES students(id) ON DELETE CASCADE;
            ALTER TABLE student_accounts ADD COLUMN IF NOT EXISTS email VARCHAR(100);
            ALTER TABLE student_accounts ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255);
            ALTER TABLE student_accounts ADD COLUMN IF NOT EXISTS role VARCHAR(20) DEFAULT 'student';
        """)

        # 4. Create admission_enquiries table
        print("Migrating admission_enquiries table...")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS admission_enquiries (
                enquiry_id SERIAL PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                mobile VARCHAR(20) NOT NULL,
                email VARCHAR(100),
                course_name VARCHAR(100),
                preferred_batch VARCHAR(100),
                message TEXT,
                status VARCHAR(30) DEFAULT 'New',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        # 5. Create fee_payments table for official receipts & history
        print("Migrating fee_payments table...")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS fee_payments (
                payment_id SERIAL PRIMARY KEY,
                receipt_number VARCHAR(50) UNIQUE NOT NULL,
                student_id INT REFERENCES students(id) ON DELETE CASCADE,
                admission_id INT REFERENCES admissions(id) ON DELETE CASCADE,
                amount NUMERIC(10,2) NOT NULL,
                payment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                payment_mode VARCHAR(50) DEFAULT 'Cash',
                remarks TEXT,
                created_by VARCHAR(50) DEFAULT 'Admin'
            );
        """)

        # Seed initial fee_payments for existing admissions if no payment record exists
        cur.execute("SELECT a.id, a.student_id, a.fees_paid, a.admission_date FROM admissions a")
        all_admissions = cur.fetchall()
        for adm_id, stu_id, paid, adm_date in all_admissions:
            if paid and paid > 0:
                cur.execute("SELECT COUNT(*) FROM fee_payments WHERE admission_id = %s", (adm_id,))
                if cur.fetchone()[0] == 0:
                    r_num = f"RCP-{adm_id:04d}-INIT"
                    dt = adm_date if adm_date else "NOW()"
                    cur.execute("""
                        INSERT INTO fee_payments (receipt_number, student_id, admission_id, amount, payment_date, payment_mode, remarks)
                        VALUES (%s, %s, %s, %s, %s, 'Cash', 'Admission Fee Installment')
                    """, (r_num, stu_id, adm_id, paid, dt))

        # 6. Create certificates table
        print("Migrating certificates table...")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS certificates (
                id SERIAL PRIMARY KEY,
                certificate_number VARCHAR(60) UNIQUE NOT NULL,
                student_id INT REFERENCES students(id) ON DELETE CASCADE,
                course_id INT REFERENCES courses(id) ON DELETE CASCADE,
                issue_date DATE DEFAULT CURRENT_DATE,
                completion_date DATE DEFAULT CURRENT_DATE,
                grade VARCHAR(20) DEFAULT 'A Grade',
                verification_code VARCHAR(60) UNIQUE NOT NULL,
                certificate_text TEXT,
                status VARCHAR(30) DEFAULT 'Issued',
                pdf_path VARCHAR(255),
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        # 7. Create chat_logs table
        print("Migrating chat_logs table...")
        cur.execute("""
            CREATE TABLE IF NOT EXISTS chat_logs (
                id SERIAL PRIMARY KEY,
                user_type VARCHAR(20) DEFAULT 'guest',
                student_id INT,
                chatbot_type VARCHAR(50) NOT NULL,
                user_message TEXT NOT NULL,
                bot_response TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.commit()
        print("SUCCESS: All database migrations applied successfully!")

    except Exception as e:
        conn.rollback()
        print("Migration failed:", e)
        raise e
    finally:
        conn.close()

if __name__ == "__main__":
    run_migration()
