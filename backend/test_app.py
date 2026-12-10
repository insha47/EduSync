"""HTTP tests (these need the packages in requirements.txt):  pytest backend/test_app.py"""
import pytest
from fastapi.testclient import TestClient

import core
from app import app


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    core.DB_PATH = tmp_path / "http.db"
    core.FAILS.clear()
    core.init(reset=True)
    yield


client = TestClient(app)


def sign_in(role, login, password="demo123"):
    r = client.post("/api/auth/login", json={"role": role, "login": login, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_login_and_me():
    me = client.get("/api/me", headers=sign_in("student", "BSCIT01"))
    assert me.status_code == 200 and me.json()["name"] == "Insha Budhani" and me.json()["role"] == "student"


def test_wrong_password_and_missing_token():
    r = client.post("/api/auth/login", json={"role": "student", "login": "BSCIT01", "password": "nope"})
    assert r.status_code == 401
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer fake"}).status_code == 401


def test_signup_is_pending_until_admin_approves():
    r = client.post("/api/auth/signup", json={"role": "student", "name": "New Student", "login": "BA02", "password": "secret1", "class_id": "c4"})
    assert r.status_code == 201
    blocked = client.post("/api/auth/login", json={"role": "student", "login": "BA02", "password": "secret1"})
    assert blocked.status_code == 403
    admin = sign_in("admin", "admin@edusync.demo")
    pending = client.get("/api/users/pending", headers=admin).json()
    assert [p["login"] for p in pending] == ["BA02"]
    assert client.post(f"/api/users/{pending[0]['id']}/approve", headers=admin).status_code == 200
    assert sign_in("student", "BA02", "secret1")


def test_roles_are_enforced():
    student = sign_in("student", "BSCIT01")
    assert client.get("/api/users/pending", headers=student).status_code == 403
    assert client.post("/api/announcements", headers=student, json={"audience": "all", "text": "hello there"}).status_code == 403
    assert client.post("/api/attendance/sessions", headers=student, json={"timetable_id": "tt1"}).status_code == 403


def test_attendance_over_http():
    teacher, student = sign_in("teacher", "sushma@edusync.demo"), sign_in("student", "BSCIT01")
    sid = client.post("/api/attendance/sessions", headers=teacher, json={"timetable_id": "tt1"}).json()["id"]
    assert client.get("/api/attendance/open", headers=student).json()["id"] == sid
    bad = client.post("/api/attendance/mark", headers=student, json={"session_id": sid, "code": "ABCDEF"})
    assert bad.status_code == 400
    code = client.get(f"/api/attendance/sessions/{sid}", headers=teacher).json()["code"]
    assert client.post("/api/attendance/mark", headers=student, json={"session_id": sid, "code": code}).status_code == 200
    assert client.post("/api/attendance/mark", headers=student, json={"session_id": sid, "code": code}).status_code == 409
    assert client.post(f"/api/attendance/sessions/{sid}/close", headers=teacher).json() == {"present": 1, "total": 1}
    dbms = client.get("/api/attendance", headers=student).json()[0]
    assert (dbms["held"], dbms["attended"]) == (21, 15)


def test_teacher_cannot_post_to_another_teachers_subject():
    r = client.post("/api/assignments", headers=sign_in("teacher", "feba@edusync.demo"),
                    json={"subject_id": "s1", "kind": "note", "title": "Not my subject"})
    assert r.status_code == 403


def test_tutor_needs_a_student_and_a_key():
    body = {"subject_id": "s1", "unit": "Unit1", "topic": "ER model", "mode": "explain"}
    assert client.post("/api/tutor", json=body).status_code == 401
    assert client.post("/api/tutor", headers=sign_in("teacher", "sushma@edusync.demo"), json=body).status_code == 403
    core.llm_call = lambda messages, json_mode=False: "Here is an explanation."
    try:
        r = client.post("/api/tutor", headers=sign_in("student", "BSCIT01"), json=body)
        assert r.status_code == 200 and r.json() == {"text": "Here is an explanation."}
        other = dict(body, subject_id="s9", unit="Unit1", topic="Upper limb")
        assert client.post("/api/tutor", headers=sign_in("student", "BSCIT01"), json=other).status_code == 403
    finally:
        core.llm_call = ORIGINAL_LLM


ORIGINAL_LLM = core.llm_call
