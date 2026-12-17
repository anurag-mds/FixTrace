"""Isolated multi-user checks. Run from repository root."""
from io import BytesIO
import os
from pathlib import Path
import secrets
import sqlite3
import sys
from PIL import Image
from support import env, expect, headers, server, shot, sync_playwright, url, uuid4

# Set the disposable path before importing anything that opens SQLite.
os.environ["FIXTRACE_DB"] = env["FIXTRACE_DB"]
sys.path.insert(0,str(Path.cwd()))
from backend.accounts import add_user, Credentials
from backend.storage import database

secret = secrets.token_urlsafe(22)
with database() as db:
    add_user(db, Credentials(name="supervisor",password=secret), "administrator","test fixture")


def creds(name):
    return dict(name=name,password=secret)


def login(p, name, register=False):
    p.goto(url+"/#account")
    if register:
        p.get_by_text("Register as resident").click()
    p.get_by_label("Username").fill(name)
    p.get_by_label("Password",exact=True).fill(secret)
    p.get_by_role("button",name="Register" if register else "Sign in",exact=True).click()
    expect(p.locator(".sync a")).to_contain_text(name, timeout=15000)


def create_account(admin, name):
    admin.get_by_label("Username").fill(name)
    admin.get_by_label("Password",exact=True).fill(secret)
    admin.get_by_text("Create officer").click()
    expect(admin.get_by_role("button", name="Disable "+name)).to_be_visible(timeout=12000)


def state(p):
    return p.request.get(url+"/api/workspace").json()


def set_status(p,label,note):
    p.get_by_label("Work note",exact=False).fill(note)
    p.get_by_role("button",name=label,exact=True).click()


