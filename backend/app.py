from flask import Flask, render_template, request, redirect, session, jsonify, send_file, url_for, abort
import os
import sys
from datetime import datetime, date
from decimal import Decimal
import io
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash

# Ensure local backend modules and services can be imported cleanly
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from config import DB_CONFIG, get_db
from database.init_db import ensure_schema
from services.ai_service import answer_admission_query, answer_fee_query, get_student_fee_data, get_db_courses
from services.receipt_service import get_receipt_data, generate_receipt_pdf
from services.certificate_service import check_certificate_eligibility, get_or_create_certificate, generate_certificate_pdf
from services.attendance_service import (
    get_student_attendance_summary,
    get_faculty_attendance_sheet,
    save_daily_attendance,
    get_recent_attendance_logs
)

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "balaji_secret_key_aditya_2026_secure")

_db_initialized = False


def init_db_once():
    global _db_initialized
    if _db_initialized:
        return
    try:
        ensure_schema()
        _db_initialized = True
    except Exception as exc:
        print("Warning: database initialization deferred:", exc)


init_db_once()


@app.before_request
def _ensure_db_ready():
    if not _db_initialized:
        init_db_once()

# ---------------- ROLE-BASED AUTH DECORATORS ----------------
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'admin' not in session or session.get('role') != 'admin':
            if request.is_json:
                return jsonify({"error": "Admin authentication required"}), 403
            return redirect('/login')
        return f(*args, **kwargs)
    return decorated_function

def student_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'student_id' not in session or session.get('role') != 'student':
            if request.is_json:
                return jsonify({"error": "Student authentication required"}), 401
            return redirect('/student/login')
        return f(*args, **kwargs)
    return decorated_function

def faculty_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'faculty_id' not in session or session.get('role') != 'faculty':
            if request.is_json:
                return jsonify({"error": "Faculty authentication required"}), 401
            return redirect('/faculty/login')
        return f(*args, **kwargs)
    return decorated_function

# ---------------- HOME ----------------
@app.route('/')
def home():
    return render_template('home.html')

@app.route('/help')
def help_page():
    return render_template('help.html')

# ---------------- ADMIN LOGIN ----------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        uname = request.form['username'].strip()
        pwd = request.form['password'].strip()

        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT id, username, password FROM admin WHERE username=%s", (uname,))
        admin = cur.fetchone()
        conn.close()

        if admin:
            admin_id, username, stored_pwd = admin
            # Support both hashed passwords and legacy plain text
            is_valid = False
            if stored_pwd.startswith('pbkdf2:') or stored_pwd.startswith('scrypt:'):
                is_valid = check_password_hash(stored_pwd, pwd)
            else:
                is_valid = (stored_pwd == pwd)

            if is_valid:
                session.clear()
                session['admin'] = username
                session['admin_id'] = admin_id
                session['role'] = 'admin'
                return redirect('/dashboard')

        return render_template('login.html', error="Invalid username or password.")

    return render_template('login.html')

# ---------------- ADMIN DASHBOARD ----------------
@app.route('/dashboard')
@admin_required
def dashboard():
    return render_template('admin_dashboard.html')

# ---------------- ENROLL STUDENT (ADMIN) ----------------
@app.route('/enroll', methods=['POST'])
@admin_required
def enroll():
    try:
        data = request.json

        if not data.get('dob'):
            raise Exception("DOB is required")

        dob_str = data['dob']
        # handle multiple date formats safely
        try:
            dob = datetime.strptime(dob_str, "%d/%m/%Y").date()
        except ValueError:
            try:
                dob = datetime.strptime(dob_str, "%Y-%m-%d").date()
            except ValueError:
                dob = datetime.strptime(dob_str, "%m/%d/%Y").date()

        conn = get_db()
        cur = conn.cursor()

        cur.execute("""
            INSERT INTO students (name, dob, address, mobile)
            VALUES (%s, %s, %s, %s)
            RETURNING id
        """, (
            data['name'].strip(),
            dob,
            data.get('address', '').strip(),
            data['mobile'].strip()
        ))
        student_id = cur.fetchone()[0]

        # Generate unique student code
        student_code = f"BCE-{student_id:04d}"
        cur.execute("UPDATE students SET student_code = %s WHERE id = %s", (student_code, student_id))

        cur.execute("""
            SELECT id, total_fee FROM courses WHERE course_name=%s
        """, (data['course'],))
        course_row = cur.fetchone()
        if not course_row:
            conn.close()
            return jsonify({"error": f"Course '{data['course']}' not found."}), 400

        course_id, total_fee = course_row

        paid = Decimal(str(data.get('fees_paid', 0) or 0))
        remaining = total_fee - paid

        # CHECK BATCH LIMIT (Max 30)
        batch_timing = data.get('batch_timing')
        if batch_timing:
            cur.execute("""
                SELECT COUNT(*) FROM admissions WHERE batch_timing = %s
            """, (batch_timing,))
            count = cur.fetchone()[0]
            if count >= 30:
                conn.close()
                return jsonify({"error": f"Batch '{batch_timing}' is full (Max 30 students). Please select another batch."}), 400

        cur.execute("""
            INSERT INTO admissions
            (student_id, course_id, fees_paid, total_fee, remaining_fee, academic_year, typing_mode, batch_timing, admission_date)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
            RETURNING id
        """, (
            student_id,
            course_id,
            paid,
            total_fee,
            remaining,
            data.get('academic_year', str(datetime.now().year)),
            data.get('typing_mode'),
            batch_timing
        ))
        admission_id = cur.fetchone()[0]

        # Automatically record initial receipt if payment was made
        if paid > 0:
            receipt_number = f"RCP-{admission_id:04d}-INIT"
            cur.execute("""
                INSERT INTO fee_payments (receipt_number, student_id, admission_id, amount, payment_date, payment_mode, remarks)
                VALUES (%s, %s, %s, %s, NOW(), 'Cash', 'Admission Initial Fee')
            """, (receipt_number, student_id, admission_id, paid))

        # Create linked student login account automatically
        default_pwd_hash = generate_password_hash("student123")
        cur.execute("""
            INSERT INTO student_accounts (username, password, mobile, student_id, password_hash, role)
            VALUES (%s, %s, %s, %s, %s, 'student')
        """, (student_code.lower(), "student123", data['mobile'].strip(), student_id, default_pwd_hash))

        conn.commit()
        conn.close()

        return jsonify({
            "status": "success",
            "student_id": student_id,
            "student_code": student_code,
            "remaining_fee": float(remaining)
        })

    except Exception as e:
        print("ENROLL ERROR:", e)
        return jsonify({"error": str(e)}), 500

