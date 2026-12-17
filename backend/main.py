import os
import secrets
import sqlite3
from typing import Literal
import time

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, UUID4, StrictBool
from . import copilot, inference
from .lifetime import example, lifetime

from .storage import ROOT, database, digest, now, audit
from .accounts import router as accounts, identity
from .operations import router as operations, queue_rows, compressed_photo
from .analytics import router as analytics
KEY = os.getenv("FIXTRACE_KEY")

STAGES = ["Reported", "Acknowledged", "In Progress", "Repair Completed"]
app = FastAPI(docs_url=None, redoc_url=None)
app.include_router(accounts)
app.include_router(operations)
app.include_router(analytics)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail":"Check required fields, lengths and formats."}, status_code=422)


@app.middleware("http")
async def protect(request: Request, call_next):
    server_host = request.scope.get("server", ("",))[0]
    if request.url.hostname not in {"localhost", "127.0.0.1", "::1", server_host}:
        return JSONResponse({"detail":"Use the configured host address."}, status_code=403)
    if request.url.scheme != "https" and request.client.host not in ("127.0.0.1", "::1"):
        return JSONResponse({"detail":"Use HTTPS for network access."}, status_code=403)
    origin = request.headers.get("origin")
    if origin and origin != str(request.base_url).rstrip("/"):
        return JSONResponse({"detail":"Invalid origin."}, status_code=403)
    if int(request.headers.get("content-length","0")) > 2_100_000:
        return JSONResponse({"detail":"Attachment too large."}, status_code=413)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    return response


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Report(Input):
    request_id: UUID4
    category: Literal["Pothole", "Garbage accumulation", "Broken streetlight",
                      "Water leakage", "Drainage problem", "Other"]
    street: str = Field(min_length=2, max_length=120)
    landmark: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=5, max_length=800)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    photo: str | None = Field(default=None,max_length=2_000_000)


class Update(Input):
    status: str
    note: str = Field(min_length=3, max_length=500)
    photo: str | None = Field(default=None,max_length=2_000_000)


class Observation(Input):
    action: Literal["confirm", "dispute", "unchecked", "intact", "returned", "different"]
    version: int = Field(gt=0)
    reason: str = Field(default="", max_length=500)
    same_defect: bool = Field(default=False, strict=True)
    new_report: Report | None = None
    child_id: UUID4 | None = None


def legacy_mode(db, request):
    return bool(KEY and request.client.host=="127.0.0.1" and
                not db.execute("SELECT 1 FROM users WHERE role!='resident'").fetchone())


@app.get("/api/demo-enabled")
def demo_enabled(request: Request):
    with database() as db:
        return legacy_mode(db, request)


def officer(db, request, authorization):
    if legacy_mode(db, request) and secrets.compare_digest(authorization.encode(), ("Bearer "+KEY).encode()):
        return "demo officer"
    return identity(db, request, "officer")["name"]


def event(db, ref, kind, note, at, actor, photo=None):
    cursor = db.execute("INSERT INTO events(ref,status,note,at,actor) VALUES(?,?,?,?,?)",
                        (ref,kind,note,at,actor))
    if photo:
        db.execute("INSERT INTO photos VALUES(?,?)", (cursor.lastrowid,compressed_photo(photo)))
    audit(db,actor,kind,ref)


def detail(db, ref):
    row = db.execute("SELECT * FROM complaints WHERE ref=?", (ref,)).fetchone()
    if not row:
        raise HTTPException(404, "No complaint found. Check your reference.")
    result = dict(row)
    del result["request_id"]
    result["events"] = [dict(e) for e in db.execute(
        "SELECT status,note,at FROM events WHERE ref=? ORDER BY id", (ref,))]
    result["lifetime"] = lifetime(result["events"])
    for name, column, other in [("previous","child","parent"), ("linked","parent","child")]:
        link = db.execute(f"SELECT {other} FROM recurrences WHERE {column}=?", (ref,)).fetchone()
        result[name] = link[0] if link else None
    return result


def insert_report(db, report, at, owner=None, actor=None):
    if (report.latitude is None) != (report.longitude is None):
        raise HTTPException(422, "Provide both coordinates.")
    ref = "FT-" + secrets.token_hex(10).upper()
    db.execute("INSERT INTO complaints VALUES(?,?,?,?,?,?,?,?)",
               (ref, digest(report.request_id), report.category, report.street, report.landmark,
                report.description, STAGES[0], at))
    db.execute("INSERT INTO work(ref,owner,latitude,longitude) VALUES(?,?,?,?)",
               (ref,owner,report.latitude,report.longitude))
    event(db,ref,STAGES[0],"Resident report received.",at,actor or owner or "guest "+ref,report.photo)
    return ref


