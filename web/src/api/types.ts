// JSON shapes returned by the TabberHealth API (backend/tabberhealth/serialize.py,
// insights.py and the routers). Hand-written to match the server.

export type Role = 'self' | 'caregiver' | 'viewer' | 'emergency';
export type Flag = 'ok' | 'border' | 'low' | 'high' | 'critical' | 'abnormal'; // abnormal: a worded result that isn't the usual one, "Positive" where negative is usual
export type ResultStatus = 'pending' | 'auto' | 'confirmed' | 'rejected';
export type DocStatus = 'queued' | 'processing' | 'review' | 'done' | 'failed';
export type PersonCheck = 'match' | 'mismatch' | 'unknown' | null;
/** Why a report isn't a plain match for the person it was added to. */
export type PersonReason = 'name_differs' | 'birth_differs' | 'age_differs' | 'fits_other' | 'several' | 'one_word' | 'no_name';

export interface AppState {
  version: string;
  setup_complete: boolean;
  signed_in: boolean;
  oidc: boolean;
  oidc_name: string;
  /** Where people using this server can get its source code (AGPL-3.0 section 13). */
  source_url: string;
}

export interface Person {
  id: string;
  name: string;
  full_name: string | null;
  other_names: string[];
  birth_date: string | null;
  sex: 'female' | 'male' | null;
  color: string;
  blood_group: string | null;
  is_demo: boolean;
  role: Role | null;
  /** Their photo, for anyone who can see them. Null shows their initial. */
  photo_url: string | null;
}

export interface Me {
  id: string;
  email: string;
  name: string;
  is_admin: boolean;
  simple_mode: boolean;
  /** This login's language, in simple mode and the full app. */
  language: 'en' | 'hi';
  /** False for accounts that only sign in with single sign-on. */
  has_password: boolean;
  /** Open problems with the install (admins only; 0 for everyone else). */
  problems: number;
  /** Has confirmed reading the current "what TabberHealth is and isn't". */
  understood: boolean;
  people: Person[];
  /** Records someone has offered to hand over to this account. */
  handovers: { person_id: string; name: string; from: string | null }[];
  /** The optional sections the household has switched on. */
  sections: SectionKey[];
}

export type SectionKey = 'paperwork' | 'exercise';

export interface AccessList {
  access: AccessRow[];
  /** Whether this account may change who sees the record (its owner, or a caregiver when it has none). */
  can_manage: boolean;
  adult: boolean;
  handover: { account_id: string; name: string } | null;
}

export interface AccessRow {
  account_id: string;
  name: string;
  email: string;
  role: Role;
  share_sensitive: boolean;
  /** "Their phone may get my reminders": the owner's half; the other half is theirs (MyReminders). */
  reminders_allowed: boolean;
}

/** This login's own ntfy topic, and whose reminders it asks for there. */
export interface MyReminders {
  /** The household's ntfy server, where the topic is; null while the household has no ntfy address. */
  server: string | null;
  topic: string;
  people: { person_id: string; name: string; own: boolean; on: boolean; allowed: boolean }[];
}

export interface Account {
  id: string;
  name: string;
  email: string;
  is_admin: boolean;
  simple_mode: boolean;
  sso: boolean;
}

export interface AuditEvent {
  at: string;
  who: string;
  action: string;
  detail: Record<string, unknown> | null;
}

// ---------------------------------------------------------------- documents

export interface DocCounts {
  pending?: number;
  auto?: number;
  confirmed?: number;
  rejected?: number;
}

export interface Doc {
  id: string;
  person_id: string | null;
  filename: string;
  mime: string;
  size: number;
  pages: number | null;
  kind: string;
  source: string | null;
  status: DocStatus;
  error: string | null;
  title: string | null;
  collected_on: string | null;
  date_other: string | null;
  lab_name: string | null;
  ordering_doctor: string | null;
  clinic_address: string | null;
  performed_by: string | null;
  ordered_on: string | null;
  details_to_check: boolean;
  /** On the single report's page only, not in lists. */
  my_understanding?: string | null;
  doctor_said?: string | null;
  printed_name: string | null;
  printed_birth_date: string | null;
  printed_age: number | null;
  fasting: boolean | null;
  method: string | null;
  person_check: PersonCheck;
  person_hint: { reason: PersonReason; suggest: string[] } | null;
  reading_gaps: { unread: number[]; cut_off: number[] } | null;
  auto_accept: boolean;
  created_at: string | null;
  counts: DocCounts;
  /** What a file import brought in, in plain sentences. Empty for reports. */
  import_note: string[];
  /** an earlier report this one looks like a copy of */
  copy_of: string | null;
  person_name?: string | null;
}

export interface Issue {
  code: string;
  text: string;
  [k: string]: unknown;
}

export interface Result {
  /** Exact row on the page (fractions of the page height), when the PDF has a text layer. */
  box?: { top: number; height: number } | null;
  id: string;
  person_id: string;
  document_id: string | null;
  analyte: string | null;
  name: string;
  common: string | null;
  system: string;
  printed_name: string | null;
  value: number | null;
  value_text: string | null;
  unit: string | null;
  value_std: number | null;
  unit_std: string | null;
  ref_low: number | null;
  ref_high: number | null;
  ref_text: string | null;
  flag: Flag | null;
  collected_on: string | null;
  lab_name: string | null;
  page: number | null;
  line: number | null;
  status: ResultStatus;
  confidence: number | null;
  issues: Issue[];
  confirmed_at: string | null;
}

export interface DocDetail {
  document: Doc;
  results: Result[];
  page_texts: string[];
  study: ImagingStudy | null;
}

export interface ReportsResponse {
  person_id: string;
  added: Doc[];
  skipped: { filename: string; reason: string }[];
}

