from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import sqlite3
from typing import Literal
from hashlib import sha256
import time

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, UUID4
from .lifetime import example, lifetime

ROOT = Path(__file__).resolve().parents[1]
DB = os.getenv("FIXTRACE_DB", str(ROOT / "backend/fixtrace.sqlite"))
KEY = os.getenv("FIXTRACE_KEY")
if not KEY:
    path = ROOT / ".officer-key"
    if not path.exists():
        with path.open("x") as file:
            file.write(secrets.token_urlsafe(18))
    KEY = path.read_text().strip()
if not KEY:
    raise RuntimeError("Empty officer key")

STAGES = ["Reported", "Acknowledged", "In Progress", "Repair Completed"]
app = FastAPI()


def digest(value):
    return sha256(str(value).encode()).hexdigest()


@contextmanager
def database():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            yield db
    finally:
        db.close()


with database() as db:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS complaints(
          ref TEXT PRIMARY KEY, request_id TEXT UNIQUE NOT NULL,
          category TEXT NOT NULL, street TEXT NOT NULL, landmark TEXT NOT NULL,
          description TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events(
          id INTEGER PRIMARY KEY, ref TEXT NOT NULL REFERENCES complaints(ref),
          status TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS history ON events(ref,id);
        CREATE TABLE IF NOT EXISTS recurrences(
          parent TEXT PRIMARY KEY REFERENCES complaints(ref),
          child TEXT UNIQUE NOT NULL REFERENCES complaints(ref)
        );
        CREATE TABLE IF NOT EXISTS recovery(
          ref TEXT PRIMARY KEY REFERENCES complaints(ref),
          hash TEXT NOT NULL, expires INTEGER NOT NULL,
          attempts INTEGER DEFAULT 0, window_start INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS grants(
          ref TEXT REFERENCES complaints(ref), hash TEXT NOT NULL,
          PRIMARY KEY(ref,hash)
        );
    """)
    # Existing P1 browsers retain their original UUID capability.
    db.execute("BEGIN IMMEDIATE")
    for row in db.execute("SELECT ref,request_id FROM complaints WHERE length(request_id)=36").fetchall():
        db.execute("UPDATE complaints SET request_id=? WHERE ref=?", (digest(row[1]), row[0]))


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Report(Input):
    request_id: UUID4
    category: Literal["Pothole", "Garbage accumulation", "Broken streetlight",
                      "Water leakage", "Drainage problem", "Other"]
    street: str = Field(min_length=2, max_length=120)
    landmark: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=5, max_length=800)


class Update(Input):
    status: str
    note: str = Field(min_length=3, max_length=500)


class Observation(Input):
    action: Literal["confirm", "dispute", "unchecked", "intact", "returned", "different"]
    version: int = Field(gt=0)
    reason: str = Field(default="", max_length=500)
    same_defect: bool = Field(default=False, strict=True)
    new_report: Report | None = None
    child_id: UUID4 | None = None


def officer(authorization: str = Header("")):
    if not secrets.compare_digest(authorization.encode(), ("Bearer " + KEY).encode()):
        raise HTTPException(401, "Invalid officer key.")


def now():
    return datetime.now(timezone.utc).isoformat()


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


def insert_report(db, report, at):
    ref = "FT-" + secrets.token_hex(10).upper()
    db.execute("INSERT INTO complaints VALUES(?,?,?,?,?,?,?,?)",
               (ref, digest(report.request_id), report.category, report.street, report.landmark,
                report.description, STAGES[0], at))
    db.execute("INSERT INTO events(ref,status,note,at) VALUES(?,?,?,?)",
               (ref, STAGES[0], "Resident report received.", at))
    return ref


@app.post("/api/reports")
def create(report: Report):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        token = digest(report.request_id)
        previous = db.execute("SELECT ref FROM complaints WHERE request_id=?", (token,)).fetchone()
        if previous:
            record = detail(db, previous["ref"])
            if any(record[k] != v for k, v in report.model_dump(exclude={"request_id"}).items()):
                raise HTTPException(409, "Submission already used.")
            return record
        return detail(db, insert_report(db, report, now()))


@app.get("/api/reports/{ref}")
def read(ref: str):
    with database() as db:
        db.execute("BEGIN")
        return detail(db, ref.upper())


@app.get("/api/queue", dependencies=[Depends(officer)])
def queue():
    with database() as db:
        return [dict(r) for r in db.execute(
            """SELECT ref,category,street,landmark,description,status,created,
               EXISTS(SELECT 1 FROM recurrences WHERE child=ref) AS recurring,
               EXISTS(SELECT 1 FROM recurrences WHERE parent=ref OR child=ref) AS review
               FROM complaints ORDER BY created DESC""")]


@app.post("/api/reports/{ref}/status", dependencies=[Depends(officer)])
def advance(ref: str, update: Update):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        current = detail(db, ref)["status"]
        allowed = dict(zip(STAGES, STAGES[1:]))
        allowed["Reopened"] = "Acknowledged"
        if update.status != allowed.get(current):
            raise HTTPException(409, "Invalid transition. Refresh the queue.")
        db.execute("UPDATE complaints SET status=? WHERE ref=?", (update.status, ref))
        db.execute("INSERT INTO events(ref,status,note,at) VALUES(?,?,?,?)",
                   (ref, update.status, update.note, now()))
        return detail(db, ref)


@app.get("/api/example")
def demo(preset: Literal["A", "B", "C"] = "A"):
    return example(preset)


def require_reporter(db, ref, authorization):
    token = digest(authorization.removeprefix("Bearer "))
    owner = db.execute("SELECT request_id FROM complaints WHERE ref=?", (ref,)).fetchone()
    if not authorization.startswith("Bearer ") or not owner or not (
        secrets.compare_digest(token, owner[0]) or
        db.execute("SELECT 1 FROM grants WHERE ref=? AND hash=?", (ref, token)).fetchone()
    ):
        raise HTTPException(403, "Reporter access required.")


@app.post("/api/reports/{ref}/recovery")
def issue_code(ref: str, authorization: str = Header("")):
    from fastapi.responses import JSONResponse
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        require_reporter(db, ref, authorization)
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
                return {"ok": True}
            db.execute("UPDATE recovery SET attempts=?,window_start=? WHERE ref=?",
                       (attempts + 1, start, ref))
    raise HTTPException(403, "Invalid, used or expired code.")


@app.post("/api/reports/{ref}/observe")
def observe(ref: str, item: Observation, authorization: str = Header("")):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        require_reporter(db, ref, authorization)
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
                child = insert_report(db, new, at)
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
        db.execute("INSERT INTO events(ref,status,note,at) VALUES(?,?,?,?)", (ref, kind, note, at))
        try:
            return {"record": detail(db, ref), "created": child}
        except ValueError:
            raise HTTPException(409, "Invalid time order. Check server clock.")


app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))

