"""Data cleaning, outlet health metrics and weekly beat planning. Standard library only."""
import csv, math, os, re, statistics, datetime as dt
from collections import defaultdict

TOWN_TO_TERRITORY = {
    "chennai": "Chennai", "madras": "Chennai",
    "madurai": "Madurai", "mdu": "Madurai",
    "karur": "Karur", "vellore": "Vellore", "erode": "Erode", "salem": "Salem",
    "dindigul": "Dindigul", "tirupur": "Tirupur", "tiruppur": "Tirupur",
    "thanjavur": "Thanjavur", "tanjore": "Thanjavur",
    "coimbatore": "Coimbatore", "cbe": "Coimbatore",
    "trichy": "Trichy", "tiruchirappalli": "Trichy",
    "tirunelveli": "Tirunelveli", "nellai": "Tirunelveli",
}
DATE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%d-%b-%y", "%d-%b-%Y")
NEIGHBOUR_M = 60  # outlets closer than this cannot be told apart by GPS alone


def parse_date(s):
    s = (s or "").strip()
    for f in DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, f).date().isoformat()
        except ValueError:
            pass
    return None


def norm_phone(s):
    d = re.sub(r"\D", "", s or "")
    if len(d) == 12 and d.startswith("91"):
        d = d[2:]
    if len(d) == 11 and d.startswith("0"):
        d = d[1:]
    return d if len(d) == 10 and d[0] in "6789" else None


def norm_credit(s):
    s = (s or "").strip().lower()
    if not s:
        return None
    if s == "cod":
        return 0
    m = re.match(r"(\d+)", s)
    return int(m.group(1)) if m else None


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def haversine(a_lat, a_lng, b_lat, b_lng):
    R = 6371000.0
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lng - a_lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def load(data_dir):
    outlets, audit = {}, defaultdict(int)
    for r in read_csv(os.path.join(data_dir, "outlets.csv")):
        town = (r["Town"] or "").strip().lower()
        terr = TOWN_TO_TERRITORY.get(town)
        if terr is None:
            audit["unknown_town"] += 1
        lat, lng = _f(r["Latitude"]), _f(r["Longitude"])
        if lat is None or lng is None:
            lat = lng = None
            audit["no_coordinates"] += 1
        phone = norm_phone(r["Phone"])
        if phone is None:
            audit["no_valid_phone"] += 1
        name = (r["Outlet Name"] or "").strip() or None
        if name is None:
            audit["missing_name"] += 1
        status = (r["Status"] or "").strip().lower() or None
        if status is None:
            audit["missing_status"] += 1
        outlets[r["Outlet Code"]] = dict(
            code=r["Outlet Code"], name=name or f"Unnamed shop ({r['Outlet Code']})",
            type=r["Type"].strip(), territory=terr, town=r["Town"].strip().title(),
            owner=r["Owner Name"].strip(), phone=phone, onboarded=parse_date(r["Onboarded"]),
            credit_days=norm_credit(r["Credit Days"]), lat=lat, lng=lng, status_raw=status)
    bill = defaultdict(dict)
    units = defaultdict(dict)
    months = set()
    for r in read_csv(os.path.join(data_dir, "billing-monthly.csv")):
        if r["Outlet Code"] not in outlets:
            audit["billing_orphan"] += 1
            continue
        months.add(r["Month"])
        bill[r["Outlet Code"]][r["Month"]] = bill[r["Outlet Code"]].get(r["Month"], 0) + float(r["Value"] or 0)
        units[r["Outlet Code"]][r["Month"]] = units[r["Outlet Code"]].get(r["Month"], 0) + int(float(r["Units"] or 0))
    months = sorted(months)
    bdms = []
    for r in read_csv(os.path.join(data_dir, "bdms.csv")):
        bdms.append(dict(code=r["BDM Code"], name=r["Name"].strip(), territory=r["Territory"].strip().title(),
                         phone=norm_phone(r["Phone"]), joined=r["Joined"]))
    for code, o in outlets.items():
        vals = [bill[code].get(m, 0) for m in months]
        o["series"] = vals
        o["units"] = [units[code].get(m, 0) for m in months]
        o.update(health(vals))
        o["status_mismatch"] = _mismatch(o)
        audit["status_contradicts_billing"] += 1 if o["status_mismatch"] else 0
    link_neighbours(outlets)
    return dict(outlets=outlets, bdms=bdms, months=months, asof=months[-1], audit=dict(audit))


def _mismatch(o):
    s, seg = o["status_raw"], o["segment"]
    billing_now = seg in ("steady", "growing", "slipping", "returning")
    return (s in ("dormant", "inactive") and billing_now) or (s == "active" and seg == "inactive")


def health(vals):
    """Segment an outlet from its last six months of billing (last item = latest month)."""
    cur = vals[-1]
    billed = [v for v in vals if v > 0]
    avg = statistics.mean(billed) if billed else 0.0
    if not billed:
        return dict(segment="inactive", months_since=None, avg_billed=0.0, change_pct=None)
    last = max(i for i, v in enumerate(vals) if v > 0)
    since = len(vals) - 1 - last
    base = statistics.mean(vals[-4:-1])
    change = None if base == 0 else round((cur - base) / base * 100)
    if since == 0:
        if base == 0:
            seg = "returning"
        elif cur < 0.7 * base:
            seg = "slipping"
        elif cur > 1.15 * base:
            seg = "growing"
        else:
            seg = "steady"
    elif since <= 2:
        seg = "quiet"
    else:
        seg = "lapsed"
    return dict(segment=seg, months_since=since, avg_billed=avg, change_pct=change)


