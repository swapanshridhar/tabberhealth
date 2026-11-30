// Builds the image once for the whole run, unless told someone else did (E2E_IMAGE names another).
import { execFileSync } from 'node:child_process';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

export default function globalSetup(): void {
  if (process.env.E2E_SKIP_BUILD || process.env.E2E_IMAGE) return;
  const repo = resolve(dirname(fileURLToPath(import.meta.url)), '..');
  execFileSync('docker', ['build', '-q', '-t', 'tabberhealth:e2e', '.'], { cwd: repo, stdio: ['ignore', 'ignore', 'inherit'] });
}
