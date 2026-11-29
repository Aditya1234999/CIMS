import io
import os
import uuid
import datetime
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
from services.ai_service import call_gemini_api

COURSE_COMPETENCIES = {
    "MSCIT": (
        "has successfully demonstrated exemplary theoretical and practical proficiency in Information Technology fundamentals, "
        "Operating Systems, Microsoft Office Automation (Word, Excel, PowerPoint), Digital Financial Literacy, Internet Services, "
        "and Cyber Safety compliance in accordance with industry benchmarks."
    ),
    "Computer Typing": (
        "has successfully demonstrated high technical typing proficiency, speed, rhythm, and accuracy standards "
        "in Government Commercial Certificate in Technical Board (GCC-TBC) Computer Typing with precision and diligence."
    ),
    "Tally": (
        "has successfully mastered Computerized Business Accounting using TallyPrime, including Goods & Services Tax (GST) compliance, "
        "Voucher Entries, Inventory Management, Payroll Processing, Bank Reconciliation, and Financial Statement Analysis."
    ),
    "Advance Excel": (
        "has successfully demonstrated advanced capabilities in Spreadsheet Modeling, Complex Formulas (XLOOKUP, INDEX/MATCH), "
        "Multi-Dimensional Pivot Tables, Power Query Data Transformation, What-If Analysis, and Executive Data Dashboards."
    )
}

def generate_ai_certificate_citation(student_name, course_name, duration, grade="A Grade"):
    """
    Generates personalized course-specific wording using Gemini AI if available,
    with an elegant, grounded deterministic fallback.
    """
    prompt = (
        f"Generate a single formal, prestigious, 2-to-3 sentence certificate citation wording for a student named '{student_name}' "
        f"who has successfully completed the '{course_name}' course (Duration: {duration}, Performance: {grade}) "
        f"at 'Balaji Computer Education & Aditya Typing Institute'. "
        f"Highlight specific skills learned in {course_name}. Do NOT use markdown asterisks or quotes, just the clean citation text."
    )
    
    ai_wording = call_gemini_api(prompt, system_instruction="You are an academic dean writing an official certificate citation. Keep it formal, inspiring, and concise.")
    if ai_wording and len(ai_wording.strip()) > 30:
        return ai_wording.strip()

    # Deterministic grounded fallback
    base_skills = COURSE_COMPETENCIES.get(course_name, f"has successfully completed the comprehensive curriculum of {course_name} with distinction.")
    return (
        f"This is to certify that {student_name} has successfully completed the certified course in {course_name} "
        f"over a duration of {duration}. The candidate {base_skills} and is awarded {grade}."
    )

def check_certificate_eligibility(student_id, conn):
    """
    Checks if a student is eligible for a certificate.
    Returns: (is_eligible, reason, admission_data)
    """
    cur = conn.cursor()
    cur.execute("""
        SELECT s.id, s.name, s.student_code,
               c.id, c.course_name, c.duration,
               a.id, a.total_fee, a.fees_paid, a.remaining_fee, a.academic_year, a.batch_timing, a.typing_mode
        FROM students s
        JOIN admissions a ON s.id = a.student_id
        JOIN courses c ON a.course_id = c.id
        WHERE s.id = %s
        ORDER BY a.id DESC LIMIT 1
    """, (student_id,))
    row = cur.fetchone()
    
    if not row:
        cur.close()
        return False, "Student or admission record not found.", None

    total_fee = float(row[7]) if row[7] is not None else 0.0
    paid = float(row[8]) if row[8] is not None else 0.0
    rem = total_fee - paid

    data = {
        "student_id": row[0],
        "student_name": row[1],
        "student_code": row[2] or f"BCE-{row[0]:04d}",
        "course_id": row[3],
        "course_name": row[4],
        "duration": row[5] or "3 Months",
        "admission_id": row[6],
        "total_fee": total_fee,
        "fees_paid": paid,
        "remaining_fee": rem,
        "academic_year": row[10],
        "batch_timing": row[11],
        "typing_mode": row[12]
    }

    # Check if certificate already issued
    cur.execute("SELECT id, certificate_number, issue_date, grade, verification_code FROM certificates WHERE student_id = %s AND course_id = %s", (student_id, row[3]))
    cert_row = cur.fetchone()
    cur.close()

    if cert_row:
        data["certificate_id"] = cert_row[0]
        data["certificate_number"] = cert_row[1]
        data["issue_date"] = cert_row[2]
        data["grade"] = cert_row[3]
        data["verification_code"] = cert_row[4]
        return True, "Certificate already issued.", data

    if rem > 0:
        return False, f"Fee pending (₹{int(rem)} due). All course fees must be cleared prior to certificate issuance.", data

    return True, "Eligible for Certificate Generation.", data

