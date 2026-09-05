"""Branded trilingual PDF reports (reportlab): a clinical page and a patient page.

Two audiences, one generator:

- `kind="clinical"` — the doctor's record: council table, per-model confidence, image
  quality, heatmap thumbnails, consensus, the doctor's sign-off and the weight-licence
  disclosure. Multi-page is fine.
- `kind="patient"` — **one page**, plain language, a traffic-light verdict, the retinal
  photograph, what it means, what to do next, and the follow-up date. Deliberately no
  probability tables and no model internals: a patient handed a table of nine softmax
  numbers reads a diagnosis into it, which is exactly what a decision-support tool must
  not imply.

Both kinds, in all three languages, carry the decision-support disclaimer and the
clinic's Law 81/2018 consent line.

Arabic is rendered right-to-left with the embedded Noto Naskh face; see
`app.services.rtl` for the shaping/bidi/font-fallback machinery. When the Arabic font or
its shaping libraries are missing the report falls back to French rather than printing a
page of .notdef boxes (`resolve_lang`).
"""
from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any, Sequence
from xml.sax.saxutils import escape

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image as RLImage,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.models.analysis import AnalysisJob
from app.models.clinic import Clinic
from app.models.report import Report
from app.models.user import User
from app.services import audit, licensing, recall as recall_rules, rtl, storage
from app.services.report_strings import Strings, strings

LANGS = ("en", "fr", "ar")
KINDS = ("clinical", "patient")

CONTENT_WIDTH = 170 * mm
_MARGIN = 20 * mm

_BRAND = colors.HexColor("#1A3C5E")
_MUTED = colors.HexColor("#5F6368")

_URGENCY_ACCENT = {
    "urgent": colors.HexColor("#B3261E"),
    "soon": colors.HexColor("#B26A00"),
    "routine": colors.HexColor("#1E7A46"),
    "abstain": colors.HexColor("#5F6368"),
}
_URGENCY_TINT = {
    "urgent": colors.HexColor("#F9DEDC"),
    "soon": colors.HexColor("#FBEACC"),
    "routine": colors.HexColor("#DDF0E4"),
    "abstain": colors.HexColor("#E8EAED"),
}

# Logo constraints — a clinic uploads whatever it has; the header box is fixed.
_LOGO_MAX_W = 34 * mm
_LOGO_MAX_H = 16 * mm


def resolve_lang(lang: str | None) -> str:
    """The language actually rendered: `ar` degrades to `fr` without font support."""
    value = (lang or "en").lower()
    if value not in LANGS:
        return "en"
    if value == "ar" and not rtl.fonts_available():
        return "fr"
    return value


def resolve_kind(kind: str | None) -> str:
    value = (kind or "clinical").lower()
    return value if value in KINDS else "clinical"


# ---------------------------------------------------------------------------
# Rendering context
# ---------------------------------------------------------------------------


@dataclass
class _Ctx:
    lang: str
    kind: str
    is_rtl: bool
    s: Strings
    font: str
    bold: str
    latin: str = "Helvetica"
    latin_bold: str = "Helvetica-Bold"

    @property
    def align(self) -> int:
        return TA_RIGHT if self.is_rtl else TA_LEFT


def _make_ctx(lang: str, kind: str) -> _Ctx:
    is_rtl = rtl.is_rtl(lang)
    regular, bold = rtl.font_pair(is_rtl)
    return _Ctx(
        lang=lang,
        kind=kind,
        is_rtl=is_rtl,
        s=strings(lang),
        font=regular,
        bold=bold,
    )


def _latin_for(ctx: _Ctx, style: ParagraphStyle) -> str:
    return ctx.latin_bold if style.fontName == ctx.bold else ctx.latin


