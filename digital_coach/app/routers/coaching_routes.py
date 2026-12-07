import uuid

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import select

from app.dependencies import DbDep, get_locale, require_user, template_extras, verify_csrf
from app.i18n import t
from app.models import CoachingSession, Entitlement, User
from app.services.analytics import track_event
from app.services.coaching import CoachingError, generate_summary, get_session_for_user, process_user_message, start_session
from app.templating import templates

router = APIRouter(tags=["coaching"])


def _start_session(db, user, entitlement_id: uuid.UUID) -> CoachingSession:
    ent = db.scalar(select(Entitlement).where(Entitlement.id == entitlement_id, Entitlement.user_id == user.id))
    if not ent:
        raise HTTPException(status_code=404)
    return start_session(db, user, ent)


@router.post("/sessions/start/{entitlement_id}")
def start_coaching_session_post(
    entitlement_id: uuid.UUID, db: DbDep, user: User = Depends(require_user), _: None = Depends(verify_csrf)
):
    session = _start_session(db, user, entitlement_id)
    return RedirectResponse(url=f"/coach/{session.id}", status_code=303)


@router.get("/coach/{session_id}", response_class=HTMLResponse)
def coach_ui(session_id: uuid.UUID, request: Request, db: DbDep, user: User = Depends(require_user)):
    session = get_session_for_user(db, session_id, user.id)
    if not session:
        raise HTTPException(status_code=404)
    ent = db.get(Entitlement, session.entitlement_id)
    locale = get_locale(request, user)
    err = request.query_params.get("error")
    return templates.TemplateResponse(
        request,
        "coach.html",
        {
            "user": user,
            "locale": locale,
            "t": lambda k: t(locale, k),
            "session": session,
            "remaining": ent.messages_remaining if ent else 0,
            "low_notice": ent and ent.messages_remaining <= 5,
            "error_message": t(locale, "error_ai") if err == "ai" else None,
            **template_extras(user),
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
    _: None = Depends(verify_csrf),
):
    session = get_session_for_user(db, session_id, user.id)
    if not session:
        raise HTTPException(status_code=404)
    try:
        await process_user_message(db, session, text, idempotency_key)
        return RedirectResponse(url=f"/coach/{session_id}", status_code=303)
    except CoachingError:
        return RedirectResponse(url=f"/coach/{session_id}?error=ai", status_code=303)


@router.post("/coach/{session_id}/finish")
def finish_early(
    session_id: uuid.UUID, db: DbDep, user: User = Depends(require_user), _: None = Depends(verify_csrf)
):
    session = get_session_for_user(db, session_id, user.id)
    if session:
        session.finished_early = True
        db.commit()
    return RedirectResponse(url=f"/coach/{session_id}/summary", status_code=303)


@router.get("/coach/{session_id}/summary", response_class=HTMLResponse)
def summary_page(session_id: uuid.UUID, request: Request, db: DbDep, user: User = Depends(require_user)):
    session = get_session_for_user(db, session_id, user.id)
    if not session:
        raise HTTPException(status_code=404)
    locale = get_locale(request, user)
    return templates.TemplateResponse(
        request,
        "summary.html",
        {
            "user": user,
            "locale": locale,
            "t": lambda k: t(locale, k),
            "session": session,
            "summary": session.summary_json if session else {},
            **template_extras(user),
        },
    )


@router.post("/coach/{session_id}/summary")
async def summary_generate(
    session_id: uuid.UUID,
    db: DbDep,
    user: User = Depends(require_user),
    _: None = Depends(verify_csrf),
):
    session = get_session_for_user(db, session_id, user.id)
    if not session:
        raise HTTPException(status_code=404)
    if not session.summary_json:
        try:
            await generate_summary(db, session)
            track_event(db, "session_completed", user_id=user.id, properties={"session_id": str(session.id)})
        except CoachingError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    return RedirectResponse(url=f"/coach/{session_id}/summary", status_code=303)


@router.get("/coach/{session_id}/feedback", response_class=HTMLResponse)
def feedback_page(session_id: uuid.UUID, request: Request, db: DbDep, user: User = Depends(require_user)):
    session = get_session_for_user(db, session_id, user.id)
    if not session:
        raise HTTPException(status_code=404)
    locale = get_locale(request, user)
    return templates.TemplateResponse(
        request,
        "feedback.html",
        {
            "user": user,
            "locale": locale,
            "session": session,
            "t": lambda k: t(locale, k),
            **template_extras(user),
        },
    )


@router.post("/coach/{session_id}/feedback")
def feedback_submit(
    session_id: uuid.UUID,
    db: DbDep,
    user: User = Depends(require_user),
    rating: int = Form(...),
    benefit: str = Form(""),
    _: None = Depends(verify_csrf),
):
    session = get_session_for_user(db, session_id, user.id)
    if not session:
        raise HTTPException(status_code=404)
    session.satisfaction_rating = rating
    session.reported_benefit = benefit[:500]
    db.commit()
    track_event(
        db,
        "satisfaction_rating",
        user_id=user.id,
        properties={"rating": rating, "has_benefit": bool(benefit.strip())},
    )
    return RedirectResponse(url="/account", status_code=303)