"""Lightweight Isolation Forest detection for host utilization metrics."""

from collections.abc import Mapping, Sequence
from typing_extensions import TypedDict

from sklearn.ensemble import IsolationForest

FEATURES = ("cpu_usage_percent", "ram_usage_percent", "disk_usage_percent")
MINIMUM_TRAINING_SAMPLES = 10
MAXIMUM_TRAINING_SAMPLES = 500
MODEL_WARNING_SCORE = 0.65
MODEL_CRITICAL_SCORE = 0.70
THRESHOLDS = {
    "cpu_usage_percent": {"warning": 85.0, "critical": 95.0},
    "ram_usage_percent": {"warning": 85.0, "critical": 95.0},
    "disk_usage_percent": {"warning": 80.0, "critical": 90.0},
}
SEVERITY_RANK = {"unknown": -1, "normal": 0, "warning": 1, "critical": 2}


class MetricValues(TypedDict):
    """One CPU, RAM, and disk utilization sample, each from 0 to 100."""

    cpu_usage_percent: float
    ram_usage_percent: float
    disk_usage_percent: float


class DetectionResult(TypedDict):
    is_anomaly: bool
    anomaly_score: float
    severity: str
    insufficient_data: bool


def detect_anomaly(
    history: Sequence[Mapping[str, float]],
    current: Mapping[str, float],
) -> DetectionResult:
    """Fit a small forest on recent history and classify the current sample.

    The score is scaled and clamped to 0..1, with larger values indicating a
    more unusual sample. At least ten historical samples are required.
    """
    insufficient_data = len(history) < MINIMUM_TRAINING_SAMPLES
    rule_severity = "unknown" if insufficient_data else "normal"
    for metric_name, thresholds in THRESHOLDS.items():
        value = float(current[metric_name])
        if value >= thresholds["critical"]:
            rule_severity = "critical"
            break
        if value >= thresholds["warning"]:
            rule_severity = "warning"

    ml_is_anomaly = False
    score = 0.0
    ml_severity = "unknown" if insufficient_data else "normal"

    if not insufficient_data:
        training_rows = history[-MAXIMUM_TRAINING_SAMPLES:]
        training_data = [[float(row[name]) for name in FEATURES] for row in training_rows]
        current_row = [[float(current[name]) for name in FEATURES]]

        model = IsolationForest(
            n_estimators=100,
            contamination="auto",
            random_state=42,
            n_jobs=1,
        )
        model.fit(training_data)
        model_predicts_anomaly = bool(model.predict(current_row)[0] == -1)
        decision = float(model.decision_function(current_row)[0])
        score = round(max(0.0, min(1.0, 0.5 - decision)), 4)
        if model_predicts_anomaly and score >= MODEL_CRITICAL_SCORE:
            ml_is_anomaly = True
            ml_severity = "critical"
        elif model_predicts_anomaly and score >= MODEL_WARNING_SCORE:
            ml_is_anomaly = True
            ml_severity = "warning"

    severity = max(
        (ml_severity, rule_severity), key=lambda level: SEVERITY_RANK[level]
    )
    rule_score = {"unknown": 0.0, "normal": 0.0, "warning": 0.5, "critical": 0.7}
    score = max(score, rule_score[rule_severity])
    return {
        "is_anomaly": ml_is_anomaly or rule_severity in {"warning", "critical"},
        "anomaly_score": score,
        "severity": severity,
        "insufficient_data": insufficient_data,
    }