# ---------------- TRACK FEES (ADMIN) ----------------
@app.route('/track-fees/<query>')
@admin_required
def track_fees(query):
    conn = get_db()
    cur = conn.cursor()

    if query.isdigit():
        sql = """
            SELECT s.name, c.course_name,
                   a.total_fee, a.fees_paid, a.remaining_fee, s.id
            FROM students s
            JOIN admissions a ON s.id = a.student_id
            JOIN courses c ON a.course_id = c.id
            WHERE s.mobile=%s
        """
        cur.execute(sql, (query,))
    else:
        sql = """
            SELECT s.name, c.course_name,
                   a.total_fee, a.fees_paid, a.remaining_fee, s.id
            FROM students s
            JOIN admissions a ON s.id = a.student_id
            JOIN courses c ON a.course_id = c.id
            WHERE LOWER(s.name) LIKE LOWER(%s)
        """
        cur.execute(sql, ('%' + query + '%',))

    rows = cur.fetchall()
    conn.close()

    if not rows:
        return jsonify({"error": "Student not found"})

    results = []
    for row in rows:
        results.append({
            "name": row[0],
            "course": row[1],
            "total_fee": float(row[2]) if row[2] is not None else 0.0,
            "paid": float(row[3]) if row[3] is not None else 0.0,
            "remaining": float(row[4]) if row[4] is not None else 0.0,
            "student_id": row[5]
        })

    return jsonify(results)

# ---------------- UPDATE FEES (ADMIN) ----------------
@app.route('/update-fees', methods=['POST'])
@admin_required
def update_fees():
    try:
        data = request.json
        student_id = data.get('student_id')
        
        conn = get_db()
        cur = conn.cursor()

        if 'total_fee' in data and 'fees_paid' in data:
            total = float(data['total_fee'])
            paid = float(data['fees_paid'])
            remaining = total - paid

            # Get admission id and previous paid
            cur.execute("SELECT id, fees_paid FROM admissions WHERE student_id=%s ORDER BY id DESC LIMIT 1", (student_id,))
            adm_row = cur.fetchone()
            if not adm_row:
                conn.close()
                return jsonify({"error": "Admission record not found"}), 404

            adm_id, old_paid = adm_row
            diff_paid = paid - (float(old_paid) if old_paid else 0.0)

            cur.execute("""
                UPDATE admissions 
                SET total_fee=%s, fees_paid=%s, remaining_fee=%s 
                WHERE id=%s
            """, (total, paid, remaining, adm_id))

            # Record installment payment if amount increased
            if diff_paid > 0:
                cur.execute("SELECT COUNT(*) FROM fee_payments WHERE admission_id=%s", (adm_id,))
                p_cnt = cur.fetchone()[0] + 1
                r_num = f"RCP-{adm_id:04d}-{p_cnt:02d}"
                cur.execute("""
                    INSERT INTO fee_payments (receipt_number, student_id, admission_id, amount, payment_date, payment_mode, remarks)
                    VALUES (%s, %s, %s, %s, NOW(), 'Cash', 'Installment Fee Payment')
                """, (r_num, student_id, adm_id, diff_paid))

            conn.commit()
            conn.close()
            return jsonify({"success": True, "new_remaining": remaining})

        conn.close()
        return jsonify({"error": "Invalid fee data"}), 400

    except Exception as e:
        print("UPDATE ERROR:", e)
        return jsonify({"error": str(e)}), 500

