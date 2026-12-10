# Running EduSync with the server

```
EduSync/
├── backend/    core.py (rules) · app.py (HTTP API) · tests · requirements.txt
├── frontend/   index.html · sw.js · manifest.webmanifest · icons   <- the ONLY copy of the app
├── index.html  (tiny redirect to frontend/, so GitHub Pages still works)
└── .gitignore
```

## Start it (Windows PowerShell, from the EduSync folder)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest                      # run the tests first
uvicorn app:app --reload    # then open http://127.0.0.1:8000
```
The sign-in page shows **Server connected** when it finds the server. On GitHub Pages it shows **Demo mode** instead.

Demo logins (password `demo123`): `BSCIT01`, `BAMMC01`, `MBBS01`, `BA01`, `sunita@edusync.demo`, `sushma@edusync.demo`, `admin@edusync.demo`.

Optional: `set EDUSYNC_ADMIN_PASSWORD=your-own-password` before the first start (PowerShell: `$env:EDUSYNC_ADMIN_PASSWORD="..."`) so the admin does not use `demo123`. Delete the `data` folder to start again with fresh demo data.

## What the server does today
Real accounts and sign-in (hashed passwords, 8-hour sessions, lock-out after 5 wrong passwords), create-account with admin approval, and a tested API for attendance (the rotating code is checked on the server), tasks, fees and announcements.

## Not connected yet
The screens for attendance, tasks, fees, broadcast, chat, the tutor and the feed still use the in-page demo data. The API for the first four is ready and tested but not wired into the screens. Face and fingerprint checks are still only in the page. Real deployment also needs HTTPS and a real database host.

## Turn on the AI tutor (Groq)
1. Make a free key at console.groq.com. Never paste it into chat, code or GitHub.
2. In the `backend` folder, copy `.env.example` to a new file named `.env`, and put your key after `GROQ_API_KEY=`.
3. Restart `uvicorn app:app --reload`. In the app, open Tutor, pick a topic, and tap Explain it.

The page never sees the key. The server checks that the subject and topic belong to the student's own course, answers from the syllabus only, caches repeat answers, and allows 20 questions per student per 10 minutes. Change the model with `EDUSYNC_GROQ_MODEL` in `.env` if Groq retires the default.
