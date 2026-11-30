"""Database models.

People are whose health is tracked; accounts are who signs in. Access is a
grant per (account, person). Every health row belongs to exactly one person.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .sealed import SealedText

JSONType = JSON().with_variant(JSONB(), "postgresql")


def new_id() -> uuid.UUID:
    return uuid.uuid4()


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------------------------------------------------------------- accounts


class Account(TimestampMixin, Base):
    __tablename__ = "account"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(String(255))
    oidc_sub: Mapped[str | None] = mapped_column(String(255), unique=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    simple_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[str] = mapped_column(String(5), default="en", server_default="en")  # simple mode's: en | hi
    # which version of "what TabberHealth is and isn't" (notice.VERSION) they confirmed reading, and when
    understood_version: Mapped[str | None] = mapped_column(String(16))
    understood_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Their own ntfy topic, on the household's ntfy server (notify.login_url): reminders for this login's phone
    ntfy_topic: Mapped[str | None] = mapped_column(SealedText)
    grants: Mapped[list[Grant]] = relationship(back_populates="account", cascade="all, delete-orphan")


class LoginSession(TimestampMixin, Base):
    __tablename__ = "login_session"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("account.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PhoneKey(TimestampMixin, Base):
    """Lets one phone's Shortcut add reports for this account, and do nothing else: no reading."""

    __tablename__ = "phone_key"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("account.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(str, enum.Enum):  # noqa: UP042 - str mixin kept for SQLAlchemy Enum
    self_ = "self"
    caregiver = "caregiver"
    viewer = "viewer"
    emergency = "emergency"


class Person(TimestampMixin, Base):
    __tablename__ = "person"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120))
    full_name: Mapped[str | None] = mapped_column(String(200))  # as printed on reports
    # Other ways reports print the name ('Alex J Example'), added by people or
    # learned when someone confirms a report is theirs.
    other_names: Mapped[list[str]] = mapped_column(JSONType, default=list, server_default="[]")
    birth_date: Mapped[date | None] = mapped_column(Date)
    sex: Mapped[str | None] = mapped_column(String(10))  # female | male, for eGFR and ranges
    color: Mapped[str] = mapped_column(String(9), default="#4F46E5")
    blood_group: Mapped[str | None] = mapped_column(String(5))
    photo_sha256: Mapped[str | None] = mapped_column(String(64))  # shown in place of their initial; the file is in ingest/storage.py
    # How to reach them and where they get their medicines, for the emergency card and a visit's prep sheet.
    home_address: Mapped[str | None] = mapped_column(SealedText)
    phone: Mapped[str | None] = mapped_column(SealedText)
    email: Mapped[str | None] = mapped_column(SealedText)
    pharmacy_name: Mapped[str | None] = mapped_column(SealedText)
    pharmacy_phone: Mapped[str | None] = mapped_column(SealedText)
    pharmacy_address: Mapped[str | None] = mapped_column(SealedText)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    # An offer to hand this record over to the person it's about, who hasn't accepted yet.
    handover_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account.id", ondelete="SET NULL"))
    handover_from: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account.id", ondelete="SET NULL"))
    grants: Mapped[list[Grant]] = relationship(back_populates="person", cascade="all, delete-orphan")


class Grant(Base):
    __tablename__ = "grant"
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("account.id", ondelete="CASCADE"), primary_key=True)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[Role] = mapped_column(Enum(Role, values_callable=lambda e: [m.value for m in e], name="role"))
    share_sensitive: Mapped[bool] = mapped_column(Boolean, default=False)
    # Reminders about this person to this login's own ntfy topic need both sides (notify.gets_reminders):
    # the login asks for them (None until it says: on for its own record, off for anyone else's) ...
    reminders_wanted: Mapped[bool | None] = mapped_column(Boolean)
    # ... and whoever decides who sees the record allows them, for anyone but its owner.
    reminders_allowed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    account: Mapped[Account] = relationship(back_populates="grants")
    person: Mapped[Person] = relationship(back_populates="grants")


# ---------------------------------------------------------------- documents and labs