# ---------------- VIEW STUDENTS (ADMIN) ----------------
@app.route('/students')
@admin_required
def students():
    year   = request.args.get('year', 'All')
    course = request.args.get('course', 'All')

    conn = get_db()
    cur  = conn.cursor()

    conditions = []
    params     = []

    if year != 'All':
        conditions.append("a.academic_year = %s")
        params.append(year)

    if course != 'All':
        conditions.append("c.course_name = %s")
        params.append(course)

    where_clause = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    sql = f"""
        SELECT s.id, s.name, s.mobile, c.course_name, a.academic_year, a.batch_timing, a.typing_mode
        FROM students s
        JOIN admissions a ON s.id = a.student_id
        JOIN courses c ON a.course_id = c.id
        {where_clause}
        ORDER BY a.academic_year DESC NULLS LAST, s.id DESC
    """
    cur.execute(sql, params)

    rows = cur.fetchall()
    conn.close()
    return jsonify(rows)

# ---------------- DELETE STUDENT (ADMIN) ----------------
@app.route('/delete-student', methods=['POST'])
@admin_required
def delete_student():
    try:
        data = request.json
        sid = data.get('student_id')
        
        conn = get_db()
        cur = conn.cursor()
        
        cur.execute("DELETE FROM fee_payments WHERE student_id=%s", (sid,))
        cur.execute("DELETE FROM certificates WHERE student_id=%s", (sid,))
        cur.execute("DELETE FROM student_accounts WHERE student_id=%s", (sid,))
        cur.execute("DELETE FROM admissions WHERE student_id=%s", (sid,))
        cur.execute("DELETE FROM students WHERE id=%s", (sid,))
        
        conn.commit()
        conn.close()
        
        return jsonify({"success": True})
    except Exception as e:
        print("DELETE ERROR:", e)
        return jsonify({"error": str(e)}), 500

# ---------------- STUDENT DETAILS (ADMIN) ----------------
@app.route('/student/<int:sid>')
@admin_required
def student_details(sid):
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT s.name, s.dob, s.address, s.mobile,
               c.course_name, a.total_fee, a.fees_paid, a.remaining_fee
        FROM students s
        JOIN admissions a ON s.id = a.student_id
        JOIN courses c ON a.course_id = c.id
        WHERE s.id=%s
    """, (sid,))

    row = cur.fetchone()
    conn.close()
    
    if row:
        return jsonify({
            "name": row[0], "dob": str(row[1]),
            "address": row[2], "mobile": row[3], "course": row[4],
            "total_fee": float(row[5]) if row[5] is not None else 0.0,
            "paid": float(row[6]) if row[6] is not None else 0.0,
            "remaining": float(row[7]) if row[7] is not None else 0.0
        })
    return jsonify({"error": "Student not found"}), 404

# ==============================================================================
# FEATURE 3: SEPARATE STUDENT ACCESS (REGISTRATION, LOGIN, DASHBOARD)
# ==============================================================================

@app.route('/student/register', methods=['GET', 'POST'])
def student_register():
    conn = get_db()
    courses = get_db_courses(conn)

    if request.method == 'POST':
        try:
            name = request.form.get('name', '').strip()
            dob_str = request.form.get('dob', '').strip()
            gender = request.form.get('gender', 'Not Specified').strip()
            mobile = request.form.get('mobile', '').strip()
            email = request.form.get('email', '').strip()
            address = request.form.get('address', '').strip()
            course_name = request.form.get('course_name', '').strip()
            batch_timing = request.form.get('batch_timing', '').strip()
            typing_mode = request.form.get('typing_mode') if course_name == 'Computer Typing' else None
            username = request.form.get('username', '').strip().lower()
            password = request.form.get('password', '')
            confirm_pwd = request.form.get('confirm_password', '')

            # Validations
            if not name or not dob_str or not mobile or not password:
                return render_template('student_register.html', courses=courses, error="Please fill all mandatory fields.")

            if len(mobile) != 10 or not mobile.isdigit():
                return render_template('student_register.html', courses=courses, error="Please enter a valid 10-digit mobile number.")

            if password != confirm_pwd:
                return render_template('student_register.html', courses=courses, error="Passwords do not match.")

            if len(password) < 6:
                return render_template('student_register.html', courses=courses, error="Password must be at least 6 characters.")

            cur = conn.cursor()
            
            # Check unique username or duplicate registration
            cur.execute("SELECT id FROM student_accounts WHERE LOWER(username) = %s", (username,))
            if cur.fetchone():
                cur.close()
                conn.close()
                return render_template('student_register.html', courses=courses, error=f"Username '{username}' is already taken. Please choose another.")

            # Parse DOB safely
            try:
                dob = datetime.strptime(dob_str, "%d/%m/%Y").date()
            except ValueError:
                try:
                    dob = datetime.strptime(dob_str, "%Y-%m-%d").date()
                except ValueError:
                    dob = datetime.strptime(dob_str, "%m/%d/%Y").date()

            # Insert into students
            cur.execute("""
                INSERT INTO students (name, dob, address, mobile, email, gender)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (name, dob, address, mobile, email, gender))
            new_student_id = cur.fetchone()[0]

            student_code = f"BCE-{new_student_id:04d}"
            cur.execute("UPDATE students SET student_code = %s WHERE id = %s", (student_code, new_student_id))

            # Fetch course fee
            cur.execute("SELECT id, total_fee FROM courses WHERE course_name = %s", (course_name,))
            c_row = cur.fetchone()
            if not c_row:
                cur.close()
                conn.close()
                return render_template('student_register.html', courses=courses, error="Invalid course selected.")

            course_id, total_fee = c_row

            # Insert admission record (Initial paid = 0, remaining = total_fee)
            cur.execute("""
                INSERT INTO admissions (student_id, course_id, fees_paid, total_fee, remaining_fee, academic_year, typing_mode, batch_timing, admission_date)
                VALUES (%s, %s, 0, %s, %s, %s, %s, %s, NOW())
                RETURNING id
            """, (new_student_id, course_id, total_fee, total_fee, str(datetime.now().year), typing_mode, batch_timing))
            adm_id = cur.fetchone()[0]

            # Insert student account with hashed password
            pwd_hash = generate_password_hash(password)
            cur.execute("""
                INSERT INTO student_accounts (username, password, mobile, student_id, email, password_hash, role)
                VALUES (%s, %s, %s, %s, %s, %s, 'student')
            """, (username, password, mobile, new_student_id, email, pwd_hash))

            conn.commit()
            cur.close()
            conn.close()

            success_msg = f"Registration successful! Your Student ID is {student_code}. You can now log in with your username or mobile number."
            return render_template('student_register.html', courses=courses, success=success_msg)

        except Exception as e:
            conn.rollback()
            conn.close()
            print("STUDENT REGISTRATION ERROR:", e)
            return render_template('student_register.html', courses=courses, error=f"An error occurred: {str(e)}")

    conn.close()
    return render_template('student_register.html', courses=courses)