def save_report(db, report, request):
    token = digest(report.request_id)
    user = identity(db,request)
    if user and user["role"] != "resident":
        raise HTTPException(403,"This account does not have permission.")
    owner = user["name"] if user and user["role"]=="resident" else None
    expected = request.headers.get("x-reporter")
    if expected and expected != (owner or "-"):
        raise HTTPException(401,"Sign back into your account before retrying.")
    previous = db.execute("SELECT ref FROM complaints WHERE request_id=?", (token,)).fetchone()
    if previous:
        record = detail(db, previous["ref"])
        if (db.execute("SELECT owner FROM work WHERE ref=?", (record["ref"],)).fetchone()[0]!=owner or
            any(record[k] != v for k, v in report.model_dump(include={"category","street","landmark","description"}).items())):
            raise HTTPException(409, "Submission already used.")
        return record
    return detail(db, insert_report(db, report, now(), owner))


@app.post("/api/reports")
def create(report: Report, request: Request):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        return save_report(db, report, request)


@app.get("/api/reports/{ref}")
def read(ref: str, request: Request, since: int = -1):
    with database() as db:
        db.execute("BEGIN")
        if since > 0 and db.execute("SELECT count(*) FROM events WHERE ref=?", (ref.upper(),)).fetchone()[0] == since:
            return {"unchanged":True}
        result = detail(db, ref.upper())
        user = identity(db,request)
        if user and db.execute("SELECT 1 FROM work WHERE ref=? AND owner=?", (ref.upper(),user["name"])).fetchone():
            result["mine"] = True
        return result


@app.get("/api/queue")
def queue(request: Request, authorization: str = Header("")):
    with database() as db:
        officer(db,request,authorization)
        return queue_rows(db)


@app.post("/api/reports/{ref}/status")
def advance(ref: str, update: Update, request: Request, authorization: str = Header("")):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        actor = officer(db,request,authorization)
        current = detail(db, ref)["status"]
        assigned = db.execute("SELECT assigned FROM work WHERE ref=?", (ref,)).fetchone()[0]
        if assigned and actor != assigned:
            raise HTTPException(403,"Assigned to another officer.")
        if not assigned and actor!="demo officer":
            if current in ("Repair Completed","Verified"):
                raise HTTPException(409,"Work already completed.")
            db.execute("UPDATE work SET assigned=? WHERE ref=?", (actor,ref))
            audit(db,actor,"accepted responsibility",ref)
        if update.photo and update.status!="Repair Completed":
            raise HTTPException(422,"Photos are accepted at completion.")
        if update.status=="Progress note" and current in ("Acknowledged","In Progress"):
            event(db,ref,update.status,update.note,now(),actor)
            return detail(db,ref)
        allowed = dict(zip(STAGES, STAGES[1:]))
        allowed["Reopened"] = "Acknowledged"
        if update.status != allowed.get(current):
            raise HTTPException(409, "Invalid transition. Refresh the queue.")
        db.execute("UPDATE complaints SET status=? WHERE ref=?", (update.status, ref))
        event(db,ref,update.status,update.note,now(),actor,update.photo)
        return detail(db, ref)


@app.get("/api/example")
def demo(preset: Literal["A", "B", "C"] = "A"):
    return example(preset)


def require_reporter(db, ref, authorization, request):
    token = digest(authorization.removeprefix("Bearer "))
    user = identity(db, request)
    owner = db.execute("SELECT request_id,owner FROM complaints JOIN work USING(ref) WHERE ref=?", (ref,)).fetchone()
    if owner and user and owner["owner"]==user["name"]:
        return user["name"]
    if not authorization.startswith("Bearer ") or not owner or not (
        (not owner["owner"] and secrets.compare_digest(token, owner[0])) or
        db.execute("SELECT 1 FROM grants WHERE ref=? AND hash=?", (ref, token)).fetchone()
    ):
        raise HTTPException(403, "Reporter access required.")
    return "reporter "+ref


@app.post("/api/reports/{ref}/recovery")
def issue_code(ref: str, request: Request, authorization: str = Header("")):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        actor = require_reporter(db, ref, authorization, request)
        audit(db,actor,"issued transfer",ref)
        code = secrets.token_hex(16)
        db.execute("INSERT OR REPLACE INTO recovery(ref,hash,expires) VALUES(?,?,?)",
                   (ref, digest(code), int(time.time()) + 900))
    return JSONResponse({"code": code}, headers={"Cache-Control": "no-store"})


class Device(Input):
    credential: UUID4


