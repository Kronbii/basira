"""Right-to-left (Arabic) text support for reportlab PDFs.

reportlab has no Unicode bidi/shaping engine: it draws the code points it is given,
left to right, with whatever glyph the font maps 1:1. Arabic therefore needs three
things done *before* the string reaches a Paragraph:

1. **An embedded Arabic font.** Core PDF fonts (Helvetica…) have no Arabic glyphs, so
   `NotoNaskhArabic-Regular/Bold.ttf` (SIL Open Font License 1.1, `app/assets/fonts/`)
   is registered with `pdfmetrics` as a TrueType font and as a font *family* so that
   reportlab's `<b>` markup resolves to the bold face.
2. **Contextual shaping.** Arabic letters change form by position (initial/medial/final
   /isolated). `arabic_reshaper` rewrites the logical string into the Unicode Arabic
   Presentation Forms (U+FB50–U+FEFF) that the font maps directly.
3. **Bidi reordering.** `python-bidi.get_display` applies UAX#9 so the *visual* order of
   the shaped run is what reportlab's left-to-right drawing produces. Latin words and
   digits embedded in Arabic keep their own direction.

Everything degrades gracefully: if the font file or either library is missing,
`fonts_available()` is False and the report code falls back to French (see
`reportgen.resolve_lang`) instead of emitting a page of black boxes.

Layout mirroring (right-aligned paragraphs, reversed table columns, right-anchored
header/footer) is separate from shaping and lives in the `mirror_*` helpers here so the
report builder stays readable.
"""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Any, Sequence, TypeVar

log = logging.getLogger("basira.rtl")

FONTS_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
ARABIC_FONT = "NotoNaskhArabic"
ARABIC_FONT_BOLD = "NotoNaskhArabic-Bold"
_REGULAR_TTF = FONTS_DIR / "NotoNaskhArabic-Regular.ttf"
_BOLD_TTF = FONTS_DIR / "NotoNaskhArabic-Bold.ttf"

RTL_LANGS = frozenset({"ar"})

# Arabic block, supplement, extended-A, and the presentation forms reshaping emits.
_ARABIC_RANGES = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)

T = TypeVar("T")


def is_rtl(lang: str | None) -> bool:
    return (lang or "") in RTL_LANGS


def has_arabic(text: str) -> bool:
    return any(
        any(low <= ord(ch) <= high for low, high in _ARABIC_RANGES) for ch in text
    )


@lru_cache(maxsize=1)
def fonts_available() -> bool:
    """Register the Arabic faces with reportlab once. False when unavailable."""
    if not (_REGULAR_TTF.is_file() and _BOLD_TTF.is_file()):
        log.warning(
            "Arabic font missing under %s — Arabic reports will fall back to French",
            FONTS_DIR,
        )
        return False
    try:
        import arabic_reshaper  # noqa: F401
        from bidi.algorithm import get_display  # noqa: F401
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
    except Exception as exc:  # pragma: no cover - only when deps are absent
        log.warning("Arabic text shaping unavailable (%s) — falling back to French", exc)
        return False

    try:
        pdfmetrics.registerFont(TTFont(ARABIC_FONT, str(_REGULAR_TTF)))
        pdfmetrics.registerFont(TTFont(ARABIC_FONT_BOLD, str(_BOLD_TTF)))
        pdfmetrics.registerFontFamily(
            ARABIC_FONT,
            normal=ARABIC_FONT,
            bold=ARABIC_FONT_BOLD,
            italic=ARABIC_FONT,
            boldItalic=ARABIC_FONT_BOLD,
        )
    except Exception as exc:  # pragma: no cover - corrupt font file
        log.warning("Arabic font registration failed (%s) — falling back to French", exc)
        return False
    return True


def shape(text: Any) -> str:
    """Reshape + bidi-reorder a logical-order string into visual order.

    Safe on any input: non-Arabic strings and unavailable dependencies pass through.
    Call this on the *final* plain-text string — never on reportlab markup, because the
    bidi pass would move the tag characters relative to the Arabic runs.
    """
    value = "" if text is None else str(text)
    if not value or not has_arabic(value) or not fonts_available():
        return value
    import arabic_reshaper
    from bidi.algorithm import get_display

    try:
        return get_display(arabic_reshaper.reshape(value))
    except Exception:  # pragma: no cover - shaper never raises in practice
        return value


@lru_cache(maxsize=1)
def _arabic_charset() -> frozenset[int]:
    """Code points the Arabic face can actually draw.

    Noto Naskh Arabic is an Arabic-only face: it carries Arabic, Arabic-Indic digits,
    ASCII digits and a little punctuation, but **no Latin letters** and no `-`, `/`, `%`,
    `(`, `)`, `—` or `·`. Drawing a patient name or an ISO date with it would emit
    .notdef boxes, so every string is split into runs and the unsupported ones are drawn
    with Helvetica instead (see `split_runs`).
    """
    if not fonts_available():
        return frozenset()
    from reportlab.pdfbase import pdfmetrics

    try:
        return frozenset(pdfmetrics.getFont(ARABIC_FONT).face.charToGlyph.keys())
    except Exception:  # pragma: no cover - font registered above, so unreachable
        return frozenset()


