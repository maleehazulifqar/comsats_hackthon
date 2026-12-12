# University Chaos: Smart Registration & Fee Portal (CITE 2026)

Flask + SQLAlchemy backend, HTML/JS frontend. Local database SQLite hai; Supabase (PostgreSQL) par baad mein sirf `DATABASE_URL` badalna hai.

## Setup (VS Code / PowerShell)

```powershell
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python seed.py
python run.py
```

Browser: http://127.0.0.1:5000 (health: http://127.0.0.1:5000/health)

Optional: `.env.example` ko `.env` naam se copy karein aur values badlein.

## Dummy accounts

| Role    | Login                          | Password   | Notes |
|---------|--------------------------------|------------|-------|
| Admin   | admin@uni.edu                  | admin123   | |
| Teacher | teacher@uni.edu                | student123 | |
| Student | ABB-2026-001 / 002             | student123 | unpaid challan, registration blocked |
| Student | ABB-2026-003                   | student123 | fee defaulter |
| Student | ABB-2026-004 .. 010            | student123 | fee paid, registered courses |

Demo ke liye:
- CS201 (3 seats) full hai: ABB-2026-009 se register karein, waitlist ho jayega.
- Slots: 001-004 abhi, 005-008 ~4 min baad, 009-010 ~9 min baad khulenge.
- Date sheet mein CS101 aur CS102 ka deliberate clash hai. Admin > Exams mein "Change time" se CS102 ka time badal kar (jaise 2026-12-20T13:00) "Publish date sheet" karein. Room clash aur student clash dono check hote hain.
- Online quiz (CS101) student ABB-2026-004 se "Date Sheet" page par "Take Exam" se de sakte hain.

## Pages

Public: Login, Verify Challan. Student: Dashboard, Fee, Register, My Courses, Date Sheet, Exam, Results. Admin: Dashboard, Courses, Challans, Window & Reports, Exams, Results.

## Load test (registration day)

Server chal raha ho, phir doosre terminal mein:

```powershell
cd backend
python load_test.py
```

Expected output: `Succeeded (registered): 5` aur `RESULT: PASS (exactly 5 succeeded)`. 50 requests ek hi moment par 5-seat course par jati hain.

## Registration-day techniques used

1. Atomic seat update: `UPDATE courses SET enrolled_count = enrolled_count + 1 WHERE id = ? AND enrolled_count < total_seats` (read-then-write nahi). Rowcount 1 to seat mili, warna waitlist.
2. Unique constraint (student, course) duplicate registration rokta hai; ek hi transaction mein rollback hota hai.
3. Staggered registration slots (roll number ke hisaab se), har slot ka time server par enforce hota hai.
4. Course list cache (5 seconds) aur pagination.
5. Rate limiting: login (IP), registration (user).
6. Indexes: roll number, email, challan number, course code, foreign keys.
7. Lightweight responses: har endpoint sirf zaroori fields bhejta hai.
8. Frontend loading states, GET requests par retry, aur friendly error messages.

## Fraud prevention

- Challan number unique hai. Payment conditional update se hota hai (`WHERE status = 'generated'`), to double click ya refresh se duplicate payment nahi banti.
- Verification code sirf payment ke baad generate hota hai aur sirf paid challan ke liye verify hota hai.
- Admin challan reject kar sakta hai.

## Exams & results

- Online exam: sirf registered course ke students, sirf window mein, sirf fee paid ho to, sirf ek attempt. Start time server par store hota hai, refresh par timer reset nahi hota. Late submission reject hota hai aur saved answers auto-submit hote hain. Correct answers browser ko kabhi nahi bheje jate.
- Date sheet clash check: same room ya same students ka overlap reject hota hai. Publish se pehle bhi clash check chalta hai.
- Results admin publish karta hai. GPA/CGPA published results se credit-weighted hote hain.

### Grading scale (GPA)

| Percentage | Grade | Points |
|------------|-------|--------|
| 90 and above | A | 4.0 |
| 80 and above | B | 3.0 |
| 70 and above | C | 2.0 |
| 60 and above | D | 1.0 |
| below 60 | F | 0.0 |

Semester GPA = sum(points x credit hours) / sum(credit hours). Course ka percentage us course ke published exams ka average hota hai.

## Known limitations / next steps

- Email/in-app notifications ka alag log table nahi hai. "Revised" label date sheet par dikhta hai.
- Rate limiter in-memory hai (multi-process deploy par shared store chahiye).
- Staggered slots roll number se bante hain; CGPA-based slots baad mein.
- Real-time seat counter (Socket.IO) aur PDF/QR challan optional hain.
- Supabase par shift: `DATABASE_URL` badlein aur `psycopg2-binary` add karein.
