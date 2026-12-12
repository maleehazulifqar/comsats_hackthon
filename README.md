# Bogazici University - Smart Registration & Fee Portal (CITE 2026 "University Chaos")

A full Streamlit web app: students pay fees, register for courses (with fair seat handling and a waitlist),
take online exams, and see GPA/CGPA. Admins and teachers manage everything. All data is synthetic.

* **Stack:** Python 3.10+, Streamlit (UI), SQLite (database, WAL mode), PyJWT, segno (QR), fpdf2 (PDF).
* **Why Streamlit:** one `app.py` file deploys to Streamlit Community Cloud with no extra server.

```
app.py                  entry point (router, sidebar, access guard)
backend/                database, business rules, seed script, load test, self-test, PDFs
  db.py  security.py  services.py  seed.py  load_test.py  selftest.py  pdfs.py  config.py
frontend/               theme (CSS + animations), student pages, admin/teacher pages, public pages
screenshots/            23 screenshots (student, admin, verify, mobile)
.streamlit/config.toml  theme settings
```

## Setup and run (exact commands)

```bash
python -m venv venv
venv\Scripts\activate            # Windows      |  source venv/bin/activate   (Mac/Linux)
pip install -r requirements.txt
python -m backend.seed           # creates data/university.db with all demo data (also runs automatically on first start)
streamlit run app.py             # open http://localhost:8501
```

Copy `.env.example` to `.env` to change secrets, timezone or `APP_URL` (used inside QR codes). Defaults work out of the box.

## Seeded test accounts (developer reference only - NOT shown on the login page)

| Role | Login | Password | What it demonstrates |
|---|---|---|---|
| Admin | `admin@uni.edu` | `admin123` | everything admin |
| Teacher | `teacher@uni.edu` | `student123` | exams + marks for own courses |
| Student | `ABB-2026-001`, `ABB-2026-002` | `student123` | **unpaid** challan (registration blocked until paid) |
| Student | `ABB-2026-003` | `student123` | unpaid **and fee-defaulter flag** |
| Student | `ABB-2026-004` ... `010` | `student123` | paid, registered in courses, can take the online quiz |

The login page is a normal sign-in form: there are no demo or one-click login buttons in the UI.

### Demo script for judges (5 minutes)
1. Log in as **001**, click Register -> "fee is unpaid". Pay on Fee & Challan (animated stamp + QR + code). Register again -> works.
2. **CS201** has 3 seats and is full; student **007** is already on its waitlist (student 009 can join it too). Log in as **004**, open Course Registration, *Drop course* on CS201 -> 007 gets the seat automatically. Log in as 007 and open Notifications.
3. Admin -> **Load Test Arena** -> "Fire 50 simultaneous requests" -> exactly 5 succeed.
4. Admin -> **Judge Test Panel** -> one click runs all 35 edge-case checks.
5. Admin -> **Exams & Date Sheet**: the seeded clash (CS101/CS102, Hall-A) blocks publishing. Move CS102 to another time, publish. Edit again -> entry is marked *Revised* and students get a notification.
6. Student 004 -> **Take Exam** (online quiz). Refresh the browser mid-exam: answers and timer survive.
7. Public **Verify Challan**: genuine, wrong code, fake number.

Slots: roll 001-004 open immediately, 005-008 two minutes later, 009-010 four minutes later (admin: Window & Reports -> *Restart slot demo*).
Admin Dashboard -> *Reset demo data* re-seeds everything and keeps everyone logged in.

## Load test (registration day)

```bash
python -m backend.load_test
```
Expected output:
```
Firing 50 simultaneous registration requests at a 5-seat course...
  Succeeded (registered): 5
  Waitlisted            : 45
  Database enrolled_count = 5, registered rows = 5
RESULT: PASS (exactly 5 succeeded)
```
It builds a throw-away database, releases 50 threads through a barrier, and each calls the same `register_course()` the Register button calls.
The same test runs inside the app (Admin -> Load Test Arena). The full edge-case suite: `python -m backend.selftest` (35 checks).

