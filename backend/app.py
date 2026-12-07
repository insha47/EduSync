import hashlib
import hmac
import secrets
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "edusync.db"
FRONTEND = ROOT / "frontend"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    if "$" not in stored:
        return hmac.compare_digest(password, stored)
    salt, expected = stored.split("$", 1)
    actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()
    return hmac.compare_digest(actual, expected)


def init_db() -> None:
    with db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                login TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('student','teacher','admin')),
                department TEXT,
                status TEXT NOT NULL DEFAULT 'approved'
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                code TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY,
                student_id INTEGER NOT NULL,
                subject_id INTEGER NOT NULL,
                held INTEGER NOT NULL DEFAULT 0,
                attended INTEGER NOT NULL DEFAULT 0,
                UNIQUE(student_id, subject_id),
                FOREIGN KEY(student_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY,
                teacher_id INTEGER NOT NULL,
                subject_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                details TEXT,
                due_date TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(teacher_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY(subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY,
                assignment_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                submitted_at TEXT NOT NULL,
                UNIQUE(assignment_id, student_id),
                FOREIGN KEY(assignment_id) REFERENCES assignments(id) ON DELETE CASCADE,
                FOREIGN KEY(student_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS fees (
                student_id INTEGER PRIMARY KEY,
                total INTEGER NOT NULL,
                paid INTEGER NOT NULL,
                due_date TEXT NOT NULL,
                FOREIGN KEY(student_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS announcements (
                id INTEGER PRIMARY KEY,
                audience TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if count == 0:
            users = [
                ("Aarav Mehta", "TY01", "student", "CS", "approved"),
                ("Diya Nair", "TY02", "student", "CS", "approved"),
                ("Isha Rao", "TY04", "student", "CS", "pending"),
                ("Prof. Sunita Kulkarni", "sunita@edusync.demo", "teacher", "CS", "approved"),
                ("Admin Office", "admin@edusync.demo", "admin", "CS", "approved"),
            ]
            for name, login, role, department, status in users:
                connection.execute(
                    "INSERT INTO users(name,login,password_hash,role,department,status) VALUES(?,?,?,?,?,?)",
                    (name, login, hash_password("demo123"), role, department, status),
                )
            subjects = [("Database Systems", "DBMS"), ("Operating Systems", "OS"), ("Computer Networks", "CN")]
            connection.executemany("INSERT INTO subjects(name,code) VALUES(?,?)", subjects)
            student_ids = [row[0] for row in connection.execute("SELECT id FROM users WHERE role='student' AND status='approved'").fetchall()]
            subject_ids = [row[0] for row in connection.execute("SELECT id FROM subjects").fetchall()]
            for student_id in student_ids:
                for subject_id in subject_ids:
                    connection.execute(
                        "INSERT OR IGNORE INTO attendance(student_id,subject_id,held,attended) VALUES(?,?,?,?)",
                        (student_id, subject_id, 20, 14),
                    )
            teacher_id = connection.execute("SELECT id FROM users WHERE login='sunita@edusync.demo'").fetchone()[0]
            subject_id = subject_ids[0]
            connection.execute(
                "INSERT INTO assignments(teacher_id,subject_id,title,details,due_date,created_at) VALUES(?,?,?,?,?,?)",
                (teacher_id, subject_id, "ER diagram for a library", "Draw the ER diagram and list the keys.", "2026-12-15", utc_now()),
            )
            student_id = student_ids[0]
            connection.execute(
                "INSERT INTO fees(student_id,total,paid,due_date) VALUES(?,?,?,?)",
                (student_id, 50000, 50000, "2026-12-15"),
            )
            connection.execute(
                "INSERT INTO announcements(audience,text,created_at) VALUES(?,?,?)",
                ("all", "Welcome to EduSync. The semester fee deadline is 15 December.", utc_now()),
            )


init_db()
app = FastAPI(title="EduSync API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LoginRequest(BaseModel):
    role: str
    login: str = Field(min_length=1)
    password: str = Field(min_length=1)


class AssignmentRequest(BaseModel):
    subject_id: int
    title: str = Field(min_length=3)
    details: str = ""
    due_date: Optional[str] = None


class SubmissionRequest(BaseModel):
    content: str = Field(min_length=3)


class PaymentRequest(BaseModel):
    amount: int = Field(gt=0)


class AnnouncementRequest(BaseModel):
    audience: str = "all"
    text: str = Field(min_length=5)


def current_user(authorization: Optional[str] = Header(default=None)) -> sqlite3.Row:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Login required")
    token = authorization.removeprefix("Bearer ").strip()
    with db() as connection:
        row = connection.execute(
            """
            SELECT users.* FROM sessions
            JOIN users ON users.id=sessions.user_id
            WHERE sessions.token=?
            """,
            (token,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="Invalid or expired session")
    return row


def require_role(user: sqlite3.Row, *roles: str) -> None:
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail="Not allowed")


@app.get("/api/health")
def health():
    return {"status": "ok", "database": str(DB_PATH)}


@app.post("/api/auth/login")
def login(payload: LoginRequest):
    if payload.role not in {"student", "teacher", "admin"}:
        raise HTTPException(status_code=400, detail="Invalid role")
    with db() as connection:
        user = connection.execute(
            "SELECT * FROM users WHERE lower(login)=lower(?) AND role=?",
            (payload.login.strip(), payload.role),
        ).fetchone()
        if not user or not verify_password(payload.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="ID and password do not match")
        if user["status"] != "approved":
            raise HTTPException(status_code=403, detail="Account is waiting for admin approval")
        token = secrets.token_urlsafe(32)
        connection.execute(
            "INSERT INTO sessions(token,user_id,created_at) VALUES(?,?,?)",
            (token, user["id"], utc_now()),
        )
    frontend_ids = {
        "TY01": "u1",
        "TY02": "u2",
        "TY03": "u3",
        "TY04": "u4",
        "sunita@edusync.demo": "t1",
        "rahul@edusync.demo": "t2",
        "admin@edusync.demo": "a1",
    }
    frontend_user = {
        "id": frontend_ids.get(user["login"], str(user["id"])),
        "name": user["name"],
        "login": user["login"],
        "role": user["role"],
        "department": user["department"],
        "dept": user["department"],
        "status": user["status"],
        "behaviour": 4 if user["login"] == "TY01" else 2 if user["login"] == "TY02" else 0,
        "classId": "c1" if user["role"] == "student" else None,
    }
    return {
        "token": token,
        "user": frontend_user,
    }


@app.post("/api/auth/logout")
def logout(user: sqlite3.Row = Depends(current_user), authorization: Optional[str] = Header(default=None)):
    token = authorization.removeprefix("Bearer ").strip()
    with db() as connection:
        connection.execute("DELETE FROM sessions WHERE token=?", (token,))
    return {"status": "logged out"}


@app.get("/api/me")
def me(user: sqlite3.Row = Depends(current_user)):
    return {"id": user["id"], "name": user["name"], "login": user["login"], "role": user["role"], "department": user["department"], "dept": user["department"]}


@app.get("/api/attendance")
def attendance(user: sqlite3.Row = Depends(current_user)):
    require_role(user, "student", "teacher", "admin")
    with db() as connection:
        if user["role"] == "student":
            rows = connection.execute(
                """
                SELECT subjects.id, subjects.name, subjects.code, attendance.held, attendance.attended
                FROM attendance JOIN subjects ON subjects.id=attendance.subject_id
                WHERE attendance.student_id=?
                """,
                (user["id"],),
            ).fetchall()
        else:
            rows = connection.execute(
                """
                SELECT users.id AS student_id, users.name, subjects.code,
                       attendance.held, attendance.attended
                FROM attendance
                JOIN users ON users.id=attendance.student_id
                JOIN subjects ON subjects.id=attendance.subject_id
                ORDER BY users.name, subjects.code
                """,
            ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/attendance/mark")
def mark_attendance(subject_id: int, code: str, user: sqlite3.Row = Depends(current_user)):
    require_role(user, "student")
    if len(code.strip()) != 6:
        raise HTTPException(status_code=400, detail="Enter the 6-character attendance code")
    with db() as connection:
        row = connection.execute(
            "SELECT held,attended FROM attendance WHERE student_id=? AND subject_id=?",
            (user["id"], subject_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Subject not found")
        connection.execute(
            "UPDATE attendance SET attended=attended+1 WHERE student_id=? AND subject_id=?",
            (user["id"], subject_id),
        )
    return {"status": "present", "subject_id": subject_id}


@app.get("/api/assignments")
def assignments(user: sqlite3.Row = Depends(current_user)):
    with db() as connection:
        rows = connection.execute(
            """
            SELECT assignments.*, subjects.code AS subject_code, subjects.name AS subject_name
            FROM assignments JOIN subjects ON subjects.id=assignments.subject_id
            ORDER BY assignments.id DESC
            """
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            if user["role"] == "student":
                submission = connection.execute(
                    "SELECT content,submitted_at FROM submissions WHERE assignment_id=? AND student_id=?",
                    (row["id"], user["id"]),
                ).fetchone()
                item["submission"] = dict(submission) if submission else None
            else:
                item["submissions"] = [
                    dict(r) for r in connection.execute(
                        """
                        SELECT users.name, submissions.content, submissions.submitted_at
                        FROM submissions JOIN users ON users.id=submissions.student_id
                        WHERE submissions.assignment_id=?
                        """,
                        (row["id"],),
                    ).fetchall()
                ]
            result.append(item)
    return result


@app.post("/api/assignments")
def create_assignment(payload: AssignmentRequest, user: sqlite3.Row = Depends(current_user)):
    require_role(user, "teacher", "admin")
    with db() as connection:
        cursor = connection.execute(
            "INSERT INTO assignments(teacher_id,subject_id,title,details,due_date,created_at) VALUES(?,?,?,?,?,?)",
            (user["id"], payload.subject_id, payload.title, payload.details, payload.due_date, utc_now()),
        )
        assignment_id = cursor.lastrowid
    return {"id": assignment_id, "status": "created"}


@app.post("/api/assignments/{assignment_id}/submit")
def submit_assignment(assignment_id: int, payload: SubmissionRequest, user: sqlite3.Row = Depends(current_user)):
    require_role(user, "student")
    with db() as connection:
        assignment = connection.execute("SELECT id FROM assignments WHERE id=?", (assignment_id,)).fetchone()
        if not assignment:
            raise HTTPException(status_code=404, detail="Assignment not found")
        try:
            connection.execute(
                "INSERT INTO submissions(assignment_id,student_id,content,submitted_at) VALUES(?,?,?,?)",
                (assignment_id, user["id"], payload.content, utc_now()),
            )
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Assignment already submitted")
    return {"status": "submitted"}


@app.get("/api/fees")
def fees(user: sqlite3.Row = Depends(current_user)):
    require_role(user, "student", "admin")
    with db() as connection:
        if user["role"] == "student":
            row = connection.execute(
                "SELECT fees.*, users.name FROM fees JOIN users ON users.id=fees.student_id WHERE student_id=?",
                (user["id"],),
            ).fetchone()
            return dict(row) if row else None
        rows = connection.execute(
            "SELECT fees.*, users.name FROM fees JOIN users ON users.id=fees.student_id ORDER BY users.name"
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/fees/{student_id}/payment")
def record_payment(student_id: int, payload: PaymentRequest, user: sqlite3.Row = Depends(current_user)):
    require_role(user, "admin")
    with db() as connection:
        fee = connection.execute("SELECT total,paid FROM fees WHERE student_id=?", (student_id,)).fetchone()
        if not fee:
            raise HTTPException(status_code=404, detail="Fee record not found")
        remaining = fee["total"] - fee["paid"]
        if payload.amount > remaining:
            raise HTTPException(status_code=400, detail=f"Amount exceeds remaining balance of {remaining}")
        connection.execute("UPDATE fees SET paid=paid+? WHERE student_id=?", (payload.amount, student_id))
    return {"status": "recorded"}


@app.get("/api/announcements")
def announcements(user: sqlite3.Row = Depends(current_user)):
    with db() as connection:
        rows = connection.execute(
            "SELECT * FROM announcements WHERE audience='all' OR audience=? ORDER BY id DESC",
            (user["role"],),
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/announcements")
def create_announcement(payload: AnnouncementRequest, user: sqlite3.Row = Depends(current_user)):
    require_role(user, "admin")
    if payload.audience not in {"all", "student", "teacher"}:
        raise HTTPException(status_code=400, detail="Invalid audience")
    with db() as connection:
        connection.execute(
            "INSERT INTO announcements(audience,text,created_at) VALUES(?,?,?)",
            (payload.audience, payload.text, utc_now()),
        )
    return {"status": "sent"}


@app.get("/api/users/pending")
def pending_users(user: sqlite3.Row = Depends(current_user)):
    require_role(user, "admin")
    with db() as connection:
        rows = connection.execute(
            "SELECT id,name,login,role,department,status FROM users WHERE status='pending'"
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/users/{user_id}/approve")
def approve_user(user_id: int, user: sqlite3.Row = Depends(current_user)):
    require_role(user, "admin")
    with db() as connection:
        result = connection.execute("UPDATE users SET status='approved' WHERE id=? AND status='pending'", (user_id,))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pending account not found")
    return {"status": "approved"}


if FRONTEND.exists():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
