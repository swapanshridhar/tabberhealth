// A token for another AI client, made in Settings → AI and used from here against the app's MCP server the way such a
// client would: what it can read (one person's confirmed record), what it can't (anyone else's, values not yet checked,
// what isn't shared, any way to change things), and that it stops when removed or when access ends.
import { readFileSync } from 'node:fs';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must, readReport } from '../lib/app.js';
import { fixture, goSettings, press } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const CARER = { name: 'Casey', email: 'casey@example.com', password: 'made-up-carer-password' };

let sam = '';
let riley = '';
let carerId = '';
const app = useApp('mcp', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  // A confirmed report (LDL 158 on 9 March 2026), and a later one still waiting to be checked (LDL 131).
  const up = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: { name: 'sam-lab-report.pdf', mimeType: 'application/pdf', buffer: readFileSync(fixture('sam-lab-report.pdf')) } } }));
  const id = (await up.json()).added[0].id;
  await readReport(api, id);
  await must(api.post(`/api/documents/${id}/confirm`));
  const waiting = await must(api.post(`/api/people/${sam}/documents`, { multipart: { files: await a.labReport('2026-10-01', { ldl: 131 }) } }));
  await readReport(api, (await waiting.json()).added[0].id);
  await must(api.post(`/api/people/${sam}/profile`, { data: { kind: 'allergy', name: 'Penicillin', detail: 'Rash' } }));
  await must(api.post(`/api/people/${sam}/profile`, { data: { kind: 'condition', name: 'Anxiety', sensitive: true } }));
  await must(api.post(`/api/people/${sam}/medications`, { data: { name: 'Atorvastatin', kind: 'rx', dose: '10 mg', times: ['21:00'], schedule: null, food: null, reminders: false } }));
  riley = (await (await must(api.post('/api/people', { data: { name: 'Riley', full_name: 'Riley Placeholder', birth_date: '2012-02-03', sex: 'female', other_names: [], my_role: 'caregiver' } }))).json()).id;
  await must(api.post(`/api/people/${riley}/medications`, { data: { name: 'Montelukast', kind: 'rx', dose: '5 mg', times: ['20:00'], schedule: null, food: null, reminders: false } }));
  const acc = await must(api.post('/api/accounts', { data: { email: CARER.email, name: CARER.name, password: CARER.password, is_admin: false, simple_mode: false, person_id: null } }));
  carerId = (await acc.json()).id;
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: carerId, role: 'caregiver', share_sensitive: false } }));
  await api.dispose();
  const them = await a.as(CARER);
  await must(them.patch('/api/me', { data: { understood: true } }));
  await them.dispose();
});

test.beforeEach(async ({ page }) => {
  await app.signIn(page);
});

/** One JSON-RPC call to the MCP server, as an AI client makes it. */
async function mcp(token: string | null, method: string, params: object = {}) {
  const r = await fetch(`${app.url}/mcp/`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream', ...(token ? { authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }),
  });
  const text = await r.text();
  return { status: r.status, body: text ? JSON.parse(text) : null };
}

/** A tool's answer: what the client reads. */
async function call(token: string, tool: string, args: object = {}) {
  const r = await mcp(token, 'tools/call', { name: tool, arguments: args });
  expect(r.status).toBe(200);
  const result = r.body.result;
  const text = result?.content?.map((c: { text: string }) => c.text).join('') ?? JSON.stringify(r.body.error);
  return { isError: !!result?.isError || !!r.body.error, text };
}

const section = (page: Page) => page.locator('section').filter({ has: page.getByRole('heading', { name: 'Other AI clients' }) });

/** Made in Settings, and copied from the screen as a person would. */
async function makeToken(page: Page, who: string, name: string): Promise<string> {
  await page.goto(`${app.url}/p/${sam}/today`);
  await goSettings(page, 'AI');
  const s = section(page);
  await s.getByLabel('Whose record').selectOption({ label: who });
  await s.getByRole('textbox', { name: /^Name/ }).fill(name);
  await press(s.getByRole('button', { name: 'Create a token' }));
  const shown = s.getByRole('status');
  await expect(shown).toContainText('Copy it now: it isn’t shown again.');
  await expect(shown).toContainText(`Server address: ${app.url}/mcp/`);
  const header = await shown.getByText(/^Authorization: Bearer /).textContent();
  await expect(s.getByRole('listitem').filter({ hasText: name })).toBeVisible();
  return header!.replace('Authorization: Bearer ', '').trim();
}

let token = '';

