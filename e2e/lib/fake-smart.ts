// A health system's SMART on FHIR server, made up, for the connections journey: its own sign-in page, its own
// certificate, one made-up patient. TabberHealth in its container reaches it through host.docker.internal; the browser
// signs in at localhost. Nothing here is a real hospital.
import { createHash, randomBytes } from 'node:crypto';
import { execFile as execFileCb } from 'node:child_process';
import { chmodSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { createServer, type Server } from 'node:https';
import type { IncomingMessage, ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { promisify } from 'node:util';

const execFile = promisify(execFileCb);

// Made with the image's own Python, so the run needs nothing more on this computer.
const MAKE_CERT = `
import datetime as d, ipaddress
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
k = ec.generate_private_key(ec.SECP256R1()); n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Made-up Health System")])
t = d.datetime.now(d.UTC)
c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(x509.random_serial_number())
     .not_valid_before(t - d.timedelta(days=1)).not_valid_after(t + d.timedelta(days=2))
     .add_extension(x509.SubjectAlternativeName([x509.DNSName("host.docker.internal"), x509.DNSName("localhost"),
                                                 x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
     .add_extension(x509.BasicConstraints(ca=True, path_length=None), True).sign(k, hashes.SHA256()))
print(c.public_bytes(serialization.Encoding.PEM).decode() + "\\n=====\\n" + k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())
`;

/** A certificate for host.docker.internal and localhost, in a folder the container can mount, for one run. */
export async function testCertificate(image: string, label: string): Promise<{ cert: string; key: string; dir: string }> {
  const { stdout } = await execFile('docker', ['run', '--rm', '--entrypoint', 'python', image, '-c', MAKE_CERT]);
  const [cert, key] = stdout.split('\n=====\n'); // made for this run, and gone with it
  const dir = mkdtempSync(join(process.env.E2E_TMP ?? tmpdir(), `th-e2e-${label}-`));
  chmodSync(dir, 0o755); // the container's own user reads it
  writeFileSync(join(dir, 'ca.pem'), cert, { mode: 0o644 });
  return { cert, key, dir };
}

type Resource = Record<string, unknown> & { resourceType: string; id: string };

export const lab = (id: string, loinc: string, name: string, value: number, unit: string, on: string): Resource => ({
  resourceType: 'Observation',
  id,
  status: 'final',
  category: [{ coding: [{ code: 'laboratory' }] }],
  code: { coding: [{ system: 'http://loinc.org', code: loinc, display: name }], text: name },
  effectiveDateTime: on,
  valueQuantity: { value, unit },
});

const SURGICAL = { coding: [{ system: 'http://snomed.info/sct', code: '387713003', display: 'Surgical procedure' }] };

/** Made-up procedures, a visit note (as HTML in a Binary), a referral and medicines, as Epic sends them. */
export function moreRecords(): { records: Record<string, Resource[]>; binaries: Record<string, { data: string; type: string }>; byId: Record<string, Resource> } {
  return {
    records: {
      'Procedure?387713003': [
        {
          resourceType: 'Procedure',
          id: 'pr-1',
          status: 'completed',
          category: SURGICAL,
          code: { text: 'Appendectomy' },
          performedDateTime: '2015-06-02',
          performer: [{ actor: { reference: 'Practitioner/s-1', display: 'Dr Made-up Surgeon' } }],
          location: { display: 'Made-up Surgery Center' },
        },
      ],
      'DocumentReference?clinical-note': [
        {
          resourceType: 'DocumentReference',
          id: 'dn-1',
          status: 'current',
          docStatus: 'final',
          type: { text: 'Progress note' },
          category: [{ coding: [{ code: 'clinical-note' }] }],
          date: '2026-04-04T11:00:00Z',
          author: [{ display: 'Dr Visit' }],
          custodian: { display: 'Made-up Clinic' },
          content: [{ attachment: { contentType: 'text/html', url: 'Binary/note-1' } }],
          context: { encounter: [{ reference: 'Encounter/e-1' }] },
        },
      ],
      ServiceRequest: [
        {
          resourceType: 'ServiceRequest',
          id: 'rf-1',
          status: 'active',
          intent: 'order',
          category: [{ coding: [{ system: 'http://snomed.info/sct', code: '3457005', display: 'Patient referral' }] }],
          code: { text: 'Referral to cardiology' },
          authoredOn: '2026-05-02',
          requester: { display: 'Dr Made-up Primary' },
          performer: [{ reference: 'Practitioner/c-1', display: 'Dr Made-up Cardiologist' }],
        },
      ],
      MedicationRequest: [
        {
          resourceType: 'MedicationRequest',
          id: 'mr-1',
          status: 'active',
          intent: 'order',
          medicationCodeableConcept: { text: 'Atorvastatin 20 mg tablet' },
          authoredOn: '2024-03-20',
          requester: { display: 'Dr Made-up Primary' },
          dosageInstruction: [{ text: 'Take 1 tablet at bedtime', doseAndRate: [{ doseQuantity: { value: 20, unit: 'mg' } }] }],
        },
        {
          resourceType: 'MedicationRequest',
          id: 'mr-3',
          status: 'active',
          intent: 'order',
          medicationCodeableConcept: { text: 'Made-up vitamin' },
          authoredOn: '2025-01-15',
        },
      ],
      // Booked ten days from now, wherever the test runs.
      Appointment: [
        {
          resourceType: 'Appointment',
          id: 'ap-1',
          status: 'booked',
          start: new Date(Date.now() + 10 * 86_400_000).toISOString().slice(0, 10) + 'T16:30:00Z',
          serviceType: [{ text: 'Follow-up visit' }],
          reasonCode: [{ text: 'Cholesterol check' }],
          participant: [{ actor: { reference: 'Practitioner/p-9', display: 'Dr Made-up Primary' } }, { actor: { reference: 'Location/l-1', display: 'Made-up Clinic' } }],
        },
      ],
      Coverage: [
        {
          resourceType: 'Coverage',
          id: 'cov-1',
          status: 'active',
          subscriberId: 'MADEUP123456',
          payor: [{ display: 'Made-up Health Plan' }],
          period: { start: '2026-01-01' },
          class: [{ type: { coding: [{ code: 'plan' }] }, value: 'PPO-1', name: 'Made-up PPO' }],
        },
      ],
      FamilyMemberHistory: [
        { resourceType: 'FamilyMemberHistory', id: 'fh-1', status: 'completed', relationship: { text: 'Father' }, condition: [{ code: { text: 'Heart attack' }, onsetAge: { value: 58 } }] },
      ],
      Device: [{ resourceType: 'Device', id: 'd-1', status: 'active', type: { text: 'Coronary stent' }, manufacturer: 'Made-up Devices' }],
    },
    binaries: {
      'note-1': {
        type: 'text/html',
        data: '<html><body><h1>Progress note</h1><p>Seen for a made-up cough.</p><p>Plan: rest &amp; fluids.</p></body></html>',
      },
    },
    byId: { 'Encounter/e-1': { resourceType: 'Encounter', id: 'e-1', status: 'finished', period: { start: '2026-04-04T10:00:00Z' } } },
  };
}

const s256 = (v: string) => createHash('sha256').update(v).digest('base64url');

export class FakeSmart {
  private server!: Server;
  port = 0;
  /** The certificate to trust, for the container. */
  certDir = '';
  patient = { resourceType: 'Patient', id: 'made-up-1', name: [{ given: ['Sam'], family: 'Placeholder' }], birthDate: '1979-05-23' };
  records: Record<string, Resource[]> = {
    'Observation?laboratory': [
      lab('ldl-1', '13457-7', 'LDL Cholesterol', 142, 'mg/dL', '2024-03-12'),
      lab('hdl-1', '2085-9', 'HDL Cholesterol', 51, 'mg/dL', '2024-03-12'),
    ],
    AllergyIntolerance: [{ resourceType: 'AllergyIntolerance', id: 'al-1', code: { text: 'Penicillin' }, clinicalStatus: { coding: [{ code: 'active' }] } }],
  };
  /** A note's file, by its Binary id. */
  binaries: Record<string, { data: string; type: string }> = {};
  /** Read one at a time, as "Encounter/e-1". */
  byId: Record<string, Resource> = {};
  /** What a sign-in says it was given. Unset, it says nothing, as some servers do. */
  scope: string | undefined;
  private codes = new Map<string, { challenge: string; redirect: string }>();
  private tokens = new Set<string>();
  private pending = new Map<string, URLSearchParams>();
  /** What the app asked for, to check what was and wasn't sent. */
  requests: { method: string; url: string; body: string }[] = [];
  revoked = 0;
  failing = false; // down for now: asks for records get a 500
  expiresIn = 3600; // under two minutes, TabberHealth has to renew at its next check, and no renewal is ever given here

  async start(image: string): Promise<this> {
    const { cert, key, dir } = await testCertificate(image, 'smart');
    this.certDir = dir;
    this.server = createServer({ cert, key }, (req, res) => void this.handle(req, res));
    const host = process.platform === 'linux' ? '0.0.0.0' : '127.0.0.1';
    await new Promise<void>((ok) => this.server.listen(0, host, ok));
    this.port = (this.server.address() as AddressInfo).port;
    return this;
  }

  async stop(): Promise<void> {
    this.server?.closeAllConnections();
    await new Promise((ok) => this.server?.close(ok));
    if (this.certDir) rmSync(this.certDir, { recursive: true, force: true });
  }

  /** What a person pastes: the FHIR address, as the container reaches it. */
  get base(): string {
    return `https://host.docker.internal:${this.port}/fhir/r4`;
  }

  /** What the server's operator allows. */
  get hosts(): string {
    return `host.docker.internal:${this.port},localhost:${this.port}`;
  }

  private async handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
    const url = new URL(req.url ?? '/', `https://localhost:${this.port}`);
    let body = '';
    for await (const chunk of req) body += chunk;
    this.requests.push({ method: req.method ?? '', url: url.toString(), body });
    const json = (status: number, obj: unknown) => {
      res.writeHead(status, { 'content-type': 'application/json' });
      res.end(JSON.stringify(obj));
    };
    const path = url.pathname;
    if (path === '/fhir/r4/.well-known/smart-configuration') {
      return json(200, {
        authorization_endpoint: `https://localhost:${this.port}/authorize`, // the browser's way in
        token_endpoint: `https://host.docker.internal:${this.port}/token`, // the server's
        revocation_endpoint: `https://host.docker.internal:${this.port}/revoke`,
        code_challenge_methods_supported: ['S256'],
        capabilities: ['launch-standalone', 'client-public', 'context-standalone-patient', 'permission-patient', 'permission-v1', 'permission-offline'],
      });
    }
    if (path === '/fhir/r4/metadata') return json(200, { resourceType: 'CapabilityStatement', rest: [] });
    if (path === '/authorize') {
      const id = randomBytes(8).toString('hex');
      this.pending.set(id, url.searchParams);
      res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
      res.end(`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Made-up Health System</title>
<link rel="icon" href="data:,"></head><body style="font-family:sans-serif;padding:16px"><h1>Made-up Health System</h1>
<p>Sign in to share your records with an app. This is a stand-in for testing.</p>
<p>The app asks to read: ${url.searchParams.get('scope') ?? ''}</p>
<a href="/authorize/allow?id=${id}" style="display:inline-block;padding:12px 16px;border:1px solid">Allow access</a>
<a href="/authorize/deny?id=${id}" style="display:inline-block;padding:12px 16px;border:1px solid">Don’t allow</a></body></html>`);
      return;
    }
    if (path === '/authorize/allow' || path === '/authorize/deny') {
      const q = this.pending.get(url.searchParams.get('id') ?? '');
      if (!q) return json(400, { error: 'unknown' });
      const back = new URL(q.get('redirect_uri') ?? '');
      back.searchParams.set('state', q.get('state') ?? '');
      if (path.endsWith('allow')) {
        const code = randomBytes(12).toString('hex');
        this.codes.set(code, { challenge: q.get('code_challenge') ?? '', redirect: q.get('redirect_uri') ?? '' });
        back.searchParams.set('code', code);
      } else back.searchParams.set('error', 'access_denied');
      res.writeHead(302, { location: back.toString() });
      res.end();
      return;
    }
    if (path === '/token') {
      const f = new URLSearchParams(body);
      const asked = this.codes.get(f.get('code') ?? '');
      if (f.get('grant_type') !== 'authorization_code' || !asked || s256(f.get('code_verifier') ?? '') !== asked.challenge || f.get('redirect_uri') !== asked.redirect)
        return json(400, { error: 'invalid_grant' });
      this.codes.delete(f.get('code') ?? '');
      const access = randomBytes(16).toString('hex');
      this.tokens.add(access);
      return json(200, {
        access_token: access,
        token_type: 'Bearer',
        expires_in: this.expiresIn,
        patient: this.patient.id,
        refresh_token: randomBytes(16).toString('hex'),
        ...(this.scope ? { scope: this.scope } : {}),
      });
    }
    if (path === '/revoke') {
      this.revoked += 1;
      this.tokens.delete(new URLSearchParams(body).get('token') ?? '');
      return json(200, {});
    }
    if (!this.tokens.has((req.headers.authorization ?? '').replace(/^Bearer /, ''))) return json(401, { error: 'unauthorized' });
    if (this.failing) return json(500, {});
    if (path === `/fhir/r4/Patient/${this.patient.id}`) return json(200, this.patient);
    const type = path.replace('/fhir/r4/', '');
    if (type.startsWith('Binary/')) {
      const b = this.binaries[type.slice(7)];
      if (!b) return json(404, {});
      res.writeHead(200, { 'content-type': b.type });
      res.end(b.data);
      return;
    }
    if (this.byId[type]) return json(200, this.byId[type]);
    if (url.searchParams.get('patient') !== this.patient.id) return json(403, {});
    const cat = url.searchParams.get('category');
    const rows = this.records[cat ? `${type}?${cat}` : type] ?? [];
    return json(200, { resourceType: 'Bundle', type: 'searchset', entry: rows.map((resource) => ({ resource })) });
  }
}
