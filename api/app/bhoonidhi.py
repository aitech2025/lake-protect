"""The Bhoonidhi connection check on the Satellites page (D-074).

The satellite worker does the searching and downloading (pipeline/lake_protect/integrations/bhoonidhi.py);
the API only checks, when the admin asks, that the State's account signs in and which collections it
can see. It signs in, lists the collections and logs out, so no session is left open. The account
comes from LP_BHOONIDHI_USER and LP_BHOONIDHI_PASSWORD and is never stored or shown.
"""
from __future__ import annotations

import httpx

from app.config import settings

DEFAULT_COLLECTIONS = ["ResourceSat-2A_LISS4-MX70_L2", "ResourceSat-2_LISS4-MX70_L2"]


def configured() -> bool:
    return bool(settings.bhoonidhi_user and settings.bhoonidhi_password)


def masked_user() -> str | None:
    u = settings.bhoonidhi_user or ""
    return None if not u else (u[:2] + "•" * max(1, len(u) - 4) + u[-2:] if len(u) > 4 else "•" * len(u))


def test(http: httpx.Client | None = None) -> dict:
    """Sign in, list the collections, log out. Returns {ok, collections, error}."""
    if not configured():
        return {"ok": False, "collections": [], "error": "No Bhoonidhi account is set up (LP_BHOONIDHI_USER, LP_BHOONIDHI_PASSWORD in .env)"}
    base = settings.bhoonidhi_url.rstrip("/")
    own = http is None
    http = http or httpx.Client(timeout=30)
    try:
        r = http.post(f"{base}/auth/token", json={"userId": settings.bhoonidhi_user, "password": settings.bhoonidhi_password,
                                                    "grant_type": "password"})
        if r.status_code != 200:
            reason = {401: "the user name or password was refused", 403: "the account already has its maximum sessions open",
                      429: "too many sign-ins from this address this hour"}.get(r.status_code, f"HTTP {r.status_code}")
            return {"ok": False, "collections": [], "error": f"Bhoonidhi sign-in failed: {reason}"}
        tokens = r.json()
        try:
            c = http.get(f"{base}/data/collections", headers={"Authorization": f"Bearer {tokens['access_token']}"})
            body = c.json() if c.status_code == 200 else {}
            ids = sorted(x.get("id") for x in body.get("collections", []) if x.get("id"))
            if c.status_code != 200:
                return {"ok": False, "collections": [], "error": f"Signed in, but the collections could not be listed (HTTP {c.status_code})"}
            return {"ok": True, "collections": ids, "error": None}
        finally:
            if tokens.get("refresh_token"):
                try:
                    http.post(f"{base}/auth/logout", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
                except httpx.HTTPError:
                    pass
    except httpx.HTTPError as exc:
        return {"ok": False, "collections": [], "error": f"Bhoonidhi cannot be reached ({type(exc).__name__}): it needs internet"}
    finally:
        if own:
            http.close()