photo = BytesIO()
Image.new("RGB",(48,32),"green").save(photo,"PNG")
image = dict(name="test.png",mimeType="image/png",buffer=photo.getvalue())
with server() as api, sync_playwright() as pw:
    browser=pw.chromium.launch()
    problems=[]

    def tab(width=1280):
        p=browser.new_context(viewport={"width":width,"height":850},
                              geolocation={"latitude":19.25,"longitude":73.5},
                              permissions=["geolocation"]).new_page()
        p.on("pageerror",lambda e:problems.append(str(e)))
        p.set_default_timeout(12000)
        return p

    assert api.post("/api/register",json=dict(**creds("fake"),role="administrator")).status_code==422
    assert api.post("/api/admin/officers",json=creds("fake")).status_code==401
    assert api.get("/api/queue",headers=headers).status_code==401
    assert api.post("/api/register",json=creds("blocked"),headers={"Origin":"https://unrelated.invalid"}).status_code==403
    invalid=dict(request_id=str(uuid4()),street="Test",landmark="Test",description="Synthetic",category="Pothole")
    assert api.post("/api/reports",json=dict(invalid,photo="dGVzdA==")).status_code==422
    assert api.post("/api/reports",json=dict(invalid,latitude=91,longitude=0)).status_code==422
    admin=tab()
    login(admin,"supervisor")
    create_account(admin,"officer1")
    create_account(admin,"officer2")
    resident=tab(390)
    login(resident,"resident1",True)
    resident.get_by_text("Sign out").click()
    expect(resident.get_by_text("Register as resident")).to_be_visible()
    assert resident.request.get(url+"/api/workspace").status==401
    login(resident,"resident1")
    staff=tab()
    login(staff,"officer1")
    assert resident.request.get(url+"/api/queue").status==403
    assert resident.request.post(url+"/api/admin/officers",data=creds("fake")).status==403
    assert staff.request.post(url+"/api/admin/officers",data=creds("fake")).status==403
    assert staff.request.get(url+"/api/workspace?since="+str(state(staff)["version"])).json().get("reports") is None
    print("PASS registration, logout, login, roles, staff provisioning, incremental sync",flush=True)

    resident.get_by_role("link",name="Report",exact=True).click()
    resident.get_by_label("Street or locality").fill("Orchard Street")
    resident.get_by_label("Nearby landmark").fill("Gate no. 2")
    resident.get_by_label("Description").fill("Synthetic pothole near the corner")
    resident.get_by_text("Optional location and photo").click()
    resident.get_by_text("Use my current location").click()
    expect(resident.get_by_text("Remove coordinates")).to_be_visible()
    resident.locator("input[type=file]").set_input_files(image)
    expect(resident.get_by_text("Remove photo")).to_be_visible()
    resident.context.set_offline(True)
    resident.get_by_text("Submit report").click()
    expect(resident.get_by_text("Retry submission")).to_be_visible()
    assert not state(staff)["reports"]
    resident.context.set_offline(False)
    resident.reload()
    expect(resident.get_by_label("Street or locality")).to_have_value("Orchard Street")
    # Lose the acknowledgement after the server commits the first submission.
    def drop(route):
        assert route.fetch().ok
        route.abort()
    resident.route("**/api/reports",drop,times=1)
    resident.get_by_text("Retry submission").click()
    expect(resident.get_by_role("alert")).to_be_visible()
    resident.get_by_text("Retry submission").click()
    expect(resident.get_by_text("Report submitted")).to_be_visible()
    ref=resident.locator(".record code").first.inner_text()
    path="/api/reports/"+ref
    expect(staff.locator(".row")).to_have_count(1,timeout=12000)
    assert len(state(staff)["reports"])==1
    expect(admin.locator(".metrics div").first.locator("b")).to_have_text("1",timeout=12000)
    public=api.get(path).json()
    assert not set(public).intersection({"photo","latitude","longitude","owner","mine","actor"})
    row=state(staff)["reports"][0]
    stranger=tab()
    login(stranger,"resident2",True)
    assert not state(stranger)["reports"]
    assert not state(stranger)["notifications"]
    assert stranger.request.post(url+path+"/recovery",data={}).status==403
    assert stranger.request.post(url+path+"/observe",data={"version":1,"action":"confirm"}).status==403
    assert row["latitude"]==19.25
    media="/api/photos/"+str(row["photo"])
    assert api.get(media).status_code==401 and resident.request.get(url+media).status==403
    assert staff.request.get(url+media).headers["content-type"]=="image/jpeg"
    print("PASS offline draft, lost acknowledgement, retry deduplication, live arrival, GPS, private photo",flush=True)

    assert api.post("/api/login",json=creds("officer2")).is_success
    set_status(staff,"Accept and move to Acknowledged","Assigned for review")
    expect(resident.locator(".summary h2")).to_have_text("Acknowledged",timeout=12000)
    assert api.post(path+"/status",json=dict(status="In Progress",note="Another officer")).status_code==403
    assert api.post(path+"/observe",json=dict(action="confirm",version=2)).status_code==403
    resident.get_by_role("link",name="My reports").click()
    expect(resident.get_by_text("Assigned for review")).to_be_visible(timeout=10000)
    resident.context.set_offline(True)
    expect(resident.locator(".sync [role=status]")).to_have_text("Reconnecting",timeout=12000)
    set_status(staff,"Save progress note","Inspection completed")
    expect(staff.get_by_text("Inspection completed",exact=False)).to_be_visible(timeout=10000)
    resident.context.set_offline(False)
    expect(resident.get_by_text("Inspection completed")).to_be_visible(timeout=12000)
    set_status(staff,"Move to In Progress","Starting work")
    expect(staff.get_by_text("Move to Repair Completed")).to_be_visible()
    staff.locator("input[type=file]").set_input_files(image)
    expect(staff.get_by_text("Remove photo")).to_be_visible()
    set_status(staff,"Move to Repair Completed","Surface restored")
    expect(resident.get_by_text("Surface restored")).to_have_count(1,timeout=12000)
    expect(staff.get_by_alt_text("Completion evidence")).to_be_visible()
    shot(resident,"resident08")
    shot(staff,"officer08")
    resident.goto(url+"/#track/"+ref)
    resident.get_by_text("Repair confirmed").click()
    expect(resident.locator(".summary h2")).to_have_text("Verified")
    expect(admin.locator(".metrics div").nth(1).locator("b")).to_have_text("1",timeout=10000)
    shot(admin,"admin08")
    resident.get_by_text("Problem returned").click()
    resident.get_by_role("checkbox").check()
    resident.get_by_text("Create linked complaint").click()
    expect(resident.get_by_role("link",name="Linked complaint")).to_be_visible()
    assert len(state(resident)["reports"])==2
    assert state(admin)["metrics"]["recurrences"]==1
    staff.get_by_role("button",name="Recurring defects",exact=False).click()
    staff.get_by_label("Work note",exact=False).fill("Draft for recurrence")
    original_ref=staff.locator("aside code").inner_text()
    staff.get_by_role("button",name="All complaints",exact=False).click()
    assert stranger.request.post(url+"/api/reports",data=invalid).ok
    expect(staff.locator(".row")).to_have_count(3,timeout=12000)
    expect(staff.locator("aside code")).to_have_text(original_ref)
    expect(staff.get_by_label("Work note",exact=False)).to_have_value("Draft for recurrence")
    assert len(state(resident)["reports"])==2
    admin.get_by_role("button",name="Disable officer2").click()
    expect(admin.get_by_role("button",name="Enable officer2")).to_be_visible()
    assert api.get("/api/queue").status_code==401
    print("PASS ownership, assignment, notifications, reconnect, verification, recurrence, live metrics, suspension",flush=True)
    saved=resident.context.cookies()
    assert not problems,problems
    browser.close()

with server() as api:
    session=saved[0]
    api.cookies.set(session["name"],session["value"])
    assert len(api.get("/api/workspace").json()["reports"])==2
    with sqlite3.connect(env["FIXTRACE_DB"]) as db:
        assert not any(secret in r[0] for r in db.execute("SELECT password FROM users"))
        assert db.execute("SELECT count(*) FROM events WHERE actor IN ('resident1','officer1')").fetchone()[0]>=7
        db.execute("UPDATE sessions SET expires=1")
    assert api.get("/api/workspace").status_code==401
    print("PASS restart, session persistence and expiry, event actors")
