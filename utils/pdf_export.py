"""
Renders a stored Scorpius record (research report or options brief) as a PDF
for an advisor's client file.

Input is only the database snapshot returned by database.db.get_record. Every
page carries the record id, timestamps and content hash so a printed copy can
be traced back to the stored record.
"""
import io
import os
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

INK = colors.HexColor("#1a1a1a")
MUTED = colors.HexColor("#666666")
RULE = colors.HexColor("#cccccc")
SHADE = colors.HexColor("#f3f3f3")
WARN = colors.HexColor("#9a5b00")

MARGIN = 0.75 * inch

# ─── Fonts ────────────────────────────────────────────────
# Prefer DejaVu (installed in the Docker image via fonts-dejavu-core) so symbols
# and accented text in model output print as-is. Without it, fall back to the
# built-in fonts and map characters they can't draw to '?'.
_DEJAVU_DIRS = [
    os.getenv("SCORPIUS_FONT_DIR", ""),
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/dejavu",
    "/usr/share/fonts/TTF",
]
_DEJAVU_FILES = {
    "DejaVuSans": "DejaVuSans.ttf",
    "DejaVuSans-Bold": "DejaVuSans-Bold.ttf",
    "DejaVuSansMono": "DejaVuSansMono.ttf",
}
# Debian's fonts-dejavu-core has no Sans Oblique (it's in fonts-dejavu-extra),
# so italic is optional and falls back to the regular face.
_DEJAVU_ITALIC = ("DejaVuSans-Oblique", "DejaVuSans-Oblique.ttf")


def _register_unicode_fonts():
    """Returns the italic font name to use if DejaVu was registered, else None."""
    for d in filter(None, _DEJAVU_DIRS):
        paths = {name: os.path.join(d, f) for name, f in _DEJAVU_FILES.items()}
        if all(os.path.isfile(p) for p in paths.values()):
            for name, path in paths.items():
                pdfmetrics.registerFont(TTFont(name, path))
            italic_path = os.path.join(d, _DEJAVU_ITALIC[1])
            if os.path.isfile(italic_path):
                pdfmetrics.registerFont(TTFont(_DEJAVU_ITALIC[0], italic_path))
                return _DEJAVU_ITALIC[0]
            return "DejaVuSans"
    return None


_italic = _register_unicode_fonts()
UNICODE_FONTS = _italic is not None
if UNICODE_FONTS:
    FONT, FONT_BOLD, FONT_ITALIC, FONT_MONO = ("DejaVuSans", "DejaVuSans-Bold",
                                               _italic, "DejaVuSansMono")
else:
    FONT, FONT_BOLD, FONT_ITALIC, FONT_MONO = ("Helvetica", "Helvetica-Bold",
                                               "Helvetica-Oblique", "Courier")


def _encodable(s: str) -> str:
    if UNICODE_FONTS:
        return s
    return s.encode("cp1252", errors="replace").decode("cp1252")


def _text(value) -> str:
    """Model output as safe Paragraph markup (ReportLab parses mini-markup, so escape it)."""
    if value is None or value == "":
        return "—"
    return escape(_encodable(str(value)))


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("title", parent=base["Title"], fontName=FONT_BOLD,
                                fontSize=18, leading=22, alignment=TA_LEFT, textColor=INK,
                                spaceAfter=2),
        "subtitle": ParagraphStyle("subtitle", parent=base["Normal"], fontName=FONT,
                                   fontSize=10, leading=13, textColor=MUTED, spaceAfter=10),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName=FONT_BOLD,
                             fontSize=11, leading=14, textColor=INK, spaceBefore=12,
                             spaceAfter=4),
        "body": ParagraphStyle("body", parent=base["Normal"], fontName=FONT,
                               fontSize=10, leading=14, textColor=INK),
        "bullet": ParagraphStyle("bullet", parent=base["Normal"], fontName=FONT,
                                 fontSize=10, leading=14, textColor=INK, leftIndent=14,
                                 bulletIndent=2, spaceAfter=2),
        "note": ParagraphStyle("note", parent=base["Normal"], fontName=FONT_ITALIC,
                               fontSize=8.5, leading=11, textColor=MUTED, spaceAfter=4),
        "cell": ParagraphStyle("cell", parent=base["Normal"], fontName=FONT,
                               fontSize=9, leading=12, textColor=INK),
        "cell_label": ParagraphStyle("cell_label", parent=base["Normal"],
                                     fontName=FONT_BOLD, fontSize=8, leading=10,
                                     textColor=MUTED),
        "warn": ParagraphStyle("warn", parent=base["Normal"], fontName=FONT,
                               fontSize=10, leading=14, textColor=WARN),
        "small": ParagraphStyle("small", parent=base["Normal"], fontName=FONT_MONO,
                                fontSize=8, leading=10, textColor=INK),
        "disclaimer": ParagraphStyle("disclaimer", parent=base["Normal"],
                                     fontName=FONT, fontSize=8.5, leading=11.5,
                                     textColor=MUTED),
    }


