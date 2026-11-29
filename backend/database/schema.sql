CREATE TABLE IF NOT EXISTS admin (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    password VARCHAR(255) NOT NULL
);

INSERT INTO admin (username, password)
VALUES ('admin', '123')
ON CONFLICT (username) DO NOTHING;

CREATE TABLE IF NOT EXISTS courses (
    id SERIAL PRIMARY KEY,
    course_name VARCHAR(50) UNIQUE NOT NULL,
    total_fee NUMERIC(10,2) DEFAULT 0,
    duration VARCHAR(50) DEFAULT '3 Months',
    description TEXT
);

INSERT INTO courses (course_name, total_fee, duration, description) VALUES
('MSCIT', 5000, '3 Months', 'MS-CIT is an Information Technology literacy course encompassing basic computer concepts, MS Office, internet and digital skills.'),
('Computer Typing', 7000, '6 Months', 'Government recognized Computer Typing course in English, Marathi, and Hindi (30 wpm, 40 wpm, 50 wpm).'),
('Tally', 4000, '3 Months', 'Comprehensive Accounting with TallyPrime including GST, Inventory, Payroll, and Financial Accounting.'),
('Advance Excel', 5000, '3 Months', 'Advanced Excel covering VLOOKUP, XLOOKUP, Pivot Tables, Power Query, Macros, and Data Dashboards.')
ON CONFLICT (course_name) DO NOTHING;

CREATE TABLE IF NOT EXISTS students (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100),
    dob DATE,
    address TEXT,
    mobile VARCHAR(15),
    email VARCHAR(100),
    gender VARCHAR(20) DEFAULT 'Not Specified',
    student_code VARCHAR(50)
);

CREATE TABLE IF NOT EXISTS admissions (
    id SERIAL PRIMARY KEY,
    student_id INT REFERENCES students(id) ON DELETE CASCADE,
    course_id INT REFERENCES courses(id),
    fees_paid NUMERIC(10,2),
    total_fee NUMERIC(10,2),
    remaining_fee NUMERIC(10,2),
    academic_year VARCHAR(20),
    typing_mode VARCHAR(50),
    batch_timing VARCHAR(50),
    admission_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS student_accounts (
    id SERIAL PRIMARY KEY,
    username VARCHAR(100) UNIQUE NOT NULL,
    password VARCHAR(255),
    mobile VARCHAR(20),
    student_id INT REFERENCES students(id) ON DELETE CASCADE,
    email VARCHAR(100),
    password_hash VARCHAR(255),
    role VARCHAR(20) DEFAULT 'student'
);

CREATE TABLE IF NOT EXISTS faculty (
    faculty_id SERIAL PRIMARY KEY,
    faculty_name VARCHAR(100),
    specialization VARCHAR(150),
    contact VARCHAR(25),
    username VARCHAR(100) UNIQUE,
    password_hash VARCHAR(255),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS attendance (
    attendance_id SERIAL PRIMARY KEY,
    student_id INT REFERENCES students(id) ON DELETE CASCADE,
    date DATE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'Present',
    marked_by VARCHAR(100) DEFAULT 'faculty',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT attendance_student_date_unique UNIQUE (student_id, date)
);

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

CREATE TABLE IF NOT EXISTS chat_logs (
    id SERIAL PRIMARY KEY,
    user_type VARCHAR(20) DEFAULT 'guest',
    student_id INT,
    chatbot_type VARCHAR(50) NOT NULL,
    user_message TEXT NOT NULL,
    bot_response TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
