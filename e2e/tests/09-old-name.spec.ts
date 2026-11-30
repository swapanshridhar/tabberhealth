// An install made while the app was still called Kinchart: its embedded database has an account and a database of
// that name. The first start of a newer image renames both, before anything connects, and keeps everything in them.
// On a Docker volume, as on a server. Made up here with the image's own Postgres, the way the older image made it.
import { expect, test } from '../lib/test.js';
import { App, IMAGE, docker } from '../lib/app.js';

test.describe.configure({ mode: 'serial' });
test.setTimeout(240_000);

let app: App;

/** Run in the image, on the app's data volume, as the app's own user (Postgres won't run as root). */
const onVolume = (script: string, user = 'tabberhealth') =>
  docker('run', '--rm', '-u', user, '-v', `${app.data}:/data`, '--entrypoint', 'bash', IMAGE, '-c', `set -e; ${script}`);

/** A query on the running app's database, as the app's account. */
const sql = async (query: string) => (await app.exec('psql', '-h', '/data/run', '-U', 'tabberhealth', '-d', 'tabberhealth', '-tAc', query)).trim();

test.beforeAll(async () => {
  app = new App('oldname', undefined, { volumes: true });
  await onVolume('chown tabberhealth:tabberhealth /data', 'root');
  await onVolume(`
    export PGDATA=/data/db; mkdir -p /data/run
    initdb -U kinchart --auth=trust --encoding=UTF8 --locale=C.UTF-8 -D "$PGDATA" >/dev/null
    pg_ctl -D "$PGDATA" -l /data/postgres.log -w -o "-c listen_addresses='' -c unix_socket_directories='/data/run'" start >/dev/null
    createdb -h /data/run -U kinchart kinchart
    TABBERHEALTH_DATA_DIR=/data TABBERHEALTH_DATABASE_URL='postgresql+psycopg://kinchart@/kinchart?host=/data/run' tabberhealth migrate
    psql -h /data/run -U kinchart -d kinchart -qc "INSERT INTO setting (key, value) VALUES ('made-before', '\\"under the old name\\"')"
    pg_ctl -D "$PGDATA" -m fast stop >/dev/null`);
  await app.start();
});
test.afterAll(async () => {
  await app?.stop();
});

test('the old account and database are renamed at the first start, with what was in them', async () => {
  expect(await sql("SELECT value FROM setting WHERE key = 'made-before'")).toBe('"under the old name"');
  expect(await sql("SELECT string_agg(rolname, ',' ORDER BY rolname) FROM pg_roles WHERE rolname IN ('kinchart', 'tabberhealth', 'tabberhealth_rename')")).toBe('tabberhealth');
  expect(await sql("SELECT string_agg(datname, ',' ORDER BY datname) FROM pg_database WHERE datname IN ('kinchart', 'tabberhealth')")).toBe('tabberhealth');
  expect(await docker('logs', app.name)).toContain('renaming the database from its old name');
  // And it works: the first account is set up on it.
  await app.setUp();
});

test('the next start finds nothing to rename', async () => {
  await app.restart();
  const said = (await docker('logs', app.name)).split('renaming the database from its old name').length - 1;
  expect(said, 'renamed once, at the first start only').toBe(1);
  expect(await sql("SELECT value FROM setting WHERE key = 'made-before'")).toBe('"under the old name"');
});
