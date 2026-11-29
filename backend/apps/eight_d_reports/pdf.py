"""Standard 8D PDF, rendered from a `ReportRevision.snapshot` (never from live rows, so a PDF always matches what was
approved or submitted). ReportLab is pure Python: no system libraries needed in the Docker image."""
import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

TITLES = {
    "D0": "D0 Preparation and emergency response", "D1": "D1 Team", "D2": "D2 Problem description",
    "D3": "D3 Interim containment", "D4": "D4 Root cause analysis", "D5": "D5 Permanent corrective actions",
    "D6": "D6 Implementation and validation", "D7": "D7 Prevention", "D8": "D8 Closure and recognition",
}
INK, MUTED, RULE, TINT = colors.HexColor("#1f2937"), colors.HexColor("#6b7280"), colors.HexColor("#d1d5db"), colors.HexColor("#f3f4f6")

_base = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=_base["BodyText"], fontSize=9, leading=12, textColor=INK)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, leading=10, textColor=MUTED)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.5, leading=11)
HEAD = ParagraphStyle("head", parent=CELL, fontName="Helvetica-Bold")
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=16, leading=20)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=11, leading=14, spaceBefore=10, spaceAfter=4)


def _txt(value) -> str:
    """Display text for any snapshot value. Everything is escaped: report content is user input."""
    if value is None or value == "" or value == []:
        return "-"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return str(value)


def _p(value, style=CELL) -> Paragraph:
    return Paragraph(escape(_txt(value)).replace("\n", "<br/>"), style)


def _label(key: str) -> str:
    return key.replace("_", " ").capitalize()


def _kv(pairs, width) -> Table:
    t = Table([[_p(k, HEAD), _p(v)] for k, v in pairs], colWidths=[width * 0.28, width * 0.72])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (0, -1), TINT),
        ("GRID", (0, 0), (-1, -1), 0.4, RULE), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def _grid(columns, rows, width):
    """columns: [(header, key, weight)]. Rows are snapshot dicts. Empty tables print a note instead."""
    if not rows:
        return Paragraph("No entries.", SMALL)
    total = sum(w for _, _, w in columns)
    data = [[_p(h, HEAD) for h, _, _ in columns]] + [[_p(r.get(k)) for _, k, _ in columns] for r in rows]
    t = Table(data, colWidths=[width * w / total for _, _, w in columns], repeatRows=1)
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, 0), TINT),
        ("GRID", (0, 0), (-1, -1), 0.4, RULE), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def _custom(block, width):
    """Custom fields flagged show_in_pdf, using the definitions stored with the values (old revisions print as saved)."""
    if not block:
        return None
    schema = block.get("schema") or {}
    items = sorted(((schema[k], v) for k, v in (block.get("values") or {}).items() if k in schema and schema[k].get("show_in_pdf")),
                   key=lambda it: it[0].get("sort_order", 0))
    return _kv([(d.get("label", "Field"), v) for d, v in items], width) if items else None