def get_or_create_certificate(student_id, conn, force_regenerate=False, custom_grade="Grade A+ (Distinction)"):
    """
    Generates or retrieves certificate record in PostgreSQL.
    """
    eligible, reason, data = check_certificate_eligibility(student_id, conn)
    if not eligible and not force_regenerate:
        return False, reason, None

    cur = conn.cursor()
    cur.execute("""
        SELECT id, certificate_number, issue_date, completion_date, grade, verification_code, certificate_text
        FROM certificates
        WHERE student_id = %s AND course_id = %s
    """, (student_id, data["course_id"]))
    existing = cur.fetchone()

    if existing and not force_regenerate:
        cur.close()
        return True, "Certificate found", {
            **data,
            "certificate_id": existing[0],
            "certificate_number": existing[1],
            "issue_date": existing[2].strftime("%d-%b-%Y") if existing[2] else datetime.date.today().strftime("%d-%b-%Y"),
            "completion_date": existing[3].strftime("%d-%b-%Y") if existing[3] else datetime.date.today().strftime("%d-%b-%Y"),
            "grade": existing[4] or custom_grade,
            "verification_code": existing[5],
            "citation": existing[6]
        }

    # Generate new certificate details
    cert_num = f"BCE-CERT-{data['student_id']:04d}-{data['course_id']:02d}"
    vcode = f"VER-{uuid.uuid4().hex[:8].upper()}"
    citation = generate_ai_certificate_citation(data["student_name"], data["course_name"], data["duration"], custom_grade)
    today = datetime.date.today()

    if existing and force_regenerate:
        cur.execute("""
            UPDATE certificates
            SET certificate_number = %s, issue_date = %s, completion_date = %s,
                grade = %s, verification_code = %s, certificate_text = %s, status = 'Issued'
            WHERE id = %s
            RETURNING id
        """, (cert_num, today, today, custom_grade, vcode, citation, existing[0]))
        cert_id = cur.fetchone()[0]
    else:
        cur.execute("""
            INSERT INTO certificates (certificate_number, student_id, course_id, issue_date, completion_date, grade, verification_code, certificate_text, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Issued')
            RETURNING id
        """, (cert_num, student_id, data["course_id"], today, today, custom_grade, vcode, citation))
        cert_id = cur.fetchone()[0]

    conn.commit()
    cur.close()

    cert_info = {
        **data,
        "certificate_id": cert_id,
        "certificate_number": cert_num,
        "issue_date": today.strftime("%d-%b-%Y"),
        "completion_date": today.strftime("%d-%b-%Y"),
        "grade": custom_grade,
        "verification_code": vcode,
        "citation": citation
    }

    return True, "Certificate generated successfully", cert_info