export interface UploadResponse {
  added: Doc[];
  skipped: { filename: string; reason: string }[];
}

// ---------------------------------------------------------------- labs

export interface Band {
  low: number | null;
  high: number | null;
  source: 'lab' | 'typical' | 'none';
}

export interface SeriesPoint {
  id: string;
  date: string;
  value: number;
  flag: Flag | null;
  status: ResultStatus;
  lab: string | null;
  document_id: string | null;
  page: number | null;
  line: number | null;
  ref_low: number | null;
  ref_high: number | null;
  printed: { value: number | null; unit: string | null };
  followup: { kind: FollowUpKind; note: string | null } | null;
}

export type FollowUpKind = 'seen' | 'retested' | 'treated' | 'expected' | 'not_done' | 'unsure';

export interface MiniPoint {
  date: string;
  value: number;
  flag?: Flag | null;
}

export interface OverviewMarker {
  analyte: string;
  name: string;
  common: string | null;
  unit: string | null;
  latest: SeriesPoint;
  previous: SeriesPoint | null;
  status: Flag | null;
  change_pct: number | null;
  count: number;
  band: Band;
  points: MiniPoint[];
}

export interface OtherResult {
  name: string;
  value: number | null;
  value_text: string | null;
  unit: string | null;
  ref_low: number | null;
  ref_high: number | null;
  ref_text: string | null;
  flag: string | null;
  on: string | null;
  document_id: string | null;
  /** The same test on an earlier day. */
  before: { value: number | null; value_text: string | null; unit: string | null; flag: string | null; on: string | null } | null;
}

export interface Overview {
  groups: { system: string; name: string; markers: OverviewMarker[] }[];
  dates: string[];
  labs: string[];
  /** Results with no chart here, under the name the record gave them. */
  others: OtherResult[];
}

export interface SeriesMed {
  id: string;
  name: string;
  dose: string | null;
  started_on: string | null;
  stopped_on: string | null;
  kind: string;
}

export interface CompareRow {
  analyte: string;
  name: string;
  unit: string | null;
  before: number;
  after: number;
  n_before: number;
  n_after: number;
  change_pct: number | null;
}

export interface Series {
  analyte: string;
  name: string;
  common: string | null;
  unit: string | null;
  system: string;
  about: string;
  related: string[];
  points: SeriesPoint[];
  band: Band;
  target: { low: number | null; high: number | null; note: string | null } | null;
  medications: SeriesMed[];
  labs: string[];
  compare?: { pivot: string; rows: CompareRow[] };
}

export interface ChangeItem {
  analyte: string;
  name: string;
  unit: string | null;
  value: number;
  previous: number;
  previous_date: string;
  change_pct: number;
  status: Flag | null;
  previous_status: Flag | null;
  rises_in_a_row: number;
  points: MiniPoint[];
  band: Band;
  sentence: string;
  score: number;
}

export interface WhatChanged {
  on: string | null;
  since: string | null;
  items: ChangeItem[];
}

export interface Calculator {
  key: string;
  name: string;
  value: number;
  unit: string;
  band: string;
  about: string;
  on: string;
}

export interface CatalogAnalyte {
  slug: string;
  name: string;
  common: string | null;
  system: string;
  unit: string;
  about: string;
}

export interface Catalog {
  systems: Record<string, string>;
  analytes: CatalogAnalyte[];
}

// ---------------------------------------------------------------- today

export interface DoseSlot {
  medication_id: string;
  name: string;
  dose: string | null;
  kind: string;
  slot: string;
  instructions: string | null;
  food: string | null;
  as_needed: boolean;
  status: 'taken' | 'skipped' | null;
  at: string | null;
}

export interface Reminder {
  id: string;
  text: string;
  due_on: string | null;
  analyte: string | null;
  done: boolean;
  imaging_study_id?: string | null;
  paper_id?: string | null;
  source?: ReminderSource | null;
}

/** Where a reminder came from, when that's known. */
export interface ReminderSource {
  kind: 'scan' | 'visit' | 'marker' | 'paper';
  id: string;
  label: string;
  on: string | null;
}

export interface Reminders {
  overdue: Reminder[];
  upcoming: Reminder[];
  done: Reminder[];
}

/** What became of a scan's follow-up. due_on is our sum from the scan date, not on the report. */
export interface FollowUpStatus {
  state: 'reminder' | 'to_check' | 'not_set' | 'too_old' | 'no_date' | 'no_scan_date';
  due_on: string | null;
  reminder: Reminder | null;
}

export interface Followup {
  text: string;
  due_on?: string | null;
  analyte?: string | null;
  reminder_id?: string;
  [k: string]: unknown;
}

export interface Measurement {
  label: string;
  value: string;
  unit: string | null;
  /** the page it's printed on, when the report has more than one */
  page?: number | null;
  /** read from the picture of the page and not found in its text: worth a look against the page */
  unchecked?: boolean;
}

export interface ImagingStudy {
  id: string;
  person_id: string;
  document_id: string | null;
  modality: string;
  modality_name: string;
  test_name: string | null;
  body_part: string | null;
  studied_on: string | null;
  facility: string | null;
  clinic_address: string | null;
  performed_by: string | null;
  ordered_by: string | null;
  ordered_on: string | null;
  details_to_check: boolean;
  my_understanding: string | null;
  doctor_said: string | null;
  findings: string | null;
  impression: string | null;
  follow_up: string | null;
  /** The printed words as read, for a test with no findings to copy. */
  report_text: string | null;
  measurements: Measurement[];
  status: 'pending' | 'confirmed';
  not_on_page: string[];
  /** Scan images under this record, from DICOM files. */
  pictures: { id: string; series: number; images: number; frames: number }[];
  follow_up_status?: FollowUpStatus | null; // on the Scans page's list
}

