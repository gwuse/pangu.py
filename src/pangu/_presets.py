"""Built-in and user-persisted typography presets."""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from pathlib import Path
from typing import Any

from pangu._formats import TypographyOptions

BUILTIN_PRESETS: dict[str, dict[str, Any]] = {
    "default": {
        "description": "标准盘古之白（按文件扩展名自动选择纯文本/Markdown/字幕）",
        "mode": "auto",
        "fullwidth_ascii": False,
        "trim_trailing": False,
        "collapse_spaces": False,
        "cjk_punctuation": False,
    },
    "obsidian": {
        "description": "Obsidian / Markdown 笔记整理（保护 Frontmatter/代码/数学/链接 + 清理行尾空格）",
        "mode": "markdown",
        "fullwidth_ascii": False,
        "trim_trailing": True,
        "collapse_spaces": False,
        "cjk_punctuation": False,
    },
    "subtitle": {
        "description": "SRT / VTT / LRC / ASS 字幕与歌词专用（保护时间轴与特效标签 + 清理行尾空格）",
        "mode": "subtitle",
        "fullwidth_ascii": False,
        "trim_trailing": True,
        "collapse_spaces": False,
        "cjk_punctuation": False,
    },
    "cjk-clean": {
        "description": "网页/PDF 粘贴文本深度清洗（全角字母数字转半角 + 折叠多余空格 + 清理行尾空格）",
        "mode": "auto",
        "fullwidth_ascii": True,
        "trim_trailing": True,
        "collapse_spaces": True,
        "cjk_punctuation": False,
    },
    "strict-cn": {
        "description": "中文文案严格排版（含全角字母数字转半角 + 中文句中半角标点转全角）",
        "mode": "auto",
        "fullwidth_ascii": True,
        "trim_trailing": True,
        "collapse_spaces": True,
        "cjk_punctuation": True,
    },
}


def default_preset_file() -> Path:
    """Return the platform-appropriate user preset file path."""
    env_override = os.environ.get("PANGU_PRESET_FILE")
    if env_override:
        return Path(env_override)
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "pangu" / "presets.json"


def load_user_presets(preset_file: Path | None = None) -> dict[str, dict[str, Any]]:
    """Load user-saved presets from JSON file (returns empty dict if missing)."""
    path = preset_file or default_preset_file()
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}
    return {str(k): dict(v) for k, v in data.items() if isinstance(v, dict)}


def list_all_presets(preset_file: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return merged built-in and user presets (user presets override same-named built-ins)."""
    merged = {k: dict(v) for k, v in BUILTIN_PRESETS.items()}
    merged.update(load_user_presets(preset_file))
    return merged


def resolve_preset(name: str, preset_file: Path | None = None) -> tuple[str, TypographyOptions]:
    """Resolve preset ``name`` into ``(mode, TypographyOptions)``."""
    all_presets = list_all_presets(preset_file)
    if name not in all_presets:
        available = ", ".join(sorted(all_presets))
        raise KeyError(f"Unknown preset '{name}'. Available presets: {available}")
    cfg = all_presets[name]
    mode = str(cfg.get("mode", "auto"))
    opts = TypographyOptions(
        fullwidth_ascii=bool(cfg.get("fullwidth_ascii", False)),
        trim_trailing=bool(cfg.get("trim_trailing", False)),
        collapse_spaces=bool(cfg.get("collapse_spaces", False)),
        cjk_punctuation=bool(cfg.get("cjk_punctuation", False)),
    )
    return mode, opts


def save_preset(
    name: str,
    *,
    mode: str,
    options: TypographyOptions,
    description: str = "User custom preset",
    preset_file: Path | None = None,
) -> Path:
    """Persist a custom preset to ``preset_file`` using atomic replacement."""
    path = preset_file or default_preset_file()
    existing = load_user_presets(path)
    payload = {
        "description": description,
        "mode": mode,
        **asdict(options),
    }
    existing[name] = payload
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path
