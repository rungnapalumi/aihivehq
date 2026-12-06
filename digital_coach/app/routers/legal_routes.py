from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.dependencies import get_current_user, get_locale, template_extras
from app.templating import templates

router = APIRouter(prefix="/legal", tags=["legal"])


@router.get("/privacy", response_class=HTMLResponse)
def privacy_draft(request: Request, user=Depends(get_current_user)):
    locale = get_locale(request, user)
    return templates.TemplateResponse(
        request,
        "legal_page.html",
        {"title": "DRAFT Privacy Notice", "locale": locale, "user": user, **template_extras(user)},
    )


@router.get("/terms", response_class=HTMLResponse)
def terms_draft(request: Request, user=Depends(get_current_user)):
    locale = get_locale(request, user)
    return templates.TemplateResponse(
        request,
        "legal_page.html",
        {"title": "DRAFT Terms of Service", "locale": locale, "user": user, **template_extras(user)},
    )


@router.get("/refund", response_class=HTMLResponse)
def refund_draft(request: Request, user=Depends(get_current_user)):
    locale = get_locale(request, user)
    return templates.TemplateResponse(
        request,
        "legal_page.html",
        {"title": "DRAFT Refund Policy", "locale": locale, "user": user, **template_extras(user)},
    )