# Emergency QR Card (ResQ Tag) — Version 1

A fast, privacy-first emergency QR card and family alert system built with **FastAPI**, **PostgreSQL**, and **React (Vite + Tailwind)**.

## Local Setup

### 1. Start PostgreSQL (Docker Compose)
```bash
docker compose -f infra/docker-compose.yml up -d postgres
```

### 2. Run the Backend
```bash
cd backend
cp .env.example .env
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:app --reload
```

### 3. Run Tests & Lint
```bash
cd backend
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ruff check app tests
```
