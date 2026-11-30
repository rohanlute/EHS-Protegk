# apps/toolbox_talk/pdf_generators.py
#
# Toolbox Talk PDFs - built on the SAME helpers / layout as
# apps/contractor/pdf_generators.py so every EHS-360 document looks alike.
#
#   generate_session_pdf(session, absentees=None)      -> complete session report
#   generate_tbt_summary_pdf(sessions, stats, filters) -> filtered summary report

import datetime
import os
from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import Image, PageBreak, Paragraph, Spacer, Table, TableStyle

# ---- shared look & feel (header, styles, page numbers, footer ...) ----
from apps.contractor.pdf_generators import (
    BORDER_COLOR,
    HEADER_BG_COLOR,
    NumberedCanvas,
    _embed_image,
    _footer_paragraph,
    _get_styles,
    _header_table,
    _make_draw_header,
    _new_doc,
    _safe_file_path,
    get_val,
)

# Change to your controlled document numbers
TBT_SESSION_DOC_NO_PREFIX = "TBT"                 # -> TBT-SN-TTT-001
TBT_SUMMARY_DOC_NO = "EIL/IRI/EHS/F-15"


# =============================================================================
# small local helpers (same table styling as the contractor module)
# =============================================================================
def _rev_info():
    return f"REV NO: 00 &amp;<br/>DATE: {datetime.datetime.now().strftime('%d-%m-%Y')}"


def _v(value):
    """Like get_val but keeps 0 (counts) instead of turning it into N/A."""
    if value == 0:
        return "0"
    return str(get_val(value))


def _dt(value, fmt="%d/%m/%Y %H:%M"):
    if not value:
        return "N/A"
    try:
        value = timezone.localtime(value)
    except Exception:          # naive datetime / date
        pass
    return value.strftime(fmt)


def _d(value):
    return value.strftime("%d/%m/%Y") if value else "N/A"


def _name_or_dash(user):
    if not user:
        return "-"
    try:
        return user.get_full_name() or user.username
    except Exception:
        return str(user)


def _grid_style(top="TOP", pad=4, left=6):
    return TableStyle([
        ("GRID", (0, 0), (-1, -1), 1, BORDER_COLOR),
        ("VALIGN", (0, 0), (-1, -1), top),
        ("LEFTPADDING", (0, 0), (-1, -1), left),
        ("TOPPADDING", (0, 0), (-1, -1), pad),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
    ])


def _ref_strip(styles, drawable_width, left_html, right_html):
    t = Table(
        [[Paragraph(left_html, styles["ReportTitle"]),
          Paragraph(right_html, styles["HeaderInfo"])]],
        colWidths=[drawable_width * 0.7, drawable_width * 0.3],
    )
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 1, BORDER_COLOR),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def _kv4(rows, styles, col4):
    """rows = [(label, value, label, value), ...]  ->  4-column table"""
    data = [[Paragraph(f"<b>{a}</b>", styles["Label"]),
             Paragraph(_v(b), styles["Value"]),
             Paragraph(f"<b>{c}</b>" if c else "", styles["Label"]),
             Paragraph(_v(d) if c else "", styles["Value"])]
            for a, b, c, d in rows]
    t = Table(data, colWidths=[col4] * 4)
    t.setStyle(_grid_style())
    return t


def _text_box(title, text, styles, drawable_width):
    """Full-width box: grey title row + text (same as 'Service Description')."""
    t = Table(
        [[Paragraph(f"<b>{title}</b>", styles["Label"])],
         [Paragraph(str(get_val(text)), styles["Value"])]],
        colWidths=[drawable_width],
    )
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 1, BORDER_COLOR),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 0), (0, 0), HEADER_BG_COLOR),
    ]))
    return t


