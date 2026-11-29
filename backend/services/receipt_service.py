import io
import os
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, HRFlowable
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT

def number_to_words(n):
    """Simple converter for Indian Rupee amounts into words."""
    units = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
             "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
             "Seventeen", "Eighteen", "Nineteen"]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
    
    n = int(n)
    if n == 0:
        return "Zero Rupees Only"
    
    def words(num):
        if num < 20:
            return units[num]
        elif num < 100:
            return tens[num // 10] + (" " + units[num % 10] if num % 10 != 0 else "")
        elif num < 1000:
            return units[num // 100] + " Hundred" + (" and " + words(num % 100) if num % 100 != 0 else "")
        elif num < 100000:
            return words(num // 1000) + " Thousand" + (" " + words(num % 1000) if num % 1000 != 0 else "")
        elif num < 10000000:
            return words(num // 100000) + " Lakh" + (" " + words(num % 100000) if num % 100000 != 0 else "")
        else:
            return str(num)
            
    return words(n) + " Rupees Only"

def get_receipt_data(receipt_ref, conn):
    """
    Fetch complete factual receipt details from PostgreSQL.
    receipt_ref can be receipt_number (str) or payment_id (int).
    """
    cur = conn.cursor()
    if str(receipt_ref).isdigit():
        cur.execute("""
            SELECT p.payment_id, p.receipt_number, p.amount, p.payment_date, p.payment_mode, p.remarks,
                   s.id, s.name, s.student_code, s.mobile, s.address,
                   c.id, c.course_name, c.duration,
                   a.id, a.total_fee, a.fees_paid, a.remaining_fee, a.academic_year, a.batch_timing
            FROM fee_payments p
            JOIN students s ON p.student_id = s.id
            JOIN admissions a ON p.admission_id = a.id
            JOIN courses c ON a.course_id = c.id
            WHERE p.payment_id = %s
        """, (int(receipt_ref),))
    else:
        cur.execute("""
            SELECT p.payment_id, p.receipt_number, p.amount, p.payment_date, p.payment_mode, p.remarks,
                   s.id, s.name, s.student_code, s.mobile, s.address,
                   c.id, c.course_name, c.duration,
                   a.id, a.total_fee, a.fees_paid, a.remaining_fee, a.academic_year, a.batch_timing
            FROM fee_payments p
            JOIN students s ON p.student_id = s.id
            JOIN admissions a ON p.admission_id = a.id
            JOIN courses c ON a.course_id = c.id
            WHERE p.receipt_number = %s
        """, (str(receipt_ref),))

    row = cur.fetchone()
    cur.close()
    if not row:
        return None

    total_fee = float(row[15]) if row[15] is not None else 0.0
    paid_so_far = float(row[16]) if row[16] is not None else 0.0
    rem = total_fee - paid_so_far
    if rem < 0:
        rem = 0.0

    return {
        "payment_id": row[0],
        "receipt_number": row[1],
        "amount_paid": float(row[2]),
        "payment_date": row[3].strftime("%d-%b-%Y %I:%M %p") if row[3] else "N/A",
        "payment_mode": row[4] or "Cash",
        "remarks": row[5] or "Course Fee Payment",
        "student_id": row[6],
        "student_name": row[7],
        "student_code": row[8] or f"BCE-{row[6]:04d}",
        "mobile": row[9],
        "address": row[10] or "Kedgaon, Ahilyanagar",
        "course_id": row[11],
        "course_name": row[12],
        "duration": row[13] or "3 Months",
        "admission_id": row[14],
        "total_fee": total_fee,
        "total_paid": paid_so_far,
        "remaining_fee": rem,
        "academic_year": row[18] or "2026",
        "batch_timing": row[19] or "Standard Batch",
        "status": "FULLY PAID" if rem <= 0 and total_fee > 0 else "PARTIAL PAYMENT"
    }

def generate_receipt_pdf(receipt):
    """
    Generates a professional fee receipt PDF using ReportLab.
    Returns bytes buffer.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )

    styles = getSampleStyleSheet()
    
    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=17,
        leading=22,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#004d40')
    )
    
    sub_style = ParagraphStyle(
        'DocSub',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=12,
        leading=16,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#d97706')
    )
    
    tagline_style = ParagraphStyle(
        'Tagline',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=11,
        alignment=TA_CENTER,
        textColor=colors.HexColor('#475569')
    )
    
    badge_style = ParagraphStyle(
        'Badge',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=11,
        leading=14,
        alignment=TA_CENTER,
        textColor=colors.white
    )

    cell_style = ParagraphStyle(
        'Cell',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor('#1e293b')
    )

    cell_bold = ParagraphStyle(
        'CellBold',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor('#0f172a')
    )

    elements = []

    # Outer Header Table with Logo (if available)
    logo_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'assets', 'Logo.png')
    
    header_text = [
        Paragraph("BALAJI COMPUTER EDUCATION", title_style),
        Paragraph("& ADITYA TYPING INSTITUTE", sub_style),
        Paragraph("Govt. Regd. Computer Training & Vocational Skill Center | ISO 9001:2015 Certified", tagline_style),
        Paragraph("Opp. State Bank of India, Pune-Nagar Highway, Kedgaon, Ahilyanagar | Tel: +91 9370055057", tagline_style)
    ]

    if os.path.exists(logo_path):
        try:
            img = Image(logo_path, width=65, height=65)
            header_table = Table([[img, header_text]], colWidths=[75, 445])
            header_table.setStyle(TableStyle([
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                ('ALIGN', (0,0), (0,0), 'CENTER'),
            ]))
            elements.append(header_table)
        except Exception:
            for p in header_text:
                elements.append(p)
    else:
        for p in header_text:
            elements.append(p)

    elements.append(Spacer(1, 10))
    elements.append(HRFlowable(width="100%", thickness=2, color=colors.HexColor('#009688'), spaceBefore=2, spaceAfter=8))

    # Receipt Title Bar
    title_bar_data = [
        [
            Paragraph("<b>FEE PAYMENT RECEIPT</b>", ParagraphStyle('RT', parent=cell_bold, fontSize=11, textColor=colors.HexColor('#004d40'))),
            Paragraph(f"<b>STATUS: {receipt['status']}</b>", ParagraphStyle('RS', parent=cell_bold, fontSize=10, alignment=TA_RIGHT, textColor=colors.HexColor('#166534') if 'FULLY' in receipt['status'] else colors.HexColor('#9a3412')))
        ]
    ]
    tb = Table(title_bar_data, colWidths=[260, 260])
    tb.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f0fdfa')),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('LEFTPADDING', (0,0), (-1,-1), 8),
        ('RIGHTPADDING', (0,0), (-1,-1), 8),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor('#99f6e4'))
    ]))
    elements.append(tb)
    elements.append(Spacer(1, 10))

    # Student & Receipt Metadata Grid
    meta_data = [
        [
            Paragraph("<b>Receipt No:</b>", cell_bold), Paragraph(f"<b>{receipt['receipt_number']}</b>", cell_style),
            Paragraph("<b>Payment Date:</b>", cell_bold), Paragraph(receipt['payment_date'], cell_style)
        ],
        [
            Paragraph("<b>Student ID:</b>", cell_bold), Paragraph(f"<b>{receipt['student_code']}</b>", cell_style),
            Paragraph("<b>Student Name:</b>", cell_bold), Paragraph(f"<b>{receipt['student_name']}</b>", cell_style)
        ],
        [
            Paragraph("<b>Course Enrolled:</b>", cell_bold), Paragraph(f"<b>{receipt['course_name']}</b>", cell_style),
            Paragraph("<b>Course Duration:</b>", cell_bold), Paragraph(receipt['duration'], cell_style)
        ],
        [
            Paragraph("<b>Batch Timing:</b>", cell_bold), Paragraph(receipt['batch_timing'], cell_style),
            Paragraph("<b>Academic Year:</b>", cell_bold), Paragraph(receipt['academic_year'], cell_style)
        ],
        [
            Paragraph("<b>Contact Mobile:</b>", cell_bold), Paragraph(receipt['mobile'], cell_style),
            Paragraph("<b>Payment Mode:</b>", cell_bold), Paragraph(receipt['payment_mode'], cell_style)
        ]
    ]

    meta_table = Table(meta_data, colWidths=[105, 155, 105, 155])
    meta_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
        ('BACKGROUND', (0,0), (0,-1), colors.HexColor('#f8fafc')),
        ('BACKGROUND', (2,0), (2,-1), colors.HexColor('#f8fafc')),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#e2e8f0'))
    ]))
    elements.append(meta_table)
    elements.append(Spacer(1, 15))

    # Fee Particulars Table
    fee_headers = [
        Paragraph("<b>Sr.</b>", cell_bold),
        Paragraph("<b>Particulars / Description</b>", cell_bold),
        Paragraph("<b>Academic Year</b>", cell_bold),
        Paragraph("<b>Amount (INR)</b>", ParagraphStyle('AmtH', parent=cell_bold, alignment=TA_RIGHT))
    ]

    fee_rows = [
        fee_headers,
        [
            Paragraph("1", cell_style),
            Paragraph(f"Course Tuition Fee & Training Charges - {receipt['course_name']} ({receipt['remarks']})", cell_style),
            Paragraph(receipt['academic_year'], cell_style),
            Paragraph(f"Rs. {receipt['amount_paid']:,.2f}", ParagraphStyle('Amt', parent=cell_style, alignment=TA_RIGHT))
        ],
        [
            Paragraph("", cell_style),
            Paragraph("<b>Total Course Fee</b>", cell_bold),
            Paragraph("", cell_style),
            Paragraph(f"<b>Rs. {receipt['total_fee']:,.2f}</b>", ParagraphStyle('AmtB', parent=cell_bold, alignment=TA_RIGHT))
        ],
        [
            Paragraph("", cell_style),
            Paragraph("<b>Total Amount Paid (Cumulative)</b>", cell_bold),
            Paragraph("", cell_style),
            Paragraph(f"<b>Rs. {receipt['total_paid']:,.2f}</b>", ParagraphStyle('AmtB', parent=cell_bold, alignment=TA_RIGHT))
        ],
        [
            Paragraph("", cell_style),
            Paragraph("<b>Balance Remaining Due</b>", cell_bold),
            Paragraph("", cell_style),
            Paragraph(f"<b>Rs. {receipt['remaining_fee']:,.2f}</b>", ParagraphStyle('AmtR', parent=cell_bold, alignment=TA_RIGHT, textColor=colors.HexColor('#dc2626') if receipt['remaining_fee'] > 0 else colors.HexColor('#16a34a')))
        ]
    ]

    fee_table = Table(fee_rows, colWidths=[30, 290, 90, 110])
    fee_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#e0f2f1')),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
        ('BACKGROUND', (0,2), (-1,2), colors.HexColor('#f8fafc')),
        ('BACKGROUND', (0,3), (-1,3), colors.HexColor('#f0fdf4')),
        ('BACKGROUND', (0,4), (-1,4), colors.HexColor('#fff7ed') if receipt['remaining_fee'] > 0 else colors.HexColor('#f0fdf4'))
    ]))
    elements.append(fee_table)
    elements.append(Spacer(1, 10))

    # Amount in words
    in_words = number_to_words(receipt['amount_paid'])
    words_table = Table([[
        Paragraph(f"<b>Amount in Words:</b> <i>{in_words}</i>", cell_style)
    ]], colWidths=[520])
    words_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f1f5f9')),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('LEFTPADDING', (0,0), (-1,-1), 8),
        ('BOX', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1'))
    ]))
    elements.append(words_table)
    elements.append(Spacer(1, 25))

    # Terms & Signature Block
    sig_data = [
        [
            Paragraph("<b>Terms & Conditions:</b><br/>"
                      "1. Fees once paid are non-refundable & non-transferable.<br/>"
                      "2. Please preserve this computer generated receipt for records.<br/>"
                      "3. Certificate will be issued only after full clearance of fees.", 
                      ParagraphStyle('Terms', parent=styles['Normal'], fontSize=7.5, leading=10, textColor=colors.HexColor('#64748b'))),
            Paragraph("<b>For Balaji Computer Education & Aditya Typing</b><br/><br/><br/><br/>"
                      "____________________________________<br/>"
                      "<b>Authorized Signatory / Center Head</b>", 
                      ParagraphStyle('Sig', parent=styles['Normal'], fontSize=8.5, leading=12, alignment=TA_CENTER, textColor=colors.HexColor('#1e293b')))
        ]
    ]
    sig_table = Table(sig_data, colWidths=[310, 210])
    sig_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0)
    ]))
    elements.append(sig_table)

    doc.build(elements)
    buffer.seek(0)
    return buffer.getvalue()