def _para(
    ctx: _Ctx, text: Any, style: ParagraphStyle, width: float = CONTENT_WIDTH
) -> Paragraph:
    """One paragraph of plain text, shaped and font-split when the language is RTL."""
    value = "" if text is None else str(text)
    if not ctx.is_rtl:
        return Paragraph(escape(value).replace("\n", "<br/>"), style)
    latin = _latin_for(ctx, style)
    # 2pt of slack: reportlab must never re-wrap a line that is already in visual
    # order, because its wrap point lands at the wrong end of the bidi run.
    usable = max(width - 2, 10.0)
    rendered: list[str] = []
    for block in value.split("\n"):
        lines = rtl.wrap_lines(block, style.fontName, style.fontSize, usable, latin)
        rendered.extend(rtl.markup(line, latin_font=latin) for line in lines or [""])
    return Paragraph("<br/>".join(rendered), style)


def _styles(ctx: _Ctx) -> dict[str, ParagraphStyle]:
    base = dict(fontName=ctx.font, alignment=ctx.align)
    return {
        "body": ParagraphStyle("body", fontSize=9.5, leading=14, **base),
        "small": ParagraphStyle(
            "small", fontSize=8.2, leading=11.5, textColor=_MUTED, **base
        ),
        "label": ParagraphStyle(
            "label",
            fontName=ctx.bold,
            fontSize=9,
            leading=12.5,
            textColor=colors.HexColor("#333333"),
            alignment=ctx.align,
        ),
        "value": ParagraphStyle("value", fontSize=9, leading=12.5, **base),
        "clinic": ParagraphStyle(
            "clinic",
            fontName=ctx.bold,
            fontSize=16,
            leading=20,
            textColor=_BRAND,
            alignment=ctx.align,
        ),
        "title": ParagraphStyle(
            "title",
            fontName=ctx.bold,
            fontSize=13,
            leading=17,
            textColor=_BRAND,
            spaceBefore=8,
            spaceAfter=4,
            alignment=ctx.align,
        ),
        "section": ParagraphStyle(
            "section",
            fontName=ctx.bold,
            fontSize=10.5,
            leading=14,
            textColor=_BRAND,
            spaceBefore=9,
            spaceAfter=3,
            alignment=ctx.align,
        ),
        "th": ParagraphStyle(
            "th",
            fontName=ctx.bold,
            fontSize=8.5,
            leading=11,
            textColor=colors.white,
            alignment=ctx.align,
        ),
        "td": ParagraphStyle("td", fontSize=8.5, leading=11, **base),
        "banner": ParagraphStyle(
            "banner",
            fontName=ctx.bold,
            fontSize=15,
            leading=19,
            alignment=TA_CENTER,
        ),
        "banner_sub": ParagraphStyle(
            "banner_sub", fontName=ctx.font, fontSize=11, leading=15, alignment=TA_CENTER
        ),
    }


# ---------------------------------------------------------------------------
# Small formatting helpers
# ---------------------------------------------------------------------------


def _fmt_date(value: Any) -> str:
    if value is None:
        return "—"
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d")
    return str(value)


def _fmt_datetime(value: Any) -> str:
    if value is None:
        return "—"
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d %H:%M")
    return str(value)


def _image_flowable(abs_path: str, max_side_mm: float) -> RLImage | None:
    try:
        with PILImage.open(abs_path) as img:
            img = img.convert("RGB")
            img.thumbnail((720, 720))
            width_px, height_px = img.size
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            buf.seek(0)
        scale = max_side_mm * mm / max(width_px, height_px)
        return RLImage(buf, width=width_px * scale, height=height_px * scale)
    except Exception:
        return None


def _logo_flowable(clinic: Clinic | None) -> RLImage | None:
    if clinic is None or not clinic.logo_path:
        return None
    try:
        resolved = storage.resolve_asset(clinic.logo_path)
    except storage.AssetNotFound:
        return None
    try:
        with PILImage.open(resolved) as img:
            img = img.convert("RGB")
            img.thumbnail((600, 600))
            width_px, height_px = img.size
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            buf.seek(0)
        scale = min(_LOGO_MAX_W / width_px, _LOGO_MAX_H / height_px)
        return RLImage(buf, width=width_px * scale, height=height_px * scale)
    except Exception:
        return None


def _mirror(ctx: _Ctx, rows: Sequence[Sequence[Any]], widths: Sequence[float]):
    return rtl.mirror_columns(rows, widths, ctx.is_rtl)