SEGMENT_WEIGHT = dict(quiet=1.0, slipping=0.8, returning=0.5, lapsed=0.45, growing=0.3, steady=0.25)
INACTIVE_FLOOR = 40000  # keeps long-dead outlets on the radar for an occasional "are you still trading" visit
SEGMENT_WHY = dict(
    quiet="Stopped billing recently - best chance of winning back",
    slipping="Billing is falling against the previous three months",
    returning="Started billing again - reinforce it",
    lapsed="Not billed for 3+ months",
    growing="Growing - protect and upsell",
    steady="Steady - routine relationship visit",
    inactive="No billing in 6 months - check if still trading")


def priority(o, days_since_visit):
    base = o["avg_billed"] * SEGMENT_WEIGHT[o["segment"]] if o["segment"] != "inactive" else INACTIVE_FLOOR
    stale = min(days_since_visit if days_since_visit is not None else 60, 60) / 60
    return base * (1 + stale)


def link_neighbours(outlets):
    pts = [(c, o["lat"], o["lng"]) for c, o in outlets.items() if o["lat"] is not None]
    for o in outlets.values():
        o["neighbours"] = []
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            if haversine(pts[i][1], pts[i][2], pts[j][1], pts[j][2]) <= NEIGHBOUR_M:
                outlets[pts[i][0]]["neighbours"].append(pts[j][0])
                outlets[pts[j][0]]["neighbours"].append(pts[i][0])


def inr(v):
    if v >= 1e5:
        return f"\u20b9{v/1e5:.1f}L"
    if v >= 1e3:
        return f"\u20b9{v/1e3:.0f}K"
    return f"\u20b9{v:.0f}"


MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def mlabel(m):
    return MON[int(m[5:7]) - 1]


def brief(o, months, last_visit=None):
    """Plain-language talking points so the BDM walks in knowing what to discuss."""
    v, ml = o["series"], [mlabel(m) for m in months]
    pts = []
    seg = o["segment"]
    if seg == "inactive":
        pts.append("No billing in the last 6 months. First find out whether the shop is still trading.")
    elif o["months_since"] == 0:
        txt = f"Billed {inr(v[-1])} in {ml[-1]}"
        if v[-2] > 0 or o["change_pct"] is not None:
            txt += f" vs {inr(v[-2])} in {ml[-2]}"
        if o["change_pct"] is not None:
            txt += f" ({o['change_pct']:+d}% against the previous 3-month average)"
        pts.append(txt + ".")
    else:
        pts.append(f"Last billed in {ml[-1 - o['months_since']]} ({o['months_since']} month{'s' if o['months_since'] > 1 else ''} ago), "
                   f"usually around {inr(o['avg_billed'])} a month when active.")
    if seg != "inactive":
        pts.append(f"Units: {o['units'][-1]} in {ml[-1]}, {o['units'][-2]} in {ml[-2]}.")
    c = o["credit_days"]
    pts.append("Credit terms: not on file - confirm them." if c is None else
               ("Terms: cash on delivery." if c == 0 else f"Terms: {c} days credit - check anything overdue."))
    if last_visit:
        bits = [f"Last visit {last_visit['date']}"]
        if last_visit.get("blocker"):
            bits.append(f"blocker was '{last_visit['blocker']}'")
        if last_visit.get("action"):
            bits.append(f"we agreed: {last_visit['action']}")
        pts.append("; ".join(bits) + (" - follow up on it." if last_visit.get("action") else "."))
    return pts


def plan_week(candidates, last_visit_days, per_day=8, days=5):
    """candidates: outlets of one territory (coords already merged). Returns list of days -> list of (code, why).
    Picks the highest-priority outlets, then groups them by proximity so each day is one area of the territory."""
    ranked = sorted(candidates, key=lambda o: -priority(o, last_visit_days.get(o["code"])))
    chosen = ranked[: per_day * days]
    geo = [o for o in chosen if o["lat"] is not None]
    nogeo = [o for o in chosen if o["lat"] is None]
    plan = [[] for _ in range(days)]
    left = list(geo)
    for d in range(days):
        if not left:
            break
        seed = left.pop(0)  # highest priority remaining
        grp = [seed]
        left.sort(key=lambda o: haversine(seed["lat"], seed["lng"], o["lat"], o["lng"]))
        take = min(per_day - 1, len(left))
        grp += left[:take]
        left = left[take:]
        left.sort(key=lambda o: -priority(o, last_visit_days.get(o["code"])))
        cur = seed
        ordered = [seed]
        rest = grp[1:]
        while rest:  # nearest-neighbour route
            nxt = min(rest, key=lambda o: haversine(cur["lat"], cur["lng"], o["lat"], o["lng"]))
            ordered.append(nxt)
            rest.remove(nxt)
            cur = nxt
        plan[d] = ordered
    for o in left + nogeo:  # leftovers and outlets with no coordinates go to the lightest day
        min(plan, key=len).append(o)
    return [[(o["code"], SEGMENT_WHY[o["segment"]]) for o in day[:per_day + 2]] for day in plan]
