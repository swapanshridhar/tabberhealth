"""A health system's records over SMART on FHIR (R4), as a standalone patient launch. Epic first, any SMART server.

The person pastes their health system's FHIR address. TabberHealth reads its
.well-known/smart-configuration for where to sign in, and asks only to read
the records it can show: lab results and readings (Observation), reports
(DiagnosticReport, with a report's PDF when its values don't come coded),
allergies, problems and vaccinations, plus offline_access if the server
offers refresh tokens. It also asks for procedures, visit notes, referrals and
the hospital's medicine list (MORE), and reads each only where the hospital's
answer says it was given: a household's registration made before these were
added to it doesn't have them, and the check goes on without them.

Who did a report and who read it are on the report, so they need no more
than that. Who ordered it, visits and care teams are other kinds of record:
those are asked for only if a household admin has switched that on, and read
only where the hospital's answer says this sign-in was given them.

What arrives goes the way an uploaded FHIR file does: put in a Bundle with
the Patient, kept as a document, read by ingest/structured.parse_fhir and
checked against the person by name and birth date. A record that doesn't
match waits for someone to say whose it is. Each resource is remembered by
its id, so the same one never comes in twice.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ingest import imaging, storage
from ..ingest.pipeline import person_verdict
from ..ingest.structured import VITAL_LOINC, fhir_profile_items
from ..ingest.uploads import add_document
from ..models import Connection, ConnectionItem, Document, ImagingStudy, Person, ProfileItem, Visit
from ..sealed import seal, unseal
from . import load, net

log = logging.getLogger("tabberhealth.connect")

RESOURCES = ("Patient", "Observation", "DiagnosticReport", "AllergyIntolerance", "Condition", "Immunization", "Binary")
WIDER = ("Practitioner", "CareTeam", "Encounter")  # asked for only when an admin has switched it on
# Always asked for, and read only where granted. ServiceRequest is a referral here, and the order behind a report when the
# admin's switch is on. MedicationStatement is a second medicine list few hospitals keep: not having it is never a gap.
# Organization and Location are only read for a clinic's or a place's name that a record links to without giving it.
MORE = ("Procedure", "DocumentReference", "ServiceRequest", "MedicationRequest", "MedicationStatement",
        "Appointment", "Coverage", "FamilyMemberHistory", "CarePlan", "Goal", "Device", "Organization", "Location")
MORE_WORDS = {"Procedure": "procedures and surgeries", "DocumentReference": "visit notes", "ServiceRequest": "referrals",
              "MedicationRequest": "the hospital’s medicine list", "MedicationStatement": "medicines the hospital was told about",
              "Appointment": "appointments", "Coverage": "the insurance it has on file", "FamilyMemberHistory": "family history",
              "CarePlan": "care plans", "Goal": "goals", "Device": "implants",
              "Organization": "clinics’ names", "Location": "places’ names"}
OPTIONAL = {"MedicationStatement", "Organization", "Location"}
SURGICAL = "387713003"  # SNOMED's surgical procedure: Epic's surgical history
REFERRAL = "3457005"  # SNOMED's patient referral
LONGITUDINAL = "38717003"  # SNOMED's longitudinal care plan: the one a patient sees. Epic needs a category to search care plans
SEARCHES = (("labs", "Observation", {"category": "laboratory"}), ("vitals", "Observation", {"category": "vital-signs"}),
            ("reports", "DiagnosticReport", {}), ("allergies", "AllergyIntolerance", {}), ("conditions", "Condition", {}),
            ("vaccinations", "Immunization", {}),
            ("procedures", "Procedure", {"category": SURGICAL}), ("notes", "DocumentReference", {"category": "clinical-note"}),
            ("smoking", "Observation", {"category": "social-history"}), ("family", "FamilyMemberHistory", {}),
            ("care_plans", "CarePlan", {"category": LONGITUDINAL}), ("goals", "Goal", {}), ("implants", "Device", {}))
SOFT = {"smoking"}  # a search of a kind every sign-in has that still mustn't stop the rest: a hospital may not keep it
PROFILE_KINDS = {"allergies", "conditions", "vaccinations", "procedures", "smoking", "family", "care_plans", "goals", "implants"}
NOT_YET = {"preparation", "in-progress", "on-hold"}  # a procedure that isn't done yet comes in when it is
NOTE_TYPES = ("application/pdf", "text/html", "text/rtf", "application/rtf", "text/plain")  # the note's own form first
DONE = {"final", "amended", "corrected"}  # a preliminary result can still change: it comes in when it's final
BP_PANELS = {"85354-9", "55284-4"}  # as parse_fhir reads them
MAX_PAGES = 20
MAX_PDFS = 25
MAX_LOOKUPS = 50  # orders and people read one by one, in one check
PEOPLE_DONE = "people_v1"  # in the cursor: reports already here have been gone through for who did them
_ID = re.compile(r"[A-Za-z0-9\-.]{1,200}")
OVERLAP = timedelta(days=1)  # ask again a little before the last check: anything already here is skipped by its id


def normalise_base(url: str) -> str:
    url = (url or "").strip()
    if not url.startswith("https://"):
        raise net.Refused("Paste the address that starts with https://.")
    return url.rstrip("/")


def source_key(conn: Connection) -> str:
    return f"smart {conn.base_url}"[:520]


def discover(base: str) -> dict:
    """Where this server signs people in, and what it supports, from its smart-configuration."""
    net.check_url(base)
    try:
        conf = net.get_json(base + "/.well-known/smart-configuration")
    except net.Failed as e:
        raise net.Failed("That address didn’t answer like a health system’s FHIR address. Check it was copied whole.") from e
    authorize, token = conf.get("authorization_endpoint"), conf.get("token_endpoint")
    if not isinstance(authorize, str) or not isinstance(token, str):
        raise net.Failed("That health system doesn’t say where to sign in, so TabberHealth can’t connect to it.")
    for url in (authorize, token, *([conf["revocation_endpoint"]] if isinstance(conf.get("revocation_endpoint"), str) else [])):
        net.check_url(url)
    methods = conf.get("code_challenge_methods_supported")
    if isinstance(methods, list) and methods and "S256" not in methods:
        raise net.Failed("That health system doesn’t offer the safe way of signing in that TabberHealth uses (PKCE).")
    caps = [c for c in conf.get("capabilities") or [] if isinstance(c, str)]
    return {"authorize": authorize, "token": token, "revoke": conf.get("revocation_endpoint") if isinstance(conf.get("revocation_endpoint"), str) else None,
            "capabilities": caps, "auth_methods": [m for m in conf.get("token_endpoint_auth_methods_supported") or [] if isinstance(m, str)],
            "last_updated": _last_updated(base)}


def _last_updated(base: str) -> list[str]:
    """Which resources can be asked for by when they last changed, so a check only brings what's new."""
    try:
        cs = net.get_json(base + "/metadata", accept="application/fhir+json")
    except (net.Failed, net.Refused):
        return []
    out = []
    for rest in cs.get("rest") or []:
        for r in rest.get("resource") or []:
            if any(p.get("name") == "_lastUpdated" for p in r.get("searchParam") or []):
                out.append(r.get("type"))
    return [t for t in out if t in (*RESOURCES, *MORE, *WIDER)]