def _data_table(headers, rows, widths_pct, styles, drawable_width):
    data = [[Paragraph(f"<b>{h}</b>", styles["Label"]) for h in headers]]
    for r in rows:
        data.append([Paragraph(_v(c), styles["Value"]) for c in r])
    t = Table(data, colWidths=[drawable_width * p for p in widths_pct],
              repeatRows=1)
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 1, BORDER_COLOR),
        ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG_COLOR),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def _pdf_response(pdf_bytes, filename):
    response = HttpResponse(content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write(pdf_bytes)
    return response


def _attendance_counts(session):
    """(expected, present, absent, pct) for one session."""
    expected = session.expected_participants or 0
    present = 0
    if hasattr(session, "attendance"):
        present = sum(1 for a in session.attendance.attendees.all() if a.present)
    absent = max(expected - present, 0)
    pct = round(present / expected * 100, 1) if expected else 0
    return expected, present, absent, pct


# =============================================================================
# image helpers (evidence photos + topic attachment images)
# =============================================================================
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}


def _is_image(field_file):
    name = getattr(field_file, "name", "") or ""
    return os.path.splitext(name)[1].lower() in IMAGE_EXTS


def _fit_image(field_file, max_w, max_h):
    """Return a reportlab Image scaled to fit (max_w x max_h), or None."""
    if not field_file or not _is_image(field_file):
        return None
    try:
        field_file.open("rb")
        data = BytesIO(field_file.read())
        field_file.close()
        iw, ih = ImageReader(data).getSize()
        scale = min(max_w / iw, max_h / ih, 1)
        data.seek(0)
        return Image(data, width=iw * scale, height=ih * scale)
    except Exception:
        return None


def _image_gallery(items, styles, drawable_width, cols=2, max_h=70 * mm):
    """
    items = [(field_file, caption), ...]  ->  grid of images with captions.
    Non-image / unreadable files are skipped.
    """
    cell_w = drawable_width / cols
    max_w = cell_w - 12
    cells = []
    for f, caption in items:
        img = _fit_image(f, max_w, max_h)
        if img is None:
            continue
        cells.append([img, Paragraph(caption, styles["Value"])])

    if not cells:
        return None

    rows = []
    for i in range(0, len(cells), cols):
        chunk = cells[i:i + cols]
        while len(chunk) < cols:
            chunk.append("")
        rows.append(chunk)

    t = Table(rows, colWidths=[cell_w] * cols)
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 1, BORDER_COLOR),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


