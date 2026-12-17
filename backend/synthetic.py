"""In-memory examples only. No database access."""
from datetime import datetime, timedelta, timezone
from random import Random

SEED = 90317


def demonstration():
    rng = Random(SEED)
    categories = ["Pothole","Garbage accumulation","Broken streetlight",
                  "Water leakage","Drainage problem","Other"]
    centres = [(19.01,73.01),(19.025,73.043),(19.038,73.015),(19.009,73.035)]
    start = datetime(2026,6,1,10,tzinfo=timezone(timedelta(hours=5,minutes=30)))
    records, links = [], []

    def build(category, point, created, outcome, previous=None):
        ref = f"SIM-{len(records)+1:03d}"
        if previous:
            links.append((previous,ref))
        events = []
        at = created

        def add(status,hours):
            nonlocal at
            at += timedelta(hours=hours)
            events.append(dict(status=status,at=at.isoformat()))

        add("Reported",0)
        if outcome!="Reported":
            add("Acknowledged",rng.randint(1,60))
        if outcome not in ("Reported","Acknowledged"):
            add("In Progress",rng.randint(1,48))
        if outcome not in ("Reported","Acknowledged","In Progress"):
            add("Repair Completed",rng.randint(2,168))
            if outcome in ("dispute","retry"):
                add("Reopened",12)
                if outcome=="retry":
                    add("Acknowledged",6)
                    add("In Progress",12)
                    add("Repair Completed",36)
            if outcome=="unchecked":
                add("Unchecked",12)
            if outcome in ("damage","intact","verified","retry"):
                add("Verified",rng.randint(1,36))
                if outcome in ("intact","damage"):
                    add("Still intact",24*rng.randint(1,16))
                if outcome=="damage":
                    add("Damage observed",24*rng.randint(1,13))
        status = {"damage":"Verified","intact":"Verified","verified":"Verified","retry":"Verified",
                  "dispute":"Reopened","unchecked":"Repair Completed"}.get(outcome,outcome)
        lat,lon = point if rng.random()>.19 else (None,None)
        records.append(dict(ref=ref,category=category,latitude=lat,longitude=lon,
                            created=created.isoformat(),status=status,events=events))
        return ref,at

    outcomes = ["Reported","Acknowledged","In Progress","Repair Completed","unchecked",
                "dispute","intact","verified","retry","intact"]
    for index in range(64):
        lat,lon = rng.choice(centres)
        point = lat+rng.uniform(-.0006,.0006),lon+rng.uniform(-.0006,.0006)
        category = rng.choice(categories)
        created = start+timedelta(days=rng.randint(0,45 if index<14 else 150))
        parent = None
        for _ in range(2 if index<6 else 1 if index<14 else 0):
            parent,created = build(category,point,created,"damage",parent)
        build(category,point,created,outcomes[index%len(outcomes)],parent)
    return records, links, start.replace(month=12,day=17).isoformat()
