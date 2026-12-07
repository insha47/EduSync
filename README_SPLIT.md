# EduSync Frontend and Backend

This demo uses a static vanilla-JavaScript frontend and a FastAPI/SQLite backend.

## Run

```powershell
cd C:\Users\INSHA\OneDrive\Desktop\EduSync
python -m pip install -r backend\requirements.txt
python -m uvicorn backend.app:app --reload
```

Open `http://127.0.0.1:8000`.

API documentation is at `http://127.0.0.1:8000/docs`.

## Demo accounts

| Role | Login | Password |
|---|---|---|
| Student | `TY01` | `demo123` |
| Pending student | `TY04` | `demo123` |
| Teacher | `sunita@edusync.demo` | `demo123` |
| Admin | `admin@edusync.demo` | `demo123` |

## Structure

- `frontend/`: static PWA application
- `backend/`: FastAPI API and SQLite integration
- `data/`: SQLite database, created automatically on first start

The original frontend remains the Tier-A demonstration. Backend endpoints provide persistent login, attendance summaries, assignments, submissions, fees, announcements and account approval.