def kinds(wider: bool = False) -> list[str]:
    """Every kind of record a sign-in asks for."""
    return [*RESOURCES, *MORE, *(WIDER if wider else ())]


def scope(endpoints: dict, wider: bool = False) -> str:
    """Read-only, the person's own records, only the kinds TabberHealth shows."""
    caps = endpoints.get("capabilities") or []
    v2_only = "permission-v2" in caps and "permission-v1" not in caps
    reads = [f"patient/{r}.{'rs' if v2_only else 'read'}" for r in kinds(wider)]
    return " ".join(["launch/patient", *reads, *(["offline_access"] if "permission-offline" in caps else [])])


def authorize_extra(conn: Connection) -> dict:
    return {"aud": conn.base_url}  # which FHIR server the access is for: Epic requires it


def finish(conn: Connection, tok: dict) -> None:
    patient = tok.get("patient")
    if not isinstance(patient, str) or not patient or "/" in patient:
        raise net.Failed("The health system didn’t say whose record this is, so TabberHealth can’t bring it in.")
    conn.source_ref = patient
    conn.endpoints = {**(conn.endpoints or {}), "asked": (conn.endpoints or {}).get("asking")}  # what this sign-in asked for


def lacks(conn: Connection) -> dict:
    """What this connection doesn't bring that it could: kinds it asked for and the hospital didn't give (the household's
    registration doesn't have them), and whether it was signed in to before TabberHealth asked for them at all."""
    if conn.service != "smart" or conn.status not in ("on", "held", "sign_in_again"):
        return {"lacks": [], "older": False}
    asked = (conn.endpoints or {}).get("asked")
    if asked is None:
        return {"lacks": [], "older": True}
    if conn.granted_scope is None:
        return {"lacks": [], "older": False}  # the hospital didn't say what it gave: each is tried, and none can be named
    given = granted(conn, MORE)
    return {"lacks": [k for k in MORE if k in asked and k not in given and k not in OPTIONAL], "older": False}


# ---------------------------------------------------------------- bringing records in


def _search(conn: Connection, token: str, rtype: str, params: dict, since: str | None) -> list[dict]:
    q = {"patient": conn.source_ref, **params}
    if since and rtype in (conn.endpoints.get("last_updated") or []):
        q["_lastUpdated"] = f"ge{since}"
    url, out = f"{conn.base_url}/{rtype}", []
    host = urlsplit(conn.base_url).netloc.lower()
    for _ in range(MAX_PAGES):
        page = net.get_json(url, params=q, token=token, accept="application/fhir+json")
        for e in page.get("entry") or []:
            r = e.get("resource") or {}
            if r.get("resourceType") == rtype and r.get("id"):
                out.append(r)
        nxt = next((ln.get("url") for ln in page.get("link") or [] if ln.get("relation") == "next"), None)
        if not nxt or urlsplit(nxt).netloc.lower() != host:
            break
        url, q = nxt, None
    return out


def granted(conn: Connection, among: tuple[str, ...] = WIDER) -> set[str]:
    """Which of these kinds of record this sign-in was actually given, by the hospital's own answer. None if it didn't say."""
    out = set()
    for s in (conn.granted_scope or "").split():
        if m := re.fullmatch(r"patient/(\*|\w+)\.(?:read|\*|c?r[uds]*)", s):
            out |= set(among) if m.group(1) == "*" else {m.group(1)} & set(among)
    return out


def may_read(conn: Connection) -> set[str]:
    """The newer kinds to ask this hospital for. One that didn't say what it gave is asked for each, and any it refuses
    is skipped."""
    return set(MORE) if conn.granted_scope is None else granted(conn, MORE)


def _ref(ref: dict | None, base: str) -> tuple[str, str] | None:
    """(type, id) of a reference to something on this same server."""
    url = str((ref or {}).get("reference") or "")
    if "://" in url and urlsplit(url).netloc.lower() != urlsplit(base).netloc.lower():
        return None
    parts = url.split("?")[0].rstrip("/").split("/")
    return (parts[-2], parts[-1]) if len(parts) >= 2 and _ID.fullmatch(parts[-1]) else None


class _Lookups:
    """Reading one order or person at a time, for what a sign-in was given. Any that can't be read is left out: this
    is extra detail, and a kind of record the hospital won't give must never stop results coming in."""

    def __init__(self, conn: Connection, token: str, can: set[str]) -> None:
        self.conn, self.token, self.can, self.seen, self.left = conn, token, can, {}, MAX_LOOKUPS

    def read(self, rtype: str, rid: str) -> dict | None:
        if rtype not in self.can or (rtype, rid) in self.seen or self.left <= 0:
            return self.seen.get((rtype, rid))
        self.left -= 1
        try:
            r = net.get_json(f"{self.conn.base_url}/{rtype}/{rid}", token=self.token, accept="application/fhir+json")
        except (net.Failed, net.Refused):
            r = None
        self.seen[(rtype, rid)] = r if r and r.get("resourceType") == rtype else None
        return self.seen[(rtype, rid)]

    def who(self, ref: dict | None) -> str | None:
        """A person's name as the record gives it, or from their own record if it gives only a link to it."""
        if (ref or {}).get("display"):
            return ref["display"].strip()[:200]
        target = _ref(ref, self.conn.base_url)
        p = self.read("Practitioner", target[1]) if target and target[0] == "Practitioner" else None
        n = ((p or {}).get("name") or [{}])[0]
        return (n.get("text") or " ".join([*n.get("given", []), n.get("family", "")]).strip() or None) if p else None

    def place(self, ref: dict | None) -> str | None:
        """A clinic's or a place's name as the record gives it, or from its own record if it gives only a link to it."""
        if ((ref or {}).get("display") or "").strip():
            return ref["display"].strip()[:200]
        target = _ref(ref, self.conn.base_url)
        r = self.read(target[0], target[1]) if target and target[0] in ("Organization", "Location") else None
        return ((r or {}).get("name") or "").strip()[:200] or None

    def order(self, report: dict) -> dict | None:
        """Who asked for this report and when, from the order it says it's based on."""
        for b in report.get("basedOn") or []:
            target = _ref(b, self.conn.base_url)
            if target and target[0] == "ServiceRequest" and (sr := self.read("ServiceRequest", target[1])):
                return sr
        return None


