"""Run from repository root after building the frontend. All complaints are synthetic."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from uuid import uuid4

import httpx
from playwright.sync_api import sync_playwright, expect

art = Path("tests/artifacts")
art.mkdir(exist_ok=True)
key = secrets.token_urlsafe()
env = dict(os.environ, FIXTRACE_DB=str(art / f"{uuid4()}.sqlite"), FIXTRACE_KEY=key)
url = "http://127.0.0.1:8127"
headers = {"Authorization": "Bearer " + key}


@contextmanager
def server():
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app",
                             "--port", "8127", "--log-level", "warning"], env=env)
    try:
        with httpx.Client(base_url=url, trust_env=False) as client:
            for _ in range(120):
                assert proc.poll() is None
                try:
                    if client.get("/").status_code == 200:
                        break
                except httpx.ConnectError:
                    pass
                time.sleep(.2)
            else:
                raise RuntimeError("Startup failed")
            yield client
    finally:
        proc.terminate()
        proc.wait()


def shot(page, name):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=art / (name+".png"), full_page=True)


with server() as api, sync_playwright() as pw:
    browser = pw.chromium.launch()
    officer = browser.new_context(viewport={"width":1280,"height":800}).new_page()
    officer.goto(url+"/#officer")
    officer.get_by_label("Officer key").fill(key)
    officer.get_by_text("Sign in").click()
    expect(officer.get_by_text("Complaint queue")).to_be_visible()
    for size, width in [("desktop",1280),("mobile",390)]:
        ctx = browser.new_context(viewport={"width":width,"height":844})
        page = ctx.new_page()
        page.goto(url)
        page.get_by_label("Street or locality").fill("Station Road "+size)
        page.get_by_label("Nearby landmark").fill("College gate")
        page.get_by_label("Description").fill("Deep pothole beside the bus stop.")
        shot(page,size)
        page.get_by_text("Submit report").click()
        expect(page.get_by_text("Report submitted")).to_be_visible()
        ref = page.locator("code").inner_text()
        path = "/api/reports/"+ref
        assert api.get(path).json()["category"] == "Pothole"
        page.get_by_role("link",name="Track").click()
        expect(page.locator("code")).to_have_count(0)
        page.get_by_label("Complaint reference").fill(ref)
        page.get_by_text("Track report").click()
        expect(page.locator(".summary h2")).to_have_text("Reported")
        officer.get_by_text("Refresh queue").click()
        officer.locator(".row").filter(has_text=ref).click()
        update = {"status":"Acknowledged","note":"Reviewing report"}
        assert api.post(path+"/status",json=update).status_code == 401
        assert api.get("/api/queue").status_code == 401
        assert api.post(path+"/status",headers=headers,json=dict(update,status="Repair Completed")).status_code == 409
        for status,note in zip(["Acknowledged","In Progress","Repair Completed"],
                               ["Report reviewed","Crew on site","Patch installed"]):
            officer.get_by_label("Work note").fill(note)
            if status=="In Progress":
                shot(officer,"officer")
            officer.get_by_text("Move to "+status).click()
            expect(page.locator(".summary h2")).to_have_text(status,timeout=8500)
            expect(page.get_by_text(note,exact=False)).to_be_visible()
        assert len(api.get(path).json()["events"]) == 4
        shot(page,size+"-timeline")
        ctx.set_offline(True)
        page.get_by_text("Refresh",exact=True).click()
        expect(page.get_by_role("alert")).to_be_visible()
        ctx.set_offline(False)
        expect(page.get_by_role("alert")).to_have_count(0,timeout=8000)
        ctx.close()
        print(size,"PASS submit lookup officer transitions polling network recovery",flush=True)
    browser.close()
    payload = dict(request_id=str(uuid4()),category="Other",street="Test",landmark="Park",description="Synthetic")
    for invalid in [{},dict(payload,street="  "),dict(payload,category="invalid")]:
        assert api.post("/api/reports",json=invalid).status_code==422
    first = api.post("/api/reports",json=payload).json()["ref"]
    assert api.post("/api/reports",json=payload).json()["ref"]==first
    print("PASS validation authorization invalid transition duplicate retry")

with server() as api:
    record = api.get(path).json()
    assert record["status"]=="Repair Completed" and len(record["events"])==4
    print("PASS process restart")

