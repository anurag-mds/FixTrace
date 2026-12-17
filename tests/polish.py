"""Synthetic local checks for accessible examples, queue counts and recovery."""
from support import server, shot, url, env, headers, key, uuid4, sync_playwright, expect
import sqlite3


def auth(token):
    return {"Authorization": "Bearer " + token}


def report(street):
    token = str(uuid4())
    payload = dict(request_id=token, street=street, category="Pothole",
                   landmark="College", description="Synthetic pothole")
    result = api.post("/api/reports", json=payload).json()
    path = "/api/reports/" + result["ref"]
    for status in ("Acknowledged", "In Progress", "Repair Completed"):
        assert api.post(path+"/status", headers=headers,
                        json=dict(status=status, note="Test work")).is_success
    return path, token


def observe(path, token, action, **extra):
    version = len(api.get(path).json()["events"])
    return api.post(path+"/observe", headers=auth(token),
                    json=dict(action=action, version=version, **extra))


def redeem(code):
    return api.post(path+"/recover", headers=auth(code), json={"credential":str(uuid4())})


def issue():
    response = api.post(path+"/recovery", headers=auth(token))
    assert response.headers["cache-control"] == "no-store"
    return response.json()["code"]


with server() as api:
    path, token = report("Hill Road")
    ref = path.split("/")[-1]
    assert api.post(path+"/recovery", headers=auth(ref)).status_code == 403
    first = issue()
    second = issue()
    assert first != second and second not in api.get(path).text
    for value in [first,ref,"wrong","wrong","wrong"]:
        assert redeem(value).status_code == 403
    assert redeem(second).status_code == 429
    with sqlite3.connect(env["FIXTRACE_DB"]) as db:
        assert second not in str(db.execute("SELECT * FROM recovery").fetchall())
        db.execute("UPDATE recovery SET expires=1")
    assert redeem(second).status_code == 403
    # Simulate the old P1 storage format to exercise migration on startup.
    with sqlite3.connect(env["FIXTRACE_DB"]) as db:
        db.execute("UPDATE complaints SET request_id=? WHERE ref=?", (token,ref))
    print("PASS private issuance, replacement, bad codes, throttle, expiry, hash storage")

with server() as api, sync_playwright() as pw:
    assert observe(path,token,"unchecked").is_success
    browser = pw.chromium.launch()
    errors = []

    def page(width=1280):
        p = browser.new_context(viewport={"width":width,"height":880},
                                permissions=["clipboard-read","clipboard-write"]).new_page()
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.on("console", lambda msg: errors.append(msg.text) if msg.type=="error" else None)
        p.set_default_timeout(6000)
        return p

    owner = page()
    owner.goto(url)
    owner.evaluate("([r,t])=>localStorage.setItem(r,t)",[ref,token])
    owner.goto(url+"/#track/"+ref)
    owner.get_by_text("Add another browser").click()
    owner.get_by_text("Generate private code").click()
    code = owner.get_by_label("One-time code").input_value()
    owner.get_by_text("Copy tracking link").click()
    expect(owner.get_by_text("Link copied")).to_be_visible()
    link = owner.evaluate("navigator.clipboard.readText()")
    assert link == url+"/#track/"+ref
    expect(owner.get_by_text("Copy tracking link")).to_be_visible()
    other = page(360)
    other.goto(link)
    expect(other.get_by_text("Read only.",exact=False)).to_be_visible()
    other.get_by_text("Restore reporter access",exact=True).click()
    other.get_by_label("Private recovery code").fill(code)
    other.get_by_text("Restore access",exact=True).click()
    expect(other.get_by_text("Repair confirmed")).to_be_visible()
    assert redeem(code).status_code == 403
    assert other.evaluate("k=>localStorage.getItem(k)",ref)!=token
    order = [other.locator(s).bounding_box()["y"] for s in
             (".summary",".observations",".evidence","ol","aside")]
    assert order==sorted(order)
    shot(other,"step06-mobile")
    other.get_by_text("Repair confirmed").click()
    expect(other.get_by_text("Observation saved.")).to_be_visible()
    assert observe(path,token,"intact").is_success
    assert observe(path,token,"returned",same_defect=True,child_id=str(uuid4())).is_success
    expect(other.get_by_role("link",name="Linked complaint")).to_be_visible()
    print("PASS migration, clipboard reset, mobile order, cross-browser transfer, replay, existing access")

    disputed, reporter = report("Bridge Road")
    assert observe(disputed,reporter,"dispute",reason="Hole remains").is_success
    report("River Road")
    desk = page()
    desk.goto(url+"/#officer")
    desk.get_by_label("Officer key").fill(key)
    desk.get_by_text("Sign in").click()
    for label,count in [("All complaints",4),("Awaiting verification",1),
                        ("Disputed repairs",1),("Recurring defects",1),("Engineering review required",2)]:
        desk.get_by_role("button",name=label+" "+str(count),exact=True).click()
        expect(desk.locator(".row")).to_have_count(count)
    expect(desk.get_by_text("Inspect the site",exact=False)).to_be_visible()
    shot(desk,"step06-queue")
    assert len(api.get("/api/queue",headers=headers).json())==4
    print("PASS queue counts and filters")

    for width in (1280,360):
        demo = page(width)
        demo.goto(url)
        shot(demo,"step06-home-"+str(width))
        demo.get_by_text("Explore repair timelines",exact=False).click()
        expect(demo.get_by_text("7 < T ≤ 14 days")).to_be_visible()
        pins = demo.locator(".pin")
        assert demo.locator(".tick").last.evaluate("(el)=>getComputedStyle(el).whiteSpace==='nowrap'")
        pins.first.focus()
        demo.keyboard.press("Tab")
        expect(pins.nth(1)).to_be_focused()
        expect(demo.locator(".hint")).to_contain_text("Last observed intact")
        pins.last.hover()
        expect(demo.locator(".hint")).to_contain_text("First observed damaged")
        shot(demo,"step06-plot-"+str(width))
        for letter,description in [("B.","disputed completion"),("C.","No damage observation")]:
            demo.locator(".presets button").filter(has_text=letter).click()
            expect(demo.locator(".evidence")).to_contain_text(description)
            expect(pins).to_have_count(0)
    assert len(api.get("/api/queue",headers=headers).json())==4
    assert not errors, errors
    browser.close()
    print("PASS keyboard, hover, responsive presets, example isolation, no unexpected console errors")
