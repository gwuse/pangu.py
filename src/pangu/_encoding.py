"""Encoding auto-detection, BOM handling, and binary safeguards for CJK text files."""

from __future__ import annotations

import codecs
from dataclasses import dataclass

_BOM_MAP: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)

# Ordered candidate encodings for heuristic fallback on legacy CJK files.
_CANDIDATE_ENCODINGS: tuple[str, ...] = (
    "utf-8",
    "gb18030",
    "shift_jis",
    "big5",
    "euc_kr",
    "cp1252",
)


@dataclass(frozen=True)
class DetectedText:
    """Decoded text paired with detected encoding metadata."""

    text: str
    encoding: str
    has_bom: bool
    newline: str


def detect_newline(text: str) -> str:
    """Return the dominant line ending in ``text`` (``\\r\\n``, ``\\r``, or ``\\n``)."""
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    if crlf >= lf and crlf >= cr and crlf > 0:
        return "\r\n"
    if cr > lf and cr > 0:
        return "\r"
    return "\n"


def is_binary_bytes(raw: bytes) -> bool:
    """Return True if ``raw`` appears to be binary rather than text (UTF-16/32 BOMs are text)."""
    if not raw:
        return False
    for bom, _ in _BOM_MAP:
        if raw.startswith(bom):
            return False
    sample = raw[:8192]
    if b"\x00" in sample:
        return True
    control_count = sum(1 for b in sample if b < 32 and b not in (9, 10, 12, 13))
    return (control_count / len(sample)) > 0.15


def _score_decoded_text(text: str, encoding: str) -> float:
    """Score decoded CJK text plausibility to disambiguate overlapping legacy encodings."""
    cjk_common = 0
    kana = 0
    hangul = 0
    cjk_ext_or_rare = 0
    replacement = 0
    weird_ctrl = 0
    halfwidth_katakana = 0
    cjk_punct = 0
    mixed_han_hangul_transitions = 0

    prev_kind = ""
    for ch in text:
        code = ord(ch)
        kind = ""
        if 0x4E00 <= code <= 0x9FFF:
            cjk_common += 1
            kind = "han"
        elif 0x3040 <= code <= 0x30FF:
            kana += 1
            kind = "kana"
        elif 0xAC00 <= code <= 0xD7AF or 0x1100 <= code <= 0x11FF:
            hangul += 1
            kind = "hangul"
        elif 0x3000 <= code <= 0x303F or 0xFF01 <= code <= 0xFF5E:
            cjk_punct += 1
        elif 0xFF65 <= code <= 0xFF9F:
            halfwidth_katakana += 1
        elif 0x3400 <= code <= 0x4DBF or 0xF900 <= code <= 0xFAFF:
            cjk_ext_or_rare += 1
            kind = "han"
        elif ch == "\ufffd":
            replacement += 1
        elif code < 32 and ch not in "\t\n\r\f":
            weird_ctrl += 1
        elif 0x80 <= code <= 0x9F:
            weird_ctrl += 1

        if prev_kind and kind and {prev_kind, kind} == {"han", "hangul"}:
            mixed_han_hangul_transitions += 1
        if kind or ch in " \t\n\r":
            prev_kind = kind

    score = cjk_common * 3.0 + kana * 3.5 + hangul * 3.0 + cjk_punct * 2.0
    score -= mixed_han_hangul_transitions * 6.0
    score -= cjk_ext_or_rare * 0.5
    score -= halfwidth_katakana * 1.5
    score -= replacement * 50.0
    score -= weird_ctrl * 20.0

    # Tie-break preferences matching script signals
    if encoding == "gb18030" and cjk_common > 0 and kana == 0 and hangul == 0:
        score += 2.0
    elif encoding == "big5" and cjk_common > 0 and kana == 0 and hangul == 0:
        score += 1.0
    elif encoding == "shift_jis" and kana > 0:
        score += 3.0
    elif encoding == "euc_kr" and hangul > 0 and mixed_han_hangul_transitions == 0:
        score += 2.5
    elif encoding == "cp1252":
        score -= 5.0
    return score


def detect_and_decode(raw: bytes, encoding: str = "auto") -> DetectedText:
    """Decode ``raw`` using explicit ``encoding`` or auto-detection for UTF/CJK encodings."""
    if encoding.lower() != "auto":
        norm_enc = encoding.lower().replace("_", "-")
        has_bom = False
        if norm_enc in ("utf-8", "utf8") and raw.startswith(codecs.BOM_UTF8):
            text = raw.decode("utf-8-sig")
            has_bom = True
            return DetectedText(text=text, encoding="utf-8", has_bom=True, newline=detect_newline(text))
        if norm_enc in ("utf-8-sig",):
            has_bom = raw.startswith(codecs.BOM_UTF8)
            text = raw.decode("utf-8-sig")
            return DetectedText(text=text, encoding="utf-8", has_bom=has_bom, newline=detect_newline(text))
        for bom, bom_enc in _BOM_MAP[1:]:
            if raw.startswith(bom):
                has_bom = True
                break
        text = raw.decode(encoding)
        return DetectedText(text=text, encoding=encoding, has_bom=has_bom, newline=detect_newline(text))

    for bom, bom_enc in _BOM_MAP:
        if raw.startswith(bom):
            text = raw.decode(bom_enc)
            canonical = "utf-8" if bom_enc == "utf-8-sig" else bom_enc
            return DetectedText(text=text, encoding=canonical, has_bom=True, newline=detect_newline(text))

    if raw.isascii():
        text = raw.decode("utf-8")
        return DetectedText(text=text, encoding="utf-8", has_bom=False, newline=detect_newline(text))

    # Strict UTF-8 succeeds almost only on valid UTF-8 sequences.
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    else:
        return DetectedText(text=text, encoding="utf-8", has_bom=False, newline=detect_newline(text))

    best: tuple[float, str, str] | None = None
    for cand in _CANDIDATE_ENCODINGS[1:]:
        try:
            decoded = raw.decode(cand)
        except UnicodeDecodeError:
            continue
        score = _score_decoded_text(decoded, cand)
        if best is None or score > best[0]:
            best = (score, cand, decoded)

    if best is not None:
        _, chosen_enc, decoded = best
        return DetectedText(text=decoded, encoding=chosen_enc, has_bom=False, newline=detect_newline(decoded))

    raise UnicodeDecodeError("auto", raw, 0, min(len(raw), 1), "Unable to decode bytes with supported UTF/CJK encodings")


def encode_text(text: str, encoding: str, *, bom: bool | None = None) -> bytes:
    """Encode ``text`` with ``encoding``, optionally prepending a UTF-8 BOM."""
    norm = encoding.lower().replace("_", "-")
    if norm in ("utf-8", "utf8", "utf-8-sig"):
        use_bom = (norm == "utf-8-sig") if bom is None else bom
        if use_bom:
            return codecs.BOM_UTF8 + text.lstrip("\ufeff").encode("utf-8")
        return text.lstrip("\ufeff").encode("utf-8")
    return text.encode(encoding)
