"""Tests for the EduSync rules. They need only Python, no web framework: pytest backend/test_core.py"""
import pytest

import core


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    core.DB_PATH = tmp_path / "test.db"
    core.FAILS.clear()
    core.init(reset=True)
    clock = {"t": 1_800_000_000.0}
    core.now = lambda: clock["t"]
    core.today = lambda: "2026-12-10"
    core.CLOCK = clock
    yield


def user(uid):
    with core.db() as c:
        return c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def fails(fn, status, *args, **kw):
    with pytest.raises(core.Fail) as e:
        fn(*args, **kw)
    assert e.value.status == status, e.value.msg
    return e.value.msg


def current_code(sid, teacher="t3"):
    return core.session_status(user(teacher), sid)["code"]


# ----- seed data matches what you asked for -----
def test_courses_subjects_and_teachers():
    with core.db() as c:
        rows = c.execute("SELECT c.name cn, s.name sn, u.name tn FROM subjects s JOIN classes c ON c.id=s.class_id JOIN users u ON u.id=s.teacher_id ORDER BY s.rowid").fetchall()
    got = [(r["cn"], r["sn"], r["tn"]) for r in rows]
    assert len(got) == 16
    assert ("BScIT", "DBMS", "Prof. Sushma Shetty") in got and ("BScIT", "Linux", "Prof. Feba Thomas") in got
    assert ("BAMMC", "IKS", "Prof. Sunita Kulkarni") in got and ("BAMMC", "Business Statistics", "Prof. Meena Mehta") in got
    assert ("MBBS", "Surgical Implementation", "Prof. Zoya Shaikh") in got and ("MBBS", "Physiology", "Prof. Samiya Shaikh") in got
    assert ("BA", "Communication Skills", "Prof. Sunita Kulkarni") in got and ("BA", "English", "Prof. Iqra Shaikh") in got
    students = {r["name"]: r["class_id"] for r in core.db().execute("SELECT * FROM users WHERE role='student'")}
    assert students == {"Insha Budhani": "c1", "Zufisha Khan": "c4", "Tushti Koli": "c3", "Amatullah Hussain": "c2"}


def test_passwords_are_hashed():
    assert user("u1")["pw_hash"].startswith("pbkdf2$") and "demo123" not in user("u1")["pw_hash"]


# ----- accounts -----
def test_login_ok_and_token_works():
    r = core.login("student", "bscit01", "demo123")
    assert r["user"]["name"] == "Insha Budhani" and r["user"]["classId"] == "c1"
    assert core.user_for_token(r["token"])["id"] == "u1"


def test_wrong_password_role_and_unknown_user_look_the_same():
    a = fails(core.login, 401, "student", "BSCIT01", "wrong")
    b = fails(core.login, 401, "teacher", "BSCIT01", "demo123")
    c = fails(core.login, 401, "student", "NOBODY", "demo123")
    assert a == b == c


def test_lockout_after_five_wrong_passwords():
    for _ in range(5):
        fails(core.login, 401, "student", "BSCIT01", "bad")
    fails(core.login, 429, "student", "BSCIT01", "demo123")
    core.CLOCK["t"] += 601
    assert core.login("student", "BSCIT01", "demo123")["token"]


def test_token_expires_and_logout_works():
    t = core.login("student", "BSCIT01", "demo123")["token"]
    core.CLOCK["t"] += core.SESSION_HOURS * 3600 + 1
    fails(core.user_for_token, 401, t)
    t2 = core.login("student", "BSCIT01", "demo123")["token"]
    core.logout(t2)
    fails(core.user_for_token, 401, t2)


def test_signup_pending_then_approved_gets_subjects_and_fee():
    n = core.signup("student", "Test Student", "BA02", "secret1", "c4")
    assert fails(core.login, 403, "student", "BA02", "secret1").startswith("Your account is waiting")
    assert [p["id"] for p in core.pending_users()] == [n["id"]]
    core.approve(n["id"])
    assert core.login("student", "BA02", "secret1")["user"]["classId"] == "c4"
    assert len(core.attendance_for(user(n["id"]))) == 4
    assert core.fee_rows(user(n["id"]))[0]["total"] == 50000


@pytest.mark.parametrize("args,status", [
    (("student", "Al", "X1", "secret1", "c1"), 400), (("student", "Valid Name", "", "secret1", "c1"), 400),
    (("student", "Valid Name", "X1", "abc", "c1"), 400), (("student", "Valid Name", "X1", "secret1", "zz"), 400),
    (("teacher", "Valid Name", "notanemail", "secret1", "c1"), 400), (("admin", "Valid Name", "X1", "secret1", "c1"), 400),
    (("student", "Valid Name", "bscit01", "secret1", "c1"), 409)])
def test_signup_rules(args, status):
    fails(core.signup, status, *args)


def test_reject_removes_pending_only():
    n = core.signup("student", "Test Student", "BA02", "secret1", "c4")
    core.reject(n["id"])
    fails(core.reject, 404, n["id"])
    fails(core.reject, 404, "u1")


# ----- attendance: the code is really checked on the server -----
def open_dbms():
    return core.start_session(user("t3"), "tt1")["id"]


