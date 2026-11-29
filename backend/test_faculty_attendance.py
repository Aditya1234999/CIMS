import unittest
import sys
import os

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from app import app, get_db
from services.attendance_service import (
    save_daily_attendance,
    get_student_attendance_summary,
    get_faculty_attendance_sheet,
    get_recent_attendance_logs
)

class TestFacultyAttendanceSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        app.config['WTF_CSRF_ENABLED'] = False
        cls.client = app.test_client()

    def setUp(self):
        # Clean attendance table before each test
        conn = get_db()
        cur = conn.cursor()
        cur.execute("DELETE FROM attendance;")
        conn.commit()
        conn.close()

    def test_01_faculty_login_page_renders(self):
        res = self.client.get('/faculty/login')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Faculty Sign In", res.data)
        self.assertIn(b"faculty", res.data)
        self.assertIn(b"123", res.data)

    def test_02_faculty_login_success_and_logout(self):
        # Invalid credentials test
        res_fail = self.client.post('/faculty/login', data={'username': 'faculty', 'password': 'wrongpassword'})
        self.assertIn(b"Invalid credentials", res_fail.data)

        # Valid credentials test (username 'faculty', password '123')
        res = self.client.post('/faculty/login', data={'username': 'faculty', 'password': '123'}, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Day-Wise Attendance Marking Sheet", res.data)
        self.assertIn(b"Faculty Instructor", res.data)

        # Logout test
        res_out = self.client.get('/faculty/logout', follow_redirects=True)
        self.assertIn(b"Faculty Sign In", res_out.data)

    def test_03_faculty_route_protection(self):
        # Without logging in, dashboard must redirect to login
        res = self.client.get('/faculty/dashboard', follow_redirects=False)
        self.assertEqual(res.status_code, 302)
        self.assertIn('/faculty/login', res.headers.get('Location', ''))

    def test_04_day_wise_attendance_marking_and_saving(self):
        # Login as faculty
        self.client.post('/faculty/login', data={'username': 'faculty', 'password': '123'}, follow_redirects=True)

        # Mark attendance for 2026-10-02 for students 6, 9, 10
        # Student 6: Present
        # Student 9: Present
        # Student 10: Absent
        post_data = {
            'attendance_date': '2026-10-02',
            'status_6': 'Present',
            'status_9': 'Present',
            'status_10': 'Absent'
        }
        res_save = self.client.post('/faculty/attendance/save', data=post_data, follow_redirects=True)
        self.assertEqual(res_save.status_code, 200)
        self.assertIn(b"Attendance saved successfully", res_save.data)

        # Verify records in database
        conn = get_db()
        cur = conn.cursor()
        cur.execute("SELECT student_id, date, status, marked_by FROM attendance ORDER BY student_id;")
        rows = cur.fetchall()
        conn.close()

        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0][0], 6)
        self.assertEqual(rows[0][2], "Present")
        self.assertEqual(rows[1][0], 9)
        self.assertEqual(rows[1][2], "Present")
        self.assertEqual(rows[2][0], 10)
        self.assertEqual(rows[2][2], "Absent")

    def test_05_dynamic_student_attendance_calculation_not_88(self):
        """
        Confirms student dashboard computes real dynamic attendance percentage
        based on day-wise records marked by faculty, eliminating the static 88%.
        """
        # Save day 1 attendance (2026-10-01)
        save_daily_attendance("2026-10-01", {
            6: "Present",
            9: "Present",
            10: "Absent"
        }, marked_by="Faculty Instructor")

        # Save day 2 attendance (2026-10-02)
        save_daily_attendance("2026-10-02", {
            6: "Present",
            9: "Absent",
            10: "Absent"
        }, marked_by="Faculty Instructor")

        # Student 6: 2 classes, 2 present -> 100%
        sum6 = get_student_attendance_summary(6)
        self.assertEqual(sum6["total_conducted"], 2)
        self.assertEqual(sum6["present_count"], 2)
        self.assertEqual(sum6["attendance_pct"], 100)

        # Student 9: 2 classes, 1 present, 1 absent -> 50%
        sum9 = get_student_attendance_summary(9)
        self.assertEqual(sum9["total_conducted"], 2)
        self.assertEqual(sum9["present_count"], 1)
        self.assertEqual(sum9["absent_count"], 1)
        self.assertEqual(sum9["attendance_pct"], 50)

        # Student 10: 2 classes, 0 present, 2 absent -> 0%
        sum10 = get_student_attendance_summary(10)
        self.assertEqual(sum10["total_conducted"], 2)
        self.assertEqual(sum10["present_count"], 0)
        self.assertEqual(sum10["absent_count"], 2)
        self.assertEqual(sum10["attendance_pct"], 0)

        # Check Student 9 logged in on Student Dashboard
        self.client.post('/student/login', data={'username': 'bce-0009', 'password': 'student123'}, follow_redirects=True)
        res_dash = self.client.get('/student/dashboard')
        self.assertEqual(res_dash.status_code, 200)

        # Confirms dashboard renders 50% for Student 9 (and NOT hardcoded 88%)
        self.assertIn(b"50%", res_dash.data)
        self.assertNotIn(b"88%", res_dash.data)
        self.assertIn(b"2026", res_dash.data)
        self.assertIn(b"Faculty Instructor", res_dash.data)

    def test_06_portal_navigation_links(self):
        # Homepage has Faculty Login link
        res_home = self.client.get('/')
        self.assertIn(b"/faculty/login", res_home.data)
        self.assertIn(b"Faculty Login", res_home.data)

        # Admin login page has Faculty Login link
        res_alogin = self.client.get('/login')
        self.assertIn(b"/faculty/login", res_alogin.data)

        # Student login page has Faculty Login link
        res_slogin = self.client.get('/student/login')
        self.assertIn(b"/faculty/login", res_slogin.data)

if __name__ == '__main__':
    unittest.main()
