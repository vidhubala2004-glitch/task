# BDM Beat — Backend (Vercel + Neon PostgreSQL)

FastAPI backend for **BDM Beat**, configured for **Vercel Serverless** and **Neon PostgreSQL**.

## Deploy to Vercel
1. Import the `backend` directory in Vercel (or set **Root Directory** to `backend` if deploying from a monorepo).
2. Add Environment Variables in **Vercel → Project Settings → Environment Variables**:
   - `DATABASE_URL`: your Neon PostgreSQL connection string
   - `CORS_ORIGINS`: `*` (or your Netlify URL, e.g. `https://your-site.netlify.app`)
   - `SEED_DEMO`: `1` (auto-seeds sample visits on an empty DB; set `0` for clean start)
3. Deploy — Vercel routes all endpoints via `vercel.json` to `api/index.py`.

## Run Locally
```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\uvicorn api.index:app --reload --port 8000
```

## Endpoints
- `GET /api/health` — Database status
- `GET /api/config` — BDMs, checklists, billing months
- `GET /api/beat?bdm=BDM001` — Weekly beat plan
- `GET /api/outlets?bdm=BDM001` — All outlets in territory
- `GET /api/outlet?code=OA0001` — Outlet brief & 6-month chart
- `GET /api/manager?days=7` — Manager summary & flagged visits
- `POST /api/visits` — Save/sync visit
- `POST /api/demo-seed` — Seed demo visits
