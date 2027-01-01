/**
 * Guard against a caption page that mixes two script segments.
 *
 * Runs the kit's own buildCaptionPages on the props we are about to render, so
 * the pages checked here are the pages the template draws. Every page must sit
 * inside one segment (one narrator line or one verse) and must leave the screen
 * by the end of that segment: a verse may never share a line with the narrator
 * line before it, and two verses may never be glued together.
 *
 * Usage (from the kit checkout, so the import resolves):
 *   npx tsx ../video-kit/check_pages.ts ../job/props/props.json ../job/meta.json out.json
 */
import fs from 'node:fs';
import {buildCaptionPages} from '../.kit/src/core/captions/pages';

const propsPath = process.argv[2];
const metaPath = process.argv[3];
const outPath = process.argv[4] ?? 'page_check.json';

const props = JSON.parse(fs.readFileSync(propsPath, 'utf8'));
const meta = JSON.parse(fs.readFileSync(metaPath, 'utf8'));

const pages = buildCaptionPages(props.captions ?? [], {
  maxWords: props.maxWordsPerPage,
  maxChars: props.maxCharsPerPage,
});

type Segment = {index: number; kind: string; source: string; startMs: number; endMs: number};
const segments: Segment[] = (meta.verses ?? []).map((v: any, index: number) => ({
  index,
  kind: String(v.kind),
  source: String(v.source ?? ''),
  startMs: Number(v.start_s) * 1000,
  endMs: Number(v.end_s) * 1000,
}));

const EDGE_MS = 80; // rounding slack when a word sits right on a segment edge
const PAST_MS = 200; // a page may not outlive its segment by more than this

const ownerOf = (ms: number): number => {
  for (const s of segments) {
    if (ms >= s.startMs - EDGE_MS && ms <= s.endMs + EDGE_MS) return s.index;
  }
  return -1;
};

const problems: string[] = [];
const reportPages = pages.map((page, i) => {
  const owners = page.words.map((w) => ownerOf(w.startMs));
  const known = [...new Set(owners.filter((o) => o >= 0))];
  if (known.length > 1) {
    problems.push(`page ${i} mixes segments ${known.join(' + ')}: "${page.text}"`);
  } else if (known.length === 0) {
    problems.push(`page ${i} is outside every segment: "${page.text}"`);
  } else {
    const seg = segments[known[0] as number] as Segment;
    const over = page.endMs - seg.endMs;
    if (over > PAST_MS) {
      problems.push(
        `page ${i} stays ${Math.round(over)}ms past the end of segment ${seg.index}: "${page.text}"`,
      );
    }
  }
  return {
    text: page.text,
    start_ms: Math.round(page.startMs),
    end_ms: Math.round(page.endMs),
    segment: ownerOf((page.words[0] as {startMs: number}).startMs),
  };
});

const ok = segments.length === 0 || problems.length === 0;
const report = {
  ok,
  note:
    segments.length === 0
      ? 'no audio segments in meta.json (caption-only render): pages not checked'
      : `${reportPages.length} pages across ${segments.length} segments`,
  segments,
  pages: reportPages,
  problems,
};
fs.writeFileSync(outPath, JSON.stringify(report, null, 1));
console.log(JSON.stringify(report, null, 1));

if (!ok) {
  console.error('caption pages break the segment rule:\n' + problems.join('\n'));
  process.exit(1);
}
