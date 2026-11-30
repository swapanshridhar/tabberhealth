// Made-up exports from Health Connect, Whoop and ABHA, made when the test runs: nothing is committed but this code.
// Shapes as in backend/tests/importfiles.py, which says where they come from.
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { crc32 } from 'node:zlib';

const DAY = 86_400_000;
const IST = 330 * 60; // seconds east of UTC

/** Midnight in India, `daysAgo` days before today there. */
function istDay(daysAgo: number): number {
  const now = Date.now() + IST * 1000;
  return Math.floor(now / DAY) * DAY - daysAgo * DAY - IST * 1000;
}
const ymd = (t: number) => new Date(t + IST * 1000).toISOString().slice(0, 10);
const wall = (t: number) => new Date(t + IST * 1000).toISOString().slice(0, 19).replace('T', ' ');

/** A ZIP, stored rather than compressed, which is all a test needs. */
export function zip(files: Record<string, Buffer>): Buffer {
  const parts: Buffer[] = [];
  const dir: Buffer[] = [];
  let at = 0;
  for (const [name, data] of Object.entries(files)) {
    const n = Buffer.from(name);
    const crc = crc32(data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(data.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(n.length, 26);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt32LE(crc, 16);
    central.writeUInt32LE(data.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(n.length, 28);
    central.writeUInt32LE(at, 42);
    parts.push(local, n, data);
    dir.push(central, n);
    at += 30 + n.length + data.length;
  }
  const size = dir.reduce((s, b) => s + b.length, 0);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(dir.length / 2, 8);
  end.writeUInt16LE(dir.length / 2, 10);
  end.writeUInt32LE(size, 12);
  end.writeUInt32LE(at, 16);
  return Buffer.concat([...parts, ...dir, end]);
}

/** A Health Connect export for the last few days: weights, a blood pressure, steps from a phone and a watch, a night's sleep. */
export function healthConnectZip(): Buffer {
  const dir = mkdtempSync(join(tmpdir(), 'th-e2e-hc-'));
  try {
    const path = join(dir, 'health_connect_export.db');
    const db = new DatabaseSync(path);
    const base = 'row_id INTEGER PRIMARY KEY AUTOINCREMENT, uuid BLOB, app_info_id INTEGER, last_modified_time INTEGER';
    db.exec(`CREATE TABLE weight_record_table (${base}, time INTEGER, zone_offset INTEGER, local_date INTEGER, weight REAL)`);
    db.exec(`CREATE TABLE blood_pressure_record_table (${base}, time INTEGER, zone_offset INTEGER, local_date INTEGER, systolic REAL, diastolic REAL, body_position INTEGER, measurement_location INTEGER)`);
    db.exec(`CREATE TABLE steps_record_table (${base}, start_time INTEGER, start_zone_offset INTEGER, end_time INTEGER, end_zone_offset INTEGER, local_date INTEGER, count INTEGER)`);
    db.exec(`CREATE TABLE sleep_session_record_table (${base}, start_time INTEGER, start_zone_offset INTEGER, end_time INTEGER, end_zone_offset INTEGER, local_date INTEGER, notes TEXT, title TEXT)`);
    db.exec('CREATE TABLE sleep_stages_table (row_id INTEGER PRIMARY KEY AUTOINCREMENT, parent_key INTEGER, stage_start_time INTEGER, stage_end_time INTEGER, stage_type INTEGER)');
    db.exec('CREATE TABLE heart_rate_record_series_table (row_id INTEGER PRIMARY KEY AUTOINCREMENT, parent_key INTEGER, beats_per_minute INTEGER, epoch_millis INTEGER)');
    const w = db.prepare('INSERT INTO weight_record_table (app_info_id, time, zone_offset, weight) VALUES (1, ?, ?, ?)');
    w.run(istDay(3) + 7 * 3_600_000, IST, 78_400);
    w.run(istDay(1) + 7 * 3_600_000, IST, 78_100);
    w.run(istDay(2) + 7 * 3_600_000, IST, 0); // can't be right
    db.prepare('INSERT INTO blood_pressure_record_table (app_info_id, time, zone_offset, systolic, diastolic) VALUES (1, ?, ?, 128, 82)').run(istDay(1) + 8 * 3_600_000, IST);
    const s = db.prepare('INSERT INTO steps_record_table (app_info_id, start_time, start_zone_offset, end_time, end_zone_offset, count) VALUES (?, ?, ?, ?, ?, ?)');
    for (const app of [1, 2]) s.run(app, istDay(1) + 9 * 3_600_000, IST, istDay(1) + 10 * 3_600_000, IST, 7500); // the same walk, counted twice
    const night = istDay(2) + 23 * 3_600_000;
    db.prepare('INSERT INTO sleep_session_record_table (app_info_id, start_time, start_zone_offset, end_time, end_zone_offset) VALUES (1, ?, ?, ?, ?)').run(night, IST, night + 7 * 3_600_000, IST);
    db.prepare('INSERT INTO heart_rate_record_series_table (parent_key, beats_per_minute, epoch_millis) VALUES (1, 72, ?)').run(night);
    db.close();
    return zip({ 'health_connect_export.db': readFileSync(path) });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

/** Whoop's ZIP: two days of cycles, a workout and a journal answer. */
export function whoopZip(): Buffer {
  const header = 'Cycle start time,Cycle end time,Cycle timezone,Recovery score %,Resting heart rate (bpm),Heart rate variability (ms),Skin temp (celsius),Blood oxygen %,Day Strain,Sleep onset,Wake onset,Sleep performance %,Respiratory rate (rpm),Asleep duration (min),Sleep efficiency %';
  const row = (daysAgo: number, recovery: number) => {
    const start = istDay(daysAgo + 1) + 23 * 3_600_000;
    return [wall(start), '', 'UTC+05:30', recovery, 58, 71.5, 33.4, 95.8, 11.2, wall(start), wall(start + 7.5 * 3_600_000), 88, 15.2, 420, 91].join(',');
  };
  return zip({
    'my_whoop_data/physiological_cycles.csv': Buffer.from(`${header}\n${row(2, 58)}\n${row(1, 64)}\n`),
    'my_whoop_data/workouts.csv': Buffer.from(`Cycle start time,Cycle end time,Cycle timezone,Workout start time,Workout end time,Activity name,Activity Strain\n${wall(istDay(1))},,UTC+05:30,${wall(istDay(1) + 3_600_000)},${wall(istDay(1) + 7_200_000)},Running,9.1\n`),
    'my_whoop_data/journal_entries.csv': Buffer.from('Cycle start time,Cycle end time,Cycle timezone,Question text,Answered yes,Notes\n2026-01-01 22:00:00,,UTC+05:30,Made-up question,true,made-up note\n'),
  });
}

/** An ABHA lab report bundle in NRCES's shape, for Sam, dated a week ago. */
export function abhaBundle(name: string, birth: string): Buffer {
  const on = ymd(istDay(7));
  const loinc = 'http://loinc.org';
  const obs = (id: string, code: string, display: string, value: number, unit: string, more = {}) => ({
    fullUrl: `urn:uuid:${id}`,
    resource: { resourceType: 'Observation', id, status: 'final', code: { coding: [{ system: loinc, code, display }] }, subject: { reference: 'urn:uuid:p1' }, effectiveDateTime: on,
      valueQuantity: { value, unit, system: 'http://snomed.info/sct', code: '258797006' }, performer: [{ reference: 'urn:uuid:org1', display: 'Organization' }], ...more },
  });
  const bundle = {
    resourceType: 'Bundle', type: 'document', meta: { profile: ['https://nrces.in/ndhm/fhir/r4/StructureDefinition/DocumentBundle'] },
    entry: [
      { fullUrl: 'urn:uuid:c1', resource: { resourceType: 'Composition', id: 'c1', status: 'final', title: 'Diagnostic Report- Lab', date: `${on}T10:00:00+05:30`,
        type: { coding: [{ system: 'http://snomed.info/sct', code: '721981007', display: 'Diagnostic studies report' }] }, subject: { reference: 'urn:uuid:p1' } } },
      { fullUrl: 'urn:uuid:p1', resource: { resourceType: 'Patient', id: 'p1', name: [{ text: name }], birthDate: birth } },
      { fullUrl: 'urn:uuid:org1', resource: { resourceType: 'Organization', id: 'org1', name: 'Made-up Diagnostics' } },
      { fullUrl: 'urn:uuid:dr1', resource: { resourceType: 'DiagnosticReport', id: 'dr1', status: 'final', code: { coding: [{ system: loinc, code: '24331-1' }] }, result: [{ reference: 'urn:uuid:o1' }] } },
      obs('o1', '13457-7', 'Cholesterol in LDL [Mass/volume] in Serum or Plasma by calculation', 101, 'mg/dL', { referenceRange: [{ high: { value: 99, unit: 'mg/dL' } }] }),
      { fullUrl: 'urn:uuid:o2', resource: { resourceType: 'Observation', id: 'o2', status: 'final', code: { coding: [{ system: loinc, code: '85354-9' }] }, effectiveDateTime: on,
        component: [{ code: { coding: [{ system: loinc, code: '8480-6' }] }, valueQuantity: { value: 124, unit: 'mmHg' } }, { code: { coding: [{ system: loinc, code: '8462-4' }] }, valueQuantity: { value: 79, unit: 'mmHg' } }] } },
      { fullUrl: 'urn:uuid:m1', resource: { resourceType: 'MedicationRequest', id: 'm1', status: 'active', intent: 'order', medicationCodeableConcept: { coding: [{ display: 'Azithromycin 250 mg oral tablet' }] } } },
    ],
  };
  return Buffer.from(JSON.stringify(bundle));
}

/** An Apple Health export (Health app → Export All Health Data) from the last few days: two weights, one in pounds; a
 *  blood pressure; steps from the phone and the watch for the same walk; a resting heart rate; and sleep, which isn't kept.
 *  `more` adds records as "BodyMass|kg|0|79.1": type, unit, days ago, value. */
export function appleHealthZip(more: string[] = []): Buffer {
  const at = (daysAgo: number, hhmm: string) => `${ymd(istDay(daysAgo))} ${hhmm}:00 +0530`;
  const rec = (type: string, source: string, unit: string, when: string, value: string | number, end = when) =>
    ` <Record type="HKQuantityTypeIdentifier${type}" sourceName="${source}" unit="${unit}" creationDate="${when}" startDate="${when}" endDate="${end}" value="${value}"/>`;
  const xml = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<!DOCTYPE HealthData [',
    '<!ELEMENT HealthData (ExportDate,Me,(Record|Workout)*)>',
    ']>',
    '<HealthData locale="en_IN">',
    ` <ExportDate value="${at(0, '07:00')}"/>`,
    ' <Me HKCharacteristicTypeIdentifierDateOfBirth="1979-05-23" HKCharacteristicTypeIdentifierBiologicalSex="HKBiologicalSexMale"/>',
    rec('BodyMass', 'Scale', 'lb', at(4, '07:30'), 176.4), // 80.01 kg
    rec('BodyMass', 'Scale', 'kg', at(2, '07:30'), 79.6),
    rec('BloodPressureSystolic', 'Cuff', 'mmHg', at(2, '07:45'), 131),
    rec('BloodPressureDiastolic', 'Cuff', 'mmHg', at(2, '07:45'), 84),
    rec('StepCount', 'Phone', 'count', at(1, '08:00'), 3000, at(1, '08:30')),
    rec('StepCount', 'Phone', 'count', at(1, '18:00'), 4500, at(1, '18:40')),
    rec('StepCount', 'Watch', 'count', at(1, '08:00'), 6900, at(1, '18:40')), // the same walks, counted again
    rec('RestingHeartRate', 'Watch', 'count/min', at(1, '06:00'), 61),
    ` <Record type="HKCategoryTypeIdentifierSleepAnalysis" sourceName="Watch" startDate="${at(2, '23:00')}" endDate="${at(1, '06:00')}" value="HKCategoryValueSleepAnalysisAsleepCore"/>`,
    ...more.map((m) => {
      const [type, unit, daysAgo, value] = m.split('|');
      return rec(type, 'Scale', unit, at(Number(daysAgo), '06:30'), value);
    }),
    '</HealthData>',
    '',
  ].join('\n');
  return zip({
    'apple_health_export/export.xml': Buffer.from(xml),
    'apple_health_export/export_cda.xml': Buffer.from('<ClinicalDocument/>'),
  });
}

/** What a patient portal's "Download summary" gives: the C-CDA inside an IHE XDM folder, with the files it travels with. */
export function xdmZip(ccda: Buffer, readme = 'Made-up health summary for a browser test.'): Buffer {
  return zip({
    'INDEX.HTM': Buffer.from('<html><body><a href="IHE_XDM/SUBSET01/DOC0001.XML">Health summary</a></body></html>'),
    'README.TXT': Buffer.from(`${readme}\r\n`),
    'IHE_XDM/SUBSET01/METADATA.XML': Buffer.from('<?xml version="1.0"?><SubmitObjectsRequest xmlns="urn:oasis:names:tc:ebxml-regrep:xsd:lcm:3.0"/>'),
    'IHE_XDM/SUBSET01/STYLE.XSL': Buffer.from('<?xml version="1.0"?><xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform"/>'),
    'IHE_XDM/SUBSET01/DOC0001.XML': ccda,
  });
}