class ReportDetails:
    """What a report and a scan keep beyond the words read off the page. The two notes are the person's own and never
    mixed with those words. The details are read from the page when it prints them, and wait for someone to check them."""

    clinic_address: Mapped[str | None] = mapped_column(String(500))
    performed_by: Mapped[str | None] = mapped_column(String(200))  # who did the test, or read and signed it
    ordered_on: Mapped[date | None] = mapped_column(Date)
    my_understanding: Mapped[str | None] = mapped_column(SealedText)
    doctor_said: Mapped[str | None] = mapped_column(SealedText)
    details_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # empty: still to check


class Document(TimestampMixin, ReportDetails, Base):
    __tablename__ = "document"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    filename: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    pages: Mapped[int | None] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(30), default="lab")  # lab | imaging | discharge | note | prescription | insurance | record | other
    source: Mapped[str] = mapped_column(String(30), default="upload")
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued | processing | review | done | failed | duplicate
    error: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(String(300))
    collected_on: Mapped[date | None] = mapped_column(Date)
    date_other: Mapped[date | None] = mapped_column(Date)  # the model read the date differently: shown at review
    lab_name: Mapped[str | None] = mapped_column(String(200))
    ordering_doctor: Mapped[str | None] = mapped_column(String(200))
    printed_name: Mapped[str | None] = mapped_column(String(200))
    printed_birth_date: Mapped[date | None] = mapped_column(Date)
    printed_age: Mapped[int | None] = mapped_column(Integer)
    fasting: Mapped[bool | None] = mapped_column(Boolean)
    text: Mapped[str | None] = mapped_column(Text)
    method: Mapped[str | None] = mapped_column(String(30))  # text | ocr | vision | structured
    person_check: Mapped[str | None] = mapped_column(String(20))  # match | mismatch | unknown
    read_seconds: Mapped[float | None] = mapped_column(Float)  # how long reading it took, for Settings -> Health
    # Pages the reader didn't finish: {"unread": [3], "cut_off": [2]}. Shown at review.
    reading_gaps: Mapped[dict | None] = mapped_column(JSONType)
    # Why it isn't a plain match, and who it looks like: {"reason": ..., "suggest": [person ids]}
    person_hint: Mapped[dict | None] = mapped_column(JSONType)
    # What an import brought in, for people to read: {"lines": [...]}, plus "held": readings waiting until someone says whose they are.
    import_report: Mapped[dict | None] = mapped_column(JSONType)
    duplicate_of: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # an earlier report this one looks like a copy of
    copy_kept: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")  # the person said it isn't one
    auto_accept: Mapped[bool] = mapped_column(Boolean, default=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account.id", ondelete="SET NULL"))
    # A hospital's note from a visit, on the person's own visit that day when the hospital said which visit it was from.
    visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("visit.id", ondelete="SET NULL"), index=True)
    ready_told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # phones were told it's ready to review
    results: Mapped[list[LabResult]] = relationship(back_populates="document", cascade="all, delete-orphan")


class LabResult(TimestampMixin, Base):
    __tablename__ = "lab_result"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document.id", ondelete="CASCADE"), index=True)
    analyte: Mapped[str | None] = mapped_column(String(60), index=True)  # catalog slug; None = unmapped
    printed_name: Mapped[str] = mapped_column(String(200))
    value: Mapped[float | None] = mapped_column(Float)
    value_text: Mapped[str | None] = mapped_column(Text)  # qualitative results ("Negative"), a paragraph from some hospitals
    unit: Mapped[str | None] = mapped_column(Text)
    value_std: Mapped[float | None] = mapped_column(Float)  # in the catalog's standard unit
    unit_std: Mapped[str | None] = mapped_column(String(40))
    ref_low: Mapped[float | None] = mapped_column(Float)  # in the standard unit
    ref_high: Mapped[float | None] = mapped_column(Float)
    ref_text: Mapped[str | None] = mapped_column(Text)
    flag: Mapped[str | None] = mapped_column(String(10))  # low | high | ok | border | critical
    collected_on: Mapped[date | None] = mapped_column(Date, index=True)
    lab_name: Mapped[str | None] = mapped_column(String(200))
    page: Mapped[int | None] = mapped_column(Integer)
    line: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending | confirmed | auto | rejected
    confidence: Mapped[float | None] = mapped_column(Float)
    issues: Mapped[list] = mapped_column(JSONType, default=list)
    # What a person had to fix in what was read ("value", "unit", "analyte", "collected_on"): reading accuracy
    corrected: Mapped[list] = mapped_column(JSONType, default=list, server_default="[]")
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account.id", ondelete="SET NULL"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # For an urgent result that is no longer new, what became of it: seen | retested | treated | expected | not_done | unsure
    followup: Mapped[str | None] = mapped_column(String(12))
    followup_note: Mapped[str | None] = mapped_column(SealedText)
    followup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    followup_question_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("question.id", ondelete="SET NULL"))  # the question it added for the next visit
    document: Mapped[Document | None] = relationship(back_populates="results")


