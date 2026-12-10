# EduSync

A campus platform for students, teachers and admins: face and fingerprint attendance, tasks and online lectures, an AI tutor, encrypted chat, a campus feed with clubs, fees, and a locked document vault.

**Try it (demo mode, no server):** https://insha47.github.io/EduSync/

## Demo logins (password `demo123`)
Students: `BSCIT01` (Insha), `BAMMC01` (Amatullah), `MBBS01` (Tushti), `BA01` (Zufisha)
Teachers: `sunita@edusync.demo`, `sushma@edusync.demo` (others: `firstname@edusync.demo`)
Admin: `admin@edusync.demo`

## Two ways it runs
| | Demo mode | Server mode |
|---|---|---|
| Where | GitHub Pages, or the Claude link | Your PC: `http://127.0.0.1:8000` |
| Accounts | Built into the page, reset on refresh | Real database, hashed passwords, admin approval |
| AI tutor | Claude (Claude link only) | Groq, called by the server |

The sign-in page says **Demo mode** or **Server connected**.

## Run the server (Windows PowerShell, from this folder)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
uvicorn app:app --reload
```
Open http://127.0.0.1:8000. For the AI tutor, copy `backend/.env.example` to `backend/.env` and add your own Groq key. Never share that key or commit it. More in `README_BACKEND.md`.

## Folders
```
backend/    core.py (rules) · app.py (API) · tests · check_groq.py
frontend/   index.html · sw.js · manifest.webmanifest · icons   (the one copy of the app)
index.html  tiny redirect to frontend/ so GitHub Pages opens the app
```

## Honest limits
- Demo mode keeps everything in the page and resets on refresh.
- Face and fingerprint checks run on the device only. There is no liveness check and nothing is verified on a server, so a photo can fool the face match.
- Attendance has no QR or code any more, so the classroom check is a tickbox. Add a second check before real use.
- Documents, photos, videos, chat media and alerts are not saved on the server yet.
- Chat text is encrypted with a key held by the page. Real end-to-end encryption needs per-user keys on the server.
- Syllabus topics and sample fees are placeholders.