def generate_certificate_pdf(cert_info):
    """
    Generates a high-resolution, landscape A4 certificate PDF using ReportLab.
    Features:
    - Double ornate gold & teal borders
    - Institute Logo
    - Prestigious typography
    - Verification code & QR-like badge
    - Instructor & Director signature lines
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=30,
        rightMargin=30,
        topMargin=25,
        bottomMargin=25
    )

    styles = getSampleStyleSheet()

    institute_title_style = ParagraphStyle(
        'InstTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=21,
        leading=26,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#004d40')
    )

    institute_sub_style = ParagraphStyle(
        'InstSub',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=14,
        leading=18,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#b45309')
    )

    tagline_style = ParagraphStyle(
        'CertTag',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=11,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#475569')
    )

    cert_banner_style = ParagraphStyle(
        'CertBanner',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=15,
        leading=20,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#00796b')
    )

    to_certify_style = ParagraphStyle(
        'ToCertify',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=11,
        leading=15,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#334155')
    )

    student_name_style = ParagraphStyle(
        'StudentName',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=24,
        leading=30,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#0f172a')
    )

    course_name_style = ParagraphStyle(
        'CourseName',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=19,
        leading=24,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#004d40')
    )

    citation_style = ParagraphStyle(
        'Citation',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=10,
        leading=15,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#1e293b')
    )

    footer_meta_style = ParagraphStyle(
        'FooterMeta',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8.5,
        leading=12,
        alignment=TA_LEFT,
        textColor=colors.HexColor('#334155')
    )

    elements = []

    # Logo + Institute Title Table
    logo_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'assets', 'Logo.png')
    
    inst_header = [
        Paragraph("BALAJI COMPUTER EDUCATION", institute_title_style),
        Paragraph("& ADITYA TYPING INSTITUTE", institute_sub_style),
        Paragraph("Govt. Recognized & ISO 9001:2015 Certified Computer Training Institute", tagline_style),
        Paragraph("Opp. State Bank of India, Pune-Nagar Highway, Kedgaon, Ahilyanagar, Maharashtra", tagline_style)
    ]

    if os.path.exists(logo_path):
        try:
            img = Image(logo_path, width=60, height=60)
            ht = Table([[img, inst_header]], colWidths=[70, 700])
            ht.setStyle(TableStyle([
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                ('ALIGN', (0,0), (0,0), 'CENTER'),
            ]))
            elements.append(ht)
        except Exception:
            for p in inst_header:
                elements.append(p)
    else:
        for p in inst_header:
            elements.append(p)

    elements.append(Spacer(1, 8))

    # Certificate Banner Box
    banner_table = Table([[
        Paragraph("✦ CERTIFICATE OF EXCELLENCE & COMPLETION ✦", cert_banner_style)
    ]], colWidths=[770])
    banner_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f0fdfa')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
        ('LINEBELOW', (0,0), (-1,-1), 1.5, colors.HexColor('#009688')),
        ('LINEABOVE', (0,0), (-1,-1), 1.5, colors.HexColor('#009688')),
    ]))
    elements.append(banner_table)
    elements.append(Spacer(1, 10))

    elements.append(Paragraph("This is to proudly certify that", to_certify_style))
    elements.append(Spacer(1, 4))

    elements.append(Paragraph(cert_info['student_name'].upper(), student_name_style))
    elements.append(Paragraph(f"Registration ID: <b>{cert_info['student_code']}</b>", to_certify_style))
    elements.append(Spacer(1, 6))

    elements.append(Paragraph("has successfully completed the prescribed curriculum and practical examinations for", to_certify_style))
    elements.append(Spacer(1, 4))

    # Display typing mode if typing course
    course_display = cert_info['course_name']
    if cert_info.get('typing_mode') and 'Typing' in cert_info['course_name']:
        course_display += f" ({cert_info['typing_mode']})"
    elements.append(Paragraph(course_display, course_name_style))
    elements.append(Spacer(1, 8))

    # AI Citation block
    citation_table = Table([[
        Paragraph(cert_info['citation'], citation_style)
    ]], colWidths=[710])
    citation_table.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
    ]))
    elements.append(citation_table)
    elements.append(Spacer(1, 14))

    # Details row: Issue Date, Completion Date, Grade, Verification Code
    details_data = [
        [
            Paragraph(f"<b>Duration:</b> {cert_info['duration']}", footer_meta_style),
            Paragraph(f"<b>Completion Date:</b> {cert_info['completion_date']}", footer_meta_style),
            Paragraph(f"<b>Grade / Result:</b> <font color='#16a34a'>{cert_info['grade']}</font>", footer_meta_style),
            Paragraph(f"<b>Certificate No:</b> <font color='#004d40'>{cert_info['certificate_number']}</font>", footer_meta_style)
        ]
    ]
    dt = Table(details_data, colWidths=[180, 190, 190, 210])
    dt.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f8fafc')),
        ('TOPPADDING', (0,0), (-1,-1), 5),
        ('BOTTOMPADDING', (0,0), (-1,-1), 5),
        ('LEFTPADDING', (0,0), (-1,-1), 8),
        ('RIGHTPADDING', (0,0), (-1,-1), 8),
        ('BOX', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1'))
    ]))
    elements.append(dt)
    elements.append(Spacer(1, 20))

    # Signatures & Verification Badge Block
    sig_data = [
        [
            Paragraph("<b>Verification Code:</b><br/>"
                      f"<font color='#00796b' size='10'><b>{cert_info['verification_code']}</b></font><br/>"
                      "<font size='7' color='#64748b'>Verify at: /student/verify-certificate</font>", 
                      ParagraphStyle('VCode', parent=styles['Normal'], fontSize=8, leading=11)),
            Paragraph("____________________________<br/><b>Course Instructor</b><br/><font size='7' color='#64748b'>Department of IT & Computer Studies</font>", 
                      ParagraphStyle('Sig1', parent=styles['Normal'], fontSize=8.5, leading=12, alignment=TA_CENTER)),
            Paragraph("____________________________<br/><b>Institute Director</b><br/><font size='7' color='#64748b'>Balaji Computer Education</font>", 
                      ParagraphStyle('Sig2', parent=styles['Normal'], fontSize=8.5, leading=12, alignment=TA_CENTER))
        ]
    ]
    st = Table(sig_data, colWidths=[270, 250, 250])
    st.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'BOTTOM'),
        ('TOPPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
    ]))
    elements.append(st)

    # Custom Page Decorator with Double Ornate Border
    def draw_borders(canvas, doc):
        canvas.saveState()
        w, h = landscape(A4)
        # Outer Border (Gold)
        canvas.setStrokeColor(colors.HexColor('#d97706'))
        canvas.setLineWidth(4)
        canvas.rect(14, 14, w - 28, h - 28)

        # Inner Border (Teal)
        canvas.setStrokeColor(colors.HexColor('#009688'))
        canvas.setLineWidth(1.5)
        canvas.rect(19, 19, w - 38, h - 38)

        # Corner Ornaments
        corner_size = 12
        canvas.setFillColor(colors.HexColor('#004d40'))
        # Top-Left
        canvas.rect(14, h - 14 - corner_size, corner_size, corner_size, fill=1, stroke=0)
        # Top-Right
        canvas.rect(w - 14 - corner_size, h - 14 - corner_size, corner_size, corner_size, fill=1, stroke=0)
        # Bottom-Left
        canvas.rect(14, 14, corner_size, corner_size, fill=1, stroke=0)
        # Bottom-Right
        canvas.rect(w - 14 - corner_size, 14, corner_size, corner_size, fill=1, stroke=0)

        canvas.restoreState()

    doc.build(elements, onFirstPage=draw_borders)
    buffer.seek(0)
    return buffer.getvalue()
