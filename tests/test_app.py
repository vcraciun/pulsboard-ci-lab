from datetime import datetime, timezone
import importlib

import pytest

web = importlib.import_module("app.app")


@pytest.fixture()
def client():
    app = web.create_app({"TESTING": True}, initialize_db=False)
    return app.test_client()


def sample_target():
    return {
        "id": 1,
        "name": "Exemplu",
        "url": "https://example.com/health",
        "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
    }


def test_health_and_index_do_not_require_database(client):
    assert client.get("/health").get_json() == {"status": "ok"}
    response = client.get("/")
    assert response.status_code == 200
    assert "/metrics" in response.get_json()["endpoints"]


def test_ready_success_and_failure(client, monkeypatch):
    monkeypatch.setattr(web.db, "check_ready", lambda: None)
    assert client.get("/ready").status_code == 200

    def unavailable():
        raise ConnectionError("indisponibil")

    monkeypatch.setattr(web.db, "check_ready", unavailable)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.get_json()["status"] == "not_ready"


def test_list_targets(client, monkeypatch):
    monkeypatch.setattr(web.db, "list_targets", lambda: [sample_target()])
    response = client.get("/api/targets")
    assert response.status_code == 200
    assert response.get_json()["targets"][0]["id"] == 1


def test_create_target(client, monkeypatch):
    calls = []

    def create(name, url):
        calls.append((name, url))
        return sample_target()

    monkeypatch.setattr(web.db, "create_target", create)
    response = client.post(
        "/api/targets",
        json={"name": "  Exemplu  ", "url": "https://example.com/health"},
    )
    assert response.status_code == 201
    assert response.headers["Location"].endswith("/api/targets/1/checks")
    assert calls == [("Exemplu", "https://example.com/health")]


def test_duplicate_target_returns_409(client, monkeypatch):
    def duplicate(_name, _url):
        raise web.db.TargetAlreadyExistsError("URL-ul este deja monitorizat")

    monkeypatch.setattr(web.db, "create_target", duplicate)
    response = client.post(
        "/api/targets", json={"name": "Test", "url": "https://example.com"}
    )
    assert response.status_code == 409


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"name": "", "url": "https://example.com"},
        {"name": "Test", "url": "ftp://example.com"},
        {"name": "Test", "url": "/relativ"},
        {"name": "Test", "url": "https://user:pass@example.com"},
    ],
)
def test_invalid_target_returns_400(client, payload):
    response = client.post("/api/targets", json=payload)
    assert response.status_code == 400


def test_target_checks_and_limit(client, monkeypatch):
    monkeypatch.setattr(web.db, "get_target", lambda target_id: sample_target())
    calls = []

    def checks(target_id, limit):
        calls.append((target_id, limit))
        return [{"id": 9, "target_id": target_id, "ok": True}]

    monkeypatch.setattr(web.db, "list_checks", checks)
    response = client.get("/api/targets/1/checks?limit=10")
    assert response.status_code == 200
    assert response.get_json()["checks"][0]["id"] == 9
    assert calls == [(1, 10)]
    assert client.get("/api/targets/1/checks?limit=0").status_code == 400
    assert client.get("/api/targets/1/checks?limit=abc").status_code == 400


def test_missing_target_returns_404(client, monkeypatch):
    monkeypatch.setattr(web.db, "get_target", lambda _target_id: None)
    assert client.get("/api/targets/999/checks").status_code == 404


def test_metrics_are_exposed(client):
    client.get("/health")
    response = client.get("/metrics")
    assert response.status_code == 200
    assert b"pulsboard_http_requests_total" in response.data


def test_deliberately_broken():
    assert 1 == 2, 'intentional failure for the CI gate demo'