class AnalyteAlias(TimestampMixin, Base):
    """A printed name learned from a person confirming a mapping."""

    __tablename__ = "analyte_alias"
    alias: Mapped[str] = mapped_column(String(200), primary_key=True)  # normalised printed name
    analyte: Mapped[str] = mapped_column(String(60))


class Target(Base):
    """A personal target for a marker, e.g. LDL under 70 set by a doctor."""

    __tablename__ = "target"
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), primary_key=True)
    analyte: Mapped[str] = mapped_column(String(60), primary_key=True)
    low: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(String(200))


# ---------------------------------------------------------------- medicines


class Medication(TimestampMixin, Base):
    __tablename__ = "medication"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(12), default="rx")  # rx | otc | supplement
    brand: Mapped[str | None] = mapped_column(String(200))
    dose: Mapped[str | None] = mapped_column(String(60))  # "10 mg", "2000 IU"
    instructions: Mapped[str | None] = mapped_column(String(300))
    times: Mapped[list] = mapped_column(JSONType, default=list)  # ["08:00", "21:00"]
    # None: every day at `times`, or as needed if there are none. Otherwise {"kind": "weekly", "days": [0, 3]}
    # (0 is Monday), {"kind": "every", "every": 3} or {"kind": "monthly", "day": 1}. See meds.py.
    schedule: Mapped[dict | None] = mapped_column(JSONType)
    food: Mapped[str | None] = mapped_column(String(12))  # before | with | after | empty, as prescribed or on the pack
    started_on: Mapped[date | None] = mapped_column(Date)
    stopped_on: Mapped[date | None] = mapped_column(Date)
    stop_reason: Mapped[str | None] = mapped_column(String(200))
    # The visit it was started or changed at, and the one it was stopped at: what came of a visit.
    visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("visit.id", ondelete="SET NULL"), index=True)
    stop_visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("visit.id", ondelete="SET NULL"), index=True)
    reason: Mapped[str | None] = mapped_column(String(200))
    prescriber: Mapped[str | None] = mapped_column(String(200))
    replaces_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # dose change history
    reminders: Mapped[bool] = mapped_column(Boolean, default=True)
    pack_size: Mapped[int | None] = mapped_column(Integer)
    pack_started_on: Mapped[date | None] = mapped_column(Date)
    related_analytes: Mapped[list] = mapped_column(JSONType, default=list)


class DoseLog(Base):
    __tablename__ = "dose_log"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    medication_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("medication.id", ondelete="CASCADE"), index=True)
    day: Mapped[date] = mapped_column(Date)
    slot: Mapped[str] = mapped_column(String(5))  # "08:00"
    status: Mapped[str] = mapped_column(String(10))  # taken | skipped
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("medication_id", "day", "slot"),)


# ---------------------------------------------------------------- body, journal, visits


class Vital(Base):
    __tablename__ = "vital"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    metric: Mapped[str] = mapped_column(String(30), index=True)  # one of calc.VITAL_METRICS
    value: Mapped[float] = mapped_column(Float)
    value2: Mapped[float | None] = mapped_column(Float)  # diastolic for bp
    unit: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    source: Mapped[str] = mapped_column(String(30), default="manual")
    # Which one, by name: the connection ("Example Health", "Wyze scale"), the export file, or who typed it in.
    origin: Mapped[str | None] = mapped_column(String(200))
    context: Mapped[dict | None] = mapped_column(JSONType)  # how it was taken, for one added by hand: calc.VITAL_CONTEXT


