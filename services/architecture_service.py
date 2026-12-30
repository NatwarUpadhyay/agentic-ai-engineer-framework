"""Deterministic Mermaid architecture diagram from a parsed ZIP.

No LLM and no network call. The diagram is a starting point for a reader: the
repo root, its top folders, its main languages, and detected entry files.
"""

from __future__ import annotations

import re
from typing import Any

from services.repo_analyzer_service import summarize_zip


def _safe_label(value: str) -> str:
    """Keep Mermaid labels simple: letters, digits, a few safe symbols."""
    cleaned = re.sub(r"[^A-Za-z0-9 _./()+-]", "_", str(value)).strip()
    return cleaned[:48] or "item"


def build_architecture_mermaid(parsed: dict[str, Any]) -> str:
    """Return a deterministic Mermaid flowchart for a parsed ZIP result."""
    tree = parsed.get("file_tree") or []
    total = parsed.get("total_files") or len(tree)
    folders: dict[str, int] = {}
    for name in tree:
        parts = str(name).split("/")
        key = parts[0] if len(parts) > 1 else "(root)"
        folders[key] = folders.get(key, 0) + 1

    lines = ["flowchart TB", f'  Root["repo: {total} files"]']
    languages = parsed.get("language_stats") or {}
    if languages:
        lang_text = ", ".join(
            f"{_safe_label(lang)}:{count}"
            for lang, count in sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        )
        lines += [f'  Lang["Languages: {lang_text}"]', "  Root --> Lang"]
    for index, (folder, count) in enumerate(
        sorted(folders.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
    ):
        lines.append(f'  D{index}["{_safe_label(folder)} ({count} files)"]')
        lines.append(f"  Root --> D{index}")
    summary = summarize_zip(parsed)
    for index, name in enumerate(summary["entry_points"][:6]):
        lines.append(f'  E{index}["{_safe_label(name)}"]')
        lines.append(f"  Root --> E{index}")
    return "\n".join(lines) + "\n"
