import os  # Requires STRATA_API_KEY env var (run `strata connect codex --show-key` to get it)
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

DEFAULT_STRATA_URL = "http://127.0.0.1:8080/v1"
LOW_EFFORT_BUDGET_TOKENS = 1536


def _resolve_config() -> tuple[str, str, str]:
    """Return (base_url_v1, api_key, model) from environment variables."""
    api_key = os.environ.get("STRATA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "STRATA_API_KEY is not set. Run `strata connect codex --show-key` to copy your local Strata key."
        )

    base_url = (os.environ.get("STRATA_BASE_URL") or DEFAULT_STRATA_URL).strip().rstrip("/")
    if not base_url.endswith("/v1"):
        base_url = f"{base_url}/v1"

    model = os.environ.get("STRATA_MODEL", "").strip()
    return base_url, api_key, model


def chat_structured(
    messages: list[dict[str, str]],
    schema_model: type[T],
    *,
    reasoning_effort: str = "none",
    max_tokens: int = 4096,
    timeout: float = 180.0,
    max_attempts: int = 2,
) -> T:
    """Request a JSON-Schema-validated Pydantic model from the local Strata server."""
    base_url, api_key, model = _resolve_config()
    headers = {"Authorization": f"Bearer {api_key}"}

    if not model:
        try:
            models_resp = httpx.get(f"{base_url}/models", headers=headers, timeout=10.0)
            models_resp.raise_for_status()
            model = models_resp.json()["data"][0]["id"]
        except httpx.ConnectError as exc:
            raise RuntimeError(f"Cannot reach Strata server at {base_url}. Start it with `strata launch`.") from exc

    attempt_messages = list(messages)
    last_error: Exception | None = None

    for _ in range(max_attempts):
        payload: dict = {
            "model": model,
            "messages": attempt_messages,
            "temperature": 0.0,
            "presence_penalty": 0.0,
            "reasoning_effort": reasoning_effort,
            "max_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_model.__name__,
                    "strict": True,
                    "schema": schema_model.model_json_schema(),
                },
            },
        }
        if reasoning_effort not in ("none", "off"):
            payload["reasoning_budget_tokens"] = LOW_EFFORT_BUDGET_TOKENS

        try:
            resp = httpx.post(f"{base_url}/chat/completions", headers=headers, json=payload, timeout=timeout)
            if resp.status_code == 502 and "structured_output_failed" in resp.text:
                raise ValueError(resp.text[:300])
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            return schema_model.model_validate_json(content)
        except httpx.ConnectError as exc:
            raise RuntimeError(f"Cannot reach Strata server at {base_url}. Start it with `strata launch`.") from exc
        except (ValueError, ValidationError, KeyError) as exc:
            last_error = exc
            attempt_messages = [
                *messages,
                {
                    "role": "user",
                    "content": f"Previous reply failed JSON Schema validation ({exc}). Reply ONLY with one valid JSON object.",
                },
            ]

    raise RuntimeError(f"Strata structured output failed after {max_attempts} attempts: {last_error}") from last_error