def _names(refs: list | None, *types: str) -> list[str]:
    """The display names of references of these types. An empty type means the reference doesn't say what it points to."""
    out = []
    for p in refs or []:
        kind = str((p or {}).get("reference") or "").split("/")[-2:][0] if "/" in str((p or {}).get("reference") or "") else ""
        if kind in types and (p.get("display") or "").strip():
            out.append(p["display"].strip()[:200])
    return out


def report_people(report: dict) -> dict:
    """Who a DiagnosticReport itself names. A performer is a doctor or an organisation, and the reference says which, so a
    doctor is never taken for the lab. One with no type stays where it always went, as the place."""
    interpreters = _names(report.get("resultsInterpreter"), "Practitioner", "PractitionerRole", "")
    did = list(dict.fromkeys([*_names(report.get("performer"), "Practitioner", "PractitionerRole"), *interpreters]))
    org = next(iter(_names(report.get("performer"), "Organization", "")), None)
    return {"did": did, "org": org}


def _ordered(order: dict | None, lookups: _Lookups | None = None) -> dict:
    if not order:
        return {"ordered": [], "ordered_on": None}
    who = lookups.who(order.get("requester")) if lookups else (order.get("requester") or {}).get("display")
    return {"ordered": [who[:200]] if who else [], "ordered_on": str(order.get("authoredOn") or "")[:10] or None}


def _date_of(v: str | None) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        return None


def _name_on(r: dict) -> str:
    return (r.get("code") or {}).get("text") or next((c.get("display") for c in (r.get("code") or {}).get("coding") or [] if c.get("display")), None) or "Report"


def _note_people(r: dict, name: str, order: dict | None, lookups: _Lookups | None = None) -> dict | None:
    """For a report with no page of its own here: who it names, to show on the Doctors page."""
    p = report_people(r) | _ordered(order, lookups)
    if not (p["did"] or p["org"] or p["ordered"]):
        return None
    on = _when(r)
    return {"kind": "report", "what": _name_on(r)[:200], "on": on.isoformat() if on else None, "from": name, **p}


def _set_people(d: Document | None, r: dict, order: dict | None, lookups: _Lookups | None = None) -> None:
    """Who a report that came as a document names, from the hospital's own record, for a person to check like the rest."""
    if not d:
        return
    p = report_people(r) | _ordered(order, lookups)
    d.performed_by = d.performed_by or ", ".join(p["did"])[:200] or None
    d.lab_name = d.lab_name or p["org"]
    d.ordering_doctor = d.ordering_doctor or (p["ordered"][0] if p["ordered"] else None)
    d.ordered_on = d.ordered_on or _date_of(p["ordered_on"])


def _version(r: dict) -> str | None:
    m = r.get("meta") or {}
    return (m.get("versionId") or m.get("lastUpdated") or None) and str(m.get("versionId") or m.get("lastUpdated"))[:100]


def _when(r: dict) -> date | None:
    v = r.get("effectiveDateTime") or (r.get("effectivePeriod") or {}).get("start") or r.get("issued") \
        or r.get("occurrenceDateTime") or r.get("recordedDate") or r.get("onsetDateTime")
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


IMAGING_CATEGORIES = {"RAD", "LP29684-5", "imaging", "CT", "MR", "US", "NMR", "RX"}  # HL7 v2 diagnostic service sections, LOINC's Radiology


def is_imaging(report: dict) -> bool:
    """A radiology report, by its category, or by its name when the category says nothing more than "report"."""
    cats = {x.get("code") for c in report.get("category") or [] for x in c.get("coding") or []}
    if cats & IMAGING_CATEGORIES:
        return True
    words = " ".join(filter(None, [(report.get("code") or {}).get("text"), *(x.get("display") or "" for x in (report.get("code") or {}).get("coding") or [])]))
    return not cats & {"LAB", "LP7839-6"} and bool(imaging.modality_in(words))  # a lab panel is never a scan


def _report_text(report: dict) -> str:
    """What a radiology report says, when it comes as words: its text, then its conclusion if that isn't in it."""
    text = ""
    for a in report.get("presentedForm") or []:
        if (a.get("contentType") or "").split(";")[0] == "text/plain" and a.get("data"):
            try:
                text = base64.b64decode(a["data"]).decode("utf-8", "replace").strip()
            except ValueError:
                continue
            break
    conclusion = (report.get("conclusion") or "").strip()
    if conclusion and conclusion not in text and "impression" not in imaging.sections(text):
        text = f"{text}\n\nIMPRESSION:\n{conclusion}".strip()
    return text


def file_scan(db: Session, doc: Document) -> bool:
    """A radiology report that came as words becomes a scan to check on the Scans page, as an uploaded scan report
    does, whoever it turns out to be for: it moves with the document if someone says it's someone else's."""
    if not doc or doc.source != "smart" or doc.mime != "application/json" or not doc.person_id:
        return False
    if db.scalar(select(ImagingStudy.id).where(ImagingStudy.document_id == doc.id).limit(1)):
        return False
    bundle = json.loads(storage.read(doc.sha256))
    report = next((e["resource"] for e in bundle.get("entry") or [] if (e.get("resource") or {}).get("resourceType") == "DiagnosticReport"), None)
    if not report or not is_imaging(report):
        return False
    text = _report_text(report)
    name = (report.get("code") or {}).get("text") or ""
    read = imaging.read_report(None, f"{name}\n{text}")  # the printed headings; no AI for a hospital's own words
    read.pop("studied_on", None)
    read["modality"] = imaging.modality_in(name) or read["modality"]
    read["test_name"] = name[:200] if read["modality"] in imaging.TESTS and name else read["test_name"]
    people = report_people(report)
    order = _ordered(next((e["resource"] for e in bundle.get("entry") or [] if (e.get("resource") or {}).get("resourceType") == "ServiceRequest"), None))
    read["facility"] = (people["org"] or read["facility"] or "")[:200] or None
    read["performed_by"] = ", ".join(people["did"])[:200] or read["performed_by"]
    read["ordered_by"] = order["ordered"][0] if order["ordered"] else read["ordered_by"]
    read["ordered_on"] = _date_of(order["ordered_on"]) or read["ordered_on"]
    doc.kind = "imaging"
    doc.collected_on = doc.collected_on or _when(report)
    doc.text = doc.text or f"{name}\n{text}"[:200000]
    db.add(ImagingStudy(person_id=doc.person_id, document_id=doc.id, studied_on=doc.collected_on, status="pending", **read))
    doc.status = "review"  # a person checks what it says, as for an uploaded one
    return True


