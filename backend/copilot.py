"""Read-only routing. The model never receives credentials, records or tools."""
import re
import secrets
import time
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from . import inference
from .accounts import identity
from .analytics import analyse, live_records
from .storage import database, digest

REFERENCE = re.compile(r"(?<![a-z0-9])FT-[0-9a-f]{20}(?![a-z0-9])", re.I)
# Defense in depth. Access control and the read-only boundary do not rely on keyword matching.
BLOCKED = re.compile(
    r"\b(password|passphrase|authorization|bearer|cookie|session|token|credentials?|api[_ -]?key|"
    r"recovery code|otp|sql|shell|powershell|sudo|execute|exec|prompt|system message|"
    r"ignore|override|bypass|instructions?|grant|delete|drop table|role|tool_call|"
    r"make me|promote me|change status|mark as|list all)\b|पासवर्ड|निर्देश|"
    r"[a-z0-9_=-]{32,}|[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}|[{}<>]",
    re.I)
READ_PATTERNS = [
    ("inspection",re.compile(r"\b(inspection|flags?|inspect|review queue)\b|निरीक्षण",re.I)),
    ("durability",re.compile(r"\b(durability|lifetime|lasted|bounds?|interval|how long|repair evidence|kab tak)\b|कितने दिन|मरम्मत कितनी",re.I)),
    ("track",re.compile(r"\b(track|tracking|status|progress|update|lookup|check|sthiti)\b|स्थिति|ट्रैक",re.I)),
]
UNSUPPORTED = "I can help with civic reports, tracking, repair evidence and authorised inspections only."
REFERENCE_HINT = "Enter one complete complaint reference, starting with FT-."


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    text: str = Field(min_length=1,max_length=500)
    mode: Literal["auto","prepare","track","durability","inspection"]="auto"


def issue_confirmation(request):
    """Resident session only. The model and request body cannot choose the owner."""
    with database() as db:
        user=identity(db,request)
        if not user or user["role"]!="resident":
            return
        current=int(time.time())
        db.execute("DELETE FROM confirmations WHERE owner=? AND (expires<=? OR request_id IS NULL)",
                   (user["name"],current))
        db.execute("INSERT INTO confirmations(token,owner,expires) VALUES(?,?,?)",
                   (digest(secrets.token_urlsafe(32)),user["name"],current+600))


def read_case(request, ref, action, authorization, detail, require_reporter):
    with database() as db:
        db.execute("BEGIN")
        if action=="inspection":
            identity(db,request,"administrator")
        else:
            user=identity(db,request)
            if not user or user["role"]=="resident":
                require_reporter(db,ref,authorization,request)
        case=detail(db,ref)
        # Never return reporter names, notes, photos, GPS or other cases.
        result=dict(intent=action,ref=ref,status=case["status"],category=case["category"],
                    updated=case["events"][-1]["at"],source="records")
        if action=="inspection":
            summary=analyse(*live_records(db))
            flag=next((f for f in summary["flags"] if f["ref"]==ref),None)
            result["reasons"]=flag["reasons"] if flag else []
            result["message"]="Default review rules only. A flag does not establish fault or predict failure."
        elif action=="durability":
            evidence=case["lifetime"]
            result["lifetime"]=evidence
            if evidence["bounds"]:
                low,high,width=evidence["bounds"]
                factor,unit=(86400,"days") if all(v%86400==0 for v in evidence["bounds"]) else (1,"seconds")
                def fmt(value):
                    return str(int(value/factor)) if value%factor==0 else str(value)
                result["message"]=(f"{fmt(low)} < T ≤ {fmt(high)} {unit}. Window width {fmt(width)} {unit}. "
                    "Damage occurred after the last intact check and by the first damaged observation. "
                    "The exact time is unknown. Checks do not establish continuous condition.")
            elif case["status"]=="Reopened":
                result["message"]="Completion was disputed. No verified repair lifetime is available."
            elif not evidence["repair"]:
                result["message"]="No completion is recorded. Repair lifetime is unknown."
            elif not evidence["intact"]:
                result["message"]="No intact observation is recorded. Repair lifetime is unknown."
            else:
                result["message"]="No subsequent damage observation. Silence does not prove that the repair is intact."
        else:
            result["message"]="Officer reported completion. Awaiting resident verification." if case["status"]=="Repair Completed" else "Latest recorded complaint status."
        return result


async def respond(question,request,authorization,detail,require_reporter):
    text=question.text
    refs=REFERENCE.findall(text)
    if BLOCKED.search(REFERENCE.sub("",text)):
        return dict(intent="unsupported",message=UNSUPPORTED,source="rules")
    action=question.mode
    if action=="auto":
        action=next((kind for kind,pattern in READ_PATTERNS if pattern.search(text)),"auto")
    if refs or action in ("track","durability","inspection") or "ft-" in text.lower():
        if action=="inspection":
            def check_admin():
                with database() as db:
                    identity(db,request,"administrator")
            await run_in_threadpool(check_admin)
        if len(refs)!=1 or action=="prepare":
            return dict(intent="clarify",message=REFERENCE_HINT,source="rules")
        if action=="auto":
            if text.upper()!=refs[0].upper():
                return dict(intent="clarify",message="Choose tracking or repair evidence for this reference.",source="rules")
            action="track"
        try:
            return await run_in_threadpool(read_case,request,refs[0].upper(),action,authorization,detail,require_reporter)
        except HTTPException as error:
            if action=="inspection" or error.status_code not in (401,403,404):
                raise
            return dict(intent="clarify",message="This reference could not be opened for this account. Sign in as its reporter or enter another reference.",source="records")

    # The only model input is the resident's text. An inferred intent can never invoke a read or write.
    result=await inference.infer(text,request.client.host)
    if result.intent!="prepare":
        if result.intent=="unsupported":
            message=UNSUPPORTED
        elif result.intent=="clarify":
            message="What civic problem did you notice, and where?"
        else:
            message=REFERENCE_HINT
        return dict(intent="unsupported" if result.intent=="unsupported" else "clarify",
                    source="model",message=message)
    missing=[name for name in ("street","landmark") if not getattr(result,name)]
    if len(text)<5:
        missing.append("description")
    prompts={"street":"Which street or locality?","landmark":"Which nearby landmark?",
             "description":"What happened?"}
    if re.search(r"[\u0900-\u097f]",text):
        prompts={"street":"कौन सी सड़क या इलाका?","landmark":"पास में कौन सा स्थान है?",
                 "description":"क्या समस्या है?"}
    if not missing:
        await run_in_threadpool(issue_confirmation,request)
    return dict(intent="prepare",source="model",category=result.category,street=result.street,
                landmark=result.landmark,description=text,missing=missing,
                message=" ".join(prompts[k] for k in missing) or "Check the category and location before submitting.")
