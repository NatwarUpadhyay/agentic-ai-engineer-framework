"""
services/openrouter_service.py
─────────────────────────────────────────────────────────────────────────────
OpenRouter API — Cloud LLM inference, no Ollama, no GPU required.
Default model: qwen/qwen3-vl-235b-a22b-thinking (235B parameter multimodal model)

This means ANY developer — on any laptop, anywhere — can run this framework.
No NVIDIA GPU, no Ollama install, no heavy local setup needed.
"""

import os
import time
import requests

OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_API_KEY  = os.getenv("OPENROUTER_API_KEY", "")   # Set OPENROUTER_API_KEY in your .env file
DEFAULT_MODEL       = os.getenv("OPENROUTER_MODEL", "qwen/qwen3-vl-235b-a22b-thinking")

APP_HEADERS = {
    "HTTP-Referer": "https://github.com/agentic-ai-engineer-framework",
    "X-Title": "Agentic AI Engineer Framework",
}


def _api_key() -> str:
    """Read the key at call time so .env loaded after import still works."""
    return os.getenv("OPENROUTER_API_KEY", OPENROUTER_API_KEY)


def _headers() -> dict:
    return {
        **APP_HEADERS,
        "Authorization": f"Bearer {_api_key()}",
        "Content-Type": "application/json",
    }


RETRY_STATUS = {429, 500, 502, 503, 504}


def _retry_settings() -> tuple[int, float]:
    """Attempts and base delay for transient OpenRouter errors."""
    try:
        attempts = max(1, int(os.getenv("OPENROUTER_MAX_ATTEMPTS", "3")))
    except ValueError:
        attempts = 3
    try:
        delay = max(0.0, float(os.getenv("OPENROUTER_RETRY_BASE_DELAY", "0.5")))
    except ValueError:
        delay = 0.5
    return attempts, delay


def _error_from_response(resp, fallback: str) -> str:
    try:
        detail = resp.json()
        message = detail.get("error", {}).get("message", fallback)
    except Exception:
        message = fallback
    return f"HTTP {resp.status_code}: {message}"


def chat(
    messages: list[dict],
    model: str = None,
    temperature: float = 0.4,
    max_tokens: int = 4096,
    stream: bool = False,
) -> dict:
    """
    Send a chat completion request to OpenRouter.
    Works with any model on OpenRouter — defaults to Qwen3-VL-235B-Thinking.
    Retries transient HTTP errors (429 and 5xx) and reports a malformed
    response shape as an error instead of raising.
    """
    if not _api_key():
        return {
            "error": "OPENROUTER_API_KEY is not set. Add your own key to .env or the environment."
        }
    base_url = os.getenv("OPENROUTER_BASE_URL", OPENROUTER_BASE_URL)
    payload = {
        "model": model or os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    attempts, base_delay = _retry_settings()
    last_error = "OpenRouter request failed"
    for attempt in range(1, attempts + 1):
        resp = None
        try:
            resp = requests.post(
                f"{base_url}/chat/completions",
                headers=_headers(),
                json=payload,
                timeout=120,
            )
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices")
            if not isinstance(choices, list) or not choices:
                return {"error": "Unexpected OpenRouter response shape: no choices"}
            message = choices[0].get("message") if isinstance(choices[0], dict) else None
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, str):
                return {"error": "Unexpected OpenRouter response shape: no text content"}
            usage = data.get("usage", {})
            return {
                "content": content,
                "model": data.get("model", model or os.getenv("OPENROUTER_MODEL", DEFAULT_MODEL)),
                "usage": {
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0),
                },
            }
        except requests.HTTPError as e:
            last_error = _error_from_response(resp, str(e))
            if resp is not None and resp.status_code in RETRY_STATUS and attempt < attempts:
                time.sleep(base_delay * attempt)
                continue
            return {"error": last_error}
        except requests.RequestException as e:
            last_error = str(e)
            if attempt < attempts:
                time.sleep(base_delay * attempt)
                continue
            return {"error": last_error}
        except Exception as e:
            return {"error": str(e)}
    return {"error": last_error}


def simple_prompt(prompt: str, system: str = "", model: str = None, max_tokens: int = 4096) -> str:
    """Convenience wrapper — returns just the text content or an error string."""
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    result = chat(messages, model=model, max_tokens=max_tokens)
    if "error" in result:
        return f"❌ OpenRouter error: {result['error']}"
    return result["content"]


def list_available_models() -> dict:
    """Fetch the list of available models from OpenRouter."""
    try:
        resp = requests.get(
            f"{OPENROUTER_BASE_URL}/models",
            headers=_headers(),
            timeout=15,
        )
        resp.raise_for_status()
        models = resp.json().get("data", [])
        return {
            "count": len(models),
            "models": [
                {
                    "id": m["id"],
                    "name": m.get("name", m["id"]),
                    "context_length": m.get("context_length", "?"),
                    "pricing": m.get("pricing", {}),
                }
                for m in models[:50]  # top 50
            ],
        }
    except Exception as e:
        return {"error": str(e)}


def get_model_info() -> dict:
    return {
        "model": DEFAULT_MODEL,
        "provider": "OpenRouter",
        "description": "Qwen3-VL 235B Thinking — Alibaba's 235B multimodal model with chain-of-thought reasoning",
        "capabilities": [
            "Text generation & reasoning",
            "Code generation (Python, TypeScript, Bicep, etc.)",
            "Vision / multimodal understanding",
            "Chain-of-thought 'thinking' traces",
            "Long context (128K tokens)",
        ],
        "why_openrouter": [
            "✅ No Ollama required",
            "✅ No GPU required — runs entirely in the cloud",
            "✅ Works on any laptop, any OS",
            "✅ Access 300+ models with one API key",
            "✅ Pay-per-token — no expensive subscriptions needed",
        ],
        "base_url": OPENROUTER_BASE_URL,
    }
