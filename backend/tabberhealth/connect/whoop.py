"""Whoop, through its developer API (v2): recovery, cycles, sleep, workouts and body measurements, as the same readings
and workouts a Whoop export file gives.

Sources: developer.whoop.com/docs/developing/oauth (sign-in, the offline scope
for refresh tokens, which change on each refresh), /docs/developing/pagination
(25 at a time, nextToken), /api and api.prod.whoop.com/developer/doc/openapi.json
(the fields), /docs/developing/rate-limiting (100 a minute).

Readings are one figure per day, the day of waking in the person's own time,
with the metric names, units, plausible ranges and source the export import
uses (ingest/whoop.py, calc.POSSIBLE), taken from there. Workouts go to
Exercise, named as the export names them (the start on the person's own
clock), so one brought in both ways is there once. Height, weight and the
max heart rate Whoop works out have no date: each is kept when it changes.

A connection made before TabberHealth asked for workouts and body
measurements can't read them: Whoop refuses, those are left out, and the
connection says to sign in again.

Whoop gives a name and no birth date. If the name doesn't fit the person,
nothing comes in until someone says the account is theirs.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import calc, exercise
from ..ingest import whoop as export
from ..ingest.pipeline import _file_vitals, person_verdict
from ..ingest.structured import SVital, on_day
from ..models import ConnectionItem, Person, Vital
from . import net, whoop_url

SOURCE = export.SOURCE
SCOPE = "offline read:profile read:recovery read:cycles read:sleep read:workout read:body_measurement"
# Asked for later than the rest: a connection signed in to before may not have them
MORE = {"workout": "read:workout", "body": "read:body_measurement"}
NEAR_KCAL = 4.184  # kJ in a kcal
MAX_PAGES = 40  # 1,000 of each, at 25 a page
FIRST_DAYS = 730  # the first check goes back two years
OVERLAP = timedelta(days=2)  # a score can arrive a while after the night it's for

# metric, unit, decimals: the export import's own, so a reading means the same whichever way it came
METRICS = {k: (metric, unit, digits) for k, (metric, unit, digits, _) in export.SPEC.items()}


def endpoints() -> dict:
    base = whoop_url()
    return {"authorize": f"{base}/oauth/oauth2/auth", "token": f"{base}/oauth/oauth2/token", "revoke": None,
            "auth_methods": ["client_secret_post"], "api": f"{base}/developer"}


def _local(at: str | None, offset: str | None) -> datetime | None:
    """A time Whoop gives, on the person's own clock where it says which that was."""
    if not at:
        return None
    try:
        t = datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if offset and offset != "Z":
        try:
            sign = 1 if offset[0] == "+" else -1
            h, m = offset[1:].split(":")
            t = t.astimezone(timezone(sign * timedelta(hours=int(h), minutes=int(m))))
        except (ValueError, IndexError):
            pass
    return t


def _local_day(at: str | None, offset: str | None) -> date | None:
    t = _local(at, offset)
    return t.date() if t else None


def profile_name(conn, token: str) -> str | None:
    p = net.get_json(f"{conn.endpoints['api']}/v2/user/profile/basic", token=token)
    name = " ".join(x for x in (p.get("first_name"), p.get("last_name")) if isinstance(x, str) and x.strip()).strip()
    conn.source_ref = str(p.get("user_id") or "")[:200] or None
    return name[:200] or None


def fits(person: Person, name: str | None) -> bool:
    """Is this Whoop account the person's? Whoop gives no birth date, so the name has to fit on its own."""
    return person_verdict(person, name, None)[0] == "match"


def _records(conn, token: str, path: str, start: str) -> list[dict]:
    out, params = [], {"limit": "25", "start": start}
    for _ in range(MAX_PAGES):
        page = net.get_json(f"{conn.endpoints['api']}/v2/{path}", params=params, token=token)
        out += [r for r in page.get("records") or [] if isinstance(r, dict)]
        nxt = page.get("next_token")
        if not nxt:
            break
        params = {"limit": "25", "start": start, "nextToken": str(nxt)}
    return out


def _scored(r: dict) -> dict | None:
    return r.get("score") if r.get("score_state") == "SCORED" and isinstance(r.get("score"), dict) else None


