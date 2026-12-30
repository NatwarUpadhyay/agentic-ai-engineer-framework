"""Local secret scan for previewed repository files.

Rules are regular expressions for common key and token shapes. The scan is a
warning aid, not a guarantee: it does not prove a repo is free of secrets.
Findings never include the full secret text.
"""

from __future__ import annotations

import re
from typing import Any

# (kind, pattern, mask prefix length)
_PATTERNS: list[tuple[str, re.Pattern[str], int]] = [
    ("openrouter_key", re.compile(r"sk-or-v1-[A-Za-z0-9_-]{20,}"), 10),
    ("api_key", re.compile(r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}"), 3),
    ("github_token", re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"), 4),
    ("github_pat", re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), 11),
    ("aws_access_key", re.compile(r"AKIA[0-9A-Z]{16}"), 4),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), 0),
]


def _mask(value: str, keep: int) -> str:
    prefix = value[:keep] if keep else ""
    return f"{prefix}[masked]"


def scan_for_secrets(key_files: dict[str, str]) -> list[dict[str, Any]]:
    """Find likely secrets in file previews and return masked findings."""
    findings: list[dict[str, Any]] = []
    for filename, content in key_files.items():
        if not isinstance(content, str):
            continue
        for line_number, line in enumerate(content.splitlines(), start=1):
            for kind, pattern, keep in _PATTERNS:
                match = pattern.search(line)
                if not match:
                    continue
                findings.append(
                    {
                        "file": filename,
                        "line": line_number,
                        "kind": kind,
                        "masked": _mask(match.group(0), keep),
                    }
                )
                break
    return findings
