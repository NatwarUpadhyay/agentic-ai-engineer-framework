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


def test_content_safety_with_mocked_credentials(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "categoriesAnalysis": [
                    {"category": "Hate", "severity": 0},
                    {"category": "Violence", "severity": 4},
                ]
            }

    monkeypatch.setenv("AZURE_CONTENT_SAFETY_ENDPOINT", "https://example.test")
    monkeypatch.setenv("AZURE_CONTENT_SAFETY_KEY", "test-key")
    monkeypatch.setattr(
        "services.content_safety_service.requests.post",
        lambda *args, **kwargs: FakeResponse(),
    )
    result = analyze_content_safety("hello")
    assert result["overall_assessment"] == "⚠️ Potentially Harmful"
    assert result["categories"]["Hate"]["severity_label"] == "Safe"
    assert result["categories"]["Violence"]["severity_label"] == "Medium"


def test_openrouter_without_key_returns_error(monkeypatch):
    from services import openrouter_service

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(openrouter_service, "OPENROUTER_API_KEY", "")
    result = openrouter_service.chat([{"role": "user", "content": "hi"}])
    assert "OPENROUTER_API_KEY" in result["error"]


def test_env_example_has_no_real_api_key():
    import re
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / ".env.example").read_text(encoding="utf-8")
    assert "sk-or-v1-your_openrouter_key_here" in text
    assert not re.search(r"sk-or-v1-[A-Za-z0-9]{20,}", text)
