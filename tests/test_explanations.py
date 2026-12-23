"""Mocked tests for LLM incident explanations."""

import io
import json
import unittest
from unittest.mock import patch
from urllib.error import URLError

from app.ai.explanations import (
    LLMAPIError,
    LLMConfigurationError,
    LLMTimeoutError,
    explain_incident,
)


METRICS = {
    "cpu_usage_percent": 97.0,
    "ram_usage_percent": 88.0,
    "disk_usage_percent": 72.0,
}
ANOMALY = {
    "is_anomaly": True,
    "anomaly_score": 0.81,
    "severity": "critical",
    "insufficient_data": False,
}
ENV = {
    "LLM_API_KEY": "test-key",
    "LLM_API_BASE_URL": "https://llm.example.test/v1/chat/completions",
    "LLM_MODEL": "test-model",
    "LLM_TIMEOUT_SECONDS": "3",
}


class ExplainIncidentTests(unittest.TestCase):
    @patch.dict("os.environ", {"LLM_API_KEY": "ollama"}, clear=True)
    @patch("app.ai.explanations.urlopen")
    def test_defaults_to_local_ollama_model(self, urlopen):
        body = json.dumps({
            "choices": [{"message": {"content": "What happened: Test explanation."}}]
        }).encode()
        urlopen.return_value = io.BytesIO(body)

        explain_incident(METRICS, ANOMALY)

        request = urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "http://host.docker.internal:11434/v1/chat/completions",
        )
        payload = json.loads(request.data.decode())
        self.assertEqual(payload["model"], "llama3.2:1b")
        self.assertEqual(request.get_header("Authorization"), "Bearer ollama")

    @patch.dict("os.environ", ENV, clear=True)
    @patch("app.ai.explanations.urlopen")
    def test_returns_mocked_provider_explanation(self, urlopen):
        body = json.dumps({
            "choices": [{"message": {"content": "What happened: CPU is high.\n"
                                        "Possible causes: A busy workload.\n"
                                        "Recommended troubleshooting steps: Check processes."}}]
        }).encode()
        urlopen.return_value = io.BytesIO(body)

        explanation = explain_incident(METRICS, ANOMALY)

        self.assertIn("What happened", explanation)
        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, ENV["LLM_API_BASE_URL"])
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 3.0)

    @patch.dict("os.environ", {}, clear=True)
    def test_missing_key_is_reported(self):
        with self.assertRaises(LLMConfigurationError):
            explain_incident(METRICS, ANOMALY)

    @patch.dict("os.environ", ENV, clear=True)
    @patch("app.ai.explanations.urlopen", side_effect=URLError(TimeoutError()))
    def test_provider_timeout_is_reported(self, _urlopen):
        with self.assertRaises(LLMTimeoutError):
            explain_incident(METRICS, ANOMALY)

    @patch.dict("os.environ", ENV, clear=True)
    @patch("app.ai.explanations.urlopen", side_effect=URLError("connection failed"))
    def test_provider_failure_is_reported(self, _urlopen):
        with self.assertRaises(LLMAPIError):
            explain_incident(METRICS, ANOMALY)

    @patch.dict("os.environ", ENV, clear=True)
    @patch(
        "app.ai.explanations.urlopen",
        side_effect=URLError(ConnectionRefusedError(111, "Connection refused")),
    )
    def test_provider_connection_error_has_safe_diagnostic(self, _urlopen):
        with self.assertRaisesRegex(LLMAPIError, "Connection refused"):
            explain_incident(METRICS, ANOMALY)


if __name__ == "__main__":
    unittest.main()