# =============================================================================
# 1. TOOLBOX TALK SESSION REPORT  (one session - complete)
# =============================================================================
def generate_session_pdf(session, absentees=None):
    """
    Complete Toolbox Talk session report.

      1. Session Details      6. Trainer Conduct
      2. Location Information 7. Attendance
      3. Trainer & Incharge   8. Evidence Files (list + embedded images)
      4. Planning Remarks     9. Sign-off
      5. Topic Coverage (with embedded attachment images)
    """
    buffer = BytesIO()
    doc, drawable_width = _new_doc(buffer)
    styles = _get_styles()
    col4 = drawable_width / 4

    header_table = _header_table(
        styles, drawable_width,
        doc_no=f"{TBT_SESSION_DOC_NO_PREFIX}-{session.session_no}",
        rev_info=_rev_info(),
        title_line2="TOOLBOX TALK SESSION REPORT",
    )
    draw_header = _make_draw_header(header_table)

    # ---------- pre-fetch related data once ----------
    trainers_str  = ", ".join(u.get_full_name() for u in session.trainers.all())  or "N/A"
    incharges_str = ", ".join(u.get_full_name() for u in session.incharges.all()) or "N/A"
    plants_str    = ", ".join(p.name for p in session.plants.all())               or "N/A"
    zones_str     = ", ".join(str(z) for z in session.zones.all())                or "N/A"
    locations_str = ", ".join(str(l) for l in session.locations.all())            or "N/A"
    subloc_str    = ", ".join(str(s) for s in session.sublocations.all())         or "N/A"

    story = [Spacer(1, 4 * mm)]

    # ---------- reference strip ----------
    story.append(_ref_strip(
        styles, drawable_width,
        f"<b>Session No.:</b> {session.session_no}",
        f"<b>Status:</b><br/>{session.get_status_display()}",
    ))

    # ---------- 1. Session Details ----------
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("<b>1. Session Details</b>", styles["SectionHeader"]))
    story.append(_kv4([
        ("Category:",     session.category.category_name if session.category else "",
         "Topic:",        session.topic.topic_title if session.topic else ""),
        ("Topic Code:",   session.topic.topic_code if session.topic else "",
         "Department:",   str(session.department) if session.department else ""),
        ("Planned Date:", _d(session.planned_date),
         "Planned Time:", session.planned_time.strftime("%H:%M") if session.planned_time else "N/A"),
        ("Expected Participants:", session.expected_participants,
         "Created By:",   session.created_by.get_full_name() if session.created_by else ""),
    ], styles, col4))

    # ---------- 2. Location ----------
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("<b>2. Location Information</b>", styles["SectionHeader"]))
    story.append(_kv4([
        ("Plant(s):",    plants_str,    "Zone(s):",         zones_str),
        ("Location(s):", locations_str, "Sub-location(s):", subloc_str),
    ], styles, col4))

    # ---------- 3. Trainer & Incharge ----------
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("<b>3. Trainer &amp; Incharge</b>", styles["SectionHeader"]))
    story.append(_kv4([
        ("Trainer(s):", trainers_str, "Incharge(s):", incharges_str),
    ], styles, col4))

    # ---------- 4. Planning Remarks ----------
    if session.remarks:
        story.append(Spacer(1, 2 * mm))
        story.append(_text_box("4. Planning Remarks:", session.remarks, styles, drawable_width))

    # ---------- 5. Topic Coverage ----------
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("<b>5. Topic Coverage</b>", styles["SectionHeader"]))

    topic_details = list(
        session.topic.details.all().order_by("display_order")
    ) if session.topic else []

    if topic_details:
        rows = []
        for i, d in enumerate(topic_details, 1):
            if d.attachment_type == "FILE" and d.attachment_file:
                att = "File: " + os.path.basename(d.attachment_file.name)
            elif d.attachment_type == "URL" and d.attachment_url:
                att = "URL: " + d.attachment_url
            else:
                att = "-"
            rows.append([
                i,
                d.safety_point or "-",
                d.learning_objective or "-",
                d.reference_document or "-",
                att,
            ])
        story.append(_data_table(
            ["#", "Safety Point", "Learning Objective", "Reference", "Attachment"],
            rows, [0.05, 0.30, 0.30, 0.20, 0.15], styles, drawable_width))

        # ---- embedded images of topic attachments ----
        topic_imgs = [
            (d.attachment_file, f"<b>Point {i}:</b> {(d.safety_point or '')[:80]}")
            for i, d in enumerate(topic_details, 1)
            if d.attachment_type == "FILE" and d.attachment_file
        ]
        gallery = _image_gallery(topic_imgs, styles, drawable_width)
        if gallery:
            story.append(Spacer(1, 2 * mm))
            story.append(Paragraph("<b>Topic Attachments (Images)</b>", styles["Label"]))
            story.append(gallery)
    else:
        story.append(Paragraph("No topic details defined.", styles["Value"]))

    # ---------- 6. Trainer Conduct ----------
    conduct = session.conduct if hasattr(session, "conduct") else None
    remark_map = ({d.topic_detail_id: d.trainer_remark for d in conduct.details.all()}
                  if conduct else {})

    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("<b>6. Trainer Conduct — Per-Point Remarks</b>", styles["SectionHeader"]))

    if topic_details:
        rows = [[i, d.safety_point or "-", remark_map.get(d.id, "") or "-"]
                for i, d in enumerate(topic_details, 1)]
        story.append(_data_table(
            ["#", "Safety Point", "Trainer Remark"],
            rows, [0.06, 0.44, 0.50], styles, drawable_width))
    else:
        story.append(Paragraph("No topic details to remark on.", styles["Value"]))

    story.append(Spacer(1, 1.5 * mm))
    story.append(_kv4([
        ("Conducted At:",
            _dt(conduct.conducted_at) if conduct and conduct.conducted_at else "Not yet conducted",
         "Trainer Overall Remark:",
            (conduct.overall_remark or "-") if conduct else "-"),
    ], styles, col4))

    # ---------- 7. Attendance ----------
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("<b>7. Attendance</b>", styles["SectionHeader"]))

    attendance = session.attendance if hasattr(session, "attendance") else None
    expected, present, absent, pct = _attendance_counts(session)

    story.append(_kv4([
        ("Expected Participants:", expected, "Present:", present),
        ("Absent:", absent, "Attendance %:", f"{pct}%"),
    ], styles, col4))
    story.append(Spacer(1, 1.5 * mm))

    if attendance:
        present_attendees = [a for a in attendance.attendees.select_related("user", "marked_by")
                             if a.present]
        if present_attendees:
            rows = []
            for i, a in enumerate(present_attendees, 1):
                rows.append([
                    i,
                    a.user.get_full_name(),
                    a.user.department.name if getattr(a.user, "department", None) else "-",
                    _name_or_dash(a.marked_by),
                    _dt(a.created_at),          # model field is created_at (no marked_at)
                ])
            story.append(Paragraph("<b>Present</b>", styles["Label"]))
            story.append(_data_table(
                ["#", "Name", "Department", "Marked By", "Marked At"],
                rows, [0.05, 0.30, 0.20, 0.20, 0.25], styles, drawable_width))
        else:
            story.append(Paragraph("No attendees marked present.", styles["Value"]))

        if attendance.overall_remark:
            story.append(Spacer(1, 1.5 * mm))
            story.append(_text_box("Incharge Overall Remark:", attendance.overall_remark,
                                   styles, drawable_width))
    else:
        story.append(Paragraph("Attendance not yet recorded.", styles["Value"]))


    # ---------- 8. Evidence Files ----------
    evidences = list(session.evidences.select_related("uploaded_by").all()) \
        if hasattr(session, "evidences") else []

    if evidences:
        story.append(Spacer(1, 2 * mm))
        story.append(Paragraph("<b>8. Evidence Files</b>", styles["SectionHeader"]))
        rows = [[
            i,
            e.get_evidence_type_display(),
            os.path.basename(e.file.name) if e.file else "-",
            _name_or_dash(e.uploaded_by),
            _dt(e.created_at),
        ] for i, e in enumerate(evidences, 1)]
        story.append(_data_table(
            ["#", "Type", "File", "Uploaded By", "Uploaded At"],
            rows, [0.05, 0.15, 0.45, 0.20, 0.15], styles, drawable_width))

        # ---- embedded evidence images ----
        ev_imgs = [
            (e.file, f"<b>{i}.</b> {os.path.basename(e.file.name)}<br/>"
                     f"{_name_or_dash(e.uploaded_by)} · {_dt(e.created_at)}")
            for i, e in enumerate(evidences, 1) if e.file
        ]
        gallery = _image_gallery(ev_imgs, styles, drawable_width)
        if gallery:
            story.append(Spacer(1, 2 * mm))
            story.append(Paragraph("<b>Evidence Photos</b>", styles["Label"]))
            story.append(gallery)

    # ---------- 9. Sign-off ----------
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("<b>9. Sign-off</b>", styles["SectionHeader"]))
    sign_rows = [[
        Paragraph("<b>Trainer</b><br/><br/><br/>______________________<br/>Name &amp; Signature", styles["Label"]),
        Paragraph("<b>Incharge</b><br/><br/><br/>______________________<br/>Name &amp; Signature", styles["Label"]),
        Paragraph("<b>EHS Manager</b><br/><br/><br/>______________________<br/>Name &amp; Signature", styles["Label"]),
    ]]
    sign_tbl = Table(sign_rows, colWidths=[drawable_width / 3] * 3)
    sign_tbl.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 1, BORDER_COLOR),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 30),
    ]))
    story.append(sign_tbl)

    # ---------- build ----------
    doc.build(story, onFirstPage=draw_header, onLaterPages=draw_header,
              canvasmaker=NumberedCanvas)
    pdf = buffer.getvalue()
    buffer.close()
    return _pdf_response(pdf, f"{session.session_no}_report.pdf")


