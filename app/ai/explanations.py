"""Provider-configurable, OpenAI-compatible incident explanations."""

import json
import os
import socket
from collections.abc import Mapping
from typing_extensions import TypedDict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class IncidentMetrics(TypedDict):
    cpu_usage_percent: float
    ram_usage_percent: float
    disk_usage_percent: float


class AnomalyResult(TypedDict):
    is_anomaly: bool
    anomaly_score: float
    severity: str
    insufficient_data: bool


class LLMConfigurationError(RuntimeError):
    """Raised when required LLM environment configuration is missing/invalid."""


class LLMTimeoutError(RuntimeError):
    """Raised when the LLM provider does not respond before the timeout."""


class LLMAPIError(RuntimeError):
    """Raised when the LLM provider fails or returns an invalid response."""


def explain_incident(
    metrics: Mapping[str, float], anomaly: Mapping[str, object]
) -> str:
    """Ask an OpenAI-compatible chat completions API for a concise explanation.

    Configure ``LLM_API_KEY`` plus optional ``LLM_API_BASE_URL``, ``LLM_MODEL``
    and ``LLM_TIMEOUT_SECONDS`` environment variables. No provider SDK is
    needed, keeping the application dependency footprint small.
    """
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if not api_key:
        raise LLMConfigurationError("LLM_API_KEY is not configured")

    base_url = os.getenv(
        "LLM_API_BASE_URL",
        "http://host.docker.internal:11434/v1/chat/completions",
    ).strip()
    model = os.getenv("LLM_MODEL", "llama3.2:1b").strip()
    try:
        timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "10"))
        if timeout <= 0:
            raise ValueError
    except ValueError as exc:
        raise LLMConfigurationError("LLM_TIMEOUT_SECONDS must be positive") from exc
    if not base_url or not model:
        raise LLMConfigurationError("LLM_API_BASE_URL and LLM_MODEL must be set")

    user_context = {
        "metrics": {key: float(metrics[key]) for key in (
            "cpu_usage_percent", "ram_usage_percent", "disk_usage_percent"
        )},
        "anomaly": dict(anomaly),
    }
    payload = {
        "model": model,
        "temperature": 0.2,
        "max_tokens": 220,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Explain infrastructure incidents concisely. Return three "
                    "labeled sections: What happened, Possible causes, and "
                    "Recommended troubleshooting steps. Treat causes as "
                    "possibilities and do not claim facts absent from the data."
                ),
            },
            {"role": "user", "content": json.dumps(user_context)},
        ],
    }
    request = Request(
        base_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        response = urlopen(request, timeout=timeout)
        try:
            result = json.loads(response.read().decode("utf-8"))
        finally:
            response.close()
    except (TimeoutError, socket.timeout) as exc:
        raise LLMTimeoutError("LLM provider request timed out") from exc
    except HTTPError as exc:
        raise LLMAPIError(f"LLM provider returned HTTP {exc.code}") from exc
    except URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise LLMTimeoutError("LLM provider request timed out") from exc
        if isinstance(exc.reason, OSError):
            reason = exc.reason.strerror or type(exc.reason).__name__
        else:
            reason = type(exc.reason).__name__
        raise LLMAPIError(f"LLM provider request failed: {reason}") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LLMAPIError("LLM provider returned an invalid response") from exc

    try:
        explanation = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMAPIError("LLM provider response did not contain an explanation") from exc
    if not isinstance(explanation, str) or not explanation.strip():
        raise LLMAPIError("LLM provider returned an empty explanation")
    return explanation.strip()
