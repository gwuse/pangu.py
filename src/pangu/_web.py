"""Zero-dependency local Web live typography workbench for pangu.py."""

from __future__ import annotations

import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from pangu._formats import TypographyOptions, compute_stats, space_formatted
from pangu._presets import BUILTIN_PRESETS

_MAX_BODY_BYTES = 5 * 1024 * 1024

_HTML_PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>pangu.py — 盘古之白 CJK 智能排版工作台</title>
<style>
  :root {
    --bg: #0d1117; --surface: #161b22; --surface-2: #1f2630; --border: #30363d;
    --text: #e6edf3; --muted: #8b949e; --accent: #58a6ff; --accent-soft: rgba(88,166,255,.18);
    --green: #3fb950; --green-soft: rgba(63,185,80,.28); --warn: #d29922;
    --mono: ui-monospace, "Cascadia Mono", "Consolas", "Microsoft YaHei Mono", monospace;
    --sans: system-ui, -apple-system, "Segoe UI", "Microsoft YaHei UI", sans-serif;
  }
  [data-theme="light"] {
    --bg: #f6f8fa; --surface: #ffffff; --surface-2: #f0f3f6; --border: #d0d7de;
    --text: #1f2328; --muted: #656d76; --accent: #0969da; --accent-soft: rgba(9,105,218,.12);
    --green: #1a7f37; --green-soft: rgba(26,127,55,.22); --warn: #9a6700;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: var(--sans); background: var(--bg); color: var(--text);
    display: flex; flex-direction: column; min-height: 100vh;
  }
  header {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;
    padding: 12px 20px; border-bottom: 1px solid var(--border); background: var(--surface);
  }
  .brand { display: flex; align-items: center; gap: 10px; }
  .brand h1 { margin: 0; font-size: 16px; font-weight: 700; letter-spacing: .2px; }
  .badge { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: var(--accent-soft); color: var(--accent); font-weight: 600; }
  .toolbar {
    display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
    padding: 10px 20px; border-bottom: 1px solid var(--border); background: var(--surface-2);
  }
  select, button, label.pill {
    font-family: inherit; font-size: 13px; border-radius: 8px; border: 1px solid var(--border);
    background: var(--surface); color: var(--text); padding: 6px 10px; cursor: pointer;
  }
  button.primary { background: var(--accent); color: #fff; border-color: transparent; font-weight: 600; }
  button:hover, select:hover { filter: brightness(1.08); }
  label.pill { display: inline-flex; align-items: center; gap: 6px; user-select: none; }
  .main {
    flex: 1; display: grid; grid-template-columns: 1fr 1fr; gap: 14px; padding: 14px 20px;
  }
  @media (max-width: 900px) { .main { grid-template-columns: 1fr; } }
  .pane {
    display: flex; flex-direction: column; border: 1px solid var(--border); border-radius: 10px;
    background: var(--surface); overflow: hidden; min-height: 440px;
  }
  .pane-head {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 8px 12px; border-bottom: 1px solid var(--border); background: var(--surface-2);
    font-size: 12px; color: var(--muted); font-weight: 600;
  }
  textarea, .preview {
    flex: 1; width: 100%; border: 0; outline: 0; resize: none; padding: 14px;
    background: transparent; color: var(--text); font-family: var(--mono); font-size: 14px; line-height: 1.65;
    white-space: pre-wrap; word-break: break-word; overflow-y: auto;
  }
  .space-pill {
    background: var(--green-soft); border-bottom: 2px solid var(--green);
    border-radius: 3px; padding: 0 1px;
  }
  .drop-active { outline: 2px dashed var(--accent); outline-offset: -4px; }
  footer {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px;
    padding: 8px 20px; border-top: 1px solid var(--border); background: var(--surface);
    font-size: 12px; color: var(--muted);
  }
  .stats { display: flex; flex-wrap: wrap; gap: 14px; }
  .stats strong { color: var(--text); }
</style>
</head>
<body>
<header>
  <div class="brand">
    <h1>pangu.py · 盘古之白 CJK 排版工作台</h1>
    <span class="badge">本地零依赖 · 隐私离线</span>
  </div>
  <div style="display:flex;gap:8px;align-items:center;">
    <input type="file" id="fileInput" accept=".txt,.md,.markdown,.srt,.vtt,.lrc,.ass,.ssa" hidden>
    <button id="openFileBtn" type="button">打开/拖拽文件</button>
    <button id="sampleBtn" type="button">填充示例</button>
    <button id="themeBtn" type="button">切换亮/暗色</button>
  </div>
</header>

<div class="toolbar">
  <label>模式:
    <select id="modeSelect">
      <option value="plain">纯文本 (Plain)</option>
      <option value="markdown" selected>Markdown (保护代码/公式/链接)</option>
      <option value="subtitle">字幕/歌词 (SRT/LRC/ASS/VTT)</option>
    </select>
  </label>
  <label>预设:
    <select id="presetSelect">
      <option value="">自定义</option>
      <option value="obsidian">obsidian (笔记整理)</option>
      <option value="subtitle">subtitle (字幕歌词)</option>
      <option value="cjk-clean">cjk-clean (全角转半角+清理)</option>
      <option value="strict-cn">strict-cn (严格中文标点)</option>
    </select>
  </label>
  <label class="pill"><input type="checkbox" id="optFullwidth"> 全角字母数字→半角</label>
  <label class="pill"><input type="checkbox" id="optCollapse"> 折叠多余空格</label>
  <label class="pill"><input type="checkbox" id="optTrim"> 清理行尾空格</label>
  <label class="pill"><input type="checkbox" id="optPunct"> 中文半角标点→全角</label>
  <label class="pill"><input type="checkbox" id="optHighlight" checked> 高亮新增空格</label>
</div>

<div class="main">
  <section class="pane" id="inputPane">
    <div class="pane-head">
      <span>输入文本 (支持直接拖入 .md / .srt / .lrc / .txt)</span>
      <span id="filenameLabel">未选择文件</span>
    </div>
    <textarea id="inputText" spellcheck="false" placeholder="粘贴中英日韩混排文本、Markdown 笔记或 SRT/LRC/ASS 字幕..."></textarea>
  </section>

  <section class="pane">
    <div class="pane-head">
      <span>排版结果预览</span>
      <div style="display:flex;gap:6px;">
        <button id="copyBtn" class="primary" type="button">复制结果</button>
        <button id="downloadBtn" type="button">下载文件</button>
      </div>
    </div>
    <div id="previewBox" class="preview" aria-live="polite"></div>
  </section>
</div>

<footer>
  <div class="stats" id="statsBar">
    <span>新增空格: <strong id="statSpaces">0</strong></span>
    <span>修改行数: <strong id="statLines">0</strong></span>
    <span>CJK 字符: <strong id="statCjk">0</strong></span>
    <span>总字符: <strong id="statChars">0</strong></span>
  </div>
  <span id="statusMsg">就绪</span>
</footer>

<script>
const PRESETS = __PRESETS_JSON__;
const el = (id) => document.getElementById(id);
const inputText = el("inputText");
const previewBox = el("previewBox");
const modeSelect = el("modeSelect");
const presetSelect = el("presetSelect");
const optFullwidth = el("optFullwidth");
const optCollapse = el("optCollapse");
const optTrim = el("optTrim");
const optPunct = el("optPunct");
const optHighlight = el("optHighlight");
const statusMsg = el("statusMsg");
const filenameLabel = el("filenameLabel");

let currentFilename = "formatted.txt";
let lastResult = "";
let timer = null;

function renderPreview(before, after, highlight) {
  previewBox.textContent = "";
  if (!highlight || before === after) {
    previewBox.textContent = after;
    return;
  }
  const frag = document.createDocumentFragment();
  let i = 0, j = 0;
  let buf = "";
  const flush = () => {
    if (buf) {
      frag.appendChild(document.createTextNode(buf));
      buf = "";
    }
  };
  while (j < after.length) {
    if (i < before.length && before[i] === after[j]) {
      buf += after[j];
      i++;
      j++;
    } else if (after[j] === " " && (i >= before.length || before[i] !== " ")) {
      flush();
      const span = document.createElement("span");
      span.className = "space-pill";
      span.textContent = " ";
      span.title = "新增空格";
      frag.appendChild(span);
      j++;
    } else {
      buf += after[j];
      j++;
      if (i < before.length && after.indexOf(before[i], j) === -1) {
        i++;
      }
    }
  }
  flush();
  previewBox.appendChild(frag);
}

async function formatNow() {
  const payload = {
    text: inputText.value,
    mode: modeSelect.value,
    fullwidth_ascii: optFullwidth.checked,
    collapse_spaces: optCollapse.checked,
    trim_trailing: optTrim.checked,
    cjk_punctuation: optPunct.checked,
  };
  try {
    const resp = await fetch("/api/space", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (!resp.ok) {
      statusMsg.textContent = data.error || "处理失败";
      return;
    }
    lastResult = data.result;
    renderPreview(inputText.value, lastResult, optHighlight.checked);
    el("statSpaces").textContent = String(data.stats.added_spaces);
    el("statLines").textContent = String(data.stats.changed_lines);
    el("statCjk").textContent = String(data.stats.cjk_chars);
    el("statChars").textContent = String(data.stats.after_chars);
    statusMsg.textContent = data.stats.changed ? "已自动排版" : "排版已规范";
  } catch (err) {
    statusMsg.textContent = "请求失败: " + err.message;
  }
}

function scheduleFormat() {
  clearTimeout(timer);
  timer = setTimeout(formatNow, 90);
}

presetSelect.addEventListener("change", () => {
  const p = PRESETS[presetSelect.value];
  if (!p) return;
  if (p.mode && p.mode !== "auto") modeSelect.value = p.mode;
  optFullwidth.checked = !!p.fullwidth_ascii;
  optCollapse.checked = !!p.collapse_spaces;
  optTrim.checked = !!p.trim_trailing;
  optPunct.checked = !!p.cjk_punctuation;
  formatNow();
});

for (const ctrl of [inputText, modeSelect, optFullwidth, optCollapse, optTrim, optPunct, optHighlight]) {
  ctrl.addEventListener("input", scheduleFormat);
  ctrl.addEventListener("change", scheduleFormat);
}

el("copyBtn").addEventListener("click", async () => {
  await navigator.clipboard.writeText(lastResult);
  statusMsg.textContent = "已复制到剪贴板";
});

el("downloadBtn").addEventListener("click", () => {
  const blob = new Blob([lastResult], { type: "text/plain;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = currentFilename;
  a.click();
  URL.revokeObjectURL(a.href);
});

el("themeBtn").addEventListener("click", () => {
  const cur = document.documentElement.getAttribute("data-theme");
  document.documentElement.setAttribute("data-theme", cur === "light" ? "dark" : "light");
});

el("sampleBtn").addEventListener("click", () => {
  modeSelect.value = "markdown";
  inputText.value = `---
title: 测试Obsidian笔记v1
---

# 第２０２６期Python与日本語メモ

今天用Python3.13整理了[使用指南v2](docs/guide_v2.md)和\`inline_code中文不改\`。
数学公式 $a+b=c$ 保持原样，外部链接https://github.com/vinta/pangu.py自动加空格!

\`\`\`python
# 代码块里的中文注释abc不被修改
msg = "你好world"
\`\`\`
`;
  formatNow();
});

function loadFile(file) {
  currentFilename = file.name;
  filenameLabel.textContent = file.name;
  const lower = file.name.toLowerCase();
  if (/\\.(md|markdown|mdx)$/.test(lower)) modeSelect.value = "markdown";
  else if (/\\.(srt|vtt|lrc|ass|ssa)$/.test(lower)) modeSelect.value = "subtitle";
  else modeSelect.value = "plain";
  const reader = new FileReader();
  reader.onload = () => {
    inputText.value = String(reader.result || "");
    formatNow();
  };
  reader.readAsText(file, "utf-8");
}

el("openFileBtn").addEventListener("click", () => el("fileInput").click());
el("fileInput").addEventListener("change", (e) => {
  if (e.target.files && e.target.files[0]) loadFile(e.target.files[0]);
});

const inputPane = el("inputPane");
inputPane.addEventListener("dragover", (e) => { e.preventDefault(); inputPane.classList.add("drop-active"); });
inputPane.addEventListener("dragleave", () => inputPane.classList.remove("drop-active"));
inputPane.addEventListener("drop", (e) => {
  e.preventDefault();
  inputPane.classList.remove("drop-active");
  if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) loadFile(e.dataTransfer.files[0]);
});

formatNow();
</script>
</body>
</html>
"""


def build_html_page() -> str:
    """Return the rendered single-page HTML workbench."""
    presets_json = json.dumps(BUILTIN_PRESETS, ensure_ascii=False)
    return _HTML_PAGE.replace("__PRESETS_JSON__", presets_json)


def process_api_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Process a ``/api/space`` JSON request dictionary."""
    text = payload.get("text", "")
    if not isinstance(text, str):
        raise ValueError("'text' must be a string")
    mode = str(payload.get("mode", "plain")).lower()
    if mode not in {"auto", "plain", "markdown", "subtitle"}:
        raise ValueError("'mode' must be plain, markdown, subtitle, or auto")
    opts = TypographyOptions(
        fullwidth_ascii=bool(payload.get("fullwidth_ascii", False)),
        trim_trailing=bool(payload.get("trim_trailing", False)),
        collapse_spaces=bool(payload.get("collapse_spaces", False)),
        cjk_punctuation=bool(payload.get("cjk_punctuation", False)),
    )
    result = space_formatted(text, mode="plain" if mode == "auto" else mode, options=opts)
    return {
        "result": result,
        "stats": compute_stats(text, result),
    }


def create_server(host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    """Create a configured ``ThreadingHTTPServer`` instance (supports ``port=0`` for ephemeral test ports)."""
    html_bytes = build_html_page().encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def _send_bytes(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: HTTPStatus, obj: dict[str, Any]) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, body, "application/json; charset=utf-8")

        def do_GET(self) -> None:  # noqa: N802
            if self.path in ("/", "/index.html"):
                self._send_bytes(HTTPStatus.OK, html_bytes, "text/html; charset=utf-8")
            elif self.path == "/api/health":
                self._send_json(HTTPStatus.OK, {"ok": True})
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/api/space":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid Content-Length"})
                return
            if length < 0 or length > _MAX_BODY_BYTES:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "Payload too large"})
                return
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("JSON body must be an object")
                response = process_api_payload(payload)
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            self._send_json(HTTPStatus.OK, response)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return ThreadingHTTPServer((host, port), Handler)


def serve_web(*, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    """Run the local typography workbench server until interrupted."""
    server = create_server(host=host, port=port)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    print(f"pangu.py Web Workbench listening at {url} (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.25, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