def _shown_vital(r: dict) -> bool:
    codes = {c.get("code") for c in (r.get("code") or {}).get("coding") or [] if "loinc" in (c.get("system") or "")}
    return bool(codes & (set(VITAL_LOINC) | BP_PANELS))


def _fetch(conn: Connection, token: str, a: dict, accept: str) -> bytes | None:
    """An attachment's bytes: inline, or a Binary on this same server, which may come as itself or wrapped in JSON."""
    if a.get("data"):
        data = base64.b64decode(a["data"], validate=False)
    elif a.get("url"):
        url = urljoin(conn.base_url + "/", a["url"])
        if urlsplit(url).netloc.lower() != urlsplit(conn.base_url).netloc.lower():
            return None  # kept somewhere else: not followed
        data, mime = net.get_file(url, token=token, accept=accept)
        if mime in ("application/fhir+json", "application/json") and accept not in ("application/fhir+json", "application/json"):
            data = base64.b64decode(json.loads(data).get("data") or "", validate=False)
    else:
        return None
    return data if len(data) <= net.MAX_FILE else None


def _pdf(conn: Connection, token: str, report: dict) -> bytes | None:
    for a in report.get("presentedForm") or []:
        if (a.get("contentType") or "").split(";")[0] != "application/pdf":
            continue
        data = _fetch(conn, token, a, "application/pdf")
        if data and data[:4] == b"%PDF":
            return data
    return None


def _mime(a: dict) -> str:
    return (a.get("contentType") or "").split(";")[0].strip().lower()


def _note_file(conn: Connection, token: str, note: dict) -> tuple[bytes, str] | None:
    """A visit note's own file, in the first form TabberHealth reads: a PDF, then HTML, RTF or plain words."""
    forms = [c.get("attachment") or {} for c in note.get("content") or []]
    for a in sorted((a for a in forms if _mime(a) in NOTE_TYPES), key=lambda a: NOTE_TYPES.index(_mime(a))):
        data = _fetch(conn, token, a, _mime(a))
        if data and (_mime(a) != "application/pdf" or data[:4] == b"%PDF"):
            return data, _mime(a)
    return None


