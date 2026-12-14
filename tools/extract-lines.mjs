// Prints every narration sentence of index.html as JSON: [{key, text}].
// Uses the page's own LESSONS data and the same sentence split and hash as the browser,
// so the file names always match what the page looks for.
import { readFileSync } from 'node:fs';

const html = readFileSync(process.argv[2] || 'index.html', 'utf8');
const grab = (start, end) => {
  const a = html.indexOf(start);
  if (a < 0) throw new Error('not found: ' + start);
  const b = html.indexOf(end, a);
  return html.slice(a, b + end.length);
};
const LESSONS = Function(grab('const LESSONS=[', '\n];') + '\nreturn LESSONS;')();
const TESTLINE = Function(grab('const TESTLINE=', ';') + '\nreturn TESTLINE;')();
const sents = Function('return ' + grab('const sents=', ';\n').slice('const sents='.length).replace(/;\n$/, ''))();
const fnv = s => { let h = 0x811c9dc5; for (const b of new TextEncoder().encode(s)) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0 } return h.toString(16).padStart(8, '0') };

const out = new Map();
// last: the sentence ends its scene (it gets a full stop; the others keep the voice going)
const add = t => { const ss = sents(t || ''); ss.forEach((s, i) => { const k = fnv(s); const prev = out.get(k); out.set(k, { text: s, last: (prev ? prev.last : false) || i === ss.length - 1 }) }) };
for (const l of LESSONS) for (const sc of l.scenes) add(sc.s);
add(TESTLINE);
process.stdout.write(JSON.stringify([...out].map(([key, v]) => ({ key, text: v.text, last: v.last })), null, 1) + '\n');
