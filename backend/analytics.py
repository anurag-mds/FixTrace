"""Read-only summaries. The two data sources share the same event interpretation."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt, isfinite
from statistics import median
from typing import Literal

from fastapi import APIRouter, Query, Request

from .accounts import identity
from .lifetime import lifetime
from .storage import database
from .synthetic import demonstration

router = APIRouter(prefix="/api")


def haversine(a, b):
    """Great-circle metres on a sphere of mean radius 6,371 km."""
    lat1, lon1 = map(radians, a)
    lat2, lon2 = map(radians, b)
    h = sin((lat2-lat1)/2)**2 + cos(lat1)*cos(lat2)*sin((lon2-lon1)/2)**2
    return 12_742_000 * asin(sqrt(min(1, max(0, h))))


def neighbourhoods(records, radius):
    # Greedy anchor grouping in stable reference order, with no transitive chaining.
    groups = []
    for row in sorted(records, key=lambda r: r["ref"]):
        point = (row.get("latitude"), row.get("longitude"))
        if not all(v is not None and isfinite(v) and abs(v)<=limit
                   for v,limit in zip(point,(90,180))):
            continue
        for group in groups:
            if haversine(group["anchor"],point) <= radius:
                break
        else:
            group = dict(anchor=point, count=0, categories=Counter())
            groups.append(group)
        group["count"] += 1
        group["categories"][row["category"]] += 1
    if not groups:
        return []
    # Release only a relative schematic. Use the shortest wrap around the first longitude.
    lat0, lon0 = groups[0]["anchor"]
    xy = [(((lon-lon0+180)%360-180)*cos(radians(lat0)),lat-lat0)
          for lat,lon in (g.pop("anchor") for g in groups)]
    xs,ys = zip(*xy)
    mid_x,mid_y = (max(xs)+min(xs))/2,(max(ys)+min(ys))/2
    span = max(max(xs)-min(xs),max(ys)-min(ys),1e-10)
    for group,(x,y) in zip(groups,xy):
        group["x"] = round(50 + 86*(x-mid_x)/span, 1)
        group["y"] = round(50 - 86*(y-mid_y)/span, 1)
    return sorted(groups,key=lambda group:-group["count"])


def attempts(row):
    # A reopened complaint may have several completions. Keep each separate.
    parts = []
    for e in row["events"]:
        if e["status"]=="Repair Completed":
            parts.append([])
        if parts:
            parts[-1].append(e)
    for index,part in enumerate(parts,1):
        kinds = {e["status"] for e in part}
        disputed = "Reopened" in kinds
        verified = "Verified" in kinds
        try:
            observation = lifetime(part)
            bounds = observation["bounds"]
            intact = bool(observation["intact"])
            invalid = False
        except ValueError:
            bounds, intact, invalid = None, False, True
        if bounds and verified:
            outcome = "damage"
        elif intact and verified and "Damage observed" not in kinds:
            outcome = "intact"
        else:
            outcome = "unknown"
        yield dict(ref=row["ref"], attempt=index, at=part[0]["at"], verified=verified,
                   disputed=disputed, outcome=outcome, invalid=invalid,
                   bounds=bounds if outcome=="damage" else None,
                   followup=outcome!="unknown" and bool(kinds & {"Still intact","Damage observed"}))


def duration(start,end):
    try:
        seconds=(datetime.fromisoformat(end)-datetime.fromisoformat(start)).total_seconds()
        return seconds if seconds>=0 else None
    except (ValueError, TypeError):
        return None


def analyse(records, links, as_of, radius=250, overdue=14, grace=3, repeat=2):
    total = len(records)
    categories = defaultdict(Counter)
    elapsed = {"ack":[], "completion":[]}
    repairs = []
    flags = []
    latest = {}
    for row in records:
        category = categories[row["category"]]
        category["total"] += 1
        category["unresolved"] += row["status"]!="Verified"
        for key,kind in (("ack","Acknowledged"),("completion","Repair Completed")):
            first = next((e["at"] for e in row["events"] if e["status"]==kind),None)
            seconds = duration(row["created"],first)
            if seconds is not None:
                elapsed[key].append(seconds)
        history = list(attempts(row))
        if history:
            latest[row["ref"]] = history[-1]
            repairs.extend(history)
            category["completed"] += 1
        category["verified"] += row["status"]=="Verified"

    # Only explicit links supported by an observed deterioration qualify.
    refs = {row["ref"] for row in records}
    edges = {(parent,child) for parent,child in links if parent!=child and child in refs
             and latest.get(parent,{}).get("outcome")=="damage"}
    parents = {child:parent for parent,child in sorted(edges)}
    depths = {}
    for child in parents:
        path = []
        node = child
        seen = set()
        while node in parents and node not in depths and node not in seen:
            seen.add(node)
            path.append(node)
            node = parents[node]
        depth = depths.get(node,0)
        for ref in reversed(path):
            depth += 1
            depths[ref] = depth

    for row in records:
        ref = row["ref"]
        reasons = []
        age = duration(row["created"],as_of)
        if ref in parents:
            reasons.append(f"Resident confirmed the same defect returned after {parents[ref]}.")
        if depths.get(ref,0)>=repeat:
            reasons.append(f"{depths[ref]} observed recurrences along this linked history.")
        if row["status"]=="Reopened":
            reasons.append("Resident disputed the last completion. Recheck the site.")
        if row["status"]!="Verified" and age is not None and age>=overdue*86400:
            reasons.append(f"Unresolved for {int(age//86400)} days since submission.")
        if row["status"]=="Repair Completed" and ref in latest:
            wait = duration(latest[ref]["at"],as_of)
            if wait is not None and wait>=grace*86400:
                reasons.append(f"No resident verification {int(wait//86400)} days after reported completion.")
        if reasons:
            flags.append(dict(ref=ref,category=row["category"],status=row["status"],reasons=reasons,
                              created=row["created"]))
    groups = neighbourhoods(records,radius)
    verified = sum(r["verified"] for r in repairs)
    outcomes = Counter(r["outcome"] for r in repairs)
    return dict(
        as_of=as_of, total=total, unresolved=sum(r["status"]!="Verified" for r in records),
        completed=len(latest), verified=verified, gap=len(repairs)-verified,
        disputed=sum(r["disputed"] for r in repairs), recurrences=len(edges),
        timings={k:dict(n=len(v),missing=total-len(v),seconds=median(v) if v else None)
                 for k,v in elapsed.items()},
        categories=dict(sorted(categories.items())), repairs=repairs,
        damage=outcomes["damage"], intact=outcomes["intact"], unknown=outcomes["unknown"],
        followup=sum(r["followup"] for r in repairs), groups=groups,
        located=sum(g["count"] for g in groups),flags=sorted(flags,key=lambda f:(f["created"],f["ref"])),
        rules=dict(radius=radius,overdue=overdue,grace=grace,repeat=repeat))


def live_records(db):
    rows = {r["ref"]:dict(r,events=[]) for r in db.execute("""
        SELECT c.ref,c.created,c.category,c.status,w.latitude,w.longitude
        FROM complaints c LEFT JOIN work w ON c.ref=w.ref ORDER BY c.created,c.ref""")}
    for event in db.execute("SELECT ref,status,at FROM events ORDER BY id"):
        rows[event["ref"]]["events"].append(dict(event))
    links = list(db.execute("SELECT parent,child FROM recurrences ORDER BY parent"))
    return list(rows.values()), links, datetime.now(timezone.utc).isoformat()


@router.get("/analytics")
def analytics(request:Request, source:Literal["live","synthetic"]="live",
              radius:int=Query(250,ge=10,le=2000), overdue:int=Query(14,ge=1,le=365),
              grace:int=Query(3,ge=0,le=90), repeat:int=Query(2,ge=2,le=10)):
    with database() as db:
        db.execute("BEGIN")
        identity(db,request,"administrator")
        data = demonstration() if source=="synthetic" else live_records(db)
    return dict(source=source, **analyse(*data,radius=radius,overdue=overdue,grace=grace,repeat=repeat))
