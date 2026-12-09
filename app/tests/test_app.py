import pytest

from app import create_app, validate

GOOD = {"cell_id": "library", "rsrp": -85.5, "rsrq": -11.0, "sinr": 14.2}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("KPI_API_TOKEN", raising=False)
    app = create_app(str(tmp_path / "test.sqlite3"))
    app.config["TESTING"] = True
    return app.test_client()


def test_health_and_ready(client):
    assert client.get("/healthz").json == {"status": "ok"}
    assert client.get("/readyz").json == {"status": "ready"}


def test_store_and_summarise(client):
    assert client.post("/api/v1/measurements", json=GOOD).status_code == 201
    second = dict(GOOD, rsrp=-95.5, sinr=10.2)
    assert client.post("/api/v1/measurements", json=second).status_code == 201
    client.post("/api/v1/measurements", json=dict(GOOD, cell_id="lab"))

    cells = {c["cell_id"]: c for c in client.get("/api/v1/summary").json["cells"]}
    assert cells["library"]["samples"] == 2
    assert cells["library"]["rsrp_avg"] == -90.5
    assert cells["library"]["sinr_avg"] == 12.2
    assert cells["lab"]["samples"] == 1


@pytest.mark.parametrize(
    "payload, field",
    [
        ({**GOOD, "rsrp": -10}, "rsrp"),           # above the reporting range
        ({**GOOD, "sinr": "high"}, "sinr"),         # not a number
        ({**GOOD, "rsrq": True}, "rsrq"),           # booleans are not numbers here
        ({**GOOD, "cell_id": "  "}, "cell_id"),     # blank id
        ([1, 2, 3], "object"),                      # wrong JSON type
    ],
)
def test_validation_rejects_bad_input(client, payload, field):
    response = client.post("/api/v1/measurements", json=payload)
    assert response.status_code == 422
    assert field in response.json["error"]


def test_metrics_exposed(client):
    client.post("/api/v1/measurements", json=GOOD)
    client.post("/api/v1/measurements", json={**GOOD, "rsrp": 0})
    body = client.get("/metrics").get_data(as_text=True)
    assert "kpi_api_measurements_ingested_total 1" in body
    assert "kpi_api_measurements_rejected_total 1" in body
    assert "kpi_api_measurements_stored 1" in body
    assert 'path="/api/v1/measurements",status="201"' in body


def test_token_required_when_configured(tmp_path, monkeypatch):
    monkeypatch.setenv("KPI_API_TOKEN", "s3cret")
    client = create_app(str(tmp_path / "t.sqlite3")).test_client()
    assert client.post("/api/v1/measurements", json=GOOD).status_code == 401
    headers = {"Authorization": "Bearer s3cret"}
    assert client.post("/api/v1/measurements", json=GOOD, headers=headers).status_code == 201


def test_validate_clean_record():
    record, error = validate({**GOOD, "cell_id": " lab "})
    assert error is None
    assert record == {"cell_id": "lab", "rsrp": -85.5, "rsrq": -11.0, "sinr": 14.2}
