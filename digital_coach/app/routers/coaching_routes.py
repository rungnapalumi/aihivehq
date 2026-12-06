import uuid

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from app.templating import templates
from sqlalchemy import select

from app.dependencies import DbDep, get_locale, require_user
from app.i18n import t
from app.models import CoachingSession, Entitlement, User
from app.services.analytics import track_event
from app.services.coaching import CoachingError, generate_summary, get_session_for_user, process_user_message, start_session

router = APIRouter(tags=["coaching"])


@router.post("/sessions/start/{entitlement_id}")
def start_coaching_session(entitlement_id: uuid.UUID, db: DbDep, user: User = Depends(require_user)):
    ent = db.scalar(
        select(Entitlement).where(Entitlement.id == entitlement_id, Entitlement.user_id == user.id)
    )
    if not ent:
        raise HTTPException(status_code=404)
    session = start_session(db, user, ent)
    track_event(db, "mode_selected", user_id=user.id, properties={"mode": ent.mode_slug})
    return RedirectResponse(url=f"/coach/{session.id}", status_code=303)


@router.get("/coach/{session_id}", response_class=HTMLResponse)
def coach_ui(session_id: uuid.UUID, request: Request, db: DbDep, user: User = Depends(require_user)):
    session = get_session_for_user(db, session_id, user.id)
    if not session:
        raise HTTPException(status_code=404)
    ent = db.get(Entitlement, session.entitlement_id)
    locale = get_locale(request, user)
    low_notice = ent and ent.messages_remaining <= 5
    return templates.TemplateResponse(
        request,
        "coach.html",
        {
            "user": user,
            "locale": locale,
            "t": lambda k: t(locale, k),
            "session": session,
            "remaining": ent.messages_remaining if ent else 0,
            "low_notice": low_notice,
        },
    )


@router.post("/api/sessions/{session_id}/messages")
async def post_message(
    session_id: uuid.UUID,
    db: DbDep,
    user: User = Depends(require_user),
    text: str = Form(...),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    session = get_session_for_user(db, session_id, user.id)
    if not session:
        raise HTTPException(status_code=404)
    try:
        msg = await process_user_message(db, session, text, idempotency_key)
    except CoachingError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    ent = db.get(Entitlement, session.entitlement_id)
    return {
        "status": msg.status.value,
        "assistant_text": msg.assistant_text,
        "credit_deducted": msg.credit_deducted,
        "messages_remaining": ent.messages_remaining if ent else 0,
    }


@router.post("/coach/{session_id}/message")
async def coach_form_message(
    session_id: uuid.UUID,
    db: DbDep,
    user: User = Depends(require_user),
    text: str = Form(...),
    idempotency_key: str = Form(...),
):
    session = get_session_for_user(db, session_id, user.id)
    if not session:
        raise HTTPException(status_code=404)
    try:
        await process_user_message(db, session, text, idempotency_key)
    except CoachingError:
        pass
    return RedirectResponse(url=f"/coach/{session_id}", status_code=303)


@router.post("/coach/{session_id}/finish")
def finish_early(session_id: uuid.UUID, db: DbDep, user: User = Depends(require_user)):
    session = get_session_for_user(db, session_id, user.id)
    if session:
        session.finished_early = True
        db.commit()
    return RedirectResponse(url=f"/coach/{session_id}/summary", status_code=303)


@router.get("/coach/{session_id}/summary", response_class=HTMLResponse)
async def summary_page(session_id: uuid.UUID, request: Request, db: DbDep, user: User = Depends(require_user)):
    session = get_session_for_user(db, session_id, user.id)
    if not session:
        raise HTTPException(status_code=404)
    locale = get_locale(request, user)
    if not session.summary_json:
        try:
            await generate_summary(db, session)
            track_event(db, "session_completed", user_id=user.id, properties={"session_id": str(session.id)})
        except CoachingError:
            pass
    session = get_session_for_user(db, session_id, user.id)
    return templates.TemplateResponse(
        request,
        "summary.html",
        {
            "user": user,
            "locale": locale,
            "t": lambda k: t(locale, k),
            "session": session,
            "summary": session.summary_json if session else {},
        },
    )