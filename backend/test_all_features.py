import os
import sys
import unittest
import json
import io

# Setup path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from app import app, get_db

class TestInstituteManagementSystem(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False
        self.client = app.test_client()

    # 1. PUBLIC ROUTES
    def test_public_pages(self):
        print("\n--- Testing Public Pages ---")
        res = self.client.get('/')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Balaji Computer Education', res.data)
        self.assertIn(b'Aditya Typing Institute', res.data)
        self.assertIn(b'Student Registration', res.data)

        res_login = self.client.get('/login')
        self.assertEqual(res_login.status_code, 200)

        res_slogin = self.client.get('/student/login')
        self.assertEqual(res_slogin.status_code, 200)

        res_sreg = self.client.get('/student/register')
        self.assertEqual(res_sreg.status_code, 200)
        print("[OK] Public pages (Home, Login, Student Login, Student Register) loaded successfully.")

    # 2. FEATURE 2: AI ADMISSION CHATBOT & ENQUIRY
    def test_ai_admission_chatbot(self):
        print("\n--- Testing Feature 2: AI Admission Chatbot ---")
        # Ask available courses
        res = self.client.post('/api/chat/admission', json={'message': 'What courses are available?'})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn('MSCIT', data['reply'])
        print("[OK] Admission bot answered available courses grounded in DB.")

        # Ask MSCIT
        res = self.client.post('/api/chat/admission', json={'message': 'What is MSCIT?'})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn('MSCIT', data['reply'])
        print("[OK] Admission bot answered specific course inquiry.")

        # Ask registration intent
        res = self.client.post('/api/chat/admission', json={'message': 'I want admission'})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data.get('action'), 'register')
        self.assertEqual(data.get('action_url'), '/student/register')
        print("[OK] Admission bot routed user to Student Registration.")

        # Submit admission enquiry
        res = self.client.post('/api/admission/enquiry', json={
            'name': 'Test Candidate',
            'mobile': '9876543210',
            'email': 'candidate@example.com',
            'course_name': 'MSCIT',
            'message': 'Inquiring about morning batch'
        })
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data.get('success'))
        print("[OK] Admission enquiry saved into PostgreSQL database.")

    # 3. FEATURE 3: SEPARATE ADMIN ACCESS & DASHBOARD
    def test_admin_flow(self):
        print("\n--- Testing Feature 3: Admin Flow & Role-based Auth ---")
        # Login with existing admin
        res = self.client.post('/login', data={'username': 'admin', 'password': '123'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Admin Dashboard', res.data)
        print("[OK] Admin login successful with session established.")

        # Admin dashboard access
        res_dash = self.client.get('/dashboard')
        self.assertEqual(res_dash.status_code, 200)
        self.assertIn(b'Certificates', res_dash.data)
        self.assertIn(b'AI Enquiries', res_dash.data)
        self.assertIn(b'Reports', res_dash.data)

        # Admin API: Certificates list
        res_certs = self.client.get('/api/admin/certificates')
        self.assertEqual(res_certs.status_code, 200)
        certs_list = res_certs.get_json()
        self.assertIsInstance(certs_list, list)
        self.assertGreater(len(certs_list), 0)
        print(f"[OK] Admin fetched {len(certs_list)} student records for certificate management.")

        # Admin API: Enquiries list
        res_enq = self.client.get('/api/admin/enquiries')
        self.assertEqual(res_enq.status_code, 200)
        enqs_list = res_enq.get_json()
        self.assertIsInstance(enqs_list, list)
        print(f"[OK] Admin fetched {len(enqs_list)} admission enquiries.")

        # Admin API: Reports overview
        res_rep = self.client.get('/api/admin/reports')
        self.assertEqual(res_rep.status_code, 200)
        rep = res_rep.get_json()
        self.assertIn('total_students', rep)
        self.assertIn('total_fees', rep)
        print(f"[OK] Admin reports loaded: {rep['total_students']} students, Rs. {rep['total_collected']} collected.")

    # 4. FEATURE 3: SEPARATE STUDENT ACCESS & DATA ISOLATION
    def test_student_flow(self):
        print("\n--- Testing Feature 3: Student Flow & Data Isolation ---")
        # Login with student 6 (Suyash Kapse / bce-0006)
        res = self.client.post('/student/login', data={'username': 'bce-0006', 'password': 'student123'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Suyash Kapse', res.data)
        self.assertIn(b'Student Dashboard', res.data)
        print("[OK] Student login successful, landed on Student Dashboard.")

        # Verify Student A cannot access Admin Dashboard
        res_denied = self.client.get('/dashboard', follow_redirects=False)
        self.assertIn(res_denied.status_code, [302, 403])
        print("[OK] Student access to Admin Dashboard correctly DENIED (302/403).")

        # Test View Receipt
        res_rcp = self.client.get('/student/receipt/RCP-0006-INIT')
        self.assertEqual(res_rcp.status_code, 200)
        self.assertIn(b'Fee Payment Receipt', res_rcp.data)
        self.assertIn(b'RCP-0006-INIT', res_rcp.data)
        print("[OK] Student fee receipt view rendered successfully.")

        # Test Download Receipt PDF
        res_pdf = self.client.get('/student/receipt/pdf/RCP-0006-INIT')
        self.assertEqual(res_pdf.status_code, 200)
        self.assertEqual(res_pdf.headers['Content-Type'], 'application/pdf')
        self.assertGreater(len(res_pdf.data), 1000)
        print(f"[OK] Official fee receipt PDF generated and downloaded ({len(res_pdf.data)} bytes).")

    # 5. FEATURE 1: AI FEE ASSISTANT (AUTHENTICATED STUDENT)
    def test_ai_fee_chatbot(self):
        print("\n--- Testing Feature 1: AI Fee Chatbot ---")
        # Login as student 9 (Pranav Kute - Total 5000, Paid 3000, Remaining 2000)
        self.client.post('/student/login', data={'username': 'bce-0009', 'password': 'student123'}, follow_redirects=True)

        # Query Remaining Fee
        res = self.client.post('/api/chat/fee', json={'message': 'What is my remaining fee?'})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn('2000', data['reply'])
        self.assertIn('5000', data['reply'])
        safe_reply = data['reply'][:90].encode('ascii', 'replace').decode('ascii')
        print(f"[OK] AI Fee bot accurately computed and answered remaining fees grounded in DB: '{safe_reply}...'")

        # Query Payment History
        res_hist = self.client.post('/api/chat/fee', json={'message': 'Show my payment history'})
        self.assertEqual(res_hist.status_code, 200)
        data_hist = res_hist.get_json()
        self.assertIn('Receipt', data_hist['reply'])
        print("[OK] AI Fee bot provided itemized payment history with receipt numbers.")

        # Query Latest Receipt
        res_rcp = self.client.post('/api/chat/fee', json={'message': 'Give me my latest fee receipt'})
        self.assertEqual(res_rcp.status_code, 200)
        data_rcp = res_rcp.get_json()
        self.assertTrue(len(data_rcp.get('buttons', [])) > 0)
        print(f"[OK] AI Fee bot provided {len(data_rcp['buttons'])} direct receipt action button(s).")

    # 6. FEATURE 4: AI COURSE-SPECIFIC CERTIFICATE GENERATION
    def test_certificate_generation(self):
        print("\n--- Testing Feature 4: AI Course-Specific Certificate Generation ---")
        # Student 10 (Dnyaneshwar Dushing - Computer Typing - Fully Paid 7000/7000)
        self.client.post('/student/login', data={'username': 'bce-0010', 'password': 'student123'}, follow_redirects=True)

        # View Certificate
        res_view = self.client.get('/student/certificate/view')
        self.assertEqual(res_view.status_code, 200)
        self.assertIn(b'CERTIFICATE OF EXCELLENCE', res_view.data)
        self.assertIn(b'Computer Typing', res_view.data)
        print("[OK] AI-enabled course-specific certificate viewed successfully for Computer Typing.")

        # Download Certificate PDF
        res_pdf = self.client.get('/student/certificate/pdf')
        self.assertEqual(res_pdf.status_code, 200)
        self.assertEqual(res_pdf.headers['Content-Type'], 'application/pdf')
        self.assertGreater(len(res_pdf.data), 5000)
        print(f"[OK] Official course-specific certificate PDF generated and downloaded ({len(res_pdf.data)} bytes).")

    # 7. SECURITY & UNAUTHORIZED ACCESS TESTS
    def test_security_isolation(self):
        print("\n--- Testing Security & Isolation ---")
        # Unauthenticated fee chat access
        self.client.get('/student/logout')
        res_unauth = self.client.post('/api/chat/fee', json={'message': 'How much fee?'})
        self.assertEqual(res_unauth.status_code, 401)
        print("[OK] Unauthenticated visitor access to Fee Chatbot correctly blocked (401).")

        # Student A cannot access Student B's receipt
        # Login as student 6
        self.client.post('/student/login', data={'username': 'bce-0006', 'password': 'student123'})
        # Try accessing receipt of student 10 (RCP-0010-INIT)
        res_forbidden = self.client.get('/student/receipt/RCP-0010-INIT')
        self.assertEqual(res_forbidden.status_code, 403)
        print("[OK] Student A accessing Student B's receipt correctly forbidden (403).")

if __name__ == '__main__':
    unittest.main()
