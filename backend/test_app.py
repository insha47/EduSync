from fastapi.testclient import TestClient

from app import app


client = TestClient(app)


def test_health():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_login_and_me():
    response = client.post("/api/auth/login", json={
        "role": "student",
        "login": "TY01",
        "password": "demo123",
    })
    assert response.status_code == 200
    token = response.json()["token"]
    me = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "student"


def test_pending_account_is_blocked():
    response = client.post("/api/auth/login", json={
        "role": "student",
        "login": "TY04",
        "password": "demo123",
    })
    assert response.status_code == 403
