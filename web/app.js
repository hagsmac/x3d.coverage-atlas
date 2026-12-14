// X3D Coverage Atlas — view layer. All data comes from the inlined #atlas-data JSON written by tools/atlas.py.
// Every string from data is escaped before it joins markup; links are emitted only for https:// URLs.
'use strict';
const A = JSON.parse(document.getElementById('atlas-data').textContent);
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const link = (label, url, cls = '') => /^https:\/\//.test(url || '') ? `<a class="${cls}" href="${esc(url)}" target="_blank" rel="noopener">${esc(label)}</a>` : `<span class="${cls}">${esc(label)}</span>`;
const fmt = (n) => (n ?? 0).toLocaleString('en-US');
const pct = (x) => `${Math.round((x || 0) * 100)}%`;

const LANES = A.lanes;
const LANE = Object.fromEntries(LANES.map((l) => [l.id, l]));
const CORE = LANES.filter((l) => l.core && !l.producer).map((l) => l.id);
const NODES = A.classes.filter((c) => c.kind === 'node');
const CLASS = Object.fromEntries(A.classes.map((c) => [c.id, c]));
const GRADE_LABEL = ['none', 'gap / lost', 'carried / parsed', 'partial / approx', 'full'];
const state = {
  tab: location.hash.slice(1).split('/')[0] || 'overview',
  on: new Set(LANES.filter((l) => l.core).map((l) => l.id)),
  q: '', colorBy: 'consensus', mxFilter: 'all', mxSort: 'comp', mxFam: '', cmpA: 'three', cmpB: 'wgpu',
};
const cellOf = (lid, n) => (A.cells[lid] || {})[n] || { s: null, g: null };
const gcls = (g) => (g === null || g === undefined ? 'gn' : 'g' + g);
const sources = (lid) => A.sources.filter((s) => s.lane === lid);
const modeBadge = (l) => {
  const m = l.mode || '';
  const k = m.startsWith('live') ? 'live' : m === 'snapshot' ? 'snapshot' : 'authored';
  return `<span class="badge ${k}">${esc(m)}</span>`;
};
const srcFoot = (lid) => sources(lid).map((s) => {
  const commit = s.commit_url ? link(s.short, s.commit_url) : esc(s.short || '');
  const repo = s.url ? link(s.repo, s.url) : esc(s.repo);
  const files = (s.files || []).slice(0, 4).map((f) => link(f.path.split('/').pop() || f.path, f.url)).join(' · ');
  return `<div class="fn">${repo} @ ${commit} ${esc(s.date || '')}${files ? ' — ' + files : ''}</div>`;
}).join('');

// ───────── header ─────────
const TABS = [['overview', 'Overview'], ['constellation', 'Constellation'], ['matrix', 'Matrix'], ['components', 'Components'],
  ['compare', 'Compare'], ['insights', 'Insights'], ['changes', 'Changes'], ['sources', 'Sources']];
function header() {
  $('#stamp').innerHTML = `${NODES.length} concrete nodes · ${LANES.length} lanes · refreshed ${esc(A.generated.slice(0, 16).replace('T', ' '))} UTC`;
  $('#tabs').innerHTML = TABS.map(([k, v]) => `<button data-t="${k}" class="${state.tab === k ? 'on' : ''}">${v}</button>`).join('');
  $('#lanebar').innerHTML = LANES.map((l) => `<span class="chip ${state.on.has(l.id) ? '' : 'off'} ${l.core ? '' : 'extra'}" data-l="${l.id}" title="${esc(l.sub)}"><span class="L">${esc(l.letter)}</span>${esc(l.name)}</span>`).join('') +
    `<span class="fn hint">B (X_ITE) and X3DOM omitted by design · click a lane to show / hide it</span>`;
  $('#foot').innerHTML = `Data: <code>data/atlas.json</code> (schema ${esc(A.schema)}). Refresh with <code>python3 tools/atlas.py all</code>. ` +
    `Grades: 4 full · 3 partial / approximate · 2 carried or parsed only · 1 known gap or stated lost · 0 none · hatched = not surveyed. ` +
    `Corpus frequency: ${fmt(A.freqSource.files)} scenes, ${link('node_board_frequency.json', A.freqSource.url)}.`;
}
document.addEventListener('click', (e) => {
  const t = e.target.closest('[data-t]'); if (t) { go(t.dataset.t); return; }
  const l = e.target.closest('[data-l]');
  if (l) { state.on.has(l.dataset.l) ? state.on.delete(l.dataset.l) : state.on.add(l.dataset.l); header(); render(); return; }
  const n = e.target.closest('[data-n]'); if (n) { inspect(n.dataset.n); return; }
  if (e.target.closest('.close')) $('#inspector').hidden = true;
});
function go(tab) { state.tab = tab; location.hash = tab; header(); render(); window.scrollTo(0, 0); }
$('#q').addEventListener('input', (e) => { state.q = e.target.value.trim().toLowerCase(); if (state.tab !== 'matrix' && state.tab !== 'constellation') state.tab = 'matrix'; header(); render(); });
$('#q').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { const m = NODES.find((c) => c.id.toLowerCase() === state.q) || NODES.find((c) => c.id.toLowerCase().includes(state.q)); if (m) inspect(m.id); }
});
document.addEventListener('keydown', (e) => {
  if (e.key === '/' && document.activeElement !== $('#q')) { e.preventDefault(); $('#q').focus(); }
  if (e.key === 'Escape') $('#inspector').hidden = true;
});
const shown = () => LANES.filter((l) => state.on.has(l.id));