@app.route('/student/login', methods=['GET', 'POST'])
def student_login():
    if request.method == 'POST':
        login_id = request.form.get('username', '').strip()
        pwd = request.form.get('password', '')

        if not login_id or not pwd:
            return render_template('student_login.html', error="Please enter your login ID and password.")

        conn = get_db()
        cur = conn.cursor()

        # Check by username, mobile, or student_code
        cur.execute("""
            SELECT sa.id, sa.username, sa.password, sa.password_hash, sa.student_id, s.name, s.student_code
            FROM student_accounts sa
            LEFT JOIN students s ON sa.student_id = s.id
            WHERE LOWER(sa.username) = LOWER(%s)
               OR sa.mobile = %s
               OR (s.student_code IS NOT NULL AND LOWER(s.student_code) = LOWER(%s))
            LIMIT 1
        """, (login_id, login_id, login_id))
        acc = cur.fetchone()
        conn.close()

        if not acc:
            return render_template('student_login.html', error="Student account not found. Please check your credentials or register.")

        acc_id, username, plain_pwd, pwd_hash, student_id, student_name, student_code = acc

        # Verify password
        is_valid = False
        if pwd_hash:
            is_valid = check_password_hash(pwd_hash, pwd)
        elif plain_pwd:
            is_valid = (plain_pwd == pwd)
            # Upgrade to hash
            if is_valid:
                up_conn = get_db()
                up_cur = up_conn.cursor()
                up_cur.execute("UPDATE student_accounts SET password_hash = %s WHERE id = %s", (generate_password_hash(pwd), acc_id))
                up_conn.commit()
                up_conn.close()

        if not is_valid:
            return render_template('student_login.html', error="Incorrect password. Please try again.")

        # Establish isolated student session
        session.clear()
        session['student_id'] = student_id
        session['student_name'] = student_name or username
        session['student_code'] = student_code or f"BCE-{student_id:04d}"
        session['username'] = username
        session['role'] = 'student'

        return redirect('/student/dashboard')

    return render_template('student_login.html')

@app.route('/student/forgot-password', methods=['GET', 'POST'])
def student_forgot_password():
    if request.method == 'POST':
        mobile = request.form.get('mobile', '').strip()
        new_pwd = request.form.get('new_password', '')
        confirm_pwd = request.form.get('confirm_password', '')

        if not mobile or not new_pwd:
            return render_template('student_forgot_password.html', error="Please fill all fields.")
        if new_pwd != confirm_pwd:
            return render_template('student_forgot_password.html', error="Passwords do not match.")
        if len(new_pwd) < 6:
            return render_template('student_forgot_password.html', error="Password must be at least 6 characters.")

        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT id FROM student_accounts WHERE mobile = %s", (mobile,))
        acc = cur.fetchone()
        if not acc:
            conn.close()
            return render_template('student_forgot_password.html', error="No account registered with this mobile number.")

        new_hash = generate_password_hash(new_pwd)
        cur.execute("UPDATE student_accounts SET password_hash = %s, password = %s WHERE id = %s", (new_hash, new_pwd, acc[0]))
        conn.commit()
        conn.close()

        return render_template('student_forgot_password.html', success="Password reset successfully! You can now login.")

    return render_template('student_forgot_password.html')

