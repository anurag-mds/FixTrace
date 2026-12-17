"""WebMCP verification: separates native browser capability probe from mock document.modelContext harness."""
import os
from pathlib import Path
import secrets
import sys

from support import env, expect, server, shot, sync_playwright, url, uuid4

os.environ["FIXTRACE_DB"] = env["FIXTRACE_DB"]
sys.path.insert(0, str(Path.cwd()))
from backend.accounts import Credentials, add_user
from backend.storage import database

secret = secrets.token_urlsafe(22)
with database() as db:
    add_user(db, Credentials(name="admin1", password=secret), "administrator", "fixture")
    add_user(db, Credentials(name="officer1", password=secret), "officer", "fixture")
    add_user(db, Credentials(name="resident1", password=secret), "resident", "fixture")
    add_user(db, Credentials(name="resident2", password=secret), "resident", "fixture")

SHIM = """
(() => {
  const active = new Map();
  let duplicateError = null;
  let unregistrations = 0;
  window.__webmcpProbe = {
    get names() { return [...active.keys()].sort(); },
    get tools() { return Object.fromEntries([...active.entries()].map(([k, v]) => [k, {
      annotations: v.annotations,
      inputSchema: v.inputSchema,
      description: v.description
    }])); },
    get unregistrations() { return unregistrations; },
    get duplicateError() { return duplicateError; },
    async call(name, args) {
      const tool = active.get(name);
      if (!tool) throw new Error('Tool not registered: ' + name);
      const result = await tool.execute(args, { signal: new AbortController().signal });
      if (result && Array.isArray(result.content)) {
        const text = result.content.find(item => item.type === 'text')?.text;
        try { return JSON.parse(text); } catch { return text; }
      }
      return result;
    }
  };
  document.modelContext = {
    async registerTool(tool, options = {}) {
      if (window.__forceWebMcpFail) throw new Error('Simulated registration error');
      if (active.has(tool.name)) {
        duplicateError = 'Duplicate active registration: ' + tool.name;
        throw new Error(duplicateError);
      }
      active.set(tool.name, tool);
      if (options.signal) {
        options.signal.addEventListener('abort', () => {
          if (active.get(tool.name) === tool) {
            active.delete(tool.name);
            unregistrations++;
          }
        }, { once: true });
      }
    },
    waitForToolsUntil(promise) { return promise; }
  };
})();
"""