test('a token made in Settings reads Sam\'s confirmed results, and nothing it shouldn\'t', async ({ page }) => {
  token = await makeToken(page, 'Sam', 'Open WebUI');
  expect(token).toMatch(/^kc_[\w-]{40,}$/);

  // What a client sees first: the server, and only tools that read.
  const init = await mcp(token, 'initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'a test client', version: '1' } });
  expect(init.status).toBe(200);
  expect(init.body.result.serverInfo.name).toBe('TabberHealth');
  const tools = (await mcp(token, 'tools/list')).body.result.tools.map((t: { name: string }) => t.name).sort();
  expect(tools).toEqual(['compare_periods', 'lab_series', 'labs_overview', 'medications', 'profile', 'visits', 'vitals_summary']);

  // The confirmed LDL, not the one still waiting to be checked.
  const labs = await call(token, 'labs_overview');
  expect(labs.text).toContain('"analyte": "ldl"');
  expect(labs.text).toMatch(/"latest": 158(\.0)?\b/);
  const ldl = await call(token, 'lab_series', { analyte: 'ldl' });
  expect(ldl.text).toContain('158');
  expect(ldl.text, 'a value not yet checked').not.toContain('131');

  // Sam's own token sees all of Sam's profile; and only Sam's medicines, never Riley's.
  const profile = await call(token, 'profile');
  expect(profile.text).toContain('Penicillin');
  expect(profile.text).toContain('Anxiety');
  const meds = await call(token, 'medications');
  expect(meds.text).toContain('Atorvastatin');
  expect(meds.text).not.toContain('Montelukast');

  // Nothing that changes anything exists to be called.
  const write = await call(token, 'add_medication', { name: 'Aspirin' });
  expect(write).toEqual({ isError: true, text: 'Unknown tool: add_medication' });
  await page.request.get(`${app.url}/api/people/${sam}/medications`).then(async (r) => expect(JSON.stringify(await r.json())).not.toContain('Aspirin'));

  // The read is in the record's Activity.
  await goSettings(page);
  await press(page.locator('section.person-card').filter({ has: page.getByRole('heading', { name: 'Sam', level: 3 }) }).getByRole('button', { name: 'Activity' }));
  await expect(page.getByRole('dialog', { name: /^Activity on Sam/ }).getByText('Read it through another AI tool (MCP)').first()).toBeVisible();
});

test('without a token, or with a wrong one, nothing is read', async () => {
  for (const t of [null, 'kc_made-up-wrong-token', `${token}x`]) {
    const r = await mcp(t, 'tools/call', { name: 'labs_overview', arguments: {} });
    expect(r.status).toBe(401);
    expect(r.body).toEqual({ error: 'A TabberHealth MCP token is required.' });
  }
});

test('a token for Riley reads Riley, not Sam', async ({ page }) => {
  const rileys = await makeToken(page, 'Riley', 'Agent for Riley');
  const meds = await call(rileys, 'medications');
  expect(meds.text).toContain('Montelukast');
  expect(meds.text).not.toContain('Atorvastatin');
  expect((await call(rileys, 'labs_overview')).text).not.toContain('158');
});

test('removed in Settings, it\'s refused straight away', async ({ page }) => {
  expect((await call(token, 'labs_overview')).text).toContain('158');
  await page.goto(`${app.url}/settings/ai`);
  const s = section(page);
  await s.getByLabel('Whose record').selectOption({ label: 'Sam' });
  const row = s.getByRole('listitem').filter({ hasText: 'Open WebUI' });
  page.once('dialog', (d) => {
    expect(d.message()).toBe('Remove “Open WebUI”? Anything using it stops working.');
    void d.accept();
  });
  await press(row.getByRole('button', { name: 'Remove' }));
  await expect(row).toHaveCount(0);
  const r = await mcp(token, 'tools/call', { name: 'labs_overview', arguments: {} });
  expect(r.status).toBe(401);
});

test('a caregiver\'s token reads only what\'s shared with them, and stops when their access ends', async ({ page, anotherSession }) => {
  const carer = await anotherSession();
  await app.signIn(carer, CARER);
  // Settings → AI is the admin's; the server's own endpoint is how a caregiver's client gets one.
  await carer.goto(`${app.url}/settings`);
  await expect(carer.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: 'AI' })).toHaveCount(0);
  const made = await must(carer.request.post(`${app.url}/api/people/${sam}/mcp-tokens?name=Casey's agent`));
  const theirs = (await made.json()).token as string;
  const profile = await call(theirs, 'profile');
  expect(profile.text).toContain('Penicillin');
  expect(profile.text, 'not shared with them').not.toContain('Anxiety');
  // They can't see or remove the admin's tokens, nor make one for a record that isn't theirs.
  const listed = await (await carer.request.get(`${app.url}/api/people/${sam}/mcp-tokens`)).json();
  expect(listed.tokens.map((t: { name: string }) => t.name)).toEqual(["Casey's agent"]);
  expect([403, 404]).toContain((await carer.request.post(`${app.url}/api/people/${riley}/mcp-tokens?name=x`)).status());

  // Sam takes their access away; the token reads nothing more.
  await page.goto(`${app.url}/settings`);
  page.once('dialog', (d) => void d.accept());
  await press(page.locator('section.person-card').filter({ has: page.getByRole('heading', { name: 'Sam', level: 3 }) }).getByRole('button', { name: `Remove ${CARER.name}'s access` }));
  await expect(page.getByText(`${CARER.name} no longer sees Sam's record`).first()).toBeVisible();
  const after = await call(theirs, 'labs_overview');
  expect(after).toEqual({ isError: true, text: 'Error executing tool labs_overview' });
});
