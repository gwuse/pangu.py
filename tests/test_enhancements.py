"""Comprehensive unittest suite for Windows/CJK enhancements in pangu.py."""

from __future__ import annotations

import codecs
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pangu
from pangu import (
    TypographyOptions,
    cli,
    has_proper_spacing,
    space_file,
    space_formatted,
    space_markdown,
    space_subtitle,
    space_text,
)
from pangu._encoding import detect_and_decode, encode_text, is_binary_bytes
from pangu._presets import list_all_presets, resolve_preset, save_preset
from pangu._web import build_html_page, create_server


class TestCoreAndEncoding(unittest.TestCase):
    def test_ascii_fast_path_and_cjk_parity(self) -> None:
        self.assertEqual(space_text("Pure ASCII 12345"), "Pure ASCII 12345")
        self.assertEqual(space_text("當你凝視著bug，bug也凝視著你"), "當你凝視著 bug，bug 也凝視著你")
        self.assertTrue(has_proper_spacing("日本語と English の混在 123"))

    def test_encoding_auto_detection_utf_and_cjk(self) -> None:
        sample_cn = "中文测试ABC与123\r\n"
        for enc, raw in [
            ("utf-8", sample_cn.encode("utf-8")),
            ("utf-8-sig", codecs.BOM_UTF8 + sample_cn.encode("utf-8")),
            ("utf-16", sample_cn.encode("utf-16")),
            ("gb18030", sample_cn.encode("gb18030")),
            ("big5", "繁體中文測試ABC\r\n".encode("big5")),
            ("shift_jis", "日本語のテストABC123\r\n".encode("shift_jis")),
            ("euc_kr", "한국어테스트ABC123\r\n".encode("euc_kr")),
        ]:
            detected = detect_and_decode(raw, encoding="auto")
            self.assertIn("ABC", detected.text)
            if enc == "utf-8-sig":
                self.assertTrue(detected.has_bom)
                self.assertEqual(detected.encoding, "utf-8")
            elif enc == "shift_jis":
                self.assertEqual(detected.encoding, "shift_jis")
            elif enc == "euc_kr":
                self.assertEqual(detected.encoding, "euc_kr")
            elif enc == "gb18030":
                self.assertEqual(detected.encoding, "gb18030")

    def test_space_file_auto_encoding_and_bom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "gb_note.txt"
            p.write_bytes("测试GB18030文件abc\r\n".encode("gb18030"))
            self.assertEqual(space_file(p, encoding="auto"), "测试 GB18030 文件 abc\r\n")

            bom_file = Path(tmp) / "bom.txt"
            bom_file.write_bytes(codecs.BOM_UTF8 + "带BOM的文本abc".encode("utf-8"))
            self.assertEqual(space_file(bom_file, encoding="auto"), "带 BOM 的文本 abc")

    def test_is_binary_bytes_handles_utf16_as_text(self) -> None:
        self.assertFalse(is_binary_bytes("中文abc".encode("utf-16")))
        self.assertTrue(is_binary_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"))

    def test_encode_text_bom_control(self) -> None:
        with_bom = encode_text("你好", "utf-8", bom=True)
        self.assertTrue(with_bom.startswith(codecs.BOM_UTF8))
        without_bom = encode_text("\ufeff你好", "utf-8", bom=False)
        self.assertFalse(without_bom.startswith(codecs.BOM_UTF8))


class TestMarkdownAndSubtitles(unittest.TestCase):
    def test_markdown_preserves_frontmatter_code_math_links(self) -> None:
        src = (
            "---\r\n"
            "title: Obsidian笔记v1\r\n"
            "tags: [python,笔记v2]\r\n"
            "---\r\n\r\n"
            "# 第１章Python基础\r\n\r\n"
            "查看[使用指南v2](docs/使用指南v2.md)和`inline_code中文abc`以及``multi`backtick中文123``。\r\n"
            "公式 $a+b=c$ 和块级公式：\r\n\r\n"
            "$$\r\n"
            "E=mc^2 \\text{中文abc}\r\n"
            "$$\r\n\r\n"
            "<!-- 注释里的中文abc不改 -->\r\n"
            "```python\r\n"
            "# 代码块注释abc\r\n"
            "x = '中文123'\r\n"
            "```\r\n\r\n"
            "[ref]: docs/参考v1.md \"标题abc\"\r\n"
        )
        opts = TypographyOptions(fullwidth_ascii=True)
        out = space_markdown(src, options=opts)
        self.assertIn("title: Obsidian笔记v1\r\n", out)
        self.assertIn("# 第 1 章 Python 基础\r\n", out)
        self.assertIn("[使用指南 v2](docs/使用指南v2.md)", out)
        self.assertIn("`inline_code中文abc`", out)
        self.assertIn("``multi`backtick中文123``", out)
        self.assertIn("$a+b=c$", out)
        self.assertIn("E=mc^2 \\text{中文abc}", out)
        self.assertIn("<!-- 注释里的中文abc不改 -->", out)
        self.assertIn("# 代码块注释abc\r\n", out)
        self.assertIn("[ref]: docs/参考v1.md \"标题abc\"", out)

    def test_subtitle_srt_vtt_lrc_ass_preservation(self) -> None:
        srt_src = "1\r\n00:00:01,000 --> 00:00:03,500\r\n{\\an8}你好world第1集\r\n\r\n"
        srt_out = space_subtitle(srt_src, fmt="srt")
        self.assertEqual(srt_out, "1\r\n00:00:01,000 --> 00:00:03,500\r\n{\\an8}你好 world 第 1 集\r\n\r\n")

        lrc_src = "[ar:歌手名abc]\n[00:12.34][01:02.50]想用Python写LRC歌词<00:13.00>abc\n"
        lrc_out = space_subtitle(lrc_src, fmt="lrc")
        self.assertEqual(lrc_out, "[ar:歌手名abc]\n[00:12.34][01:02.50]想用 Python 写 LRC 歌词<00:13.00>abc\n")

        ass_src = (
            "[Script Info]\nTitle: 测试abc\n\n[Events]\n"
            "Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,{\\fad(100,100)}你好Python\\N第二行abc\n"
        )
        ass_out = space_subtitle(ass_src, fmt="ass")
        self.assertIn("Title: 测试abc\n", ass_out)
        self.assertIn("Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,{\\fad(100,100)}你好 Python\\N第二行 abc\n", ass_out)

        vtt_src = "WEBVTT\n\nNOTE 注释abc不改\n\n00:01.000 --> 00:03.000\n这是VTT字幕\n"
        vtt_out = space_subtitle(vtt_src, fmt="vtt")
        self.assertIn("NOTE 注释abc不改\n", vtt_out)
        self.assertIn("这是 VTT 字幕\n", vtt_out)

    def test_optional_typography_rules(self) -> None:
        opts = TypographyOptions(fullwidth_ascii=True, trim_trailing=True, collapse_spaces=True, cjk_punctuation=True)
        raw = "  第２０２６期Ｐｙｔｈｏｎ教程,   非常棒!   \r\n"
        out = space_formatted(raw, mode="plain", options=opts)
        self.assertEqual(out, "  第 2026 期 Python 教程，非常棒！\r\n")
        self.assertEqual(space_formatted("你好,世界!再见:a", mode="plain", options=opts), "你好，世界！再见：a")


class TestBatchPresetsClipboardWebCli(unittest.TestCase):
    def test_batch_dry_run_in_place_backup_and_manifest_undo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_path = root / "笔记" / "记录.md"
            md_path.parent.mkdir(parents=True)
            orig_md = "# 标题abc\r\n```js\nconst a='中文1';\n```\r\n正文Python3。\r\n"
            md_raw = codecs.BOM_UTF8 + orig_md.encode("utf-8")
            md_path.write_bytes(md_raw)

            gb_path = root / "字幕.srt"
            gb_raw = "1\r\n00:00:01,000 --> 00:00:02,000\r\n中文GB18030字幕\r\n".encode("gb18030")
            gb_path.write_bytes(gb_raw)

            bin_path = root / "ignore.png"
            bin_path.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")

            manifest = root / "undo.json"

            # Dry-run must not modify files on disk
            rc_dry = cli(["-r", "-i", "--dry-run", "--diff", "--save-manifest", str(manifest), str(root)])
            self.assertEqual(rc_dry, 0)
            self.assertEqual(md_path.read_bytes(), md_raw)
            self.assertEqual(gb_path.read_bytes(), gb_raw)
            self.assertFalse(manifest.exists())

            # Check exits 1 before formatting
            self.assertEqual(cli(["-c", "-r", "-q", str(root)]), 1)

            # Real in-place update with backup & manifest
            rc_apply = cli(["-r", "-i", "--backup", "--save-manifest", str(manifest), "-q", str(root)])
            self.assertEqual(rc_apply, 0)
            self.assertTrue(manifest.exists())
            self.assertTrue((md_path.with_name("记录.md.bak")).exists())

            updated_md = md_path.read_bytes()
            self.assertTrue(updated_md.startswith(codecs.BOM_UTF8))
            decoded_md = updated_md.decode("utf-8-sig")
            self.assertIn("# 标题 abc\r\n", decoded_md)
            self.assertIn("const a='中文1';", decoded_md)
            self.assertIn("正文 Python3。\r\n", decoded_md)

            updated_gb = gb_path.read_bytes().decode("gb18030")
            self.assertIn("中文 GB18030 字幕\r\n", updated_gb)

            # Check now exits 0
            self.assertEqual(cli(["-c", "-r", "-q", str(root)]), 0)

            # Undo manifest restores byte-for-byte
            self.assertEqual(cli(["--undo-manifest", str(manifest)]), 0)
            self.assertEqual(md_path.read_bytes(), md_raw)
            self.assertEqual(gb_path.read_bytes(), gb_raw)

    def test_preset_persistence_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pfile = Path(tmp) / "presets.json"
            save_preset(
                "my-md",
                mode="markdown",
                options=TypographyOptions(fullwidth_ascii=True, trim_trailing=True),
                description="My custom preset",
                preset_file=pfile,
            )
            all_p = list_all_presets(pfile)
            self.assertIn("my-md", all_p)
            mode, opts = resolve_preset("my-md", preset_file=pfile)
            self.assertEqual(mode, "markdown")
            self.assertTrue(opts.fullwidth_ascii)
            self.assertTrue(opts.trim_trailing)

            rc = cli(["--preset-file", str(pfile), "--preset", "my-md", "-t", "第２版abc  "])
            self.assertEqual(rc, 0)

    def test_clipboard_cli_mocked(self) -> None:
        buf = {"val": "剪贴板里的Python文本123"}

        def fake_get() -> str:
            return buf["val"]

        def fake_set(val: str) -> None:
            buf["val"] = val

        with mock.patch("pangu._clipboard.get_clipboard_text", side_effect=fake_get), mock.patch(
            "pangu._clipboard.set_clipboard_text", side_effect=fake_set
        ):
            self.assertEqual(cli(["--clipboard", "--dry-run"]), 0)
            self.assertEqual(buf["val"], "剪贴板里的Python文本123")
            self.assertEqual(cli(["--clipboard"]), 0)
            self.assertEqual(buf["val"], "剪贴板里的 Python 文本 123")
            self.assertEqual(cli(["--clipboard", "-c"]), 0)

    def test_web_workbench_http_api_and_html(self) -> None:
        html = build_html_page()
        self.assertIn("pangu.py", html)
        self.assertIn("/api/space", html)

        server = create_server("127.0.0.1", 0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/")
            resp = conn.getresponse()
            body = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("charset=utf-8", resp.getheader("Content-Type", "").lower())
            self.assertIn("盘古之白", body)

            payload = json.dumps(
                {
                    "text": "# 标题abc\n`code中文1`\n正文Python3",
                    "mode": "markdown",
                    "fullwidth_ascii": False,
                }
            ).encode("utf-8")
            conn.request("POST", "/api/space", body=payload, headers={"Content-Type": "application/json"})
            api_resp = conn.getresponse()
            data = json.loads(api_resp.read().decode("utf-8"))
            self.assertEqual(api_resp.status, 200)
            self.assertEqual(data["result"], "# 标题 abc\n`code中文1`\n正文 Python3")
            self.assertEqual(data["stats"]["added_spaces"], 2)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