// ───────── small charts ─────────
function stackBar(counts, known, total) {
  const seg = [4, 3, 2, 1, 0].map((g) => `<i class="g${g}" style="width:${(100 * (counts[g] || 0)) / total}%" title="${GRADE_LABEL[g]}: ${counts[g] || 0}"></i>`).join('');
  const nn = total - known;
  return `<div class="stack">${seg}${nn ? `<i class="gn" style="width:${(100 * nn) / total}%" title="not surveyed: ${nn}"></i>` : ''}</div>`;
}
function spark(lid, w = 120, h = 26) {
  const pts = A.history.map((p) => p.lanes[lid]).map((v, i) => [i, v ? v.covered : null]).filter((p) => p[1] !== null);
  if (pts.length < 2) return `<div class="fn">history starts this run</div>`;
  const max = Math.max(...pts.map((p) => p[1]), 1), n = A.history.length - 1 || 1;
  const xy = pts.map(([i, v]) => `${(i / n) * (w - 4) + 2},${h - 3 - (v / max) * (h - 6)}`);
  const last = pts[pts.length - 1][1], first = pts[0][1];
  return `<svg class="spark" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-label="covered nodes over time"><polyline points="${xy.join(' ')}" fill="none" stroke="var(--acc)" stroke-width="1.5"/>` +
    `${xy.map((p) => `<circle cx="${p.split(',')[0]}" cy="${p.split(',')[1]}" r="1.8" fill="var(--acc)"/>`).join('')}</svg>` +
    `<span class="fn">${first} → ${last} covered over ${A.history.length} points (${esc(A.history[0].date)} … ${esc(A.history[A.history.length - 1].date)})</span>`;
}

// ───────── views ─────────
const V = {};
V.overview = () => {
  const cards = shown().map((l) => {
    const s = A.summary[l.id];
    const warn = sources(l.id).filter((x) => x.warning).map((x) => `<div class="warn">⚠ ${esc(x.warning)}</div>`).join('');
    const main = l.producer
      ? `<div class="big">${s.covered}<small> X3D node types emitted</small></div>`
      : `<div class="big">${s.covered}<small> / ${s.known} at grade 3+</small></div>`;
    return `<div class="card"><h3><span class="letter">${esc(l.letter)}</span>${esc(l.name)} ${modeBadge(l)}</h3>
      <div class="muted" style="font-size:11.5px">${esc(l.sub)}</div>${main}
      ${stackBar(s.counts, s.known, NODES.length)}
      <div class="row muted" style="font-size:11.5px"><span>graded ${pct(s.score)}</span><span>use-weighted ${pct(s.wscore)}</span><span>4.1 nodes ${s.new41}</span></div>
      ${spark(l.id)}${warn}<div style="margin-top:6px">${srcFoot(l.id)}</div></div>`;
  }).join('');
  const profs = ['Interchange', 'Interactive', 'Immersive', 'CADInterchange', 'MedicalInterchange', 'Full'];
  const ptab = `<div class="tbl"><table class="heat"><tr><th>Lane</th>${profs.map((p) => `<th>${p}</th>`).join('')}</tr>` +
    shown().filter((l) => !l.producer).map((l) => `<tr><td><b>${esc(l.letter)}</b> ${esc(l.name)}</td>${profs.map((p) => {
      const x = A.summary[l.id].profiles[p]; const r = x.n ? x.ok / x.n : 0;
      return `<td class="h ${gcls(Math.min(4, Math.floor(r * 4.999)))}" title="missing: ${esc(x.missing.join(', '))}">${x.ok}/${x.n}</td>`;
    }).join('')}</tr>`).join('') + `</table></div>`;
  const top = A.insights.filter((i) => i.grade !== 'warning').slice(0, 6).map(insCard).join('');
  return `<div class="grid cards">${cards}</div>
    <h2>Profile completion <span class="muted">nodes at grade 3+ / nodes the ISO profile requires (hover for what is missing)</span></h2>${ptab}
    <h2>Findings <span class="muted">computed from the data on every refresh</span></h2><div class="grid cards">${top}</div>`;
};

