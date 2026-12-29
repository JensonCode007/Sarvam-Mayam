"""Sign-in with access keys. Without MAYAM_TOKENS the studio has one local user."""
import hmac

from fastapi import HTTPException, Request

from .config import setting

COOKIE = "mayam_key"
LOCAL = "local"


def users():
    """MAYAM_TOKENS holds name:key pairs separated by commas."""
    pairs = [p.strip().partition(":") for p in setting("MAYAM_TOKENS").split(",") if p.strip()]
    table = {name.strip(): key.strip() for name, _, key in pairs}
    if len(table) != len(pairs) or any(not n or n == LOCAL or len(k) < 24 for n, k in table.items()):
        raise ValueError("MAYAM_TOKENS needs unique name:key pairs with keys of 24 or more characters")
    return table


def match(key):
    found = None
    for name, expected in users().items():
        if hmac.compare_digest(key.encode(), expected.encode()):
            found = name
    return found


def user(request: Request):
    if not users():
        return LOCAL
    scheme, _, key = request.headers.get("authorization", "").partition(" ")
    name = match(key if scheme.lower() == "bearer" else request.cookies.get(COOKIE, ""))
    if not name:
        raise HTTPException(401, "Sign in with your access key", {"WWW-Authenticate": "Bearer"})
    return name
