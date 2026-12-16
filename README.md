# LedgerLens

AI-assisted financial operations and payment reconciliation platform.

## Project Structure

- `backend/` — Python + FastAPI API (`GET /health`), `pytest` tests, and `ruff` linting
- `frontend/` — Vue 3 + TypeScript + Vite SPA
- `.github/workflows/ci.yml` — Automated CI checks for backend and frontend

## Local Development

### Backend

Requires **Python 3.12+**.

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

API docs will be available at `http://127.0.0.1:8000/docs` and the health endpoint at `http://127.0.0.1:8000/health`.

Run backend checks:

```powershell
cd backend
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\pytest.exe -v
```

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

The frontend dev server runs at `http://localhost:5173`.

Run frontend checks:

```powershell
cd frontend
npm run typecheck
npm run build
```
