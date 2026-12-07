from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import settings

_serializer = URLSafeTimedSerializer(settings.secret_key, salt="csrf")


def generate_csrf_token(session_id: str = "anon") -> str:
    return _serializer.dumps({"sid": session_id})


def validate_csrf_token(token: str | None, expected_sid: str, max_age: int = 3600) -> bool:
    if not token:
        return False
    try:
        data = _serializer.loads(token, max_age=max_age)
        return data.get("sid") == expected_sid
    except (BadSignature, SignatureExpired):
        return False