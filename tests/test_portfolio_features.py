"""Tests for the architecture, secret-scan, memory, privacy, retry, and parser features."""

import io
import json
import zipfile

import pytest
import requests

from services import agentic_service, openrouter_service
from services.architecture_service import build_architecture_mermaid
from services.privacy_service import detect_pii, luhn_valid, redact_pii
from services.repo_analyzer_service import parse_zip, summarize_zip
from services.security_service import scan_for_secrets


def make_zip(files: dict[str, bytes | str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buffer.getvalue()


def sample_repo() -> dict:
    return parse_zip(
        make_zip(
            {
                "README.md": "# Demo",
                "app.py": "print('hi')",
                "src/a.py": "x = 1",
                "src/b.py": "y = 2",
                "src/web.ts": "export const z = 3;",
                "docs/guide.md": "# Guide",
            }
        )
    )


# ---- PN01 architecture diagram --------------------------------------------


def test_architecture_mermaid_has_root_folders_and_languages():
    parsed = sample_repo()
    diagram = build_architecture_mermaid(parsed)
    assert diagram.startswith("flowchart TB")
    assert 'Root["repo: 6 files"]' in diagram
    assert "src (3 files)" in diagram
    assert "Languages:" in diagram
    assert 'E0["README.md"]' in diagram
    assert diagram.endswith("\n")


def test_architecture_mermaid_sanitizes_labels():
    parsed = parse_zip(make_zip({'bad"folder/<x>/a.py': "x = 1"}))
    diagram = build_architecture_mermaid(parsed)
    assert 'bad"folder' not in diagram
    assert "bad_folder (1 files)" in diagram


# ---- PN02 secret scan ------------------------------------------------------


def test_secret_scan_masks_and_never_echoes_full_key():
    key = "sk-or-v1-" + "a1b2c3d4" * 4
    findings = scan_for_secrets({"config.py": f'KEY = "{key}"\nname = "demo"\n'})
    assert len(findings) == 1
    assert findings[0]["kind"] == "openrouter_key"
    assert findings[0]["line"] == 1
    assert "[masked]" in findings[0]["masked"]
    assert key not in json.dumps(findings)


def test_secret_scan_detects_github_aws_and_private_key_files():
    text = "\n".join(
        [
            "GH = 'ghp_" + "Q" * 30 + "'",
            "AWS = 'AKIA" + "B" * 16 + "'",
            "-----BEGIN RSA PRIVATE KEY-----",
        ]
    )
    kinds = {row["kind"] for row in scan_for_secrets({"notes.md": text})}
    assert {"github_token", "aws_access_key", "private_key_block"} <= kinds


def test_parse_zip_reports_secrets_from_previews():
    data = make_zip({"settings.py": 'TOKEN = "' + "sk-" + "z" * 30 + '"'})
    result = parse_zip(data)
    assert result["secrets"][0]["kind"] == "api_key"
    assert result["secrets"][0]["file"] == "settings.py"


# ---- PN03 ZIP hardening ----------------------------------------------------


def test_parse_zip_skips_unsafe_paths_and_binaries():
    data = make_zip(
        {
            "app.py": "print('ok')",
            "../evil.py": "escape",
            "/absolute.py": "escape",
            "C:/win.py": "escape",
            "image.png": b"\x89PNG\r\n\x1a\n" + b"\x00" * 20,
        }
    )
    result = parse_zip(data)
    assert result["total_files"] == 1
    assert result["file_tree"] == ["app.py"]
    assert result["skipped_unsafe"] == 3
    assert result["skipped_binary"] == 1
    assert result["language_stats"] == {"Python": 1}


# ---- PN04 memory -----------------------------------------------------------


def test_memory_dedupe_empty_delete_and_stats(tmp_path):
    path = str(tmp_path / "memory.json")
    first = agentic_service.add_memory_fact("The sky is blue", memory_path=path)
    assert first["duplicate"] is False
    again = agentic_service.add_memory_fact("  the SKY is   blue ", memory_path=path)
    assert again["duplicate"] is True
    assert agentic_service.memory_stats(path)["facts"] == 1

    empty = agentic_service.add_memory_fact("   ", memory_path=path)
    assert empty["entry"] is None
    assert agentic_service.memory_stats(path)["facts"] == 1

    fact_id = first["entry"]["id"]
    assert agentic_service.delete_memory_fact(fact_id, memory_path=path)["deleted"] is True
    assert agentic_service.delete_memory_fact(fact_id, memory_path=path)["deleted"] is False
    assert agentic_service.memory_stats(path)["facts"] == 0


def test_memory_cap_evicts_oldest(tmp_path, monkeypatch):
    path = str(tmp_path / "memory.json")
    monkeypatch.setattr(agentic_service, "MAX_MEMORY_FACTS", 3)
    results = [agentic_service.add_memory_fact(f"fact {i}", memory_path=path) for i in range(4)]
    assert results[-1]["evicted"] == 1
    stats = agentic_service.memory_stats(path)
    assert stats["facts"] == 3
    assert stats["cap_facts"] == 3
    facts = agentic_service.retrieve_memory(memory_path=path)["matching_facts"]
    assert [row["fact"] for row in facts] == ["fact 1", "fact 2", "fact 3"]


# ---- PN05 privacy ----------------------------------------------------------


def test_privacy_detects_and_redacts_email_phone_and_card():
    text = "Mail ana@example.com, call +1 555-123-4567, card 4111 1111 1111 1111."
    result = detect_pii(text)
    assert result["found"] is True
    assert result["counts"] == {"email": 1, "phone": 1, "card": 1}
    assert "ana@example.com" not in json.dumps(result)
    redacted = redact_pii(text)
    assert redacted == "Mail [email], call [phone], card [card]."
    assert redact_pii("order 1234 5678 9012 3456") == "order 1234 5678 9012 3456"


def test_luhn_and_clean_text():
    assert luhn_valid("4111 1111 1111 1111") is True
    assert luhn_valid("4111 1111 1111 1112") is False
    assert luhn_valid("1234") is False
    clean = "No personal data here, version 2.0."
    assert detect_pii(clean)["total"] == 0
    assert redact_pii(clean) == clean
    assert redact_pii("") == ""


# ---- PN06 OpenRouter retry and shape guard ---------------------------------


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error")

    def json(self):
        return self._payload


OK_PAYLOAD = {
    "model": "test/model",
    "choices": [{"message": {"content": "hello"}}],
    "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
}


@pytest.fixture()
def openrouter_env(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_MAX_ATTEMPTS", "3")
    monkeypatch.setenv("OPENROUTER_RETRY_BASE_DELAY", "0")


def test_chat_retries_transient_error_then_succeeds(monkeypatch, openrouter_env):
    calls = []
    responses = [FakeResponse(503, {"error": {"message": "busy"}}), FakeResponse(200, OK_PAYLOAD)]

    def fake_post(*args, **kwargs):
        calls.append(1)
        return responses.pop(0)

    monkeypatch.setattr(openrouter_service.requests, "post", fake_post)
    result = openrouter_service.chat([{"role": "user", "content": "hi"}])
    assert len(calls) == 2
    assert result["content"] == "hello"
    assert result["usage"]["total_tokens"] == 3


def test_chat_does_not_retry_client_error(monkeypatch, openrouter_env):
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(1)
        return FakeResponse(400, {"error": {"message": "bad request"}})

    monkeypatch.setattr(openrouter_service.requests, "post", fake_post)
    result = openrouter_service.chat([{"role": "user", "content": "hi"}])
    assert len(calls) == 1
    assert "HTTP 400" in result["error"]


def test_chat_retries_connection_error(monkeypatch, openrouter_env):
    calls = []

    def fake_post(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise requests.ConnectionError("offline")
        return FakeResponse(200, OK_PAYLOAD)

    monkeypatch.setattr(openrouter_service.requests, "post", fake_post)
    assert openrouter_service.chat([{"role": "user", "content": "hi"}])["content"] == "hello"
    assert len(calls) == 2


def test_chat_guards_malformed_response_shape(monkeypatch, openrouter_env):
    monkeypatch.setattr(
        openrouter_service.requests, "post", lambda *a, **k: FakeResponse(200, {"choices": []})
    )
    result = openrouter_service.chat([{"role": "user", "content": "hi"}])
    assert "no choices" in result["error"]

    monkeypatch.setattr(
        openrouter_service.requests,
        "post",
        lambda *a, **k: FakeResponse(200, {"choices": [{"message": {"content": None}}]}),
    )
    result = openrouter_service.chat([{"role": "user", "content": "hi"}])
    assert "no text content" in result["error"]

    monkeypatch.setattr(
        openrouter_service.requests,
        "post",
        lambda *a, **k: FakeResponse(200, {"choices": [{"message": {"content": "ok"}}]}),
    )
    assert openrouter_service.chat([{"role": "user", "content": "hi"}])["content"] == "ok"


# ---- PN07 planner JSON parser ----------------------------------------------


def test_parse_plan_json_strips_think_blocks_and_fences():
    raw = (
        "<think>first draft</think>\n```json\n"
        '{"goal": "Ship", "phases": [{"phase": 1, "name": "Build"}]}\n```'
    )
    assert agentic_service.parse_plan_json(raw) == {
        "goal": "Ship",
        "phases": [{"phase": 1, "name": "Build"}],
    }


def test_parse_plan_json_finds_embedded_object_and_keeps_raw():
    assert agentic_service.parse_plan_json('Sure: {"goal": "X"} thanks') == {"goal": "X"}
    assert agentic_service.parse_plan_json("no json here") == {"raw": "no json here"}
    assert agentic_service.parse_plan_json('["not", "an", "object"]') == {
        "raw": '["not", "an", "object"]'
    }


def test_run_planner_agent_uses_parser(monkeypatch):
    monkeypatch.setattr(
        agentic_service,
        "or_chat",
        lambda *a, **k: {"content": '<think>hmm</think>{"goal": "G", "phases": []}',
                         "usage": {"total_tokens": 7}},
    )
    result = agentic_service.run_planner_agent("do the thing")
    assert result["plan"] == {"goal": "G", "phases": []}
    assert result["tokens_used"] == 7


# ---- PN08 structure summary ------------------------------------------------


def test_summarize_zip_language_shares_folders_and_entries():
    parsed = sample_repo()
    summary = summarize_zip(parsed)
    assert summary["total_files"] == 6
    assert [row["language"] for row in summary["language_share"]] == ["Python", "Markdown", "TypeScript"]
    assert summary["language_share"][0] == {"language": "Python", "files": 3, "percent": 50.0}
    assert round(sum(row["percent"] for row in summary["language_share"]), 1) == 100.0
    assert summary["top_folders"][0] == {"folder": "src", "files": 3}
    assert summary["entry_points"] == ["README.md", "app.py"]
