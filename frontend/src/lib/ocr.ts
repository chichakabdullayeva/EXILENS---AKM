/**
 * Text from images and PDFs, on this device. A screenshot of a leaked table or a scanned document posted on a forum
 * holds the same addresses as a text dump, so its text goes through the same leak-dump filter: only lines that mention
 * a verified domain are sent.
 *
 * - PDF: the text layer is read with pdf.js; a page without one (a scan) is rendered and recognised with Tesseract.
 * - Images (PNG, JPEG, WebP, BMP, TIFF): recognised with Tesseract (English, Russian and Azerbaijani models).
 *
 * The file type is decided from its first bytes, never from its name. The engine, its WebAssembly core and the
 * language data are served by this site (public/ocr, copied by scripts/copy-ocr-assets.mjs); nothing is sent to a
 * third party. Limits keep a hostile file from freezing the tab: size, page count, OCR pages, pixels and a deadline.
 */
export const OCR_LANGUAGES = 'eng+rus+aze';
export const MAX_PDF_BYTES = 25 * 1024 * 1024;
export const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
export const MAX_PDF_PAGES = 50;
export const MAX_OCR_PAGES = 15;          // scanned pages recognised per PDF
export const MAX_SIDE = 4000;             // longest image side in pixels after scaling
export const MIN_PAGE_TEXT = 20;          // a page with fewer letters or digits is treated as a scan
export const DEADLINE_MS = 120_000;
export const ASSET_BASE = '/ocr';

export type FileKind = 'pdf' | 'image' | 'text';

export interface Extracted {
  text: string;
  pages: number;           // pages read (1 for an image)
  ocrPages: number;        // pages or images recognised with OCR
  skippedPages: number;    // pages over the limits, not read
  confidence: number | null; // mean Tesseract confidence (0 to 100) of the recognised pages
}

export interface OcrEngine {
  recognize(image: Blob | HTMLCanvasElement | OffscreenCanvas): Promise<{ text: string; confidence: number }>;
  terminate(): Promise<void>;
}

export interface PdfPage {
  text(): Promise<string>;
  render(maxSide: number): Promise<HTMLCanvasElement | OffscreenCanvas>;
}

export interface PdfDocument {
  pages: number;
  page(index: number): Promise<PdfPage>;
  close(): Promise<void>;
}

export interface Engines {
  ocr(): Promise<OcrEngine>;
  pdf(data: ArrayBuffer): Promise<PdfDocument>;
  scale(image: Blob): Promise<Blob | HTMLCanvasElement | OffscreenCanvas>;
}

export class OcrError extends Error {}

/** Decide the kind from the magic bytes: PDF, a supported image, or anything else (read as text). */
export function detectKind(head: Uint8Array): FileKind {
  const ascii = (from: number, to: number) => String.fromCharCode(...head.subarray(from, to));
  if (ascii(0, 5) === '%PDF-') return 'pdf';
  if (head[0] === 0x89 && ascii(1, 4) === 'PNG') return 'image';
  if (head[0] === 0xff && head[1] === 0xd8 && head[2] === 0xff) return 'image';
  if (ascii(0, 4) === 'RIFF' && ascii(8, 12) === 'WEBP') return 'image';
  if (ascii(0, 2) === 'BM') return 'image';
  if ((ascii(0, 2) === 'II' && head[2] === 0x2a && head[3] === 0) || (ascii(0, 2) === 'MM' && head[2] === 0 && head[3] === 0x2a)) {
    return 'image';
  }
  return 'text';
}

export async function fileKind(file: Blob): Promise<FileKind> {
  return detectKind(new Uint8Array(await file.slice(0, 16).arrayBuffer()));
}

/** Longest side scaled down to `max`, keeping the aspect ratio. */
export function fitWithin(width: number, height: number, max = MAX_SIDE): { width: number; height: number; scale: number } {
  const scale = Math.min(1, max / Math.max(width, height, 1));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)), scale };
}

function meaningful(text: string): number {
  return (text.match(/[\p{L}\p{N}]/gu) ?? []).length;
}

function withDeadline<T>(work: Promise<T>, ms: number, onTimeout: () => void): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const deadline = new Promise<never>((_, reject) => {
    timer = setTimeout(() => {
      onTimeout();
      reject(new OcrError('Reading the image took too long. Try a smaller image or fewer pages.'));
    }, ms);
  });
  return Promise.race([work, deadline]).finally(() => clearTimeout(timer));
}

/**
 * Extract the text of a PDF or image. `onProgress` receives a fraction from 0 to 1.
 * Throws OcrError with a user-facing message for files over the limits or files the engines cannot read.
 */
