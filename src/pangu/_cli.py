"""Command-line interface for pangu.py: 100% compatible with pangu.js flags plus batch, formats, clipboard, presets, and local Web workbench."""

from __future__ import annotations

import argparse
import io
import os
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from pangu._core import space_file, space_text
from pangu._encoding import detect_and_decode
from pangu._formats import TypographyOptions, compute_stats, space_formatted

if TYPE_CHECKING:
    from collections.abc import Sequence

_DESCRIPTION = """
pangu.py v{version} -- Paranoid text spacing for good readability, to automatically insert whitespace between CJK and half-width characters (alphabetical letters, numerical digits and symbols).
"""

_EPILOG = """
notes:
  - an explicit argument wins over piped stdin; stdin is read only when no argument is given
  - an explicit - argument always means stdin
  - pass directories or multiple files with -f/-r/-i/--dry-run/--diff for batch typography
"""


def _configure_windows_console_utf8() -> None:
    """Ensure Windows console streams can print CJK/Unicode without UnicodeEncodeError."""
    if sys.platform != "win32":
        return
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            enc = (stream.encoding or "").lower()
            if enc not in ("utf-8", "utf8"):
                try:
                    stream.reconfigure(encoding="utf-8", errors="replace")
                except (OSError, ValueError):
                    pass


def _build_parser() -> argparse.ArgumentParser:
    from pangu import __version__  # noqa: PLC0415 import-outside-top-level — the package root imports this module, so the top level would be circular

    parser = argparse.ArgumentParser(
        prog="pangu",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=_DESCRIPTION.format(version=__version__),
        epilog=_EPILOG,
    )
    # self-identifying so `pangu -v` disambiguates from pangu.js when both are installed
    parser.add_argument("-v", "--version", action="version", version=f"pangu.py {__version__}")

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("-t", "--text", action="store_true", dest="is_text", help="treat the input as text (default)")
    mode.add_argument("-f", "--file", action="store_true", dest="is_file", help="treat input arguments as file or directory paths (pass - to read from stdin)")
    mode.add_argument("--clipboard", "--clip", action="store_true", dest="is_clipboard", help="format text in the Windows clipboard in place")
    mode.add_argument("--web", action="store_true", help="launch the local zero-dependency Web typography workbench")
    mode.add_argument("--list-presets", action="store_true", help="list built-in and user-saved typography presets")
    mode.add_argument("--undo-manifest", metavar="PATH", help="restore files from a JSON undo manifest created by --save-manifest")

    parser.add_argument("-c", "--check", action="store_true", dest="is_check", help="check whether input already has proper spacing (exit 0 if yes, 1 if no)")

    fmt_group = parser.add_argument_group("formatting & presets")
    fmt_group.add_argument("--mode", choices=["auto", "plain", "markdown", "subtitle"], default=None, help="formatting mode (default: auto by extension for files, plain for text)")
    fmt_group.add_argument("--markdown", "--md", action="store_const", const="markdown", dest="mode", help="Markdown-aware mode (preserves frontmatter, code blocks, math, links)")
    fmt_group.add_argument("--subtitle", "--sub", action="store_const", const="subtitle", dest="mode", help="Subtitle/lyric-aware mode (SRT, VTT, LRC, ASS)")
    fmt_group.add_argument("--plain", action="store_const", const="plain", dest="mode", help="strict plain-text pangu spacing")
    fmt_group.add_argument("--fullwidth-ascii", action="store_true", help="convert fullwidth digits and letters (０-９Ａ-Ｚａ-ｚ) to half-width")
    fmt_group.add_argument("--trim-trailing", action="store_true", help="strip trailing spaces and tabs on each line")
    fmt_group.add_argument("--collapse-spaces", action="store_true", help="collapse repeated inline spaces to a single space")
    fmt_group.add_argument("--cjk-punctuation", action="store_true", help="convert half-width [,;:!?] immediately after CJK to full-width")
    fmt_group.add_argument("--preset", metavar="NAME", help="apply a named typography preset (see --list-presets)")
    fmt_group.add_argument("--save-preset", metavar="NAME", help="save current formatting options as a reusable preset")
    fmt_group.add_argument("--preset-file", metavar="PATH", help="custom JSON preset store path")

    batch_group = parser.add_argument_group("batch, encoding & safety")
    batch_group.add_argument("-r", "--recursive", action="store_true", help="recursively scan directories")
    batch_group.add_argument("--ext", action="append", metavar="EXTS", help="comma-separated file extensions to include (e.g. md,txt,srt)")
    batch_group.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="glob pattern of files/dirs to exclude")
    batch_group.add_argument("-i", "--in-place", action="store_true", help="atomically update modified files in place")
    batch_group.add_argument("--dry-run", action="store_true", help="preview changes without writing files or modifying clipboard")
    batch_group.add_argument("--diff", action="store_true", help="show unified diff for changed files or clipboard")
    batch_group.add_argument("--backup", action="store_true", help="write .bak backups before modifying files with -i")
    batch_group.add_argument("--save-manifest", metavar="PATH", help="save a reversible JSON undo manifest for -i updates")
    batch_group.add_argument("--encoding", default=None, help="input encoding (default: utf-8 for -f read, auto for batch/-i; supports auto, utf-8, gb18030, shift_jis, big5, euc_kr, utf-16)")
    batch_group.add_argument("--output-encoding", default=None, help="output encoding when writing files with -i")
    bom_group = batch_group.add_mutually_exclusive_group()
    bom_group.add_argument("--bom", action="store_true", default=None, help="write UTF-8 BOM when saving UTF-8 files")
    bom_group.add_argument("--no-bom", action="store_false", dest="bom", help="strip UTF-8 BOM when saving UTF-8 files")
    batch_group.add_argument("-q", "--quiet", action="store_true", help="suppress per-file status output")

    extra_group = parser.add_argument_group("clipboard & web options")
    extra_group.add_argument("--watch", action="store_true", help="with --clipboard, continuously watch and format copied text")
    extra_group.add_argument("--port", type=int, default=8765, help="port for --web server (default: 8765)")
    extra_group.add_argument("--host", default="127.0.0.1", help="bind host for --web server (default: 127.0.0.1)")
    extra_group.add_argument("--open", action="store_true", help="open default browser automatically with --web")

    parser.add_argument("text_or_path", nargs="*", help="text, file(s), or directory paths; omit to read stdin when piped")
    return parser