class JournalEntry(TimestampMixin, Base):
    __tablename__ = "journal"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    text: Mapped[str] = mapped_column(SealedText)
    tags: Mapped[list] = mapped_column(JSONType, default=list)
    severity: Mapped[int | None] = mapped_column(Integer)
    sensitive: Mapped[bool] = mapped_column(Boolean, default=False)


class CheckIn(TimestampMixin, Base):
    """How someone is feeling, in a few taps: scores 1 (bad) to 5 (good), pain
    0 (none) to 4 (severe), symptoms, a note. Mood and a private note are
    sensitive: only the person, and those they share sensitive entries with, see them."""

    __tablename__ = "checkin"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account.id", ondelete="SET NULL"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    day: Mapped[date] = mapped_column(Date, index=True)
    feeling: Mapped[int] = mapped_column(Integer)
    energy: Mapped[int | None] = mapped_column(Integer)
    sleep: Mapped[int | None] = mapped_column(Integer)
    pain: Mapped[int | None] = mapped_column(Integer)
    mood: Mapped[int | None] = mapped_column(Integer)
    symptoms: Mapped[list] = mapped_column(JSONType, default=list)  # [{"name": "tiredness", "severity": 1-3}]
    note: Mapped[str | None] = mapped_column(SealedText)
    note_private: Mapped[bool] = mapped_column(Boolean, default=False)