def _table(rows, col_widths, header=False, st=None):
    """rows: list of lists of strings (already escaped) or flowables."""
    st = st or _styles()
    data = [[c if not isinstance(c, str) else Paragraph(c, st["cell"]) for c in r] for r in rows]
    t = Table(data, colWidths=col_widths, hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.5, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), SHADE))
    t.setStyle(TableStyle(style))
    return t


def _label_value_grid(pairs, width, st, per_row=4):
    """Metric cards as a grid: label on top, value underneath."""
    col_w = width / per_row
    rows = []
    for i in range(0, len(pairs), per_row):
        chunk = pairs[i:i + per_row]
        chunk += [("", "")] * (per_row - len(chunk))
        rows.append([[Paragraph(_text(str(l).upper()) if l else "", st["cell_label"]),
                      Paragraph(_text(v) if l else "", st["cell"])] for l, v in chunk])
    t = Table(rows, colWidths=[col_w] * per_row, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, RULE),
        ("BACKGROUND", (0, 0), (-1, -1), SHADE),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def _section(title, flowables, st, keep_all=False):
    """
    Keep a heading with at least the start of its content. keep_all keeps the
    whole section on one page (for short notes + tables that shouldn't split).
    """
    head = Paragraph(_text(title), st["h2"])
    if not flowables:
        return [head]
    if keep_all:
        return [KeepTogether([head] + list(flowables))]
    return [KeepTogether([head, flowables[0]])] + list(flowables[1:])


def _bullets(items, st, style="bullet"):
    return [Paragraph(_text(i), st[style], bulletText="•") for i in items if i]


def _fmt(v, pre="", post=""):
    return "—" if v is None or v == "" else f"{pre}{v}{post}"


def _agent_scores(scores, width, st):
    scores = scores or {}
    return _label_value_grid([
        ("Sentiment", scores.get("sentiment")),
        ("Technical", scores.get("technical")),
        ("Macro", scores.get("macro")),
        ("Risk", scores.get("risk")),
    ], width, st)


# ─── Body builders ────────────────────────────────────────

def _research_body(resp, width, st):
    r = resp.get("report", {}) or {}
    out = []
    out += _section("Agent Scores", [_agent_scores(resp.get("agent_scores"), width, st)], st)
    out += _section("Executive Summary", [Paragraph(_text(r.get("executive_summary")), st["body"])], st)
    findings = _bullets(r.get("key_findings") or [], st)
    out += _section("Key Findings", findings or [Paragraph("None reported.", st["body"])], st)
    concerns = _bullets(r.get("areas_of_concern") or [], st)
    if concerns:
        out += _section("Areas of Concern", concerns, st)
    out += _section("Macro Context", [Paragraph(_text(r.get("macro_context")), st["body"])], st)
    return out, r.get("disclaimer") or resp.get("disclaimer")


def _scenario_table(rows, width, st):
    data = [["Strike", "Days", "Hist. probability", "Edge"]]
    for a in rows:
        prob = f"{a.get('historical_probability')}%" if a.get("historical_probability") is not None else "IV-based"
        data.append([_text(_fmt(a.get("strike"), "$")), _text(a.get("days")), _text(prob),
                     _text(f"{_fmt(a.get('edge_ratio'))}x {a.get('edge_rating') or ''}".strip())])
    return _table(data, [width * 0.2, width * 0.15, width * 0.3, width * 0.35], header=True, st=st)


