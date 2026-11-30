// After `vite build`: writes the list of the app's files into dist/sw.js, with a version made from their
// contents. The service worker keeps those files so the emergency card opens with no connection, and any
// change to the app changes sw.js, which is how the browser knows to update the worker.
// It reads the built folder alone, so it doesn't depend on how Vite names or splits anything.
import { createHash } from 'node:crypto';
import { readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import { join, relative, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const dist = fileURLToPath(new URL('../dist', import.meta.url));
const SW = join(dist, 'sw.js');
// Not needed to open the app: the worker itself, the licence list, and source maps if anyone turns them on.
const SKIP = new Set(['/sw.js', '/licenses.txt']);
const PLACEHOLDER = '/* shell */ null';

function* walk(dir) {
  for (const name of readdirSync(dir).sort()) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* walk(p);
    else yield p;
  }
}

const hash = createHash('sha256');
const files = [];
for (const p of walk(dist)) {
  const path = `/${relative(dist, p).split(sep).join('/')}`;
  if (SKIP.has(path) || path.endsWith('.map') || path.split('/').some((part) => part.startsWith('.'))) continue;
  files.push(path);
  hash.update(path).update('\0').update(readFileSync(p));
}
if (!files.includes('/index.html')) throw new Error('sw-shell: no dist/index.html. Run vite build first.');

const sw = readFileSync(SW, 'utf8');
if (!sw.includes(PLACEHOLDER)) throw new Error(`sw-shell: ${PLACEHOLDER} isn't in sw.js, so the app wouldn't open offline`);
const shell = { version: hash.digest('hex').slice(0, 16), files };
writeFileSync(SW, sw.replace(PLACEHOLDER, JSON.stringify(shell)));
console.log(`sw-shell: ${files.length} files kept for no connection, version ${shell.version}`);