class _Words(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "section"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.hidden += 1
        elif tag in self.BLOCK:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append("  ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.hidden = max(0, self.hidden - 1)
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.out.append(data)


_RTF = re.compile(r"\\([a-z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-f]{2})|\\([^a-z])|([{}])|[\r\n]+|(.)", re.I | re.S)
_RTF_SKIP = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "header", "footer", "listtable", "listoverridetable", "generator", "xmlnstbl", "rsidtbl"}


def _rtf_words(rtf: str) -> str:
    """The words of an RTF note, with its formatting, font tables and pictures left out."""
    out, stack, skip, uc, drop = [], [], False, 1, 0
    for m in _RTF.finditer(rtf):
        word, arg, hexed, sym, brace, ch = m.groups()
        if brace == "{":
            stack.append((skip, uc))
        elif brace == "}":
            skip, uc = stack.pop() if stack else (False, 1)
        elif skip:
            continue
        elif sym == "*":
            skip = True  # an ignorable destination
        elif word:
            w = word.lower()
            if w in _RTF_SKIP:
                skip = True
            elif w in ("par", "line", "row", "sect", "page"):
                out.append("\n")
            elif w in ("tab", "cell"):
                out.append("\t")
            elif w == "uc" and arg:
                uc = int(arg)
            elif w == "u" and arg:
                out.append(chr(int(arg) % 65536))
                drop = uc
        elif drop:
            drop -= 1  # the plain stand-in after a \u character
        elif hexed:
            out.append(bytes([int(hexed, 16)]).decode("cp1252", "replace"))
        elif sym in ("\\", "{", "}"):
            out.append(sym)
        elif sym == "~":
            out.append(" ")
        elif ch:
            out.append(ch)
    return "".join(out)


def note_words(data: bytes, mime: str) -> str:
    """What a note says, as plain words, from HTML, RTF or plain text."""
    text = data.decode("utf-8", "replace")
    if mime == "text/html":
        p = _Words()
        p.feed(text)
        p.close()
        text = "".join(p.out)
    elif mime in ("text/rtf", "application/rtf"):
        text = _rtf_words(text)
    lines = [" ".join(ln.split()) for ln in text.replace("\r\n", "\n").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def summarise(counts: dict[str, int], dates: list[date]) -> str:
    """What a check brought in, in words: "12 results, 2 readings, from Mar 2024 to today"."""
    words = [w for w in (
        counts.get("labs") and _plural(counts["labs"], "result", "results"),
        counts.get("vitals") and _plural(counts["vitals"], "reading", "readings"),
        counts.get("reports") and _plural(counts["reports"], "report", "reports"),
        counts.get("scans") and _plural(counts["scans"], "scan report", "scan reports"),
        counts.get("allergies") and _plural(counts["allergies"], "allergy", "allergies"),
        counts.get("conditions") and _plural(counts["conditions"], "problem", "problems"),
        counts.get("vaccinations") and _plural(counts["vaccinations"], "vaccination", "vaccinations"),
        counts.get("procedures") and _plural(counts["procedures"], "procedure", "procedures"),
        counts.get("notes") and _plural(counts["notes"], "visit note", "visit notes"),
        counts.get("referrals") and _plural(counts["referrals"], "referral", "referrals"),
        counts.get("medicines") and _plural(counts["medicines"], "medicine to check", "medicines to check"),
        counts.get("appointments") and _plural(counts["appointments"], "appointment", "appointments"),
        counts.get("insurance") and _plural(counts["insurance"], "insurance plan to check", "insurance plans to check"),
        counts.get("family") and _plural(counts["family"], "family history item", "family history items"),
        counts.get("smoking") and "smoking status",
        counts.get("care_plans") and _plural(counts["care_plans"], "care plan", "care plans"),
        counts.get("goals") and _plural(counts["goals"], "goal", "goals"),
        counts.get("implants") and _plural(counts["implants"], "implant", "implants"),
    ) if w]
    if not words:
        return "Nothing new."
    out = ", ".join(words)
    if dates:
        lo, hi = min(dates), max(dates)
        if hi >= date.today():
            out += f", from {lo:%b %Y} to today"
        elif (lo.year, lo.month) == (hi.year, hi.month):
            out += f", in {lo:%b %Y}"
        else:
            out += f", from {lo:%b %Y} to {hi:%b %Y}"
    return out + "."


def pull(db: Session, conn: Connection, token: str) -> str:
    started = datetime.now(UTC)
    src = source_key(conn)
    seen = dict(db.execute(select(ConnectionItem.ref, ConnectionItem.version)
                           .where(ConnectionItem.person_id == conn.person_id, ConnectionItem.source == src)).all())
    patient = net.get_json(f"{conn.base_url}/Patient/{conn.source_ref}", token=token, accept="application/fhir+json")
    if patient.get("resourceType") != "Patient":
        raise net.Failed("The health system didn’t send the patient’s details.")
    name = (patient.get("name") or [{}])[0]
    conn.printed_name = (name.get("text") or " ".join([*name.get("given", []), name.get("family", "")]).strip() or "")[:200] or None
    try:
        conn.printed_birth_date = date.fromisoformat(patient.get("birthDate") or "")
    except ValueError:
        conn.printed_birth_date = None

    cursor = dict(conn.cursor or {})
    whose = person_verdict(db.get(Person, conn.person_id), conn.printed_name, conn.printed_birth_date)[0] == "match"
    can = granted(conn, (*WIDER, "ServiceRequest")) if load(db)["smart"]["wider"] else set()
    reads = may_read(conn)
    lookups = _Lookups(conn, token, can | (reads & {"Organization", "Location"}))
    back = not cursor.get(PEOPLE_DONE) and whose  # reports and problems that came before names were kept: once, for each connection
    items = {i.ref: i for i in db.scalars(select(ConnectionItem).where(ConnectionItem.person_id == conn.person_id, ConnectionItem.source == src))} if back else {}
    counts: dict[str, int] = {}
    dates: list[date] = []
    coded: list[tuple[str, dict]] = []  # (what it counts as, resource) for the bundle
    pdfs: list[tuple[dict, bytes]] = []
    scans: list[dict] = []  # radiology reports that came as words, not a PDF
    plain: list[dict] = []  # remembered, with nothing of their own to keep: a report whose values come as Observations
    notes: list[dict] = []
    for key, rtype, params in SEARCHES:
        if rtype in MORE and rtype not in reads:
            continue
        try:
            rows = _search(conn, token, rtype, params, None if back and key in ("reports", "conditions") else cursor.get(key))
        except (net.Failed, net.Refused):
            if rtype not in MORE and key not in SOFT:
                raise
            continue  # a newer kind the hospital won't give: the rest still come in
        for r in rows:
            ref = f"{rtype}/{r['id']}"[:200]
            if ref in items and rtype in ("DiagnosticReport", "Condition"):
                _fill_in_people(db, items[ref], r, conn.name)
            if ref in seen or r.get("status") in ("entered-in-error", "cancelled", "superseded"):
                continue
            if rtype in ("Observation", "DiagnosticReport") and r.get("status") not in DONE:
                continue
            if (rtype == "Procedure" and r.get("status") in NOT_YET) or (rtype == "DocumentReference" and r.get("docStatus") == "preliminary"):
                continue
            seen[ref] = _version(r)
            if rtype == "DocumentReference":
                notes.append(r)
                continue
            if rtype == "DiagnosticReport":
                if is_imaging(r) and not (len(pdfs) < MAX_PDFS and (data := _pdf(conn, token, r))):
                    if _report_text(r):
                        scans.append(r)  # a radiology report sent as words: a scan for the Scans page
                    else:
                        plain.append(r)
                elif is_imaging(r):
                    pdfs.append((r, data))  # its PDF is read as an uploaded scan report is
                elif r.get("result"):
                    plain.append(r)  # its values come as Observations
                elif len(pdfs) >= MAX_PDFS:
                    del seen[ref]  # the next check brings it
                elif data := _pdf(conn, token, r):
                    pdfs.append((r, data))
                else:
                    plain.append(r)
                continue
            if key == "vitals" and not _shown_vital(r):
                plain.append(r)  # a reading TabberHealth has no place for (BMI, a pain score): not a lab value to review
                continue
            coded.append((key, r))
        cursor[key] = (started - OVERLAP).strftime("%Y-%m-%dT%H:%M:%SZ")

    profile = {i["ref"]: i for i in fhir_profile_items([r for _, r in coded])}
    keep = [(k, r) for k, r in coded if k in ("labs", "vitals") or (k in PROFILE_KINDS and f"{r['resourceType']}/{r['id']}" in profile)]
    plain += [r for k, r in coded if (k, r) not in keep]  # a visit's working diagnosis, say: not for the profile
    coded = keep
    for k, r in coded:
        counts[k] = counts.get(k, 0) + 1
        if k in ("labs", "vitals") and (d := _when(r)):
            dates.append(d)

    doc = None
    if coded:
        bundle = {"resourceType": "Bundle", "type": "collection",
                  "entry": [{"resource": patient}, *({"resource": r} for _, r in coded)]}
        data = json.dumps(bundle, separators=(",", ":")).encode()
        doc = add_document(db, conn.person_id, data, f"{conn.name} {started:%Y-%m-%d %H%M}.json", source="smart",
                           uploaded_by=conn.started_by, kind="record", job="connection_document")
        if doc:
            doc.title = f"From {conn.name}"[:300]
    for _, r in coded:
        db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=f"{r['resourceType']}/{r['id']}"[:200],
                              version=_version(r), document_id=doc.id if doc else None))
    for r in scans:
        # Each its own record, as each scan's report is its own document: whose it is is checked like any other.
        order = lookups.order(r)
        one = {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": patient}, {"resource": r}, *([{"resource": order}] if order else [])]}
        d = add_document(db, conn.person_id, json.dumps(one, separators=(",", ":")).encode(),
                         f"{((r.get('code') or {}).get('text') or 'Scan report')[:120]} {_when(r) or started.date()}.json",
                         source="smart", uploaded_by=conn.started_by, kind="imaging", job="connection_document")
        if d:
            d.title = f"{(r.get('code') or {}).get('text') or 'Scan report'}, from {conn.name}"[:300]
        db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=f"DiagnosticReport/{r['id']}"[:200],
                              version=_version(r), document_id=d.id if d else None))
        counts["scans"] = counts.get("scans", 0) + 1
        if on := _when(r):
            dates.append(on)
    for r in plain:
        people = _note_people(r, conn.name, lookups.order(r), lookups) if r["resourceType"] == "DiagnosticReport" and whose else None
        db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=f"{r['resourceType']}/{r['id']}"[:200], version=_version(r), people=people))
    for r, data in pdfs:
        what = ((r.get("code") or {}).get("text") or "Report")[:120]
        on = _when(r)
        d = add_document(db, conn.person_id, data, f"{what} {on or started.date()}.pdf", source="smart",
                         uploaded_by=conn.started_by, kind="imaging" if is_imaging(r) else "lab")
        _set_people(d, r, lookups.order(r), lookups)
        db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=f"DiagnosticReport/{r['id']}"[:200],
                              version=_version(r), document_id=d.id if d else None))
        k = "scans" if is_imaging(r) else "reports"
        counts[k] = counts.get(k, 0) + 1
        if on:
            dates.append(on)
    for r in notes:
        if _bring_in_note(db, conn, token, src, patient, r, lookups, whose, started, seen):
            counts["notes"] = counts.get("notes", 0) + 1
    if whose:
        _bring_in_care(db, conn, token, src, seen, cursor, lookups)
        for k, n in _bring_in_more(db, conn, token, src, seen, cursor, lookups, reads).items():
            counts[k] = counts.get(k, 0) + n
        cursor[PEOPLE_DONE] = True
    conn.cursor = cursor
    return summarise(counts, dates)


