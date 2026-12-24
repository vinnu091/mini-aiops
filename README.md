# Mini AIOps

A lightweight Mini AIOps platform with system monitoring, anomaly detection,
LLM incident explanations, and Prometheus/Grafana observability. Telegram alerts
remain a future integration.

## 🏗️ Architecture

```mermaid
flowchart TD
    A[Ubuntu EC2 System] --> B[Python Monitoring Agent]
    B --> C[FastAPI]
    C --> D[Prometheus]
    D --> E[Grafana Dashboard]
    C --> F[Anomaly Detection]
    F --> G[Isolation Forest + Thresholds]
    F --> H[Ollama LLM]
    H --> I[Incident Explanation]
    J[GitHub Actions] --> K[Automated Tests]
```
## Project layout

```text
mini-aiops/
├── app/
│   ├── ai/               # LLM incident explanations
│   ├── alerts/           # Future notification integrations
│   ├── api/              # Existing FastAPI routes
│   ├── detection/        # Future anomaly detection
│   ├── explanations/     # Existing placeholder package
│   └── monitoring/       # Existing host metrics collection
├── tests/                # Future automated tests
├── .env.example
├── .gitignore
├── Dockerfile
├── docker-compose.yml
├── grafana/
│   └── provisioning/
│       └── datasources/
│           └── prometheus.yml
├── prometheus.yml
├── requirements.txt
└── README.md
```

## Set up a development environment

Use Python 3.10 or newer. These commands install dependencies into a virtual
environment; they are provided for when you are ready to set it up.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Start the API

Once dependencies are installed, run the development server from the project
root:

```bash
uvicorn app.main:app --reload
```

The API has a health endpoint at `http://127.0.0.1:8000/health`, JSON system
metrics at `http://127.0.0.1:8000/metrics`, and Prometheus metrics at
`http://127.0.0.1:8000/metrics/prometheus`. Interactive API docs are available
at `http://127.0.0.1:8000/docs`.

## Detect anomalies

`POST /detect` compares a current sample against recent CPU, RAM, and disk
usage history. Each value must be a percentage from 0 to 100. Isolation Forest
needs at least 10 historical samples; shorter histories report
`severity: "unknown"` and `insufficient_data: true` unless a utilization rule
fires. History is limited to 500 samples to keep requests and model fitting
small.

Rule thresholds are CPU warning at 85% and critical at 95%, RAM warning at 85%
and critical at 95%, and disk warning at 80% and critical at 90%. Threshold
results are combined with the Isolation Forest result, with the higher severity
winning. A threshold breach always sets `is_anomaly` to `true`, even when
history is insufficient or the model classifies the sample as normal.
Model predictions below an anomaly score of 0.65 do not produce an anomaly
warning. Scores from 0.65 up to (but not including) 0.70 produce a model warning;
scores of 0.70 or higher produce a model critical result. Utilization rules
continue to take precedence when they indicate a higher severity.

Example request:

```bash
curl -X POST http://127.0.0.1:8000/detect \
  -H 'Content-Type: application/json' \
  -d '{
    "history": [
      {"cpu_usage_percent": 30, "ram_usage_percent": 45, "disk_usage_percent": 50},
      {"cpu_usage_percent": 32, "ram_usage_percent": 46, "disk_usage_percent": 51},
      {"cpu_usage_percent": 29, "ram_usage_percent": 44, "disk_usage_percent": 49},
      {"cpu_usage_percent": 31, "ram_usage_percent": 45, "disk_usage_percent": 50},
      {"cpu_usage_percent": 34, "ram_usage_percent": 47, "disk_usage_percent": 52},
      {"cpu_usage_percent": 28, "ram_usage_percent": 43, "disk_usage_percent": 48},
      {"cpu_usage_percent": 33, "ram_usage_percent": 46, "disk_usage_percent": 51},
      {"cpu_usage_percent": 30, "ram_usage_percent": 45, "disk_usage_percent": 50},
      {"cpu_usage_percent": 32, "ram_usage_percent": 46, "disk_usage_percent": 51},
      {"cpu_usage_percent": 29, "ram_usage_percent": 44, "disk_usage_percent": 49}
    ],
    "current": {"cpu_usage_percent": 98, "ram_usage_percent": 94, "disk_usage_percent": 90}
  }'
```

The response includes `is_anomaly`, a 0..1 `anomaly_score` (higher means more
unusual), `severity` (`unknown`, `normal`, `warning`, or `critical`), and
`insufficient_data`. Rule-based warning and critical results set the score to at
least 0.5 and 0.7 respectively, so the score reflects the more severe hybrid
result even when Isolation Forest reports normal or has insufficient history.

## Run the automatic incident pipeline

`POST /incident` accepts the same `history` and `current` fields as `/detect`.
It always returns the detection result. For `warning` or `critical` severity,
it also calls Ollama and returns an explanation. For `normal` or `unknown`, it
skips Ollama. If Ollama is unavailable or not configured, the detection is
still returned with `explanation_status: "unavailable"`.

