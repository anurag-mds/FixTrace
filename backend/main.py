from contextlib import contextmanager
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import sqlite3
from typing import Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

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
    """)


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Report(Input):
    request_id: UUID
    category: Literal["Pothole", "Garbage accumulation", "Broken streetlight",
                      "Water leakage", "Drainage problem", "Other"]
    street: str = Field(min_length=2, max_length=120)
    landmark: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=5, max_length=800)


class Update(Input):
    status: str
    note: str = Field(min_length=3, max_length=500)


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
    return result


@app.post("/api/reports")
def create(report: Report):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        token = str(report.request_id)
        previous = db.execute("SELECT ref FROM complaints WHERE request_id=?", (token,)).fetchone()
        if previous:
            record = detail(db, previous["ref"])
            if any(record[k] != v for k, v in report.model_dump(exclude={"request_id"}).items()):
                raise HTTPException(409, "Submission already used.")
            return record
        ref = "FT-" + secrets.token_hex(10).upper()
        at = now()
        db.execute("INSERT INTO complaints VALUES(?,?,?,?,?,?,?,?)",
                   (ref, token, report.category, report.street, report.landmark,
                    report.description, STAGES[0], at))
        db.execute("INSERT INTO events(ref,status,note,at) VALUES(?,?,?,?)",
                   (ref, STAGES[0], "Resident report received.", at))
        return detail(db, ref)


@app.get("/api/reports/{ref}")
def read(ref: str):
    with database() as db:
        db.execute("BEGIN")
        return detail(db, ref.upper())


@app.get("/api/queue", dependencies=[Depends(officer)])
def queue():
    with database() as db:
        return [dict(r) for r in db.execute(
            "SELECT ref,category,street,landmark,description,status,created FROM complaints ORDER BY created DESC")]


@app.post("/api/reports/{ref}/status", dependencies=[Depends(officer)])
def advance(ref: str, update: Update):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        current = detail(db, ref)["status"]
        if update.status not in STAGES[STAGES.index(current)+1:STAGES.index(current)+2]:
            raise HTTPException(409, "Invalid transition. Refresh the queue.")
        db.execute("UPDATE complaints SET status=? WHERE ref=?", (update.status, ref))
        db.execute("INSERT INTO events(ref,status,note,at) VALUES(?,?,?,?)",
                   (ref, update.status, update.note, now()))
        return detail(db, ref)


app.mount("/", StaticFiles(directory=ROOT / "frontend/dist", html=True))

