// Builds the capstone final written report (PDF) from the section files in report/sections/.
//
//   node docs/capstone/build.mjs            -> docs/capstone/dist/EXILENS-Phase3-Final-Written-Report.pdf
//
// Needs the frontend dependencies (cd frontend; npm ci) for Playwright and the IBM Plex fonts. On Windows the
// installed Microsoft Edge is used; elsewhere Playwright's Chromium (npx playwright install chromium). Set
// EXILENS_PDF_CHANNEL=chromium or =msedge to choose explicitly.
import { createRequire } from 'node:module';
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const require = createRequire(join(here, '..', '..', 'frontend', 'package.json'));
const { chromium } = require('@playwright/test');

// Every section the report expects, with its owner. A missing file is reported and skipped, so each member can add
// their own section in their own pull request.
const SECTIONS = {
  '00-cover.html': 'Farid', '01-contents.html': 'Farid',
  '10-introduction.html': 'Cavid',
  '20-executive-summary.html': 'Chichak',
  '30-01-sme-methodology.html': 'Farid', '30-02-sme-architecture.html': 'Farid', '30-03-sme-tools.html': 'Farid',
  '30-04-sme-data-collection.html': 'Jamil', '30-05-sme-detection-pipeline.html': 'Banu',
  '30-06-sme-ownership.html': 'Cavid', '30-07-sme-risk-scoring.html': 'Banu', '30-08-sme-early-warning.html': 'Chichak',
  '30-09-sme-user-interface.html': 'Khayala', '30-10-sme-verification.html': 'Jamil',
  '30-11-sme-technical-evidence.html': 'Farid', '30-12-sme-severity.html': 'Banu', '30-13-sme-remediation.html': 'Chichak',
  '30-14-sme-platform-security.html': 'Cavid', '30-15-sme-limitations.html': 'Farid',
  '40-literature-review.html': 'Khayala',
  '50-01-plan-versus-implementation.html': 'Farid', '50-02-learnings.html': 'Banu', '50-03-time-management.html': 'Chichak',
  '50-04-team-dynamics.html': 'Cavid', '50-05-challenges.html': 'Jamil', '50-06-strategies.html': 'Jamil',
  '50-07-improvements.html': 'Khayala', '50-08-lessons.html': 'Farid',
  '90-appendix.html': 'Farid',
};

const reportDir = join(here, 'report');
const sectionDir = join(reportDir, 'sections');
const present = readdirSync(sectionDir).filter((name) => name.endsWith('.html')).sort();
const missing = Object.keys(SECTIONS).filter((name) => !present.includes(name));
const unknown = present.filter((name) => !(name in SECTIONS));
for (const name of missing) console.warn(`missing  ${name}  (${SECTIONS[name]})`);
for (const name of unknown) console.warn(`unlisted ${name}  (add it to SECTIONS in build.mjs to include it)`);

const body = present.filter((name) => name in SECTIONS)
  .map((name) => readFileSync(join(sectionDir, name), 'utf8')).join('\n');
const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>EXILENS — Final Written Project Report</title>
<link rel="stylesheet" href="../shared/fonts.css">
<link rel="stylesheet" href="../shared/print.css">
</head>
<body>
${body}
</body>
</html>
`;
const assembled = join(reportDir, '_report.html');
writeFileSync(assembled, html);

const dist = join(here, 'dist');
mkdirSync(dist, { recursive: true });
const output = join(dist, 'EXILENS-Phase3-Final-Written-Report.pdf');
const channel = process.env.EXILENS_PDF_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined);
const browser = await chromium.launch(channel && channel !== 'chromium' ? { channel } : {});
const page = await browser.newPage();
await page.goto(pathToFileURL(assembled).href, { waitUntil: 'networkidle' });
await page.evaluate(() => document.fonts.ready);
const footer = `<div style="width:100%;font-family:Segoe UI,Arial,sans-serif;font-size:7.5pt;color:#8b95a3;padding:0 18mm;
  display:flex;justify-content:space-between"><span>EXILENS — Final Written Project Report</span>
  <span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>`;
await page.pdf({ path: output, format: 'A4', printBackground: true, preferCSSPageSize: true,
  displayHeaderFooter: true, headerTemplate: '<span></span>', footerTemplate: footer });
await browser.close();
console.log(`wrote ${output} (${present.length - unknown.length} of ${Object.keys(SECTIONS).length} sections)`);
if (!existsSync(output)) process.exit(1);