def readings(cycles: list[dict], sleeps: list[dict], recoveries: list[dict]) -> tuple[dict[tuple[str, date], float], list[str]]:
    """One figure per metric per day, and the ids of the records they came from."""
    values: dict[tuple[str, date], float] = {}
    refs: list[str] = []

    def put(key: str, day: date | None, v) -> None:
        metric, _, digits = METRICS[key]
        if day is None or not isinstance(v, int | float):
            return
        v = round(float(v), digits)
        if calc.possible(metric, v):
            values[(metric, day)] = v

    def asleep(s: dict) -> float:
        st = (_scored(s) or {}).get("stage_summary") or {}
        return sum(st.get(k) or 0 for k in ("total_light_sleep_time_milli", "total_slow_wave_sleep_time_milli", "total_rem_sleep_time_milli"))

    def hours(milli) -> float | None:
        return milli / 3_600_000 if isinstance(milli, int | float) else None

    woke: dict[str, date | None] = {}
    # shortest first, so when two nights end on one day (after travel) the longer one's figures are the ones kept
    for s in sorted(sleeps, key=asleep):
        sc = _scored(s)
        if not sc or s.get("nap"):
            continue  # a nap isn't the night's sleep
        day = woke[str(s.get("id"))] = _local_day(s.get("end"), s.get("timezone_offset"))
        st = sc.get("stage_summary") or {}
        if asleep(s):
            put("asleep", day, asleep(s) / 3_600_000)
            put("deep", day, hours(st.get("total_slow_wave_sleep_time_milli")))
            put("rem", day, hours(st.get("total_rem_sleep_time_milli")))
            put("light", day, hours(st.get("total_light_sleep_time_milli")))
            put("awake", day, hours(st.get("total_awake_time_milli")))
            put("disturbances", day, st.get("disturbance_count"))
        need = sc.get("sleep_needed") or {}
        parts = [need.get(k) for k in ("baseline_milli", "need_from_sleep_debt_milli", "need_from_recent_strain_milli", "need_from_recent_nap_milli")]
        if isinstance(parts[0], int | float):  # a recent nap takes some off
            put("need", day, hours(sum(p for p in parts if isinstance(p, int | float))))
        put("consistency", day, sc.get("sleep_consistency_percentage"))
        put("efficiency", day, sc.get("sleep_efficiency_percentage"))
        put("performance", day, sc.get("sleep_performance_percentage"))
        put("resp", day, sc.get("respiratory_rate"))
        refs.append(f"sleep/{s.get('id')}")
    started: dict[str, date | None] = {}
    for c in cycles:
        day = started[str(c.get("id"))] = _local_day(c.get("start"), c.get("timezone_offset"))
        put("steps", day, c.get("step_count"))
        if sc := _scored(c):
            put("strain", day, sc.get("strain"))
            if isinstance(sc.get("kilojoule"), int | float):
                put("energy", day, sc["kilojoule"] / NEAR_KCAL)
            if c.get("end"):  # a day still going has a strain that will still rise
                refs.append(f"cycle/{c.get('id')}")
    for r in recoveries:
        sc = _scored(r)
        if not sc:
            continue
        day = woke.get(str(r.get("sleep_id"))) or started.get(str(r.get("cycle_id")))
        put("recovery", day, sc.get("recovery_score"))
        put("rhr", day, sc.get("resting_heart_rate"))
        put("hrv", day, sc.get("hrv_rmssd_milli"))
        put("spo2", day, sc.get("spo2_percentage"))
        put("skin", day, sc.get("skin_temp_celsius"))
        refs.append(f"recovery/{r.get('cycle_id')}")
    return values, refs


def workouts(records: list[dict]) -> list[dict]:
    """Each workout, as Exercise keeps it: what the export file would give for it, and what Whoop measured once scored."""
    out = []
    for w in records:
        start, end = _local(w.get("start"), w.get("timezone_offset")), _local(w.get("end"), w.get("timezone_offset"))
        if not start or not end or not 0 < (end - start).total_seconds() / 60 <= exercise.MAX_MINUTES:
            continue
        sc = _scored(w) or {}
        zones = sc.get("zone_durations") or {}
        spans = [zones.get(f"zone_{n}_milli") for n in ("one", "two", "three", "four", "five")]
        metres = sc.get("distance_meter")
        kj = sc.get("kilojoule")
        out.append({
            # the export's name for a workout: when it started, on the person's own clock, to the second
            "external_id": start.strftime("%Y-%m-%d %H:%M:%S"), "started_at": start, "day": start.date(),
            "minutes": round((end - start).total_seconds() / 60), "kind": export.activity_kind(w.get("sport_name")),
            "activity": export.activity_name(w.get("sport_name")),
            "distance": round(metres / 1000, 2) if isinstance(metres, int | float) and metres > 0 else None, "distance_unit": "km",
            "strain": sc.get("strain"), "avg_hr": sc.get("average_heart_rate"), "max_hr": sc.get("max_heart_rate"),
            "energy": kj / NEAR_KCAL if isinstance(kj, int | float) else None,
            "zone_minutes": [s / 60_000 for s in spans] if all(isinstance(s, int | float) for s in spans) else None,
        })
    return out


def body(p: dict, last: dict[str, float]) -> list[SVital]:
    """Height, weight and max heart rate as set in Whoop, today, for each that differs from what Whoop last gave."""
    out = []
    for key, metric, unit, factor, digits in (("height_meter", "height", "cm", 100, 1), ("weight_kilogram", "weight", "kg", 1, 1),
                                              ("max_heart_rate", "max_heart_rate", "bpm", 1, 0)):
        v = p.get(key)
        if not isinstance(v, int | float) or isinstance(v, bool):
            continue
        v = round(v * factor, digits)
        if calc.possible(metric, v) and (metric not in last or round(last[metric], digits) != v):
            out.append(SVital(metric, v, None, unit, on_day(date.today()), summary=True))
    return out


