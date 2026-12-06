import logging
import re

_TOKEN_IN_URL = re.compile(r"(/auth/verify\?token=)[^&\s\"']+", re.I)


class RedactAuthTokenFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        if "/auth/verify" in msg and "token=" in msg:
            record.msg = _TOKEN_IN_URL.sub(r"\1[REDACTED]", msg)
            record.args = ()
        return True