export interface ScanImport {
  id: string;
  status: 'receiving' | 'queued' | 'reading' | 'done' | 'failed';
  bytes_in: number;
  bytes_read: number;
  images_added: number;
  images_known: number;
  studies: {
    study_id: string;
    imaging_id: string | null;
    modality_name: string;
    body_part: string | null;
    studied_on: string | null;
    series: number;
    images: number;
    added: number;
    known: number;
    held: boolean;
    attached: boolean;
    elsewhere: string | null;
  }[];
  notes: string[];
  error: string | null;
  created_at: string;
}

/** Scan images waiting for someone to say whose they are. */
export interface HeldScan {
  id: string;
  person_id: string;
  modality_name: string;
  body_part: string | null;
  studied_on: string | null;
  printed_name: string | null;
  printed_birth_date: string | null;
  printed_age: number | null;
  person_check: 'mismatch' | 'unknown' | null;
  person_hint: { reason: PersonReason; suggest: string[] } | null;
  series: number;
  images: number;
}

export interface ScanStudyView {
  id: string;
  modality: string;
  modality_name: string;
  ct: boolean;
  body_part: string | null;
  studied_on: string | null;
  series: { id: string; number: number | null; modality: string | null; description: string | null; images: number; frames: number }[];
}

export interface Visit {
  id: string;
  person_id: string;
  at: string;
  provider: string;
  referred_by: string | null;
  specialty: string | null;
  reason: string | null;
  notes: string | null;
  followups: Followup[];
  open_questions?: number;
}

export interface DoctorEntry {
  role: 'visit' | 'upcoming' | 'referred' | 'referred_to' | 'ordered' | 'performed' | 'prescribed' | 'diagnosed' | 'care_team' | 'at';
  what: string;
  on: string | null;
  record: { type: 'visit' | 'scan' | 'report' | 'medicine' | 'diagnosis'; id: string } | null;
  to_check: boolean;
  place: string | null;
  ordered_on: string | null;
  follow_up: string[];
  from: string | null;
}

export interface DoctorGroup {
  kind: 'doctor' | 'clinic';
  key: string;
  name: string;
  names: { key: string; name: string; merged: boolean }[];
  last_on: string | null;
  address: string | null;
  to_check: boolean;
  entries: DoctorEntry[];
}

export interface NotConnected {
  type: 'diagnosis' | 'medicine' | 'report' | 'scan';
  id: string;
  label: string;
  on: string | null;
}

export interface Doctors {
  doctors: DoctorGroup[];
  clinics: DoctorGroup[];
  not_connected: NotConnected[];
}

export interface Today {
  person_id: string;
  needs_review: {
    documents: number;
    processing: number;
    values: number;
    whose: { id: string; printed_name: string | null; reason: PersonReason | null }[];
    scans_whose: { id: string; printed_name: string | null }[];
    latest: { id: string; lab_name: string | null; collected_on: string | null; filename: string }[];
  };
  /** Connections that need someone; only for people who may edit the record. */
  connections: {
    id: string;
    service: ConnectionService;
    name: string;
    kind: 'records' | 'device';
    why: 'failing' | 'sign_in' | 'whose' | 'quiet' | 'ending';
    last_ok_at: string | null;
    last_reading_at: string | null;
    /** With "ending": the day a hospital sign-in's access runs out. */
    access_until: string | null;
  }[];
  critical: { id: string; analyte: string | null; name: string; value: number | null; unit: string | null; on: string }[];
  /** Urgent results that are no longer new and nobody has said what became of. */
  followups: { id: string; analyte: string | null; name: string; value: number | null; unit: string | null; on: string }[];
  what_changed: WhatChanged;
  visits: Visit[];
  reminders: Reminder[];
  reminders_later: number;
  refills: { medication_id: string; name: string; days_left: number }[];
  meds_today: DoseSlot[];
}

// ---------------------------------------------------------------- medicines

export type MedKind = 'rx' | 'otc' | 'supplement';

export interface Medication {
  id: string;
  person_id: string;
  name: string;
  kind: MedKind;
  brand: string | null;
  dose: string | null;
  instructions: string | null;
  times: string[];
  schedule: MedSchedule | null;
  how_often: string;
  food: MedFood | null;
  food_note: string | null;
  next_due?: string | null;
  started_on: string | null;
  stopped_on: string | null;
  stop_reason: string | null;
  reason: string | null;
  prescriber: string | null;
  reminders: boolean;
  pack_size: number | null;
  pack_started_on: string | null;
  related_analytes: string[];
  refill_days_left: number | null;
  replaces_id: string | null;
}

/** Not every day. No schedule is every day, or as needed if there are no times. Days count from 0, Monday. */
export type MedSchedule = { kind: 'weekly'; days: number[] } | { kind: 'every'; every: number } | { kind: 'monthly'; day: number };
export type MedFood = 'before' | 'with' | 'after' | 'empty';

export interface MedIn {
  name: string;
  kind: MedKind;
  brand?: string | null;
  dose?: string | null;
  instructions?: string | null;
  times: string[];
  schedule?: MedSchedule | null;
  food?: MedFood | null;
  started_on?: string | null;
  /** a course's first day without, such as after 7 days of antibiotics */
  stops_on?: string | null;
  reason?: string | null;
  prescriber?: string | null;
  reminders: boolean;
  pack_size?: number | null;
  pack_started_on?: string | null;
  /** the visit it was prescribed at */
  visit_id?: string | null;
}

export interface Adherence {
  days: number;
  medications: { medication_id: string; name: string; expected: number; taken: number; missed: number }[];
}

// ---------------------------------------------------------------- body