class Period(TimestampMixin, Base):
    """A logged period. Always sensitive: only the person, and those they share sensitive entries with."""

    __tablename__ = "period"
    __table_args__ = (UniqueConstraint("person_id", "started_on"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    started_on: Mapped[date] = mapped_column(Date)
    ended_on: Mapped[date | None] = mapped_column(Date)
    flow: Mapped[str | None] = mapped_column(String(10))  # light | medium | heavy
    note: Mapped[str | None] = mapped_column(SealedText)


class ImagingStudy(TimestampMixin, ReportDetails, Base):
    """A scan, X-ray or other test: what was done, when, and what the report says. See ingest/imaging.py."""

    __tablename__ = "imaging_study"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document.id", ondelete="CASCADE"), index=True)  # none if typed in
    modality: Mapped[str] = mapped_column(String(20), default="other")
    test_name: Mapped[str | None] = mapped_column(String(200))  # what the report calls it, shown in place of the kind
    body_part: Mapped[str | None] = mapped_column(String(200))
    studied_on: Mapped[date | None] = mapped_column(Date)
    facility: Mapped[str | None] = mapped_column(String(200))
    ordered_by: Mapped[str | None] = mapped_column(String(200))
    findings: Mapped[str | None] = mapped_column(SealedText)
    impression: Mapped[str | None] = mapped_column(SealedText)
    follow_up: Mapped[str | None] = mapped_column(SealedText)
    report_text: Mapped[str | None] = mapped_column(SealedText)  # the printed words as read, for a test with no findings to copy
    measurements: Mapped[list] = mapped_column(JSONType, default=list, server_default="[]")  # [{label, value, unit}]: figures that are the test's own, not lab values
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending | confirmed
    not_on_page: Mapped[list] = mapped_column(JSONType, default=list)  # what the AI said that the page doesn't


class ScanImport(TimestampMixin, Base):
    """Scan files on their way in: a CD's ZIP or a folder's worth, received in pieces, read by the worker."""

    __tablename__ = "scan_import"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(12), default="receiving")  # receiving | queued | reading | done | failed
    bytes_in: Mapped[int] = mapped_column(BigInteger, default=0)
    bytes_read: Mapped[int] = mapped_column(BigInteger, default=0)
    images_added: Mapped[int] = mapped_column(Integer, default=0)
    images_known: Mapped[int] = mapped_column(Integer, default=0)
    studies: Mapped[list] = mapped_column(JSONType, default=list)  # what was found: type, date, series and image counts
    notes: Mapped[list] = mapped_column(JSONType, default=list)  # plain words about what was left out
    error: Mapped[str | None] = mapped_column(Text)


class DicomStudy(TimestampMixin, Base):
    """The pictures of one scan, from its DICOM files. Filed under an ImagingStudy once it's clear whose
    they are; until then imaging_study_id is empty and nobody can open them. See ingest/dicom.py."""

    __tablename__ = "dicom_study"
    __table_args__ = (UniqueConstraint("person_id", "study_uid"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    imaging_study_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("imaging_study.id", ondelete="SET NULL"), index=True)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account.id", ondelete="SET NULL"))
    study_uid: Mapped[str] = mapped_column(String(128))
    modality: Mapped[str] = mapped_column(String(20), default="other")
    body_part: Mapped[str | None] = mapped_column(String(200))
    studied_on: Mapped[date | None] = mapped_column(Date)
    facility: Mapped[str | None] = mapped_column(String(200))
    ordered_by: Mapped[str | None] = mapped_column(String(200))
    printed_name: Mapped[str | None] = mapped_column(SealedText)
    printed_birth_date: Mapped[date | None] = mapped_column(Date)
    printed_age: Mapped[int | None] = mapped_column(Integer)
    person_check: Mapped[str | None] = mapped_column(String(20))  # match | mismatch | unknown, as on a report
    person_hint: Mapped[dict | None] = mapped_column(JSONType)

    @property
    def collected_on(self) -> date | None:  # the name pipeline.identify() reads, as on a report
        return self.studied_on


class DicomSeries(TimestampMixin, Base):
    __tablename__ = "dicom_series"
    __table_args__ = (UniqueConstraint("study_id", "series_uid"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    study_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dicom_study.id", ondelete="CASCADE"), index=True)
    series_uid: Mapped[str] = mapped_column(String(128))
    number: Mapped[int | None] = mapped_column(Integer)
    modality: Mapped[str | None] = mapped_column(String(16))
    description: Mapped[str | None] = mapped_column(String(200))


class DicomImage(TimestampMixin, Base):
    """One DICOM file with pictures in it. The file is in storage.py's store, by its hash."""

    __tablename__ = "dicom_image"
    __table_args__ = (UniqueConstraint("series_id", "sop_uid"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    series_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("dicom_series.id", ondelete="CASCADE"), index=True)
    sop_uid: Mapped[str] = mapped_column(String(128))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int] = mapped_column(BigInteger)
    instance: Mapped[int | None] = mapped_column(Integer)  # its place in the series, as numbered in the file
    frames: Mapped[int] = mapped_column(Integer, default=1)  # more than one: a clip or a stack in one file


class ProfileItem(TimestampMixin, Base):
    """Conditions, allergies, vaccinations, procedures, family history."""

    __tablename__ = "profile_item"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # condition | allergy | vaccination | procedure | family | contact
    name: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str | None] = mapped_column(String(300))
    date_from: Mapped[date | None] = mapped_column(Date)
    date_to: Mapped[date | None] = mapped_column(Date)
    sensitive: Mapped[bool] = mapped_column(Boolean, default=False)
    diagnosed_by: Mapped[str | None] = mapped_column(String(200))  # from the hospital's record, or typed: never worked out
    visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("visit.id", ondelete="SET NULL"), index=True)  # the visit it was diagnosed at


class Visit(TimestampMixin, Base):
    __tablename__ = "visit"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    provider: Mapped[str] = mapped_column(String(200))
    referred_by: Mapped[str | None] = mapped_column(String(200))
    specialty: Mapped[str | None] = mapped_column(String(100))
    reason: Mapped[str | None] = mapped_column(String(300))
    notes: Mapped[str | None] = mapped_column(SealedText)
    followups: Mapped[list] = mapped_column(JSONType, default=list)
    # What was said, from recording the visit (visit_audio.py): as the speech-to-text server wrote it, then as
    # anyone who may edit the record corrected it.
    transcript: Mapped[str | None] = mapped_column(SealedText)
    # What the household's AI suggested from it, as JSON: {"status", "note", "items": [{"id", "kind", "text",
    # "due_on", "added"}]}. Sealed like the words they come from. Nothing in it is added until someone ticks it.
    suggestions: Mapped[str | None] = mapped_column(SealedText)


class VisitRecording(TimestampMixin, Base):
    """A recording of a visit on its way to becoming words. The audio waits under data_dir/incoming, never in a
    backup, and is deleted once it's transcribed or given up on; this row stays to say how it went."""

    __tablename__ = "visit_recording"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    visit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("visit.id", ondelete="CASCADE"), index=True)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(12), default="queued")  # queued | working | done | failed
    mime: Mapped[str] = mapped_column(String(80))
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    seconds: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)  # a plain message for the visit page, never health data


