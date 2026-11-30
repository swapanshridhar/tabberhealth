"""Wyze scales: weight, body fat and the rest of a weigh-in (muscle, water, bone, protein, visceral fat, BMR and
metabolic age, each as the scale estimated it) from a Wyze Scale, Scale S or Scale X, read where Wyze keeps them.

Wyze has no sign-in for other apps. This signs in the way Wyze's own app does, with the
person's Wyze email and password and a developer key they make at
developer-api-console.wyze.com (a key ID and an API key). The password and the key are used
for that sign-in and not kept: what is kept, sealed, is the access Wyze gives back and the
token that renews it. When renewing stops working, the connection asks for a sign-in again.

Sources: the open-source wyze-sdk (shauntarves/wyze-sdk 2.3.16: service/auth_service.py,
api_service.py, scale_service.py, pluto_service.py, signature/__init__.py), which worked
these out from Wyze's app; Wyze doesn't document them, so they can change without notice.
The Scale and Scale (JA.SC, JA.SC2) answer at the scale service, the Scale S and Scale X
(WL_SC2, WL_SC3) at the "pluto" one; both are asked, and whichever has readings answers.

Only the account holder's own readings are read (family_member_id is their Wyze user id),
not other family members weighed on the same scale.

The SDK's record (models/devices/scales.py, ScaleRecord) names the fields and says weight is in kg, and
no more. Muscle and bone are taken as kg too, the way weight is kept; one that can't be (more muscle than
the whole weight, more bone than a skeleton weighs) is left out rather than guessed at. Water and protein
are a share of the weight, %; visceral fat is the scale's rating, BMR kcal a day, metabolic age years.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.orm import Session

from .. import calc
from ..config import get_settings
from ..ingest.pipeline import _file_vitals
from ..ingest.structured import SVital
from ..models import ConnectionItem, Person
from . import net
from .oauth import SignInAgain

SOURCE = "wyze"
APP_ID = "9319141212m2ik"
APP_VERSION = "2.19.14"
SIGNING_SECRET = "wyze_app_secret_key_132"
LOGIN_API_KEY = "RckMFKbsds5p6QY3COEXc2ABwNTYY0q18ziEiSEm"  # the app's, sent with every sign-in
SC = "a626948714654991afd3c0dbd7cdb901"
SV_REFRESH = "d91914dd28b7492ab9dd17f7707d35a3"
FIRST_DAYS = 730  # the first check goes back two years
WINDOW = timedelta(days=90)  # asked for a season at a time
OVERLAP = timedelta(days=2)  # a weigh-in can reach Wyze a while after it was made, when the phone next syncs
PENDING = timedelta(minutes=10)  # how long a two-step sign-in waits for its code

HOSTS = {
    "auth": "https://auth-prod.api.wyze.com",
    "api": "https://api.wyzecam.com",
    "scale": "https://wyze-scale-service.wyzecam.com",
    "pluto": "https://wyze-pluto-service.wyzecam.com",
}


class WrongDetails(Exception):
    """Wyze didn't accept the email, password, key or code. Says so in plain words."""


def base(which: str) -> str:
    stand_in = get_settings().wyze_url.rstrip("/")
    return stand_in or HOSTS[which]


def bases() -> list[str]:
    return list(dict.fromkeys(base(k) for k in HOSTS))


def _md5(s: str) -> str:
    return hashlib.md5(s.encode()).hexdigest()  # noqa: S324 - Wyze's scheme, not a security choice of ours


def hash_password(password: str) -> str:
    """Wyze's own: MD5 three times. What is sent instead of the password itself."""
    return _md5(_md5(_md5(password)))


def _now_ms() -> int:
    return round(time.time() * 1000)


def _sign(token: str | None, text: str) -> str:
    key = _md5(f"{token}{SIGNING_SECRET if token else None}")
    return hmac.new(key.encode(), text.encode(), hashlib.md5).hexdigest()


def _app_headers(phone_id: str, token: str | None, signed: str) -> dict:
    now = _now_ms()
    out = {"appid": APP_ID, "appinfo": f"wyze_android_{APP_VERSION}", "phoneid": phone_id,
           "requestid": _md5(_md5(str(now))), "signature2": _sign(token, signed)}
    if token:
        out["access_token"] = token
    return out


def _said(answer: dict) -> str:
    """Wyze's own words for what went wrong, short, or nothing."""
    for k in ("description", "msg", "message"):
        v = answer.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()[:160]
    return ""


# ---------------------------------------------------------------- signing in


def _login(path: str, payload: dict, key_id: str, api_key: str, phone_id: str) -> dict:
    payload = {**payload, "nonce": str(_now_ms())}
    text = json.dumps(payload, separators=(",", ":"))
    headers = {**_app_headers(phone_id, None, text), "x-api-key": LOGIN_API_KEY, "keyid": key_id, "apikey": api_key}
    status, answer = net.post_json(f"{base('auth')}{path}", payload, headers=headers, compact=text)
    if status >= 400 or not isinstance(answer, dict):
        said = _said(answer)
        if status in (400, 401, 403):
            raise WrongDetails("Wyze didn’t accept that email, password or key" + (f": “{said}”." if said else ".") +
                               " Check them, and that the key hasn’t passed its year.")
        raise net.Failed(f"Wyze answered with an error ({status}).", status)
    return answer


