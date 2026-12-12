import { describe, expect, it, vi } from 'vitest';
import { scanText } from '../lib/leakDump';
import {
  asChunks, detectKind, type Engines, extractText, fitWithin, MAX_IMAGE_BYTES, MAX_OCR_PAGES, MAX_PDF_PAGES, OcrError,
} from '../lib/ocr';

const bytes = (...values: (number | string)[]) => new Uint8Array(values.flatMap((v) =>
  typeof v === 'string' ? [...v].map((c) => c.charCodeAt(0)) : [v]));

function fakeEngines(pages: string[], ocrText = 'ops@northwind.example:Summer2024!') {
  const recognize = vi.fn(async () => ({ text: ocrText, confidence: 88 }));
  const terminate = vi.fn(async () => undefined);
  const engines: Engines = {
    ocr: vi.fn(async () => ({ recognize, terminate })),
    pdf: vi.fn(async () => ({
      pages: pages.length,
      page: async (index: number) => ({
        text: async () => pages[index - 1],
        render: async () => ({}) as HTMLCanvasElement,
      }),
      close: async () => undefined,
    })),
    scale: vi.fn(async (image: Blob) => image),
  };
  return { engines, recognize, terminate };
}

describe('OCR helpers', () => {
  it('decides the file type from its first bytes, not its name', () => {
    expect(detectKind(bytes('%PDF-1.7'))).toBe('pdf');
    expect(detectKind(bytes(0x89, 'PNG', 0x0d, 0x0a))).toBe('image');
    expect(detectKind(bytes(0xff, 0xd8, 0xff, 0xe0))).toBe('image');
    expect(detectKind(bytes('RIFF', 0, 0, 0, 0, 'WEBP'))).toBe('image');
    expect(detectKind(bytes('II', 0x2a, 0))).toBe('image');
    expect(detectKind(bytes('email,password\n'))).toBe('text');
    expect(detectKind(bytes(0x1f, 0x8b, 8))).toBe('text'); // gzip goes to the text reader
  });

  it('scales large images down to the pixel limit, keeping the aspect ratio', () => {
    expect(fitWithin(8000, 2000, 4000)).toEqual({ width: 4000, height: 1000, scale: 0.5 });
    expect(fitWithin(1200, 800, 4000)).toEqual({ width: 1200, height: 800, scale: 1 });
  });

  it('recognises an image and filters its text like any dump', async () => {
    const { engines, recognize, terminate } = fakeEngines([]);
    const image = new Blob([bytes(0x89, 'PNG')]);
    const out = await extractText(image, 'image', { engines });
    expect(out).toMatchObject({ pages: 1, ocrPages: 1, confidence: 88 });
    expect(recognize).toHaveBeenCalledOnce();
    expect(terminate).toHaveBeenCalledOnce();
    const scan = await scanText(asChunks(`${out.text}\nunrelated line`), ['northwind.example']);
    expect(scan.lines).toEqual(['ops@northwind.example:Summer2024!']);
  });

  it('reads the PDF text layer and runs OCR only on pages without one', async () => {
    const text = 'Quarterly access list for northwind.example administrators and contractors';
    const { engines, recognize } = fakeEngines([text, '   ', text]);
    const out = await extractText(new Blob([bytes('%PDF-1.7')]), 'pdf', { engines });
    expect(out.pages).toBe(3);
    expect(out.ocrPages).toBe(1);
    expect(recognize).toHaveBeenCalledOnce();
    expect(out.text.split('\n')).toEqual([text, 'ops@northwind.example:Summer2024!', text]);
  });

  it('never starts the OCR engine for a PDF that has a text layer', async () => {
    const { engines } = fakeEngines(['A page with plenty of real text about northwind.example accounts']);
    const out = await extractText(new Blob([bytes('%PDF-1.7')]), 'pdf', { engines });
    expect(out.ocrPages).toBe(0);
    expect(out.confidence).toBeNull();
    expect(engines.ocr).not.toHaveBeenCalled();
  });

  it('stops at the page limits and reports what was skipped', async () => {
    const { engines } = fakeEngines(Array.from({ length: MAX_PDF_PAGES + 5 }, () => ''));
    const out = await extractText(new Blob([bytes('%PDF-1.7')]), 'pdf', { engines });
    expect(out.pages).toBe(MAX_PDF_PAGES);
    expect(out.ocrPages).toBe(MAX_OCR_PAGES);
    expect(out.skippedPages).toBe(5 + MAX_PDF_PAGES - MAX_OCR_PAGES);
  });

  it('refuses files over the size limit before reading them', async () => {
    const { engines } = fakeEngines([]);
    const big = { size: MAX_IMAGE_BYTES + 1 } as Blob;
    await expect(extractText(big, 'image', { engines })).rejects.toBeInstanceOf(OcrError);
    expect(engines.scale).not.toHaveBeenCalled();
  });

  it('reports an unreadable PDF in plain words', async () => {
    const { engines } = fakeEngines([]);
    engines.pdf = async () => { throw new Error('InvalidPDFException'); };
    await expect(extractText(new Blob([bytes('%PDF-')]), 'pdf', { engines }))
      .rejects.toThrow('This PDF could not be read. It may be damaged or password-protected.');
  });

  it('stops the engine when the deadline passes', async () => {
    const { engines, terminate } = fakeEngines([]);
    const never = new Promise<never>(() => undefined);
    engines.ocr = async () => ({ recognize: () => never, terminate });
    await expect(extractText(new Blob([bytes(0x89, 'PNG')]), 'image', { engines, deadlineMs: 20 }))
      .rejects.toThrow('Reading the image took too long. Try a smaller image or fewer pages.');
    expect(terminate).toHaveBeenCalled();
  });
});
