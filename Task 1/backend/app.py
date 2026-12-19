#!/usr/bin/env python3
"""BDM Beat Backend — Vercel-ready FastAPI + Neon PostgreSQL (with SQLite fallback)."""
from contextlib import contextmanager
import datetime as dt
import json
import os
from pathlib import Path
import random
import sqlite3
import sys
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
import psycopg
from psycopg.rows import dict_row

import core

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

DATA_DIR = str(ROOT / "data")
DB_URL = os.getenv("DATABASE_URL", "").strip()
SQLITE_PATH = os.getenv("BEAT_DB", str(ROOT / "beat.db"))
PER_DAY = int(os.getenv("VISITS_PER_DAY", "8"))
SEED_DEMO = os.getenv("SEED_DEMO", "1").strip().lower() in ("1", "true", "yes")
CORS_ORIGINS = [
    o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()
]

with open(ROOT / "checklists.json", encoding="utf-8") as fh:
    CHECKLISTS = json.load(fh)

D = core.load(DATA_DIR)
BDM = {b["code"]: b for b in D["bdms"]}
OUT = D["outlets"]

PG_SCHEMA = """
CREATE TABLE IF NOT EXISTS visits (
    client_id TEXT PRIMARY KEY,
    outlet_code TEXT,
    bdm_code TEXT,
    started_at TEXT,
    ended_at TEXT,
    minutes DOUBLE PRECISION,
    lat DOUBLE PRECISION,
    lng DOUBLE PRECISION,
    acc DOUBLE PRECISION,
    dist_m DOUBLE PRECISION,
    owner_ok INTEGER,
    verification TEXT,
    flags TEXT,
    checklist TEXT,
    blocker TEXT,
    action TEXT,
    collected DOUBLE PRECISION,
    order_value DOUBLE PRECISION,
    next_visit TEXT,
    notes TEXT,
    source TEXT DEFAULT 'app',
    received_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_v_outlet ON visits (outlet_code);
CREATE INDEX IF NOT EXISTS ix_v_started ON visits (started_at);

CREATE TABLE IF NOT EXISTS beats (
    bdm_code TEXT,
    week TEXT,
    plan TEXT,
    PRIMARY KEY (bdm_code, week)
);

CREATE TABLE IF NOT EXISTS learned_geo (
    outlet_code TEXT PRIMARY KEY,
    lat DOUBLE PRECISION,
    lng DOUBLE PRECISION,
    bdm_code TEXT,
    at TEXT
);
"""

SQLITE_SCHEMA = PG_SCHEMA.replace("DOUBLE PRECISION", "REAL")

_DB_READY = False


def use_postgres() -> bool:
    return bool(DB_URL)


@contextmanager
def get_conn():
    if use_postgres():
        conn = psycopg.connect(DB_URL, row_factory=dict_row, connect_timeout=10)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        conn = sqlite3.connect(SQLITE_PATH)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _q(sql: str) -> str:
    """Convert %s placeholders to ? when running against SQLite."""
    return sql if use_postgres() else sql.replace("%s", "?")


