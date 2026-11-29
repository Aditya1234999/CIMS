import os
import re
import json
from decimal import Decimal
import requests
from dotenv import load_dotenv

# Load environment variables from .env if present
load_dotenv()
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), '.env'))

AI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("AI_API_KEY")

INSTITUTE_INFO = {
    "name": "Balaji Computer Education & Aditya Typing Institute",
    "address": "Opp. State Bank of India, Pune-Nagar Highway, Kedgaon, Ahilyanagar, Maharashtra 414005",
    "phone": "+91 9370055057 / +91 9393909090",
    "email": "balajicomputer.kedgaon@gmail.com",
    "hours": "Monday to Saturday: 7:00 AM to 9:30 PM (Sunday Closed)",
    "documents_required": [
        "Aadhaar Card Copy",
        "2 Recent Passport-size Photographs",
        "Previous Marksheet or School/College ID Card",
        "Residential Address Proof"
    ],
    "batch_timings": [
        "7:00 AM - 8:30 AM (Morning)",
        "8:30 AM - 10:00 AM (Morning)",
        "10:00 AM - 11:30 AM (Morning)",
        "11:30 AM - 1:00 PM (Noon)",
        "1:00 PM - 2:30 PM (Afternoon)",
        "2:30 PM - 4:00 PM (Afternoon)",
        "4:00 PM - 5:30 PM (Evening)",
        "5:30 PM - 7:00 PM (Evening)",
        "7:00 PM - 8:30 PM (Night)",
        "8:00 PM - 9:30 PM (Night)"
    ]
}

def call_gemini_api(prompt, system_instruction=None):
    """
    Calls the Gemini API if API key is provided.
    Falls back gracefully to None if unavailable.
    """
    if not AI_API_KEY:
        return None

    try:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={AI_API_KEY}"
        headers = {"Content-Type": "application/json"}
        
        contents = []
        if system_instruction:
            contents.append({"role": "user", "parts": [{"text": f"SYSTEM INSTRUCTION: {system_instruction}"}]})
            contents.append({"role": "model", "parts": [{"text": "Understood. I will strictly abide by these instructions and ground all responses in the provided facts."}]})
        
        contents.append({"role": "user", "parts": [{"text": prompt}]})
        
        payload = {
            "contents": contents,
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 800
            }
        }
        
        response = requests.post(url, headers=headers, json=payload, timeout=8)
        if response.status_code == 200:
            data = response.json()
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    return parts[0].get("text", "").strip()
    except Exception as e:
        print("Gemini API call notice (falling back to grounded rules engine):", e)
    
    return None

# ==============================================================================
# FEATURE 2: AI ADMISSION ASSISTANT
# ==============================================================================

def get_db_courses(conn):
    """Fetch live courses from PostgreSQL database."""
    cur = conn.cursor()
    cur.execute("SELECT id, course_name, duration, total_fee, description FROM courses ORDER BY id")
    rows = cur.fetchall()
    cur.close()
    courses = []
    for r in rows:
        courses.append({
            "id": r[0],
            "name": r[1],
            "course_name": r[1],
            "duration": r[2] or "3 Months",
            "fee": float(r[3]) if r[3] is not None else 0.0,
            "total_fee": float(r[3]) if r[3] is not None else 0.0,
            "description": r[4] or ""
        })
    return courses