def sign_in(email: str, password_hash: str, key_id: str, api_key: str, phone_id: str) -> dict:
    """Wyze's sign-in. Either access ({"access_token", "refresh_token", "user_id"}) or what a code is needed for:
    {"needs_code": "totp" | "sms", "mfa_type", "verification_id", "user_id"}."""
    answer = _login("/api/user/login", {"email": email, "password": password_hash}, key_id, api_key, phone_id)
    if answer.get("access_token"):
        return _access(answer)
    options = answer.get("mfa_options") or []
    if not options:
        raise WrongDetails("Wyze didn’t accept that sign-in" + (f": “{_said(answer)}”." if _said(answer) else "."))
    user_id = str(answer.get("user_id") or "")
    if "TotpVerificationCode" in options:
        apps = ((answer.get("mfa_details") or {}).get("totp_apps") or [{}])
        return {"needs_code": "totp", "mfa_type": "TotpVerificationCode", "verification_id": str(apps[0].get("app_id") or ""), "user_id": user_id}
    # Otherwise a text message: Wyze sends it when asked.
    params = {"mfaPhoneType": "Primary", "sessionId": str(answer.get("sms_session_id") or ""), "userId": user_id}
    payload = {"nonce": str(_now_ms())}
    text = json.dumps(payload, separators=(",", ":"))
    headers = {**_app_headers(phone_id, None, text), "x-api-key": LOGIN_API_KEY, "keyid": key_id, "apikey": api_key}
    status, sent = net.post_json(f"{base('auth')}/user/login/sendSmsCode", payload, headers=headers, params=params, compact=text)
    if status >= 400 or not sent.get("session_id"):
        raise net.Failed("Wyze couldn’t send the code by text message" + (f": “{_said(sent)}”." if _said(sent) else "."), status)
    return {"needs_code": "sms", "mfa_type": "PrimaryPhone", "verification_id": str(sent["session_id"]), "user_id": user_id}


def finish_sign_in(email: str, password_hash: str, key_id: str, api_key: str, phone_id: str, pending: dict, code: str) -> dict:
    answer = _login("/user/login", {"email": email, "password": password_hash, "mfa_type": pending["mfa_type"],
                                    "verification_id": pending["verification_id"], "verification_code": code.strip()},
                    key_id, api_key, phone_id)
    if not answer.get("access_token"):
        raise WrongDetails("Wyze didn’t accept that code. Try a new one.")
    return _access(answer)


def _access(answer: dict) -> dict:
    return {"access_token": str(answer["access_token"]), "refresh_token": str(answer.get("refresh_token") or ""),
            "user_id": str(answer.get("user_id") or "")}


def renew(conn) -> None:
    """New access from the renewing token, or SignInAgain when Wyze won't give it."""
    if not conn.refresh_token:
        raise SignInAgain()
    payload = {"refresh_token": conn.refresh_token, "sv": SV_REFRESH, "access_token": conn.access_token or "",
               "app_name": "com.hualai", "app_ver": f"com.hualai___{APP_VERSION}", "app_version": APP_VERSION,
               "phone_id": conn.endpoints.get("phone_id") or "", "phone_system_type": "2", "sc": SC, "ts": _now_ms()}
    status, answer = net.post_json(f"{base('api')}/app/user/refresh_token", payload)
    data = answer.get("data") if isinstance(answer.get("data"), dict) else {}
    if status in (400, 401, 403) or (status < 400 and not data.get("access_token")):
        raise SignInAgain()
    if status >= 400:
        raise net.Failed(f"Wyze answered with an error ({status}).", status)
    conn.access_token = str(data["access_token"])
    conn.refresh_token = str(data.get("refresh_token") or conn.refresh_token)
    conn.expires_at = None


# ---------------------------------------------------------------- readings


class _Expired(Exception):
    pass


def _range(conn, service: str, start_ms: int, end_ms: int) -> list[dict]:
    """One service's weigh-ins between two times. None of them for a scale it doesn't serve is an empty list."""
    params = {"family_member_id": conn.source_ref or "", "start_time": str(start_ms), "end_time": str(end_ms), "nonce": _now_ms()}
    if service == "pluto":
        params["forward"] = "0"
    signed = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    status, answer = net.get_signed(f"{base(service)}/plugin/{service}/get_record_range", params=params,
                                    headers=_app_headers(conn.endpoints.get("phone_id") or "", conn.access_token, signed))
    code = str(answer.get("code", ""))
    if status in (401, 403) or code in ("2001", "2002") or "token" in _said(answer).lower():
        raise _Expired()
    if status >= 400:
        raise net.Failed(f"Wyze answered with an error ({status}).", status)
    data = answer.get("data")
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict) and isinstance(data.get("data_list"), list):
        return [r for r in data["data_list"] if isinstance(r, dict)]
    raise net.Failed("Wyze answered in a form TabberHealth can’t read" + (f": “{_said(answer)}”." if _said(answer) else "."))