def _allowed(conn, kind: str) -> bool:
    """Whether to ask for this at all: not when Whoop said which kinds this sign-in may read and it isn't one."""
    said = (conn.granted_scope or "").split()
    return not any(s.startswith("read:") for s in said) or MORE[kind] in said


def lacks(conn) -> list[str]:
    """What this connection couldn't read at its last check, because it was signed in to before TabberHealth asked."""
    return [k for k in (conn.cursor or {}).get("lacks", []) if k in MORE] if conn.service == "whoop" else []


def _optional(conn, kind: str, missing: list[str], get):
    if not _allowed(conn, kind):
        missing.append(kind)
        return None
    try:
        return get()
    except net.Failed as e:
        if e.status in (401, 403):  # this sign-in wasn't allowed it
            missing.append(kind)
            return None
        raise


def pull(db: Session, conn, token: str) -> str:
    started = datetime.now(UTC)
    since = conn.cursor.get("since") if conn.cursor else None
    start = since or (started - timedelta(days=FIRST_DAYS)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    cycles = _records(conn, token, "cycle", start)
    sleeps = _records(conn, token, "activity/sleep", start)
    recoveries = _records(conn, token, "recovery", start)
    values, refs = readings(cycles, sleeps, recoveries)
    missing: list[str] = []
    done = _optional(conn, "workout", missing, lambda: _records(conn, token, "activity/workout", start)) or []
    measures = _optional(conn, "body", missing, lambda: net.get_json(f"{conn.endpoints['api']}/v2/user/measurement/body", token=token))

    have = set(db.scalars(select(ConnectionItem.ref).where(ConnectionItem.person_id == conn.person_id, ConnectionItem.source == SOURCE)))
    # Filed as the export import files them: a day's figure from Whoop that Whoop later changes is corrected, never doubled.
    vitals = [SVital(metric, v, None, METRICS[_key(metric)][1], on_day(day), summary=True) for (metric, day), v in sorted(values.items(), key=lambda x: x[0][1])]
    here = {(v.metric, v.at) for v in db.scalars(select(Vital).where(Vital.person_id == conn.person_id, Vital.at.in_({x.at for x in vitals})))} if vitals else set()
    new_days = [day for (metric, day) in values if (metric, on_day(day)) not in here]
    if isinstance(measures, dict):
        last = {}
        for metric in ("height", "weight", "max_heart_rate"):
            v = db.scalar(select(Vital).where(Vital.person_id == conn.person_id, Vital.metric == metric, Vital.source == SOURCE)
                          .order_by(Vital.at.desc()).limit(1))
            if v:
                last[metric] = v.value
        changed = body(measures, last)
        vitals += changed
        new_days += [v.at.date() for v in changed]
    added, _ = _file_vitals(db, db.get(Person, conn.person_id), vitals, SOURCE, conn.name)
    new_workouts = sum(1 for w in workouts(done) if exercise.add_imported(db, conn.person_id, source=SOURCE, refresh=True, **w))
    for ref in dict.fromkeys(refs):
        if ref not in have:
            db.add(ConnectionItem(person_id=conn.person_id, source=SOURCE, ref=ref[:200]))
    conn.cursor = {"since": (started - OVERLAP).strftime("%Y-%m-%dT%H:%M:%S.000Z"), **({"lacks": missing} if missing else {})}
    return summarise(dict(added), new_days, new_workouts)


def _key(metric: str) -> str:
    return next(k for k, m in METRICS.items() if m[0] == metric)


def summarise(added: dict[str, int], days: list[date], new_workouts: int = 0) -> str:
    workouts_line = f"{new_workouts} workout{'' if new_workouts == 1 else 's'} added to Exercise." if new_workouts else ""
    if not added:
        return workouts_line or "Nothing new."
    n = len(set(days))
    out = f"{sum(added.values())} readings over {n} day{'' if n == 1 else 's'}"
    lo, hi = min(days), max(days)
    if hi >= date.today() - timedelta(days=1):
        out += f", from {lo:%-d %b %Y} to today" if lo < hi else ""
    else:
        out += f", from {lo:%-d %b %Y} to {hi:%-d %b %Y}" if lo < hi else f", on {lo:%-d %b %Y}"
    return f"{out}. {workouts_line}".strip()


def revoke(conn, token: str | None) -> bool:
    """Whoop's way of letting go of the app's access for this person."""
    if not token:
        return False
    try:
        net.delete(f"{conn.endpoints['api']}/v2/user/access", token=token)
        return True
    except (net.Failed, net.Refused):
        return False