export type Metric =
  | 'weight'
  | 'bp'
  | 'heart_rate'
  | 'hrv'
  | 'hrv_rmssd'
  | 'sleep'
  | 'steps'
  | 'waist'
  | 'height'
  | 'body_fat'
  | 'glucose_home'
  | 'temperature'
  | 'spo2'
  | 'respiratory_rate'
  | 'skin_temp'
  | 'sleep_efficiency'
  | 'sleep_performance'
  | 'whoop_recovery'
  | 'whoop_strain'
  | 'sleep_deep'
  | 'sleep_rem'
  | 'sleep_light'
  | 'sleep_awake'
  | 'sleep_need'
  | 'sleep_disturbances'
  | 'sleep_consistency'
  | 'energy'
  | 'max_heart_rate'
  | 'muscle_mass'
  | 'body_water'
  | 'bone_mass'
  | 'protein'
  | 'visceral_fat'
  | 'bmr'
  | 'metabolic_age';

/** How a reading was taken: see lib/readingContext.ts */
export type VitalContext = Record<string, string | number | boolean>;

export interface Vital {
  id: string;
  metric: Metric;
  value: number;
  value2: number | null;
  unit: string;
  at: string;
  source: string | null;
  /** Which one, by name: the connection ("Example Health", "Wyze scale"), the export file, or who typed it in. */
  origin?: string | null;
  context: VitalContext | null;
}

export interface JournalEntry {
  id: string;
  at: string;
  text: string;
  tags: string[];
  severity: number | null;
  sensitive: boolean;
}

// ---------------------------------------------------------------- profile

export type ProfileKind = 'condition' | 'allergy' | 'vaccination' | 'procedure' | 'family' | 'smoking' | 'care_plan' | 'goal' | 'implant' | 'contact';

export interface ProfileItem {
  id: string;
  kind: ProfileKind;
  name: string;
  detail: string | null;
  date_from: string | null;
  date_to: string | null;
  sensitive: boolean;
  diagnosed_by: string | null;
  visit_id?: string | null;
}

/** What came of a visit, each kept in Profile and Medicines. */
export interface VisitAfter {
  diagnoses: ProfileItem[];
  /** The hospital's own notes from this visit, from a connection. */
  notes?: { id: string; title: string; on: string | null; by: string | null }[];
  started: Medication[];
  changed: Medication[];
  stopped: Medication[];
}

export interface Emergency {
  name: string;
  birth_date: string | null;
  blood_group: string | null;
  allergies: ProfileItem[];
  conditions: ProfileItem[];
  contacts: ProfileItem[];
  /** Implants still in. Missing from a copy a device kept from before they were on the card. */
  implants?: ProfileItem[];
  medications: string[];
  /** Insurance cards in force today and ticked to show here. */
  insurance: CardInsurance[];
  primary_care: CareProvider | null;
  pharmacy: { name: string | null; phone: string | null; address: string | null } | null;
}

export type CareRole = 'primary_care' | 'dentist' | 'eye' | 'obgyn' | 'pediatrician' | 'specialist' | 'therapist' | 'other';

export interface CareProvider {
  id: string;
  role: CareRole;
  role_name: string;
  name: string;
  practice: string | null;
  specialty: string | null;
  phone: string | null;
  address: string | null;
  notes: string | null;
  since: string | null;
  /** Their last day; null while still seeing them. */
  until: string | null;
  current: boolean;
}

export interface PersonContact {
  home_address: string | null;
  phone: string | null;
  email: string | null;
  pharmacy_name: string | null;
  pharmacy_phone: string | null;
  pharmacy_address: string | null;
}

export interface Care {
  providers: CareProvider[];
  contact: PersonContact;
  roles: Record<CareRole, string>;
}

export interface InsuranceDetails {
  insurer: string | null;
  plan: string | null;
  member_id: string | null;
  group_number: string | null;
  phone: string | null;
}

/** The rest of what a US insurance card prints, read off it or typed in. */
export interface InsuranceExtra {
  subscriber_name?: string | null;
  subscriber_id?: string | null;
  relation?: string | null;
  rx_bin?: string | null;
  rx_pcn?: string | null;
  rx_group?: string | null;
  payer_id?: string | null;
  copay_pcp?: string | null;
  copay_specialist?: string | null;
  copay_urgent?: string | null;
  copay_er?: string | null;
  provider_phone?: string | null;
}

export type Coverage = 'medical' | 'dental' | 'vision' | 'pharmacy';

export interface CardInsurance extends InsuranceDetails, InsuranceExtra {
  id: string;
  title: string;
  dated_on: string | null;
  expires_on: string | null;
  /** Positions of its pictures, for /emergency/insurance/{id}/{n}.png. */
  pictures: number[];
}

// ---------------------------------------------------------------- visits

export interface Question {
  id: string;
  visit_id: string | null;
  text: string;
  source: string | null;
  done: boolean;
  created_at: string | null;
}

export interface VisitPrep {
  person: { name: string; birth_date: string | null; blood_group: string | null };
  visit: Visit;
  since: string;
  previous_visit: Visit | null;
  questions: Question[];
  results: {
    analyte: string;
    name: string;
    unit: string | null;
    before: number | null;
    before_on: string | null;
    now: number;
    now_on: string;
    flag: Flag | null;
    ref_low: number | null;
    ref_high: number | null;
  }[];
  medications: { name: string; dose: string | null; times: string[]; how_often: string | null; food: string | null; started_on: string | null; new: boolean; kind: MedKind }[];
  stopped: { name: string; dose: string | null; stopped_on: string; reason: string | null }[];
  journal: { at: string; text: string; tags: string[] }[];
  allergies: ProfileItem[];
  conditions: ProfileItem[];
  family: ProfileItem[];
  body: {
    weight?: { before: number | null; now: number; unit: string };
    bp?: { avg_sys: number; avg_dia: number; count: number };
  };
  wellbeing?: WellbeingSummary & { patterns: Pattern[] };
  /** Insurance cards in force, the primary care doctor and the pharmacy, for the front desk. */
  coverage?: {
    insurance: CardInsurance[];
    primary_care: CareProvider | null;
    pharmacy: { name: string | null; phone: string | null; address: string | null } | null;
  };
}

