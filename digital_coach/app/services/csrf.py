from itsdangerous import BadSignature, URLSafeTimedSerializer

from app.config import settings

_serializer = URLSafeTimedSerializer(settings.secret_key, salt="csrf")


def generate_csrf_token(session_id: str = "anon") -> str:
    return _serializer.dumps({"sid": session_id})


def validate_csrf_token(token: str | None, max_age: int = 3600) -> bool:
    if not token:
        return False
    try:
        _serializer.loads(token, max_age=max_age)
        return True
    except BadSignature:
        return False