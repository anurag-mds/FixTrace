"""Upgrade synthetic pre-account data without ever copying the live database."""
import hashlib
import sqlite3
from support import env, headers, server, uuid4

ref = "FT-" + uuid4().hex[:20].upper()
token = str(uuid4())
timestamp = "2026-12-01T10:00:00+05:30"
with sqlite3.connect(env["FIXTRACE_DB"]) as db:
    db.executescript("""
        CREATE TABLE complaints(ref TEXT PRIMARY KEY, request_id TEXT UNIQUE NOT NULL,
          category TEXT NOT NULL, street TEXT NOT NULL, landmark TEXT NOT NULL,
          description TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE events(id INTEGER PRIMARY KEY, ref TEXT NOT NULL REFERENCES complaints(ref),
          status TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL);
    """)
    db.execute("INSERT INTO complaints VALUES(?,?,?,?,?,?,?,?)",
               (ref,hashlib.sha256(token.encode()).hexdigest(),"Pothole","Test","Gate",
                "Synthetic migration record","Repair Completed",timestamp))
    for step in ["Reported","Acknowledged","In Progress","Repair Completed"]:
        db.execute("INSERT INTO events(ref,status,note,at) VALUES(?,?,?,?)",
                   (ref,step,"Synthetic",timestamp))

with server() as client:
    assert client.get("/api/queue",headers=headers).json()[0]["ref"]==ref
    path="/api/reports/"+ref
    before=client.get(path).json()
    assert len(before["events"])==4
    assert client.post(path+"/observe",headers={"Authorization":"Bearer "+token},
                       json={"action":"confirm","version":4}).is_success
with server() as client:
    after=client.get(path).json()
    assert after["events"][:4]==before["events"] and after["status"]=="Verified"
    assert after["created"]==timestamp
    print("PASS pre-account SQLite migration, original browser access and repeated startup")