export interface VisitChanges {
  since: string;
  until: string;
  upcoming: boolean;
  basis: 'previous_visit' | 'twelve_months';
  previous_visit: { id: string; at: string; provider: string; specialty: string | null } | null;
  labs: { analyte: string; name: string; value: number; unit: string | null; on: string; flag: Flag | null; out_of_range: boolean; results: number; ref_low: number | null; ref_high: number | null }[];
  medicines: {
    started: { name: string; dose: string | null; on: string }[];
    changed: { name: string; from: string | null; to: string | null; on: string }[];
    stopped: { name: string; dose: string | null; on: string; reason: string | null }[];
  };
  body: {
    bp?: { readings: number; high_count: number; limit: string; high: { at: string; sys: number; dia: number }[] };
    weight?: { before: number; before_on: string; now: number; now_on: string; unit: string };
  };
  conditions: { new: ChangedItem[]; resolved: ChangedItem[] };
  allergies: { new: ChangedItem[]; resolved: ChangedItem[] };
  scans: { id: string; name: string; body_part: string | null; on: string; facility: string | null }[];
}

export interface ChangedItem {
  id: string;
  name: string;
  detail: string | null;
  on: string | null;
}

export type SuggestionKind = 'followup' | 'reminder' | 'question';

export interface Suggestion {
  id: string;
  kind: SuggestionKind;
  text: string;
  due_on: string | null;
  added: boolean;
}

export interface VisitRecordingInfo {
  id: string;
  status: 'queued' | 'working' | 'done' | 'failed';
  error: string | null;
  seconds: number | null;
  size: number;
  created_at: string | null;
}

export interface VisitRecordingState {
  stt: { ready: boolean; note: string | null };
  can_record: boolean;
  limits: { minutes: number; bytes: number };
  recordings: VisitRecordingInfo[];
  transcript: string | null;
  suggestions: { status: 'done' | 'no_ai' | 'outside' | 'failed' | 'empty'; note: string | null; items: Suggestion[] } | null;
  added?: { followups: number; reminders: number; questions: number };
}

export interface Episode {
  id: string;
  name: string;
  analytes: string[];
  document_ids: string[];
  visit_ids: string[];
  medication_ids: string[];
}

export interface TimelineEvent {
  type: string;
  date: string;
  title: string;
  subtitle?: string | null;
  id: string;
  status?: string;
  /** A report with no test date, shown on the day it was added. */
  undated?: boolean;
}

// ---------------------------------------------------------------- ask

export interface ToolCall {
  tool: string;
  args: Record<string, unknown>;
  summary: string;
}

export interface Citation {
  analyte: string;
  name: string;
  value: number;
  unit: string | null;
  date: string;
  lab: string | null;
}

/** Where an AI is, as the person asking needs to know it. */
export interface AIInfo {
  provider: string;
  model: string;
  /** Outside the house: questions to it are shielded and, by default, confirmed. */
  outside: boolean;
}

/** Which AIs this person's questions can go to (GET /people/:pid/chats/ai). */
export interface ChatAI {
  main: AIInfo | null;
  /** A cloud AI kept for one-off questions; the household's own AI stays in charge. */
  helper: AIInfo | null;
  hide_identity: boolean;
  /** Questions to the main AI wait for a confirmation (always true for the helper). */
  confirm: boolean;
}

/** What would leave the house if this question were sent. */
export interface AskPreview {
  ai: AIInfo;
  hide_identity: boolean;
  confirm: boolean;
  question: string;
  about: string;
  withheld: string[];
}

export interface SentMessage {
  role: 'system' | 'user' | 'assistant' | 'tool';
  content: string;
  name?: string;
  looked_up?: string[];
}

export interface AIPrivacy {
  hide_identity: boolean;
  reports: 'local' | 'redacted';
  confirm: boolean;
}

export type SupportKind = 'crisis' | 'emergency' | 'urgent';
export type SupportCountry = 'US' | 'IN' | 'UK';

export interface ChatMeta {
  /** A help note goes beside this answer. */
  support?: SupportKind;
  /** The answer's numbers got a second try; `withheld` when they still couldn't be matched to the record. */
  retried?: boolean;
  withheld?: boolean;
  doubted?: string[];
  /** Set when the answer came from an AI outside the house. */
  sent_to?: { provider: string; shielded: boolean };
  /** Exactly what was sent to it. */
  sent?: SentMessage[];
  tools?: ToolCall[];
  check?: { verified: string[]; guideline: string[]; unverified: string[]; yours?: string[]; dates_unverified?: string[] };
  citations?: Citation[];
  charts?: string[];
  model?: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  meta: ChatMeta;
  at: string;
}

export interface ChatSummary {
  id: string;
  title: string;
  at: string;
}

export interface ChatDetail {
  id: string;
  title: string;
  messages: ChatMessage[];
}

export interface AskResponse {
  chat_id: string;
  message: ChatMessage;
  question: ChatMessage;
}

// ---------------------------------------------------------------- settings

export interface LLMPublic {
  provider: string;
  provider_name: string;
  base_url: string;
  model: string;
  vision_model: string;
  has_key: boolean;
  header_names: string[];
  supports_tools: boolean | null;
  enabled: boolean;
  /** True when the address is on this network; null when it can't be told. */
  local: boolean | null;
  /** The server refuses any AI address outside the network (TABBERHEALTH_AI_LOCAL_ONLY). */
  local_only: boolean;
  /** The last "Check this model", saved with these settings. */
  check: ModelCheckSaved | null;
}

