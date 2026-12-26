"""Batch file/directory typography processing, diff preview, atomic writes, and manifest undo."""

from __future__ import annotations

import base64
import difflib
import fnmatch
import hashlib
import json
import os
import tempfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

from pangu._encoding import detect_and_decode, encode_text, is_binary_bytes
from pangu._formats import TypographyOptions, compute_stats, space_formatted

DEFAULT_SKIP_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".mypy_cache",
        ".ruff_cache",
        ".pytest_cache",
        "dist",
        "build",
    }
)

DEFAULT_TEXT_EXTS: frozenset[str] = frozenset(
    {
        ".txt",
        ".md",
        ".markdown",
        ".mdx",
        ".mkd",
        ".rst",
        ".srt",
        ".vtt",
        ".lrc",
        ".ass",
        ".ssa",
    }
)

_KNOWN_BINARY_EXTS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".bmp",
        ".ico",
        ".svgz",
        ".mp3",
        ".wav",
        ".flac",
        ".aac",
        ".ogg",
        ".m4a",
        ".mp4",
        ".mkv",
        ".avi",
        ".mov",
        ".webm",
        ".zip",
        ".7z",
        ".rar",
        ".gz",
        ".tar",
        ".bz2",
        ".xz",
        ".pdf",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".pyc",
        ".pyd",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".db",
        ".sqlite",
        ".sqlite3",
    }
)


@dataclass(frozen=True)
class BatchConfig:
    """Configuration for batch spacing or checking."""

    mode: str = "auto"
    options: TypographyOptions = field(default_factory=TypographyOptions)
    encoding: str = "auto"
    output_encoding: str | None = None
    bom: bool | None = None
    recursive: bool = False
    extensions: frozenset[str] | None = None
    exclude_globs: tuple[str, ...] = ()
    in_place: bool = False
    check_only: bool = False
    dry_run: bool = False
    show_diff: bool = False
    backup: bool = False
    manifest_path: Path | None = None
    quiet: bool = False


@dataclass
class FileOutcome:
    """Per-file batch outcome."""

    path: Path
    changed: bool
    encoding: str
    added_spaces: int
    changed_lines: int
    wrote: bool = False
    skipped_reason: str | None = None


@dataclass
class BatchSummary:
    """Aggregated batch statistics."""

    scanned: int = 0
    changed: int = 0
    written: int = 0
    skipped: int = 0
    errors: int = 0
    added_spaces: int = 0
    outcomes: list[FileOutcome] = field(default_factory=list)


def parse_extensions(raw_exts: list[str] | None) -> frozenset[str] | None:
    """Parse comma-separated extension filters into normalized ``.ext`` strings."""
    if not raw_exts:
        return None
    exts: set[str] = set()
    for item in raw_exts:
        for part in item.split(","):
            cleaned = part.strip().lower()
            if not cleaned:
                continue
            if not cleaned.startswith("."):
                cleaned = "." + cleaned
            exts.add(cleaned)
    return frozenset(exts) if exts else None


def _matches_exclude(path: Path, exclude_globs: tuple[str, ...]) -> bool:
    if not exclude_globs:
        return False
    posix = path.as_posix()
    name = path.name
    for pat in exclude_globs:
        if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(posix, pat):
            return True
    return False


def discover_files(
    targets: list[str | Path],
    *,
    recursive: bool = False,
    extensions: frozenset[str] | None = None,
    exclude_globs: tuple[str, ...] = (),
) -> list[Path]:
    """Collect unique candidate files from file and directory ``targets``."""
    found: list[Path] = []
    seen: set[str] = set()

    def add_file(fp: Path, *, explicit: bool) -> None:
        if not fp.is_file():
            return
        if _matches_exclude(fp, exclude_globs):
            return
        suffix = fp.suffix.lower()
        if not explicit:
            if suffix in _KNOWN_BINARY_EXTS:
                return
            if extensions is not None:
                if suffix not in extensions:
                    return
            elif suffix not in DEFAULT_TEXT_EXTS:
                return
        elif extensions is not None and suffix not in extensions:
            return
        norm = os.path.normcase(str(fp.resolve()))
        if norm not in seen:
            seen.add(norm)
            found.append(fp)

    def walk_dir(directory: Path) -> None:
        try:
            entries = sorted(os.scandir(directory), key=lambda e: e.name.lower())
        except OSError:
            return
        for entry in entries:
            entry_path = Path(entry.path)
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False):
                if recursive and entry.name not in DEFAULT_SKIP_DIRS and not _matches_exclude(entry_path, exclude_globs):
                    walk_dir(entry_path)
            elif entry.is_file(follow_symlinks=False):
                add_file(entry_path, explicit=False)

    for raw in targets:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(str(p))
        if p.is_dir():
            walk_dir(p)
        else:
            add_file(p, explicit=True)
    return found


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _print_unified_diff(path: Path, before: str, after: str, stream: TextIO, *, color: bool) -> None:
    diff_lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
    )
    for line in diff_lines:
        if color:
            if line.startswith(("---", "+++")):
                stream.write(f"\x1b[1m{line}\x1b[0m")
            elif line.startswith("@@"):
                stream.write(f"\x1b[36m{line}\x1b[0m")
            elif line.startswith("+"):
                stream.write(f"\x1b[32m{line}\x1b[0m")
            elif line.startswith("-"):
                stream.write(f"\x1b[31m{line}\x1b[0m")
            else:
                stream.write(line)
        else:
            stream.write(line)
        if not line.endswith("\n"):
            stream.write("\n")