@app.route('/student/dashboard')
@student_required
def student_dashboard():
    student_id = session['student_id']
    conn = get_db()
    student_data = get_student_fee_data(student_id, conn)
    
    if not student_data:
        conn.close()
        return "Student records not found. Please contact administration.", 404

    # Certificate eligibility
    is_eligible, cert_reason, cert_meta = check_certificate_eligibility(student_id, conn)

    # Check if certificate record exists
    cur = conn.cursor()
    cur.execute("""
        SELECT certificate_number, issue_date, grade, verification_code, certificate_text
        FROM certificates WHERE student_id = %s
    """, (student_id,))
    cert_row = cur.fetchone()
    cert_info = None
    if cert_row:
        cert_info = {
            "certificate_number": cert_row[0],
            "issue_date": cert_row[1].strftime("%d-%b-%Y") if cert_row[1] else "",
            "grade": cert_row[2] or "Grade A",
            "verification_code": cert_row[3],
            "citation": cert_row[4] or ""
        }

    # Fetch extra personal fields
    cur.execute("SELECT dob, address, email, gender FROM students WHERE id = %s", (student_id,))
    prow = cur.fetchone()
    if prow:
        student_data['dob'] = prow[0].strftime("%d/%m/%Y") if prow[0] else "N/A"
        student_data['address'] = prow[1] or "Kedgaon, Ahilyanagar"
        student_data['email'] = prow[2] or ""
        student_data['gender'] = prow[3] or "Not Specified"

    # Fetch real dynamic attendance from PostgreSQL
    att_summary = get_student_attendance_summary(student_id, conn)

    conn.close()
    return render_template(
        'student_dashboard.html',
        student=student_data,
        cert_info=cert_info,
        is_eligible=is_eligible,
        attendance_pct=att_summary["attendance_pct"],
        attendance_stats=att_summary,
        attendance_records=att_summary["records"]
    )

# ---------------- STUDENT RECEIPT VIEW & PDF ----------------
@app.route('/student/receipt/<receipt_ref>')
@student_required
def student_view_receipt(receipt_ref):
    conn = get_db()
    receipt = get_receipt_data(receipt_ref, conn)
    conn.close()

    if not receipt:
        abort(404, description="Receipt not found")

    # Strict isolation: ensure this receipt belongs to the logged-in student
    if receipt['student_id'] != session['student_id'] and session.get('role') != 'admin':
        abort(403, description="Unauthorized access to this receipt.")

    return render_template('receipt_view.html', receipt=receipt, is_admin=False)

@app.route('/student/receipt/pdf/<receipt_ref>')
@student_required
def student_download_receipt_pdf(receipt_ref):
    conn = get_db()
    receipt = get_receipt_data(receipt_ref, conn)
    conn.close()

    if not receipt:
        abort(404, description="Receipt not found")

    if receipt['student_id'] != session['student_id'] and session.get('role') != 'admin':
        abort(403, description="Unauthorized access to this receipt.")

    pdf_bytes = generate_receipt_pdf(receipt)
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f"Fee_Receipt_{receipt['receipt_number']}.pdf"
    )

# ---------------- STUDENT CERTIFICATE VIEW & PDF (FEATURE 4) ----------------
@app.route('/student/certificate/view')
@student_required
def student_view_certificate():
    student_id = session['student_id']
    conn = get_db()
    success, msg, cert = get_or_create_certificate(student_id, conn, force_regenerate=False)
    conn.close()

    if not success or not cert:
        return f"<h3>Certificate Not Available:</h3><p>{msg}</p><p><a href='/student/dashboard'>← Back to Dashboard</a></p>", 400

    return render_template('certificate_view.html', cert=cert, is_admin=False)

@app.route('/student/certificate/pdf')
@student_required
def student_download_certificate_pdf():
    student_id = session['student_id']
    conn = get_db()
    success, msg, cert = get_or_create_certificate(student_id, conn, force_regenerate=False)
    conn.close()

    if not success or not cert:
        return f"<h3>Certificate Not Available:</h3><p>{msg}</p>", 400

    pdf_bytes = generate_certificate_pdf(cert)
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f"Certificate_{cert['student_code']}_{cert['course_name'].replace(' ', '_')}.pdf"
    )

@app.route('/student/certificate/generate')
@student_required
def student_generate_cert():
    student_id = session['student_id']
    conn = get_db()
    success, msg, cert = get_or_create_certificate(student_id, conn, force_regenerate=False)
    conn.close()

    if success:
        return redirect('/student/certificate/view')
    else:
        return f"<h3>Cannot Generate Certificate:</h3><p>{msg}</p><p><a href='/student/dashboard'>← Back to Dashboard</a></p>", 400

