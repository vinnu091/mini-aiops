"""Small starter set of API routes."""

import logging
import os
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Response, status
from typing import Literal

from pydantic import BaseModel, Field

from app.detection.anomaly import DetectionResult, MetricValues, detect_anomaly
from app.ai.explanations import (
    AnomalyResult,
    IncidentMetrics,
    LLMAPIError,
    LLMConfigurationError,
    LLMTimeoutError,
    explain_incident,
)

from app.monitoring.metrics import (
    MetricsCollectionError,
    SystemMetrics,
    collect_system_metrics,
)
from app.monitoring.prometheus_metrics import render_prometheus_metrics

router = APIRouter()
logger = logging.getLogger(__name__)


def _safe_llm_target() -> tuple[str, str]:
    """Return provider host/model for logs without URL credentials or secrets."""
    base_url = os.getenv(
        "LLM_API_BASE_URL",
        "http://host.docker.internal:11434/v1/chat/completions",
    )
    try:
        provider_host = urlsplit(base_url).hostname or "unconfigured"
    except ValueError:
        provider_host = "invalid-url"
    model = os.getenv("LLM_MODEL", "llama3.2:1b").strip() or "unconfigured"
    return provider_host, model


class MetricSample(BaseModel):
    """Validated CPU, RAM, and disk usage percentages."""

    cpu_usage_percent: float = Field(ge=0, le=100)
    ram_usage_percent: float = Field(ge=0, le=100)
    disk_usage_percent: float = Field(ge=0, le=100)


class DetectionRequest(BaseModel):
    """Recent metric history and the sample to classify."""

    history: list[MetricSample] = Field(max_length=500)
    current: MetricSample


class AnomalySummary(BaseModel):
    """Validated fields returned by the anomaly detector."""

    is_anomaly: bool
    anomaly_score: float = Field(ge=0, le=1)
    severity: str = Field(pattern="^(unknown|normal|warning|critical)$")
    insufficient_data: bool


class ExplanationRequest(BaseModel):
    metrics: MetricSample
    anomaly: AnomalySummary


class ExplanationResponse(BaseModel):
    explanation: str


class IncidentDetection(BaseModel):
    """Detection fields returned as part of an incident pipeline response."""

    is_anomaly: bool
    anomaly_score: float = Field(ge=0, le=1)
    severity: str = Field(pattern="^(unknown|normal|warning|critical)$")
    insufficient_data: bool


class IncidentResponse(BaseModel):
    detection: IncidentDetection
    explanation_status: Literal["generated", "skipped", "unavailable"]
    explanation: str | None = None


@router.get("/health")
def health_check() -> dict[str, str]:
    """Report that the API process is responding."""
    return {"status": "ok"}


@router.get("/metrics", response_model=SystemMetrics)
def system_metrics() -> SystemMetrics:
    """Return a snapshot of basic host metrics."""
    try:
        return collect_system_metrics()
    except MetricsCollectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="System metrics are temporarily unavailable",
        ) from exc


@router.get("/metrics/prometheus", include_in_schema=False)
def prometheus_metrics() -> Response:
    """Expose host gauges in Prometheus text format."""
    try:
        payload, media_type = render_prometheus_metrics()
    except MetricsCollectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="System metrics are temporarily unavailable",
        ) from exc
    return Response(content=payload, media_type=media_type)


@router.post("/detect", response_model=DetectionResult)
def detect_metrics(request: DetectionRequest) -> DetectionResult:
    """Classify the current metric sample against its recent history."""
    history: list[MetricValues] = [sample.model_dump() for sample in request.history]
    current: MetricValues = request.current.model_dump()
    return detect_anomaly(history, current)


@router.post("/incident", response_model=IncidentResponse)
def incident_pipeline(request: DetectionRequest) -> IncidentResponse:
    """Detect an incident and explain warning/critical results with Ollama."""
    history: list[MetricValues] = [sample.model_dump() for sample in request.history]
    current: MetricValues = request.current.model_dump()
    detection: DetectionResult = detect_anomaly(history, current)

    if detection["severity"] not in {"warning", "critical"}:
        return IncidentResponse(detection=detection, explanation_status="skipped")

    try:
        explanation = explain_incident(current, detection)
    except (LLMConfigurationError, LLMTimeoutError, LLMAPIError) as exc:
        provider_host, model = _safe_llm_target()
        # Log only the host and model, never the full URL, headers, or key.
        logger.warning(
            "Incident explanation unavailable (error_type=%s provider_host=%s "
            "model=%s): %s",
            type(exc).__name__,
            provider_host,
            model,
            str(exc),
        )
        return IncidentResponse(detection=detection, explanation_status="unavailable")
    except Exception as exc:
        # Preserve detection if an unexpected client error occurs. Log only its
        # type so arbitrary exception text cannot expose request credentials.
        provider_host, model = _safe_llm_target()
        logger.error(
            "Incident explanation unavailable due to unexpected error "
            "(error_type=%s provider_host=%s model=%s)",
            type(exc).__name__,
            provider_host,
            model,
        )
        return IncidentResponse(detection=detection, explanation_status="unavailable")

    return IncidentResponse(
        detection=detection,
        explanation_status="generated",
        explanation=explanation,
    )


@router.post("/explain", response_model=ExplanationResponse)
def explain_metrics(request: ExplanationRequest) -> ExplanationResponse:
    """Return an LLM generated summary of metrics and anomaly results."""
    metrics: IncidentMetrics = request.metrics.model_dump()
    anomaly: AnomalyResult = request.anomaly.model_dump()
    try:
        explanation = explain_incident(metrics, anomaly)
    except LLMConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Incident explanations are not configured",
        ) from exc
    except LLMTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="The explanation provider timed out",
        ) from exc
    except LLMAPIError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The explanation provider is unavailable",
        ) from exc
    return ExplanationResponse(explanation=explanation)
