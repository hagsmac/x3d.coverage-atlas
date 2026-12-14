// One-off: pull the data blobs out of the built "X3D Ontology Constellation v2" bundle.
// usage: node tools/extract_bundle.mjs <bundle.html> <outdir>
import fs from 'fs';
import path from 'path';
const [, , file, outDir] = process.argv;
const s = fs.readFileSync(file, 'utf8');
fs.mkdirSync(outDir, { recursive: true });
const ev = (src) => (0, eval)('(' + src + ')');
function literalAt(start) { // balanced [] / {} from start, skipping strings
  let depth = 0, i = start, q = null;
  for (; i < s.length; i++) {
    const c = s[i];
    if (q) { if (c === '\\') { i++; continue; } if (c === q) q = null; continue; }
    if (c === '"' || c === "'" || c === '`') { q = c; continue; }
    if (c === '[' || c === '{') depth++;
    else if (c === ']' || c === '}') { depth--; if (!depth) break; }
  }
  return s.slice(start, i + 1);
}
function jsonParseAfter(marker, quote, from = 0) {
  const i = s.indexOf(marker, from) + marker.length;
  let j = i;
  for (;;) { j = s.indexOf(quote + ')', j); if (s[j - 1] !== '\\') break; j++; }
  return ev('JSON.parse(' + quote + s.slice(i, j) + quote + ')');
}
const write = (n, v) => fs.writeFileSync(path.join(outDir, n), JSON.stringify(v));
write('cv2_nodes.json', jsonParseAfter('_w=JSON.parse(`', '`'));
const cls = s.indexOf(`JSON.parse('[{"id":"AcousticProperties","kind":"concrete"`);
write('cv2_blob1.json', jsonParseAfter("JSON.parse('", "'", cls));
const arrBefore = (m) => ev(literalAt(s.lastIndexOf('=[{', s.indexOf(m)) + 1));
write('cv2_repos.json', arrBefore('{id:"x3d-blender-io",name:"x3d-blender-io"'));
write('cv2_insights.json', arrBefore('{id:"splat-rosetta"'));
const m = s.indexOf('mp={Core:"');
write('cv2_compnotes.json', ev(literalAt(m + 3)));
console.log('ok', outDir);
