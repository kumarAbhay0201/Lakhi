# Lakhi

Monorepo foundation for a Next.js frontend and a FastAPI backend.

## Repository layout

```text
.
├── api/                 # Vercel Python entrypoint
├── backend/
│   ├── app/             # FastAPI application package
│   ├── migrations/      # SQL schema migrations for Neon Postgres
│   ├── tests/
│   ├── requirements.txt
│   └── pyproject.toml
├── frontend/            # Next.js application
├── research/            # Design notes and research (DB design, video pipeline plan)
├── .env.example
├── package.json         # Root workspace scripts
└── vercel.json          # Backend Vercel routing
```

## Local setup

### Prerequisites

- Node.js 20+
- npm 10+
- Python 3.11+

### Backend

Create and activate the virtual environment from the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r backend\requirements.txt
```

Copy `.env.example` to `.env` and adjust values as needed. Start FastAPI:

```powershell
python -m uvicorn backend.app.main:app --reload --port 8000
```

The API is available at `http://localhost:8000`; OpenAPI documentation is at
`http://localhost:8000/docs`.

### Video validation

The `POST /api/v1/videos/validate` endpoint accepts one `multipart/form-data`
field named `file`. It requires an FFmpeg installation that includes the
`ffprobe` executable. On Windows, install FFmpeg from a trusted distribution,
add its `bin` directory to `PATH`, or set `FFPROBE_PATH` to the full executable
path. A Python package alone does not install FFprobe.

Uploads are limited to 500 MiB and videos to 180 seconds by default. These
limits, the FFprobe timeout, concurrency limit, and executable path can be
changed with the `VIDEO_MAX_UPLOAD_SIZE_BYTES`,
`VIDEO_MAX_DURATION_SECONDS`, `VIDEO_PROBE_TIMEOUT_SECONDS`,
`VIDEO_UPLOAD_CONCURRENCY`, and `FFPROBE_PATH` settings.

### Frontend

```powershell
npm install
npm run dev
```

The frontend is available at `http://localhost:3000`.

### Neon database, Google authentication and waiting list

The app uses a single Neon project for Postgres, authentication and (later) file
storage. The schema lives in `backend/migrations/` and is described in
`research/DB-understadning.md`.

1. Apply `backend/migrations/0001_init.sql` to your Neon branch (the SQL editor,
   `psql`, or the Neon MCP server). Use a non-production branch first.
2. Neon Console > **Auth**: Google sign-in is available through Neon's shared
   provider for development. For launch, add your own Google OAuth client ID and
   secret there, and add your production domain to the trusted origins
   (`localhost` is pre-approved).
3. Copy `.env.example` to `.env` and set `DATABASE_URL` (the **pooled**
   connection string), `NEON_AUTH_BASE_URL` and `NEXT_PUBLIC_API_URL`.
4. Create `frontend/.env.local` (Next.js reads env files from `frontend/`) with
   `NEON_AUTH_BASE_URL` and `NEON_AUTH_COOKIE_SECRET` (`openssl rand -base64 32`).

How it works: the waiting-list button starts Google sign-in through Neon Auth.
The browser gets a short-lived JWT and calls `POST /api/v1/waiting-list/google`
with `Authorization: Bearer <jwt>`. FastAPI verifies the token against the auth
service's JWKS, confirms the account signed in with Google, upserts the user in
`app_users`, and inserts or finds the `waiting_list` row. Repeated registration
for the same email is idempotent.

The `/auth/callback` route finishes the sign-in, calls the registration endpoint,
and returns to the home page.

Environment variable rules:

- `NEXT_PUBLIC_*` variables are visible to browsers; keep database URLs, storage
  keys and `NEON_AUTH_COOKIE_SECRET` out of them and out of Git.
- `NEON_AUTH_BASE_URL` differs per Neon branch; use the one that matches your
  `DATABASE_URL` branch.
- `NEXT_PUBLIC_API_URL` is `http://localhost:8000` locally and the public
  backend URL in production.

Backend tests: `python -m pytest backend/tests`. Tests that need a database are
skipped unless `TEST_DATABASE_URL` points at a non-production Neon branch with
the migration applied; they always roll back.

## Vercel deployment

This repository uses Vercel Services to deploy the frontend and backend from a
single project. The `frontend` service is public at `/`; the `backend` service
is internal and is not exposed by a public rewrite.

Public routing (`vercel.json`): `/api/v1/waiting-list/*` goes to the backend
service, everything else to the frontend (which owns `/api/auth/*`). Other
backend routes, such as `/api/v1/videos/validate` and `/health`, stay private
until they are deliberately exposed. In production leave `NEXT_PUBLIC_API_URL`
empty so the browser calls the same origin (and every preview calls its own
deployment); locally set it to `http://localhost:8000`.

Set the required environment variables in the Vercel project:

- `APP_ENV=production`
- `BACKEND_CORS_ORIGINS` to the frontend origin when the backend is exposed
- `NEXT_PUBLIC_API_URL`: leave unset in production (same-origin calls)
- `DATABASE_URL` (pooled Neon connection string) and `NEON_AUTH_BASE_URL` for the
  backend; `NEON_AUTH_BASE_URL` and `NEON_AUTH_COOKIE_SECRET` for the frontend,
  all taken from the Neon branch that production uses

The backend service remains organized under `backend/app`, while `api/index.py`
is retained as the thin FastAPI entrypoint for deployments that target the
backend separately.
