import re
import unicodedata
from fractions import Fraction
from typing import Optional


def _format_decimal(n: Fraction) -> str:
    text = f"{float(n):.4f}".rstrip("0").rstrip(".")
    return text if text else "0"


def _space_before_unicode_fractions(text: str) -> str:
    chars: list[str] = []
    for i, ch in enumerate(text):
        if i > 0 and text[i - 1].isdigit() and "⁄" in unicodedata.normalize("NFKC", ch):
            chars.append(" ")
        chars.append(ch)
    return "".join(chars)


def _unglue_mixed_fraction(num_str: str, den_str: str) -> Optional[tuple[str, int, int]]:
    den = int(den_str)
    if den <= 0:
        return None
    sign = "-" if num_str.startswith("-") else ""
    digits = num_str[1:] if sign else num_str
    if int(digits) < den:
        return None
    for frac_len in range(len(str(den - 1)), 0, -1):
        if frac_len >= len(digits):
            continue
        whole, frac_num = digits[:-frac_len], digits[-frac_len:]
        if not whole or frac_num.startswith("0"):
            continue
        fn = int(frac_num)
        if 0 < fn < den:
            return f"{sign}{whole}", fn, den
    return None


def _normalize_measurement_text(value: str) -> str:
    text = _space_before_unicode_fractions(value.strip())
    text = unicodedata.normalize("NFKC", text)
    text = (
        text.replace("⁄", "/")
        .replace('"', "")
        .replace("″", "")
        .replace("'", "")
        .replace("'", "")
    )
    text = re.sub(r"(\d)-(\d+\s*/\s*\d+)", r"\1 \2", text)
    return " ".join(text.split())


def _convert_clean_measurement(text: str) -> str | None:
    mixed = re.fullmatch(r"(-?\d+)\s+(\d+)\s*/\s*(\d+)", text)
    if mixed:
        whole, num, den = mixed.groups()
        if int(den) == 0:
            return None
        return _format_decimal(Fraction(whole) + Fraction(int(num), int(den)))

    bare = re.fullmatch(r"(-?\d+)\s*/\s*(\d+)", text)
    if bare:
        num, den = bare.groups()
        if int(den) == 0:
            return None
        glued = _unglue_mixed_fraction(num, den)
        if glued is not None:
            whole, fn, fd = glued
            return _format_decimal(Fraction(whole) + Fraction(fn, fd))
        return _format_decimal(Fraction(int(num), int(den)))

    if re.fullmatch(r"-?\d+(?:\.\d+)?", text):
        return _format_decimal(Fraction(text))

    return None


_LEADING_MEASUREMENT = re.compile(
    r"(-?\d+(?:\s+\d+\s*/\s*\d+)?|\d+\s*/\s*\d+)"
)


def fraction_to_decimal(value: str) -> str:
    if not isinstance(value, str):
        return value

    raw = value.strip()
    if raw in ("", "-", "—", "--"):
        return raw

    text = _normalize_measurement_text(raw)
    converted = _convert_clean_measurement(text)
    if converted is not None:
        return converted

    match = _LEADING_MEASUREMENT.match(text)
    if match:
        converted = _convert_clean_measurement(match.group(1).strip())
        if converted is not None:
            return converted

    return raw


_BLEED_SUFFIX = re.compile(
    r"""["″']?\s*(?:[-–|>]+\s*(?:\d+\s*)?(?:\([A-Za-z]+\)|\[[A-Za-z]+\]|[A-Za-z]+)?|\[[A-Za-z]+\])\s*$""",
    re.IGNORECASE,
)


def strip_bleed(value: str) -> str:
    if not isinstance(value, str):
        return value
    v = value.strip()
    v = re.sub(r"^\([A-Za-z]+\)\s*", "", v)
    prev = None
    while prev != v:
        prev = v
        v = _BLEED_SUFFIX.sub("", v).strip()
    return v


_WH_PREFIX = re.compile(r"^(?:W(?:IDTH)?|H(?:EIGHT)?)\s*:\s*", re.IGNORECASE)
_WH_COMBINED = re.compile(
    r"^\s*(?:W(?:IDTH)?\s*:\s*(.+?))\s*(?:,\s*|\s+)H(?:EIGHT)?\s*:\s*(.+?)\s*$",
    re.IGNORECASE,
)
_AXB = re.compile(r"^(.+?)\s*x\s*(.+)$", re.IGNORECASE)


def _strip_wh_label(value: str) -> str:
    return _WH_PREFIX.sub("", strip_bleed(value)).strip()


def _split_combined_wh(value: str) -> tuple[str, str] | None:
    m = _WH_COMBINED.match(value.strip())
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return None


def _split_axb(value: str) -> tuple[str, str] | None:
    m = _AXB.match(_strip_wh_label(value))
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return None


def prepare_width_height(width: str, height: str) -> tuple[str, str]:
    w = str(width or "").strip()
    h = str(height or "").strip()

    for candidate in (w, h):
        if not candidate:
            continue
        combined = _split_combined_wh(candidate)
        if combined:
            w, h = combined
            break

    if h:
        h = _strip_wh_label(h)
    w_clean = _strip_wh_label(w)
    if not h:
        axb = _split_axb(w)
        if axb:
            w, h = axb
        else:
            w = w_clean
    else:
        w = w_clean

    return strip_bleed(w), strip_bleed(h)


def normalize_measurement_unit(unit: str) -> str:
    u = (unit or "").strip().lower().rstrip(".")
    if u in ("in", "inch", "inches"):
        return "in"
    if u in ("ft", "feet"):
        return "ft"
    if u in ("m", "meter", "metre", "meters", "metres"):
        return "m"
    return (unit or "").strip()