class DoctorMerge(Base):
    """Two ways a doctor's or clinic's name was printed that someone said are the same. Only ever made by hand, and
    can be undone. Per person, so what is said about one person's doctors shows nothing of another's. See doctors.py."""

    __tablename__ = "doctor_merge"
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), primary_key=True)  # doctor | clinic
    name_key: Mapped[str] = mapped_column(String(200), primary_key=True)
    into_key: Mapped[str] = mapped_column(String(200))


class Question(TimestampMixin, Base):
    __tablename__ = "question"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    visit_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("visit.id", ondelete="SET NULL"))
    text: Mapped[str] = mapped_column(SealedText)
    source: Mapped[str | None] = mapped_column(String(200))
    done: Mapped[bool] = mapped_column(Boolean, default=False)


class Reminder(TimestampMixin, Base):
    """Retest and follow-up reminders (medicine reminders come from schedules)."""

    __tablename__ = "reminder"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(SealedText)  # up to 300 characters; a scan's follow-up in the report's words
    due_on: Mapped[date] = mapped_column(Date)
    analyte: Mapped[str | None] = mapped_column(String(60))
    imaging_study_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("imaging_study.id", ondelete="SET NULL"), index=True)  # the reminder outlives the scan
    paper_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("paper.id", ondelete="SET NULL"), index=True)  # a paper's expiry date
    done: Mapped[bool] = mapped_column(Boolean, default=False)


class Episode(TimestampMixin, Base):
    __tablename__ = "episode"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    analytes: Mapped[list] = mapped_column(JSONType, default=list)
    document_ids: Mapped[list] = mapped_column(JSONType, default=list)
    visit_ids: Mapped[list] = mapped_column(JSONType, default=list)
    medication_ids: Mapped[list] = mapped_column(JSONType, default=list)


# ---------------------------------------------------------------- optional sections (sections.py)


class Paper(TimestampMixin, Base):
    """Health paperwork that isn't a lab report: an insurance card, a doctor's letter, a bill. Kept to be
    found again, never read for values and never sent to an AI. See api/paperwork.py."""

    __tablename__ = "paper"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="other")  # paperwork.KINDS
    title: Mapped[str] = mapped_column(SealedText)
    dated_on: Mapped[date | None] = mapped_column(Date)  # an insurance card's: the first day it applied
    expires_on: Mapped[date | None] = mapped_column(Date)  # an insurance card's: its last day; empty while it's current
    notes: Mapped[str | None] = mapped_column(SealedText)
    # An insurance card's details, typed in (they're never read off the card for this).
    insurer: Mapped[str | None] = mapped_column(SealedText)
    plan: Mapped[str | None] = mapped_column(SealedText)
    member_id: Mapped[str | None] = mapped_column(SealedText)
    group_number: Mapped[str | None] = mapped_column(SealedText)
    phone: Mapped[str | None] = mapped_column(SealedText)  # member services
    coverage: Mapped[str | None] = mapped_column(String(20))  # medical | dental | vision | pharmacy
    subscriber_name: Mapped[str | None] = mapped_column(SealedText)
    subscriber_id: Mapped[str | None] = mapped_column(SealedText)
    relation: Mapped[str | None] = mapped_column(SealedText)  # to the subscriber: self, spouse, child...
    rx_bin: Mapped[str | None] = mapped_column(SealedText)
    rx_pcn: Mapped[str | None] = mapped_column(SealedText)
    rx_group: Mapped[str | None] = mapped_column(SealedText)
    payer_id: Mapped[str | None] = mapped_column(SealedText)
    copay_pcp: Mapped[str | None] = mapped_column(SealedText)
    copay_specialist: Mapped[str | None] = mapped_column(SealedText)
    copay_urgent: Mapped[str | None] = mapped_column(SealedText)
    copay_er: Mapped[str | None] = mapped_column(SealedText)
    provider_phone: Mapped[str | None] = mapped_column(SealedText)
    # Which of those were read off the card's pictures on this server (ingest/card.py), until someone checks them.
    read_fields: Mapped[list[str]] = mapped_column(JSONType, default=list, server_default="[]")
    details_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Shown, details and pictures, on the person's emergency card: to anyone who can see the card, emergency-only
    # access too, and only while the card is in force (paperwork.standing). Off until someone ticks it, per card.
    on_emergency_card: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    added_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account.id", ondelete="SET NULL"))
    files: Mapped[list[PaperFile]] = relationship(back_populates="paper", cascade="all, delete-orphan", order_by="PaperFile.position")


