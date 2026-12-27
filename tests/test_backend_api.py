from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend.app import main as main_module
from backend.app.config import load_settings
from backend.app.main import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    settings = replace(
        load_settings(),
        data_dir=tmp_path,
        db_path=tmp_path / "api.db",
        databank_dir=tmp_path / "lake",
    )
    monkeypatch.setattr(main_module, "SETTINGS", settings)
    main_module.clear_response_cache()
    with TestClient(app) as test_client:
        yield test_client
    main_module.clear_response_cache()


def test_health_and_status_on_empty_book(client):
    assert client.get("/api/health").json()["ok"] is True
    status = client.get("/api/status").json()
    assert status["account"] is None
    assert status["accounts"] == []
    assert status["last_sync"] is None
    assert status["last_successful_sync"] is None


@pytest.mark.parametrize(
    "endpoint",
    [
        "/api/overview",
        "/api/positions",
        "/api/transactions",
        "/api/cashflows",
        "/api/performance",
        "/api/analytics",
        "/api/risk",
        "/api/fundamentals",
        "/api/construction",
        "/api/advanced",
        "/api/journal",
        "/api/meta",
        "/api/databank/status",
    ],
)
def test_every_route_responds_on_an_empty_book(client, endpoint):
    response = client.get(endpoint)
    assert response.status_code == 200, response.text


def test_benchmark_status_route_reports_unavailable_without_sources(client, monkeypatch):
    monkeypatch.setattr(
        main_module,
        "get_benchmark_series",
        lambda *a, **k: {
            "symbol": "SPY",
            "source": "unavailable",
            "series": [],
            "warning": "no local prices",
        },
    )
    response = client.get("/api/benchmarks/status?symbol=SPY&days=30")
    assert response.status_code == 200
    payload = response.json()
    assert payload["source"] == "unavailable"
    assert payload["points"] == 0


def test_construction_endpoint_forwards_allow_price_sync(client, monkeypatch):
    seen = {}

    def fake_build(conn, settings, **kwargs):
        seen.update(kwargs)
        return {"has_data": False}

    monkeypatch.setattr(main_module, "build_construction", fake_build)
    response = client.get(
        "/api/construction?allow_price_sync=true&window_days=120&max_weight=0.5"
    )
    assert response.status_code == 200
    assert seen == {"window_days": 120, "max_weight": 0.5, "allow_price_sync": True}


def test_heavy_endpoint_response_cache_reuses_within_ttl(client, monkeypatch):
    calls = {"n": 0}

    def fake_build(conn, settings, **kwargs):
        calls["n"] += 1
        return {"has_data": False, "n": calls["n"]}

    monkeypatch.setattr(main_module, "build_frontier", fake_build)
    first = client.get("/api/quant/frontier?benchmark=SPY").json()
    second = client.get("/api/quant/frontier?benchmark=SPY").json()
    assert first == second == {"has_data": False, "n": 1}
    third = client.get("/api/quant/frontier?benchmark=SPY&samples=3000").json()
    assert third["n"] == 2
    main_module.clear_response_cache()
    fourth = client.get("/api/quant/frontier?benchmark=SPY").json()
    assert fourth["n"] == 3


def test_journal_crud_over_http(client):
    created = client.post(
        "/api/journal", json={"title": "Thesis", "body": "Why", "tags": "t1", "symbols": "SPY"}
    )
    assert created.status_code == 200
    entry = created.json()
    listed = client.get("/api/journal").json()["entries"]
    assert [row["id"] for row in listed] == [entry["id"]]
    assert client.delete(f"/api/journal/{entry['id']}").json() == {"deleted": entry["id"]}
    assert client.delete(f"/api/journal/{entry['id']}").status_code == 404


def test_journal_requires_a_title(client):
    assert client.post("/api/journal", json={"body": "no title"}).status_code == 400


def test_exports_and_unknown_dataset(client):
    response = client.get("/api/export/snapshots.csv")
    assert response.status_code == 200
    assert response.text.splitlines()[0].startswith("id,account_id,as_of")
    assert client.get("/api/export/nope.csv").status_code == 404