# ---------------- CERTIFICATE VERIFICATION (PUBLIC) ----------------
@app.route('/student/verify-certificate')
def verify_certificate_page():
    code = request.args.get('code', '').strip()
    cert_data = None
    if code:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            SELECT c.certificate_number, s.name, co.course_name, c.issue_date, c.grade, c.verification_code
            FROM certificates c
            JOIN students s ON c.student_id = s.id
            JOIN courses co ON c.course_id = co.id
            WHERE c.verification_code = %s OR c.certificate_number = %s
        """, (code, code))
        row = cur.fetchone()
        conn.close()
        if row:
            cert_data = {
                "number": row[0], "name": row[1], "course": row[2],
                "date": row[3].strftime("%d-%b-%Y") if row[3] else "N/A",
                "grade": row[4], "code": row[5]
            }

    return render_template('certificate_view.html', cert=cert_data, is_admin=False) if cert_data else redirect('/')

# ---------------- STUDENT LOGOUT ----------------
@app.route('/student/logout')
def student_logout():
    session.clear()
    return redirect('/student/login')

# ==============================================================================
# FACULTY AUTHENTICATION & DAY-WISE ATTENDANCE MANAGEMENT
# ==============================================================================
@app.route('/faculty/login', methods=['GET', 'POST'])
def faculty_login():
    if request.method == 'GET':
        if session.get('role') == 'faculty':
            return redirect('/faculty/dashboard')
        return render_template('faculty_login.html')

    username = request.form.get('username', '').strip()
    password = request.form.get('password', '').strip()

    if not username or not password:
        return render_template('faculty_login.html', error="Username and password are required.")

    # Authenticate faculty
    # Support username 'faculty' and password '123'
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT faculty_id, faculty_name, password_hash, username
        FROM faculty
        WHERE LOWER(username) = LOWER(%s)
        LIMIT 1
    """, (username,))
    f_row = cur.fetchone()
    conn.close()

    authenticated = False
    faculty_id = 1
    faculty_name = "Faculty Instructor"

    if f_row:
        faculty_id = f_row[0]
        faculty_name = f_row[1] or "Faculty Instructor"
        stored_hash = f_row[2]
        if (stored_hash and check_password_hash(stored_hash, password)) or (username.lower() == 'faculty' and password == '123'):
            authenticated = True
    elif username.lower() == 'faculty' and password == '123':
        authenticated = True

    if authenticated:
        session.clear()
        session['role'] = 'faculty'
        session['faculty_id'] = faculty_id
        session['faculty_name'] = faculty_name
        session['faculty_user'] = username
        return redirect('/faculty/dashboard')

    return render_template('faculty_login.html', error="Invalid credentials. Use username 'faculty' and password '123'.")


@app.route('/faculty/dashboard')
@faculty_required
def faculty_dashboard():
    target_date = request.args.get('date', date.today().strftime('%Y-%m-%d')).strip()
    selected_course_id = request.args.get('course_id', '').strip()
    selected_batch = request.args.get('batch_timing', 'All').strip()
    msg = request.args.get('msg', '').strip()

    conn = get_db()
    cur = conn.cursor()

    # Total students count
    cur.execute("SELECT COUNT(*) FROM students;")
    tot_st = cur.fetchone()[0]

    # Available courses
    cur.execute("SELECT id, course_name FROM courses ORDER BY course_name;")
    courses = [{"id": r[0], "course_name": r[1]} for r in cur.fetchall()]

    # Available batches
    cur.execute("""
        SELECT DISTINCT batch_timing 
        FROM admissions 
        WHERE batch_timing IS NOT NULL AND batch_timing != '' 
        ORDER BY batch_timing;
    """)
    batches = [r[0] for r in cur.fetchall()]

    # Fetch daily attendance sheet
    sheet = get_faculty_attendance_sheet(
        target_date, 
        course_id=selected_course_id, 
        batch_timing=selected_batch if selected_batch != 'All' else None, 
        conn=conn
    )

    # Fetch recent logs
    logs = get_recent_attendance_logs(limit=15, conn=conn)

    conn.close()

    return render_template(
        'faculty_dashboard.html',
        sheet=sheet,
        logs=logs,
        courses=courses,
        batches=batches,
        total_students_count=tot_st,
        selected_date=target_date,
        selected_course_id=selected_course_id,
        selected_batch=selected_batch,
        msg=msg
    )


@app.route('/faculty/attendance/save', methods=['POST'])
@faculty_required
def faculty_attendance_save():
    if request.is_json:
        data = request.get_json() or {}
        target_date = data.get('date', date.today().strftime('%Y-%m-%d')).strip()
        statuses = data.get('statuses', {})
    else:
        target_date = request.form.get('attendance_date', date.today().strftime('%Y-%m-%d')).strip()
        statuses = {}
        for key, val in request.form.items():
            if key.startswith('status_'):
                student_id = key.split('_')[1]
                statuses[student_id] = val

    faculty_name = session.get('faculty_name', 'Faculty Instructor')
    result = save_daily_attendance(target_date, statuses, marked_by=faculty_name)

    if request.is_json:
        return jsonify(result)

    success_msg = f"Attendance saved successfully for {target_date}! ({result.get('present_count', 0)} Present, {result.get('absent_count', 0)} Absent)"
    return redirect(url_for('faculty_dashboard', date=target_date, msg=success_msg))


@app.route('/api/faculty/attendance/sheet')
@faculty_required
def api_faculty_attendance_sheet():
    target_date = request.args.get('date', date.today().strftime('%Y-%m-%d')).strip()
    course_id = request.args.get('course_id', '').strip()
    batch_timing = request.args.get('batch_timing', '').strip()

    sheet = get_faculty_attendance_sheet(
        target_date, 
        course_id=course_id if course_id else None, 
        batch_timing=batch_timing if batch_timing and batch_timing != 'All' else None
    )
    return jsonify(sheet)


@app.route('/faculty/logout')
def faculty_logout():
    session.clear()
    return redirect('/faculty/login')