## Registration-day techniques used (7)
1. **Atomic seat claim** - `UPDATE courses SET enrolled_count = enrolled_count + 1 WHERE id=? AND enrolled_count < total_seats`; the row count says if you won. No read-then-write. Writers also queue through `BEGIN IMMEDIATE`.
2. **Staggered registration slots** - by roll number (4 students per slot, one slot every 2 minutes); the student sees a live countdown and early access is blocked on the server.
3. **Database indexes** - roll number, email, challan number, course code, and foreign keys.
4. **Course list cache** - 5-second TTL, cleared on every seat change.
5. **Rate limiting** - login (per account and per session), registration (per student), challan verification.
6. **Pagination and filtering** - courses, challans, students, audit log.
7. **Lightweight queries** - every service returns only the columns the page shows. Loading spinners and friendly retry cards on every page.

## Fraud prevention
* Challan numbers are `UNIQUE`; payment is one conditional update (`WHERE status='generated'`), so double-click/refresh cannot pay twice.
* The verification code is an HMAC signature of the challan facts. If someone edits the amount in the database later, Verify shows **TAMPERED**.
* Verify Challan is public: genuine/paid, unpaid, rejected, or invalid. QR code on every paid challan opens it pre-filled.
* The admin audit log is **hash-chained**: each row stores the hash of the previous row, so edited history is detected.

## Grading scale (shown on the My Results page)
| Percentage | Grade | Points |
|---|---|---|
| 90 and above | A | 4.0 |
| 80 and above | B | 3.0 |
| 70 and above | C | 2.0 |
| 60 and above | D | 1.0 |
| below 60 | F | 0.0 |

Course grade = average of that course's published exam percentages. GPA = sum(points x credits) / sum(credits). CGPA does the same over all semesters.

## Mapping to the required API routes
Streamlit has no REST layer, so each "route" is a service function that re-checks the user's JWT-verified role on the server:

| Required route | Function |
|---|---|
| POST /api/auth/login, GET /me | `login()`, `session_user()` (logout: `logout()` revokes the token) |
| GET fees/my-challan, POST fees/pay | `my_challan()`, `pay_challan()` |
| GET fees/verify | `verify_challan()` |
| GET courses, POST/DELETE/GET registrations | `courses_for()`, `register_course()`, `drop_course()`, `my_registrations()` |
| GET results/my, results/cgpa | `published_results()`, `gpa_summary()` |
| POST admin/exams, PATCH datesheet/publish, results/publish | `create_exam()`, `publish_datesheet()`, `publish_results()` |
| PATCH admin/window, GET admin/stats | `set_window()`, `admin_stats()` |
| GET datesheet/my, POST exams/start, submit | `datesheet_for_student()`, `start_exam()`, `submit_exam()` |

## Extra features beyond the brief
Live seat counter (auto-refresh), QR on challans, PDF downloads (challan, registration slip, date sheet), in-app notifications, tamper-evident audit log,
HMAC-signed verification codes, Load Test Arena, one-click Judge Test Panel, CGPA what-if planner, per-student shuffled exam questions,
animated UI with `prefers-reduced-motion` support, demo reset button.

## Known limitations (honest list)
* **No HTTP REST API.** The brief lists `/api/...` routes; a Streamlit app calls the service layer directly. The rules are enforced in the service functions, but a judge who wants to `curl` an endpoint cannot.
* **SQLite on Streamlit Community Cloud is not permanent.** The container filesystem resets when the app sleeps or restarts; the app re-seeds the demo data automatically. For real use, move to Postgres (only `db.py` changes).
* **The login token is kept in the URL (`?sid=`)** so a browser refresh keeps you logged in. Do not share a logged-in URL. Logging out revokes the token on the server.
* The load test calls the service layer from threads, not real HTTP clients, and runs on SQLite (single machine).
* Streamlit re-runs the script on interaction, so very large classes would need caching and a bigger database.
* No dark mode. Real-time seats use a 3-4 second auto-refresh instead of Socket.IO.
* Times use the `APP_TZ` setting (default Asia/Karachi), not the browser's timezone.

## Deploy to Streamlit Community Cloud
1. Push this folder to a GitHub repo (the `data/*.db` files are git-ignored).
2. share.streamlit.io -> New app -> pick the repo -> main file `app.py`.
3. In *Advanced settings -> Secrets* paste: `JWT_SECRET`, `SIGN_SECRET`, `APP_URL` (your app URL) - see `.env.example`.
