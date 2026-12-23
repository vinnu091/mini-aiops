"""Collect basic host metrics with psutil."""

from typing_extensions import TypedDict

import psutil


class SystemMetrics(TypedDict):
    """JSON-ready host metrics; memory availability is reported in bytes."""

    cpu_usage_percent: float
    ram_usage_percent: float
    disk_usage_percent: float
    available_memory_bytes: int


class MetricsCollectionError(RuntimeError):
    """Raised when host metrics cannot be collected."""


def collect_system_metrics() -> SystemMetrics:
    """Collect CPU, RAM, root disk usage, and available memory."""
    try:
        memory = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        return {
            "cpu_usage_percent": float(psutil.cpu_percent(interval=0.1)),
            "ram_usage_percent": float(memory.percent),
            "disk_usage_percent": float(disk.percent),
            "available_memory_bytes": int(memory.available),
        }
    except (OSError, psutil.Error) as exc:
        raise MetricsCollectionError("Unable to collect system metrics") from exc
