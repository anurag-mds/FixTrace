from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
DB = os.getenv("FIXTRACE_DB", str(ROOT / "backend/fixtrace.sqlite"))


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
        CREATE TABLE IF NOT EXISTS users(
          name TEXT PRIMARY KEY, password TEXT NOT NULL, role TEXT NOT NULL,
          active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS sessions(
          hash TEXT PRIMARY KEY, name TEXT REFERENCES users(name), expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS login_limits(
          name TEXT PRIMARY KEY, started INTEGER, attempts INTEGER
        );
        CREATE TABLE IF NOT EXISTS work(
          ref TEXT PRIMARY KEY REFERENCES complaints(ref), owner TEXT REFERENCES users(name),
          assigned TEXT REFERENCES users(name), latitude REAL, longitude REAL
        );
        CREATE INDEX IF NOT EXISTS personal ON work(owner);
        CREATE TABLE IF NOT EXISTS photos(
          event INTEGER PRIMARY KEY REFERENCES events(id), content BLOB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit(
          id INTEGER PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
          target TEXT NOT NULL, at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS confirmations(
          token TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(name),
          expires INTEGER NOT NULL, request_id TEXT
        );
        CREATE INDEX IF NOT EXISTS changes ON audit(target,id);
        INSERT OR IGNORE INTO work(ref) SELECT ref FROM complaints;
    """)
    # Existing P1 browsers retain their original UUID capability.
    db.execute("BEGIN IMMEDIATE")
    if "actor" not in {r["name"] for r in db.execute("PRAGMA table_info(events)")}:
        db.execute("ALTER TABLE events ADD COLUMN actor TEXT NOT NULL DEFAULT 'legacy'")
    for row in db.execute("SELECT ref,request_id FROM complaints WHERE length(request_id)=36").fetchall():
        db.execute("UPDATE complaints SET request_id=? WHERE ref=?", (digest(row[1]), row[0]))


def now():
    return datetime.now(timezone.utc).isoformat()


def audit(db, actor, action, target):
    db.execute("INSERT INTO audit(actor,action,target,at) VALUES(?,?,?,?)",
               (actor, action, target, now()))