def run_batch(
    targets: list[str | Path],
    config: BatchConfig,
    *,
    out: TextIO,
    err: TextIO,
) -> BatchSummary:
    """Process ``targets`` according to ``config`` and return a :class:`BatchSummary`."""
    files = discover_files(
        targets,
        recursive=config.recursive,
        extensions=config.extensions,
        exclude_globs=config.exclude_globs,
    )
    summary = BatchSummary()
    manifest_entries: list[dict[str, str]] = []
    use_color = hasattr(out, "isatty") and out.isatty() and os.environ.get("NO_COLOR") is None

    manifest_norm = os.path.normcase(str(config.manifest_path.resolve())) if config.manifest_path is not None else None

    for file_path in files:
        if manifest_norm is not None and os.path.normcase(str(file_path.resolve())) == manifest_norm:
            continue
        raw = file_path.read_bytes()
        if is_binary_bytes(raw):
            summary.skipped += 1
            summary.outcomes.append(FileOutcome(file_path, False, "binary", 0, 0, skipped_reason="binary"))
            continue
        try:
            detected = detect_and_decode(raw, encoding=config.encoding)
        except UnicodeDecodeError as exc:
            summary.errors += 1
            err.write(f"Error decoding {file_path}: {exc}\n")
            continue

        summary.scanned += 1
        before = detected.text
        after = space_formatted(before, mode=config.mode, path=file_path, options=config.options)
        stats = compute_stats(before, after)
        target_enc = config.output_encoding or detected.encoding
        target_bom = detected.has_bom if config.bom is None else config.bom
        encoded_out = encode_text(after, target_enc, bom=target_bom)
        bytes_changed = encoded_out != raw
        changed = bool(stats["changed"]) or (config.in_place and bytes_changed)

        outcome = FileOutcome(
            path=file_path,
            changed=changed,
            encoding=detected.encoding,
            added_spaces=stats["added_spaces"],
            changed_lines=stats["changed_lines"],
        )

        if changed:
            summary.changed += 1
            summary.added_spaces += stats["added_spaces"]

        if config.show_diff and stats["changed"]:
            _print_unified_diff(file_path, before, after, out, color=use_color)

        if config.check_only:
            if changed and not config.quiet:
                out.write(f"[NEEDS SPACING] {file_path} (+{stats['added_spaces']} spaces, {stats['changed_lines']} lines, {detected.encoding})\n")
        elif config.in_place:
            if changed:
                if config.dry_run:
                    if not config.quiet:
                        out.write(f"[DRY-RUN] {file_path} (+{stats['added_spaces']} spaces, {stats['changed_lines']} lines, {detected.encoding} -> {target_enc})\n")
                else:
                    if config.backup:
                        _atomic_write_bytes(file_path.with_name(file_path.name + ".bak"), raw)
                    if config.manifest_path is not None:
                        compressed = base64.b64encode(zlib.compress(raw)).decode("ascii")
                        manifest_entries.append(
                            {
                                "path": str(file_path.resolve()),
                                "encoding": detected.encoding,
                                "before_sha256": hashlib.sha256(raw).hexdigest(),
                                "after_sha256": hashlib.sha256(encoded_out).hexdigest(),
                                "original_zlib_b64": compressed,
                            }
                        )
                    _atomic_write_bytes(file_path, encoded_out)
                    outcome.wrote = True
                    summary.written += 1
                    if not config.quiet:
                        out.write(f"[UPDATED] {file_path} (+{stats['added_spaces']} spaces, {stats['changed_lines']} lines)\n")
        elif not config.show_diff and not config.quiet:
            if len(files) == 1 and not Path(targets[0]).is_dir():
                out.write(after)
            else:
                tag = "CHANGED" if changed else "OK"
                out.write(f"[{tag}] {file_path} (+{stats['added_spaces']} spaces, {detected.encoding})\n")

        summary.outcomes.append(outcome)

    if config.manifest_path is not None and not config.dry_run and not config.check_only and config.in_place:
        payload = {
            "version": 1,
            "count": len(manifest_entries),
            "entries": manifest_entries,
        }
        _atomic_write_bytes(config.manifest_path, (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

    if not config.quiet and (len(files) > 1 or config.in_place or config.check_only or config.dry_run):
        mode_label = "DRY-RUN" if config.dry_run else ("CHECK" if config.check_only else "DONE")
        out.write(
            f"[{mode_label}] scanned={summary.scanned}, changed={summary.changed}, "
            f"written={summary.written}, skipped={summary.skipped}, errors={summary.errors}, added_spaces={summary.added_spaces}\n"
        )
    return summary


def undo_manifest(manifest_path: Path, *, dry_run: bool = False, out: TextIO) -> int:
    """Restore files recorded in ``manifest_path`` back to their exact original bytes."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = data.get("entries", [])
    restored = 0
    for entry in reversed(entries):
        target = Path(entry["path"])
        orig_raw = zlib.decompress(base64.b64decode(entry["original_zlib_b64"]))
        if dry_run:
            out.write(f"[DRY-RUN RESTORE] {target} ({len(orig_raw)} bytes)\n")
        else:
            _atomic_write_bytes(target, orig_raw)
            out.write(f"[RESTORED] {target}\n")
        restored += 1
    out.write(f"[UNDO {'DRY-RUN' if dry_run else 'DONE'}] restored={restored}\n")
    return restored