def _note_name(r: dict) -> str:
    return (_concept(r.get("type")) or (r.get("description") or "").strip() or "Visit note")[:200]


def _concept(c: dict | None) -> str | None:
    c = c or {}
    return (c.get("text") or next((x.get("display") for x in c.get("coding") or [] if x.get("display")), None) or "").strip()[:200] or None


def _visit_on(db: Session, pid, day: date | None):
    """The person's own visit on that day, when there's just one: a note from a hospital's visit is shown with it."""
    if not day:
        return None
    lo = datetime(day.year, day.month, day.day, tzinfo=UTC) - timedelta(days=1)
    ids = [v.id for v in db.scalars(select(Visit).where(Visit.person_id == pid, Visit.at >= lo, Visit.at < lo + timedelta(days=3)))
           if v.at.astimezone().date() == day]
    return ids[0] if len(ids) == 1 else None


def _bring_in_note(db: Session, conn: Connection, token: str, src: str, patient: dict, r: dict, lookups: _Lookups, whose: bool,
                   started: datetime, seen: dict) -> bool:
    """A visit note. Its PDF is read as an uploaded report is; a note sent as words is kept as words, to read on its
    Review page. It's a doctor's own account of a visit, so it is never sent to an AI outside the house."""
    ref = f"DocumentReference/{r['id']}"[:200]
    try:
        got = _note_file(conn, token, r)
    except (net.Failed, net.Refused):
        del seen[ref]  # the next check tries again
        return False
    if not got:
        db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=ref, version=_version(r)))  # in no form read here
        return False
    data, mime = got
    target = _ref(next(iter((r.get("context") or {}).get("encounter") or []), None), conn.base_url)
    encounter = lookups.read("Encounter", target[1]) if target and target[0] == "Encounter" else None
    on = _date_of(str(((encounter or {}).get("period") or {}).get("start") or "")[:10])
    on = on or _date_of(str(((r.get("context") or {}).get("period") or {}).get("start") or r.get("date") or "")[:10])
    what = _note_name(r)
    if mime == "application/pdf":
        d = add_document(db, conn.person_id, data, f"{what[:120]} {on or started.date()}.pdf", source="smart",
                         uploaded_by=conn.started_by, kind="note", job="connection_document")
    else:
        inline = {**r, "content": [{"attachment": {"contentType": mime, "data": base64.b64encode(data).decode()}}]}
        one = {"resourceType": "Bundle", "type": "collection",
               "entry": [{"resource": patient}, {"resource": inline}, *([{"resource": encounter}] if encounter else [])]}
        d = add_document(db, conn.person_id, json.dumps(one, separators=(",", ":")).encode(), f"{what[:120]} {on or started.date()}.json",
                         source="smart", uploaded_by=conn.started_by, kind="note", job="connection_document")
    if d:
        d.title = f"{what}, from {conn.name}"[:300]
        d.collected_on = on
        d.performed_by = next((w for a in r.get("author") or [] if (w := lookups.who(a))), None)
        d.lab_name = ((r.get("custodian") or {}).get("display") or "").strip()[:200] or None
        d.visit_id = _visit_on(db, conn.person_id, on) if whose and encounter else None
    db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=ref, version=_version(r), document_id=d.id if d else None))
    return True


def file_note(db: Session, doc: Document) -> bool:
    """A visit note, once read: words kept as words, and held on its Review page unless it's clear whose it is."""
    if not doc or doc.source != "smart" or doc.status == "failed":
        return False
    if doc.mime == "application/json":
        bundle = json.loads(storage.read(doc.sha256))
        note = next((e["resource"] for e in bundle.get("entry") or [] if (e.get("resource") or {}).get("resourceType") == "DocumentReference"), None)
        if not note:
            return False
        a = next(iter(note.get("content") or []), {}).get("attachment") or {}
        doc.kind = "note"
        doc.text = note_words(base64.b64decode(a.get("data") or "", validate=False), _mime(a))[:200000] or None
    elif doc.kind != "note":
        return False
    if doc.person_check != "match":
        doc.status = "review"
    return True


def _is_referral(r: dict) -> bool:
    cats = r.get("category") or []
    if REFERRAL in {x.get("code") for c in cats for x in c.get("coding") or []}:
        return True
    words = " ".join(filter(None, [*(_concept(c) for c in cats), _concept(r.get("code"))])).lower()
    return "referral" in words


def _referral(r: dict, name: str, lookups: _Lookups) -> dict | None:
    """Who referred the person to whom, for Visits and the Doctors page."""
    performers = r.get("performer") or []
    org_ref = lambda p: str((p or {}).get("reference") or "").startswith("Organization")  # noqa: E731
    did = [w for p in performers if not org_ref(p) and (w := lookups.who(p))]
    org = next((w for p in performers if org_ref(p) and (w := lookups.place(p))), None)
    by = lookups.who(r.get("requester"))
    to = _concept(r.get("performerType"))
    if not (did or org or by or to):
        return None
    return {"kind": "referral", "what": _concept(r.get("code")) or "Referral", "on": str(r.get("authoredOn") or "")[:10] or None,
            "did": list(dict.fromkeys(did)), "ordered": [by] if by else [], "org": org, "to": to, "from": name}


def _offer(r: dict, name: str, lookups: _Lookups) -> dict | None:
    """A medicine on the hospital's list, waiting for the person to say whether they take it."""
    what = _concept(r.get("medicationCodeableConcept")) or ((r.get("medicationReference") or {}).get("display") or "").strip()[:200]
    if not what:
        return None
    dosage = next(iter(r.get("dosageInstruction") or r.get("dosage") or []), {})
    q = (next(iter(dosage.get("doseAndRate") or []), {}).get("doseQuantity")) or {}
    dose = f"{q['value']:g} {q.get('unit') or ''}".strip() if isinstance(q.get("value"), int | float) else None
    started = r.get("authoredOn") or (r.get("effectivePeriod") or {}).get("start") or r.get("effectiveDateTime") or r.get("dateAsserted")
    reason = next((_concept(c) for c in r.get("reasonCode") or [] if _concept(c)), None)
    return {"kind": "medicine", "name": what, "dose": dose and dose[:60], "instructions": ((dosage.get("text") or dosage.get("patientInstruction") or "").strip()[:300] or None),
            "prescriber": lookups.who(r.get("requester") or r.get("informationSource")), "started_on": str(started)[:10] if started else None,
            "reason": reason, "from": name, "answer": None}


