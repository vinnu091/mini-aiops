"""Tests for automatic detection and explanation orchestration."""

import unittest
from unittest.mock import patch

from app.ai.explanations import LLMAPIError, LLMConfigurationError, LLMTimeoutError
from app.api.routes import DetectionRequest, MetricSample, incident_pipeline


def request_with_history() -> DetectionRequest:
    return DetectionRequest(
        history=[
            MetricSample(
                cpu_usage_percent=30 + index % 3,
                ram_usage_percent=40 + index % 3,
                disk_usage_percent=45 + index % 3,
            )
            for index in range(12)
        ],
        current=MetricSample(
            cpu_usage_percent=96,
            ram_usage_percent=70,
            disk_usage_percent=60,
        ),
    )


def detection(severity: str) -> dict[str, object]:
    return {
        "is_anomaly": severity in {"warning", "critical"},
        "anomaly_score": 0.8 if severity == "critical" else 0.66,
        "severity": severity,
        "insufficient_data": severity == "unknown",
    }


class IncidentPipelineTests(unittest.TestCase):
    @patch("app.api.routes.explain_incident")
    @patch("app.api.routes.detect_anomaly")
    def test_normal_skips_explanation(self, detect, explain):
        detect.return_value = detection("normal")

        response = incident_pipeline(request_with_history())

        self.assertEqual(response.detection.severity, "normal")
        self.assertEqual(response.explanation_status, "skipped")
        self.assertIsNone(response.explanation)
        explain.assert_not_called()

    @patch("app.api.routes.explain_incident")
    @patch("app.api.routes.detect_anomaly")
    def test_unknown_skips_explanation(self, detect, explain):
        detect.return_value = detection("unknown")

        response = incident_pipeline(request_with_history())

        self.assertEqual(response.detection.severity, "unknown")
        self.assertEqual(response.explanation_status, "skipped")
        explain.assert_not_called()

    @patch("app.api.routes.explain_incident", return_value="CPU utilization is critical.")
    @patch("app.api.routes.detect_anomaly")
    def test_warning_generates_explanation(self, detect, explain):
        detect.return_value = detection("warning")

        response = incident_pipeline(request_with_history())

        self.assertEqual(response.detection.severity, "warning")
        self.assertEqual(response.explanation_status, "generated")
        self.assertEqual(response.explanation, "CPU utilization is critical.")
        explain.assert_called_once()

    @patch("app.api.routes.explain_incident", return_value="CPU usage is saturated.")
    @patch("app.api.routes.detect_anomaly")
    def test_critical_generates_explanation(self, detect, explain):
        detect.return_value = detection("critical")

        response = incident_pipeline(request_with_history())

        self.assertEqual(response.detection.severity, "critical")
        self.assertEqual(response.explanation_status, "generated")
        self.assertEqual(response.explanation, "CPU usage is saturated.")
        explain.assert_called_once()

    def test_each_llm_failure_preserves_detection(self):
        failures = (LLMConfigurationError, LLMTimeoutError, LLMAPIError)
        expected_detection = detection("critical")

        for failure in failures:
            with self.subTest(failure=failure.__name__), \
                    patch("app.api.routes.detect_anomaly", return_value=expected_detection), \
                    patch("app.api.routes.explain_incident", side_effect=failure("failed")), \
                    self.assertLogs("app.api.routes", level="WARNING"):
                response = incident_pipeline(request_with_history())

                self.assertEqual(response.detection.model_dump(), expected_detection)
                self.assertEqual(response.explanation_status, "unavailable")
                self.assertIsNone(response.explanation)

    def test_llm_failure_is_logged_without_secrets_and_detection_is_preserved(self):
        expected_detection = detection("warning")
        secret_values = ("do-not-log-key", "url-password", "url-token")

        with patch.dict("os.environ", {
                    "LLM_API_KEY": secret_values[0],
                    "LLM_API_BASE_URL": (
                        "http://user:url-password@ollama.local:11434/v1/"
                        "chat/completions?token=url-token"
                    ),
                    "LLM_MODEL": "llama3.2:1b",
                }, clear=True), \
                patch("app.api.routes.detect_anomaly", return_value=expected_detection), \
                patch(
                    "app.api.routes.explain_incident",
                    side_effect=LLMAPIError("LLM provider request failed: Connection refused"),
                ), \
                self.assertLogs("app.api.routes", level="WARNING") as captured:
            response = incident_pipeline(request_with_history())

        log_output = "\n".join(captured.output)
        self.assertIn("Connection refused", log_output)
        self.assertIn("provider_host=ollama.local", log_output)
        self.assertIn("model=llama3.2:1b", log_output)
        for secret in secret_values:
            self.assertNotIn(secret, log_output)
        self.assertEqual(response.explanation_status, "unavailable")
        self.assertEqual(response.detection.model_dump(), expected_detection)

    def test_unexpected_llm_exception_is_logged_and_falls_back(self):
        with patch("app.api.routes.detect_anomaly", return_value=detection("critical")), \
                patch("app.api.routes.explain_incident", side_effect=RuntimeError("sensitive detail")), \
                self.assertLogs("app.api.routes", level="ERROR") as captured:
            response = incident_pipeline(request_with_history())

        log_output = "\n".join(captured.output)
        self.assertIn("RuntimeError", log_output)
        self.assertNotIn("sensitive detail", log_output)
        self.assertEqual(response.explanation_status, "unavailable")
        self.assertEqual(response.detection.severity, "critical")


if __name__ == "__main__":
    unittest.main()
