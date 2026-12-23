"""Prometheus gauges for the current host metrics snapshot."""

from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest

from app.monitoring.metrics import SystemMetrics, collect_system_metrics

CPU_USAGE = Gauge(
    "mini_aiops_cpu_usage_percent", "Current CPU usage percentage"
)
RAM_USAGE = Gauge(
    "mini_aiops_ram_usage_percent", "Current RAM usage percentage"
)
DISK_USAGE = Gauge(
    "mini_aiops_disk_usage_percent", "Current root disk usage percentage"
)


def render_prometheus_metrics() -> tuple[bytes, str]:
    """Refresh gauges and return the Prometheus text exposition payload."""
    metrics: SystemMetrics = collect_system_metrics()
    CPU_USAGE.set(metrics["cpu_usage_percent"])
    RAM_USAGE.set(metrics["ram_usage_percent"])
    DISK_USAGE.set(metrics["disk_usage_percent"])
    return generate_latest(), CONTENT_TYPE_LATEST
