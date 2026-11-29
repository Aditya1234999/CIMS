from datetime import date, datetime
import psycopg2
from config import DB_CONFIG

def get_db():
    return psycopg2.connect(**DB_CONFIG)

def get_student_attendance_summary(student_id, conn=None):
    """
    Computes real dynamic attendance stats and recent session history for a student.
    """
    should_close = False
    if conn is None:
        conn = get_db()
        should_close = True

    try:
        cur = conn.cursor()
        
        # 1. Aggregate counts
        cur.execute("""
            SELECT 
                COUNT(*) AS total_conducted,
                COUNT(CASE WHEN status = 'Present' THEN 1 END) AS present_count,
                COUNT(CASE WHEN status = 'Absent' THEN 1 END) AS absent_count,
                COUNT(CASE WHEN status = 'Late' THEN 1 END) AS late_count
            FROM attendance
            WHERE student_id = %s
        """, (student_id,))
        agg = cur.fetchone()
        
        total_conducted = agg[0] if agg else 0
        present_count = agg[1] if agg else 0
        absent_count = agg[2] if agg else 0
        late_count = agg[3] if agg else 0

        # Effective present = Present + Late
        effective_present = present_count + late_count

        if total_conducted > 0:
            attendance_pct = round((effective_present / total_conducted) * 100, 1)
            # convert 88.0 -> 88
            if attendance_pct.is_integer():
                attendance_pct = int(attendance_pct)
        else:
            attendance_pct = None  # No classes recorded yet

        # 2. Fetch session history (latest 50 sessions)
        cur.execute("""
            SELECT a.date, a.status, a.marked_by, c.course_name, adm.batch_timing
            FROM attendance a
            LEFT JOIN admissions adm ON a.student_id = adm.student_id
            LEFT JOIN courses c ON adm.course_id = c.id
            WHERE a.student_id = %s
            ORDER BY a.date DESC, a.attendance_id DESC
            LIMIT 50
        """, (student_id,))
        records = []
        for r in cur.fetchall():
            records.append({
                "date": r[0].strftime("%d-%b-%Y") if r[0] else "",
                "raw_date": r[0].strftime("%Y-%m-%d") if r[0] else "",
                "status": r[1] or "Present",
                "marked_by": r[2] or "faculty",
                "course_name": r[3] or "Certified Course",
                "batch_timing": r[4] or "Regular Batch"
            })

        return {
            "total_conducted": total_conducted,
            "present_count": present_count,
            "absent_count": absent_count,
            "late_count": late_count,
            "effective_present": effective_present,
            "attendance_pct": attendance_pct,
            "records": records
        }
    finally:
        if should_close:
            conn.close()

def get_faculty_attendance_sheet(target_date_str, course_id=None, batch_timing=None, conn=None):
    """
    Fetches all enrolled students with their attendance status for a target date (YYYY-MM-DD).
    If attendance was already saved on this date, returns that status; otherwise defaults to 'Present'.
    Also returns overall student attendance percentage for context.
    """
    should_close = False
    if conn is None:
        conn = get_db()
        should_close = True

    try:
        cur = conn.cursor()
        
        # Parse date
        try:
            target_date = datetime.strptime(target_date_str, "%Y-%m-%d").date()
        except Exception:
            target_date = date.today()

        # Query students with their admission, course, and day's attendance
        query = """
            SELECT 
                s.id, s.name, s.student_code, s.mobile,
                c.id, c.course_name,
                a.batch_timing,
                att.status AS day_status,
                att.marked_by,
                (SELECT COUNT(*) FROM attendance WHERE student_id = s.id) AS total_sessions,
                (SELECT COUNT(*) FROM attendance WHERE student_id = s.id AND status IN ('Present', 'Late')) AS present_sessions
            FROM students s
            LEFT JOIN admissions a ON s.id = a.student_id
            LEFT JOIN courses c ON a.course_id = c.id
            LEFT JOIN attendance att ON s.id = att.student_id AND att.date = %s
            WHERE 1=1
        """
        params = [target_date]

        if course_id and str(course_id).isdigit():
            query += " AND c.id = %s"
            params.append(int(course_id))

        if batch_timing and batch_timing != "All":
            query += " AND a.batch_timing = %s"
            params.append(batch_timing)

        query += " ORDER BY c.course_name ASC, s.name ASC;"

        cur.execute(query, tuple(params))
        rows = cur.fetchall()

        students = []
        marked_count = 0
        present_count = 0
        absent_count = 0
        late_count = 0

        for r in rows:
            sid = r[0]
            name = r[1]
            code = r[2] or f"BCE-{sid:04d}"
            mobile = r[3] or ""
            cid = r[4]
            cname = r[5] or "Unassigned"
            timing = r[6] or "Regular"
            day_status = r[7]
            marked_by = r[8]
            tot_sess = r[9] or 0
            pres_sess = r[10] or 0

            is_already_marked = day_status is not None
            current_status = day_status if is_already_marked else "Present"

            if is_already_marked:
                marked_count += 1
                if current_status == "Present":
                    present_count += 1
                elif current_status == "Absent":
                    absent_count += 1
                elif current_status == "Late":
                    late_count += 1

            if tot_sess > 0:
                hist_pct = round((pres_sess / tot_sess) * 100)
            else:
                hist_pct = None

            students.append({
                "student_id": sid,
                "name": name,
                "student_code": code,
                "mobile": mobile,
                "course_id": cid,
                "course_name": cname,
                "batch_timing": timing,
                "status": current_status,
                "is_already_marked": is_already_marked,
                "marked_by": marked_by,
                "total_sessions": tot_sess,
                "present_sessions": pres_sess,
                "hist_pct": hist_pct
            })

        return {
            "date": target_date.strftime("%Y-%m-%d"),
            "formatted_date": target_date.strftime("%d-%b-%Y (%A)"),
            "total_students": len(students),
            "is_date_marked": (marked_count > 0),
            "marked_count": marked_count,
            "present_count": present_count,
            "absent_count": absent_count,
            "late_count": late_count,
            "students": students
        }
    finally:
        if should_close:
            conn.close()

