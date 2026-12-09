"""kpi-api: a small service that stores 5G radio measurements and serves summaries.

It is deliberately small. The point of this repository is the platform around it:
container image, Helm chart, CI/CD, GitOps deployment, monitoring and backups.

Endpoints
---------
GET  /healthz              liveness: the process is up
GET  /readyz               readiness: the database can be reached
POST /api/v1/measurements  store one measurement (JSON)
GET  /api/v1/summary       per-cell averages of RSRP, RSRQ and SINR
GET  /metrics              Prometheus metrics (text exposition format)
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from contextlib import closing

from flask import Flask, Response, g, jsonify, request

# Valid ranges for 5G NR radio KPIs (3GPP TS 38.133 reporting ranges, rounded).
KPI_RANGES = {
    "rsrp": (-156.0, -31.0),  # dBm
    "rsrq": (-43.0, 20.0),    # dB
    "sinr": (-23.0, 40.0),    # dB
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS measurements (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    cell_id   TEXT    NOT NULL,
    rsrp      REAL    NOT NULL,
    rsrq      REAL    NOT NULL,
    sinr      REAL    NOT NULL,
    timestamp REAL    NOT NULL
);
"""


class Metrics:
    """Minimal thread-safe Prometheus counters, so the image needs no extra dependency."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests: dict[tuple[str, str, int], int] = {}
        self.measurements_total = 0
        self.rejected_total = 0
        self.started = time.time()

    def observe_request(self, method: str, path: str, status: int) -> None:
        with self._lock:
            key = (method, path, status)
            self.requests[key] = self.requests.get(key, 0) + 1

    def render(self, stored: int) -> str:
        with self._lock:
            lines = [
                "# HELP kpi_api_http_requests_total HTTP requests by method, path and status.",
                "# TYPE kpi_api_http_requests_total counter",
            ]
            for (method, path, status), count in sorted(self.requests.items()):
                lines.append(
                    f'kpi_api_http_requests_total{{method="{method}",path="{path}",status="{status}"}} {count}'
                )
            lines += [
                "# HELP kpi_api_measurements_ingested_total Measurements accepted since start.",
                "# TYPE kpi_api_measurements_ingested_total counter",
                f"kpi_api_measurements_ingested_total {self.measurements_total}",
                "# HELP kpi_api_measurements_rejected_total Measurements rejected by validation.",
                "# TYPE kpi_api_measurements_rejected_total counter",
                f"kpi_api_measurements_rejected_total {self.rejected_total}",
                "# HELP kpi_api_measurements_stored Measurements currently in the database.",
                "# TYPE kpi_api_measurements_stored gauge",
                f"kpi_api_measurements_stored {stored}",
                "# HELP kpi_api_uptime_seconds Seconds since the process started.",
                "# TYPE kpi_api_uptime_seconds gauge",
                f"kpi_api_uptime_seconds {time.time() - self.started:.0f}",
            ]
        return "\n".join(lines) + "\n"


def validate(payload: object) -> tuple[dict | None, str | None]:
    """Return (clean_record, None) or (None, error_message)."""
    if not isinstance(payload, dict):
        return None, "body must be a JSON object"
    cell_id = payload.get("cell_id")
    if not isinstance(cell_id, str) or not cell_id.strip() or len(cell_id) > 64:
        return None, "cell_id must be a non-empty string of at most 64 characters"
    record: dict = {"cell_id": cell_id.strip()}
    for kpi, (low, high) in KPI_RANGES.items():
        value = payload.get(kpi)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None, f"{kpi} must be a number"
        if not low <= value <= high:
            return None, f"{kpi} must be between {low} and {high}"
        record[kpi] = float(value)
    return record, None


def create_app(db_path: str | None = None) -> Flask:
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or os.environ.get("KPI_DB_PATH", "/data/kpi.sqlite3")
    app.config["API_TOKEN"] = os.environ.get("KPI_API_TOKEN", "")
    metrics = Metrics()

    def get_db() -> sqlite3.Connection:
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DB_PATH"], timeout=5)
            g.db.row_factory = sqlite3.Row
        return g.db

    @app.teardown_appcontext
    def close_db(_exc: BaseException | None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()

    with closing(sqlite3.connect(app.config["DB_PATH"])) as conn:
        conn.executescript(SCHEMA)
        conn.execute("PRAGMA journal_mode=WAL;")

    @app.after_request
    def count_request(response: Response) -> Response:
        rule = request.url_rule.rule if request.url_rule else "unmatched"
        metrics.observe_request(request.method, rule, response.status_code)
        return response

    @app.get("/healthz")
    def healthz():
        return jsonify(status="ok")

    @app.get("/readyz")
    def readyz():
        try:
            get_db().execute("SELECT 1").fetchone()
        except sqlite3.Error as exc:
            return jsonify(status="unavailable", error=str(exc)), 503
        return jsonify(status="ready")

    @app.post("/api/v1/measurements")
    def add_measurement():
        token = app.config["API_TOKEN"]
        if token and request.headers.get("Authorization") != f"Bearer {token}":
            return jsonify(error="unauthorized"), 401
        record, error = validate(request.get_json(silent=True))
        if error:
            metrics.rejected_total += 1
            return jsonify(error=error), 422
        db = get_db()
        cur = db.execute(
            "INSERT INTO measurements (cell_id, rsrp, rsrq, sinr, timestamp) VALUES (?, ?, ?, ?, ?)",
            (record["cell_id"], record["rsrp"], record["rsrq"], record["sinr"], time.time()),
        )
        db.commit()
        metrics.measurements_total += 1
        return jsonify(id=cur.lastrowid, **record), 201

    @app.get("/api/v1/summary")
    def summary():
        rows = get_db().execute(
            """
            SELECT cell_id, COUNT(*) AS samples,
                   ROUND(AVG(rsrp), 1) AS rsrp_avg,
                   ROUND(AVG(rsrq), 1) AS rsrq_avg,
                   ROUND(AVG(sinr), 1) AS sinr_avg
            FROM measurements GROUP BY cell_id ORDER BY cell_id
            """
        ).fetchall()
        return jsonify(cells=[dict(r) for r in rows])

    @app.get("/metrics")
    def prometheus_metrics():
        stored = get_db().execute("SELECT COUNT(*) FROM measurements").fetchone()[0]
        return Response(metrics.render(stored), mimetype="text/plain; version=0.0.4")

    return app


if __name__ == "__main__":  # local development only; the container runs gunicorn
    create_app(os.environ.get("KPI_DB_PATH", "kpi.sqlite3")).run(host="127.0.0.1", port=8080)