def _print_spacing(text: str, *, end: str = "\n") -> int:
    try:
        print(text, end=end)
    except (BrokenPipeError, OSError) as exc:
        if not isinstance(exc, BrokenPipeError) and getattr(exc, "errno", None) not in (22, 32):
            raise
        # `pangu -f big.txt | head` — point stdout at devnull so the interpreter's
        # shutdown flush does not raise a second time and stack-trace
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        return 1
    return 0


def _resolve_mode_and_options(args: argparse.Namespace) -> tuple[str, TypographyOptions]:
    from pangu._presets import resolve_preset  # noqa: PLC0415

    preset_file = Path(args.preset_file) if args.preset_file else None
    mode = "auto"
    opts = TypographyOptions()

    if args.preset:
        mode, opts = resolve_preset(args.preset, preset_file=preset_file)

    if args.mode is not None:
        mode = args.mode
    opts = TypographyOptions(
        fullwidth_ascii=opts.fullwidth_ascii or args.fullwidth_ascii,
        trim_trailing=opts.trim_trailing or args.trim_trailing,
        collapse_spaces=opts.collapse_spaces or args.collapse_spaces,
        cjk_punctuation=opts.cjk_punctuation or args.cjk_punctuation,
    )
    return mode, opts


def _run_clipboard(args: argparse.Namespace, mode: str, opts: TypographyOptions) -> int:
    from pangu._clipboard import ClipboardError, get_clipboard_text, set_clipboard_text  # noqa: PLC0415

    fmt_mode = "plain" if mode == "auto" else mode
    try:
        if not args.watch:
            before = get_clipboard_text()
            if not before:
                if not args.quiet:
                    print("Clipboard is empty or contains non-text data.")
                return 0
            after = space_formatted(before, mode=fmt_mode, options=opts)
            stats = compute_stats(before, after)
            if args.is_check:
                if after == before:
                    return 0
                print(f"Clipboard needs spacing (+{stats['added_spaces']} spaces, {stats['changed_lines']} lines)", file=sys.stderr)
                return 1
            if args.diff and after != before:
                import difflib  # noqa: PLC0415

                sys.stdout.writelines(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True), fromfile="clipboard(before)", tofile="clipboard(after)"))
                if not after.endswith("\n"):
                    sys.stdout.write("\n")
            if after != before and not args.dry_run:
                set_clipboard_text(after)
            if not args.quiet:
                label = "DRY-RUN" if args.dry_run else ("UPDATED" if after != before else "UNCHANGED")
                print(f"[CLIPBOARD {label}] +{stats['added_spaces']} spaces, {stats['changed_lines']} changed lines")
            return 0

        print("Watching Windows clipboard for CJK spacing (Ctrl+C to stop)...")
        last_seen = get_clipboard_text()
        while True:
            time.sleep(0.35)
            current = get_clipboard_text()
            if not current or current == last_seen:
                continue
            formatted = space_formatted(current, mode=fmt_mode, options=opts)
            if formatted != current:
                if not args.dry_run:
                    set_clipboard_text(formatted)
                last_seen = formatted
                stats = compute_stats(current, formatted)
                if not args.quiet:
                    print(f"[CLIPBOARD] Formatted (+{stats['added_spaces']} spaces)")
            else:
                last_seen = current
    except KeyboardInterrupt:
        return 0
    except ClipboardError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