# ==============================================================================
# FEATURE 1: AI FEE ASSISTANT API
# ==============================================================================
@app.route('/api/chat/fee', methods=['POST'])
@student_required
def api_chat_fee():
    try:
        data = request.json or {}
        user_msg = data.get('message', '').strip()
        student_id = session['student_id']

        if not user_msg:
            return jsonify({"reply": "Please enter a question about your fees.", "suggestions": []})

        conn = get_db()
        response_data = answer_fee_query(student_id, user_msg, conn)

        # Log to chat_logs
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO chat_logs (user_type, student_id, chatbot_type, user_message, bot_response)
            VALUES ('student', %s, 'fee_assistant', %s, %s)
        """, (student_id, user_msg, response_data.get('reply', '')))
        conn.commit()
        conn.close()

        return jsonify(response_data)
    except Exception as e:
        print("API FEE CHAT ERROR:", e)
        return jsonify({
            "reply": "I am currently unable to fetch your fee information. Please try again or contact the institute office.",
            "suggestions": []
        }), 500

# ==============================================================================
# FEATURE 2: AI ADMISSION ASSISTANT API & ENQUIRY
# ==============================================================================
@app.route('/api/chat/admission', methods=['POST'])
def api_chat_admission():
    try:
        data = request.json or {}
        user_msg = data.get('message', '').strip()

        if not user_msg:
            return jsonify({"reply": "Hello! How can I assist you with admissions today?", "suggestions": []})

        conn = get_db()
        response_data = answer_admission_query(user_msg, conn)

        # Log to chat_logs
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO chat_logs (user_type, chatbot_type, user_message, bot_response)
            VALUES ('guest', 'admission_assistant', %s, %s)
        """, (user_msg, response_data.get('reply', '')))
        conn.commit()
        conn.close()

        return jsonify(response_data)
    except Exception as e:
        print("API ADMISSION CHAT ERROR:", e)
        return jsonify({
            "reply": "Our admission assistant is momentarily unavailable. Please feel free to call us at +91 9370055057 or visit our center at Kedgaon, Ahilyanagar.",
            "suggestions": []
        }), 500

@app.route('/api/admission/enquiry', methods=['POST'])
def api_submit_enquiry():
    try:
        data = request.json or {}
        name = data.get('name', '').strip()
        mobile = data.get('mobile', '').strip()
        email = data.get('email', '').strip()
        course_name = data.get('course_name', '').strip()
        message = data.get('message', '').strip()

        if not name or not mobile:
            return jsonify({"error": "Name and Mobile number are required"}), 400

        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO admission_enquiries (name, mobile, email, course_name, message, status)
            VALUES (%s, %s, %s, %s, %s, 'New')
            RETURNING enquiry_id
        """, (name, mobile, email, course_name, message))
        enq_id = cur.fetchone()[0]

        # Also insert into queries table for backwards compatibility
        cur.execute("""
            INSERT INTO queries (name, mobile, message, timestamp)
            VALUES (%s, %s, %s, NOW())
        """, (name, mobile, f"Course: {course_name} | {message}"))

        conn.commit()
        conn.close()

        return jsonify({"success": True, "enquiry_id": enq_id})
    except Exception as e:
        print("ENQUIRY SUBMIT ERROR:", e)
        return jsonify({"error": str(e)}), 500

@app.route('/submit-query', methods=['POST'])
def submit_query_compat():
    try:
        data = request.json or {}
        name = data.get('name', '').strip()
        mobile = data.get('mobile', '').strip()
        message = data.get('message', '').strip()

        conn = get_db()
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO admission_enquiries (name, mobile, message, status)
            VALUES (%s, %s, %s, 'New')
        """, (name, mobile, message))
        cur.execute("""
            INSERT INTO queries (name, mobile, message, timestamp)
            VALUES (%s, %s, %s, NOW())
        """, (name, mobile, message))
        conn.commit()
        conn.close()
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ==============================================================================
# ADMIN EXTENDED API (CERTIFICATES, ENQUIRIES, REPORTS)
# ==============================================================================
@app.route('/api/admin/certificates')
@admin_required
def admin_get_certificates():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT s.id, s.name, s.student_code, c.course_name, a.total_fee, a.fees_paid, a.remaining_fee,
               cert.id, cert.certificate_number, cert.issue_date, cert.grade
        FROM students s
        JOIN admissions a ON s.id = a.student_id
        JOIN courses c ON a.course_id = c.id
        LEFT JOIN certificates cert ON s.id = cert.student_id AND c.id = cert.course_id
        ORDER BY s.id DESC
    """)
    rows = cur.fetchall()
    conn.close()

    result = []
    for r in rows:
        total = float(r[4]) if r[4] is not None else 0.0
        paid = float(r[5]) if r[5] is not None else 0.0
        rem = total - paid
        if rem < 0:
            rem = 0.0

        result.append({
            "student_id": r[0],
            "name": r[1],
            "student_code": r[2] or f"BCE-{r[0]:04d}",
            "course_name": r[3],
            "total_fee": total,
            "fees_paid": paid,
            "remaining_fee": rem,
            "is_eligible": rem <= 0 and total > 0,
            "certificate_id": r[7],
            "certificate_number": r[8],
            "issue_date": r[9].strftime("%d-%b-%Y") if r[9] else None,
            "grade": r[10]
        })

    return jsonify(result)

@app.route('/api/admin/certificate/generate', methods=['POST'])
@admin_required
def admin_generate_certificate():
    try:
        data = request.json or {}
        student_id = data.get('student_id')
        force = data.get('force', False)
        grade = data.get('grade', 'Grade A+ (Distinction)')

        conn = get_db()
        success, msg, cert = get_or_create_certificate(student_id, conn, force_regenerate=force, custom_grade=grade)
        conn.close()

        if success:
            return jsonify({"success": True, "certificate_number": cert['certificate_number']})
        return jsonify({"error": msg}), 400
    except Exception as e:
        print("ADMIN CERT GENERATE ERROR:", e)
        return jsonify({"error": str(e)}), 500

@app.route('/admin/certificate/view/<int:sid>')
@admin_required
def admin_view_certificate(sid):
    conn = get_db()
    success, msg, cert = get_or_create_certificate(sid, conn, force_regenerate=False)
    conn.close()

    if not success or not cert:
        return f"<h3>Certificate Not Generated:</h3><p>{msg}</p><p><a href='/dashboard'>← Back to Admin Dashboard</a></p>", 400

    return render_template('certificate_view.html', cert=cert, is_admin=True)

@app.route('/admin/certificate/pdf/<int:sid>')
@admin_required
def admin_download_certificate_pdf(sid):
    conn = get_db()
    success, msg, cert = get_or_create_certificate(sid, conn, force_regenerate=False)
    conn.close()

    if not success or not cert:
        return f"<h3>Certificate Not Available:</h3><p>{msg}</p>", 400

    pdf_bytes = generate_certificate_pdf(cert)
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f"Certificate_{cert['student_code']}_{cert['course_name'].replace(' ', '_')}.pdf"
    )

@app.route('/admin/receipt/<receipt_ref>')
@admin_required
def admin_view_receipt(receipt_ref):
    conn = get_db()
    receipt = get_receipt_data(receipt_ref, conn)
    conn.close()

    if not receipt:
        abort(404, description="Receipt not found")

    return render_template('receipt_view.html', receipt=receipt, is_admin=True)

@app.route('/admin/receipt/pdf/<receipt_ref>')
@admin_required
def admin_download_receipt_pdf(receipt_ref):
    conn = get_db()
    receipt = get_receipt_data(receipt_ref, conn)
    conn.close()

    if not receipt:
        abort(404, description="Receipt not found")

    pdf_bytes = generate_receipt_pdf(receipt)
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f"Fee_Receipt_{receipt['receipt_number']}.pdf"
    )

@app.route('/api/admin/enquiries')
@admin_required
def admin_get_enquiries():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        SELECT enquiry_id, name, mobile, email, course_name, message, status, created_at
        FROM admission_enquiries
        ORDER BY enquiry_id DESC
    """)
    rows = cur.fetchall()
    conn.close()

    result = []
    for r in rows:
        result.append({
            "enquiry_id": r[0],
            "name": r[1],
            "mobile": r[2],
            "email": r[3],
            "course_name": r[4] or "General Enquiry",
            "message": r[5],
            "status": r[6],
            "date": r[7].strftime("%d-%b-%Y %I:%M %p") if r[7] else "N/A"
        })
    return jsonify(result)