function insCard(i) {
  const nodes = (i.nodes || []).map((n) => `<span class="tag" data-n="${esc(n)}">${esc(n)}</span>`).join('');
  return `<div class="card ins ${i.grade === 'warning' ? 'warning' : ''}"><div class="cat">${esc(i.cat)} · ${esc(i.grade)}</div><h4>${esc(i.title)}</h4><p>${esc(i.text)}</p><div class="tags">${nodes}</div></div>`;
}

V.constellation = () => {
  const opts = [['consensus', 'Consensus (lanes at 3+)'], ['coverage', 'Mean grade'], ['freq', 'Corpus frequency'], ...LANES.map((l) => [l.id, `${l.letter} ${l.name}`])];
  setTimeout(drawConstellation, 0);
  return `<div class="toolbar"><label class="muted">Colour by</label><select id="colorBy">${opts.map(([k, v]) => `<option value="${k}" ${state.colorBy === k ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select>
    <span class="legend">${[0, 1, 2, 3, 4].map((g) => `<span><i class="g${g}"></i>${GRADE_LABEL[g]}</span>`).join('')}</span>
    <span class="fn">Layout: v1 ontology-constellation positions. Small dots are abstract types; lines are inheritance. Scroll to zoom, drag to pan, click a star.</span></div>
    <svg id="constellation" role="img" aria-label="X3D class constellation"></svg>`;
};
function nodeColour(n) {
  const p = A.per[n];
  if (!p) return 'var(--faint)';
  if (state.colorBy === 'consensus') return `var(--g${Math.min(4, Math.round((p.consensus / CORE.length) * 4))})`;
  if (state.colorBy === 'coverage') return `var(--g${Math.min(4, Math.round(p.cov * 4))})`;
  if (state.colorBy === 'freq') return `var(--g${Math.min(4, Math.round(Math.log10(1 + p.freq)))})`;
  const g = cellOf(state.colorBy, n).g; return g === null ? 'var(--line)' : `var(--g${g})`;
}
function drawConstellation() {
  const svg = $('#constellation'); if (!svg) return;
  $('#colorBy').onchange = (e) => { state.colorBy = e.target.value; drawConstellation(); };
  const pts = A.classes.filter((c) => c.x !== null && c.x !== undefined);
  const xs = pts.map((c) => c.x), ys = pts.map((c) => c.y);
  const minX = Math.min(...xs) - 40, minY = Math.min(...ys) - 40, W = Math.max(...xs) - minX + 40, H = Math.max(...ys) - minY + 40;
  let vb = svg._vb || [minX, minY, W, H];
  const k = Math.max(W, H) / 700; // dot and label size in layout units, so the default view reads at any extent
  const q = state.q;
  const edges = pts.flatMap((c) => (c.par || []).filter((p) => CLASS[p] && CLASS[p].x !== undefined).map((p) => `M${c.x},${c.y}L${CLASS[p].x},${CLASS[p].y}`)).join('');
  const dots = pts.map((c) => {
    const isNode = c.kind === 'node';
    const f = isNode ? (A.per[c.id]?.freq || 0) : 0;
    const r = k * (isNode ? 2.2 + Math.min(6, Math.log10(1 + f) * 1.3) : 1.4);
    const hit = q && c.id.toLowerCase().includes(q);
    return `<circle data-n="${esc(c.id)}" cx="${c.x}" cy="${c.y}" r="${r}" fill="${isNode ? nodeColour(c.id) : 'var(--faint)'}" class="${hit ? 'hl' : ''}"><title>${esc(c.id)}</title></circle>` +
      (isNode && (f > 300 || hit) ? `<text x="${c.x + r + k}" y="${c.y + 3 * k}" style="font-size:${(8 * k).toFixed(1)}px">${esc(c.id)}</text>` : '');
  }).join('');
  svg.setAttribute('viewBox', vb.join(' '));
  svg.innerHTML = `<path class="edge" style="stroke-width:${(0.5 * k).toFixed(2)}" d="${edges}"/>${dots}`;
  svg.onwheel = (e) => {
    e.preventDefault(); const k = e.deltaY > 0 ? 1.15 : 0.87; const r = svg.getBoundingClientRect();
    const mx = vb[0] + ((e.clientX - r.left) / r.width) * vb[2], my = vb[1] + ((e.clientY - r.top) / r.height) * vb[3];
    vb = [mx - (mx - vb[0]) * k, my - (my - vb[1]) * k, vb[2] * k, vb[3] * k]; svg._vb = vb; svg.setAttribute('viewBox', vb.join(' '));
  };
  let drag = null;
  svg.onpointerdown = (e) => { if (e.target.tagName !== 'circle') drag = [e.clientX, e.clientY, vb.slice()]; };
  svg.onpointermove = (e) => {
    if (!drag) return; const r = svg.getBoundingClientRect();
    vb = [drag[2][0] - ((e.clientX - drag[0]) / r.width) * vb[2], drag[2][1] - ((e.clientY - drag[1]) / r.height) * vb[3], vb[2], vb[3]];
    svg._vb = vb; svg.setAttribute('viewBox', vb.join(' '));
  };
  svg.onpointerup = svg.onpointerleave = () => { drag = null; };
}

V.matrix = () => {
  const L = shown();
  const fams = [...new Set(NODES.map((c) => c.fam))];
  const filters = [['all', 'All'], ['orphan', 'Orphans'], ['contested', 'Contested'], ['new41', 'New in 4.1'], ['gaps', 'Gaps in a shown lane'], ['used', 'Used in corpus']];
  let rows = NODES.filter((c) => {
    if (state.q && !c.id.toLowerCase().includes(state.q) && !c.comp.toLowerCase().includes(state.q)) return false;
    if (state.mxFam && c.fam !== state.mxFam) return false;
    const p = A.per[c.id];
    switch (state.mxFilter) {
      case 'orphan': return p.orphan;
      case 'contested': return p.contested;
      case 'new41': return c.new41;
      case 'gaps': return L.some((l) => (cellOf(l.id, c.id).g ?? 9) <= 1);
      case 'used': return p.freq > 0;
      default: return true;
    }
  });
  const sorters = {
    comp: (a, b) => a.comp.localeCompare(b.comp) || a.id.localeCompare(b.id),
    name: (a, b) => a.id.localeCompare(b.id),
    freq: (a, b) => A.per[b.id].freq - A.per[a.id].freq,
    cov: (a, b) => A.per[b.id].cov - A.per[a.id].cov,
    priority: (a, b) => A.per[b.id].priority - A.per[a.id].priority,
  };
  rows.sort(sorters[state.mxSort]);
  let lastComp = null;
  const body = rows.map((c) => {
    const p = A.per[c.id];
    const head = state.mxSort === 'comp' && c.comp !== lastComp ? `<tr class="comp"><td colspan="${L.length + 4}">${esc(c.comp)} <span class="fn">${esc(c.fam)}</span></td></tr>` : '';
    lastComp = c.comp;
    const cells = L.map((l) => {
      const x = cellOf(l.id, c.id);
      return `<td class="c ${gcls(x.g)}" data-n="${esc(c.id)}" title="${esc(l.letter + ' ' + l.name)}: ${esc(x.s ?? 'not surveyed')}${x.n ? ' — ' + esc(x.n) : ''}">${esc(abbr(x.s))}</td>`;
    }).join('');
    return `${head}<tr><td class="n" data-n="${esc(c.id)}">${esc(c.id)}${c.new41 ? ' <span class="badge">4.1</span>' : ''}</td>${cells}<td class="num">${fmt(p.freq)}</td><td class="num">${p.consensus}/${CORE.length}</td><td class="num">${pct(p.cov)}</td></tr>`;
  }).join('');
  return `<div class="toolbar">
      ${filters.map(([k, v]) => `<button data-mf="${k}" class="${state.mxFilter === k ? 'on' : ''}">${v}</button>`).join('')}
      <select id="mxFam"><option value="">All families</option>${fams.map((f) => `<option ${state.mxFam === f ? 'selected' : ''}>${esc(f)}</option>`).join('')}</select>
      <select id="mxSort">${[['comp', 'By component'], ['name', 'A–Z'], ['freq', 'Most used'], ['cov', 'Best covered'], ['priority', 'Priority (demand × peer coverage)']].map(([k, v]) => `<option value="${k}" ${state.mxSort === k ? 'selected' : ''}>${v}</option>`).join('')}</select>
      <span class="muted">${rows.length} nodes</span>
      <span class="legend">${[4, 3, 2, 1, 0].map((g) => `<span><i class="g${g}"></i>${g}</span>`).join('')}<span><i class="gn"></i>n/s</span></span></div>
    <div class="tbl" style="max-height:calc(100vh - 220px)"><table class="mx"><tr><th>Node</th>${L.map((l) => `<th title="${esc(l.sub)}">${esc(l.letter)} ${esc(l.name)}</th>`).join('')}<th>Uses</th><th>Lanes 3+</th><th>Mean</th></tr>${body}</table></div>`;
};
function abbr(s) {
  if (s === null || s === undefined) return '·';
  const m = { 'reader-checked': 'rd✓', 'not emitted': '—', 'out of Phase 1': 'out', 'measured-fail': 'fail', approximated: 'approx', approximate: 'approx', conditional: 'cond', 'built+val': 'b+val', structural: 'struct', unmapped: '—', specified: 'spec', 'parse-only': 'parse' };
  return m[s] || (s.length > 8 ? s.slice(0, 7) + '…' : s);
}
document.addEventListener('click', (e) => { const b = e.target.closest('[data-mf]'); if (b) { state.mxFilter = b.dataset.mf; render(); } });
document.addEventListener('change', (e) => {
  if (e.target.id === 'mxFam') { state.mxFam = e.target.value; render(); }
  if (e.target.id === 'mxSort') { state.mxSort = e.target.value; render(); }
  if (e.target.id === 'cmpA') { state.cmpA = e.target.value; render(); }
  if (e.target.id === 'cmpB') { state.cmpB = e.target.value; render(); }
});

V.components = () => {
  const L = shown();
  const comps = Object.keys(A.heat).sort((a, b) => A.heat[b].freq - A.heat[a].freq);
  const rows = comps.map((c) => `<tr><td><b>${esc(c)}</b><div class="fn">${A.heat[c].n} nodes · ${fmt(A.heat[c].freq)} uses</div></td>${L.map((l) => {
    const v = A.heat[c][l.id];
    return v === null || v === undefined ? '<td class="h gn">·</td>' : `<td class="h ${gcls(Math.min(4, Math.round(v * 4)))}">${pct(v)}</td>`;
  }).join('')}<td class="fn" style="max-width:360px">${esc(A.compNotes[c] || '')}</td></tr>`).join('');
  return `<p class="muted">Mean grade per component and lane, sorted by how much real scenes use the component. Notes are the bundle's authored component notes.</p>
    <div class="tbl"><table class="heat"><tr><th>Component</th>${L.map((l) => `<th>${esc(l.letter)} ${esc(l.name)}</th>`).join('')}<th>Notes</th></tr>${rows}</table></div>`;
};

V.compare = () => {
  const a = state.cmpA, b = state.cmpB;
  const ok = (l, n) => (cellOf(l, n).g ?? -1) >= 3;
  const both = [], onlyA = [], onlyB = [], neither = [];
  for (const c of NODES) { const x = ok(a, c.id), y = ok(b, c.id); (x && y ? both : x ? onlyA : y ? onlyB : neither).push(c.id); }
  const byFreq = (l) => l.sort((p, q) => A.per[q].freq - A.per[p].freq);
  const lst = (l) => `<div class="tags list">${byFreq(l).map((n) => `<span class="tag" data-n="${esc(n)}">${esc(n)}</span>`).join('')}</div>`;
  const sel = (id, v) => `<select id="${id}">${LANES.map((l) => `<option value="${l.id}" ${v === l.id ? 'selected' : ''}>${esc(l.letter)} ${esc(l.name)}</option>`).join('')}</select>`;
  const J = A.jaccard;
  const L = shown();
  const jt = `<div class="tbl"><table class="heat"><tr><th></th>${L.map((l) => `<th>${esc(l.letter)}</th>`).join('')}</tr>${L.map((r) => `<tr><td><b>${esc(r.letter)}</b> ${esc(r.name)}</td>${L.map((c) => `<td class="h ${gcls(Math.min(4, Math.round(J[r.id][c.id] * 4)))}">${J[r.id][c.id].toFixed(2)}</td>`).join('')}</tr>`).join('')}</table></div>`;
  return `<div class="toolbar">${sel('cmpA', a)}<span class="muted">vs</span>${sel('cmpB', b)}<span class="fn">"Covered" = grade 3 or 4. Lists are sorted by corpus use.</span></div>
    <div class="venn"><div class="card"><div class="big">${both.length}</div>both</div><div class="card"><div class="big">${onlyA.length}</div>only ${esc(LANE[a].name)}</div><div class="card"><div class="big">${onlyB.length}</div>only ${esc(LANE[b].name)}</div><div class="card"><div class="big">${neither.length}</div>neither</div></div>
    <div class="two" style="margin-top:12px"><div class="card"><h3>Only ${esc(LANE[a].name)}</h3>${lst(onlyA)}</div><div class="card"><h3>Only ${esc(LANE[b].name)}</h3>${lst(onlyB)}</div></div>
    <div class="card" style="margin-top:12px"><h3>Neither</h3>${lst(neither)}</div>
    <h2>Agreement between all lanes <span class="muted">Jaccard index of covered node sets</span></h2>${jt}`;
};

V.insights = () => {
  const derived = A.insights.map(insCard).join('');
  const authored = A.authoredInsights.map((i) => {
    const repos = (i.repos || []).map((r) => { const c = A.repoCards.find((x) => x.id === r || x.name === r); return c && c.url ? link(r, c.url) : esc(r); }).join(' · ');
    return `<div class="card ins"><div class="cat">${esc(i.tag)} · grade ${esc(i.grade)} · authored</div><h4>${esc(i.title)}</h4><p>${esc(i.summary)}</p>
      ${i.evidence ? `<p class="muted" style="font-size:12px">${esc(i.evidence)}</p>` : ''}${i.implication ? `<p style="font-size:12px"><b>So:</b> ${esc(i.implication)}</p>` : ''}<div class="fn">${repos}</div></div>`;
  }).join('');
  return `<h2>Computed findings <span class="muted">deterministic, regenerated on every refresh</span></h2><div class="grid cards">${derived}</div>
    <h2>Field notes <span class="muted">authored insight cards carried over from the Constellation v2 bundle (2026-12-06)</span></h2><div class="grid cards">${authored}</div>`;
};

V.changes = () => {
  const H = A.history, L = shown().filter((l) => !l.producer);
  const w = 760, h = 240, pad = 34;
  const max = NODES.length;
  const xs = (i) => pad + (i / Math.max(1, H.length - 1)) * (w - pad * 2);
  const ys = (v) => h - pad + 6 - (v / max) * (h - pad - 10);
  const palette = ['#8fd3ff', '#7fd18b', '#f0b35a', '#e06c5f', '#c792ea', '#4fa59b', '#ffcb6b', '#82aaff', '#f78c6c', '#a6accd', '#c3e88d'];
  const lines = L.map((l, k) => {
    const pts = H.map((p, i) => (p.lanes[l.id] ? `${xs(i)},${ys(p.lanes[l.id].covered)}` : null)).filter(Boolean);
    return pts.length ? `<polyline points="${pts.join(' ')}" fill="none" stroke="${palette[k % palette.length]}" stroke-width="2"/><text x="${w - pad + 4}" y="${pts[pts.length - 1].split(',')[1]}" fill="${palette[k % palette.length]}" font-size="10">${esc(l.letter)}</text>` : '';
  }).join('');
  const axis = H.map((p, i) => `<text x="${xs(i)}" y="${h - 8}" fill="var(--mute)" font-size="9" text-anchor="middle">${esc(p.date.slice(5))}</text>`).join('');
  const grid = [0, 0.25, 0.5, 0.75, 1].map((f) => `<line x1="${pad}" x2="${w - pad}" y1="${ys(max * f)}" y2="${ys(max * f)}" stroke="var(--line)"/><text x="4" y="${ys(max * f) + 3}" fill="var(--faint)" font-size="9">${Math.round(max * f)}</text>`).join('');
  const by = {};
  for (const c of A.changes) (by[c.lane] = by[c.lane] || []).push(c);
  const chg = Object.entries(by).map(([lid, cs]) => {
    const up = cs.filter((c) => (c.to ?? 0) > (c.from ?? 0)), dn = cs.filter((c) => (c.to ?? 0) < (c.from ?? 0));
    const t = (arr, cls) => arr.map((c) => `<span class="tag ${cls}" data-n="${esc(c.node)}" title="${esc(c.from_s)} → ${esc(c.to_s)}">${esc(c.node)}</span>`).join('');
    return `<div class="card"><h3><span class="letter">${esc(LANE[lid].letter)}</span>${esc(LANE[lid].name)} <span class="chg-up">▲${up.length}</span> <span class="chg-dn">▼${dn.length}</span></h3><div class="tags list">${t(up, 'chg-up')}${t(dn, 'chg-dn')}</div></div>`;
  }).join('');
  return `<h2>Covered nodes per lane over time <span class="muted">one point per refresh; the first point is the 2026-12-06 bundle</span></h2>
    <div class="card"><svg viewBox="0 0 ${w} ${h}" width="100%" style="max-width:${w}px">${grid}${lines}${axis}</svg></div>
    <h2>Grade changes in the latest refresh <span class="muted">${A.changes.length} cells changed · full log in CHANGES.md</span></h2>
    <div class="grid cards">${chg || '<p class="muted">No grade changed.</p>'}</div>`;
};

V.sources = () => {
  const srows = A.sources.map((s) => `<tr><td><b>${esc(LANE[s.lane].letter)}</b> ${esc(LANE[s.lane].name)}</td><td>${s.url ? link(s.repo, s.url) : esc(s.repo)}</td>
      <td>${esc(s.branch || '')}</td><td>${s.commit_url ? link(s.short, s.commit_url) : esc(s.short || '')}</td><td>${esc(s.date || '')}</td>
      <td class="fn">${(s.files || []).map((f) => link(f.path, f.url)).join('<br>')}</td><td class="warn">${esc(s.warning || '')}</td></tr>`).join('');
  const repos = A.repoCards.map((r) => `<div class="card"><h3>${r.url ? link(r.name, r.url) : esc(r.name)}</h3><div class="muted" style="font-size:11.5px">${esc(r.role)}</div>
      <p style="font-size:12px;margin:6px 0">${esc(r.nodeCoverageSummary || '')}</p><div class="fn">${esc(r.locLabel || '')} · ${esc(r.testLabel || '')}${r.prUrl ? ' · ' + link(r.pr, r.prUrl) : ''} · as of ${esc(r.commit)} ${esc(r.date)}</div>
      ${r.gapOrCaveat ? `<div class="warn">${esc(r.gapOrCaveat)}</div>` : ''}</div>`).join('');
  const ifc = A.ifc.entities.map(([e, x, s]) => `<tr><td><code>${esc(e)}</code></td><td>${esc(x)}</td><td>${esc(s)}</td></tr>`).join('');
  const ext = Object.entries(A.gltfExt).map(([k, v]) => `<tr><td>${link(k, v.url)}</td><td>${esc(v.state)}</td></tr>`).join('');
  const watch = A.watchlist.items.map((w) => `<div class="card"><h3>${w.url ? link(w.name, w.url) : esc(w.name)} <span class="badge">${esc(w.state)}</span></h3><p style="font-size:12px;margin:4px 0">${esc(w.why)}</p></div>`).join('');
  return `<h2>Where every lane comes from <span class="muted">each fetched file is pinned to the commit it was read at</span></h2>
    <div class="tbl"><table><tr><th>Lane</th><th>Repo</th><th>Branch</th><th>Commit</th><th>Date</th><th>Files</th><th>Notes</th></tr>${srows}</table></div>
    <h2>Grading rules <span class="muted">from atlas.config.json</span></h2>
    <div class="tbl"><table><tr><th>Lane</th><th>Status → grade</th></tr>${LANES.map((l) => `<tr><td><b>${esc(l.letter)}</b> ${esc(l.name)}</td><td class="fn">${Object.entries(l.grades).map(([k, v]) => `${esc(k)} → ${v ?? 'n/s'}`).join(' · ')}</td></tr>`).join('')}</table></div>
    <h2>IFC → X3D <span class="muted">${esc(A.ifc.about)}</span></h2>
    <div class="tbl"><table><tr><th>IFC</th><th>X3D</th><th>Fidelity</th></tr>${ifc}</table></div>
    <div class="card" style="margin-top:10px"><b>Known IFC gaps</b><ul>${A.ifc.gaps.map((g) => `<li>${esc(g)}</li>`).join('')}</ul><div class="fn">${A.ifc.sources.map((s) => (s.url ? link(s.label, s.url) : esc(s.label + ': ' + s.path))).join(' · ')}</div></div>
    <h2>glTF extensions referenced</h2><div class="tbl"><table><tr><th>Extension</th><th>State</th></tr>${ext}</table></div>
    <h2>Other formats on the watchlist <span class="muted">not yet lanes; promote one by adding an adapter</span></h2><div class="grid cards">${watch}</div>
    <h2>Repositories in the X3D stack</h2><div class="grid cards">${repos}</div>
    <h2>How to refresh</h2><pre>cd x3d.coverage-atlas
python3 tools/atlas.py all        # fetch sources at their branch heads, regrade, rebuild docs/index.html
git diff --stat data/ CHANGES.md   # review what moved
git commit -am "Atlas refresh $(date +%F)"</pre>
    <p class="fn">${esc(A.omitted)}</p>`;
};

// ───────── inspector ─────────
function inspect(n) {
  const c = CLASS[n]; if (!c) return;
  const p = A.per[n] || {};
  const rows = LANES.map((l) => {
    const x = cellOf(l.id, n);
    const ev = (x.ev || []).map(([lab, url]) => link(lab, url)).join(' · ');
    const extra = [x.rt ? `round trip: ${x.rt}` : '', x.w ? `written: ${x.w}` : '', x.built ? `built: ${x.built}` : '', x.loss ? `losses: ${x.loss}` : '', x.authored ? 'authored' : ''].filter(Boolean).join(' · ');
    return `<div class="lanerow"><span class="L">${esc(l.letter)}</span><div><b>${esc(l.name)}</b> <span class="pill ${gcls(x.g)}">${esc(x.s ?? 'not surveyed')}${x.g !== null && x.g !== undefined ? ' · ' + x.g : ''}</span>
      ${x.n ? `<div style="font-size:12px;margin-top:3px">${esc(x.n)}</div>` : ''}${extra ? `<div class="muted" style="font-size:11px">${esc(extra)}</div>` : ''}${ev ? `<div class="fn">${ev}</div>` : ''}</div></div>`;
  }).join('');
  const notes = A.authoredInsights.filter((i) => (i.summary + i.evidence + i.title).includes(n)).map((i) => `<li>${esc(i.title)}</li>`).join('');
  const insts = A.insights.filter((i) => (i.nodes || []).includes(n)).map((i) => `<li>${esc(i.cat)}: ${esc(i.title)}</li>`).join('');
  const el = $('#inspector');
  el.innerHTML = `<button class="close" aria-label="Close">×</button><h2>${esc(n)}</h2>
    <div class="muted">${esc(c.comp)} · ${esc(c.fam)} · level ${esc(c.lvl)}${c.new41 ? ' · new in 4.1' : ''} · containerField <code>${esc(c.cf)}</code></div>
    <div class="fn">${link('X3D tooltip', 'https://www.web3d.org/x3d/content/X3dTooltips.html#' + encodeURIComponent(n))} · ${link('X3D 4.0 spec search', 'https://www.web3d.org/specifications/X3Dv4/ISO-IEC19775-1v4-IS/Part01/nodeIndex.html')}</div>
    <div class="kv"><b>Corpus use</b><span>${fmt(p.freq)} elements in ${fmt(p.files)} files</span><b>Lanes at 3+</b><span>${p.consensus} of ${CORE.length} core</span>
    <b>Mean grade</b><span>${pct(p.cov)}</span><b>Round trip</b><span>${p.rtKnown ? `${p.rtSurvive}/${p.rtKnown} engines survive` : 'not run'}</span>
    <b>Priority</b><span>${p.priority ?? 0} ${p.weak && p.weak.length ? '(weak in ' + p.weak.map((w) => LANE[w].letter).join(', ') + ')' : ''}</span>
    <b>Profiles</b><span>${esc((c.profiles || []).join(', ') || '—')}</span><b>Parents</b><span>${(c.par || []).map((x) => `<span class="tag" data-n="${esc(x)}">${esc(x)}</span>`).join(' ')}</span></div>
    ${rows}${insts ? `<h3 style="margin-top:14px">In findings</h3><ul>${insts}</ul>` : ''}${notes ? `<h3>In field notes</h3><ul>${notes}</ul>` : ''}`;
  el.hidden = false;
}

function render() {
  $('#view').innerHTML = (V[state.tab] || V.overview)();
}
header();
render();
