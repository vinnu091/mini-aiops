"""Unit tests for the Isolation Forest detector."""

import unittest
from unittest.mock import patch

from app.detection.anomaly import detect_anomaly


def sample(cpu: float, ram: float, disk: float) -> dict[str, float]:
    return {
        "cpu_usage_percent": cpu,
        "ram_usage_percent": ram,
        "disk_usage_percent": disk,
    }


class DetectAnomalyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.history = [
            sample(30 + (index % 5), 45 + (index % 4), 50 + (index % 3))
            for index in range(40)
        ]

    def test_normal_sample_is_not_an_anomaly(self) -> None:
        result = detect_anomaly(self.history, sample(32, 46, 51))

        self.assertFalse(result["is_anomaly"])
        self.assertEqual(result["severity"], "normal")
        self.assertFalse(result["insufficient_data"])

    def test_all_metrics_at_100_percent_with_sufficient_history_is_critical(self) -> None:
        result = detect_anomaly(self.history, sample(100, 100, 100))

        self.assertTrue(result["is_anomaly"])
        self.assertEqual(result["severity"], "critical")
        self.assertFalse(result["insufficient_data"])

    def test_all_metrics_at_100_percent_with_insufficient_history_is_critical(self) -> None:
        result = detect_anomaly(self.history[:3], sample(100, 100, 100))

        self.assertTrue(result["is_anomaly"])
        self.assertEqual(result["severity"], "critical")
        self.assertTrue(result["insufficient_data"])

    def test_high_usage_rule_wins_when_isolation_forest_says_normal(self) -> None:
        with patch("app.detection.anomaly.IsolationForest") as forest:
            forest.return_value.predict.return_value = [1]
            forest.return_value.decision_function.return_value = [0.2]

            result = detect_anomaly(self.history, sample(86, 60, 60))

        self.assertTrue(result["is_anomaly"])
        self.assertEqual(result["severity"], "warning")

    def test_model_outlier_below_warning_score_is_suppressed(self) -> None:
        with patch("app.detection.anomaly.IsolationForest") as forest:
            forest.return_value.predict.return_value = [-1]
            forest.return_value.decision_function.return_value = [-0.1499]

            result = detect_anomaly(self.history, sample(40, 50, 60))

        self.assertLess(result["anomaly_score"], 0.65)
        self.assertFalse(result["is_anomaly"])
        self.assertEqual(result["severity"], "normal")

    def test_model_outlier_at_warning_score_is_warning(self) -> None:
        with patch("app.detection.anomaly.IsolationForest") as forest:
            forest.return_value.predict.return_value = [-1]
            forest.return_value.decision_function.return_value = [-0.15]

            result = detect_anomaly(self.history, sample(40, 50, 60))

        self.assertEqual(result["anomaly_score"], 0.65)
        self.assertTrue(result["is_anomaly"])
        self.assertEqual(result["severity"], "warning")

    def test_model_outlier_at_critical_score_is_critical(self) -> None:
        with patch("app.detection.anomaly.IsolationForest") as forest:
            forest.return_value.predict.return_value = [-1]
            forest.return_value.decision_function.return_value = [-0.2]

            result = detect_anomaly(self.history, sample(40, 50, 60))

        self.assertEqual(result["anomaly_score"], 0.7)
        self.assertTrue(result["is_anomaly"])
        self.assertEqual(result["severity"], "critical")

    def test_insufficient_history_and_normal_usage_is_unknown(self) -> None:
        result = detect_anomaly(self.history[:3], sample(40, 50, 60))

        self.assertFalse(result["is_anomaly"])
        self.assertEqual(result["severity"], "unknown")
        self.assertTrue(result["insufficient_data"])


if __name__ == "__main__":
    unittest.main()