export type CheckStep = 'report' | 'scan' | 'ask';
export type CheckStatus = 'good' | 'limited' | 'poor' | 'skipped';
export type CheckVerdict = 'ready' | 'limited' | 'unsuitable';

export interface CheckResult {
  step: CheckStep;
  status: CheckStatus;
  summary: string;
  seconds?: number;
  quirks?: Record<string, unknown>;
}

export interface ModelCheckSaved {
  verdict: CheckVerdict;
  at: string;
  steps: Partial<Record<CheckStep, CheckStatus>>;
}

export interface AIProvider {
  id: string;
  name: string;
  where: 'local' | 'cloud' | 'other';
  base_url: string;
  key: 'none' | 'optional' | 'required';
  auth: 'bearer' | 'anthropic';
  key_url: string;
  note: string;
  headers: boolean;
  experimental: boolean;
}

export interface BackupSettings {
  configured: boolean;
  mode: 'passphrase' | 'key';
  keep: number;
  hour: number;
  folder: string;
}

export interface GeneralSettings {
  ntfy_url: string;
  ha_webhook: string;
  /** A monitor to check in with every few minutes (Uptime Kuma push, Healthchecks). */
  heartbeat_url: string;
  /** Tell it when Settings → Health lists problems. */
  heartbeat_problems: boolean;
  /** "20:00": a daily nudge to check in; empty for none. */
  checkin_reminder?: string;
}

export interface SettingsAll {
  llm: LLMPublic;
  llm_helper: LLMPublic;
  /** TABBERHEALTH_HEARTBEAT_URL is set, and wins over the setting. */
  heartbeat_from_env: boolean;
  ai_privacy: AIPrivacy;
  support_lines: SupportCountry | null;
  backup: BackupSettings;
  general: GeneralSettings;
  /** A saved notification address messages aren't sent to, and why: it's outside this network, or can't be found. */
  general_refused: Partial<Record<'ntfy_url' | 'ha_webhook', string>>;
  sections: Record<SectionKey, boolean>;
}

export interface LLMTestResult {
  ok: boolean;
  models?: string[];
  message?: string;
  latency_s?: number;
  reply?: string;
  supports_tools?: boolean;
  /** Whether it answered in the JSON shape TabberHealth asked for. */
  structured?: boolean;
  quirks?: Record<string, unknown>;
  local?: boolean | null;
}

export interface BackupFile {
  name: string;
  size: number;
  at: string;
}

export interface Health {
  version: string;
  database: string;
  llm: { configured: boolean; model: string; provider: string };
  jobs_pending: number;
  disk_free_gb: number | null;
  last_backup: string | null;
  outbound: string;
}

/** Something wrong with the install, for Settings → Health. Never holds health data. */
export interface Problem {
  id: string;
  kind: string;
  title: string;
  message: string;
  /** What to do about it. */
  fix: string;
  count: number;
  first_at: string;
  last_at: string;
  resolved_at: string | null;
  document_id: string | null;
  person_id: string | null;
}

/** The last 30 days in numbers (GET /usage). Counts and timings only. */
export interface Usage {
  days: number;
  reports: { total: number; by_ai: number; by_rules: number; imported: number; failed: number; seconds_ai: number | null; seconds_rules: number | null };
  values: { confirmed: number; auto: number; rejected: number; waiting: number };
  questions: { total: number; outside: number; seconds: number | null };
  storage: { documents_bytes: number; database_bytes: number | null };
  backups: { count: number; bytes: number; last_at: string | null };
  people: number;
  accounts: number;
  accuracy: { days: number; by_how: Accuracy[]; all: Accuracy | null };
}

/** How well reports were read, judged by the reviews (values confirmed as read, corrected, or set aside). */
export interface Accuracy {
  how?: string;
  reviewed: number;
  right: number;
  corrected: number;
  not_a_value: number;
  /** null until there are at least 10 reviewed values. */
  right_pct: number | null;
}

/** A check-in: scores 1 (bad) to 5 (good), pain 0 (none) to 4 (severe). Mood only for those who may see it. */
export interface CheckIn {
  id: string;
  day: string;
  at: string;
  feeling: number;
  energy: number | null;
  sleep: number | null;
  pain: number | null;
  mood: number | null;
  symptoms: { name: string; severity: number }[];
  note: string | null;
  note_private: boolean;
}

export interface WellbeingDay {
  day: string;
  feeling: number | null;
  energy: number | null;
  sleep: number | null;
  mood?: number | null;
  pain: number | null;
  symptoms: string[];
}

/** An observation from the check-ins, never a diagnosis, with a question for the doctor. */
export interface Pattern {
  kind: string;
  text: string;
  question: string;
}

export interface WellbeingSummary {
  checkins: number;
  since?: string;
  feeling?: number;
  trend?: 'better' | 'worse' | 'steady';
  symptoms?: { name: string; days: number }[];
  mood?: number | null;
}

export interface Wellbeing {
  days: number;
  can_mood: boolean;
  /** Recent check-ins suggest someone is struggling: show support, not analysis. */
  support: boolean;
  series: WellbeingDay[];
  medications: Medication[];
  lab_days: string[];
  wearables: { sleep: { day: string; value: number }[]; steps: { day: string; value: number }[] };
  patterns: Pattern[];
  symptom_choices: string[];
  summary: WellbeingSummary;
}

export type PeriodFlow = 'light' | 'medium' | 'heavy';

export interface Period {
  id: string;
  started_on: string;
  ended_on: string | null;
  flow: PeriodFlow | null;
  note: string | null;
}