def _rule() -> Table:
    return Table(
        [[""]],
        colWidths=[CONTENT_WIDTH],
        style=TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.8, _BRAND)]),
    )


# ---------------------------------------------------------------------------
# Report sections
# ---------------------------------------------------------------------------


def _header(ctx: _Ctx, st: dict[str, ParagraphStyle], clinic: Clinic | None) -> list[Any]:
    """Clinic header: logo + name + contact. Text-only and clean when no logo exists."""
    contact = [
        bit
        for bit in (
            clinic.address if clinic else None,
            clinic.phone if clinic else None,
        )
        if bit
    ]
    text_block: list[Any] = [_para(ctx, clinic.name if clinic else "Basira", st["clinic"])]
    if contact:
        text_block.append(_para(ctx, " · ".join(contact), st["small"]))
    if clinic and clinic.license_number:
        text_block.append(
            _para(ctx, f"{ctx.s['license_number']} {clinic.license_number}", st["small"])
        )

    logo = _logo_flowable(clinic)
    story: list[Any] = []
    if logo is None:
        story.extend(text_block)
    else:
        text_width = CONTENT_WIDTH - _LOGO_MAX_W - 6 * mm
        rows, widths = _mirror(
            ctx, [[text_block, logo]], [text_width, _LOGO_MAX_W + 6 * mm]
        )
        header = Table(rows, colWidths=widths)
        header.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT" if ctx.is_rtl else "LEFT"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        story.append(header)
    story.append(_rule())
    return story


def _kv_table(
    ctx: _Ctx, st: dict[str, ParagraphStyle], pairs: list[tuple[str, str]], columns: int = 2
) -> Table:
    """A label/value grid, `columns` pairs per row, mirrored for RTL."""
    label_w = 32 * mm
    value_w = CONTENT_WIDTH / columns - label_w
    widths: list[float] = []
    for _ in range(columns):
        widths.extend([label_w, value_w])

    rows: list[list[Any]] = []
    for index in range(0, len(pairs), columns):
        chunk = pairs[index : index + columns]
        row: list[Any] = []
        for key, value in chunk:
            row.append(_para(ctx, key, st["label"], label_w))
            row.append(_para(ctx, value, st["value"], value_w))
        while len(row) < columns * 2:
            row.extend(["", ""])
        rows.append(row)

    rows, widths = _mirror(ctx, rows, widths)
    table = Table(rows, colWidths=widths, hAlign="RIGHT" if ctx.is_rtl else "LEFT")
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("LINEBELOW", (0, 0), (-1, -2), 0.25, colors.HexColor("#DDDDDD")),
            ]
        )
    )
    return table


def _data_table(
    ctx: _Ctx,
    st: dict[str, ParagraphStyle],
    header: list[str],
    rows: list[list[str]],
    widths: list[float],
) -> Table:
    cells: list[list[Any]] = [
        [_para(ctx, text, st["th"], width - 6) for text, width in zip(header, widths)]
    ]
    for row in rows:
        cells.append(
            [_para(ctx, text, st["td"], width - 6) for text, width in zip(row, widths)]
        )
    cells, col_widths = _mirror(ctx, cells, widths)
    table = Table(cells, colWidths=col_widths, hAlign="RIGHT" if ctx.is_rtl else "LEFT")
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _BRAND),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#BBBBBB")),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#F4F6F8")],
                ),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _accent_box(
    ctx: _Ctx, flowables: list[Any], urgency_key: str, padding: float = 9
) -> Table:
    accent = _URGENCY_ACCENT.get(urgency_key, _URGENCY_ACCENT["routine"])
    tint = _URGENCY_TINT.get(urgency_key, _URGENCY_TINT["routine"])
    table = Table([[flowable] for flowable in flowables], colWidths=[CONTENT_WIDTH])
    edge = (-1, 0) if ctx.is_rtl else (0, 0)
    line = "LINEAFTER" if ctx.is_rtl else "LINEBEFORE"
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), tint),
                (line, edge, (edge[0], -1), 3, accent),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, 0), padding),
                ("BOTTOMPADDING", (0, -1), (-1, -1), padding),
                ("TOPPADDING", (0, 1), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -2), 2),
            ]
        )
    )
    return table


