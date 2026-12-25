"""Tests for the pure service functions (no network or Azure keys needed)."""

import io
import zipfile

from services.content_safety_service import (
    analyze_content_safety,
    get_responsible_ai_checklist,
)
from services.repo_analyzer_service import parse_zip


def make_zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return buffer.getvalue()


def test_parse_zip_counts_files_and_languages():
    data = make_zip(
        {
            "README.md": "# Demo",
            "app.py": "print('hi')",
            "web/index.ts": "export const x = 1;",
            "node_modules/lib/index.js": "ignored",
            ".git/config": "ignored",
        }
    )
    result = parse_zip(data)
    assert result["total_files"] == 3
    assert "README.md" in result["file_tree"]
    assert "node_modules/lib/index.js" not in result["file_tree"]
    assert result["language_stats"]["Python"] == 1
    assert result["language_stats"]["TypeScript"] == 1
    assert result["key_files"]["README.md"] == "# Demo"


def test_parse_zip_previews_are_capped():
    big = "x" * 5000
    result = parse_zip(make_zip({"app.py": big}))
    assert len(result["key_files"]["app.py"]) == 3000


def test_parse_zip_rejects_bad_input():
    assert "Invalid ZIP" in parse_zip(b"not a zip")["error"]


def test_parse_zip_rejects_large_input():
    huge = b"0" * (50 * 1024 * 1024 + 1)
    assert "too large" in parse_zip(huge)["error"]


def test_content_safety_without_credentials_returns_error(monkeypatch):
    monkeypatch.delenv("AZURE_CONTENT_SAFETY_ENDPOINT", raising=False)
    monkeypatch.delenv("AZURE_CONTENT_SAFETY_KEY", raising=False)
    result = analyze_content_safety("hello")
    assert "error" in result
    assert "AZURE_CONTENT_SAFETY_ENDPOINT" in result["error"]


def test_responsible_ai_checklist_has_required_sections():
    checklist = get_responsible_ai_checklist()
    for section in ("Security", "Fairness & Safety", "Transparency"):
        assert checklist[section]