export type Cycle =
  | { allowed: false }
  | {
      allowed: true;
      periods: Period[];
      summary: {
        cycles: number;
        usual: number | null;
        shortest: number | null;
        longest: number | null;
        next_from: string | null;
        next_to: string | null;
        last_started: string | null;
        ongoing: boolean;
      };
    };

// ---------------------------------------------------------------- optional sections

export type PaperKind = 'insurance' | 'letter' | 'referral' | 'bill' | 'prescription' | 'vaccination' | 'form' | 'other';

export interface PaperFile {
  n: number;
  filename: string;
  mime: string;
  size: number;
  /** Reading its words for search: queued, done, none (no words found) or failed. */
  text_status: 'queued' | 'done' | 'none' | 'failed';
}

export interface Paper extends InsuranceDetails, InsuranceExtra {
  id: string;
  kind: PaperKind;
  kind_name: string;
  title: string;
  dated_on: string | null;
  expires_on: string | null;
  notes: string | null;
  created_at: string | null;
  files: PaperFile[];
  reminder: Reminder | null;
  /** An insurance card ticked to show on the person's emergency card, which it does only while active. */
  on_emergency_card: boolean;
  /** An insurance card's place today, from its dates (`dated_on` to `expires_on`). Null for any other paper. */
  standing: 'active' | 'upcoming' | 'expired' | null;
  coverage?: Coverage | null;
  /** Fields read off an insurance card's pictures on the server, to check against them. */
  read_fields?: string[];
  details_to_check?: boolean;
  /** Its pictures' words are still being read. */
  reading?: boolean;
  /** When searching: the words around the match, as read off the paper. */
  found: string | null;
}

export interface Paperwork {
  papers: Paper[];
  kinds: Record<PaperKind, string>;
  /** Kinds this person has, in order. */
  present: PaperKind[];
  /** The words on a new paper are still being read: a search may find more soon. */
  reading: boolean;
}

export type WorkoutKind = 'walk' | 'run' | 'cycle' | 'swim' | 'strength' | 'yoga' | 'sport' | 'other';
export type Effort = 'easy' | 'moderate' | 'hard';

export interface Workout {
  id: string;
  kind: WorkoutKind;
  kind_name: string;
  day: string;
  minutes: number;
  distance: number | null;
  distance_unit: 'km' | 'mi' | null;
  effort: Effort | null;
  notes: string | null;
  /** manual, or the import it came from */
  source: string;
  /** What the device measured, when one brought it in. */
  activity: string | null;
  strain: number | null;
  avg_hr: number | null;
  max_hr: number | null;
  /** kcal */
  energy: number | null;
  /** Minutes in heart-rate zones 1 to 5. */
  zone_minutes: number[] | null;
}

export interface ExerciseWeek {
  start: string;
  end: string;
  total_minutes: number;
  count: number;
  days: { day: string; minutes: number }[];
}

export interface Exercise {
  week: ExerciseWeek;
  first_day: string | null;
  history: Workout[];
  kinds: Record<WorkoutKind, string>;
}

// ---------------------------------------------------------------- connections

export type ConnectionService = 'smart' | 'whoop' | 'wyze';

/** A live link bringing one person's own records in from a health system or Whoop. */
export interface Connection {
  id: string;
  person_id: string;
  service: ConnectionService;
  name: string;
  /** records: a health system's, which come when they come. device: readings expected every day. */
  kind: 'records' | 'device';
  /** A device's newest reading. */
  last_reading_at: string | null;
  /** A device that checks fine but has had nothing new for days. */
  quiet: boolean;
  address: string;
  /** The FHIR address, for signing in again. */
  base_url: string | null;
  /** on: checks on the schedule; sign_in_again: the access ran out; held: the name there doesn't fit the person. */
  status: 'on' | 'sign_in_again' | 'held';
  /** How it is doing, for people. stale: still connected, but nothing has come in lately. */
  state: 'connected' | 'stale' | 'disconnected' | 'held';
  summary: string | null;
  error: string | null;
  printed_name: string | null;
  last_ok_at: string | null;
  last_tried_at: string | null;
  next_at: string | null;
  checking: boolean;
  /** Records from it waiting for someone to say whose they are. */
  waiting: number;
  /** Records it fetched that couldn't be read, which can be tried again from Records. */
  unread: number;
  connected_at: string | null;
  /** Kinds of record the hospital didn't give this sign-in: the household's registration doesn't have them yet. */
  lacks: { type: string; what: string }[];
  /** Signed in to before TabberHealth asked for procedures, notes, referrals and medicines: sign in again for them. */
  older: boolean;
  /** Whoop: what its last check couldn't read, because the sign-in is from before TabberHealth asked for it. */
  whoop_lacks: ('workout' | 'body')[];
  /** The last sign-in that finished. */
  signed_in_at: string | null;
  /** How long the person allowed at the hospital's page (it doesn't tell the app); null: not said. */
  access_lasts: AccessLasts | null;
  /** The day that access ends; null with "forever". */
  access_until: string | null;
  /** Working, and its access ends within a month. */
  ending: boolean;
}

export type AccessLasts = 'forever' | '1y' | '6m' | '3m' | '1m' | '1w' | '1d' | 'date';

/** What a hospital sent that has no page of its own here. */
export interface FromHospitals {
  referrals: { ref: string; what: string; on: string | null; did: string[]; ordered: string[]; org: string | null; to: string | null; from: string | null }[];
  /** Medicines on a hospital's list, waiting for someone to say whether the person takes them. */
  medicines: {
    ref: string;
    name: string;
    dose: string | null;
    instructions: string | null;
    prescriber: string | null;
    started_on: string | null;
    reason: string | null;
    from: string | null;
    /** Already in Medicines by that name. */
    have: boolean;
  }[];
  /** Appointments a hospital has booked, from today on, not yet in Visits. */
  appointments: {
    ref: string;
    what: string;
    at: string;
    doctor: string | null;
    place: string | null;
    reason: string | null;
    instructions: string | null;
    from: string | null;
  }[];
  /** Insurance a hospital has on file, waiting to be added as a card. */
  insurance: {
    ref: string;
    insurer: string;
    plan: string | null;
    member_id: string | null;
    group_number: string | null;
    relation: string | null;
    starts: string | null;
    ends: string | null;
    from: string | null;
    /** Already a card, by insurer and member ID. */
    have: boolean;
  }[];
}