def answer_admission_query(user_message, conn):
    """
    Answers questions about admissions, courses, fees, batch timings, and registration.
    Grounded in PostgreSQL course information and institute rules.
    """
    msg_lower = user_message.lower().strip()
    courses = get_db_courses(conn)
    
    # 1. Course specific lookups
    matched_course = None
    for c in courses:
        c_name = c["name"].lower()
        if c_name in msg_lower or (c_name == "advance excel" and "excel" in msg_lower) or (c_name == "computer typing" and "typing" in msg_lower):
            matched_course = c
            break

    # Check for direct Registration / Admission intent
    if any(k in msg_lower for k in ["register", "sign up", "registration", "take admission", "admission", "enroll", "enrollment", "apply", "join"]):
        if matched_course:
            reply_text = f"Excellent! We would love to welcome you to the **{matched_course['name']}** course at {INSTITUTE_INFO['name']}! The course duration is **{matched_course['duration']}** with a total fee of **₹{int(matched_course['fee'])}**.\n\nYou can complete your online registration in just 2 minutes:"
        else:
            reply_text = f"Welcome to **{INSTITUTE_INFO['name']}**! You can easily register online for any of our certified computer courses (MSCIT, Computer Typing, Tally with GST, Advance Excel).\n\nClick the button below to open the Student Registration form:"
            
        return {
            "reply": reply_text,
            "action": "register",
            "action_label": "Register as Student",
            "action_url": "/student/register",
            "suggestions": ["What documents are required?", "Show batch timings", "What is MSCIT?"]
        }

    # Check for Enquiry / Contact intent
    if any(k in msg_lower for k in ["contact", "phone", "number", "mobile", "address", "location", "where is", "timing", "hours"]):
        reply_text = (
            f"**{INSTITUTE_INFO['name']}**\n\n"
            f"📍 **Address:** {INSTITUTE_INFO['address']}\n"
            f"📞 **Phone:** {INSTITUTE_INFO['phone']}\n"
            f"✉️ **Email:** {INSTITUTE_INFO['email']}\n"
            f"🕒 **Working Hours:** {INSTITUTE_INFO['hours']}\n\n"
            f"Feel free to visit us or reach out via phone/WhatsApp for personal counseling!"
        )
        return {
            "reply": reply_text,
            "action": "enquiry",
            "action_label": "Submit Admission Enquiry",
            "suggestions": ["View all courses", "How to take admission?", "Register as Student"]
        }

    # Check for Documents Required
    if any(k in msg_lower for k in ["document", "documents", "eligibility", "require", "needed"]):
        docs = "\n".join([f"• {d}" for d in INSTITUTE_INFO["documents_required"]])
        reply_text = (
            f"Here are the documents required for admission at **{INSTITUTE_INFO['name']}**:\n\n"
            f"{docs}\n\n"
            f"You can submit these documents in person at the center or upload them during verification."
        )
        return {
            "reply": reply_text,
            "action": "register",
            "action_label": "Proceed to Registration",
            "action_url": "/student/register",
            "suggestions": ["What are the course fees?", "Show batch timings", "Register as Student"]
        }

    # Check for Batch Timings
    if any(k in msg_lower for k in ["batch", "timing", "time", "slots", "schedule"]):
        timings_str = "\n".join([f"• {t}" for t in INSTITUTE_INFO["batch_timings"][:6]]) + f"\n• ...and evening batches up to 9:30 PM."
        reply_text = (
            f"We offer flexible morning, afternoon, and evening batches to suit students and working professionals:\n\n"
            f"{timings_str}\n\n"
            f"Each batch has a maximum capacity of 30 students to ensure individual computer workstation access and personal attention."
        )
        return {
            "reply": reply_text,
            "action": "register",
            "action_label": "Select Batch & Register",
            "action_url": "/student/register",
            "suggestions": ["What are the courses available?", "What is Tally?", "Register as Student"]
        }

    # Specific Course Inquiry
    if matched_course:
        course_name = matched_course["name"]
        fee_str = f"₹{int(matched_course['fee'])}"
        dur_str = matched_course["duration"]
        desc_str = matched_course["description"]
        
        # Check if asking specifically about fee or duration
        if any(k in msg_lower for k in ["fee", "fees", "cost", "price", "charge"]):
            reply_text = f"The total fee for **{course_name}** is **{fee_str}**.\nCourse Duration: **{dur_str}**.\nInstallment facilities and flexible batch timings are available!"
        elif any(k in msg_lower for k in ["duration", "how long", "month", "months", "weeks"]):
            reply_text = f"The duration for **{course_name}** is **{dur_str}**.\nTotal Course Fee: **{fee_str}**."
        else:
            reply_text = (
                f"**{course_name}**\n\n"
                f"• **Duration:** {dur_str}\n"
                f"• **Total Fees:** {fee_str}\n"
                f"• **Overview:** {desc_str}\n\n"
                f"Would you like to know about available batch timings, fee installments, or admission procedure?"
            )
            
        return {
            "reply": reply_text,
            "action": "register",
            "action_label": f"Enroll in {course_name}",
            "action_url": "/student/register",
            "suggestions": ["What batches are available?", "What documents are required?", "Register as Student"]
        }

    # List all courses
    if any(k in msg_lower for k in ["course", "courses", "offer", "available", "programs"]):
        c_lines = []
        for c in courses:
            c_lines.append(f"• **{c['name']}** — Duration: {c['duration']}, Fees: ₹{int(c['fee'])}")
        courses_text = "\n".join(c_lines)
        reply_text = (
            f"**Courses Offered at {INSTITUTE_INFO['name']}:**\n\n"
            f"{courses_text}\n\n"
            f"All courses include hands-on practical training, comprehensive study material, and official certification upon completion."
        )
        return {
            "reply": reply_text,
            "action": "register",
            "action_label": "Register Now",
            "action_url": "/student/register",
            "suggestions": ["Tell me about MSCIT", "Tell me about Computer Typing", "Show batch timings"]
        }

    # If Gemini API is available, try generative enhancement with grounded system facts
    if AI_API_KEY:
        courses_summary = ", ".join([f"{c['name']} (Fees: ₹{int(c['fee'])}, Duration: {c['duration']})" for c in courses])
        system_instruction = (
            f"You are the official AI Admission Assistant for {INSTITUTE_INFO['name']}. "
            f"Strictly answer only based on these factual details:\n"
            f"- Courses: {courses_summary}\n"
            f"- Address: {INSTITUTE_INFO['address']}\n"
            f"- Phone: {INSTITUTE_INFO['phone']}\n"
            f"- Hours: {INSTITUTE_INFO['hours']}\n"
            f"- Documents Required: {', '.join(INSTITUTE_INFO['documents_required'])}\n"
            f"Be professional, polite, and encouraging. Never invent fees or courses."
        )
        ai_reply = call_gemini_api(user_message, system_instruction)
        if ai_reply:
            return {
                "reply": ai_reply,
                "action": "register",
                "action_label": "Register as Student",
                "action_url": "/student/register",
                "suggestions": ["What courses are available?", "What are the fees?", "How to take admission?"]
            }

    # Default friendly greeting / help message
    return {
        "reply": (
            f"Hello and welcome to **{INSTITUTE_INFO['name']}**! 🎓\n\n"
            f"I can help you with:\n"
            f"• Available courses (MSCIT, Typing, Tally, Excel)\n"
            f"• Course fees & duration\n"
            f"• Batch timings & morning/evening slots\n"
            f"• Admission procedure & required documents\n\n"
            f"What would you like to know?"
        ),
        "suggestions": ["What courses are available?", "What is MSCIT?", "Show batch timings", "Register as Student"]
    }

