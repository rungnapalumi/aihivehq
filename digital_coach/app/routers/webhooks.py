from fastapi import APIRouter, Request

from app.dependencies import DbDep
from app.services.payments import handle_webhook

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/omise")
async def omise_webhook(request: Request, db: DbDep):
    body = await request.json()
    event_id = str(body.get("id") or body.get("key") or body.get("event_id") or "unknown")
    processed = handle_webhook(db, event_id=event_id, payload=body)
    return {"processed": processed}