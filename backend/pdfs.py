"""PDF downloads: paid challan, registration slip, date sheet. Latin-1 safe text only."""
import io

import segno
from fpdf import FPDF


def _clean(text):
    return str(text).encode("latin-1", "replace").decode("latin-1")


def qr_png(url, scale=5):
    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="png", scale=scale, dark="#0f2342", border=1)
    buf.seek(0)
    return buf


def qr_svg(url, scale=4):
    return segno.make(url, error="m").svg_inline(scale=scale, dark="#0f2342", light=None, border=1)


def _doc(title):
    pdf = FPDF()
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    pdf.set_fill_color(15, 35, 66)
    pdf.rect(0, 0, 210, 28, "F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_xy(12, 8)
    pdf.cell(0, 8, "UniFlow - Smart Registration & Fee Portal")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_xy(12, 17)
    pdf.cell(0, 6, _clean(title))
    pdf.set_text_color(15, 23, 42)
    pdf.set_y(38)
    return pdf


def _row(pdf, label, value):
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(55, 8, _clean(label))
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 8, _clean(value), new_x="LMARGIN", new_y="NEXT")


def challan_pdf(user, ch, verify_url):
    pdf = _doc("Fee Challan (synthetic demo data)")
    _row(pdf, "Student", f"{user['name']} ({user['roll_number']})")
    _row(pdf, "Challan number", ch["challan_number"])
    _row(pdf, "Amount", f"PKR {ch['amount']:,}")
    _row(pdf, "Due date", ch["due_date"])
    _row(pdf, "Status", ch["status"].upper())
    if ch["status"] == "paid":
        _row(pdf, "Paid at", ch["paid_at"])
        _row(pdf, "Verification code", ch["verification_code"])
        pdf.ln(4)
        pdf.image(qr_png(verify_url), x=12, w=40)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 6, "Scan to verify this challan online.", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())


def slip_pdf(user, regs, total_credits):
    pdf = _doc("Registration Slip")
    _row(pdf, "Student", f"{user['name']} ({user['roll_number']})")
    _row(pdf, "Semester", str(user["semester"]))
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 10)
    for w, h in ((30, "Code"), (95, "Course"), (25, "Credits"), (35, "Status")):
        pdf.cell(w, 8, h, border=1)
    pdf.ln()
    pdf.set_font("Helvetica", "", 10)
    for r in regs:
        pdf.cell(30, 8, _clean(r["code"]), border=1)
        pdf.cell(95, 8, _clean(r["title"])[:48], border=1)
        pdf.cell(25, 8, str(r["credit_hours"]), border=1)
        pdf.cell(35, 8, _clean(r["status"]), border=1)
        pdf.ln()
    pdf.ln(3)
    _row(pdf, "Total registered credits", str(total_credits))
    return bytes(pdf.output())


def datesheet_pdf(user, rows):
    pdf = _doc("Personal Exam Date Sheet")
    _row(pdf, "Student", f"{user['name']} ({user['roll_number']})")
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 10)
    for w, h in ((24, "Course"), (62, "Exam"), (38, "Date & time"), (22, "Room"), (40, "Status")):
        pdf.cell(w, 8, h, border=1)
    pdf.ln()
    pdf.set_font("Helvetica", "", 9)
    for r in rows:
        status = r["note"] or r["status"]
        pdf.cell(24, 8, _clean(r["code"]), border=1)
        pdf.cell(62, 8, _clean(r["title"])[:34], border=1)
        pdf.cell(38, 8, r["starts_at"][:16], border=1)
        pdf.cell(22, 8, _clean(r["room"]), border=1)
        pdf.cell(40, 8, _clean(status)[:24], border=1)
        pdf.ln()
    return bytes(pdf.output())
