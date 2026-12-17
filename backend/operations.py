"""Private operational data and incremental workspace snapshots."""
import base64
import binascii
from io import BytesIO

from fastapi import APIRouter, HTTPException, Request, Response
from PIL import Image, ImageOps, UnidentifiedImageError

from .accounts import identity
from .storage import database

router = APIRouter(prefix="/api")


def compressed_photo(value):
    if not value:
        return None
    try:
        raw = base64.b64decode(value, validate=True)
        if len(raw) > 1_500_000:
            raise ValueError()
        with Image.open(BytesIO(raw), formats=["JPEG","PNG","WEBP"]) as image:
            if image.width * image.height > 12_000_000 or getattr(image, "is_animated", False):
                raise ValueError()
            image.thumbnail((1280,1280))
            clean = ImageOps.exif_transpose(image).convert("RGB")
            clean.info.clear()
            out = BytesIO()
            clean.save(out, format="JPEG", quality=80)
            return out.getvalue()
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError, binascii.Error):
        raise HTTPException(422, "Use a valid JPEG, PNG or WebP under 1.5 MB and 12 megapixels.")


def queue_rows(db):
    return [dict(r) for r in db.execute("""
        SELECT c.ref,category,street,landmark,description,c.status,created,
               assigned,latitude,longitude,
               EXISTS(SELECT 1 FROM recurrences WHERE child=c.ref) AS recurring,
               EXISTS(SELECT 1 FROM recurrences WHERE parent=c.ref OR child=c.ref) AS review,
               (SELECT e.note FROM events e WHERE e.ref=c.ref ORDER BY e.id DESC LIMIT 1) AS latest,
               (SELECT p.event FROM photos p JOIN events e ON e.id=p.event
                WHERE e.ref=c.ref AND e.status='Reported' LIMIT 1) AS photo,
               (SELECT p.event FROM photos p JOIN events e ON e.id=p.event
                WHERE e.ref=c.ref AND e.status='Repair Completed' ORDER BY e.id DESC LIMIT 1) AS completion
        FROM complaints c JOIN work w ON c.ref=w.ref ORDER BY created DESC""")]


@router.get("/photos/{event}")
def photo(event: int, request: Request):
    with database() as db:
        identity(db, request, "officer")
        row = db.execute("SELECT content FROM photos WHERE event=?", (event,)).fetchone()
        if not row:
            raise HTTPException(404, "No photo")
        return Response(row[0], media_type="image/jpeg")


@router.get("/workspace")
def workspace(request: Request, since: int = -1):
    with database() as db:
        db.execute("BEGIN")
        user = identity(db, request)
        if not user:
            raise HTTPException(401, "Session ended. Sign in again.")
        name = user["name"]
        role = user["role"]
        if role == "resident":
            version = db.execute("""SELECT coalesce(max(e.id),0) FROM events e
                JOIN work w ON w.ref=e.ref WHERE w.owner=?""",(name,)).fetchone()[0]
        else:
            version = db.execute("SELECT coalesce(max(id),0) FROM audit").fetchone()[0]
        result = dict(user=user, version=version)
        if since == version:
            return result
        if role == "resident":
            result["reports"] = [dict(r) for r in db.execute("""
                SELECT c.ref,category,street,status,created FROM complaints c JOIN work w ON c.ref=w.ref
                WHERE w.owner=? ORDER BY created DESC""",(name,))]
            result["notifications"] = [dict(r) for r in db.execute("""
                SELECT e.id,e.ref,e.status,e.at,e.note FROM events e JOIN work w ON e.ref=w.ref
                WHERE w.owner=? AND e.status IN ('Acknowledged','In Progress','Repair Completed','Progress note')
                ORDER BY e.id DESC LIMIT 50""",(name,))]
        elif role == "officer":
            result["reports"] = queue_rows(db)
        else:
            result["officers"] = [dict(r) for r in db.execute(
                "SELECT name,active FROM users WHERE role='officer' ORDER BY name")]
            result["metrics"] = dict(db.execute("""
                SELECT count(*) AS total, count(*) FILTER(WHERE status='Verified') AS verified,
                  count(*) FILTER(WHERE status='Repair Completed') AS awaiting,
                  count(*) FILTER(WHERE status='Reopened') AS disputed,
                  (SELECT count(*) FROM recurrences) AS recurrences FROM complaints""").fetchone())
            result["reports"] = [dict(r) for r in db.execute("""
                SELECT c.ref,category,status,assigned,created FROM complaints c JOIN work w ON w.ref=c.ref
                WHERE status!='Verified' ORDER BY created""")]
            result["activity"] = [dict(r) for r in db.execute(
                "SELECT id,actor,action,target,at FROM audit ORDER BY id DESC LIMIT 25")]
        return result
