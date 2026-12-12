// Merge the backend catalog (app/translations.tsv) with the
// React-only catalog (src/i18n/web.tsv) into src/i18n/catalog.generated.json.
// Each TSV line: English<TAB>Azerbaijani<TAB>Russian. The web catalog wins on duplicates.
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '..');
const backend = resolve(root, '../backend/app/translations.tsv');
const web = resolve(root, 'src/i18n/web.tsv');
const out = resolve(root, 'src/i18n/catalog.generated.json');

const catalog = {};
function load(path) {
  for (const line of readFileSync(path, 'utf8').split(/\r?\n/)) {
    if (!line.trim()) continue;
    const parts = line.split('\t');
    if (parts.length !== 3) throw new Error(`${path}: expected 3 columns: ${line}`);
    const [en, az, ru] = parts;
    catalog[en] = { az, ru };
  }
}
if (existsSync(backend)) load(backend);
else if (existsSync(out)) Object.assign(catalog, JSON.parse(readFileSync(out, 'utf8')));
load(web);
const sorted = Object.fromEntries(Object.keys(catalog).sort().map((k) => [k, catalog[k]]));
writeFileSync(out, JSON.stringify(sorted, null, 1) + '\n');
console.log(`i18n catalog: ${Object.keys(sorted).length} entries`);