def _weigh_ins(conn, start_ms: int, end_ms: int) -> list[dict]:
    """Both services, a season at a time. One that refuses while the other answers is the other kind of scale."""
    out: list[dict] = []
    answered, problem = False, None
    for service in ("scale", "pluto"):
        t = start_ms
        try:
            while t < end_ms:
                upto = min(end_ms, t + int(WINDOW.total_seconds() * 1000))
                out += _range(conn, service, t, upto)
                t = upto
            answered = True
        except net.Failed as e:
            problem = problem or e
    if not answered and problem:
        raise problem
    return out


def _when(r: dict) -> datetime | None:
    v = r.get("measure_ts")
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if n > 1e11:  # milliseconds
        n /= 1000
    try:
        return datetime.fromtimestamp(n, UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _number(v) -> float | None:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


# field, metric, unit, decimals; and for a mass, the largest share of the weight it can be
MORE = (("muscle", "muscle_mass", "kg", 1, 0.95), ("body_water", "body_water", "%", 1, None), ("bone_mineral", "bone_mass", "kg", 2, 0.2),
        ("protein", "protein", "%", 1, None), ("body_vfr", "visceral_fat", "", 0, None), ("bmr", "bmr", "kcal", 0, None),
        ("metabolic_age", "metabolic_age", "years", 0, None))


def readings(records: list[dict], user_id: str | None) -> tuple[list[SVital], list[str]]:
    """Weight (kg, as Wyze keeps it), body fat (%) and the rest the scale worked out (MORE), from each of the
    account holder's own weigh-ins."""
    vitals: list[SVital] = []
    refs: list[str] = []
    for r in records:
        if user_id and str(r.get("family_member_id") or user_id) != user_id:
            continue  # someone else in the family on the same scale
        at = _when(r)
        if not at:
            continue
        kg = _number(r.get("weight"))
        if kg is not None and calc.possible("weight", round(kg, 2)):
            vitals.append(SVital("weight", round(kg, 2), None, "kg", at))
        fat = _number(r.get("body_fat"))
        if fat is not None and calc.possible("body_fat", round(fat, 1)):
            vitals.append(SVital("body_fat", round(fat, 1), None, "%", at))
        for field, metric, unit, digits, most in MORE:
            v = _number(r.get(field))
            if v is None or not calc.possible(metric, round(v, digits)):
                continue
            if most and (kg is None or v > kg * most):
                continue  # not a mass in kg, whatever it is
            vitals.append(SVital(metric, round(v, digits), None, unit, at))
        if r.get("data_id") is not None:
            refs.append(f"record/{r['data_id']}")
    return vitals, refs


def pull(db: Session, conn) -> str:
    """Bring in weigh-ins since the last check, renewing access once if Wyze says it ran out."""
    started = datetime.now(UTC)
    since = conn.cursor.get("since_ms") if conn.cursor else None
    start_ms = int(since or (started - timedelta(days=FIRST_DAYS)).timestamp() * 1000)
    end_ms = int(started.timestamp() * 1000)
    try:
        records = _weigh_ins(conn, start_ms, end_ms)
    except _Expired:
        renew(conn)
        db.commit()  # the renewed access is kept even if what follows fails: the old one no longer works
        try:
            records = _weigh_ins(conn, start_ms, end_ms)
        except _Expired:
            raise SignInAgain() from None
    vitals, refs = readings(records, conn.source_ref)
    added, _ = _file_vitals(db, db.get(Person, conn.person_id), vitals, SOURCE, conn.name)
    have = {ref for (ref,) in db.query(ConnectionItem.ref).filter(ConnectionItem.person_id == conn.person_id, ConnectionItem.source == SOURCE)}
    for ref in dict.fromkeys(refs):
        if ref not in have:
            db.add(ConnectionItem(person_id=conn.person_id, source=SOURCE, ref=ref[:200]))
    conn.cursor = {"since_ms": int((started - OVERLAP).timestamp() * 1000)}
    days = sorted({v.at.date() for v in vitals})
    return summarise(sum(added.values()), days[-1] if days else None, added.get("weight", 0))


def summarise(added: int, newest: date | None, weigh_ins: int | None = None) -> str:
    if not added:
        return "Nothing new."
    out = f"{added} reading{'' if added == 1 else 's'}"
    if weigh_ins and weigh_ins != added:
        out += f" from {weigh_ins} weigh-in{'' if weigh_ins == 1 else 's'}"
    return f"{out}, the newest {newest:%-d %b %Y}." if newest else f"{out}."


def new_phone_id() -> str:
    """Wyze asks each app install to name itself; this connection's own, kept with it."""
    return str(uuid.uuid4())