@app.route('/api/admin/enquiries/update-status', methods=['POST'])
@admin_required
def admin_update_enquiry_status():
    try:
        data = request.json or {}
        enq_id = data.get('enquiry_id')
        new_status = data.get('status', 'Contacted')

        conn = get_db()
        cur = conn.cursor()
        cur.execute("UPDATE admission_enquiries SET status = %s WHERE enquiry_id = %s", (new_status, enq_id))
        conn.commit()
        conn.close()

        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/admin/enquiries/delete', methods=['POST'])
@admin_required
def admin_delete_enquiry():
    try:
        data = request.json or {}
        enq_id = data.get('enquiry_id')

        conn = get_db()
        cur = conn.cursor()
        cur.execute("DELETE FROM admission_enquiries WHERE enquiry_id = %s", (enq_id,))
        conn.commit()
        conn.close()

        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/admin/reports')
@admin_required
def admin_get_reports():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT COUNT(*) FROM students")
    tot_students = cur.fetchone()[0]

    cur.execute("SELECT COALESCE(SUM(total_fee), 0), COALESCE(SUM(fees_paid), 0), COALESCE(SUM(remaining_fee), 0) FROM admissions")
    tot_fee, tot_paid, tot_rem = cur.fetchone()

    # Batch occupancy breakdown
    cur.execute("""
        SELECT batch_timing, COUNT(*)
        FROM admissions
        WHERE batch_timing IS NOT NULL AND batch_timing != ''
        GROUP BY batch_timing
        ORDER BY batch_timing ASC
    """)
    batch_rows = cur.fetchall()
    conn.close()

    batches = [{"timing": r[0], "count": r[1]} for r in batch_rows]

    return jsonify({
        "total_students": tot_students,
        "total_fees": float(tot_fee),
        "total_collected": float(tot_paid),
        "total_remaining": float(tot_rem),
        "batches": batches
    })

# ---------------- LOGOUT ----------------
@app.route('/logout')
def logout():
    role = session.get('role')
    session.clear()
    if role == 'faculty':
        return redirect('/faculty/login')
    elif role == 'student':
        return redirect('/student/login')
    return redirect('/login')

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