def cli(argv: Sequence[str] | None = None) -> int:
    """Run the pangu CLI and return its exit code."""
    _configure_windows_console_utf8()
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.list_presets:
        from pangu._presets import list_all_presets  # noqa: PLC0415

        preset_file = Path(args.preset_file) if args.preset_file else None
        for name, cfg in list_all_presets(preset_file).items():
            print(f"{name:12s} mode={cfg.get('mode', 'auto'):8s} - {cfg.get('description', '')}")
        return 0

    if args.undo_manifest:
        from pangu._batch import undo_manifest  # noqa: PLC0415

        undo_manifest(Path(args.undo_manifest), dry_run=args.dry_run, out=sys.stdout)
        return 0

    try:
        mode, opts = _resolve_mode_and_options(args)
    except KeyError as exc:
        parser.error(str(exc))

    if args.save_preset:
        from pangu._presets import save_preset  # noqa: PLC0415

        preset_file = Path(args.preset_file) if args.preset_file else None
        saved_path = save_preset(args.save_preset, mode=mode, options=opts, preset_file=preset_file)
        if not args.quiet:
            print(f"Saved preset '{args.save_preset}' to {saved_path}")
        if not args.text_or_path and not args.is_clipboard and not args.web:
            return 0

    if args.web:
        from pangu._web import serve_web  # noqa: PLC0415

        serve_web(host=args.host, port=args.port, open_browser=args.open)
        return 0

    if args.is_clipboard:
        return _run_clipboard(args, mode, opts)

    targets = list(args.text_or_path)
    if args.is_file and (not targets or targets == [""]):
        # An empty string is what -f "$EMPTY_VAR" expands to, so it counts as a missing path rather than a file to open
        parser.error("argument --file: expected a file path")

    has_batch_flags = bool(
        args.in_place
        or args.recursive
        or args.dry_run
        or args.diff
        or args.backup
        or args.save_manifest
        or args.ext
        or args.exclude
        or args.output_encoding
        or args.bom is not None
    )

    is_batch = len(targets) > 1 or (
        len(targets) == 1
        and targets[0] != "-"
        and (has_batch_flags or (args.is_file and Path(targets[0]).is_dir()))
    )

    if is_batch:
        from pangu._batch import BatchConfig, parse_extensions, run_batch  # noqa: PLC0415

        if args.is_text:
            parser.error("batch flags cannot be combined with -t/--text")
        config = BatchConfig(
            mode=mode,
            options=opts,
            encoding=args.encoding or "auto",
            output_encoding=args.output_encoding,
            bom=args.bom,
            recursive=args.recursive,
            extensions=parse_extensions(args.ext),
            exclude_globs=tuple(args.exclude),
            in_place=args.in_place,
            check_only=args.is_check,
            dry_run=args.dry_run,
            show_diff=args.diff,
            backup=args.backup,
            manifest_path=Path(args.save_manifest) if args.save_manifest else None,
            quiet=args.quiet,
        )
        summary = run_batch(targets, config, out=sys.stdout, err=sys.stderr)
        if summary.errors:
            return 1
        if args.is_check and summary.changed > 0:
            return 1
        return 0

    single_arg = targets[0] if targets else None
    if single_arg == "-" or (single_arg is None and not sys.stdin.isatty()):
        # An explicit - always means stdin, under -f too (cf. tar -f -): the text itself arrives on stdin, so there is no file to open
        # print() puts the trailing newline back, so dropping one here passes piped input through unchanged
        source = sys.stdin.read()
        if source.endswith("\n"):
            source = source[:-1]
        is_file = False
    elif single_arg is not None:
        source = single_arg
        is_file = args.is_file
    else:
        parser.error("the following arguments are required: text_or_path (or pipe text via stdin)")

    default_opts = TypographyOptions()
    if is_file:
        enc = args.encoding or "utf-8"
        if mode == "auto" and opts == default_opts and enc.lower() != "auto":
            raw_text = Path(source).read_bytes().decode(enc)
            new_text = space_text(raw_text) if Path(source).suffix.lower() not in (".md", ".markdown", ".mdx", ".srt", ".vtt", ".lrc", ".ass", ".ssa") else space_formatted(raw_text, mode="auto", path=source, options=opts)
            orig_for_check = raw_text
        else:
            raw_bytes = Path(source).read_bytes()
            detected = detect_and_decode(raw_bytes, encoding=enc)
            orig_for_check = detected.text
            new_text = space_formatted(orig_for_check, mode=mode, path=source, options=opts)
    else:
        orig_for_check = source
        eff_mode = "plain" if mode == "auto" else mode
        new_text = space_text(source) if (eff_mode == "plain" and opts == default_opts) else space_formatted(source, mode=eff_mode, options=opts)

    if args.is_check:
        if new_text == orig_for_check:
            return 0
        print(f"Corrected: {new_text}", file=sys.stderr)
        return 1

    # File mode only does spacing: the file's own EOF newlines (or lack of one) pass through untouched, so nothing extra is appended
    return _print_spacing(new_text, end="" if is_file else "\n")
