// Fails if a raw colour appears anywhere in the app source except the tokens
// file. Every colour lives in src/styles/tokens.css as a custom property, so
// the dark theme is one more block of values, not a hunt through the code.
// Person accent colours arrive from the API at run time and are not source.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const TOKENS = join('src', 'styles', 'tokens.css');
const HEX = /(?<![\w&])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])/g;
const FUNC = /\b(?:rgba?|hsla?)\(\s*\d/g;

function* walk(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* walk(p);
    else if (/\.(tsx?|css|html)$/.test(name)) yield p;
  }
}

const files = [...walk(join(root, 'src')), join(root, 'index.html')];
const problems = [];
for (const f of files) {
  const rel = relative(root, f);
  if (rel === TOKENS) continue;
  readFileSync(f, 'utf8').split('\n').forEach((line, i) => {
    for (const re of [HEX, FUNC]) {
      re.lastIndex = 0;
      let m;
      while ((m = re.exec(line))) problems.push(`${rel}:${i + 1}: ${m[0]}`);
    }
  });
}
if (problems.length) {
  console.error(`Raw colours found outside ${TOKENS}. Use a token (var(--…)) instead:\n` + problems.join('\n'));
  process.exit(1);
}
console.log(`check:tokens: no raw colours outside ${TOKENS} (${files.length} files checked)`);