def _follow_up_block(
    ctx: _Ctx,
    st: dict[str, ParagraphStyle],
    plan: recall_rules.RecallPlan,
    due: date,
) -> list[Any]:
    """The recall block — printed on both report kinds so patient and chart agree."""
    s = ctx.s
    interval = s[f"interval_{plan.interval_label}"]
    action = s[f"recall_action_{plan.action}"]
    pairs = [
        (s["recall_due"], _fmt_date(due)),
        (s["recall_interval"], interval),
        (s["recall_action"], action),
    ]
    return [
        _para(ctx, s["recall"], st["section"]),
        _kv_table(ctx, st, pairs, columns=1),
        Spacer(1, 3),
        _para(ctx, s["recall_convention"], st["small"]),
    ]


# ---------------------------------------------------------------------------
# The two report bodies
# ---------------------------------------------------------------------------


def _clinical_story(
    ctx: _Ctx,
    st: dict[str, ParagraphStyle],
    *,
    clinic: Clinic | None,
    job: AnalysisJob,
    report: Report,
    plan: recall_rules.RecallPlan,
    due: date,
) -> list[Any]:
    s = ctx.s
    study = job.study
    patient = study.patient
    consensus: dict[str, Any] = job.consensus_json or {}
    quality: dict[str, Any] = job.quality_json or {}
    results: list[dict[str, Any]] = (job.result_json or {}).get("results") or []

    story: list[Any] = _header(ctx, st, clinic)
    story.append(_para(ctx, s["title"], st["title"]))

    story.append(
        _kv_table(
            ctx,
            st,
            [
                (s["patient"], f"{patient.first_name} {patient.last_name}"),
                (s["dob"], _fmt_date(patient.dob)),
                (s["sex"], patient.sex or "—"),
                (s["diabetic"], s["yes"] if patient.diabetic else s["no"]),
                (s["modality"], study.modality.upper()),
                (s["eye"], study.eye),
                (s["study_date"], _fmt_datetime(study.created_at)),
                (s["report_date"], _fmt_datetime(report.created_at)),
            ],
        )
    )

    # ---- images (submitted + heatmaps) ----
    thumbs: list[Any] = []
    for image in study.images[:3]:
        try:
            resolved = storage.resolve_asset(image.path)
        except storage.AssetNotFound:
            continue
        flowable = _image_flowable(str(resolved), 42.0)
        if flowable is not None:
            thumbs.append(flowable)
    for result in results[:3]:
        heatmap = result.get("heatmap_path")
        if not heatmap:
            continue
        try:
            resolved = storage.resolve_asset(str(heatmap))
        except storage.AssetNotFound:
            continue
        flowable = _image_flowable(str(resolved), 42.0)
        if flowable is not None:
            thumbs.append(flowable)
    if thumbs:
        story.append(_para(ctx, s["images"], st["section"]))
        thumb_row, thumb_widths = _mirror(
            ctx, [thumbs[:4]], [46 * mm] * len(thumbs[:4])
        )
        table = Table(
            thumb_row, colWidths=thumb_widths, hAlign="RIGHT" if ctx.is_rtl else "LEFT"
        )
        table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(table)

    # ---- quality ----
    if quality:
        gradeable = s["yes"] if quality.get("gradeable") else s["no"]
        issues = ", ".join(quality.get("issues") or []) or "—"
        story.append(_para(ctx, s["quality"], st["section"]))
        story.append(
            _kv_table(
                ctx,
                st,
                [
                    (s["gradeable"], gradeable),
                    (s["quality_score"], f"{quality.get('score', 0):.2f}"),
                    (s["quality_issues"], issues),
                ],
                columns=1,
            )
        )

    # ---- council table ----
    if results:
        story.append(_para(ctx, s["model_results"], st["section"]))
        council_rows: list[list[str]] = []
        for result in results:
            top = result.get("top_label")
            prob = (result.get("probabilities") or {}).get(top, 0.0)
            version = str(result.get("version", ""))
            if result.get("stub"):
                version += " (stub)"
            council_rows.append(
                [
                    str(result.get("display_name", result.get("model_id", "?"))),
                    version,
                    s.label(top),
                    f"{prob:.0%}",
                ]
            )
        story.append(
            _data_table(
                ctx,
                st,
                [s["model"], s["version"], s["finding"], s["confidence"]],
                council_rows,
                [50 * mm, 32 * mm, 62 * mm, 26 * mm],
            )
        )

    # ---- consensus ----
    verdict = consensus.get("verdict", "abstain")
    urgency = consensus.get("urgency", "routine")
    urgency_key = "abstain" if verdict == "abstain" else urgency
    accent = _URGENCY_ACCENT.get(urgency_key, _URGENCY_ACCENT["routine"])
    headline = ParagraphStyle(
        "headline",
        fontName=ctx.bold,
        fontSize=12.5,
        leading=16,
        textColor=accent,
        alignment=ctx.align,
    )
    detail = ParagraphStyle(
        "detail", fontName=ctx.font, fontSize=9, leading=13, alignment=ctx.align
    )
    story.append(_para(ctx, s["consensus"], st["section"]))
    facts = " · ".join(
        [
            f"{s['verdict']}: {s.get(f'verdict_{verdict}', verdict)}",
            f"{s['agreement']}: {consensus.get('agreement_score', 0):.2f}",
            f"{s['urgency']}: {s.get(f'urgency_{urgency_key}', urgency_key)}",
            f"{s['referable']}: {s['yes'] if consensus.get('referable') else s['no']}",
        ]
    )
    story.append(
        _accent_box(
            ctx,
            [
                _para(ctx, s.label(consensus.get("top_label")), headline, CONTENT_WIDTH - 20),
                _para(ctx, facts, detail, CONTENT_WIDTH - 20),
                _para(
                    ctx,
                    f"{s['recommendation']}: {consensus.get('recommendation', '—')}",
                    detail,
                    CONTENT_WIDTH - 20,
                ),
            ],
            urgency_key,
        )
    )

    # ---- follow-up ----
    story.extend(_follow_up_block(ctx, st, plan, due))

    # ---- doctor review + signature ----
    story.append(_para(ctx, s["review"], st["section"]))
    review = job.review
    if review is None or review.status == "pending":
        story.append(_para(ctx, s["review_pending"], st["body"]))
    else:
        reviewer_name = review.reviewer.name if review.reviewer else "—"
        template = (
            s["review_confirmed"] if review.status == "confirmed" else s["review_overridden"]
        )
        story.append(
            _para(
                ctx,
                template.format(
                    name=reviewer_name,
                    date=_fmt_datetime(review.reviewed_at),
                    label=s.label(review.label),
                ),
                st["body"],
            )
        )
        if review.notes:
            story.append(_para(ctx, f"{s['review_notes']}: {review.notes}", st["small"]))
    signature = (clinic.doctor_signature_name if clinic else None) or (
        job.review.reviewer.name if job.review and job.review.reviewer else None
    )
    if signature:
        story.append(Spacer(1, 4))
        story.append(_para(ctx, f"{s['signed_by']}: {signature}", st["body"]))

    # ---- weight licensing ----
    summary = licensing.summarize(results)
    if summary["models"]:
        story.append(_para(ctx, s["licensing"], st["section"]))
        story.append(
            _data_table(
                ctx,
                st,
                [s["model"], s["licence_class"], s["licence_terms"]],
                [
                    [
                        str(model["display_name"]),
                        str(model["licence_class"]),
                        str(model["licence_name"]),
                    ]
                    for model in summary["models"]
                ],
                [56 * mm, 42 * mm, 72 * mm],
            )
        )
        if summary["research_mode"]:
            story.append(Spacer(1, 3))
            story.append(_para(ctx, s["research_mode_notice"], st["small"]))

    if job.stub_mode:
        story.append(Spacer(1, 4))
        stub_style = ParagraphStyle(
            "stub", parent=st["small"], textColor=colors.HexColor("#B3261E")
        )
        story.append(_para(ctx, s["stub_notice"], stub_style))
    return story


