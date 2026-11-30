// The README's demo command runs as root, through docker exec, and the app runs as its own user. On a Docker volume,
// as on any Linux server, who owns a file is real: this failed on Linux while passing on a Mac's shared folders.
import { readFileSync } from 'node:fs';
import { expect, test } from '../lib/test.js';
import { App, must } from '../lib/app.js';
import { fixture } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });
test.setTimeout(240_000);

let app: App;

test.beforeAll(async () => {
  app = await new App('owner', undefined, { volumes: true }).start();
});
test.afterAll(async () => {
  await app?.stop();
});

const notTheApps = async () => (await app.exec('find', '/data', '/backups', '!', '-user', 'tabberhealth')).trim();

test('uploads still work after the demo command', async () => {
  const { personId } = await app.setUp();
  await app.addDemoFamily();
  expect(await notTheApps()).toBe('');

  const api = await app.as();
  const r = await must(api.post(`/api/people/${personId}/documents`, {
    multipart: { files: { name: 'sam-lab-report.pdf', mimeType: 'application/pdf', buffer: readFileSync(fixture('sam-lab-report.pdf')) } },
  }));
  expect((await r.json()).added).toHaveLength(1);
  await api.dispose();
});

test('a server already caught by it is put right at its next start', async () => {
  await app.exec('sh', '-c', 'mkdir -p /data/files/zz && touch /data/files/zz/left-by-root');
  expect(await notTheApps()).toContain('left-by-root');
  await app.restart();
  expect(await notTheApps()).toBe('');
});