class CareProvider(TimestampMixin, Base):
    """Someone a person sees regularly: their primary care doctor, dentist, eye doctor and so on. A history: a new
    primary care doctor gives the last one an end date, and both stay."""

    __tablename__ = "care_provider"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # care.ROLES
    name: Mapped[str] = mapped_column(SealedText)
    practice: Mapped[str | None] = mapped_column(SealedText)
    specialty: Mapped[str | None] = mapped_column(SealedText)
    phone: Mapped[str | None] = mapped_column(SealedText)
    address: Mapped[str | None] = mapped_column(SealedText)
    notes: Mapped[str | None] = mapped_column(SealedText)
    since: Mapped[date | None] = mapped_column(Date)
    until: Mapped[date | None] = mapped_column(Date)  # the last day; empty while they're still seeing them


class PaperFile(Base):
    """One page or photo of a paper (an insurance card has a front and a back). The file itself is in ingest/storage.py."""

    __tablename__ = "paper_file"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    paper_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("paper.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    filename: Mapped[str] = mapped_column(String(300))
    mime: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    text: Mapped[str | None] = mapped_column(SealedText)  # read on this server by Tesseract, only for search
    text_status: Mapped[str] = mapped_column(String(10), default="queued")  # queued | done | none | failed
    paper: Mapped[Paper] = relationship(back_populates="files")


class Workout(TimestampMixin, Base):
    """One bout of exercise. Typed in (source "manual"), or brought in by an import, which gives its own
    id for the workout so that importing the same file twice adds nothing. See exercise.py."""

    __tablename__ = "workout"
    __table_args__ = (UniqueConstraint("person_id", "source", "external_id"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))  # exercise.KINDS
    day: Mapped[date] = mapped_column(Date, index=True)
    minutes: Mapped[int] = mapped_column(Integer)
    distance: Mapped[float | None] = mapped_column(Float)
    distance_unit: Mapped[str | None] = mapped_column(String(2))  # km | mi, as entered
    effort: Mapped[str | None] = mapped_column(String(10))  # easy | moderate | hard
    notes: Mapped[str | None] = mapped_column(SealedText)
    source: Mapped[str] = mapped_column(String(30), default="manual")
    external_id: Mapped[str | None] = mapped_column(String(200))  # the importer's id for it; none when typed in
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What a device measured, when it brought the workout in (none when typed in): its name for the activity, its own
    # strain score, heart rate, energy in kcal, and minutes in heart-rate zones 1 to 5
    activity: Mapped[str | None] = mapped_column(String(60))
    strain: Mapped[float | None] = mapped_column(Float)
    avg_hr: Mapped[int | None] = mapped_column(Integer)
    max_hr: Mapped[int | None] = mapped_column(Integer)
    energy: Mapped[int | None] = mapped_column(Integer)
    zone_minutes: Mapped[list | None] = mapped_column(JSONType)


# ---------------------------------------------------------------- connections


class Connection(TimestampMixin, Base):
    """A live link that brings one person's own records in from outside: a health system over SMART on FHIR,
    or Whoop. Records only come in; see connect/."""

    __tablename__ = "connection"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    service: Mapped[str] = mapped_column(String(20))  # smart | whoop
    base_url: Mapped[str] = mapped_column(String(500))  # the health system's FHIR address, or Whoop's API
    name: Mapped[str] = mapped_column(String(200))  # what to call it: the health system, or Whoop
    status: Mapped[str] = mapped_column(String(20), default="signing_in")  # signing_in | on | sign_in_again | held
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("account.id", ondelete="SET NULL"))
    # While someone signs in at the source: a hash of OAuth's state, and PKCE's verifier.
    oauth_state: Mapped[str | None] = mapped_column(String(64), index=True)
    oauth_verifier: Mapped[str | None] = mapped_column(SealedText)
    oauth_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    endpoints: Mapped[dict] = mapped_column(JSONType, default=dict)  # where to sign in, get and revoke tokens; what it supports
    access_token: Mapped[str | None] = mapped_column(SealedText)
    refresh_token: Mapped[str | None] = mapped_column(SealedText)
    granted_scope: Mapped[str | None] = mapped_column(Text)  # what the source said this sign-in may read
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_ref: Mapped[str | None] = mapped_column(String(200))  # whose record at the source: a FHIR Patient id, a Whoop user id
    printed_name: Mapped[str | None] = mapped_column(String(200))  # the name the source has for them
    printed_birth_date: Mapped[date | None] = mapped_column(Date)
    cursor: Mapped[dict] = mapped_column(JSONType, default=dict)  # how far each kind of record has been brought in
    last_tried_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summary: Mapped[str | None] = mapped_column(String(300))  # what the last check brought in, in words
    error: Mapped[str | None] = mapped_column(String(300))  # why the last check didn't work, in words
    signed_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # the last sign-in that finished
    # How long the person allowed at the hospital's page (Epic asks; it doesn't tell the app): forever | 1y | 6m | 3m | 1m |
    # 1w | 1d | date, and the day that ends. None: not said.
    access_lasts: Mapped[str | None] = mapped_column(String(10))
    access_until: Mapped[date | None] = mapped_column(Date)