def _footer(report, rev):
    label = f"{report['number']}  |  Revision {rev.revision} ({rev.kind})  |  Generated from snapshot of {rev.created_at:%Y-%m-%d %H:%M} UTC"

    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(doc.leftMargin, 10 * mm, label)
        canvas.drawRightString(A4[0] - doc.rightMargin, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()
    return draw


def render_revision_pdf(revision) -> bytes:
    snap, report = revision.snapshot, revision.snapshot["report"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=18 * mm,
                            title=f"{report['number']} - {report['title']}", author="QMS Platform")
    w = A4[0] - 32 * mm
    custom = snap.get("custom_data") or {}
    story = [Paragraph("8D Report", SMALL), Paragraph(escape(report["title"] or report["number"]), H1), Spacer(1, 4)]
    story.append(_kv([
        ("Report number", report["number"]), ("Revision", f"{revision.revision} ({revision.kind})"),
        ("Status at snapshot", _label(report.get("status", ""))),
        ("Complaint", f"{report.get('complaint_number')} - {report.get('complaint_title')}"),
        ("Customer", report.get("customer_name")), ("Team leader", report.get("team_leader_name")),
        ("Approver", report.get("approver_name")), ("Opened", report.get("opened_date")),
        ("Target close", report.get("target_close_date")),
    ], w))
    extra = _custom(custom.get("report"), w)
    if extra:
        story += [Spacer(1, 4), extra]

    sections = {s["code"]: s for s in snap.get("sections", [])}
    singles = {"D0": "d0", "D2": "d2", "D4": "d4", "D8": "d8"}
    skip = {"id", "version", "custom_data", "created_at", "updated_at", "sort_order"}
    for code, title in TITLES.items():
        s = sections.get(code, {})
        block = [Paragraph(escape(title), H2)]
        meta = f"Status: {_label(s.get('status', 'not_started'))}" + (f"   Owner: {s['owner_name']}" if s.get("owner_name") else "")
        block.append(Paragraph(escape(meta), SMALL))
        body = []
        if code in singles:
            rows = [(_label(k), v) for k, v in snap[singles[code]].items()
                    if k not in skip and not k.endswith("_id") and not k.endswith("_name")]
            body.append(_kv(rows, w))
        elif code == "D1":
            body.append(_grid([("Name", "name", 3), ("Role", "role", 2), ("Department", "department_name", 2),
                               ("Responsibilities", "responsibilities", 4), ("Leader", "is_leader", 1)], snap["team_members"], w))
        elif code == "D3":
            body.append(_grid([("Action", "description", 3.5), ("Scope", "scope", 1.5), ("Responsible", "responsible_name", 2),
                               ("Due", "due_date", 1.5), ("Done", "completed_date", 1.5), ("Checked", "quantity_checked", 1.5),
                               ("Defective", "quantity_defective", 1.7)], snap["containment_actions"], w))
        elif code == "D5":
            body.append(_grid([("Type", "kind", 1.5), ("Action", "description", 4), ("Decision", "decision", 1.5),
                               ("Responsible", "responsible_name", 2), ("Due", "due_date", 1.5)], snap["corrective_actions"], w))
        elif code == "D6":
            body.append(_grid([("Validation", "description", 3), ("Method", "validation_method", 2), ("Results", "results", 3),
                               ("Validated", "validated_date", 1.5), ("Effective", "is_effective", 1)], snap["validations"], w))
        elif code == "D7":
            body.append(_grid([("Type", "action_type", 1.5), ("Action", "description", 4), ("Responsible", "responsible_name", 2),
                               ("Due", "due_date", 1.5), ("Document", "document_reference", 2)], snap["preventive_actions"], w))
        if code == "D4":
            body.append(Spacer(1, 4))
            body.append(Paragraph("5 Whys", HEAD))
            body.append(_grid([("Chain", "chain", 1.5), ("Question", "question", 3), ("Answer", "answer", 4)], snap["why_steps"], w))
            body.append(Spacer(1, 4))
            body.append(Paragraph("Fishbone causes", HEAD))
            body.append(_grid([("Category", "category", 2), ("Cause", "cause", 5), ("Root cause", "is_root_cause", 1)],
                              snap["fishbone_causes"], w))
        extra = _custom((custom.get("sections") or {}).get(code), w)
        if extra:
            body += [Spacer(1, 4), extra]
        story.append(KeepTogether(block + body[:1]))
        story += body[1:]

    story.append(Paragraph("Approvals", H2))
    story.append(_grid([("Revision", "revision", 1), ("Approver", "approver_name", 2), ("Decision", "decision", 1.5),
                        ("Signed by", "signed_name", 2), ("Comment", "comment", 3), ("Date", "created_at", 2)],
                       [a for a in snap.get("approvals", []) if a.get("revision") == revision.revision], w))
    doc.build(story, onFirstPage=_footer(report, revision), onLaterPages=_footer(report, revision))
    return buf.getvalue()
