"""Synthetic P1 checks. Run from repository root after building."""
from support import server, shot, headers, url, sync_playwright, expect
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from backend.lifetime import lifetime, example

sample = example()
assert sample["lifetime"]["bounds"] == [7*86400,14*86400,7*86400]
assert lifetime([])["bounds"] is None
assert lifetime(sample["events"][:-1])["bounds"] is None
try:
    lifetime(sample["events"][::-1])
except ValueError:
    pass
else:
    raise AssertionError("Invalid order accepted")
print("PASS interval, missing evidence, invalid chronology")


def finish():
    for stage in ("Acknowledged","In Progress","Repair Completed"):
        result = api.post(path+"/status",json={"status":stage,"note":"Synthetic update"},headers=headers)
        assert result.status_code == 200, result.text
    page.reload()
    expect(page.get_by_text("Awaiting Resident Verification")).to_be_visible()


def click(name):
    page.get_by_role("button",name=name,exact=True).click()


with server() as api, sync_playwright() as pw:
    browser = pw.chromium.launch()
    for size,width in [("desktop",1280),("mobile",390)]:
        ctx = browser.new_context(viewport={"width":width,"height":844})
        page = ctx.new_page()
        page.set_default_timeout(6000)
        page.goto(url)
        page.get_by_label("Street or locality").fill("Lake Road")
        page.get_by_label("Nearby landmark").fill("Gate")
        page.get_by_label("Description").fill("Pothole on bend")
        click("Submit report")
        ref = page.locator("code").inner_text()
        path = "/api/reports/"+ref
        finish()
        public = browser.new_context().new_page()
        public.goto(url+"/#track/"+ref)
        expect(public.get_by_text("Read only.",exact=False)).to_be_visible()
        public.context.close()
        record = api.get(path).json()
        assert "request_id" not in record and record["lifetime"]["bounds"] is None
        for credential in ("",ref):
            assert api.post(path+"/observe",headers={"Authorization":"Bearer "+credential} if credential else {},
                            json={"action":"confirm","version":4}).status_code==403
        click("I haven't checked yet")
        expect(page.get_by_text("Still awaiting your check.")).to_be_visible()
        assert api.get(path).json()["status"]=="Repair Completed"
        click("Problem still exists")
        page.get_by_label("Reason for reopening").fill("Hole remains")
        click("Reopen complaint")
        expect(page.locator(".summary h2")).to_have_text("Reopened")
        assert api.get(path).json()["events"][-1]["note"]=="Hole remains"
        finish()
        click("Repair confirmed")
        expect(page.locator(".summary h2")).to_have_text("Verified")
        click("Repair still intact")
        expect(page.get_by_text("Still intact",exact=True)).to_be_visible()
        click("Different nearby problem")
        page.get_by_label("Nearby landmark").fill("Park")
        page.get_by_label("Description").fill("Another pothole")
        click("Submit independent report")
        expect(page.locator("code")).not_to_have_text(ref)
        independent = page.locator("code").inner_text()
        separate = api.get("/api/reports/"+independent).json()
        assert not separate["previous"] and not api.get(path).json()["linked"]
        page.goto(url+"/#track/"+ref)
        click("Problem returned")
        click("Create linked complaint")
        assert not api.get(path).json()["linked"]
        page.get_by_role("checkbox").check()
        click("Create linked complaint")
        expect(page.get_by_text("Linked complaint",exact=False)).to_be_visible()
        shot(page,"recurrence-"+size)
        original = api.get(path).json()
        assert original["status"]=="Verified" and original["lifetime"]["bounds"]
        child = api.get("/api/reports/"+original["linked"]).json()
        assert child["previous"]==ref and child["status"]=="Reported"
        assert sum(r["review"] for r in api.get("/api/queue",headers=headers).json())>=2
        page.goto(url+"/#example")
        expect(page.get_by_text("7 < T ≤ 14 days")).to_be_visible()
        shot(page,"example-"+size)
        ctx.close()
        print(size,"PASS public access, unchecked, dispute, verification, intact, independent, recurrence, example",flush=True)
    browser.close()
with server() as api:
    assert api.get(path).json()==original
    print("PASS history and links after restart")