class ConnectionItem(Base):
    """A record a connection brought in, by its id at the source, so bringing it in again never adds it twice.
    Kept per person when a connection is removed, so connecting again doesn't either."""

    __tablename__ = "connection_item"
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), primary_key=True)
    source: Mapped[str] = mapped_column(String(520), primary_key=True)  # "smart <FHIR address>" or "whoop"
    ref: Mapped[str] = mapped_column(String(200), primary_key=True)  # "Observation/abc", "sleep/<uuid>"
    version: Mapped[str | None] = mapped_column(String(100))
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document.id", ondelete="SET NULL"), index=True)
    profile_item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("profile_item.id", ondelete="SET NULL"))
    # Who was named on a record with no page of its own here: {"kind", "what", "on", "did", "ordered", "ordered_on", "org", "from"}
    people: Mapped[dict | None] = mapped_column(JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql"))
    # A hospital's medicine waiting for the person to say whether they take it, never filed on its own:
    # {"kind": "medicine", "name", "dose", "instructions", "prescriber", "started_on", "reason", "from", "answer"}.
    # "answer" is None until someone says: "added" (with "medication_id") or "no".
    offer: Mapped[dict | None] = mapped_column(JSON(none_as_null=True).with_variant(JSONB(none_as_null=True), "postgresql"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------------------------------------------------------------- chat


class Chat(TimestampMixin, Base):
    __tablename__ = "chat"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("account.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="chat", cascade="all, delete-orphan", order_by="ChatMessage.created_at"
    )


class ChatMessage(TimestampMixin, Base):
    __tablename__ = "chat_message"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    chat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chat.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(12))  # user | assistant
    content: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSONType, default=dict)
    chat: Mapped[Chat] = relationship(back_populates="messages")


# ---------------------------------------------------------------- system


class Job(TimestampMixin, Base):
    __tablename__ = "job"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    payload: Mapped[dict] = mapped_column(JSONType, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)  # queued | running | done | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Setting(Base):
    __tablename__ = "setting"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSONType)


class Problem(Base):
    """Something wrong with the install that someone should know about: a backup
    that failed, an AI that can't be reached. Never holds health data or names."""
    __tablename__ = "problem"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    message: Mapped[str] = mapped_column(Text)
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    count: Mapped[int] = mapped_column(Integer, default=1)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditEvent(Base):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    person_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict] = mapped_column(JSONType, default=dict)