def split_runs(visual_text: str) -> list[tuple[str, bool]]:
    """Split an already-shaped (visual-order) string into `(segment, use_arabic_font)`.

    Safe to apply after bidi reordering: switching fonts never moves glyphs, so the
    visual order the bidi pass produced is preserved exactly.
    """
    charset = _arabic_charset()
    if not visual_text:
        return []
    if not charset:
        return [(visual_text, False)]
    runs: list[tuple[str, bool]] = []
    buffer: list[str] = []
    current: bool | None = None
    for ch in visual_text:
        # A space belongs to whichever run it follows: it exists in both faces, and
        # keeping it in place avoids a font switch per word.
        supported = ord(ch) in charset if ch != " " else (current is not False)
        if current is None or supported == current:
            buffer.append(ch)
            current = supported
        else:
            runs.append(("".join(buffer), bool(current)))
            buffer = [ch]
            current = supported
    if buffer:
        runs.append(("".join(buffer), bool(current)))
    return runs


def markup(text: Any, *, latin_font: str = "Helvetica") -> str:
    """Shape `text` and return reportlab paragraph markup with per-run font tags.

    The returned string is XML-escaped and safe to hand to `Paragraph`. Latin runs
    (names, ISO dates, percentages) are wrapped in `<font name="Helvetica">` so they do
    not fall into the Arabic face's .notdef box.
    """
    from xml.sax.saxutils import escape

    shaped = shape(text)
    if not shaped:
        return ""
    parts: list[str] = []
    for segment, arabic in split_runs(shaped):
        escaped = escape(segment)
        parts.append(escaped if arabic else f'<font name="{latin_font}">{escaped}</font>')
    return "".join(parts)


def measure(
    text: str, *, size: float, arabic_font: str = ARABIC_FONT, latin_font: str = "Helvetica"
) -> float:
    """Width of a *logical-order* string once shaped and drawn with both faces."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    total = 0.0
    for segment, arabic in split_runs(shape(text)):
        total += stringWidth(segment, arabic_font if arabic else latin_font, size)
    return total


def wrap_lines(
    text: str,
    font_name: str,
    font_size: float,
    max_width: float,
    latin_font: str = "Helvetica",
) -> list[str]:
    """Greedily wrap logical-order text into lines that fit `max_width` when shaped.

    Needed because bidi reordering happens per string: if a whole RTL paragraph were
    shaped and handed to reportlab, reportlab's own left-to-right wrapper would emit the
    lines bottom-to-top. Wrapping first, then shaping each line, keeps line order correct
    and per-line visual order correct. Widths are measured on the *shaped* candidate with
    the same two-font run split used to draw it, so the measurement matches the output.
    """
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        candidate = current + [word]
        width = measure(
            " ".join(candidate),
            size=font_size,
            arabic_font=font_name,
            latin_font=latin_font,
        )
        if not current or width <= max_width:
            current = candidate
        else:
            lines.append(" ".join(current))
            current = [word]
    if current:
        lines.append(" ".join(current))
    return lines


def draw_runs(
    canvas: Any,
    text: str,
    x: float,
    y: float,
    *,
    size: float,
    arabic_font: str = ARABIC_FONT,
    latin_font: str = "Helvetica",
    align: str = "left",
) -> None:
    """Draw one line of mixed Arabic/Latin text on a raw canvas (page footers).

    `align` is `left`, `right` or `center` and positions the *whole* shaped line; the
    runs inside it are always painted left to right, which is what the bidi pass already
    accounted for.
    """
    runs = split_runs(shape(text))
    if not runs:
        return
    total = measure(text, size=size, arabic_font=arabic_font, latin_font=latin_font)
    if align == "right":
        cursor = x - total
    elif align == "center":
        cursor = x - total / 2
    else:
        cursor = x
    from reportlab.pdfbase.pdfmetrics import stringWidth

    for segment, arabic in runs:
        font = arabic_font if arabic else latin_font
        canvas.setFont(font, size)
        canvas.drawString(cursor, y, segment)
        cursor += stringWidth(segment, font, size)


def font_pair(rtl: bool) -> tuple[str, str]:
    """(regular, bold) font names for the direction."""
    if rtl and fonts_available():
        return ARABIC_FONT, ARABIC_FONT_BOLD
    return "Helvetica", "Helvetica-Bold"


def mirror_row(row: Sequence[T]) -> list[T]:
    """Reverse one table row so column order reads right-to-left."""
    return list(reversed(row))


def mirror_rows(rows: Sequence[Sequence[T]]) -> list[list[T]]:
    return [mirror_row(row) for row in rows]


def mirror_index(index: int, width: int) -> int:
    """Map a logical column index onto its mirrored position."""
    return width - 1 - index


def mirror_columns(
    rows: Sequence[Sequence[T]], widths: Sequence[float], rtl: bool
) -> tuple[list[list[T]], list[float]]:
    """Mirror rows and column widths together when rendering RTL."""
    if not rtl:
        return [list(row) for row in rows], list(widths)
    return mirror_rows(rows), list(reversed(widths))