def _options_body(resp, width, st):
    a = resp.get("analysis", {}) or {}
    c = resp.get("contract", {}) or {}
    is_sell = c.get("action") == "sell"
    out = []

    contract_pairs = [
        ("Action", (c.get("action") or "").upper()),
        ("Direction", (c.get("direction") or "").upper()),
        ("Strike", _fmt(c.get("strike"), "$")),
        ("Days to expiry", _fmt(c.get("days_to_exp"))),
        ("Current price", _fmt(c.get("current_price"), "$")),
        ("Required move", _fmt(c.get("required_move_pct"), post="%")),
        ("Expected move", _fmt(c.get("expected_move_pct"), post="%")),
    ]
    out += _section("Contract", [_label_value_grid(contract_pairs, width, st)], st)

    if is_sell:
        metrics = [
            ("Assignment prob.", a.get("historical_probability")),
            ("Assignment risk", a.get("assignment_risk")),
            ("Buffer ratio", a.get("edge_ratio")),
            ("Buffer rating", a.get("edge_rating")),
            ("Credit / contract", _fmt(a.get("credit_received"), "$")),
            ("Breakeven", _fmt(a.get("breakeven_price"), "$")),
            ("Keep premium", _fmt(a.get("expire_worthless_probability"), post="%")),
        ]
    else:
        metrics = [
            ("Signal score", a.get("signal_score")),
            ("Hist. probability", a.get("historical_probability")),
            ("Edge ratio", a.get("edge_ratio")),
            ("Edge rating", a.get("edge_rating")),
        ]
    out += _section("Metrics", [_label_value_grid(metrics, width, st)], st)

    out += _section("Bottom Line", [Paragraph(_text(a.get("bottom_line")), st["body"])], st)
    out += _section("Agent Scores", [_agent_scores(resp.get("agent_scores"), width, st)], st)

    sb = a.get("signal_breakdown") or {}
    rows = [["Signal", "Aligned", "Note"]]
    for key in ("sentiment", "technical", "macro", "risk", "rsi"):
        sig = sb.get(key)
        if not sig:
            continue
        rows.append([_text(key.upper() if key == "rsi" else key.capitalize()),
                     "Yes" if sig.get("aligned") else "<font color='#9a5b00'>No</font>",
                     _text(sig.get("note"))])
    if len(rows) > 1:
        out += _section("Signal Breakdown",
                        [_table(rows, [width * 0.16, width * 0.12, width * 0.72], header=True, st=st)], st)

    conflict = a.get("key_conflict")
    if conflict and str(conflict).strip().lower() != "none":
        out += _section("Key Conflict", [Paragraph(_text(conflict), st["warn"])], st)

    if is_sell and a.get("loss_profile"):
        lp_style = "warn" if str(a["loss_profile"]).startswith("Undefined") else "body"
        out += _section("Loss Profile", [Paragraph(_text(a["loss_profile"]), st[lp_style])], st)

    out += _section("Time Decay Note", [Paragraph(_text(a.get("time_decay_note")), st["body"])], st)

    if not is_sell and a.get("alternatives"):
        out += _section("Alternative Scenarios (historical data)", [
            Paragraph("Shown to the user alongside this brief for reference.", st["note"]),
            _scenario_table(a["alternatives"], width, st)], st, keep_all=True)

    if not is_sell and a.get("opposite_context"):
        opp = (a.get("opposite_direction") or "").upper()
        out += _section(f"Opposite Direction ({opp}), Reference Only", [
            Paragraph(f"{_text(opp)} data at equivalent strike distance. Not a suggestion to switch thesis.",
                      st["note"]),
            _scenario_table(a["opposite_context"], width, st)], st, keep_all=True)

    return out, resp.get("disclaimer")


# ─── Page furniture ───────────────────────────────────────

def _numbered_canvas_factory(header_lines, footer_left, footer_right):
    """Canvas that draws header/footer on every page and knows the total page count."""

    class NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_pages = []

        def showPage(self):
            self._saved_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved_pages)
            for state in self._saved_pages:
                self.__dict__.update(state)
                self._draw_furniture(total)
                super().showPage()
            super().save()

        def _draw_furniture(self, total):
            w, h = letter
            # Header
            self.setFillColor(INK)
            self.setFont(FONT_BOLD, 9)
            self.drawString(MARGIN, h - MARGIN + 14, header_lines[0])
            self.setFont(FONT, 8)
            self.setFillColor(MUTED)
            self.drawRightString(w - MARGIN, h - MARGIN + 14, header_lines[1])
            if header_lines[2]:
                self.drawString(MARGIN, h - MARGIN + 3, header_lines[2])
            self.setStrokeColor(RULE)
            self.setLineWidth(0.5)
            self.line(MARGIN, h - MARGIN - 2, w - MARGIN, h - MARGIN - 2)
            # Footer
            self.line(MARGIN, MARGIN - 6, w - MARGIN, MARGIN - 6)
            self.setFont(FONT, 7.5)
            self.setFillColor(MUTED)
            self.drawString(MARGIN, MARGIN - 17, footer_left[0])
            self.drawString(MARGIN, MARGIN - 27, footer_left[1])
            self.drawRightString(w - MARGIN, MARGIN - 17, f"Page {self._pageNumber} of {total}")
            self.drawRightString(w - MARGIN, MARGIN - 27, footer_right)

    return NumberedCanvas