SHOWN_APPOINTMENT = {"proposed", "pending", "booked", "arrived", "checked-in", "waitlist"}


def _appointment(r: dict, name: str, lookups: _Lookups) -> dict | None:
    """An appointment the hospital has booked, waiting for someone to add it to Visits, where it gets a prep sheet."""
    start = str(r.get("start") or "")
    try:
        at = datetime.fromisoformat(start.replace("Z", "+00:00"))
    except ValueError:
        return None
    if at.tzinfo is None:
        return None  # a time with no zone could be hours out: Epic always gives one
    parts = r.get("participant") or []
    of = lambda p, t: str(((p or {}).get("actor") or {}).get("reference") or "").startswith(t)  # noqa: E731
    doctor = next((w for p in parts if of(p, "Practitioner") and (w := lookups.who(p.get("actor")))), None)
    place = next((w for p in parts if of(p, "Location") and (w := lookups.place(p.get("actor")))), None)
    what = next((c for c in (*(_concept(x) for x in r.get("serviceType") or []), _concept(r.get("appointmentType"))) if c), None)
    what = what or (r.get("description") or "").strip()[:200] or "Appointment"
    reason = next((c for x in r.get("reasonCode") or [] if (c := _concept(x))), None)
    return {"kind": "appointment", "what": what[:200], "at": at.isoformat(), "doctor": doctor, "place": place, "reason": reason,
            "instructions": (r.get("patientInstruction") or "").strip()[:300] or None, "from": name, "answer": None}


def _bring_in_appointments(db: Session, conn: Connection, token: str, src: str, seen: dict, lookups: _Lookups) -> int:
    """Appointments from today on, asked for afresh at every check, since one can move or be cancelled at any time. One
    moved before it was added to Visits is offered at its new time; one already added moves its visit too, unless
    someone changed the visit's time themselves. A cancelled one stops being offered."""
    try:
        rows = _search(conn, token, "Appointment", {"service-category": "appointment", "date": f"ge{date.today().isoformat()}"}, None)
    except (net.Failed, net.Refused):
        return 0
    n = 0
    for r in rows:
        ref = f"Appointment/{r['id']}"[:200]
        if ref in seen and seen[ref] == _version(r) and seen[ref] is not None:
            continue
        seen[ref] = _version(r)
        now = _appointment(r, conn.name, lookups) if r.get("status") in SHOWN_APPOINTMENT else None
        item = db.get(ConnectionItem, (conn.person_id, src, ref))
        if item is None:
            db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=ref, version=_version(r), offer=now))
            n += bool(now)
            continue
        item.version, before = _version(r), item.offer
        if not before or before.get("answer") is None:
            item.offer = now and {**now, "answer": None}
        elif before.get("answer") == "added" and now:
            visit = db.get(Visit, uuid.UUID(before["visit_id"])) if before.get("visit_id") else None
            if visit and visit.at == datetime.fromisoformat(before["at"]):
                visit.at = datetime.fromisoformat(now["at"])
            item.offer = {**now, "answer": "added", "visit_id": before.get("visit_id")}
    return n


def _member_id(r: dict) -> str | None:
    if (r.get("subscriberId") or "").strip():
        return r["subscriberId"].strip()[:200]
    for i in r.get("identifier") or []:
        if "MB" in {c.get("code") for c in (i.get("type") or {}).get("coding") or []} and (i.get("value") or "").strip():
            return i["value"].strip()[:200]
    return None


def _insurance(r: dict, name: str, lookups: _Lookups) -> dict | None:
    """The insurance a hospital has on file, waiting for someone to add it as a card. Its member and group numbers
    are sealed, as a card's are."""
    insurer = next((w for p in r.get("payor") or [] if (w := lookups.place(p))), None)
    if not insurer:
        return None
    by_type = {c.get("code"): x for x in r.get("class") or [] for c in (x.get("type") or {}).get("coding") or []}
    plan = (by_type.get("plan") or {}).get("name") or (by_type.get("plan") or {}).get("value")
    group = (by_type.get("group") or {}).get("value")
    period = r.get("period") or {}
    member = _member_id(r)
    return {"kind": "insurance", "insurer": insurer, "plan": (plan or "").strip()[:200] or None,
            "member_id": seal(member) if member else None, "group_number": seal(group.strip()[:200]) if (group or "").strip() else None,
            "relation": _concept(r.get("relationship")), "starts": str(period.get("start") or "")[:10] or None,
            "ends": str(period.get("end") or "")[:10] or None, "from": name, "answer": None}


def _plan_key(o: dict) -> str:
    return f"{(o.get('insurer') or '').lower()}|{unseal(o.get('member_id')) if o.get('member_id') else ''}"


def _bring_in_more(db: Session, conn: Connection, token: str, src: str, seen: dict, cursor: dict, lookups: _Lookups,
                   reads: set[str]) -> dict[str, int]:
    """Referrals, the hospital's medicine list, appointments and insurance, for a record that's clearly the person's. A
    referral is who sent them to whom. A medicine only waits on Medicines for the person to say whether they take it, an
    appointment on Visits to be added, and insurance on the Profile to be added as a card: none is filed on its own."""
    counts: dict[str, int] = {}
    offers = [i.offer for i in db.scalars(select(ConnectionItem).where(ConnectionItem.person_id == conn.person_id, ConnectionItem.offer.is_not(None)))]
    offered = {o.get("name", "").lower() for o in offers if o.get("kind") == "medicine"}
    plans = {_plan_key(o) for o in offers if o.get("kind") == "insurance"}
    if "Appointment" in reads:
        counts["appointments"] = _bring_in_appointments(db, conn, token, src, seen, lookups)
    for rtype, key in (("ServiceRequest", "referrals"), ("MedicationRequest", "medicines"), ("MedicationStatement", "medicine_statements"),
                       ("Coverage", "insurance")):
        if rtype not in reads:
            continue
        try:
            rows = _search(conn, token, rtype, {}, cursor.get(key))
        except (net.Failed, net.Refused):
            continue
        for r in rows:
            ref = f"{rtype}/{r['id']}"[:200]
            if ref in seen or r.get("status") in ("draft", "on-hold", "unknown"):
                continue
            if rtype == "Coverage":
                seen[ref] = _version(r)
                plan = _insurance(r, conn.name, lookups) if r.get("status") == "active" else None
                if plan and _plan_key(plan) in plans:
                    plan = None  # the same plan from another of the hospital's records, or another hospital: asked about once
                db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=ref, version=_version(r), offer=plan))
                if plan:
                    plans.add(_plan_key(plan))
                    counts["insurance"] = counts.get("insurance", 0) + 1
                continue
            if rtype == "ServiceRequest":
                if not _is_referral(r) or r.get("status") in ("entered-in-error", "revoked"):
                    continue
                seen[ref] = _version(r)
                people = _referral(r, conn.name, lookups)
                db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=ref, version=_version(r), people=people))
                counts["referrals"] = counts.get("referrals", 0) + bool(people)
                continue
            seen[ref] = _version(r)
            offer = _offer(r, conn.name, lookups) if r.get("status") == "active" else None
            if offer and offer["name"].lower() in offered:
                offer = None  # on both of the hospital's lists: asked about once
            db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=ref, version=_version(r), offer=offer))
            if offer:
                offered.add(offer["name"].lower())
                counts["medicines"] = counts.get("medicines", 0) + 1
        cursor[key] = (datetime.now(UTC) - OVERLAP).strftime("%Y-%m-%dT%H:%M:%SZ")
    return counts