export async function extractText(file: Blob, kind: Exclude<FileKind, 'text'>, options: {
  onProgress?: (fraction: number) => void; engines?: Engines; deadlineMs?: number;
} = {}): Promise<Extracted> {
  const engines = options.engines ?? browserEngines;
  const limit = kind === 'pdf' ? MAX_PDF_BYTES : MAX_IMAGE_BYTES;
  if (file.size > limit) {
    throw new OcrError(kind === 'pdf' ? 'PDF files up to 25 MB can be read.' : 'Images up to 10 MB can be read.');
  }
  let engine = null as OcrEngine | null;
  let stopped = false;
  const ocr = async () => (engine ??= await engines.ocr());
  const confidences: number[] = [];
  const recognise = async (image: Blob | HTMLCanvasElement | OffscreenCanvas) => {
    const result = await (await ocr()).recognize(image);
    confidences.push(result.confidence);
    return result.text;
  };
  const work = async (): Promise<Extracted> => {
    if (kind === 'image') {
      options.onProgress?.(0.1);
      const text = await recognise(await engines.scale(file));
      options.onProgress?.(1);
      return { text, pages: 1, ocrPages: 1, skippedPages: 0, confidence: confidences[0] ?? null };
    }
    let document: PdfDocument;
    try {
      document = await engines.pdf(await file.arrayBuffer());
    } catch {
      throw new OcrError('This PDF could not be read. It may be damaged or password-protected.');
    }
    try {
      const pages = Math.min(document.pages, MAX_PDF_PAGES);
      const texts: string[] = [];
      let ocrPages = 0;
      let skipped = document.pages - pages;
      for (let index = 1; index <= pages && !stopped; index += 1) {
        const page = await document.page(index);
        let text = await page.text();
        if (meaningful(text) < MIN_PAGE_TEXT) {
          if (ocrPages < MAX_OCR_PAGES) {
            text = await recognise(await page.render(MAX_SIDE));
            ocrPages += 1;
          } else {
            skipped += 1;
          }
        }
        texts.push(text);
        options.onProgress?.(index / pages);
      }
      const confidence = confidences.length ? confidences.reduce((a, b) => a + b, 0) / confidences.length : null;
      return { text: texts.join('\n'), pages, ocrPages, skippedPages: skipped, confidence };
    } finally {
      await document.close().catch(() => undefined);
    }
  };
  try {
    return await withDeadline(work(), options.deadlineMs ?? DEADLINE_MS, () => {
      stopped = true;
      void engine?.terminate();
      engine = null;
    });
  } finally {
    await engine?.terminate().catch(() => undefined);
  }
}

/** Yield the extracted text as one chunk, for the leak-dump line filter. */
export async function* asChunks(text: string): AsyncGenerator<string> {
  yield text;
}

// ---- Browser engines (loaded on first use, so the main bundle stays small) ----

async function canvasFor(width: number, height: number): Promise<HTMLCanvasElement> {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  return canvas;
}

export const browserEngines: Engines = {
  async ocr() {
    const { createWorker, OEM } = await import('tesseract.js');
    try {
      const worker = await createWorker(OCR_LANGUAGES, OEM.LSTM_ONLY, {
        workerPath: `${ASSET_BASE}/worker.min.js`,
        corePath: `${ASSET_BASE}/`,
        langPath: `${ASSET_BASE}/lang`,
        workerBlobURL: false,
        gzip: true,
      });
      return {
        async recognize(image) {
          const { data } = await worker.recognize(image as unknown as Blob);
          return { text: data.text, confidence: data.confidence };
        },
        async terminate() { await worker.terminate(); },
      };
    } catch {
      throw new OcrError('The text recognition engine could not start in this browser.');
    }
  },

  async pdf(data) {
    const pdfjs = await import('pdfjs-dist');
    pdfjs.GlobalWorkerOptions.workerSrc = `${ASSET_BASE}/pdf.worker.min.mjs`;
    // pdf.js 6 no longer evaluates code from fonts or functions; fonts are not installed into the page either.
    const task = pdfjs.getDocument({ data, disableFontFace: true, useSystemFonts: false, enableXfa: false });
    const doc = await task.promise;
    return {
      pages: doc.numPages,
      async page(index) {
        const page = await doc.getPage(index);
        return {
          async text() {
            const content = await page.getTextContent();
            return content.items.map((item) => ('str' in item ? item.str + (item.hasEOL ? '\n' : ' ') : '')).join('');
          },
          async render(maxSide) {
            const base = page.getViewport({ scale: 1 });
            // Scanned pages need about 2x (roughly 150 to 200 dpi) for reliable recognition, capped at maxSide.
            const { scale } = fitWithin(base.width * 2, base.height * 2, maxSide);
            const viewport = page.getViewport({ scale: 2 * scale });
            const canvas = await canvasFor(Math.ceil(viewport.width), Math.ceil(viewport.height));
            await page.render({ canvas, viewport }).promise;
            return canvas;
          },
        };
      },
      async close() { await task.destroy(); },
    };
  },

  async scale(image) {
    let bitmap: ImageBitmap;
    try {
      bitmap = await createImageBitmap(image);
    } catch {
      throw new OcrError('This image could not be read.');
    }
    const { width, height, scale } = fitWithin(bitmap.width, bitmap.height);
    if (scale === 1) {
      bitmap.close();
      return image;
    }
    const canvas = await canvasFor(width, height);
    canvas.getContext('2d')?.drawImage(bitmap, 0, 0, width, height);
    bitmap.close();
    return canvas;
  },
};
