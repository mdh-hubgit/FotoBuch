# Fotobuch Studio

Lokale Web-App für druckfertige CEWE-Fotobücher (30 × 30 cm, Hardcover).

## Backend

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/uvicorn backend.app.main:app --reload --port 8000
```

## Frontend

```bash
cd frontend
pnpm install
pnpm dev
```

Im Dev-Modus läuft das Frontend unter http://127.0.0.1:5173 und proxyt `/api` nach
http://127.0.0.1:8000. Für die Produktion `pnpm build` ausführen; FastAPI serviert dann
`frontend/dist`.

## Tests

```bash
.venv/bin/python -m pytest -q backend/tests
cd frontend && pnpm build
```
