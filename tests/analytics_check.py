"""All records in this test are synthetic and use a separate database."""
from datetime import datetime, timedelta, timezone
from math import isclose
import os
from pathlib import Path
import secrets
import sys

from support import env, server, url, expect, shot, sync_playwright

os.environ["FIXTRACE_DB"]=env["FIXTRACE_DB"]
sys.path.insert(0,str(Path.cwd()))
from backend.accounts import Credentials, add_user
from backend.analytics import analyse, demonstration, haversine, neighbourhoods
from backend.storage import database

base=datetime(2026,8,1,tzinfo=timezone.utc)
as_of=datetime(2026,12,17,tzinfo=timezone.utc).isoformat()
empty=analyse([],[],as_of)
assert empty["total"]==0 and empty["timings"]["ack"]["seconds"] is None
assert not empty["repairs"] and not empty["flags"] and not empty["groups"]

def row(name,offset,ack,status,observations):
    def at(day):
        return (base+timedelta(days=offset+day)).isoformat()
    events=[("Reported",0)]
    if ack:
        events += [("Acknowledged",ack),("In Progress",ack+1),("Repair Completed",ack+2)]
    return dict(ref=name,created=at(0),category="Pothole",status=status,
                events=[dict(status=k,at=at(t)) for k,t in events+observations])

records=[
    row("A",0,1,"Verified",[("Verified",4),("Still intact",10),("Damage observed",17)]),
    row("B",17,2,"Verified",[("Reopened",5),("Acknowledged",6),("In Progress",7),
                              ("Repair Completed",8),("Verified",9),("Damage observed",13)]),
    row("C",30,3,"Repair Completed",[("Unchecked",6)]),
    row("D",0,4,"Reopened",[("Reopened",7)]),
    row("E",0,5,"Verified",[("Verified",8)]),
    row("F",0,0,"Reported",[])]
links=[("A","B"),("B","C")]
d=analyse(records,links+links,as_of)
assert [d[k] for k in ("total","completed","unresolved","verified","disputed","gap","recurrences")]==[6,5,3,3,2,3,2]
assert len(d["repairs"])==6 and [d[k] for k in ("damage","intact","unknown","followup")]==[2,1,3,2]
assert d["timings"]["ack"]==dict(n=5,missing=1,seconds=3*86400)
assert d["timings"]["completion"]==dict(n=5,missing=1,seconds=5*86400)
assert d["repairs"][0]["bounds"]==[7*86400,14*86400,7*86400]
assert d["repairs"][1]["bounds"] is None and d["repairs"][2]["bounds"]==[86400,5*86400,4*86400]
assert d["repairs"][-1]["bounds"] is None
flags={f["ref"]:f["reasons"] for f in d["flags"]}
assert len(flags["C"])==4 and len(flags["D"])==2 and "E" not in flags
assert len(analyse(records,links,as_of,overdue=365,repeat=3)["flags"])<len(flags)
assert haversine((0,0),(0,0))==0
assert isclose(haversine((0,0),(0,1)),111194.9266,rel_tol=1e-7)
assert 220<haversine((0,179.999),(0,-179.999))<224
for r,lon in zip(records,[0,.001,.002,.04]):
    r.update(latitude=0,longitude=lon)
groups=neighbourhoods(records,150)
assert [g["count"] for g in groups]==[2,1,1] and groups==neighbourhoods(records[::-1],150)
assert len(neighbourhoods(records,250))==2
assert demonstration()==demonstration()
print("PASS empty, attempt denominators, date medians, bounds, missing evidence, distinct links, thresholds and Haversine",flush=True)

secret=secrets.token_urlsafe(20)
with database() as db:
    for name,role in [("admin","administrator"),("citizen","resident"),("staff","officer")]:
        add_user(db,Credentials(name=name,password=secret),role,"isolated fixture")

with server() as api, sync_playwright() as pw:
    path="/api/analytics"
    assert api.get(path).status_code==401
    for name in ("staff","citizen","admin"):
        assert api.post("/api/login",json=dict(name=name,password=secret)).is_success
        if name!="admin":
            for source in ("live","synthetic"):
                assert api.get(path,params={"source":source}).status_code==403
    assert api.get(path).json()["total"]==0
    assert api.get(path+"?radius=0").status_code==422
    sample=api.get(path+"?source=synthetic").json()
    assert sample["total"]==84 and sample["recurrences"]==20 and len(sample["groups"])>=3
    assert api.get(path).json()["total"]==0
    with database() as db:
        assert db.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]==0
        for r in records:
            db.execute("INSERT INTO complaints VALUES(?,?,?,?,?,?,?,?)",
                       (r["ref"],secrets.token_hex(),r["category"],"Test","Gate","Synthetic",r["status"],r["created"]))
            db.execute("INSERT INTO work(ref,latitude,longitude) VALUES(?,?,?)",
                       (r["ref"],r.get("latitude"),r.get("longitude")))
            for e in r["events"]:
                db.execute("INSERT INTO events(ref,status,note,at) VALUES(?,?,?,?)",
                           (r["ref"],e["status"],"Synthetic",e["at"]))
        db.executemany("INSERT INTO recurrences VALUES(?,?)",links)
    actual=api.get(path).json()
    assert actual["total"]==6 and actual["located"]==4 and actual["recurrences"]==2
    assert "latitude" not in str(actual) and "longitude" not in str(actual)
    print("PASS admin gate, synthetic isolation, live SQLite aggregation and coordinate privacy",flush=True)
    browser=pw.chromium.launch()
    for width in [1280,360]:
        page=browser.new_page(viewport={"width":width,"height":850})
        page.request.post(url+"/api/login",data=dict(name="admin",password=secret))
        page.goto(url+"/#account")
        page.get_by_text("Infrastructure analytics",exact=False).click()
        expect(page.locator(".numbers dd").first).to_have_text("6")
        expect(page.locator(".band.scale")).to_be_visible()
        expect(page.get_by_text("7 d < T ≤ 14 d")).to_be_visible()
        page.get_by_text("Synthetic demonstration").click()
        expect(page.locator(".numbers dd").first).to_have_text("84")
        expect(page.locator(".band:not(.scale)")).to_have_count(20)
        assert page.locator(".intelligence a").count()==0
        for selector in (".numbers",".lifetimes",".geo",".case"):
            assert page.locator(selector).first.evaluate("el=>el.scrollWidth <= el.clientWidth+1")
        page.locator(".intelligence .geo").screenshot(path=f"tests/artifacts/geo-{width}.png")
        page.locator(".lifetimes").screenshot(path=f"tests/artifacts/intervals-{width}.png")
        page.get_by_text("Adjust grouping",exact=False).click()
        page.get_by_label("Radius (m)").fill("10")
        page.get_by_text("Apply rules").click()
        expect(page.get_by_text("within 10 m",exact=False)).to_be_visible()
        page.locator(".geo button").nth(2).focus()
        expect(page.locator(".fieldplot .highlight")).to_have_text("3")
        page.get_by_text("Operational records").click()
        expect(page.locator(".numbers dd").first).to_have_text("6")
        shot(page,"analytics-"+str(width))
        page.get_by_text("Back to operations",exact=False).click()
        expect(page.get_by_text("Officer access")).to_be_visible()
        page.close()
    browser.close()
    print("PASS desktop/mobile, rules, plots, switching sources and restoring operations")
