BACKEND:
BDM BEAT - BACKEND (FastAPI + Neon PostgreSQL / Vercel)

Overview
--------
Backend API for BDM Beat, built for the Forward Deployed Engineer (FDE) build task (Apple iPhone distribution across ~820 retail outlets and 12 BDMs in Tamil Nadu).

The system is designed for the BDM first: it converts raw outlet and billing CSVs into a prioritized weekly beat plan, per-shop talking points, and a short outlet-type checklist (maximum 5 items). Visit proof and the manager summary are generated automatically from the same visit records so reps never fill out a second report.

Tech Stack
----------
- Framework: FastAPI (app.py) exposed via Vercel serverless entrypoint (api/index.py)
- Database: Neon PostgreSQL (psycopg[binary]) for production on Vercel, with automatic local SQLite (beat.db) fallback when DATABASE_URL is not set
- Core Engine: Pure-Python data cleaning, outlet health classification, and geographic beat planner (core.py)
- Configurable Checklists: checklists.json (editable without code changes; max 5 items per outlet type)

How It Solves the Problem
-------------------------
1. Data Cleaning and Outlet Health (core.py)
   - The raw Status column contradicts 6-month billing history on hundreds of outlets and is blank on many others. Health is derived directly from billing-monthly.csv instead:
     growing, steady, returning, slipping, quiet (stopped 1-2 months ago), lapsed (3+ months), and inactive (zero billing in 6 months).
   - Normalizes 19 town spelling variants (Madras, Mdu, CBE, Nellai, Trichy, Tiruppur, etc.) into the 12 BDM territories, parses 4 date formats, cleans Indian phone numbers (+91, 91, leading 0, blanks), standardizes credit terms (COD, 0, 30 days), handles unnamed shops, and ignores zero-value billing rows.
   - Uses the latest month in the billing dataset (2026-07) as the reference date rather than the server clock.

2. Weekly Beat Planner (core.py + GET /api/beat)
   - Ranks outlets by money at stake x segment urgency x days since last visit.
   - Groups the top weekly shops into 5 daily area clusters (default 8 visits/day) and orders each day with a nearest-neighbour route.

