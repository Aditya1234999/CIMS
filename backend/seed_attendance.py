import sys, os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import psycopg2
from config import DB_CONFIG
from services.attendance_service import save_daily_attendance

conn = psycopg2.connect(**DB_CONFIG)
cur = conn.cursor()

# Get all student IDs
cur.execute("SELECT id, name FROM students ORDER BY id;")
students = cur.fetchall()
conn.close()

# Sample dates
dates = [
    "2026-09-22",
    "2026-09-24",
    "2026-09-26",
    "2026-09-28",
    "2026-09-30",
    "2026-10-02"
]

import random
random.seed(42)

for d in dates:
    statuses = {}
    for sid, sname in students:
        # 85% probability Present, 10% Absent, 5% Late
        r = random.random()
        if r < 0.85:
            st = "Present"
        elif r < 0.95:
            st = "Absent"
        else:
            st = "Late"
        statuses[sid] = st

    save_daily_attendance(d, statuses, marked_by="Faculty Instructor")

print(f"Seeded realistic day-wise attendance for {len(students)} students across {len(dates)} session dates.")