def _ascii(s: str) -> str:
    """Canvas drawString text: keep it within what the active font can draw."""
    return _encodable(s or "")


# ─── Entry point ──────────────────────────────────────────

def render_pdf(kind: str, record: dict, client_ref: str = "", advisor: str = "",
               exported_by: str = "", exported_at: datetime = None) -> bytes:
    """
    kind: "analysis" or "options"
    record: dict from database.db.get_record (needs id, ticker, timestamp, response, stored_hash)
    """
    if kind not in ("analysis", "options"):
        raise ValueError(f"Unknown record kind: {kind}")

    st = _styles()
    resp = record["response"] or {}
    exported_at = exported_at or datetime.now()
    generated = resp.get("generated_at") or record.get("timestamp") or ""
    content_hash = record.get("stored_hash") or ""
    ticker = record.get("ticker") or resp.get("ticker") or ""

    if kind == "analysis":
        type_label = "Research Brief"
        subtitle = f"Multi-agent research report · generated {generated}"
    else:
        c = resp.get("contract", {}) or {}
        type_label = "Options Brief"
        subtitle = (f"{(c.get('action') or 'buy').capitalize()} ${c.get('strike')} "
                    f"{(c.get('direction') or '').upper()} · {c.get('days_to_exp')}d · "
                    f"generated {generated}")

    client_bits = []
    if client_ref:
        client_bits.append(f"Client: {client_ref}")
    if advisor:
        client_bits.append(f"Advisor: {advisor}")

    header_lines = (
        _ascii("Scorpius AI — Research Record"),
        _ascii(f"{ticker} · {type_label}"),
        _ascii("   ".join(client_bits)),
    )
    footer_left = (
        _ascii(f"Record: {kind} #{record['id']}   Generated: {generated}"),
        _ascii(f"Exported: {exported_at.isoformat(timespec='seconds')}"
               + (f" by {exported_by}" if exported_by else "")),
    )
    footer_right = _ascii(f"SHA-256 {content_hash[:16]}…")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=letter,
        leftMargin=MARGIN, rightMargin=MARGIN,
        topMargin=MARGIN + 0.15 * inch, bottomMargin=MARGIN + 0.1 * inch,
        title=_ascii(f"Scorpius {type_label} — {ticker} — #{record['id']}"),
        author="Scorpius AI",
        subject=_ascii(f"{kind} record {record['id']}, sha256 {content_hash}"),
    )
    width = doc.width

    story = [
        Paragraph(_text(f"{ticker} — {type_label}"), st["title"]),
        Paragraph(_text(subtitle), st["subtitle"]),
    ]
    if client_bits:
        story.append(Paragraph(_text("   ·   ".join(client_bits)), st["body"]))
        story.append(Spacer(1, 6))

    body, disclaimer = (_research_body if kind == "analysis" else _options_body)(resp, width, st)
    story += body

    # Record integrity block + disclaimer, always at the end
    story += _section("Record Details", [_table([
        ["Record", _text(f"{kind} #{record['id']}")],
        ["Generated", _text(generated)],
        ["Exported", _text(exported_at.isoformat(timespec="seconds")
                           + (f" by {exported_by}" if exported_by else ""))],
        ["Content SHA-256", Paragraph(_text(content_hash), st["small"])],
    ], [width * 0.22, width * 0.78], st=st),
        Paragraph("The content hash is computed over the stored record at the time it was generated. "
                  "It can be used to verify this document against the system of record.", st["note"]),
    ], st, keep_all=True)

    story += _section("Disclaimer", [Paragraph(_text(disclaimer), st["disclaimer"])], st)

    doc.build(story, canvasmaker=_numbered_canvas_factory(header_lines, footer_left, footer_right))
    return buf.getvalue()