# =============================================================================
# 2. TOOLBOX TALK SUMMARY REPORT  (filtered list)
# =============================================================================
def generate_tbt_summary_pdf(sessions, stats, filter_pairs):
    """
    sessions     : iterable of ToolboxTalkSessionPlan
                   (prefetch plants / attendance__attendees for speed)
    stats        : dict(total_sessions, planned, completed, cancelled,
                        overdue, completion_pct, total_attendance)
    filter_pairs : [(label, value), ...]  shown in the 'Report Filters' table
    """
    buffer = BytesIO()
    doc, drawable_width = _new_doc(buffer, left_margin=10 * mm, right_margin=10 * mm)
    styles = _get_styles()
    col4 = drawable_width / 4

    header_table = _header_table(
        styles, drawable_width,
        doc_no=TBT_SUMMARY_DOC_NO,
        rev_info=_rev_info(),
        title_line2="TOOLBOX TALK SUMMARY REPORT",
    )
    draw_header = _make_draw_header(header_table)

    story = [Spacer(1, 4 * mm)]
    story.append(_ref_strip(
        styles, drawable_width,
        "<b>Toolbox Talk Sessions Report</b>",
        f"<b>Generated:</b><br/>{datetime.datetime.now().strftime('%d/%m/%Y')}",
    ))

    # filters (2 per row)
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("<b>Report Filters</b>", styles["SectionHeader"]))
    rows, pairs = [], list(filter_pairs)
    for i in range(0, len(pairs), 2):
        a = pairs[i]
        b = pairs[i + 1] if i + 1 < len(pairs) else ("", "")
        rows.append((a[0], a[1], b[0], b[1]))
    story.append(_kv4(rows, styles, col4))

    # statistics
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("<b>Summary Statistics</b>", styles["SectionHeader"]))
    story.append(_kv4([
        ("Total Sessions:", stats["total_sessions"], "Completion Rate:", f"<b>{stats['completion_pct']}%</b>"),
        ("Planned:", stats["planned"], "Completed:", stats["completed"]),
        ("Cancelled:", stats["cancelled"], "Overdue:", stats["overdue"]),
        ("Total Attendance:", stats["total_attendance"], "", ""),
    ], styles, col4))

    # session list
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("<b>Session List</b>", styles["SectionHeader"]))

    today = timezone.localdate()
    rows = []
    for i, s in enumerate(sessions, 1):
        expected, present, _a, pct = _attendance_counts(s)
        status = s.get_status_display()
        if s.status == "PLANNED" and s.planned_date and s.planned_date < today:
            status += " (Overdue)"
        rows.append([
            i,
            s.session_no,
            _d(s.planned_date),
            f"{s.category.category_name} - {s.topic.topic_title}",
            ", ".join(p.name for p in s.plants.all()),
            ", ".join(t.get_full_name() for t in s.trainers.all()),
            status,
            f"{present} / {expected}",
            f"{pct}%",
        ])

    if rows:
        story.append(_data_table(
            ["Sr.", "Session No", "Date", "Category / Topic", "Plant(s)",
             "Trainer(s)", "Status", "Present / Exp.", "Att %"],
            rows,
            [0.05, 0.13, 0.12, 0.17, 0.12, 0.13, 0.10, 0.11, 0.07],
            styles, drawable_width))
    else:
        story.append(Paragraph("No sessions available.", styles["Value"]))

    story.append(Spacer(1, 10 * mm))
    story.append(_footer_paragraph(styles))

    doc.build(story, onFirstPage=draw_header, onLaterPages=draw_header,
              canvasmaker=NumberedCanvas)
    pdf = buffer.getvalue()
    buffer.close()
    return _pdf_response(
        pdf, f"TBT_Summary_{datetime.datetime.now().strftime('%Y%m%d')}.pdf")