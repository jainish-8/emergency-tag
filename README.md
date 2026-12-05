# Emergency QR Card — Version 1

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
.venv\Scripts\python -m ruff check .
```

### 4. Run the Owner Dashboard (`web/`)
```bash
cd web
npm install
npm run dev
```
Open `http://localhost:5173` (Vite proxies `/api`, `/t`, `/a`, `/health` to `http://localhost:8000`).

## Production Secrets Policy

In `production` and `staging` environments, `SECRET_KEY`, `HASH_SALT`, and `DATA_ENCRYPTION_KEY` **must** all be set to unique, randomly generated secrets (dev defaults are rejected on startup).

**Never rotate `SECRET_KEY` or `HASH_SALT` after deployment:**
- `SECRET_KEY` deterministically derives QR tag tokens (`derive_token(tag_id, version)`). Rotating it invalidates every already-printed physical sticker.
- `HASH_SALT` is used for keyed HMAC-SHA256 lookups (`tags.token_hash`, `sessions.token_hash`, `auth_challenges`, `ip_hash`). Rotating it invalidates all stored tokens and active sessions.
