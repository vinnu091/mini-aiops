"""Tests for the lightweight system metrics collector."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import psutil

from app.monitoring.metrics import MetricsCollectionError, collect_system_metrics
from app.api.routes import prometheus_metrics


class CollectSystemMetricsTests(unittest.TestCase):
    @patch("app.monitoring.metrics.psutil.disk_usage")
    @patch("app.monitoring.metrics.psutil.virtual_memory")
    @patch("app.monitoring.metrics.psutil.cpu_percent")
    def test_returns_named_metrics(self, cpu_percent, virtual_memory, disk_usage):
        cpu_percent.return_value = 12.5
        virtual_memory.return_value = SimpleNamespace(available=640, percent=36.0)
        disk_usage.return_value = SimpleNamespace(percent=25.0)

        metrics = collect_system_metrics()

        self.assertEqual(metrics, {
            "cpu_usage_percent": 12.5,
            "ram_usage_percent": 36.0,
            "disk_usage_percent": 25.0,
            "available_memory_bytes": 640,
        })
        cpu_percent.assert_called_once_with(interval=0.1)
        disk_usage.assert_called_once_with("/")

    @patch("app.monitoring.metrics.psutil.cpu_percent", side_effect=psutil.Error("unavailable"))
    def test_wraps_collection_errors(self, _cpu_percent):
        with self.assertRaises(MetricsCollectionError):
            collect_system_metrics()

    @patch("app.monitoring.prometheus_metrics.collect_system_metrics")
    def test_prometheus_endpoint_returns_gauges(self, collect_metrics):
        collect_metrics.return_value = {
            "cpu_usage_percent": 12.5,
            "ram_usage_percent": 36.0,
            "disk_usage_percent": 25.0,
            "available_memory_bytes": 640,
        }

        response = prometheus_metrics()

        self.assertEqual(response.status_code, 200)
        self.assertIn("mini_aiops_cpu_usage_percent 12.5", response.body.decode())
        self.assertIn("mini_aiops_ram_usage_percent 36.0", response.body.decode())
        self.assertIn("mini_aiops_disk_usage_percent 25.0", response.body.decode())


if __name__ == "__main__":
    unittest.main()
