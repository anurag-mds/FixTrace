"""Server-side sessions and account provisioning. Role never comes from a public form."""
import hashlib
import secrets
import sqlite3
import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .storage import database, audit, digest

router = APIRouter(prefix="/api")
TTL = 8 * 3600
COOKIE = "fixtrace_session"


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]{2,39}$")
    password: SecretStr = Field(min_length=12, max_length=128)


def password_hash(value, salt):
    return hashlib.scrypt(value.encode(), salt=bytes.fromhex(salt), n=2**15,
                          r=8, p=3, maxmem=64*1024**2, dklen=32).hex()


def add_user(db, credentials, role, actor):
    name = credentials.name.lower()
    salt = secrets.token_hex(16)
    secret = credentials.password.get_secret_value()
    if len(secret.strip()) < 12:
        raise HTTPException(422, "Use a password of at least 12 characters.")
    encoded = salt + ":" + password_hash(secret, salt)
    try:
        db.execute("INSERT INTO users(name,password,role) VALUES(?,?,?)", (name, encoded, role))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Username unavailable.")
    audit(db, actor, "created " + role, name)
    return name


def identity(db, request, role=None):
    row = db.execute("""SELECT u.name,u.role FROM sessions s JOIN users u ON s.name=u.name
        WHERE s.hash=? AND s.expires>? AND u.active=1""",
        (digest(request.cookies.get(COOKIE, "")), int(time.time()))).fetchone()
    if role and not row:
        raise HTTPException(401, "Please sign in again.")
    if role and row["role"] != role:
        raise HTTPException(403, "This account does not have permission.")
    return dict(row) if row else None


def start_session(db, request, response, name):
    token = secrets.token_urlsafe(32)
    current = int(time.time())
    db.execute("DELETE FROM sessions WHERE hash=? OR expires<=?",
               (digest(request.cookies.get(COOKIE, "")), current))
    db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(token), name, current + TTL))
    response.set_cookie(COOKIE, token, httponly=True, secure=request.url.scheme=="https",
                        samesite="strict", max_age=TTL, path="/")
    audit(db, name, "signed in", name)
    return dict(db.execute("SELECT name,role FROM users WHERE name=?", (name,)).fetchone())


@router.post("/register")
def register(credentials: Credentials, request: Request, response: Response):
    with database() as db:
        name = add_user(db, credentials, "resident", credentials.name.lower())
        return start_session(db, request, response, name)


@router.post("/login")
def login(credentials: Credentials, request: Request, response: Response):
    name = credentials.name.lower()
    current = int(time.time())
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM login_limits WHERE started<=?", (current-300,))
        limit = db.execute("SELECT attempts FROM login_limits WHERE name=?", (name,)).fetchone()
        if limit and limit[0] >= 8:
            raise HTTPException(429, "Too many failed attempts. Try again in five minutes.")
        db.execute("""INSERT INTO login_limits VALUES(?,?,1)
                      ON CONFLICT(name) DO UPDATE SET attempts=attempts+1""", (name,current))
        row = db.execute("SELECT password FROM users WHERE name=? AND active=1", (name,)).fetchone()
    salt, expected = row[0].split(":") if row else (secrets.token_hex(16), "")
    if not secrets.compare_digest(password_hash(credentials.password.get_secret_value(), salt), expected):
        raise HTTPException(401, "Invalid username or password.")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM users WHERE name=? AND active=1", (name,)).fetchone():
            raise HTTPException(403, "Account disabled.")
        db.execute("DELETE FROM login_limits WHERE name=?", (name,))
        return start_session(db, request, response, name)


@router.get("/session")
def session(request: Request):
    with database() as db:
        return identity(db, request)


@router.post("/logout")
def logout(request: Request, response: Response):
    with database() as db:
        user = identity(db, request)
        db.execute("DELETE FROM sessions WHERE hash=?", (digest(request.cookies.get(COOKIE,"")),))
        if user:
            audit(db, user["name"], "signed out", user["name"])
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/admin/officers")
def create_officer(credentials: Credentials, request: Request):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        admin = identity(db, request, "administrator")
        return {"name": add_user(db, credentials, "officer", admin["name"])}


class Access(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool = Field(strict=True)


@router.post("/admin/officers/{name}")
def set_access(name: str, change: Access, request: Request):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        admin = identity(db, request, "administrator")
        if not db.execute("UPDATE users SET active=? WHERE role='officer' AND name=?",
                          (change.active, name)).rowcount:
            raise HTTPException(404, "Officer not found.")
        if not change.active:
            db.execute("DELETE FROM sessions WHERE name=?", (name,))
            for row in db.execute("SELECT ref FROM work WHERE assigned=?", (name,)).fetchall():
                audit(db, admin["name"], "released assignment", row[0])
            db.execute("UPDATE work SET assigned=NULL WHERE assigned=?", (name,))
        audit(db, admin["name"], "enabled" if change.active else "disabled", name)
        return {"ok": True}