export interface Connections {
  available: boolean;
  why: string | null;
  every_hours: 6 | 12 | 24;
  /** When Whoop and Wyze are checked: "HH:MM" on the server's clock. */
  device_times: string[];
  endpoint_list: string;
  services: { key: ConnectionService; name: string; about: string; on: boolean; why: string | null }[];
  people: { id: string; name: string; can_edit: boolean; connections: Connection[] }[];
}

export interface Hospital {
  name: string;
  address: string;
  host: string;
  /** Whether this server may reach it. */
  allowed: boolean;
  /** Whether a secret for this hospital alone is saved. */
  has_secret: boolean;
}

export interface ConnectionSettings {
  available: boolean;
  why: string | null;
  every_hours: 6 | 12 | 24;
  /** When Whoop and Wyze are checked: "HH:MM" on the server's clock. */
  device_times: string[];
  hosts: string[];
  redirect_uri: string | null;
  /** Hospitals with a secret of their own. The secret itself never comes back. */
  hospital_secrets: { address: string; name: string }[];
  /** Kinds of record some hospital connection here wasn't given: add them to the registration at fhir.epic.com. */
  smart_lacks: { type: string; what: string }[];
  /** Hospital connections from before TabberHealth asked for those kinds. */
  smart_older: number;
  smart: { on: boolean; wider: boolean; client_id: string; has_secret: boolean };
  whoop: { on: boolean; wider: boolean; client_id: string; has_secret: boolean };
  wyze: { on: boolean; wider: boolean; client_id: string; has_secret: boolean };
}

// ---------------------------------------------------------------- summary

interface SummaryVisit {
  id: string;
  at: string;
  provider: string;
  specialty: string | null;
}

/** Where a person's health stands, gathered from the record's own pages. */
export interface Summary {
  today: string;
  glance: {
    last_test: string | null;
    last_visit: SummaryVisit | null;
    next_visit: SummaryVisit | null;
    current_medicines: number;
    to_look_at: number;
    primary_care: { name: string; practice: string | null; phone: string | null } | null;
    insurance: { id: string; title: string; insurer: string | null; coverage: string | null; member_id: string | null }[];
  };
  attention: {
    results: { analyte: string; name: string; value: number | null; unit: string | null; status: Flag; on: string; band: { low: number | null; high: number | null } }[];
    worded: { name: string; value: number | null; value_text: string | null; unit: string | null; status: Flag; on: string | null }[];
    overdue: { id: string; text: string; due_on: string }[];
    reports_to_check: number;
  };
  discuss: { questions: Question[]; suggested: { why: string; question: string }[]; next_visit: SummaryVisit | null };
  ongoing: { conditions: ProfileItem[]; medicines: Medication[]; allergies: ProfileItem[] };
  better: {
    moving: { analyte: string; name: string; unit: string | null; value: number; on: string; previous: number; previous_on: string; back_in_range: boolean }[];
    in_range: string[];
  };
  latest: {
    changed: { on: string | null; items: { analyte: string; name: string; sentence: string }[] };
    reports: { id: string; name: string; on: string | null; kind: string; status: string }[];
    feeling: { checkins: number; feeling?: number; trend?: 'better' | 'worse' | 'steady'; symptoms?: { name: string; days: number }[] };
  };
}

/** One thing a quick entry was read as, for someone to tick. Nothing is saved until they do. */
export type QuickItem =
  | { id: string; kind: 'reading'; metric: string; value: number; value2: number | null; unit: string; context: Record<string, unknown> | null; at: string }
  | { id: string; kind: 'note'; text: string; severity: number | null; at: string }
  | { id: string; kind: 'dose'; medication_id: string; name: string; slot: string; day: string; at: string };

export interface QuickRead {
  /** ai: the household's AI read it; rules: readings in the usual shapes were picked out without one. */
  source: 'ai' | 'rules';
  note: string | null;
  items: QuickItem[];
}

/** Lab reports by email, for a household admin. The client secret and the mailbox's access never come back. */
export interface MailSettings {
  why: string | null;
  on: boolean;
  client_id: string;
  has_secret: boolean;
  address: string;
  person_id: string | null;
  senders: string[];
  linked: boolean;
  mailbox: string | null;
  hosts: string[];
  redirect_uri: string | null;
  checking: boolean;
  last_ok_at: string | null;
  last_tried_at: string | null;
  next_at: string | null;
  summary: string | null;
  error: string | null;
  people: { id: string; name: string }[];
}

export interface CorrelateOption {
  key: string;
  name: string;
  unit: string | null;
  kind: 'lab' | 'vital';
  count: number;
}

export type CorrelatePattern = 'few' | 'flat' | 'none' | 'up' | 'up_strong' | 'down' | 'down_strong';

/** Two readings against each other. Each pair is a day, or a lab test and the nearest reading near_days either side. */
export interface Correlation {
  x: { key: string; name: string; unit: string | null };
  y: { key: string; name: string; unit: string | null };
  pairs: { date: string; other_date: string; x: number; y: number }[];
  n: number;
  /** Spearman's rank correlation, only with enough pairs. */
  rho: number | null;
  near_days: number;
  pattern: CorrelatePattern;
  words: string;
  caution: string;
}
