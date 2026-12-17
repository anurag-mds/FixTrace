"""End-to-end Playwright browser audit for Civic Copilot, Step 10B auth, GPS, offline fallback, and keyboard navigation."""
import os
from pathlib import Path
import secrets
import sys

from support import env, expect, server, shot, sync_playwright, url, uuid4

os.environ["FIXTRACE_DB"] = env["FIXTRACE_DB"]
sys.path.insert(0, str(Path.cwd()))
from backend import inference
from backend.accounts import Credentials, add_user
from backend.storage import database

secret = secrets.token_urlsafe(22)
with database() as db:
    add_user(db, Credentials(name="admin", password=secret), "administrator", "fixture")
    add_user(db, Credentials(name="officer1", password=secret), "officer", "fixture")
    add_user(db, Credentials(name="resident1", password=secret), "resident", "fixture")

with server() as api, sync_playwright() as pw:
    browser = pw.chromium.launch()
    errors = []

    def open_page(width=1280):
        ctx = browser.new_context(
            viewport={"width": width, "height": 850},
            geolocation={"latitude": 19.0216, "longitude": 72.8562},
            permissions=["geolocation"],
        )
        p = ctx.new_page()
        p.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        p.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error" else None)
        p.set_default_timeout(15000)
        return ctx, p

    # 1. Offline / unavailable AI state + manual fallback + guest reference lookup
    ctx_guest, guest = open_page(390)
    guest.route("**/api/copilot/status", lambda r: r.fulfill(json={"available": False, "busy": False, "model": "qwen3:1.7b", "timeout": 65}))
    guest.goto(url + "/#copilot")
    expect(guest.locator(".copilotstatus.copilotoffline")).to_be_visible()
    expect(guest.get_by_role("link", name="Local model unavailable · Open manual report form →")).to_be_visible()
    guest.get_by_role("button", name="Track a complaint").click()
    expect(guest.get_by_text("Enter one complete complaint reference, starting with FT-.")).to_be_visible()
    shot(guest, "copilot-offline-mobile")
    guest.get_by_role("link", name="Local model unavailable · Open manual report form →").click()
    expect(guest.get_by_role("heading", name="Report an issue")).to_be_visible()
    ctx_guest.close()
    print("PASS offline Copilot fallback and mobile manual link", flush=True)

    # 2. Signed-in resident Copilot flow (live Ollama if available, else skip live LLM check? No, require live or test deterministic + live!)
    ctx_res, res = open_page(1280)
    res.goto(url + "/#account")
    res.get_by_label("Username").fill("resident1")
    res.get_by_label("Password", exact=True).fill(secret)
    res.get_by_role("button", name="Sign in", exact=True).click()
    expect(res.locator(".sync a")).to_contain_text("resident1")

    ctx_off, off = open_page(1280)
    off.goto(url + "/#account")
    off.get_by_label("Username").fill("officer1")
    off.get_by_label("Password", exact=True).fill(secret)
    off.get_by_role("button", name="Sign in", exact=True).click()
    expect(off.locator(".sync a")).to_contain_text("officer1")

    # Test real live Ollama extraction + confirmation + GPS + live officer visibility
    res.get_by_role("link", name="Copilot").click()
    expect(res.get_by_role("heading", name="What can I help with?")).to_be_visible()
    # Keyboard navigation check across Copilot form
    res.locator("#copilot-question").focus()
    assert res.evaluate("document.activeElement?.id === 'copilot-question'")
    res.locator("#copilot-question").fill(
        "There is a large pothole outside Ruia College in Matunga, and it has been causing water accumulation."
    )
    res.get_by_role("button", name="Ask FixTrace").click()
    expect(res.get_by_text("Complaint draft")).to_be_visible(timeout=45000)
    expect(res.get_by_role("button", name="Confirm and submit complaint")).to_be_disabled()
    # Attach optional GPS coordinates and verify extra="forbid" accepts submission cleanly
    res.get_by_role("button", name="Use my current location").click()
    expect(res.get_by_role("button", name="Remove coordinates")).to_be_visible()
    shot(res, "copilot-preview-desktop")
    res.get_by_label("I reviewed this report and want to submit it.").check()
    expect(res.get_by_role("button", name="Confirm and submit complaint")).to_be_enabled()
    res.get_by_role("button", name="Confirm and submit complaint").click()
    expect(res.locator(".notice")).to_be_visible()
    expect(res.locator(".notice")).to_contain_text("Report submitted")
    ref = res.locator(".notice code").inner_text()
    assert ref.startswith("FT-") and len(ref) == 23
    shot(res, "copilot-submitted-desktop")

    # Resident tracking + My reports + Officer queue live sync
    res.get_by_role("link", name="View live tracking →").click()
    expect(res.locator(".summary h2")).to_have_text("Reported")
    res.get_by_role("link", name="My reports").click()
    expect(res.locator("a.entry").filter(has_text=ref)).to_be_visible()
    expect(off.locator(".row").filter(has_text=ref)).to_be_visible(timeout=10000)
    print("PASS live Copilot extraction, GPS confirmation, tracking link, workspace & officer sync", flush=True)

    # 3. Officer cannot see confirm button or call copilot/confirm
    off.get_by_role("link", name="Copilot").click()
    off.locator("#copilot-question").fill("There is a pothole on Lake Road near Central Library.")
    off.get_by_role("button", name="Ask FixTrace").click()
    expect(off.get_by_text("Complaint draft")).to_be_visible(timeout=45000)
    expect(off.get_by_text("Sign in as a resident to confirm and submit. No report has been created.")).to_be_visible()
    expect(off.get_by_role("button", name="Confirm and submit complaint")).to_have_count(0)
    assert off.request.post(
        url + "/api/copilot/confirm",
        data={
            "confirmed": True,
            "report": {
                "request_id": str(uuid4()),
                "category": "Pothole",
                "street": "Lake Road",
                "landmark": "Central Library",
                "description": "Unauthorized officer submit attempt",
            },
        },
    ).status == 403
    print("PASS officer UI and backend confirmation blocked", flush=True)

    ctx_res.close()
    ctx_off.close()
    browser.close()
    assert not errors, errors
    print("PASS zero browser errors across Copilot browser audit", flush=True)
