from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

HEADER_FILL = PatternFill(start_color="1B365D", end_color="1B365D", fill_type="solid")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
TITLE_FONT = Font(color="1B365D", bold=True, size=14)
META_FONT = Font(color="4B5563", size=10)
SUB_HEADER_FILL = PatternFill(start_color="EBF0F5", end_color="EBF0F5", fill_type="solid")
THIN_SIDE = Side(border_style="thin", color="CBD5E1")
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)


def _auto_fit_columns(ws, min_width=12, max_width=45):
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val = cell.value
            if val is None:
                continue
            text_len = len(str(val))
            if text_len > max_len:
                max_len = text_len
        ws.column_dimensions[col_letter].width = min(max(max_len + 3, min_width), max_width)


def _style_header_row(ws, row_idx: int, col_count: int):
    for col_idx in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        cell.border = CELL_BORDER
    ws.row_dimensions[row_idx].height = 24


def _workbook_to_bytes(wb: Workbook) -> BytesIO:
    stream = BytesIO()
    wb.save(stream)
    stream.seek(0)
    return stream


def build_participants_excel(event, registrations: list) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "Participants"

    ws["A1"] = f"Participants List - {event.title}"
    ws["A1"].font = TITLE_FONT
    ws["A2"] = (
        f"Date: {event.event_date.isoformat() if event.event_date else ''}  |  "
        f"Time: {event.start_time} - {event.end_time}  |  Venue: {event.venue}  |  "
        f"Organizer: {event.organizer}"
    )
    ws["A2"].font = META_FONT
    ws["A3"] = f"Total Exported Records: {len(registrations)}"
    ws["A3"].font = META_FONT

    headers = [
        "Sr. No.",
        "Student Name",
        "PRN / Student ID",
        "College Email",
        "Department",
        "Academic Year / Class",
        "Contact Number",
        "Registration Date",
        "Registration Status",
        "Attendance Status",
        "Certificate Eligible",
    ]

    header_row = 5
    for idx, text in enumerate(headers, start=1):
        ws.cell(row=header_row, column=idx, value=text)
    _style_header_row(ws, header_row, len(headers))

    for i, reg in enumerate(registrations, start=1):
        row_idx = header_row + i
        values = [
            i,
            reg.student_name,
            reg.prn,
            reg.student_email,
            reg.department,
            reg.academic_year,
            reg.contact_number,
            reg.registered_at.strftime("%Y-%m-%d %H:%M") if reg.registered_at else "",
            reg.status,
            reg.attendance_status,
            "Yes" if reg.is_certificate_eligible() else "No",
        ]
        for col_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.border = CELL_BORDER
            cell.alignment = Alignment(vertical="center")

    ws.freeze_panes = f"A{header_row + 1}"
    _auto_fit_columns(ws)
    return _workbook_to_bytes(wb)


