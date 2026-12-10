"""EduSync API. Run it from the backend folder:  uvicorn app:app --reload
Then open http://127.0.0.1:8000  (the server also serves the ../frontend folder)."""
import os
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import core


@asynccontextmanager
async def lifespan(_app):
    core.init()
    yield


app = FastAPI(title="EduSync API", version="2.0", lifespan=lifespan)
ORIGINS = [o for o in os.environ.get("EDUSYNC_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000").split(",") if o]
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])


@app.middleware("http")
async def safe_headers(request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.exception_handler(core.Fail)
async def rule_broken(_request, e: core.Fail):
    return JSONResponse(status_code=e.status, content={"detail": e.msg})


def token_of(authorization: str = Header(default="")):
    return authorization[7:] if authorization.lower().startswith("bearer ") else ""


def current(token: str = Depends(token_of)):
    return core.user_for_token(token)


def need(*roles):
    def dep(user=Depends(current)):
        if user["role"] not in roles:
            raise core.Fail(403, "You do not have access to that.")
        return user
    return dep


class LoginIn(BaseModel):
    role: Literal["student", "teacher", "admin"]
    login: str = Field(max_length=80)
    password: str = Field(max_length=200)


class SignupIn(BaseModel):
    role: Literal["student", "teacher"]
    name: str = Field(max_length=80)
    login: str = Field(max_length=60)
    password: str = Field(max_length=200)
    class_id: str = Field(max_length=20)


class StartIn(BaseModel):
    timetable_id: str = Field(max_length=20)


class MarkIn(BaseModel):
    session_id: str = Field(max_length=40)
    code: str = Field(max_length=12)


class AssignIn(BaseModel):
    subject_id: str = Field(max_length=20)
    kind: str = Field(max_length=20)
    title: str = Field(max_length=120)
    details: str = Field(default="", max_length=500)
    due: str = Field(default="", max_length=10)


class SubmitIn(BaseModel):
    content: str = Field(max_length=2000)


class PayIn(BaseModel):
    amount: int


class TutorIn(BaseModel):
    subject_id: str = Field(max_length=20)
    unit: str = Field(max_length=20)
    topic: str = Field(max_length=80)
    mode: Literal["explain", "quiz", "ask"]
    question: str = Field(default="", max_length=300)


class NoticeIn(BaseModel):
    audience: str = Field(max_length=10)
    text: str = Field(max_length=300)


@app.get("/api/health")
def health():
    return {"status": "ok"}


# ----- accounts -----
@app.post("/api/auth/login")
def login(b: LoginIn):
    return core.login(b.role, b.login, b.password)


@app.post("/api/auth/signup", status_code=201)
def signup(b: SignupIn):
    return core.signup(b.role, b.name, b.login, b.password, b.class_id)


@app.post("/api/auth/logout")
def logout(token: str = Depends(token_of), _user=Depends(current)):
    core.logout(token)
    return {"ok": True}


@app.get("/api/me")
def me(user=Depends(current)):
    return core.user_dict(user)


@app.get("/api/users/pending")
def pending(_admin=Depends(need("admin"))):
    return core.pending_users()


@app.post("/api/users/{user_id}/approve")
def approve(user_id: str, _admin=Depends(need("admin"))):
    return core.approve(user_id)


@app.post("/api/users/{user_id}/reject")
def reject(user_id: str, _admin=Depends(need("admin"))):
    return core.reject(user_id)


# ----- attendance -----
@app.get("/api/attendance")
def attendance(user=Depends(current)):
    return core.attendance_for(user)


@app.get("/api/attendance/open")
def attendance_open(student=Depends(need("student"))):
    return core.open_session_for(student)


@app.post("/api/attendance/sessions", status_code=201)
def attendance_start(b: StartIn, teacher=Depends(need("teacher"))):
    return core.start_session(teacher, b.timetable_id)


@app.get("/api/attendance/sessions/{sid}")
def attendance_status(sid: str, teacher=Depends(need("teacher"))):
    return core.session_status(teacher, sid)


@app.post("/api/attendance/sessions/{sid}/close")
def attendance_close(sid: str, teacher=Depends(need("teacher"))):
    return core.close_session(teacher, sid)


@app.post("/api/attendance/mark")
def attendance_mark(b: MarkIn, student=Depends(need("student"))):
    return core.mark(student, b.session_id, b.code)


# ----- tasks, fees, announcements -----
@app.get("/api/assignments")
def assignments(user=Depends(current)):
    return core.list_assignments(user)


@app.post("/api/assignments", status_code=201)
def assignment_create(b: AssignIn, teacher=Depends(need("teacher"))):
    return core.create_assignment(teacher, b.subject_id, b.kind, b.title, b.details, b.due)


@app.post("/api/assignments/{aid}/submit", status_code=201)
def assignment_submit(aid: str, b: SubmitIn, student=Depends(need("student"))):
    return core.submit(student, aid, b.content)


@app.get("/api/fees")
def fees(user=Depends(need("student", "admin"))):
    return core.fee_rows(user)


@app.post("/api/fees/{student_id}/payment")
def fee_payment(student_id: str, b: PayIn, _admin=Depends(need("admin"))):
    return core.record_payment(student_id, b.amount)


@app.post("/api/tutor")
def tutor(b: TutorIn, student=Depends(need("student"))):
    return core.tutor(student, b.subject_id, b.unit, b.topic, b.mode, b.question)


@app.get("/api/announcements")
def notices(user=Depends(current)):
    return core.announcements(user)


@app.post("/api/announcements", status_code=201)
def notice_add(b: NoticeIn, _admin=Depends(need("admin"))):
    return core.add_announcement(b.audience, b.text)


# The website itself: serve ../frontend after the API routes so /api/* always wins.
FRONTEND = core.ROOT / "frontend"
if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
