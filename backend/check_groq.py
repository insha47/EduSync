"""Lists the AI models your Groq key can use.
Run it from the backend folder:   python check_groq.py
Your key is read from backend/.env and is never printed."""
import os
import sys

import core  # reading core also loads backend/.env

try:
    import httpx
except ImportError:
    sys.exit("httpx is missing. Activate your .venv and run: pip install -r requirements.txt")

key = os.environ.get("GROQ_API_KEY", "").strip()
if not key:
    sys.exit("No GROQ_API_KEY found. Check that backend/.env exists and has GROQ_API_KEY=yourkey on one line.")
try:
    r = httpx.get("https://api.groq.com/openai/v1/models", headers={"Authorization": "Bearer " + key}, timeout=20)
except httpx.HTTPError as e:
    sys.exit("Could not reach Groq (" + type(e).__name__ + "). Check your internet connection.")
if r.status_code != 200:
    sys.exit(f"Groq answered {r.status_code}: " + r.text[:300].replace(key, "***"))
ids = sorted(m["id"] for m in r.json().get("data", []) if m.get("active", True))
chat = [i for i in ids if not any(x in i.lower() for x in ("whisper", "guard", "tts", "embed", "playai", "orpheus"))]
print("Models you can use for the tutor:")
for i in chat:
    print("   ", i)
print("\nCurrent setting:", os.environ.get("EDUSYNC_GROQ_MODEL", "(default) llama-3.3-70b-versatile"))
print("To change it, put this line in backend/.env, then restart the server:")
print("   EDUSYNC_GROQ_MODEL=<one of the names above>")