def build_certificate_eligible_excel(event, eligible_registrations: list) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "Certificate Eligible"

    headers = [
        "PRN",
        "Student Name",
        "Email",
        "Department",
        "Academic Year",
        "Contact Number",
        "Event Name",
        "Event Date",
        "Venue",
        "Organizer",
        "Coordinator Name",
        "Registration Status",
        "Attendance Status",
        "Certificate Eligible",
    ]

    for idx, text in enumerate(headers, start=1):
        ws.cell(row=1, column=idx, value=text)
    _style_header_row(ws, 1, len(headers))

    for i, reg in enumerate(eligible_registrations, start=1):
        row_idx = i + 1
        values = [
            reg.prn,
            reg.student_name,
            reg.student_email,
            reg.department,
            reg.academic_year,
            reg.contact_number,
            event.title,
            event.event_date.isoformat() if event.event_date else "",
            event.venue,
            event.organizer,
            event.coordinator_name,
            reg.status,
            reg.attendance_status,
            "Yes",
        ]
        for col_idx, val in enumerate(values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.border = CELL_BORDER
            cell.alignment = Alignment(vertical="center")

    ws.freeze_panes = "A2"
    _auto_fit_columns(ws)
    return _workbook_to_bytes(wb)


def build_reports_excel(report_data: dict) -> BytesIO:
    wb = Workbook()

    # Sheet 1: Summary
    ws_summary = wb.active
    ws_summary.title = "Summary"
    ws_summary["A1"] = "Event Management Summary Report"
    ws_summary["A1"].font = TITLE_FONT

    summary_rows = [
        ("Total Events", report_data["summary"]["total_events"]),
        ("Upcoming Events", report_data["summary"]["upcoming_events"]),
        ("Ongoing Events", report_data["summary"]["ongoing_events"]),
        ("Completed Events", report_data["summary"]["completed_events"]),
        ("Cancelled Events", report_data["summary"]["cancelled_events"]),
        ("Total Active Registrations", report_data["summary"]["total_participants"]),
        ("Total Approved Participants", report_data["summary"]["approved_participants"]),
        ("Total Present", report_data["attendance_summary"]["present"]),
        ("Total Absent", report_data["attendance_summary"]["absent"]),
        ("Total Not Marked", report_data["attendance_summary"]["not_marked"]),
    ]

    ws_summary.cell(row=3, column=1, value="Metric")
    ws_summary.cell(row=3, column=2, value="Value")
    _style_header_row(ws_summary, 3, 2)
    for idx, (label, val) in enumerate(summary_rows, start=4):
        c1 = ws_summary.cell(row=idx, column=1, value=label)
        c2 = ws_summary.cell(row=idx, column=2, value=val)
        c1.border = CELL_BORDER
        c2.border = CELL_BORDER
    _auto_fit_columns(ws_summary)

    # Sheet 2: Event-wise Report
    ws_events = wb.create_sheet("Events Report")
    ev_headers = [
        "Event Name",
        "Category",
        "Event Date",
        "Venue",
        "Organizer",
        "Event Status",
        "Registration Status",
        "Capacity",
        "Registered",
        "Approved",
        "Pending",
        "Present",
        "Absent",
        "Certificate Eligible",
    ]
    for idx, text in enumerate(ev_headers, start=1):
        ws_events.cell(row=1, column=idx, value=text)
    _style_header_row(ws_events, 1, len(ev_headers))
    for i, ev in enumerate(report_data["event_wise"], start=2):
        vals = [
            ev["title"],
            ev["category"],
            ev["event_date"],
            ev["venue"],
            ev["organizer"],
            ev["event_status"],
            ev["registration_status"],
            ev["max_capacity"],
            ev["registered_count"],
            ev["approved_count"],
            ev["pending_count"],
            ev["present_count"],
            ev["absent_count"],
            ev["eligible_for_certificate_count"],
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_events.cell(row=i, column=col_idx, value=val)
            c.border = CELL_BORDER
    ws_events.freeze_panes = "A2"
    _auto_fit_columns(ws_events)

    # Sheet 3: Department-wise Participation
    ws_dept = wb.create_sheet("Department-wise")
    dept_headers = ["Department", "Total Registrations", "Approved", "Present", "Absent"]
    for idx, text in enumerate(dept_headers, start=1):
        ws_dept.cell(row=1, column=idx, value=text)
    _style_header_row(ws_dept, 1, len(dept_headers))
    for i, row in enumerate(report_data["department_wise"], start=2):
        vals = [row["department"], row["total"], row["approved"], row["present"], row["absent"]]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_dept.cell(row=i, column=col_idx, value=val)
            c.border = CELL_BORDER
    ws_dept.freeze_panes = "A2"
    _auto_fit_columns(ws_dept)

    return _workbook_to_bytes(wb)


def build_feedback_excel(event, stats: dict, responses: list) -> BytesIO:
    wb = Workbook()

    ws_sum = wb.active
    ws_sum.title = "Feedback Summary"
    ws_sum["A1"] = f"Post-Event Feedback Report - {event.title}"
    ws_sum["A1"].font = TITLE_FONT
    ws_sum["A2"] = (
        f"Date: {event.event_date.isoformat() if event.event_date else ''}  |  "
        f"Organizer: {event.organizer}  |  Venue: {event.venue}"
    )
    ws_sum["A2"].font = META_FONT

    ws_sum.cell(row=4, column=1, value="Metric")
    ws_sum.cell(row=4, column=2, value="Value")
    _style_header_row(ws_sum, 4, 2)
    meta_rows = [
        ("Total Invitations", stats.get("total_invited", 0)),
        ("Emails Sent", stats.get("emails_sent", 0)),
        ("Emails Failed", stats.get("emails_failed", 0)),
        ("Responses Received", stats.get("response_count", 0)),
        ("Response Rate (%)", stats.get("response_rate", 0)),
        ("Overall Average Rating (out of 5)", stats.get("overall_average", 0)),
    ]
    for idx, (label, val) in enumerate(meta_rows, start=5):
        c1 = ws_sum.cell(row=idx, column=1, value=label)
        c2 = ws_sum.cell(row=idx, column=2, value=val)
        c1.border = CELL_BORDER
        c2.border = CELL_BORDER

    q_header_row = 13
    ws_sum.cell(row=q_header_row, column=1, value="Q#")
    ws_sum.cell(row=q_header_row, column=2, value="Question")
    ws_sum.cell(row=q_header_row, column=3, value="Average Rating (/5)")
    ws_sum.cell(row=q_header_row, column=4, value="Responses")
    _style_header_row(ws_sum, q_header_row, 4)
    for idx, qs in enumerate(stats.get("question_stats", []), start=q_header_row + 1):
        vals = [qs["number"], qs["label"], qs["average"], qs["count"]]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_sum.cell(row=idx, column=col_idx, value=val)
            c.border = CELL_BORDER
    _auto_fit_columns(ws_sum)

    ws_resp = wb.create_sheet("Responses")
    headers = [
        "Sr. No.",
        "Participant Name",
        "Email",
        "Department",
        "Q1 Organization",
        "Q2 Content Quality",
        "Q3 Arrangements",
        "Q4 Support",
        "Q5 Recommendation",
        "Overall Rating",
        "Participant Note",
        "Submitted At",
    ]
    for idx, text in enumerate(headers, start=1):
        ws_resp.cell(row=1, column=idx, value=text)
    _style_header_row(ws_resp, 1, len(headers))

    for i, resp in enumerate(responses, start=1):
        row_idx = i + 1
        vals = [
            i,
            resp.student_name,
            resp.student_email,
            resp.department,
            resp.q1_organization,
            resp.q2_content_quality,
            resp.q3_arrangements,
            resp.q4_support,
            resp.q5_recommendation,
            round(float(resp.overall_rating), 2),
            resp.note or "",
            resp.submitted_at.strftime("%Y-%m-%d %H:%M") if resp.submitted_at else "",
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws_resp.cell(row=row_idx, column=col_idx, value=val)
            c.border = CELL_BORDER
            c.alignment = Alignment(vertical="center", wrap_text=(col_idx == 11))
    ws_resp.freeze_panes = "A2"
    _auto_fit_columns(ws_resp)
    return _workbook_to_bytes(wb)


def build_payments_excel(payments: list) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "Payments"

    headers = [
        "Receipt No.",
        "Event Name",
        "Student Name",
        "PRN",
        "Email",
        "Amount (INR)",
        "Payment Method",
        "Status",
        "UTR / Razorpay Payment ID",
        "Razorpay Order ID",
        "Verified By / Mode",
        "Paid At",
        "Created At",
        "Remarks",
    ]
    for idx, text in enumerate(headers, start=1):
        ws.cell(row=1, column=idx, value=text)
    _style_header_row(ws, 1, len(headers))

    for i, p in enumerate(payments, start=1):
        row_idx = i + 1
        ref_id = p.razorpay_payment_id or p.utr_reference or ""
        verifier_name = (
            p.verifier.full_name
            if p.verifier
            else ("Razorpay Auto-Verify" if p.provider == "razorpay" and p.status == "paid" else "")
        )
        vals = [
            p.receipt_no or "",
            p.event.title if p.event else "",
            p.student_name,
            p.prn,
            p.student_email,
            round(float(p.amount or 0), 2),
            "Razorpay Online" if p.provider == "razorpay" else "College UPI / Manual",
            p.status.replace("_", " ").title(),
            ref_id,
            p.razorpay_order_id or "",
            verifier_name,
            p.paid_at.strftime("%Y-%m-%d %H:%M") if p.paid_at else "",
            p.created_at.strftime("%Y-%m-%d %H:%M") if p.created_at else "",
            p.admin_remarks or p.payment_note or "",
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=row_idx, column=col_idx, value=val)
            c.border = CELL_BORDER
            c.alignment = Alignment(vertical="center")
    ws.freeze_panes = "A2"
    _auto_fit_columns(ws)
    return _workbook_to_bytes(wb)
