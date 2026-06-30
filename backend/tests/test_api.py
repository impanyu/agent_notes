from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_notes.config import Settings
from agent_notes.main import create_app


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path,
        jwt_secret="test",
        jwt_expires_min=60,
        llm_provider="mock",
        llm_model="claude-sonnet-4-6",
        maintain_interval=0,
        cors_origins="",
    )
    settings.ensure_dirs()
    app = create_app(settings)
    return TestClient(app)


def test_health(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_anonymous_root_visible(client: TestClient) -> None:
    r = client.get("/api/raw/root")
    assert r.status_code == 200
    assert r.json()["slug"] == "root"


def test_register_login_me(client: TestClient) -> None:
    r = client.post("/api/auth/register", json={"email": "a@b.c", "password": "secret123"})
    assert r.status_code == 200, r.text
    token = r.json()["token"]

    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    body = r.json()
    assert body["email"] == "a@b.c"
    assert body["is_public"] is False

    r = client.post("/api/auth/login", json={"email": "a@b.c", "password": "secret123"})
    assert r.status_code == 200
    r = client.post("/api/auth/login", json={"email": "a@b.c", "password": "WRONG"})
    assert r.status_code == 401


def test_doc_create_and_permissions_flow(client: TestClient) -> None:
    # alice creates a private doc; bob cannot read it; alice grants public; bob can read.
    a = client.post("/api/auth/register", json={"email": "alice@api", "password": "secret123"}).json()
    b = client.post("/api/auth/register", json={"email": "bob@api", "password": "secret123"}).json()
    ah = {"Authorization": f"Bearer {a['token']}"}
    bh = {"Authorization": f"Bearer {b['token']}"}

    r = client.post("/api/docs", headers=ah, json={"slug": "alice-thing", "title": "A", "content": "hi"})
    assert r.status_code == 200, r.text
    doc = r.json()

    r = client.get(f"/api/raw/docs/alice-thing", headers=bh)
    assert r.status_code == 403

    r = client.post("/api/permissions", headers=ah, json={
        "target_type": "doc", "target_id": doc["id"],
        "subject_type": "public", "subject_id": 0, "level": "read",
    })
    assert r.status_code == 200, r.text

    r = client.get(f"/api/raw/docs/alice-thing")  # anonymous
    assert r.status_code == 200
    assert r.json()["content"] == "hi"


def test_graph_endpoint_filters_by_viewer(client: TestClient) -> None:
    a = client.post("/api/auth/register", json={"email": "alice@gr", "password": "secret123"}).json()
    ah = {"Authorization": f"Bearer {a['token']}"}
    client.post("/api/docs", headers=ah, json={"slug": "gr-priv", "title": "P", "content": "secret"})

    # owner sees the private doc node
    r = client.get("/api/raw/graph", headers=ah)
    assert r.status_code == 200, r.text
    slugs = {n["slug"] for n in r.json()["nodes"]}
    assert "gr-priv" in slugs and "root" in slugs

    # anonymous viewer does not
    r = client.get("/api/raw/graph")
    assert r.status_code == 200
    slugs = {n["slug"] for n in r.json()["nodes"]}
    assert "gr-priv" not in slugs
    assert "root" in slugs  # root is world-readable


def test_ai_query_endpoint(client: TestClient) -> None:
    r = client.post("/api/ai/query", json={"query": "hello there"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert "blocks" in body and isinstance(body["blocks"], list)
    assert body["blocks"]
