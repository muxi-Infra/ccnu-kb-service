from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_request_id_header_is_returned() -> None:
    response = client.get("/v1/healthz")
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")


def test_request_id_is_propagated() -> None:
    response = client.get("/v1/healthz", headers={"X-Request-ID": "trace-123"})
    assert response.headers["X-Request-ID"] == "trace-123"


def test_validation_error_shape() -> None:
    response = client.post("/v1/search", json={"page_size": 5})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "validation_error"
    assert body["message"]
    assert body["request_id"] != "-"


def test_root_reports_version() -> None:
    response = client.get("/")
    body = response.json()
    assert body["service"] == "ccnu-kb-service"
    assert body["version"] == "0.2.0"
