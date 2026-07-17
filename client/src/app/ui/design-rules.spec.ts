/** Design-system guard test — scans all ui/ component sources and fails if any use the banned pill radius (rounded-full). */

import { readFileSync, readdirSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name: string) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
}

describe('design rules', () => {
  it('no pill shapes in ui components (spec §3: rounded-full is banned)', () => {
    const filename = fileURLToPath(import.meta.url);
    const dirpath = dirname(filename);
    const files = walk(dirpath).filter((f) => f.endsWith('.ts') && !f.endsWith('.spec.ts'));
    expect(files.length).toBeGreaterThan(0);
    for (const file of files) {
      const source = readFileSync(file, 'utf8');
      expect(source, `${file} uses a banned pill radius`).not.toMatch(/rounded-full|999px/);
    }
  });
});
