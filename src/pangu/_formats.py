"""Format-aware CJK typography: Markdown, Subtitles/Lyrics (SRT/VTT/LRC/ASS), and optional rules."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pangu._core import CJK, PlaceholderReplacer, space_text

_FULLWIDTH_ALNUM_TRANS = str.maketrans(
    "０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ",
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
)

_CJK_HALF_PUNCT_MAP = {
    ",": "，",
    ";": "；",
    ":": "：",
    "!": "！",
    "?": "？",
}
_CJK_HALF_PUNCT_RE = re.compile(rf"([{CJK}])([,;:\!\?])[ \t]*(?!//)")
_INLINE_COLLAPSE_RE = re.compile(r"(?<=\S) {2,}")

# Markdown structural patterns
_FRONTMATTER_RE = re.compile(r"\A(?:\ufeff)?(---|\+\+\+)\r?\n[\s\S]*?\r?\n\1(?:\r?\n|\Z)")
_FENCE_START_RE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})(.*)$")
_HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")
_HTML_RAW_BLOCK_RE = re.compile(r"<(pre|code|script|style)(?:\s[^>]*)?>[\s\S]*?</\1\s*>", re.IGNORECASE)
_INLINE_CODE_RE = re.compile(r"(`+)([^\n`]|[^`\n][\s\S]*?[^`\n])\1")
_DISPLAY_MATH_RE = re.compile(r"\$\$[\s\S]+?\$\$")
_INLINE_MATH_RE = re.compile(r"(?<!\\)\$(?!\s)([^$\n]+?)(?<!\s)(?<!\\)\$")
_MD_REF_DEF_RE = re.compile(r"^[ ]{0,3}\[[^\]]+\]:[ \t]+\S+.*$", re.MULTILINE)
_MD_LINK_TARGET_RE = re.compile(r"\]\((<[^>\n]+>|[^()\s\n]+(?:\([^()\s\n]*\)[^()\s\n]*)*)((?:[ \t]+(?:\"[^\"]*\"|'[^']*'))?)\)")

# Subtitle / lyric patterns
_LRC_TIME_PREFIX_RE = re.compile(r"^((?:\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\])+)(.*)$")
_LRC_META_RE = re.compile(r"^\[[A-Za-z][A-Za-z0-9_-]*:[^\]]*\]\s*$")
_LRC_INLINE_TIME_RE = re.compile(r"<\d{1,3}:\d{2}(?:[.:]\d{1,3})?>")
_SRT_VTT_TIME_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}\s*-->\s*\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}")
_ASS_EVENT_RE = re.compile(r"^((?:Dialogue|Comment):(?:[^,]*,){9})(.*)$", re.IGNORECASE)
_ASS_OVERRIDE_RE = re.compile(r"\{[^}]*\}")
_ASS_BREAK_RE = re.compile(r"(\\[Nnh])")
_SRT_ASS_TAG_RE = re.compile(r"\{\\[^}]*\}")

_MARKDOWN_EXTS = frozenset({".md", ".markdown", ".mdx", ".mkd"})
_SUBTITLE_EXTS = {
    ".srt": "srt",
    ".vtt": "vtt",
    ".lrc": "lrc",
    ".ass": "ass",
    ".ssa": "ass",
}


@dataclass(frozen=True)
class TypographyOptions:
    """Optional CJK typography post/pre-processing rules on top of ``space_text``."""

    fullwidth_ascii: bool = False
    trim_trailing: bool = False
    collapse_spaces: bool = False
    cjk_punctuation: bool = False


def _apply_line_cleanup(text: str, options: TypographyOptions) -> str:
    if not (options.collapse_spaces or options.trim_trailing):
        return text
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    for line in lines:
        if line.endswith("\r\n"):
            body, eol = line[:-2], "\r\n"
        elif line.endswith(("\n", "\r")):
            body, eol = line[:-1], line[-1]
        else:
            body, eol = line, ""
        if options.collapse_spaces:
            body = _INLINE_COLLAPSE_RE.sub(" ", body)
        if options.trim_trailing:
            body = body.rstrip(" \t")
        out.append(body + eol)
    return "".join(out)


def apply_typography_rules(text: str, options: TypographyOptions | None = None) -> str:
    """Run ``space_text`` with optional :class:`TypographyOptions`."""
    opts = options or TypographyOptions()
    work = text
    if opts.fullwidth_ascii:
        work = work.translate(_FULLWIDTH_ALNUM_TRANS)
    if opts.cjk_punctuation:
        work = _CJK_HALF_PUNCT_RE.sub(lambda m: f"{m.group(1)}{_CJK_HALF_PUNCT_MAP[m.group(2)]}", work)
    work = space_text(work)
    return _apply_line_cleanup(work, opts)


def _format_prose_segment(segment: str, options: TypographyOptions) -> str:
    """Format a Markdown prose chunk while shielding inline code, math, HTML comments, and link targets."""
    if not segment:
        return segment

    raw_holder = PlaceholderReplacer("MD_RAW_", "\ue010", "\ue011")
    target_holder = PlaceholderReplacer("MD_TARGET_", "\ue012", "\ue013")

    def stash_raw(match: re.Match[str]) -> str:
        return raw_holder.store(match.group(0))

    work = _HTML_COMMENT_RE.sub(stash_raw, segment)
    work = _HTML_RAW_BLOCK_RE.sub(stash_raw, work)
    work = _MD_REF_DEF_RE.sub(stash_raw, work)
    work = _INLINE_CODE_RE.sub(stash_raw, work)
    work = _DISPLAY_MATH_RE.sub(stash_raw, work)
    work = _INLINE_MATH_RE.sub(stash_raw, work)

    def stash_link_target(match: re.Match[str]) -> str:
        target = match.group(1)
        title = match.group(2)
        if title:
            title_inner = title.strip()
            quote_ch = title_inner[0]
            formatted_inner = apply_typography_rules(title_inner[1:-1], options)
            title = f" {quote_ch}{formatted_inner}{quote_ch}"
        return f"]({target_holder.store(target + title)})"

    work = _MD_LINK_TARGET_RE.sub(stash_link_target, work)
    work = apply_typography_rules(work, options)
    work = target_holder.restore(work)
    return raw_holder.restore(work)


def space_markdown(text: str, *, options: TypographyOptions | None = None) -> str:
    """Apply CJK spacing to Markdown while preserving frontmatter, fenced code, math, and link URLs."""
    if not text:
        return text
    opts = options or TypographyOptions()
    parts: list[str] = []
    pos = 0

    fm_match = _FRONTMATTER_RE.match(text)
    if fm_match:
        parts.append(fm_match.group(0))
        pos = fm_match.end()

    lines = text[pos:].splitlines(keepends=True)
    prose_buf: list[str] = []
    fence_char: str | None = None
    fence_len = 0

    for line in lines:
        stripped = line.rstrip("\r\n")
        if fence_char is None:
            m = _FENCE_START_RE.match(stripped)
            if m:
                if prose_buf:
                    parts.append(_format_prose_segment("".join(prose_buf), opts))
                    prose_buf.clear()
                fence_char = m.group(1)[0]
                fence_len = len(m.group(1))
                parts.append(line)
            else:
                prose_buf.append(line)
        else:
            parts.append(line)
            close_candidate = stripped.strip()
            if close_candidate and set(close_candidate) == {fence_char} and len(close_candidate) >= fence_len:
                fence_char = None
                fence_len = 0

    if prose_buf:
        parts.append(_format_prose_segment("".join(prose_buf), opts))

    return "".join(parts)


def _split_eol(line: str) -> tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith(("\n", "\r")):
        return line[:-1], line[-1]
    return line, ""


def _detect_subtitle_format(text: str) -> str:
    if "[Script Info]" in text or "Dialogue:" in text:
        return "ass"
    stripped = text.lstrip("\ufeff \t\r\n")
    if stripped.startswith("WEBVTT"):
        return "vtt"
    if _SRT_VTT_TIME_RE.search(text):
        return "srt"
    if _LRC_TIME_PREFIX_RE.search(text) or _LRC_META_RE.search(text):
        return "lrc"
    return "srt"


def _space_lrc(text: str, opts: TypographyOptions) -> str:
    out: list[str] = []
    for line in text.splitlines(keepends=True):
        body, eol = _split_eol(line)
        if _LRC_META_RE.match(body):
            out.append(line)
            continue
        m = _LRC_TIME_PREFIX_RE.match(body)
        if m:
            prefix, lyric = m.group(1), m.group(2)
            if not lyric.strip():
                out.append(line)
                continue
            leading_ws = lyric[: len(lyric) - len(lyric.lstrip(" \t"))]
            lyric_core = lyric[len(leading_ws) :]
            karaoke_holder = PlaceholderReplacer("LRC_K_", "\ue014", "\ue015")
            lyric_core = _LRC_INLINE_TIME_RE.sub(lambda km: karaoke_holder.store(km.group(0)), lyric_core)
            formatted = apply_typography_rules(lyric_core, opts)
            formatted = karaoke_holder.restore(formatted)
            out.append(f"{prefix}{leading_ws}{formatted}{eol}")
        else:
            out.append(apply_typography_rules(body, opts) + eol)
    return "".join(out)


def _space_srt_or_vtt(text: str, opts: TypographyOptions, *, is_vtt: bool) -> str:
    out: list[str] = []
    in_ignored_block = False
    for line in text.splitlines(keepends=True):
        body, eol = _split_eol(line)
        stripped = body.strip()
        if is_vtt:
            if stripped.startswith("WEBVTT"):
                out.append(line)
                continue
            if stripped.startswith(("NOTE", "STYLE", "REGION")):
                in_ignored_block = True
                out.append(line)
                continue
            if in_ignored_block:
                out.append(line)
                if not stripped:
                    in_ignored_block = False
                continue

        if not stripped or stripped.isdigit() or _SRT_VTT_TIME_RE.search(stripped):
            out.append(line)
            continue

        tag_holder = PlaceholderReplacer("SUB_TAG_", "\ue016", "\ue017")
        protected = _SRT_ASS_TAG_RE.sub(lambda tm: tag_holder.store(tm.group(0)), body)
        formatted = apply_typography_rules(protected, opts)
        formatted = tag_holder.restore(formatted)
        out.append(formatted + eol)
    return "".join(out)


def _space_ass(text: str, opts: TypographyOptions) -> str:
    out: list[str] = []
    for line in text.splitlines(keepends=True):
        body, eol = _split_eol(line)
        m = _ASS_EVENT_RE.match(body)
        if not m:
            out.append(line)
            continue
        prefix, payload = m.group(1), m.group(2)
        tag_holder = PlaceholderReplacer("ASS_TAG_", "\ue018", "\ue019")
        segments = _ASS_BREAK_RE.split(payload)
        rebuilt: list[str] = []
        for idx, seg in enumerate(segments):
            if idx % 2 == 1:
                rebuilt.append(seg)
                continue
            protected = _ASS_OVERRIDE_RE.sub(lambda om: tag_holder.store(om.group(0)), seg)
            formatted = apply_typography_rules(protected, opts)
            rebuilt.append(tag_holder.restore(formatted))
        out.append(f"{prefix}{''.join(rebuilt)}{eol}")
    return "".join(out)


def space_subtitle(text: str, *, fmt: str = "auto", options: TypographyOptions | None = None) -> str:
    """Apply CJK spacing to SRT, WebVTT, LRC, or ASS/SSA files without breaking timestamps or tags."""
    if not text:
        return text
    opts = options or TypographyOptions()
    resolved = _detect_subtitle_format(text) if fmt == "auto" else fmt.lower().lstrip(".")
    if resolved == "lrc":
        return _space_lrc(text, opts)
    if resolved == "ass" or resolved == "ssa":
        return _space_ass(text, opts)
    if resolved == "vtt":
        return _space_srt_or_vtt(text, opts, is_vtt=True)
    return _space_srt_or_vtt(text, opts, is_vtt=False)


def detect_format_from_path(path: str | Path | None, text: str = "") -> str:
    """Infer formatting mode (``markdown``, ``subtitle``, or ``plain``) from file extension."""
    if path is None:
        return "plain"
    suffix = Path(path).suffix.lower()
    if suffix in _MARKDOWN_EXTS:
        return "markdown"
    if suffix in _SUBTITLE_EXTS:
        return f"subtitle:{_SUBTITLE_EXTS[suffix]}"
    return "plain"


def space_formatted(
    text: str,
    *,
    mode: str = "auto",
    path: str | Path | None = None,
    options: TypographyOptions | None = None,
) -> str:
    """Format ``text`` using ``plain``, ``markdown``, ``subtitle``, or ``auto`` (inferred from ``path``)."""
    opts = options or TypographyOptions()
    resolved = detect_format_from_path(path, text) if mode == "auto" else mode.lower()
    if resolved == "markdown":
        return space_markdown(text, options=opts)
    if resolved.startswith("subtitle"):
        fmt = resolved.split(":", 1)[1] if ":" in resolved else "auto"
        return space_subtitle(text, fmt=fmt, options=opts)
    return apply_typography_rules(text, opts)


def compute_stats(before: str, after: str) -> dict[str, int]:
    """Compute summary counts between ``before`` and ``after`` text."""
    before_lines = before.splitlines()
    after_lines = after.splitlines()
    changed_lines = sum(1 for a, b in zip(before_lines, after_lines) if a != b) + abs(len(before_lines) - len(after_lines))
    added_spaces = max(0, after.count(" ") - before.count(" "))
    cjk_chars = sum(1 for ch in after if "\u2e80" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff")
    return {
        "changed": int(before != after),
        "changed_lines": changed_lines,
        "added_spaces": added_spaces,
        "cjk_chars": cjk_chars,
        "before_chars": len(before),
        "after_chars": len(after),
    }
