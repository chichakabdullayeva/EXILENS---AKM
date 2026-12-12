/**
 * Leak dumps are read in the browser. Only lines that mention one of the workspace's verified domains are sent to
 * the server, in batches the API accepts (POST /sources/leak-dump): the rest of the file never leaves the device.
 */
import { sha256Hex } from './crypto';

export const MAX_LINE = 2000;            // server limit per line
export const MAX_BATCH_LINES = 5000;     // server limit per request
export const MAX_BATCH_BYTES = 1_500_000; // stays under the 2 MB request limit with JSON overhead
export const MAX_MATCHED_LINES = 100_000;
const WINDOW = 400;                       // characters kept on each side of a mention inside a very long line

export interface DumpScan {
  lines: string[];
  totalLines: number;
  truncated: boolean;
}

/** The parts of one line worth sending: the line itself, or windows around each mention when it is too long. */
export function relevantParts(line: string, domains: string[]): string[] {
  const lower = line.toLowerCase();
  const hits: number[] = [];
  for (const domain of domains) {
    for (let at = lower.indexOf(domain); at !== -1; at = lower.indexOf(domain, at + domain.length)) hits.push(at);
  }
  if (!hits.length) return [];
  if (line.length <= MAX_LINE) return [line];
  hits.sort((a, b) => a - b);
  const parts: string[] = [];
  let covered = -1;
  for (const at of hits) {
    if (at < covered) continue;
    const start = Math.max(0, at - WINDOW);
    const end = Math.min(line.length, at + WINDOW);
    parts.push(line.slice(start, end));
    covered = end - 50; // a later mention near the edge gets its own window
  }
  return parts;
}

/** Split decoded text chunks into lines and keep the relevant ones. */
export async function scanText(chunks: AsyncIterable<string>, rawDomains: string[]): Promise<DumpScan> {
  const domains = [...new Set(rawDomains.map((d) => d.trim().toLowerCase()).filter(Boolean))];
  const lines: string[] = [];
  let totalLines = 0;
  let truncated = false;
  let rest = '';
  const take = (line: string) => {
    totalLines += 1;
    if (truncated || !line.trim()) return;
    for (const part of relevantParts(line, domains)) {
      if (lines.length >= MAX_MATCHED_LINES) { truncated = true; return; }
      lines.push(part);
    }
  };
  for await (const chunk of chunks) {
    const pieces = (rest + chunk).split(/\r?\n/);
    rest = pieces.pop() ?? '';
    pieces.forEach(take);
  }
  if (rest) take(rest);
  return { lines, totalLines, truncated };
}

async function* decoded(file: File, onProgress?: (fraction: number) => void): AsyncGenerator<string> {
  let read = 0;
  let stream: ReadableStream<Uint8Array> = file.stream().pipeThrough(new TransformStream<Uint8Array, Uint8Array>({
    transform(chunk, controller) {
      read += chunk.byteLength;
      onProgress?.(file.size ? read / file.size : 1);
      controller.enqueue(chunk);
    },
  }));
  if (/\.gz$/i.test(file.name)) {
    stream = stream.pipeThrough(new DecompressionStream('gzip') as unknown as TransformStream<Uint8Array, Uint8Array>);
  }
  const reader = stream.pipeThrough(new TextDecoderStream() as unknown as TransformStream<Uint8Array, string>).getReader();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    yield value;
  }
}

/** Read a dump file (plain text or .gz) and keep only the lines that mention a verified domain. */
export function scanDumpFile(file: File, domains: string[], onProgress?: (fraction: number) => void): Promise<DumpScan> {
  return scanText(decoded(file, onProgress), domains);
}

/** Batches within the API limits. */
export function batches(lines: string[]): string[][] {
  const encoder = new TextEncoder();
  const out: string[][] = [];
  let current: string[] = [];
  let bytes = 0;
  for (const line of lines) {
    const size = encoder.encode(JSON.stringify(line)).length + 1;
    if (current.length && (current.length >= MAX_BATCH_LINES || bytes + size > MAX_BATCH_BYTES)) {
      out.push(current);
      current = [];
      bytes = 0;
    }
    current.push(line);
    bytes += size;
  }
  if (current.length) out.push(current);
  return out;
}

/** The same dump always gets the same identifier, so checking it twice does not duplicate findings. */
export function uploadId(lines: string[]): Promise<string> {
  return sha256Hex(lines.join('\n'));
}
