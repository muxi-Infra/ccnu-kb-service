from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_openapi_available() -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    spec = response.json()
    assert spec["info"]["title"] == "CCNU KB Service"
    assert "/v1/healthz" in spec["paths"]
    assert "/v1/readyz" in spec["paths"]


def test_readyz_schema_documented() -> None:
    spec = client.get("/openapi.json").json()
    schemas = spec["components"]["schemas"]
    assert "ReadyzResponse" in schemas
    assert "ComponentCheck" in schemas
    assert schemas["ComponentCheck"]["properties"]["ok"]["type"] == "boolean"
    readyz = spec["paths"]["/v1/readyz"]["get"]
    assert "503" in readyz["responses"]


def test_docs_page() -> None:
    response = client.get("/docs")
    assert response.status_code == 200
    assert "swagger" in response.text.lower()