3. Visit Proof and Shared-Wall Handling (POST /api/visits)
   - Records GPS distance (haversine), accuracy, and visit duration, flagging no_gps, far_from_outlet (> 150 m), very_short_visit (< 5 min), and outside_territory.
   - Detects shared-wall neighbours within 60 m. Because GPS alone cannot separate adjacent shops (e.g., in Madurai), those visits require an owner confirmation code (last 4 digits of the owner's phone) to be verified.
   - Shops missing coordinates learn their lat/lng on their first owner-code-confirmed visit (learned_geo table).
   - Deduplicates retried offline visit submissions by client_id.

API Endpoints
-------------
- GET  /                    - Service metadata and counts
- GET  /api/health          - Live database connectivity and visit count
- GET  /api/config          - BDMs, billing months, and outlet-type checklists
- GET  /api/beat?bdm=BDM001 - Weekly 5-day beat plan (add &regenerate=1 to rebuild)
- GET  /api/outlets?bdm=... - All outlets in a BDM's territory
- GET  /api/outlet?code=... - Single outlet profile, 6-month series, neighbours, and brief
- GET  /api/manager?days=7  - Per-BDM KPIs, at-risk value untouched >30d, blockers, and flagged visits
- POST /api/visits          - Save or sync a visit (idempotent by client_id)
- POST /api/demo-seed       - Seed synthetic demo visits (marked source='demo')

Run Locally (Python 3.9+)
-------------------------
macOS / Linux:
  cd backend
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -r requirements.txt
  uvicorn api.index:app --reload --port 8000

Windows (PowerShell):
  cd backend
  python -m venv .venv
  .venv\Scripts\pip install -r requirements.txt
  .venv\Scripts\uvicorn api.index:app --reload --port 8000

Notes:
- Runs immediately on local SQLite (beat.db) with demo data if DATABASE_URL is not set.
- To use Neon PostgreSQL locally, copy .env.example to .env and set DATABASE_URL.
- API docs: http://localhost:8000/docs
- Unit tests: python3 -m unittest discover -s tests

Deploy to Vercel
----------------
1. Import the repository in Vercel and set Root Directory to: backend
2. Add Environment Variables in Project Settings -> Environment Variables:
   - DATABASE_URL = your Neon PostgreSQL pooler connection string
   - CORS_ORIGINS = * (or your Netlify frontend URL)
   - SEED_DEMO = 1 (auto-seeds demo visits on an empty DB; set 0 for a clean start)
3. Deploy. vercel.json routes all traffic to api/index.py and bundles data/ and checklists.json.

Assumptions
-----------
1. visit-log.csv was not present in the data folder, so old logs are not pre-imported; the visits table is ready from day one and synthetic visits are seeded when SEED_DEMO=1 (marked source='demo').
2. Each BDM covers exactly one territory (1:1 match between bdms.csv and normalized outlet towns).
3. Eight visits per day (VISITS_PER_DAY=8, 40/week) is an initial field-capacity estimate and is configurable via environment variable.
4. No receivables/aging data was supplied, so collections capture amount collected rather than percentage of overdue balance.
5. Segment urgency weights (quiet 1.0, slipping 0.8, lapsed 0.45, steady 0.25) are initial heuristics in core.py.
6. Briefs compare the latest month against the previous 3-month average because many shops order every other month.

What Was Left Out
-----------------
- Authentication and role-based access control (BDMs pick their name; manager endpoints are open).
- Historical visit-log.csv import and trust audit.
- Manual beat editing (swapping or reordering shops in a day's plan).
- Hard anti-spoofing guarantees (GPS can be mocked and an owner code can be requested by phone; this raises the cost of faking visits and surfaces anomalies rather than making fraud impossible).
- Receivables integration, photo uploads, and live ERP sync.

What I Would Do Next
--------------------
1. Import visit-log.csv and measure how often existing logs contradict GPS coordinates, billing trends, and shared-wall clusters.
2. Add phone-OTP BDM login and manager RBAC.
3. Track whether quiet/slipping outlets resume billing within 30 days after a verified visit and tune beat-planner weights on actual outcomes.
4. Connect receivables and ERP billing so shop briefs display exact overdue amounts and live stock availability.
5. Shadow two BDMs in the field to refine checklists.json and realistic daily visit counts.






FRONTEND :
BDM BEAT - FRONTEND (Mobile BDM App + Manager View / Netlify)

Overview
--------
Zero-build, mobile-first web frontend for BDM Beat, built for the Forward Deployed Engineer (FDE) build task (Apple iPhone retail distribution across Tamil Nadu).

Designed for the BDM on the road first, with a Manager Dashboard built from the exact same visit records so field reps never fill out a second form.

Screens and Features
--------------------
1. BDM Mobile App (/ - index.html, app.js)
   - Weekly Beat (Mon-Fri): Shows 8 prioritized shops per day grouped by area, with a short reason why each shop matters today and a daily/weekly completion counter.
   - All Shops Explorer (#/all): Search by shop name, owner, or code and filter by billing health (Went quiet, Slipping, Lapsed, Growing, Steady, No billing 6m) to visit any unscheduled shop.
   - Pre-Visit Shop Brief (#/outlet/:code):
     * 6-month billing bar chart and latest month value.
     * Short "Before you go in" talking points (vs 3-month average, credit terms, last promised action).
     * Shared-wall warning banner when another outlet is within 60 m.
     * Google Maps directions link and call-owner action.
   - Guided Visit Checklist (#/visit/:code):
     * Maximum 5 items per outlet type (General Trade, Premium Reseller, Mobile Specialist, Multi-Yard).
     * Quick Done / Skipped buttons, blocker dropdown, agreed action, collection and next-order inputs, and optional next-visit date and notes.
     * Live visit timer and browser GPS capture showing distance from the shop (flags if > 150 m).
     * Prompts for owner confirmation code (last 4 digits of owner's phone) only for shared-wall or unmapped outlets.
   - Offline Visit Queue: Completed visits are stored in localStorage first and automatically synced to POST /api/visits when network signal returns.

2. Manager Dashboard (/manager - manager.html)
   - Built directly from the same visit records with no separate reporting form.
   - Per-BDM table: visits logged, verified %, average minutes, checklist completion %, beat coverage, collections, orders booked, at-risk shops (quiet + slipping with monthly value at stake), at-risk shops untouched in 30+ days, and top blockers heard.
   - Flagged Visits table ("Visits that need a look"): surfaces short visits, GPS mismatches, missing GPS, and unconfirmed shared-wall visits.
   - Displays a clear DEMO DATA banner whenever synthetic visits are present.

Connecting Frontend to Backend (config.js)
------------------------------------------
- Local development: config.js automatically points to http://localhost:8000 when running on localhost or 127.0.0.1.
- Production (Netlify + Vercel): Choose either option:
  Option A (Recommended): Open frontend/config.js and set:
    const PRODUCTION_API_URL = "https://your-backend.vercel.app";
  Option B (Netlify Reverse Proxy): Leave PRODUCTION_API_URL empty in config.js, uncomment the /api/* redirect block in netlify.toml, and replace YOUR-BACKEND.vercel.app with your Vercel backend URL.

Run Locally
-----------
Start the backend on port 8000 first, then serve the frontend folder:

macOS / Linux:
  cd frontend
  python3 -m http.server 3000

Windows (PowerShell):
  cd frontend
  python -m http.server 3000

Open in browser:
- BDM App: http://localhost:3000
- Manager View: http://localhost:3000/manager.html

Note: Mobile browsers require HTTPS (or localhost) for GPS geolocation. Deploying to Netlify automatically provides HTTPS for real phone testing.

Deploy to Netlify
-----------------
- GitHub Import: Connect the repo in Netlify, set Base directory (or Publish directory) to frontend, leave Build command blank, and click Deploy.
- Drag and Drop: Set PRODUCTION_API_URL in config.js, then drag the frontend folder into Netlify Drop (https://app.netlify.com/drop).
- Clean /manager routing is pre-configured in both netlify.toml and _redirects.

Assumptions
-----------
1. No login screen in the prototype: BDMs select their name once (saved in localStorage) so reviewers can test any of the 12 territories immediately.
2. Phone-first, low-bandwidth design: Vanilla HTML/CSS/JS (~15 KB total, no build step or heavy JS framework) loads quickly on 3G/4G field phones.
3. Owner phone privacy: Raw owner phone numbers are not displayed on screen; only the last 4 digits are requested at check-in for shared-wall or unmapped shops.
4. Offline-first writes, online reads: Visit submissions queue reliably offline in localStorage, while weekly beats and briefs assume initial load while online.

What Was Left Out
-----------------
- Full PWA install and Service Worker caching for 100% offline day-long browsing of briefs.
- Interactive embedded map view (currently links out to Google Maps for directions).
- Photo capture / display-audit uploads and push reminders.
- Manager date-range selector and CSV export (currently fixed to last 7 days in UI, though backend supports ?days=N).
- Role-based authentication separating BDM and manager views.

What I Would Do Next
--------------------
1. Add a Service Worker and PWA manifest so BDMs can install the app on Android home screens and read cached shop briefs offline.
2. Field-test on real phones with two BDMs (especially around Madurai shared-wall outlets) to measure tap count, indoor GPS accuracy, and checklist friction.
3. Add manager date-range filters (7 / 30 / 90 days), territory drill-downs, and visit-note search.
4. Add lightweight beat adjustments (mark a shop closed today / move to tomorrow) without regenerating the full week.
5. Enable one-tap dialer links (tel:) once proper BDM authentication is in place.