# ==============================================================================
# FEATURE 1: AI FEE ASSISTANT (AUTHENTICATED STUDENT)
# ==============================================================================

def get_student_fee_data(student_id, conn):
    """
    Fetches real-time student, course, admission, and fee payment history from PostgreSQL.
    """
    cur = conn.cursor()
    # 1. Student & Admission details
    cur.execute("""
        SELECT s.id, s.name, s.student_code, s.mobile,
               c.id, c.course_name, c.duration,
               a.id, a.total_fee, a.fees_paid, a.remaining_fee, a.academic_year, a.batch_timing, a.typing_mode
        FROM students s
        LEFT JOIN admissions a ON s.id = a.student_id
        LEFT JOIN courses c ON a.course_id = c.id
        WHERE s.id = %s
        ORDER BY a.id DESC LIMIT 1
    """, (student_id,))
    row = cur.fetchone()
    if not row:
        cur.close()
        return None

    adm_id = row[7]
    total_fee = float(row[8]) if row[8] is not None else 0.0
    fees_paid = float(row[9]) if row[9] is not None else 0.0
    remaining = total_fee - fees_paid
    if remaining < 0:
        remaining = 0.0

    # 2. Payment history
    payments = []
    if adm_id:
        cur.execute("""
            SELECT payment_id, receipt_number, amount, payment_date, payment_mode, remarks
            FROM fee_payments
            WHERE student_id = %s OR admission_id = %s
            ORDER BY payment_id ASC
        """, (student_id, adm_id))
        for p in cur.fetchall():
            payments.append({
                "payment_id": p[0],
                "receipt_number": p[1],
                "amount": float(p[2]),
                "date": p[3].strftime("%d-%b-%Y") if p[3] else "N/A",
                "mode": p[4] or "Cash",
                "remarks": p[5] or ""
            })

    cur.close()
    return {
        "student_id": row[0],
        "name": row[1],
        "student_code": row[2] or f"BCE-{row[0]:04d}",
        "mobile": row[3],
        "course_id": row[4],
        "course_name": row[5] or "Not Enrolled",
        "duration": row[6] or "3 Months",
        "admission_id": adm_id,
        "total_fee": total_fee,
        "fees_paid": fees_paid,
        "remaining_fee": remaining,
        "academic_year": row[11],
        "batch_timing": row[12],
        "typing_mode": row[13],
        "payments": payments,
        "is_cleared": remaining <= 0 and total_fee > 0
    }