@app.post("/api/reports/{ref}/recover")
def redeem(ref: str, device: Device, authorization: str = Header("")):
    # Code travels only in the Authorization header. Failed attempts must commit.
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM recovery WHERE ref=?", (ref,)).fetchone()
        current = int(time.time())
        if row and current < row["expires"]:
            start = row["window_start"]
            attempts = row["attempts"]
            if current >= start + 60:
                attempts, start = 0, current
            if attempts >= 5:
                raise HTTPException(429, "Too many attempts. Wait one minute.")
            if authorization.startswith("Bearer ") and secrets.compare_digest(
                digest(authorization[7:]), row["hash"]
            ):
                db.execute("INSERT OR IGNORE INTO grants VALUES(?,?)", (ref, digest(device.credential)))
                db.execute("DELETE FROM recovery WHERE ref=?", (ref,))
                audit(db,"reporter "+ref,"redeemed transfer",ref)
                return {"ok": True}
            db.execute("UPDATE recovery SET attempts=?,window_start=? WHERE ref=?",
                       (attempts + 1, start, ref))
    raise HTTPException(403, "Invalid, used or expired code.")


@app.post("/api/reports/{ref}/observe")
def observe(ref: str, item: Observation, request: Request, authorization: str = Header("")):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        actor = require_reporter(db, ref, authorization, request)
        owner = db.execute("SELECT owner FROM work WHERE ref=?", (ref,)).fetchone()[0]
        record = detail(db, ref)
        action = item.action
        allowed = {"Repair Completed": {"confirm", "unchecked", "dispute"},
                   "Verified": {"intact", "returned", "different"}}
        if (item.version != len(record["events"]) or record["linked"] or
                action not in allowed.get(record["status"], set())):
            raise HTTPException(409, "Record changed. Refresh before continuing.")
        if action == "dispute" and len(item.reason) < 3:
            raise HTTPException(422, "Explain what still needs work.")
        at = now()
        child = None
        if action in ("returned", "different"):
            new = item.new_report
            if action == "returned":
                if not item.same_defect or not item.child_id:
                    raise HTTPException(422, "Confirm this is the same defect.")
                new = Report(request_id=item.child_id, category=record["category"],
                             street=record["street"], landmark=record["landmark"],
                             description="Resident reported the same defect again. "+record["description"][:740])
            if not new:
                raise HTTPException(422, "Enter independent issue details.")
            try:
                child = insert_report(db,new,at,owner if action=="returned" or owner==actor else None,actor)
                if owner and owner!=actor and action=="returned":
                    db.execute("INSERT INTO grants VALUES(?,?)",(child,digest(new.request_id)))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Report already submitted.")
            if action == "returned":
                db.execute("INSERT INTO recurrences VALUES(?,?)", (ref, child))

        kind, note = {
            "confirm": ("Verified", "Resident confirmed repair."),
            "dispute": ("Reopened", item.reason),
            "unchecked": ("Unchecked", "Resident has not inspected the repair yet."),
            "intact": ("Still intact", "Resident observed the repair intact."),
            "returned": ("Damage observed", "Same defect reported again. Engineering review recommended."),
            "different": ("Different nearby problem", "Separate report filed. Original condition unknown.")
        }[action]
        if action in ("confirm", "dispute"):
            db.execute("UPDATE complaints SET status=? WHERE ref=?", (kind, ref))
        event(db,ref,kind,note,at,actor)
        try:
            result = detail(db, ref)
            if actor==owner:
                result["mine"]=True
            return {"record": result, "created": child}
        except ValueError:
            raise HTTPException(409, "Invalid time order. Check server clock.")


@app.get("/api/copilot/status")
async def copilot_status():
    return {"available":await inference.available(),"busy":inference.gate.locked(),
            "model":inference.MODEL,"timeout":inference.TIMEOUT}


@app.post("/api/copilot/ask")
async def copilot_ask(question:copilot.Question,request:Request,authorization:str=Header("")):
    return await copilot.respond(question,request,authorization,detail,require_reporter)


class Confirmation(Input):
    confirmed: StrictBool
    report: Report


@app.post("/api/copilot/confirm")
def copilot_confirm(item:Confirmation,request:Request):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        user=identity(db,request,"resident")
        if not item.confirmed:
            raise HTTPException(422,"Confirm the reviewed complaint first.")
        current=int(time.time())
        row=db.execute("""SELECT token,request_id FROM confirmations
            WHERE owner=? AND expires>? ORDER BY expires DESC, rowid DESC LIMIT 1""",
            (user["name"],current)).fetchone()
        marker=digest(item.report.request_id)
        if not row or row["request_id"] not in (None,marker):
            raise HTTPException(403,"This confirmation is invalid or expired.")
        saved=save_report(db,item.report,request)
        db.execute("UPDATE confirmations SET request_id=? WHERE token=?",(marker,row["token"]))
        return saved


app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))

