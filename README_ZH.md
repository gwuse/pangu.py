# pangu.py（Windows / CJK 全面增强版）

零第三方依赖的「盘古之白」中英日韩（CJK）混排自动加空格工具与本地排版工作台。在 100% 兼容上游 `pangu.py` / `pangu.js` 核心规则的同时，针对 Windows 日常文档、Markdown/Obsidian 笔记、SRT/VTT/LRC/ASS 字幕歌词与剪贴板使用场景做了全面工程升级。

## 主要增强功能

1. **Markdown 结构保护模式（`--markdown` / `--md` / `space_markdown`）**
   - 自动保护 YAML/TOML Frontmatter、围栏代码块（```` ``` ```` / `~~~`）、行内代码（含多反引号）、LaTeX 公式（`$...$` / `$$...$$`）、HTML 注释、`<pre>`/`<code>` 块以及 Markdown 链接/图片 URL 与引用定义，避免破坏相对路径与代码注释。
2. **字幕与歌词保护模式（`--subtitle` / `--sub` / `space_subtitle`）**
   - 原生支持 `.srt`、`.vtt`、`.lrc`、`.ass`/`.ssa`：自动保护时间轴、序号、WebVTT `NOTE`/`STYLE` 块、LRC `[mm:ss.xx]` 与 `<mm:ss.xx>` 逐字标签、ASS `{\...}` 特效标签与 `\N` 换行符。
3. **批量目录处理与安全防误改（`-r` / `-i` / `--dry-run` / `--diff` / `--backup` / `--save-manifest`）**
   - 支持多文件与目录递归扫描，自动跳过 `.git`/`node_modules`/`__pycache__` 及图片音视频等二进制文件。
   - 支持 `--dry-run` 零写入预览、`--diff` 差异对比、`-i` 同目录原子写入、`--backup` 生成 `.bak` 备份，以及 `--save-manifest` + `--undo-manifest` 字节级精确撤销还原。
4. **Windows / CJK 编码与行尾无损兼容**
   - 支持 `--encoding auto` 自动识别 `UTF-8`、`UTF-8 BOM`、`UTF-16 LE/BE`、`GB18030`、`Big5`、`Shift-JIS`、`EUC-KR` 等编码并按原编码/原 BOM/原 CRLF 写回，也可通过 `--output-encoding` / `--bom` / `--no-bom` 显式转换。
5. **Windows 剪贴板一键排版与监听（`--clipboard` / `--watch`）**
   - 基于 Win32 `CF_UNICODETEXT` 原生 API，无需外部进程即可对剪贴板中的中英日韩文本直接排版并写回。
6. **零依赖本地单页 Web 实时排版工作台（`--web`）**
   - 运行 `python -m pangu --web --open` 即可打开浏览器实时分栏对比，支持拖拽本地 `.md`/`.srt`/`.lrc`/`.txt` 文件、高亮显示新增空格、Dark/Light 主题与一键复制/下载。
7. **实用排版选项与预设持久化**
   - 支持 `--fullwidth-ascii`（全角字母数字转半角）、`--collapse-spaces`、`--trim-trailing`、`--cjk-punctuation`，以及 `--list-presets` / `--preset` / `--save-preset`。

## 快速上手（Windows PowerShell）

无需安装任何第三方依赖，进入仓库目录即可直接运行（或 `pip install -e .` 后直接使用 `pangu-py` 命令）：

```powershell
# 1. 启动本地 Web 实时排版工作台并自动打开浏览器
python -m pangu --web --open

# 2. 一键排版 Windows 剪贴板内容（先 --dry-run --diff 预览，或直接写回）
python -m pangu --clipboard --dry-run --diff
python -m pangu --clipboard --markdown --fullwidth-ascii

# 3. 批量检查或原地整理整个 Obsidian / Markdown 笔记目录（可安全预览与回滚）
python -m pangu -r --dry-run --diff .\docs
python -m pangu -r -i --preset obsidian --save-manifest .\pangu_undo.json .\docs
python -m pangu --undo-manifest .\pangu_undo.json

# 4. 整理混合编码的字幕 / 歌词目录（保护时间轴与 ASS 特效标签）
python -m pangu -r -i --ext srt,lrc,ass --encoding auto --backup .\subtitles

# 5. 查看全部内置与自定义预设
python -m pangu --list-presets
```