def fetch_all(conn, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    if use_postgres():
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return list(cur.fetchall())
    return [dict(r) for r in conn.execute(_q(sql), params).fetchall()]


def fetch_one(conn, sql: str, params: tuple = ()) -> dict[str, Any] | None:
    if use_postgres():
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()
    row = conn.execute(_q(sql), params).fetchone()
    return dict(row) if row else None


def execute(conn, sql: str, params: tuple = ()) -> None:
    if use_postgres():
        with conn.cursor() as cur:
            cur.execute(sql, params)
    else:
        conn.execute(_q(sql), params)


def init_db(force: bool = False) -> None:
    global _DB_READY
    if _DB_READY and not force:
        return
    with get_conn() as conn:
        if use_postgres():
            with conn.cursor() as cur:
                cur.execute(PG_SCHEMA)
        else:
            conn.executescript(SQLITE_SCHEMA)
    _DB_READY = True
    if SEED_DEMO:
        demo_seed()


def week_key(d=None) -> str:
    d = d or dt.date.today()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def monday_iso() -> str:
    t = dt.date.today()
    return (t - dt.timedelta(days=t.weekday())).isoformat()


def view(o, learned):
    o = dict(o)
    if o["lat"] is None and o["code"] in learned:
        o["lat"], o["lng"] = learned[o["code"]]
        o["geo_learned"] = True
    return o


def learned_map(conn) -> dict[str, tuple[float, float]]:
    rows = fetch_all(conn, "SELECT outlet_code, lat, lng FROM learned_geo")
    return {r["outlet_code"]: (r["lat"], r["lng"]) for r in rows}


def last_visits(conn) -> dict[str, dict[str, Any]]:
    out = {}
    rows = fetch_all(
        conn,
        "SELECT outlet_code, started_at, blocker, action FROM visits ORDER BY started_at",
    )
    for r in rows:
        out[r["outlet_code"]] = dict(
            date=r["started_at"][:10], blocker=r["blocker"], action=r["action"]
        )
    return out


def days_since(date_str: str, today=None) -> int:
    today = today or dt.date.today()
    return (today - dt.date.fromisoformat(date_str)).days


def public_outlet(o, c_last, with_brief=True):
    lv = c_last.get(o["code"])
    r = dict(
        code=o["code"],
        name=o["name"],
        type=o["type"],
        town=o["town"],
        owner=o["owner"],
        has_phone=bool(o["phone"]),
        credit_days=o["credit_days"],
        lat=o["lat"],
        lng=o["lng"],
        segment=o["segment"],
        series=o["series"],
        units=o["units"],
        change_pct=o["change_pct"],
        avg_billed=round(o["avg_billed"]),
        months_since=o["months_since"],
        neighbours=[{"code": n, "name": OUT[n]["name"]} for n in o["neighbours"]],
        last_visit=lv,
        headline=core.brief(o, D["months"], lv)[0],
    )
    if with_brief:
        r["brief"] = core.brief(o, D["months"], lv)
    return r


def get_beat(bdm_code: str, regenerate: bool = False):
    if bdm_code not in BDM:
        raise KeyError(bdm_code)
    wk = week_key()
    with get_conn() as conn:
        row = (
            None
            if regenerate
            else fetch_one(
                conn,
                "SELECT plan FROM beats WHERE bdm_code = %s AND week = %s",
                (bdm_code, wk),
            )
        )
        learned = learned_map(conn)
        lv = last_visits(conn)
        if row:
            plan = json.loads(row["plan"])
        else:
            terr = BDM[bdm_code]["territory"]
            cands = [view(o, learned) for o in OUT.values() if o["territory"] == terr]
            lds = {k: days_since(v["date"]) for k, v in lv.items()}
            plan = core.plan_week(cands, lds, per_day=PER_DAY)
            execute(
                conn,
                """
                INSERT INTO beats (bdm_code, week, plan)
                VALUES (%s, %s, %s)
                ON CONFLICT (bdm_code, week) DO UPDATE SET plan = EXCLUDED.plan
                """,
                (bdm_code, wk, json.dumps(plan)),
            )
        done_rows = fetch_all(
            conn,
            "SELECT outlet_code FROM visits WHERE bdm_code = %s AND started_at >= %s",
            (bdm_code, monday_iso()),
        )
        done = {r["outlet_code"] for r in done_rows}

    days = []
    for day in plan:
        items = []
        for code, why in day:
            o = public_outlet(view(OUT[code], learned), lv, with_brief=False)
            o.update(why=why, done=code in done)
            items.append(o)
        days.append(items)
    return dict(week=wk, asof=D["asof"], bdm=BDM[bdm_code], days=days, per_day=PER_DAY)


def _prepare_visit_row(p: dict[str, Any], learned: dict[str, tuple[float, float]]):
    for k in ("client_id", "outlet_code", "bdm_code", "started_at", "ended_at"):
        if not p.get(k):
            raise ValueError(f"missing {k}")
    if p["outlet_code"] not in OUT or p["bdm_code"] not in BDM:
        raise ValueError("unknown outlet or BDM")

    o = OUT[p["outlet_code"]]
    ov = view(o, learned)
    flags = []
    t0 = dt.datetime.fromisoformat(p["started_at"].replace("Z", "+00:00"))
    t1 = dt.datetime.fromisoformat(p["ended_at"].replace("Z", "+00:00"))
    minutes = max((t1 - t0).total_seconds() / 60, 0)

    lat, lng, acc = p.get("lat"), p.get("lng"), p.get("acc")
    dist = None
    if lat is not None and ov["lat"] is not None:
        dist = core.haversine(lat, lng, ov["lat"], ov["lng"])
    phone = o["phone"]
    owner_ok = bool(phone and str(p.get("owner_code", "")).strip() == phone[-4:])
    ambiguous = bool(o["neighbours"])

    if lat is None:
        flags.append("no_gps")
    elif ov["lat"] is None:
        flags.append("outlet_has_no_location")
    elif dist > max(150, (acc or 0)):
        flags.append("far_from_outlet")
    if ambiguous and not owner_ok:
        flags.append("shared_wall_unconfirmed")
    if minutes < 5:
        flags.append("very_short_visit")
    if o["territory"] != BDM[p["bdm_code"]]["territory"]:
        flags.append("outside_territory")

    gps_ok = (
        "no_gps" not in flags
        and "far_from_outlet" not in flags
        and "outlet_has_no_location" not in flags
    )
    if owner_ok and (lat is not None):
        ver = "verified"
    elif gps_ok and not ambiguous:
        ver = "verified"
    else:
        ver = "unverified"

    learned_update = None
    if owner_ok and lat is not None and ov["lat"] is None:
        learned_update = (o["code"], lat, lng, p["bdm_code"], p["started_at"])
        learned[o["code"]] = (lat, lng)

    cl = p.get("checklist") or {}
    now_utc = dt.datetime.now(dt.timezone.utc).isoformat()
    visit_tuple = (
        p["client_id"],
        o["code"],
        p["bdm_code"],
        p["started_at"],
        p["ended_at"],
        round(minutes, 1),
        lat,
        lng,
        acc,
        None if dist is None else round(dist),
        int(owner_ok),
        ver,
        ",".join(flags),
        json.dumps(cl),
        p.get("blocker"),
        (p.get("action") or "").strip() or None,
        float(p.get("collected") or 0),
        float(p.get("order_value") or 0),
        p.get("next_visit"),
        (p.get("notes") or "").strip(),
        p.get("source", "app"),
        now_utc,
    )
    result = dict(
        ok=True,
        verification=ver,
        flags=flags,
        distance_m=None if dist is None else round(dist),
    )
    return visit_tuple, learned_update, result


VISIT_INSERT_SQL = """
INSERT INTO visits (
    client_id, outlet_code, bdm_code, started_at, ended_at, minutes,
    lat, lng, acc, dist_m, owner_ok, verification, flags, checklist,
    blocker, action, collected, order_value, next_visit, notes, source, received_at
)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
ON CONFLICT (client_id) DO NOTHING
"""

LEARNED_UPSERT_SQL = """
INSERT INTO learned_geo (outlet_code, lat, lng, bdm_code, at)
VALUES (%s, %s, %s, %s, %s)
ON CONFLICT (outlet_code) DO UPDATE
SET lat = EXCLUDED.lat, lng = EXCLUDED.lng, bdm_code = EXCLUDED.bdm_code, at = EXCLUDED.at
"""


def save_visit(p: dict[str, Any]):
    with get_conn() as conn:
        learned = learned_map(conn)
        visit_tuple, learned_update, result = _prepare_visit_row(p, learned)
        if learned_update:
            execute(conn, LEARNED_UPSERT_SQL, learned_update)
        execute(conn, VISIT_INSERT_SQL, visit_tuple)
        return result


def manager_summary(days: int = 7):
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    with get_conn() as conn:
        rows = fetch_all(
            conn,
            "SELECT * FROM visits WHERE started_at >= %s ORDER BY started_at DESC",
            (since,),
        )
        lv = last_visits(conn)
        plan_rows = fetch_all(conn, "SELECT bdm_code, plan FROM beats WHERE week = %s", (week_key(),))
        plans = {r["bdm_code"]: json.loads(r["plan"]) for r in plan_rows}
        mon = monday_iso()
        wk_done: dict[str, set[str]] = {}
        for r in fetch_all(conn, "SELECT bdm_code, outlet_code FROM visits WHERE started_at >= %s", (mon,)):
            wk_done.setdefault(r["bdm_code"], set()).add(r["outlet_code"])

    out = []
    for b in D["bdms"]:
        mine = [r for r in rows if r["bdm_code"] == b["code"]]
        terr = [o for o in OUT.values() if o["territory"] == b["territory"]]
        seg = lambda s: [o for o in terr if o["segment"] == s]
        at_risk = seg("quiet") + seg("slipping")
        untouched = [
            o
            for o in at_risk
            if o["code"] not in lv or days_since(lv[o["code"]]["date"]) > 30
        ]
        planned = {code for day in plans.get(b["code"], []) for code, _ in day}
        cl_pct = []
        for r in mine:
            cl = json.loads(r["checklist"] or "{}")
            if cl:
                cl_pct.append(
                    sum(1 for v in cl.values() if v.get("status") == "done") / len(cl)
                )
        blockers: dict[str, int] = {}
        for r in mine:
            if r["blocker"]:
                blockers[r["blocker"]] = blockers.get(r["blocker"], 0) + 1
        out.append(
            dict(
                code=b["code"],
                name=b["name"],
                territory=b["territory"],
                outlets=len(terr),
                visits=len(mine),
                verified=sum(1 for r in mine if r["verification"] == "verified"),
                avg_minutes=round(sum(r["minutes"] for r in mine) / len(mine), 1)
                if mine
                else None,
                checklist_pct=round(100 * sum(cl_pct) / len(cl_pct)) if cl_pct else None,
                collected=sum(r["collected"] or 0 for r in mine),
                orders=sum(r["order_value"] or 0 for r in mine),
                plan_done=len(planned & wk_done.get(b["code"], set())),
                plan_total=len(planned),
                quiet=len(seg("quiet")),
                slipping=len(seg("slipping")),
                lapsed=len(seg("lapsed")),
                monthly_value_at_risk=round(sum(o["avg_billed"] for o in at_risk)),
                at_risk_untouched=len(untouched),
                top_blockers=sorted(blockers.items(), key=lambda x: -x[1])[:3],
            )
        )

    flagged = [
        dict(r, outlet=OUT[r["outlet_code"]]["name"], bdm=BDM[r["bdm_code"]]["name"])
        for r in rows
        if r["flags"]
    ][:40]
    for r in flagged:
        r.pop("checklist", None)

    return dict(
        days=days,
        asof=D["asof"],
        bdms=out,
        flagged=flagged,
        demo=any(r["source"] == "demo" for r in rows),
        total_visits=len(rows),
    )


def demo_seed() -> int:
    """Batch-seed synthetic visits in one DB round-trip so Vercel cold starts stay fast."""
    rnd = random.Random(7)
    with get_conn() as conn:
        existing = fetch_one(conn, "SELECT COUNT(*) AS cnt FROM visits WHERE source = 'demo'")
        if existing and existing["cnt"] > 0:
            return 0
        learned = learned_map(conn)
        visit_rows = []
        learned_rows = []
        for b in D["bdms"]:
            outlets = [o for o in OUT.values() if o["territory"] == b["territory"]]
            outlets.sort(key=lambda o: -o["avg_billed"])
            diligence = rnd.choice([0.9, 0.8, 0.6, 0.35])
            for back in range(1, 12):
                day = dt.date.today() - dt.timedelta(days=back)
                if day.weekday() > 4:
                    continue
                for k in range(int(8 * diligence)):
                    o = rnd.choice(outlets[:60] if rnd.random() < 0.5 else outlets)
                    start = dt.datetime.combine(day, dt.time(9 + k, rnd.randint(0, 40)))
                    mins = max(2, rnd.gauss(22 if diligence > 0.5 else 6, 6))
                    good = rnd.random() < diligence
                    lat = (
                        (o["lat"] + rnd.gauss(0, 0.0003))
                        if (good and o["lat"])
                        else (o["lat"] + 0.02 if o["lat"] else None)
                    )
                    lng = o["lng"] if o["lng"] else None
                    cl = {
                        i["id"]: {"status": "done" if (good and rnd.random() < 0.9) else "skip"}
                        for i in CHECKLISTS["types"][o["type"]]
                    }
                    try:
                        v_tuple, l_upd, _ = _prepare_visit_row(
                            dict(
                                client_id=f"demo-{b['code']}-{day}-{k}",
                                outlet_code=o["code"],
                                bdm_code=b["code"],
                                started_at=start.isoformat(),
                                ended_at=(start + dt.timedelta(minutes=mins)).isoformat(),
                                lat=lat,
                                lng=lng,
                                acc=15,
                                checklist=cl,
                                owner_code=(
                                    o["phone"][-4:]
                                    if o["phone"] and good and rnd.random() < 0.7
                                    else ""
                                ),
                                blocker=rnd.choice(CHECKLISTS["reasons"]) if good else None,
                                action=rnd.choice(
                                    [
                                        "Share festive scheme",
                                        "Priority stock next week",
                                        "Revisit with price list",
                                    ]
                                )
                                if good
                                else None,
                                collected=rnd.choice([0, 0, 50000, 120000]) if good else 0,
                                order_value=rnd.choice([0, 0, 186000, 372000, 558000])
                                if good
                                else 0,
                                source="demo",
                            ),
                            learned,
                        )
                        visit_rows.append(v_tuple)
                        if l_upd:
                            learned_rows.append(l_upd)
                    except Exception as exc:
                        print("demo skip", exc, file=sys.stderr)

        if use_postgres():
            with conn.cursor() as cur:
                if learned_rows:
                    cur.executemany(LEARNED_UPSERT_SQL, learned_rows)
                if visit_rows:
                    cur.executemany(VISIT_INSERT_SQL, visit_rows)
        else:
            if learned_rows:
                conn.executemany(_q(LEARNED_UPSERT_SQL), learned_rows)
            if visit_rows:
                conn.executemany(_q(VISIT_INSERT_SQL), visit_rows)
        return len(visit_rows)


# ==============================================================================
# FastAPI App & Routes (Vercel Serverless Compatible)
# ==============================================================================

app = FastAPI(title="BDM Beat API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def require_db():
    try:
        init_db()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database error: {exc}") from exc


@app.get("/")
def api_root():
    return {
        "service": "BDM Beat Backend API",
        "docs": "/docs",
        "health": "/api/health",
        "asof": D["asof"],
        "bdms": len(D["bdms"]),
        "outlets": len(OUT),
    }


@app.get("/api/health", dependencies=[Depends(require_db)])
def api_health():
    with get_conn() as conn:
        cnt = fetch_one(conn, "SELECT COUNT(*) AS visits FROM visits")
    return {
        "status": "ok",
        "database": "neon-postgresql" if use_postgres() else "sqlite",
        "visits": cnt["visits"] if cnt else 0,
        "asof": D["asof"],
    }


@app.get("/api/config")
def api_config():
    return dict(
        checklists=CHECKLISTS,
        asof=D["asof"],
        months=D["months"],
        bdms=[
            dict(code=b["code"], name=b["name"], territory=b["territory"])
            for b in D["bdms"]
        ],
    )


@app.get("/api/beat", dependencies=[Depends(require_db)])
def api_beat(bdm: str = Query(...), regenerate: str = Query(default="0")):
    try:
        return get_beat(bdm, regenerate=regenerate == "1")
    except KeyError:
        raise HTTPException(status_code=404, detail="BDM not found")


@app.get("/api/outlets", dependencies=[Depends(require_db)])
def api_outlets(bdm: str = Query(...)):
    if bdm not in BDM:
        raise HTTPException(status_code=404, detail="BDM not found")
    terr = BDM[bdm]["territory"]
    with get_conn() as conn:
        learned, lv = learned_map(conn), last_visits(conn)
    return [
        public_outlet(view(o, learned), lv, with_brief=False)
        for o in OUT.values()
        if o["territory"] == terr
    ]


@app.get("/api/outlet", dependencies=[Depends(require_db)])
def api_outlet(code: str = Query(...)):
    if code not in OUT:
        raise HTTPException(status_code=404, detail="Outlet not found")
    with get_conn() as conn:
        learned, lv = learned_map(conn), last_visits(conn)
    return public_outlet(view(OUT[code], learned), lv)


@app.get("/api/manager", dependencies=[Depends(require_db)])
def api_manager(days: int = Query(default=7, ge=1, le=365)):
    return manager_summary(days)


@app.post("/api/visits", dependencies=[Depends(require_db)])
def api_save_visit(payload: dict[str, Any]):
    try:
        return save_visit(payload)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/demo-seed", dependencies=[Depends(require_db)])
def api_demo_seed():
    added = demo_seed()
    return {"ok": True, "inserted": added}