def answer_fee_query(student_id, user_message, conn):
    """
    Answers fee questions strictly using actual PostgreSQL database records.
    Never invents or fabricates financial figures.
    """
    data = get_student_fee_data(student_id, conn)
    if not data:
        return {
            "reply": "We could not find active admission or fee records for your student account. Please contact the institute office.",
            "suggestions": ["Show my course", "Contact office"]
        }

    msg_lower = user_message.lower().strip()
    name = data["name"]
    course = data["course_name"]
    total = int(data["total_fee"])
    paid = int(data["fees_paid"])
    remaining = int(data["remaining_fee"])
    payments = data["payments"]
    latest_receipt = payments[-1] if payments else None

    # Intent 1: Remaining Fee / How much do I have to pay / Dues
    if any(k in msg_lower for k in ["remaining", "have to pay", "pending", "balance", "due", "dues", "how much to pay"]):
        if remaining <= 0 and total > 0:
            reply_text = (
                f"Great news, **{name}**! 🎉\n\n"
                f"You have **no remaining fee balance**. Your total course fee of **₹{total}** for **{course}** is **fully paid**!"
            )
            buttons = []
            if latest_receipt:
                buttons.append({
                    "label": f"View Latest Receipt ({latest_receipt['receipt_number']})",
                    "url": f"/student/receipt/{latest_receipt['receipt_number']}"
                })
            return {
                "reply": reply_text,
                "buttons": buttons,
                "suggestions": ["Show payment history", "Download fee receipt", "Certificate status"]
            }
        else:
            reply_text = (
                f"Hello **{name}**,\n\n"
                f"Your total course fee for **{course}** is **₹{total}**.\n"
                f"You have paid **₹{paid}**, and your **remaining balance is ₹{remaining}**.\n\n"
                f"You can pay the remaining installment at the institute office during office hours."
            )
            return {
                "reply": reply_text,
                "suggestions": ["How much have I paid?", "Show payment history", "Get latest receipt"]
            }

    # Intent 2: Total fee / Course fee
    if any(k in msg_lower for k in ["total fee", "course fee", "what is fee", "total amount"]):
        reply_text = (
            f"**Fee Breakdown for {name}:**\n\n"
            f"• **Course:** {course}\n"
            f"• **Total Course Fee:** ₹{total}\n"
            f"• **Amount Paid so far:** ₹{paid}\n"
            f"• **Remaining Balance:** ₹{remaining}\n"
            f"• **Status:** {'✅ Fully Paid' if remaining <= 0 and total > 0 else '⚠️ Partial Payment'}"
        )
        return {
            "reply": reply_text,
            "suggestions": ["Show payment history", "Get latest receipt", "How much have I paid?"]
        }

    # Intent 3: Payment history / Installment information
    if any(k in msg_lower for k in ["history", "installment", "installments", "transactions", "statement"]):
        if not payments:
            reply_text = f"No individual payment records were found for {name}. Total recorded paid amount is ₹{paid}."
            return {"reply": reply_text, "suggestions": ["What is my remaining fee?", "Get latest receipt"]}
        
        hist_lines = []
        for idx, p in enumerate(payments, 1):
            hist_lines.append(f"{idx}. **Receipt:** `{p['receipt_number']}` | **Date:** {p['date']} | **Amount:** ₹{int(p['amount'])} ({p['mode']})")
        
        hist_str = "\n".join(hist_lines)
        reply_text = (
            f"**Payment History for {name} ({course}):**\n\n"
            f"{hist_str}\n\n"
            f"• **Total Paid:** ₹{paid}\n"
            f"• **Remaining Due:** ₹{remaining}"
        )
        buttons = []
        if latest_receipt:
            buttons.append({
                "label": f"Download Latest Receipt ({latest_receipt['receipt_number']})",
                "url": f"/student/receipt/pdf/{latest_receipt['receipt_number']}"
            })
        return {
            "reply": reply_text,
            "buttons": buttons,
            "suggestions": ["What is my remaining fee?", "Get latest receipt", "How much have I paid?"]
        }

    # Intent 4: How much have I paid / Paid fee summary
    if any(k in msg_lower for k in ["how much have i paid", "paid so far", "paid amount", "my payment", "paid fee"]):
        reply_text = (
            f"You have paid a total of **₹{paid}** out of **₹{total}** for **{course}**.\n\n"
            f"Remaining balance: **₹{remaining}**."
        )
        buttons = []
        if latest_receipt:
            buttons.append({
                "label": f"View Latest Receipt ({latest_receipt['receipt_number']})",
                "url": f"/student/receipt/{latest_receipt['receipt_number']}"
            })
        return {
            "reply": reply_text,
            "buttons": buttons,
            "suggestions": ["Show payment history", "What is my remaining fee?", "Get latest receipt"]
        }

    # Intent 5: Receipt request / Latest receipt / Generate receipt
    if any(k in msg_lower for k in ["receipt", "receipts", "invoice", "bill"]):
        if not latest_receipt:
            if paid > 0:
                # Provide admission fee receipt
                reply_text = f"Your recorded payment is **₹{paid}** for **{course}**. Your receipt is being prepared by the institute office."
            else:
                reply_text = f"You have not made any payments yet for **{course}**. No receipt is available."
            return {"reply": reply_text, "suggestions": ["How much do I have to pay?", "What is my remaining fee?"]}

        reply_text = (
            f"Here is your latest fee receipt details:\n\n"
            f"• **Receipt Number:** `{latest_receipt['receipt_number']}`\n"
            f"• **Payment Date:** {latest_receipt['date']}\n"
            f"• **Amount Paid:** ₹{int(latest_receipt['amount'])}\n"
            f"• **Payment Mode:** {latest_receipt['mode']}\n"
            f"• **Total Course Fee:** ₹{total}\n"
            f"• **Remaining Balance:** ₹{remaining}\n\n"
            f"Click below to view or download your official PDF receipt:"
        )
        buttons = [
            {
                "label": "📄 View Receipt",
                "url": f"/student/receipt/{latest_receipt['receipt_number']}"
            },
            {
                "label": "⬇️ Download PDF Receipt",
                "url": f"/student/receipt/pdf/{latest_receipt['receipt_number']}"
            }
        ]
        return {
            "reply": reply_text,
            "buttons": buttons,
            "suggestions": ["Show payment history", "What is my remaining fee?", "How much have I paid?"]
        }

    # Gemini generative fallback with grounded financial variables
    if AI_API_KEY:
        system_instruction = (
            f"You are the official AI Fee Assistant for {INSTITUTE_INFO['name']}. "
            f"Answer the student {name} (Course: {course}). "
            f"Strictly use only these factual database figures:\n"
            f"- Total Course Fee: ₹{total}\n"
            f"- Fees Paid: ₹{paid}\n"
            f"- Remaining Balance: ₹{remaining}\n"
            f"- Latest Receipt: {latest_receipt['receipt_number'] if latest_receipt else 'None'}\n"
            f"Never invent or guess numbers. If asked about fees, always state these exact figures."
        )
        ai_reply = call_gemini_api(user_message, system_instruction)
        if ai_reply:
            buttons = []
            if latest_receipt:
                buttons.append({
                    "label": "View Latest Receipt",
                    "url": f"/student/receipt/{latest_receipt['receipt_number']}"
                })
            return {
                "reply": ai_reply,
                "buttons": buttons,
                "suggestions": ["How much do I have to pay?", "Show payment history", "Get latest receipt"]
            }

    # Default overview
    reply_text = (
        f"Hello **{name}**! 👋\n\n"
        f"I am your **AI Fee Assistant** for **{course}**.\n\n"
        f"• **Total Fee:** ₹{total}\n"
        f"• **Paid:** ₹{paid}\n"
        f"• **Remaining:** ₹{remaining}\n\n"
        f"How can I assist you with your fees today?"
    )
    return {
        "reply": reply_text,
        "suggestions": ["How much do I have to pay?", "Show payment history", "Show remaining fees", "Get latest receipt"]
    }