def test_attendance_full_flow_updates_percentages():
    sid = open_dbms()
    assert core.open_session_for(user("u1"))["id"] == sid and core.open_session_for(user("u3")) is None
    assert core.mark(user("u1"), sid, current_code(sid))["message"] == "Marked present for DBMS."
    assert core.session_status(user("t3"), sid)["present"] == ["Insha Budhani"]
    assert core.close_session(user("t3"), sid) == {"present": 1, "total": 1}
    dbms = core.attendance_for(user("u1"))[0]
    assert (dbms["held"], dbms["attended"]) == (21, 15)
    assert core.attendance_for(user("u3"))[0]["held"] == 20      # other courses are untouched


def test_invented_codes_are_rejected():
    sid = open_dbms()
    for bad in ("", "ABCDEF", "000000", None):
        fails(core.mark, 400, user("u1"), sid, bad)
    assert core.attendance_for(user("u1"))[0]["attended"] == 14


def test_code_rotates_and_old_code_expires():
    sid = open_dbms()
    first = current_code(sid)
    core.CLOCK["t"] += core.WINDOW
    assert current_code(sid) != first
    assert core.mark(user("u1"), sid, first)                    # one window of grace
    core.CLOCK["t"] += core.WINDOW * 3
    fails(core.mark, 409, user("u1"), sid, first)               # already marked wins over expiry


def test_expired_code_for_a_new_student():
    sid = open_dbms()
    code = current_code(sid)
    core.CLOCK["t"] += core.WINDOW * 3
    fails(core.mark, 400, user("u1"), sid, code)


def test_one_mark_per_student_and_only_own_course():
    sid = open_dbms()
    core.mark(user("u1"), sid, current_code(sid))
    fails(core.mark, 409, user("u1"), sid, current_code(sid))
    fails(core.mark, 403, user("u3"), sid, current_code(sid))   # MBBS student, BScIT lecture


def test_only_the_lectures_own_teacher_can_run_it():
    fails(core.start_session, 403, user("t4"), "tt1")
    sid = open_dbms()
    fails(core.start_session, 409, user("t3"), "tt2")           # one open lecture at a time
    fails(core.session_status, 404, user("t4"), sid)
    fails(core.close_session, 404, user("t4"), sid)
    core.close_session(user("t3"), sid)
    fails(core.close_session, 409, user("t3"), sid)             # cannot count a lecture twice
    fails(core.mark, 409, user("u1"), sid, "ABCDEF")            # closed


# ----- tasks -----
def test_students_see_only_their_courses_tasks():
    assert [a["title"] for a in core.list_assignments(user("u1"))] == ["ER diagram for a library"]
    assert [a["title"] for a in core.list_assignments(user("u3"))] == ["Anatomy 2025 paper"]


def test_teacher_can_only_post_to_own_subjects():
    ok = core.create_assignment(user("t11"), "s13", "assignment", "Essay on learning", "", "2026-12-30")
    assert ok["id"]
    fails(core.create_assignment, 403, user("t11"), "s1", "note", "Not mine", "", "")
    fails(core.create_assignment, 400, user("t11"), "s13", "assignment", "No due date", "", "")
    fails(core.create_assignment, 400, user("t11"), "s13", "video", "Bad kind", "", "")


def test_submit_rules_and_late_flag():
    assert core.submit(user("u1"), "a1", "my answer") == {"late": False}
    fails(core.submit, 409, user("u1"), "a1", "again")
    fails(core.submit, 403, user("u3"), "a1", "wrong course")
    fails(core.submit, 400, user("u3"), "a3", "x")
    aid = core.create_assignment(user("t3"), "s1", "assignment", "Old task", "", "2026-12-01")["id"]
    assert core.submit(user("u1"), aid, "late answer") == {"late": True}
    t = next(a for a in core.list_assignments(user("t3")) if a["id"] == "a1")
    assert t["submitted"] == ["Insha Budhani"] and t["pending"] == []


# ----- fees and announcements -----
def test_fee_payments_are_validated():
    for bad in (0, -5, 999999):
        fails(core.record_payment, 400, "u2", bad)
    assert core.record_payment("u2", 5000) == {"paid": 15000}
    assert core.record_payment("u2", 15000) == {"paid": 30000}      # fully paid
    fails(core.record_payment, 400, "u2", 1)                          # nothing left to pay
    fails(core.record_payment, 404, "a1", 100)
    assert {f["name"]: f["status"] for f in core.fee_rows(user("a1"))}["Tushti Koli"] == "Overdue"
    assert [f["name"] for f in core.fee_rows(user("u1"))] == ["Insha Budhani"]


def test_announcements_by_audience():
    core.add_announcement("teacher", "Staff meeting on Friday")
    assert len(core.announcements(user("u1"))) == 1 and len(core.announcements(user("t1"))) == 2
    fails(core.add_announcement, 400, "all", "hi")


def test_database_from_an_older_version_is_moved_aside():
    import sqlite3
    core.DB_PATH.unlink()
    old = sqlite3.connect(core.DB_PATH)
    old.execute("CREATE TABLE users(id TEXT, login TEXT, role TEXT, password_hash TEXT)")
    old.execute("INSERT INTO users VALUES('x','TY01','student','old')")
    old.commit(); old.close()
    core.init()                                             # must not keep the stale users
    assert core.login("student", "BSCIT01", "demo123")["user"]["name"] == "Insha Budhani"
    assert core.DB_PATH.with_suffix(".old.db").exists()
    core.init()                                             # a current database is left alone
    assert core.login("student", "BSCIT01", "demo123")["token"]