with server() as api, sync_playwright() as pw:
    # 1. Native browser check (NO mock shim injected)
    browser = pw.chromium.launch()
    native_ctx = browser.new_context(viewport={"width": 1280, "height": 850})
    native_page = native_ctx.new_page()
    native_errors = []
    native_page.on("pageerror", lambda e: native_errors.append(str(e)))
    native_page.goto(url)
    has_native = native_page.evaluate("() => typeof document.modelContext?.registerTool === 'function'")
    if has_native:
        expect(native_page.locator(".webmcp-status summary")).to_contain_text("Tools registered")
        print("NATIVE PASS Chromium exposes document.modelContext natively", flush=True)
    else:
        expect(native_page.locator(".webmcp-status summary")).to_contain_text("Browser support unavailable")
        print("NATIVE PASS Chromium lacks document.modelContext; fallback reports Browser support unavailable", flush=True)
    # Verify normal manual reporting works cleanly without WebMCP
    native_page.get_by_label("Street or locality").fill("Native Fallback Lane")
    native_page.get_by_label("Nearby landmark").fill("Town Hall")
    native_page.get_by_label("Description").fill("Water pipe leaking near curb.")
    native_page.get_by_role("button", name="Submit report").click()
    expect(native_page.get_by_text("Report submitted")).to_be_visible()
    seeded_ref = native_page.locator(".record code").inner_text()
    assert not native_errors, native_errors
    native_ctx.close()

    # 2. Mocked document.modelContext harness for full tool lifecycle, RBAC, validation & UI checks
    def open_shimmed(width=1280, fail_mode=False):
        ctx = browser.new_context(viewport={"width": width, "height": 850})
        ctx.add_init_script(("window.__forceWebMcpFail = true;\n" if fail_mode else "") + SHIM)
        p = ctx.new_page()
        p.set_default_timeout(12000)
        return ctx, p

    # 2a. Failure state check
    fail_ctx, fail_page = open_shimmed(1280, fail_mode=True)
    fail_page.goto(url)
    expect(fail_page.locator(".webmcp-status summary")).to_contain_text("Registration failed")
    fail_page.locator(".webmcp-status summary").click()
    expect(fail_page.locator(".webmcp-body [role=alert]")).to_contain_text("Simulated registration error")
    fail_ctx.close()
    print("MOCK PASS registration failure handled gracefully without breaking app", flush=True)

    # 2b. Public visitor tools & annotations & structured errors
    errors = []
    ctx, page = open_shimmed(1280)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(url)
    expect(page.locator(".webmcp-status summary")).to_contain_text("Tools registered · 3 tools")
    names = page.evaluate("() => window.__webmcpProbe.names")
    assert names == ["explain_repair_durability", "get_civic_categories", "track_civic_report"], names
    tools_meta = page.evaluate("() => window.__webmcpProbe.tools")
    assert tools_meta["get_civic_categories"]["annotations"]["readOnlyHint"] is True
    assert tools_meta["track_civic_report"]["annotations"]["untrustedContentHint"] is True
    cats = page.evaluate("() => window.__webmcpProbe.call('get_civic_categories', {})")
    assert cats["ok"] and "Pothole" in cats["categories"] and len(cats["categories"]) == 6, cats
    tracked = page.evaluate("r => window.__webmcpProbe.call('track_civic_report', {ref: r})", seeded_ref)
    assert tracked["ok"] and tracked["ref"] == seeded_ref and "request_id" not in str(tracked)
    durability = page.evaluate("r => window.__webmcpProbe.call('explain_repair_durability', {ref: r})", seeded_ref)
    assert durability["ok"] and durability["lowerBoundSeconds"] is None and "No officer repair completion" in durability["explanation"]
    # Invalid inputs produce structured errors
    for tool_name, bad_args in [
        ("get_civic_categories", {"unexpected": 1}),
        ("track_civic_report", {"ref": "bad-ref"}),
        ("explain_repair_durability", {"ref": seeded_ref, "extra": True}),
    ]:
        res = page.evaluate("([n, a]) => window.__webmcpProbe.call(n, a)", [tool_name, bad_args])
        assert res["ok"] is False and res["error"]["code"] == "invalid_arguments", (tool_name, res)
    print("MOCK PASS public tools, annotations, durability limitations, and invalid argument errors", flush=True)

    # 2c. Resident login -> 5 tools, prepare_civic_report populates editable draft without DB insert, ownership isolation
    page.goto(url + "/#account")
    page.get_by_label("Username").fill("resident1")
    page.get_by_label("Password", exact=True).fill(secret)
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.locator(".webmcp-status summary")).to_contain_text("Tools registered · 5 tools")
    res_names = page.evaluate("() => window.__webmcpProbe.names")
    assert res_names == [
        "explain_repair_durability",
        "get_civic_categories",
        "get_my_complaints",
        "prepare_civic_report",
        "track_civic_report",
    ], res_names
    assert "get_inspection_priorities" not in res_names
    # Confirm backend rejects resident from analytics
    assert page.request.get(url + "/api/analytics").status == 403
    # Confirm duplicate registration does not occur across navigation & polling
    for h in ("#report", "#track", "#copilot", "#account", "#report"):
        page.goto(url + "/" + h)
    page.wait_for_timeout(3000)
    assert page.evaluate("() => window.__webmcpProbe.duplicateError") is None

    with database() as db:
        before_count = db.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
    prep = page.evaluate("""() => window.__webmcpProbe.call('prepare_civic_report', {
        category: 'Pothole',
        street: 'College Avenue',
        landmark: 'North Gate',
        description: 'Deep pothole near bus bay'
    })""")
    assert prep["ok"] and prep["prepared"] and not prep["submitted"] and prep["confirmationRequired"] and prep["missing"] == [], prep
    with database() as db:
        assert db.execute("SELECT COUNT(*) FROM complaints").fetchone()[0] == before_count
    expect(page.get_by_label("Street or locality")).to_have_value("College Avenue")
    expect(page.get_by_label("Nearby landmark")).to_have_value("North Gate")
    expect(page.get_by_label("Description")).to_have_value("Deep pothole near bus bay")
    bad_prep = page.evaluate("() => window.__webmcpProbe.call('prepare_civic_report', {category: 'Unknown'})")
    assert bad_prep["ok"] is False and bad_prep["error"]["code"] == "invalid_arguments"
    # Resident confirms manually by clicking Submit report
    page.get_by_role("button", name="Submit report").click()
    expect(page.get_by_text("Report submitted")).to_be_visible()
    res_ref = page.locator(".record code").inner_text()
    mine = page.evaluate("() => window.__webmcpProbe.call('get_my_complaints', {})")
    assert mine["ok"] and mine["owner"] == "resident1" and [c["ref"] for c in mine["complaints"]] == [res_ref], mine
    bad_mine = page.evaluate("() => window.__webmcpProbe.call('get_my_complaints', {account: 'resident2'})")
    assert bad_mine["ok"] is False and bad_mine["error"]["code"] == "invalid_arguments"
    shot(page, "webmcp-resident-desktop")
    print("MOCK PASS resident tools, draft-only preparation, manual submit, ownership, no duplicate registration", flush=True)

    # 2d. Logout removes authenticated tools
    page.goto(url + "/#account")
    expect(page.locator(".webmcp-status summary")).to_contain_text("Tools registered · 5 tools")
    before_logout = page.evaluate("() => window.__webmcpProbe.unregistrations")
    page.get_by_role("button", name="Sign out").click()
    expect(page.locator(".webmcp-status summary")).to_contain_text("Tools registered · 3 tools")
    after_logout = page.evaluate("() => window.__webmcpProbe.names")
    assert after_logout == ["explain_repair_durability", "get_civic_categories", "track_civic_report"], after_logout
    unregistrations = page.evaluate("() => window.__webmcpProbe.unregistrations")
    assert unregistrations - before_logout >= 2, (before_logout, unregistrations)
    print("MOCK PASS logout aborts authenticated tool registrations", flush=True)

    # 2e. Resident2 sees only resident2 complaints (zero), never resident1
    page.get_by_label("Username").fill("resident2")
    page.get_by_label("Password", exact=True).fill(secret)
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.locator(".webmcp-status summary")).to_contain_text("Tools registered · 5 tools")
    mine2 = page.evaluate("() => window.__webmcpProbe.call('get_my_complaints', {})")
    assert mine2["ok"] and mine2["owner"] == "resident2" and mine2["complaints"] == [], mine2
    page.get_by_role("button", name="Sign out").click()
    expect(page.locator(".webmcp-status summary")).to_contain_text("Tools registered · 3 tools")

    # 2f. Officer gets only public tools (no resident or admin tools)
    page.get_by_label("Username").fill("officer1")
    page.get_by_label("Password", exact=True).fill(secret)
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.locator(".webmcp-status summary")).to_contain_text("Tools registered · 3 tools")
    assert page.evaluate("() => window.__webmcpProbe.names") == [
        "explain_repair_durability", "get_civic_categories", "track_civic_report"
    ]
    page.goto(url + "/#account")
    page.get_by_role("button", name="Sign out").click()
    expect(page.locator(".webmcp-status summary")).to_contain_text("Tools registered · 3 tools")

    # 2g. Administrator gets get_inspection_priorities (and not resident tools)
    page.get_by_label("Username").fill("admin1")
    page.get_by_label("Password", exact=True).fill(secret)
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.locator(".webmcp-status summary")).to_contain_text("Tools registered · 4 tools")
    admin_names = page.evaluate("() => window.__webmcpProbe.names")
    assert admin_names == [
        "explain_repair_durability", "get_civic_categories", "get_inspection_priorities", "track_civic_report"
    ], admin_names
    prios = page.evaluate("() => window.__webmcpProbe.call('get_inspection_priorities', {overdue: 14, grace: 3})")
    assert prios["ok"] and prios["total"] == 2 and "priorities" in prios, prios
    bad_prios = page.evaluate("() => window.__webmcpProbe.call('get_inspection_priorities', {radius: 0})")
    assert bad_prios["ok"] is False and bad_prios["error"]["code"] == "invalid_arguments"
    page.locator(".webmcp-status summary").click()
    expect(page.locator(".webmcp-body")).to_contain_text("get_inspection_priorities")
    shot(page, "webmcp-admin-desktop")
    ctx.close()

    # 2h. Mobile 390px responsiveness + expandable UI
    mctx, mpage = open_shimmed(390)
    mpage.goto(url)
    expect(mpage.locator(".webmcp-status summary")).to_contain_text("Tools registered · 3 tools")
    mpage.locator(".webmcp-status summary").click()
    expect(mpage.locator(".webmcp-body")).to_contain_text("Vs Civic Copilot")
    shot(mpage, "webmcp-mobile")
    mctx.close()

    assert not errors, errors
    browser.close()
    print("MOCK PASS role changes, admin inspection priorities, mobile layout, zero console errors", flush=True)