Example request:

```bash
curl -X POST http://127.0.0.1:8000/incident \
  -H 'Content-Type: application/json' \
  -d '{
    "history": [
      {"cpu_usage_percent": 30, "ram_usage_percent": 45, "disk_usage_percent": 50},
      {"cpu_usage_percent": 31, "ram_usage_percent": 46, "disk_usage_percent": 51},
      {"cpu_usage_percent": 29, "ram_usage_percent": 44, "disk_usage_percent": 49},
      {"cpu_usage_percent": 32, "ram_usage_percent": 45, "disk_usage_percent": 50},
      {"cpu_usage_percent": 30, "ram_usage_percent": 47, "disk_usage_percent": 52},
      {"cpu_usage_percent": 28, "ram_usage_percent": 43, "disk_usage_percent": 48},
      {"cpu_usage_percent": 33, "ram_usage_percent": 46, "disk_usage_percent": 51},
      {"cpu_usage_percent": 30, "ram_usage_percent": 45, "disk_usage_percent": 50},
      {"cpu_usage_percent": 32, "ram_usage_percent": 46, "disk_usage_percent": 51},
      {"cpu_usage_percent": 29, "ram_usage_percent": 44, "disk_usage_percent": 49}
    ],
    "current": {"cpu_usage_percent": 97, "ram_usage_percent": 88, "disk_usage_percent": 72}
  }'
```

A generated explanation response looks like:

```json
{
  "detection": {
    "is_anomaly": true,
    "anomaly_score": 0.81,
    "severity": "critical",
    "insufficient_data": false
  },
  "explanation_status": "generated",
  "explanation": "What happened: ... Possible causes: ... Recommended troubleshooting steps: ..."
}
```

For normal/unknown results, `explanation_status` is `skipped` and `explanation`
is `null`. On an Ollama failure, the status is `unavailable`; detection fields
are still included and the explanation is `null`.

## Explain incidents with an LLM

The `POST /explain` endpoint accepts current CPU, RAM, and disk percentages
along with the output from `POST /detect`. It returns a concise explanation
with what happened, possible causes, and recommended troubleshooting steps.
The integration uses Ollama's OpenAI-compatible chat completions API and reads
its settings from the environment. It makes no request when `LLM_API_KEY` is
missing.

Copy `.env.example` to `.env`. The local Ollama defaults are:

| Variable | Value |
| --- | --- |
| `LLM_API_KEY` | `ollama` (placeholder; Ollama does not validate it) |
| `LLM_API_BASE_URL` | `http://host.docker.internal:11434/v1/chat/completions` |
| `LLM_MODEL` | `llama3.2:1b` |
| `LLM_TIMEOUT_SECONDS` | `10` |

The API container receives a `host.docker.internal` host gateway mapping from
Compose. Ollama must be running on the Docker host with `llama3.2:1b` available
and reachable on port 11434 from the Docker bridge. Do not publish Ollama's
port to the internet; allow only the local Docker network through the host
firewall. Compose binds the API, Prometheus, and Grafana host ports to
`127.0.0.1`, so they are not exposed on public interfaces. Keep `.env` private;
it is excluded by `.gitignore`.

You can change the model, API base URL, or timeout in `.env` if needed. Compose
passes these values to the API container.

Example request:

```bash
curl -X POST http://127.0.0.1:8000/explain \
  -H 'Content-Type: application/json' \
  -d '{
    "metrics": {"cpu_usage_percent": 97, "ram_usage_percent": 88, "disk_usage_percent": 72},
    "anomaly": {"is_anomaly": true, "anomaly_score": 0.81, "severity": "critical", "insufficient_data": false}
  }'
```

The API responds with `{"explanation": "..."}`. Missing configuration returns
HTTP 503, provider timeouts return HTTP 504, and other provider failures return
HTTP 502.

## Run the monitoring stack

With Docker Compose available, build and start the API, Prometheus, and Grafana
services from the project root:

```bash
docker compose up --build -d
```

Open Prometheus at `http://127.0.0.1:9090`. It scrapes the API using the Compose
service name `mini-aiops` on the default project network. Open Grafana at
`http://127.0.0.1:3000`; its Prometheus data source is provisioned automatically
using `http://prometheus:9090` on the same Docker network. The default first
login is username `admin` and password `admin`; Grafana asks you to change the
password after signing in.

Prometheus retains up to three days of data. Prometheus and Grafana data are
stored in named volumes. To stop the services, run `docker compose down` (the
named data volumes are kept).

Telegram notifications are not implemented yet.

## 📊 Grafana Monitoring Dashboard

The dashboard visualizes real-time system metrics collected by the Mini AIOps monitoring agent.

![Grafana Dashboard](grafana-dashboard.png)

Metrics monitored:
- CPU Usage
- RAM Usage
- Disk Usage