def _patient_story(
    ctx: _Ctx,
    st: dict[str, ParagraphStyle],
    *,
    clinic: Clinic | None,
    job: AnalysisJob,
    report: Report,
    plan: recall_rules.RecallPlan,
    due: date,
    final_label: str | None,
) -> list[Any]:
    """One page for the person whose eye it is. No probabilities, no model internals."""
    s = ctx.s
    study = job.study
    patient = study.patient
    consensus: dict[str, Any] = job.consensus_json or {}
    verdict = consensus.get("verdict", "abstain")
    urgency_key = "abstain" if verdict == "abstain" else consensus.get("urgency", "routine")
    accent = _URGENCY_ACCENT.get(urgency_key, _URGENCY_ACCENT["routine"])

    story: list[Any] = _header(ctx, st, clinic)
    story.append(_para(ctx, s["patient_title"], st["title"]))
    story.append(
        _kv_table(
            ctx,
            st,
            [
                (s["patient"], f"{patient.first_name} {patient.last_name}"),
                (s["report_date"], _fmt_date(report.created_at)),
                (s["eye"], study.eye),
                (s["study_date"], _fmt_date(study.created_at)),
            ],
        )
    )
    story.append(Spacer(1, 6))

    # ---- traffic light ----
    banner = ParagraphStyle("banner_c", parent=st["banner"], textColor=accent)
    story.append(
        _accent_box(
            ctx,
            [
                _para(ctx, s[f"light_{urgency_key}"], banner, CONTENT_WIDTH - 20),
                _para(ctx, s.label(final_label), st["banner_sub"], CONTENT_WIDTH - 20),
            ],
            urgency_key,
            padding=11,
        )
    )
    story.append(Spacer(1, 8))

    # ---- the photograph ----
    photo: Any = None
    for image in study.images[:1]:
        try:
            resolved = storage.resolve_asset(image.path)
        except storage.AssetNotFound:
            continue
        photo = _image_flowable(str(resolved), 52.0)
    if photo is not None:
        story.append(_para(ctx, s["retinal_image"], st["section"]))
        holder = Table([[photo]], colWidths=[CONTENT_WIDTH])
        holder.setStyle(
            TableStyle(
                [
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT" if ctx.is_rtl else "LEFT"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        story.append(holder)

    # ---- what it means / what to do ----
    story.append(_para(ctx, s["what_it_means"], st["section"]))
    story.append(_para(ctx, s.meaning(final_label if verdict != "abstain" else "media_opacity"), st["body"]))
    story.append(_para(ctx, s["what_to_do"], st["section"]))
    story.append(_para(ctx, s[f"do_{urgency_key}"], st["body"]))

    # ---- next visit ----
    story.append(_para(ctx, s["your_next_visit"], st["section"]))
    next_visit = ParagraphStyle(
        "next_visit",
        fontName=ctx.bold,
        fontSize=11.5,
        leading=15,
        textColor=accent,
        alignment=ctx.align,
    )
    story.append(
        _para(
            ctx,
            f"{_fmt_date(due)} — {s[f'interval_{plan.interval_label}']} — "
            f"{s[f'recall_action_{plan.action}']}",
            next_visit,
        )
    )
    story.append(Spacer(1, 3))
    story.append(_para(ctx, s["recall_convention"], st["small"]))
    story.append(Spacer(1, 6))
    story.append(_para(ctx, s["questions"], st["body"]))
    return story


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def _footer_lines(ctx: _Ctx, clinic: Clinic | None) -> list[str]:
    """Disclaimer + consent line on every page of every kind, in every language."""
    lines = [ctx.s["disclaimer"]]
    consent = (clinic.consent_text if clinic else None) or ctx.s["consent_default"]
    lines.append(consent)
    if clinic and clinic.report_footer:
        lines.append(clinic.report_footer)
    return lines


def generate_report(
    db: Session,
    job: AnalysisJob,
    lang: str,
    actor: User,
    kind: str = "clinical",
) -> Report:
    """Render one PDF for `job` and record it. Returns the persisted `Report` row."""
    lang = resolve_lang(lang)
    kind = resolve_kind(kind)
    ctx = _make_ctx(lang, kind)
    st = _styles(ctx)

    clinic = db.get(Clinic, job.clinic_id)
    study = job.study
    patient = study.patient

    report = Report(
        id=str(uuid.uuid4()),
        analysis_id=job.id,
        clinic_id=job.clinic_id,
        lang=lang,
        kind=kind,
        path="",
        created_by=actor.id,
        created_at=utcnow(),
    )
    rel_path = f"reports/{job.clinic_id}/{report.id}.pdf"
    report.path = rel_path
    abs_path = storage.data_path(rel_path)
    abs_path.parent.mkdir(parents=True, exist_ok=True)

    consensus: dict[str, Any] = job.consensus_json or {}
    review = job.review
    final_label = (
        review.label if review and review.status != "pending" else consensus.get("top_label")
    )
    plan = recall_rules.plan_for(
        final_label, verdict=consensus.get("verdict"), diabetic=bool(patient.diabetic)
    )
    due = _due_date_for(db, job, plan)

    if kind == "patient":
        story = _patient_story(
            ctx,
            st,
            clinic=clinic,
            job=job,
            report=report,
            plan=plan,
            due=due,
            final_label=final_label,
        )
    else:
        story = _clinical_story(
            ctx, st, clinic=clinic, job=job, report=report, plan=plan, due=due
        )

    footer_lines = _footer_lines(ctx, clinic)

    def _footer(canvas: Any, _doc: Any) -> None:
        canvas.saveState()
        canvas.setFillColor(_MUTED)
        y = 14 * mm
        for line in footer_lines:
            if ctx.is_rtl:
                rtl.draw_runs(
                    canvas,
                    line[:200],
                    A4[0] / 2,
                    y,
                    size=7.5,
                    arabic_font=ctx.font,
                    latin_font=ctx.latin,
                    align="center",
                )
            else:
                canvas.setFont("Helvetica", 7.5)
                canvas.drawCentredString(A4[0] / 2, y, line[:200])
            y -= 3.6 * mm
        canvas.restoreState()

    # A zero-padding frame, not SimpleDocTemplate: its frame silently adds 6pt of
    # padding per side, which would make the usable width 12pt narrower than
    # CONTENT_WIDTH. RTL paragraphs are pre-wrapped at CONTENT_WIDTH here (reportlab
    # cannot wrap visual-order Arabic without scrambling line order), so a width the
    # builder and the frame disagree about re-wraps the shaped line and throws the
    # first word of every paragraph onto a line of its own.
    doc = BaseDocTemplate(
        str(abs_path),
        pagesize=A4,
        leftMargin=_MARGIN,
        rightMargin=_MARGIN,
        topMargin=16 * mm,
        bottomMargin=26 * mm,
        title=f"Basira report {report.id}",
        author=(clinic.name if clinic else "Basira"),
        subject=f"{kind} / {lang}",
    )
    frame = Frame(
        doc.leftMargin,
        doc.bottomMargin,
        doc.width,
        doc.height,
        id="body",
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )
    doc.addPageTemplates([PageTemplate(id="report", frames=[frame], onPage=_footer)])
    doc.build(story)

    db.add(report)
    audit.log(
        db,
        clinic_id=job.clinic_id,
        actor_id=actor.id,
        action="report.generated",
        entity_type="report",
        entity_id=report.id,
        meta={"analysis_id": job.id, "lang": lang, "kind": kind},
    )
    db.commit()
    db.refresh(report)
    return report


def _due_date_for(db: Session, job: AnalysisJob, plan: recall_rules.RecallPlan) -> date:
    """Prefer the recall task's date so the PDF and the worklist can never disagree."""
    from sqlalchemy import select

    from app.models.recall import RecallTask

    task = db.scalar(select(RecallTask).where(RecallTask.analysis_id == job.id))
    return task.due_date if task is not None else plan.due_date()
