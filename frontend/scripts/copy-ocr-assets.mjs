// Copy the OCR engine and its language data from node_modules into public/ocr/, so the browser loads them from this
// site and never from a CDN (the page CSP allows only 'self'). public/ocr/ is generated and kept out of git.
//
//   tesseract.js worker      node_modules/tesseract.js/dist/worker.min.js          (Apache-2.0)
//   tesseract.js-core (LSTM) node_modules/tesseract.js-core/*-lstm.wasm.js         (Apache-2.0)
//   language data            node_modules/@tesseract.js-data/{eng,rus,aze}/4.0.0_best_int/*.traineddata.gz (Apache-2.0
//                            Tesseract tessdata_best_int, packaged under MIT)
//   pdf.js worker            node_modules/pdfjs-dist/build/pdf.worker.min.mjs      (Apache-2.0)
import { copyFileSync, existsSync, mkdirSync, statSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const modules = join(root, 'node_modules');
const out = join(root, 'public', 'ocr');
export const LANGUAGES = ['eng', 'rus', 'aze'];

const files = [
  ['tesseract.js/dist/worker.min.js', 'worker.min.js'],
  ...['', '-simd', '-relaxedsimd'].map((variant) => [
    `tesseract.js-core/tesseract-core${variant}-lstm.wasm.js`, `tesseract-core${variant}-lstm.wasm.js`]),
  ...LANGUAGES.map((lang) => [`@tesseract.js-data/${lang}/4.0.0_best_int/${lang}.traineddata.gz`,
    `lang/${lang}.traineddata.gz`]),
  ['pdfjs-dist/build/pdf.worker.min.mjs', 'pdf.worker.min.mjs'],
];

let copied = 0;
for (const [from, to] of files) {
  const source = join(modules, from);
  if (!existsSync(source)) {
    console.error(`OCR asset missing: ${from}. Run npm ci first.`);
    process.exit(1);
  }
  const target = join(out, to);
  mkdirSync(dirname(target), { recursive: true });
  if (existsSync(target) && statSync(target).size === statSync(source).size) continue;
  copyFileSync(source, target);
  copied += 1;
}
console.log(`OCR assets ready in public/ocr (${copied} copied, ${files.length - copied} unchanged).`);