def _fill_in_people(db: Session, item: ConnectionItem, r: dict, name: str) -> None:
    """Who a report or problem already brought in names. Fills gaps only, and never overwrites what someone has corrected."""
    if r["resourceType"] == "Condition":
        by = (r.get("asserter") or {}).get("display")
        p = db.get(ProfileItem, item.profile_item_id) if item.profile_item_id else None
        if p and by and not p.diagnosed_by:
            p.diagnosed_by = by[:200]
    elif item.document_id:
        d = db.get(Document, item.document_id)
        study = db.scalar(select(ImagingStudy).where(ImagingStudy.document_id == item.document_id).limit(1)) if d else None
        if study:
            people = report_people(r)
            study.performed_by = study.performed_by or ", ".join(people["did"])[:200] or None
        elif d:
            _set_people(d, r, None)
    elif not item.people:
        item.people = _note_people(r, name, None)


def _bring_in_care(db: Session, conn: Connection, token: str, src: str, seen: dict, cursor: dict, lookups: _Lookups) -> None:
    """Visits and care teams, where this sign-in was given them. Only who and when is kept, for the Doctors page: a hospital's
    visit doesn't become one of the person's own. A kind the hospital refuses is skipped and doesn't count as a failed check."""
    for rtype, key in (("Encounter", "encounters"), ("CareTeam", "care_team")):
        if rtype not in lookups.can:
            continue
        try:
            rows = _search(conn, token, rtype, {}, cursor.get(key))
        except (net.Failed, net.Refused):
            continue
        for r in rows:
            ref = f"{rtype}/{r['id']}"[:200]
            if ref in seen or (rtype == "Encounter" and r.get("status") != "finished") or (rtype == "CareTeam" and r.get("status") == "entered-in-error"):
                continue
            if rtype == "Encounter":
                did = [w for p in r.get("participant") or [] if (w := lookups.who(p.get("individual")))]
                what, on, org = next((t.get("text") for t in r.get("type") or [] if t.get("text")), None) or "Visit", (r.get("period") or {}).get("start"), lookups.place(r.get("serviceProvider"))
                kind = "visit"
            else:
                did = [w for p in r.get("participant") or [] if str((p.get("member") or {}).get("reference") or "").startswith("Practitioner") and (w := lookups.who(p.get("member")))]
                what, on, org = r.get("name") or "Care team", (r.get("period") or {}).get("start"), None
                kind = "care_team"
            seen[ref] = _version(r)
            people = {"kind": kind, "what": what[:200], "on": str(on)[:10] if on else None, "did": list(dict.fromkeys(did)), "ordered": [], "org": org, "from": conn.name} if did or org else None
            db.add(ConnectionItem(person_id=conn.person_id, source=src, ref=ref, version=_version(r), people=people))
        cursor[key] = (datetime.now(UTC) - OVERLAP).strftime("%Y-%m-%dT%H:%M:%SZ")


PROFILE_TYPES = ("AllergyIntolerance", "Condition", "Immunization", "Procedure", "Observation", "FamilyMemberHistory", "CarePlan", "Goal", "Device")
SENSITIVE = {"condition", "procedure", "family", "smoking", "care_plan", "goal"}  # an implant is for the emergency card


def file_profile(db: Session, doc: Document) -> int:
    """Allergies, problems, vaccinations, procedures, family history, smoking status, care plans, goals and implants that
    came with a record go into the person's profile once it's clear the record is theirs: straight away for a match, or
    when someone says whose it is. All but allergies, vaccinations and implants are kept as sensitive, since a hospital's
    list can hold what someone wouldn't share with everyone who sees the record."""
    if not doc or doc.source != "smart" or doc.person_check != "match" or not doc.person_id:
        return 0
    waiting = {i.ref: i for i in db.scalars(select(ConnectionItem).where(ConnectionItem.document_id == doc.id,
                                                                         ConnectionItem.profile_item_id.is_(None)))}
    if not any(r.split("/")[0] in PROFILE_TYPES for r in waiting):
        return 0
    bundle = json.loads(storage.read(doc.sha256))
    hospital = db.scalar(select(Connection.name).where(Connection.service == "smart", Connection.base_url == next(iter(waiting.values())).source.removeprefix("smart ")).limit(1))
    n = 0
    for p in fhir_profile_items([e.get("resource") or {} for e in bundle.get("entry") or []]):
        item = waiting.get(p["ref"])
        if not item or (p["kind"] == "allergy" and p["ended"]):
            continue
        q = select(ProfileItem).where(ProfileItem.person_id == doc.person_id, ProfileItem.kind == p["kind"],
                                      func.lower(ProfileItem.name) == p["name"].lower())
        if p["kind"] in ("vaccination", "procedure", "care_plan"):  # each dose, each operation and each plan is its own
            q = q.where(ProfileItem.date_from.is_(None) if p["date_from"] is None else ProfileItem.date_from == p["date_from"])
        if p["kind"] == "family":  # one relative can have several entries: the same words are the same entry
            q = q.where(func.lower(func.coalesce(ProfileItem.detail, "")) == (p["detail"] or "").lower())
        same = db.scalar(q.limit(1))
        if not same:
            detail = p["detail"]
            if p["kind"] == "procedure":
                detail = ", ".join(filter(None, [hospital and f"From {hospital}", detail and f"at {detail}"]))[:300] or None
            same = ProfileItem(person_id=doc.person_id, kind=p["kind"], name=p["name"], detail=detail, diagnosed_by=p.get("by"),
                               date_from=p["date_from"], date_to=p["date_to"], sensitive=p["kind"] in SENSITIVE)
            db.add(same)
            db.flush()
            n += 1
        item.profile_item_id = same.id
    return n
