// Keep generated parameter documentation and structural values schemas bound to their inputs.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

const root = fs.mkdtempSync(path.join(os.tmpdir(), 'relay-chart-docs-'));
console.error('INFO Checking generated chart documentation and schema');
try {
  for (const chart of ['outsystems', 'outsystems-restore']) {
    for (const name of ['README.md', 'values.yaml', 'values.schema.json', 'constraints.json']) {
      fs.copyFileSync(`helm/${chart}/${name}`, path.join(root, name));
    }
    const result = spawnSync(process.execPath, [
      'node_modules/@bitnami/readme-generator-for-helm/bin/index.js',
      '--values', path.join(root, 'values.yaml'), '--readme', path.join(root, 'README.md'),
      '--schema', path.join(root, 'values.schema.json'), '--schema-dialect', 'draft7',
      '--schema-overlay', path.join(root, 'constraints.json'),
    ], { stdio: 'inherit' });
    if (result.status !== 0) throw new Error('Chart documentation generation failed');
    for (const name of ['README.md', 'values.schema.json']) {
      if (!fs.readFileSync(`helm/${chart}/${name}`).equals(fs.readFileSync(path.join(root, name)))) {
        throw new Error(`Generated chart file is stale: ${name}`);
      }
    }
    console.error(`INFO Chart documentation and schema are current: chart=${chart}`);
  }
} finally {
  fs.rmSync(root, { recursive: true, force: true });
}