def save_daily_attendance(target_date_str, student_status_dict, marked_by="faculty", conn=None):
    """
    Saves day-wise attendance for multiple students into PostgreSQL.
    student_status_dict is { student_id (int or str): 'Present' | 'Absent' | 'Late' }
    Uses PostgreSQL UPSERT to update or insert records cleanly.
    """
    should_close = False
    if conn is None:
        conn = get_db()
        should_close = True

    try:
        try:
            target_date = datetime.strptime(target_date_str, "%Y-%m-%d").date()
        except Exception:
            target_date = date.today()

        cur = conn.cursor()
        saved_count = 0
        present_count = 0
        absent_count = 0
        late_count = 0

        for sid, status in student_status_dict.items():
            if not str(sid).isdigit():
                continue
            student_id = int(sid)
            status = (status or "Present").strip().capitalize()
            if status not in ["Present", "Absent", "Late"]:
                status = "Present"

            cur.execute("""
                INSERT INTO attendance (student_id, date, status, marked_by, created_at)
                VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)
                ON CONFLICT (student_id, date)
                DO UPDATE SET 
                    status = EXCLUDED.status,
                    marked_by = EXCLUDED.marked_by,
                    created_at = CURRENT_TIMESTAMP;
            """, (student_id, target_date, status, marked_by))

            saved_count += 1
            if status == "Present":
                present_count += 1
            elif status == "Absent":
                absent_count += 1
            elif status == "Late":
                late_count += 1

        conn.commit()
        return {
            "success": True,
            "date": target_date.strftime("%Y-%m-%d"),
            "saved_count": saved_count,
            "present_count": present_count,
            "absent_count": absent_count,
            "late_count": late_count
        }
    except Exception as e:
        conn.rollback()
        return {"success": False, "error": str(e)}
    finally:
        if should_close:
            conn.close()

def get_recent_attendance_logs(limit=20, conn=None):
    """
    Returns summarized history of days where attendance was marked.
    """
    should_close = False
    if conn is None:
        conn = get_db()
        should_close = True

    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT 
                date,
                COUNT(*) AS total_marked,
                COUNT(CASE WHEN status = 'Present' THEN 1 END) AS present_count,
                COUNT(CASE WHEN status = 'Absent' THEN 1 END) AS absent_count,
                COUNT(CASE WHEN status = 'Late' THEN 1 END) AS late_count,
                MAX(marked_by) AS marked_by
            FROM attendance
            GROUP BY date
            ORDER BY date DESC
            LIMIT %s
        """, (limit,))
        
        logs = []
        for r in cur.fetchall():
            logs.append({
                "date": r[0].strftime("%d-%b-%Y") if r[0] else "",
                "raw_date": r[0].strftime("%Y-%m-%d") if r[0] else "",
                "total_marked": r[1],
                "present_count": r[2],
                "absent_count": r[3],
                "late_count": r[4],
                "marked_by": r[5] or "faculty"
            })
        return logs
    finally:
        if should_close:
            conn.close()
