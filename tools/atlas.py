#!/usr/bin/env python3
"""X3D coverage atlas: refresh the data from the source repos, then build the page.

    python3 tools/atlas.py refresh     # fetch every source at its branch head, regrade, write data/ + CHANGES.md
    python3 tools/atlas.py build       # inline data/atlas.json into docs/index.html (one self-contained file)
    python3 tools/atlas.py all         # both
    python3 tools/atlas.py refresh --offline   # reuse .cache/ only (no network)

Standard library only. GitHub access uses `gh` when it is installed and signed in (higher rate limit),
otherwise anonymous HTTPS. Every fetched file is pinned to the commit it was read at, and every
evidence link in the atlas points at that commit, so links never drift.
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE = ROOT / '.cache'
DATA = ROOT / 'data'
CFG = json.loads((ROOT / 'atlas.config.json').read_text())
OFFLINE = False


# ───────────────────────── fetching ─────────────────────────

def _gh(args):
    if not shutil.which('gh'):
        return None
    try:
        return subprocess.run(['gh', 'api', *args], capture_output=True, text=True, timeout=60, check=True).stdout
    except Exception:
        return None


def _http(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'x3d-coverage-atlas'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def api(path):
    out = _gh([path])
    if out is None:
        out = _http('https://api.github.com/' + path).decode()
    return json.loads(out)


class Repo:
    """One source repository, resolved to a commit for this run."""

    def __init__(self, key):
        c = CFG['repos'][key]
        self.key, self.name, self.branch = key, c['repo'], c['branch']
        self.url = 'https://github.com/' + self.name
        meta = CACHE / 'heads' / (key + '.json')
        if OFFLINE:
            h = json.loads(meta.read_text())
        else:
            j = api(f'repos/{self.name}/commits/{self.branch}')
            h = {'sha': j['sha'], 'date': j['commit']['committer']['date'][:10],
                 'msg': j['commit']['message'].split('\n')[0][:120]}
            meta.parent.mkdir(parents=True, exist_ok=True)
            meta.write_text(json.dumps(h))
        self.sha, self.date, self.msg = h['sha'], h['date'], h['msg']
        self.short = self.sha[:7]
        self._tree = None

    def blob(self, path):
        return f'{self.url}/blob/{self.short}/{path}'

    def treeurl(self, path=''):
        return f'{self.url}/tree/{self.short}/{path}'.rstrip('/')

    def raw(self, path):
        p = CACHE / self.key / self.sha / path
        if not p.exists():
            if OFFLINE:
                raise FileNotFoundError(p)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(_http(f'https://raw.githubusercontent.com/{self.name}/{self.sha}/{path}'))
        return p.read_text(encoding='utf-8')

    def json(self, path):
        return json.loads(self.raw(path))

    def tree(self):
        if self._tree is None:
            p = CACHE / self.key / self.sha / '.tree.json'
            if not p.exists():
                j = api(f'repos/{self.name}/git/trees/{self.sha}?recursive=1')
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(json.dumps([t['path'] for t in j['tree']]))
            self._tree = set(json.loads(p.read_text()))
        return self._tree

    def source(self, files):
        return {'repo': self.name, 'url': self.url, 'branch': self.branch, 'sha': self.sha, 'short': self.short,
                'date': self.date, 'msg': self.msg,
                'commit_url': f'{self.url}/commit/{self.sha}',
                'files': [{'path': f, 'url': self.blob(f)} for f in files]}


# ───────────────────────── helpers ─────────────────────────

def lane_cfg(lid):
    return next(l for l in CFG['lanes'] if l['id'] == lid)


def grade(lid, status):
    if status is None:
        return None
    return lane_cfg(lid)['grades'].get(status, 0)


def cell(lid, status, note='', ev=None, **extra):
    c = {'s': status, 'g': grade(lid, status)}
    if note:
        c['n'] = note
    if ev:
        c['ev'] = ev
    c.update({k: v for k, v in extra.items() if v not in (None, '', [], {})})
    return c


def concrete_nodes():
    return [c['id'] for c in json.loads((ROOT / 'baseline/classes.json').read_text()) if c['kind'] == 'node']


# ───────────────────────── adapters (one per lane) ─────────────────────────

def lane_blender(ctx):
    r, loom = ctx['repo']('blender'), ctx['repo']('loom')
    board = r.json('tools/node_board_measured.json')['nodes']
    cmp_ = loom.json('x3d.export/receipts/compare.json')['nodes']
    out = {}
    for n, v in board.items():
        ev = [['node board', r.blob('docs/NODE_BOARD.md')]]
        labels = []
        for f in (v.get('written_by') or [])[:4]:
            if ':' in f or '/' not in f:   # e.g. 'behaviour_graph:TimeSensor' is a writer label, not a file
                labels.append(f)
            else:
                ev.append([f.split('/')[-1], r.blob(f)])
        note = '; '.join(x for x in [v.get('read_evidence', ''), ('written by ' + ', '.join(labels)) if labels else ''] if x)
        out[n] = cell('blender', v.get('read'), note, ev,
                      w=v.get('written'), rt=(cmp_.get(n) or {}).get('blender'))
    files = ['tools/node_board_measured.json', 'tools/node_board_frequency.json']
    return out, [r.source(files), loom.source(['x3d.export/receipts/compare.json'])]


def _loom_nodes(ctx):
    loom = ctx['repo']('loom')
    return loom, loom.json('x3d.threejs/bridge/NODES.json')['nodes'], loom.json('x3d.export/receipts/compare.json')['nodes']


def lane_three(ctx):
    loom, nodes, cmp_ = _loom_nodes(ctx)
    tree = loom.tree()
    out = {}
    for n, v in nodes.items():
        ev = [['NODES.json', loom.blob('x3d.threejs/bridge/NODES.json')]]
        rec = 'x3d.threejs/bridge/' + (v.get('receipt') or f'receipts/{n}.json')
        if rec in tree:
            ev.append(['receipt', loom.blob(rec)])
        out[n] = cell('three', v.get('three'), 'needs a body module' if v.get('needs_body') else '', ev,
                      rt=(cmp_.get(n) or {}).get('three'))
    return out, [loom.source(['x3d.threejs/bridge/NODES.json', 'x3d.export/receipts/compare.json'])]


def lane_babylon(ctx):
    loom, nodes, cmp_ = _loom_nodes(ctx)
    tree = loom.tree()
    out = {}
    for n, v in nodes.items():
        ev = [['NODES.json', loom.blob('x3d.threejs/bridge/NODES.json')]]
        rec = f'x3d.webgpu/bridge/receipts/{n}.json'
        if rec in tree:
            ev.append(['receipt', loom.blob(rec)])
        out[n] = cell('babylon', v.get('babylon'), '', ev, rt=(cmp_.get(n) or {}).get('babylon'))
    return out, [loom.source(['x3d.threejs/bridge/NODES.json', 'x3d.webgpu/bridge/receipts/'])]


ENGINES = ['blender', 'babylon', 'three', 'wgpu']  # renderers / DCC, as opposed to formats
WGPU_MODULES = ['picking', 'dis/mod', 'follow', 'nurbs', 'hanim', 'geo', 'volume', 'texture3d', 'sound', 'physics']


def lane_wgpu(ctx):
    """Re-evaluates x3d_scene::support::static_support() from its source.

    The constant lists are parsed; the decision order below is a port of the function body. If the body's
    hash changes upstream the lane carries a warning until the port is checked and logic_sha is updated."""
    r = ctx['repo']('wgpu')
    base = 'crates/x3d-scene/src/'
    texts = {'support': r.raw(base + 'support.rs')}
    for m in WGPU_MODULES:
        try:
            texts[m] = r.raw(base + m + '.rs')
        except Exception:
            texts[m] = ''
    consts, where = {}, {}
    pat = re.compile(r'(?:pub(?:\([^)]*\))?\s+)?const\s+([A-Z0-9_]+)\s*:\s*&\[&str\]\s*=\s*&\[(.*?)\];', re.S)
    for mod, t in texts.items():
        for m in pat.finditer(t):
            names = re.findall(r'"([^"]+)"', m.group(2))
            consts[m.group(1)] = names
            for nm in names:
                ln = t[:t.find('"' + nm + '"', m.start())].count('\n') + 1
                where.setdefault(nm, (mod, ln))
    body = texts['support'][texts['support'].find('pub fn static_support'):texts['support'].find('#[cfg(test)]')]
    logic = hashlib.sha256(body.encode()).hexdigest()[:12]
    want = lane_cfg('wgpu').get('logic_sha')
    warn = '' if (not want or want == logic) else (
        f'static_support() changed upstream (body hash {logic}, atlas port checked against {want}); review tools/atlas.py lane_wgpu')
    C = lambda k: consts.get(k, [])

    def support(n):
        if (n in C('CONDITIONAL') or n in C('PICK_SENSORS') or n in ('GeoTouchSensor', 'GeoProximitySensor')
                or (n in C('DIS_NODES') and n != 'EspduTransform')):
            return 'conditional'
        if (n in C('DRAWN') or n in C('FOLLOWERS') or n in C('NURBS_NODES') or n in C('HANIM_NODES')
                or (n in C('GEO_NODES') and n not in ('GeoMetadata', 'GeoOrigin')) or n in C('VOLUME_NODES')
                or n in C('TEXTURE3D_NODES') or n in ('PickableGroup', 'EspduTransform') or n in C('SOUND_NODES')
                or n in C('PHYSICS_NODES') or n in ('CADAssembly', 'CADLayer', 'CADPart', 'CADFace')):
            return 'drawn'
        if n in C('APPROXIMATED'):
            return 'approximated'
        if n in C('SILENT') or n.startswith('Metadata') or n in ('GeoMetadata', 'GeoOrigin'):
            return 'silent'
        return 'skipped'

    out = {}
    for n in ctx['nodes']:
        s = support(n)
        ev = [['support.rs', r.blob(base + 'support.rs')]]
        if n in where:
            mod, ln = where[n]
            f = base + ('support' if mod == 'support' else mod) + '.rs'
            ev = [[f.split('/')[-1] + f':{ln}', r.blob(f) + f'#L{ln}']]
        out[n] = cell('wgpu', s, '', ev)
    files = [base + 'support.rs'] + [base + m + '.rs' for m in WGPU_MODULES]
    src = r.source(files)
    src['logic_sha'] = logic
    if warn:
        src['warning'] = warn
    return out, [src]


def lane_usd(ctx):
    r = ctx['repo']('nvidia')
    mp = r.json('spec/mapping.json')
    recs = sorted(p for p in r.tree() if re.match(r'receipts/usdconf-[^/]+\.json$', p))
    covered = {}
    for p in recs:  # later receipts win
        for case in r.json(p).get('cases', []):
            for n in case.get('covers', []):
                covered[n] = (case['status'], case['id'], p)
    out = {}
    for row in mp['rows']:
        n = row['x3d']
        st = row.get('status')
        ev = [['mapping.json', r.blob('spec/mapping.json')], ['X3D-USD-MAPPING.md', r.blob('docs/X3D-USD-MAPPING.md')]]
        if not st:
            if n in covered:
                cs, cid, p = covered[n]
                st = 'measured' if cs == 'pass' else ('lost' if cs == 'lost' else 'measured-fail')
                ev.append([cid, r.blob(p)])
            else:
                st = 'specified'
        out[n] = cell('usd', st, re.sub(r'`', '', row.get('usd', '')), ev, lane=row.get('lane'))
    for n in ctx['nodes']:
        out.setdefault(n, cell('usd', 'unmapped'))
    return out, [r.source(['spec/mapping.json', 'docs/X3D-USD-MAPPING.md'] + recs)]


def _authored_gltf():
    return json.loads((ROOT / 'authored/gltf_core.json').read_text())


def lane_gltf(ctx):
    a = _authored_gltf()
    out = {}
    for n in ctx['nodes']:
        row = a['rows'].get(n)
        if not row:
            out[n] = cell('gltf', 'none', '', authored=True)
            continue
        ev = [['glTF 2.0 spec', a['spec']]]
        if len(row) > 2 and row[2] in a['extensions']:
            ev.append([row[2], a['extensions'][row[2]]['url']])
        out[n] = cell('gltf', row[0], row[1], ev, authored=True)
    return out, [{'repo': 'authored/gltf_core.json', 'url': '', 'files': [{'path': 'authored/gltf_core.json', 'url': ''}],
                  'date': '2026-12-14', 'short': 'authored'}]


def lane_khr(ctx):
    loom = ctx['repo']('loom')
    path = 'x3d.export/cases/khr-interactivity-map.json'
    m = loom.json(path)['nodes']
    a = _authored_gltf()
    out = {}
    for n, v in m.items():
        ev = [['khr-interactivity-map', loom.blob(path)]]
        out[n] = cell('khr', v['status'], v.get('how', ''), ev, built=v.get('built'), loss=v.get('losses'),
                      ext='KHR_interactivity')
    for n, row in a['rows'].items():
        if len(row) > 2 and row[0] == 'ext':
            e = a['extensions'][row[2]]
            st = 'ratified' if e['state'] == 'ratified' else ('draft' if e['state'] == 'draft' else 'vendor')
            c = cell('khr', st, f'{row[2]}: {row[1]}', [[row[2], e['url']]], ext=row[2], authored=True)
            if n not in out or (c['g'] or 0) > (out[n]['g'] or 0):
                out[n] = c
    for n in ctx['nodes']:
        out.setdefault(n, cell('khr', 'none', '', authored=True))
    return out, [loom.source([path]), {'repo': 'authored/gltf_core.json (extensions)', 'url': '', 'short': 'authored',
                                       'date': '2026-12-14', 'files': []}]


def lane_ifc(ctx):
    p = pathlib.Path(os.path.expanduser(CFG['ifc_local']))
    snap = DATA / 'ifc_emitted.json'   # committed copy, so the lane survives on machines without the local file
    if p.exists():
        names = sorted(set(re.findall(r'x3d\.([A-Z][A-Za-z0-9]+)\(', p.read_text())) | (
            {'Inline'} if '<Inline' in p.read_text() or 'x3d.Inline(' in p.read_text() else set()))
        names = [n for n in names if n not in ('Scene', 'X3D', 'head', 'component', 'meta', 'unit')]
        snap.write_text(json.dumps({'file': str(p).replace(os.path.expanduser('~'), '~'),
                                    'sha256': hashlib.sha256(p.read_bytes()).hexdigest()[:16],
                                    'read': dt.date.today().isoformat(), 'nodes': names}, indent=1))
    info = json.loads(snap.read_text()) if snap.exists() else {'nodes': [], 'read': None}
    onto = ctx['repo']('onto')
    ev = [['bridge contracts', onto.treeurl('tools/loom_ifc_bridge_v1')]]
    out = {n: cell('ifc', 'emitted' if n in info['nodes'] else 'not emitted', '', ev if n in info['nodes'] else None)
           for n in ctx['nodes']}
    src = onto.source(['tools/loom_ifc_bridge_v1/bridge/contracts.py', 'tools/loom_ifc_bridge_v1/witnesses/geometry.py'])
    local = {'repo': 'ifc2x3d v2 (local file, not under git)', 'url': '', 'short': info.get('sha256', '')[:7] or 'missing',
             'date': info.get('read'), 'files': [{'path': info.get('file', CFG['ifc_local']), 'url': ''}]}
    if not p.exists():
        local['warning'] = 'local converter not found; using the committed node list in data/ifc_emitted.json'
    return out, [local, src]


def _snapshot_lane(lid, key=None):
    snap = json.loads((ROOT / 'baseline/snapshot-2026-12-06.json').read_text())['lanes']
    vals = snap.get(key or lid, {})
    detail = snap.get('mcp_detail', {}) if lid == 'mcp' else {}

    def go(ctx):
        out = {}
        for n in ctx['nodes']:
            s = norm(vals.get(n))
            d = detail.get(n)
            note = ('validators: ' + ', '.join(d['val'])) if d and d.get('val') else ''
            out[n] = cell(lid, s, note) if s is not None else {'s': None, 'g': None}
        repo = lane_cfg(lid).get('repo')
        src = {'repo': CFG['repos'][repo]['repo'] if repo else 'bundle snapshot', 'short': 'snapshot', 'date': '2026-12-06',
               'url': ('https://github.com/' + CFG['repos'][repo]['repo']) if repo else '',
               'files': [{'path': 'baseline/snapshot-2026-12-06.json', 'url': ''}],
               'warning': 'snapshot from the 2026-12-06 bundle; no live adapter yet'}
        return out, [src]
    return go


ADAPTERS = {'blender': lane_blender, 'babylon': lane_babylon, 'three': lane_three, 'wgpu': lane_wgpu,
            'usd': lane_usd, 'gltf': lane_gltf, 'khr': lane_khr, 'ifc': lane_ifc,
            'castle': _snapshot_lane('castle'), 'unity': _snapshot_lane('unity'), 'mcp': _snapshot_lane('mcp')}


# ───────────────────────── derived heuristics ─────────────────────────

def profiles_of(cls, meta):
    out = []
    for p in meta['profiles']:
        lv = p['levels'].get(cls['comp'])
        if lv is not None and cls.get('lvl') is not None and lv >= cls['lvl']:
            out.append(p['name'])
    return out


def derive(atlas):
    lanes = [l for l in CFG['lanes']]
    core = [l['id'] for l in lanes if l['core'] and not l.get('producer')]
    cells = atlas['cells']
    freq = atlas['freq']
    nodes = [c for c in atlas['classes'] if c['kind'] == 'node']
    per = {}
    for c in nodes:
        n = c['id']
        gs = {lid: (cells[lid].get(n) or {}).get('g') for lid in core}
        have = [g for g in gs.values() if g is not None]
        eng = [gs[l] for l in ENGINES if gs.get(l) is not None]
        cov = sum(have) / (4 * len(have)) if have else 0
        f = (freq.get(n) or {}).get('e', 0)
        strong = [lid for lid, g in gs.items() if g is not None and g >= 3]
        weak = [lid for lid, g in gs.items() if g is not None and g <= 1]
        rt = [(cells[l].get(n) or {}).get('rt') for l in ('three', 'babylon', 'blender')]
        per[n] = {
            'cov': round(cov, 3),
            'consensus': len(strong),
            'spread': (max(have) - min(have)) if have else 0,
            'freq': f, 'files': (freq.get(n) or {}).get('f', 0),
            'orphan': len(strong) <= 1,
            'contested': len(eng) >= 2 and (max(eng) - min(eng)) >= 3,
            'rtSurvive': sum(1 for x in rt if x in ('written', 'equivalent')),
            'rtKnown': sum(1 for x in rt if x),
            # demand-weighted urgency of filling this node in its weak lanes
            'priority': round(math.log10(1 + f) * (len(strong) / max(1, len(core))) * (1 if weak else 0), 3),
            'weak': weak,
        }
    # lane summaries
    summ = {}
    tot_f = sum(max(1, p['freq']) for p in per.values())
    for l in lanes:
        lid = l['id']
        gs = [(n, (cells[lid].get(n) or {}).get('g')) for n in per]
        known = [(n, g) for n, g in gs if g is not None]
        counts = {str(k): sum(1 for _, g in known if g == k) for k in range(5)}
        score = sum(g for _, g in known) / (4 * len(known)) if known else 0
        w = sum(g / 4 * max(1, per[n]['freq']) for n, g in known) / tot_f if known else 0
        prof = {}
        for pname in ('Interchange', 'Interactive', 'Immersive', 'CADInterchange', 'MedicalInterchange', 'Full'):
            inp = [c['id'] for c in nodes if pname in c['profiles']]
            ok = [n for n in inp if ((cells[lid].get(n) or {}).get('g') or 0) >= 3]
            prof[pname] = {'n': len(inp), 'ok': len(ok), 'missing': sorted(set(inp) - set(ok), key=lambda x: -per[x]['freq'])[:12]}
        new41 = [c['id'] for c in nodes if c['new41']]
        summ[lid] = {'score': round(score, 4), 'wscore': round(w, 4), 'counts': counts, 'known': len(known),
                     'covered': sum(1 for _, g in known if g >= 3), 'profiles': prof,
                     'new41': sum(1 for n in new41 if ((cells[lid].get(n) or {}).get('g') or 0) >= 3),
                     'quickwins': sorted([n for n in per if lid in per[n]['weak']],
                                         key=lambda n: (-per[n]['priority'], -per[n]['freq']))[:10]}
    # pairwise agreement (Jaccard of covered sets)
    sets = {l['id']: {n for n in per if ((cells[l['id']].get(n) or {}).get('g') or 0) >= 3} for l in lanes}
    jac = {a: {b: round(len(sets[a] & sets[b]) / max(1, len(sets[a] | sets[b])), 3) for b in sets} for a in sets}
    # component heat
    comps = sorted({c['comp'] for c in nodes})
    heat = {}
    for comp in comps:
        ns = [c['id'] for c in nodes if c['comp'] == comp]
        heat[comp] = {'n': len(ns), 'freq': sum(per[n]['freq'] for n in ns)}
        for l in lanes:
            g = [(cells[l['id']].get(n) or {}).get('g') for n in ns]
            g = [x for x in g if x is not None]
            heat[comp][l['id']] = round(sum(g) / (4 * len(g)), 3) if g else None
    return per, summ, jac, heat


def insights(atlas, prev):
    """Deterministic findings. Every sentence is computed from the data; nothing is generated by a model."""
    per, summ, lanes = atlas['per'], atlas['summary'], {l['id']: l for l in CFG['lanes']}
    core = [l['id'] for l in CFG['lanes'] if l['core'] and not l.get('producer')]
    out = []

    def add(cat, title, text, nodes=(), grade='derived'):
        out.append({'cat': cat, 'title': title, 'text': text, 'nodes': list(nodes)[:16], 'grade': grade})

    rank = sorted(core, key=lambda l: -summ[l]['score'])
    add('Leaderboard', 'Who covers the most of X3D',
        '; '.join(f"{lanes[l]['letter']} {lanes[l]['name']} {summ[l]['covered']}/{summ[l]['known']} nodes at grade 3+ "
                  f"({summ[l]['score']*100:.0f} % graded, {summ[l]['wscore']*100:.0f} % weighted by real-scene use)" for l in rank) + '.' +
        (' x3d.wgpu grades are the loader\'s own static claim (static_support()), not render-verified: '
         'read them as "the loader knows this node", and see the bundle\'s render oracle for pixels.' if 'wgpu' in rank else ''))
    gap = sorted(core, key=lambda l: -(summ[l]['wscore'] - summ[l]['score']))
    l0 = gap[0]
    add('Demand', 'Coverage where scenes actually live',
        f"Weighting each node by how often it appears in the 1,451-scene corpus moves {lanes[l0]['name']} from "
        f"{summ[l0]['score']*100:.0f} % to {summ[l0]['wscore']*100:.0f} %: the nodes it lacks are rare ones. "
        "The weighted score is the better predictor of 'will my scene load'.")
    orph = sorted([n for n, p in per.items() if p['orphan']], key=lambda n: -per[n]['freq'])
    add('Orphans', f'{len(orph)} nodes at most one lane handles well',
        'At most one core lane reaches grade 3 on these. The most used ones come first; they are the shared blind spot of the whole stack.', orph)
    uni = sorted([n for n, p in per.items() if p['consensus'] >= len(core) - 1], key=lambda n: -per[n]['freq'])
    add('Consensus', f'{len(uni)} nodes nearly every lane carries',
        f'At grade 3+ in at least {len(core) - 1} of {len(core)} core lanes: the portable core of X3D across engines and formats.', uni)
    con = sorted([n for n, p in per.items() if p['contested']], key=lambda n: -per[n]['freq'])
    add('Contested', f'{len(con)} nodes where the engines disagree sharply',
        'Among Blender, Babylon, three.js and x3d.wgpu the grades span 3+ steps (one full, another a gap or none). '
        'Good candidates for cross-engine render oracles.', con)
    for l in ['blender', 'babylon', 'three', 'wgpu', 'usd']:
        qw = summ[l]['quickwins'][:6]
        if qw:
            add('Quick wins', f"{lanes[l]['letter']} {lanes[l]['name']}: next nodes to implement",
                'Ranked by corpus frequency times how many other lanes already carry them (a reference exists). ' +
                ', '.join(f"{n} ({per[n]['freq']:,} uses, {per[n]['consensus']} lanes)" for n in qw) + '.', qw)
    jac = atlas['jaccard']
    pairs = sorted(((a, b, jac[a][b]) for i, a in enumerate(core) for b in core[i + 1:]), key=lambda x: -x[2])
    a, b, j = pairs[0]
    z, y, k = pairs[-1]
    add('Similarity', 'Which lanes look alike',
        f"{lanes[a]['name']} and {lanes[b]['name']} cover the most similar node sets (Jaccard {j:.2f}); "
        f"{lanes[z]['name']} and {lanes[y]['name']} the least ({k:.2f}). Similar lanes can share fixtures and receipts.")
    heat = atlas['heat']
    desert = sorted([c for c in heat if all((heat[c].get(l) or 0) < 0.25 for l in core)], key=lambda c: -heat[c]['freq'])
    if desert:
        add('Deserts', f'{len(desert)} components no core lane passes 25 % in', ', '.join(desert) + '.')
    for pname in ('Interchange', 'Interactive', 'Immersive'):
        done = [lanes[l]['name'] for l in core if summ[l]['profiles'][pname]['ok'] == summ[l]['profiles'][pname]['n']]
        best = max(core, key=lambda l: summ[l]['profiles'][pname]['ok'])
        miss = summ[best]['profiles'][pname]['missing']
        add('Profiles', f'{pname} profile',
            (f"Complete in: {', '.join(done)}. " if done else 'No lane completes it yet. ') +
            f"Closest: {lanes[best]['name']} ({summ[best]['profiles'][pname]['ok']}/{summ[best]['profiles'][pname]['n']})" +
            (f", missing {', '.join(miss[:6])}." if miss else '.'), miss)
    rt_all = sorted([n for n, p in per.items() if p['rtKnown'] == 3 and p['rtSurvive'] == 3], key=lambda n: -per[n]['freq'])
    rt_none = sorted([n for n, p in per.items() if p['rtKnown'] == 3 and p['rtSurvive'] == 0], key=lambda n: -per[n]['freq'])
    add('Round trip', 'X3D -> engine -> X3D survival',
        f"{len(rt_all)} nodes survive the export round trip in all three of three.js, Babylon and Blender; "
        f"{len(rt_none)} survive in none (lost or not held).", rt_none)
    new41 = [c['id'] for c in atlas['classes'] if c['kind'] == 'node' and c['new41']]
    add('X3D 4.1', f'{len(new41)} nodes new in 4.1',
        '; '.join(f"{lanes[l]['name']} {summ[l]['new41']}" for l in core) + ' carry them at grade 3+.', new41)
    if prev:
        moves = []
        for l in core:
            d = summ[l]['covered'] - prev['summary'].get(l, {}).get('covered', summ[l]['covered'])
            if d:
                moves.append(f"{lanes[l]['name']} {d:+d}")
        add('Movement', 'Since the previous refresh',
            ('Covered-node change: ' + ', '.join(moves) + '.') if moves else 'No lane changed its covered count.')
    for s in atlas['sources']:
        if s.get('warning'):
            add('Freshness', f"Check: {s['repo']}", s['warning'], grade='warning')
    return out


# ───────────────────────── refresh ─────────────────────────

def snapshot_summary(classes):
    """History point 0: the 2026-12-06 bundle graded with today's grade maps."""
    snap = json.loads((ROOT / 'baseline/snapshot-2026-12-06.json').read_text())['lanes']
    nodes = [c['id'] for c in classes if c['kind'] == 'node']
    lanes = {}
    for l in CFG['lanes']:
        v = snap.get(l['id'])
        if not v:
            continue
        v = {n: norm(s) for n, s in v.items()}
        gs = [grade(l['id'], v.get(n)) for n in nodes if v.get(n) is not None]
        gs = [g for g in gs if g is not None]
        if gs:
            lanes[l['id']] = {'score': round(sum(gs) / (4 * len(gs)), 4), 'covered': sum(1 for g in gs if g >= 3),
                              'known': len(gs)}
    cells = {}
    for l in CFG['lanes']:
        v = snap.get(l['id'], {})
        cells[l['id']] = {n: {'s': norm(v.get(n)), 'g': grade(l['id'], norm(v.get(n)))} for n in nodes}
    return {'date': '2026-12-06', 'run': 'bundle snapshot', 'lanes': lanes}, cells


def norm(s):
    return s.replace('_', ' ') if isinstance(s, str) else s


def refresh():
    meta = json.loads((ROOT / 'baseline/x3d_meta.json').read_text())
    classes = json.loads((ROOT / 'baseline/classes.json').read_text())
    for c in classes:
        c['profiles'] = profiles_of(c, meta)
    nodes = [c['id'] for c in classes if c['kind'] == 'node']
    repos = {}

    def repo(k):
        if k not in repos:
            repos[k] = Repo(k)
            print(f'  {repos[k].name}@{repos[k].branch} -> {repos[k].short} ({repos[k].date})')
        return repos[k]
    ctx = {'repo': repo, 'nodes': nodes}
    cells, sources = {}, []
    for l in CFG['lanes']:
        print('lane', l['letter'], l['name'])
        try:
            out, src = ADAPTERS[l['id']](ctx)
        except Exception as e:  # keep the last good data for this lane rather than failing the whole run
            prev = DATA / 'atlas.json'
            if not prev.exists():
                raise
            print('   ! adapter failed, keeping previous data:', e)
            p = json.loads(prev.read_text())
            out = p['cells'][l['id']]
            src = [dict(s, warning=f'refresh failed ({e.__class__.__name__}: {e}); showing data from {p["generated"][:10]}')
                   for s in p['sources'] if s.get('lane') == l['id']]
        cells[l['id']] = {n: out.get(n) or {'s': None, 'g': None} for n in nodes}
        for s in src:
            s['lane'] = l['id']
            sources.append(s)
    b = repo('blender')
    fr = b.json('tools/node_board_frequency.json')
    freq = {n: {'e': fr['elements'].get(n, 0), 'f': fr['files_with'].get(n, 0)} for n in nodes}
    atlas = {
        'schema': 'x3d.coverage-atlas/1',
        'generated': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
        'lanes': CFG['lanes'], 'omitted': CFG['omitted'],
        'classes': classes, 'meta': {'profiles': meta['profiles'], 'versionStats': meta['versionStats']},
        'cells': cells, 'freq': freq, 'freqSource': {'files': fr.get('files'), 'repositories': fr.get('repositories'),
                                                    'url': b.blob('tools/node_board_frequency.json')},
        'sources': sources,
        'authoredInsights': json.loads((ROOT / 'baseline/insights.json').read_text()),
        'compNotes': json.loads((ROOT / 'baseline/compnotes.json').read_text()),
        'repoCards': json.loads((ROOT / 'baseline/repos.json').read_text()),
        'ifc': json.loads((ROOT / 'authored/ifc.json').read_text()),
        'gltfExt': _authored_gltf()['extensions'],
        'watchlist': json.loads((ROOT / 'authored/watchlist.json').read_text()),
    }
    resolve_repo_cards(atlas['repoCards'])
    per, summ, jac, heat = derive(atlas)
    atlas.update(per=per, summary=summ, jaccard=jac, heat=heat)

    prev_path = DATA / 'atlas.json'
    prev = json.loads(prev_path.read_text()) if prev_path.exists() else None
    atlas['insights'] = insights(atlas, prev)

    # history + changes
    hist_path = DATA / 'history.jsonl'
    hist = [json.loads(x) for x in hist_path.read_text().splitlines()] if hist_path.exists() else []
    if not hist:
        h0, snapcells = snapshot_summary(classes)
        hist.append(h0)
        if prev is None:
            prev = {'cells': snapcells, 'generated': '2026-12-06 (bundle snapshot)', 'summary': h0['lanes']}
    point = {'date': atlas['generated'][:10], 'run': atlas['generated'],
             'sources': {s['repo']: s.get('short') for s in sources},
             'lanes': {l: {'score': summ[l]['score'], 'covered': summ[l]['covered'], 'known': summ[l]['known']} for l in summ}}
    if hist and hist[-1]['date'] == point['date'] and hist[-1].get('run') != 'bundle snapshot':
        hist[-1] = point   # one point per day: a same-day re-run replaces the earlier one
    else:
        hist.append(point)
    atlas['history'] = hist
    changes = diff(prev, atlas) if prev else []
    atlas['changes'] = changes

    DATA.mkdir(exist_ok=True)
    prev_path.write_text(json.dumps(atlas, indent=1, ensure_ascii=False))
    hist_path.write_text('\n'.join(json.dumps(h) for h in hist) + '\n')
    write_changes(atlas, prev, changes)
    print(f'wrote data/atlas.json ({prev_path.stat().st_size // 1024} KB), {len(changes)} grade changes')


def resolve_repo_cards(cards):
    """Give every repo card a GitHub URL: upstream hagopjay first, then the hagsmac fork; cached in .cache."""
    p = CACHE / 'repo_urls.json'
    known = json.loads(p.read_text()) if p.exists() else {}
    for c in cards:
        rid = c['id']
        if rid not in known and not OFFLINE:
            known[rid] = ''
            if rid.startswith('xite'):
                known[rid] = 'https://github.com/create3000/x_ite'
            else:
                for owner in ('hagopjay', 'hagsmac'):
                    try:
                        j = api(f'repos/{owner}/{rid}')
                        known[rid] = j['html_url']
                        break
                    except Exception:
                        pass
        c['url'] = known.get(rid, '')
        if c['url'] and c.get('pr', '') and c['pr'].startswith('PR #'):
            c['prUrl'] = c['url'] + '/pull/' + c['pr'][4:]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(known))


def diff(prev, atlas):
    out = []
    lanes = {l['id']: l for l in CFG['lanes']}
    for lid, cs in atlas['cells'].items():
        pc = prev['cells'].get(lid, {})
        for n, c in cs.items():
            a, b = (pc.get(n) or {}).get('g'), c.get('g')
            if (a or 0) != (b or 0):  # 'not surveyed' -> 'none' is not news
                out.append({'lane': lid, 'letter': lanes[lid]['letter'], 'node': n, 'from': a, 'to': b,
                            'from_s': (pc.get(n) or {}).get('s'), 'to_s': c.get('s')})
    return out


def write_changes(atlas, prev, changes):
    p = ROOT / 'CHANGES.md'
    old = p.read_text() if p.exists() else '# Atlas changes\n\nNewest first. Written by `tools/atlas.py refresh`.\n'
    head, _, rest = old.partition('\n## ')
    lanes = {l['id']: l for l in CFG['lanes']}
    lines = [f"## {atlas['generated'][:16].replace('T', ' ')} UTC (vs {str(prev.get('generated', 'nothing')).replace('T', ' ')[:30] if prev else 'nothing'})", '']
    seen = set()
    for s in atlas['sources']:
        if s.get('sha') and s['repo'] not in seen:
            seen.add(s['repo'])
            lines.append(f"- {s['repo']} [`{s['short']}`]({s['commit_url']}) {s['date']}: {s.get('msg', '')}")
    lines.append('')
    by = {}
    for c in changes:
        by.setdefault(c['lane'], []).append(c)
    if not by:
        lines.append('No grade changed.')
    for lid, cs in by.items():
        up = [c for c in cs if (c['to'] or 0) > (c['from'] or 0)]
        dn = [c for c in cs if (c['to'] or 0) < (c['from'] or 0)]
        lines.append(f"**{lanes[lid]['letter']} {lanes[lid]['name']}**: {len(up)} up, {len(dn)} down, "
                     f"covered {atlas['summary'][lid]['covered']}/{atlas['summary'][lid]['known']}")
        for grp, sign in ((up, '+'), (dn, '-')):
            if grp:
                lines.append(f"  {sign} " + ', '.join(f"{c['node']} ({c['from_s']}→{c['to_s']})" for c in grp[:40]) +
                             (f' … and {len(grp) - 40} more' if len(grp) > 40 else ''))
    p.write_text(head.rstrip() + '\n\n' + '\n'.join(lines) + '\n' + ('\n## ' + rest if rest else ''))


# ───────────────────────── build ─────────────────────────

def build():
    atlas = (DATA / 'atlas.json').read_text()
    page = (ROOT / 'web/index.html').read_text()
    css = (ROOT / 'web/style.css').read_text()
    js = (ROOT / 'web/app.js').read_text()
    data = atlas.replace('<', '\\u003c')
    out = (page.replace('/*__CSS__*/', css)
               .replace('/*__DATA__*/', f'<script type="application/json" id="atlas-data">{data}</script>')
               .replace('/*__JS__*/', js))
    (ROOT / 'docs').mkdir(exist_ok=True)
    (ROOT / 'docs/index.html').write_text(out)
    print(f'wrote docs/index.html ({len(out) // 1024} KB)')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['refresh', 'build', 'all'])
    ap.add_argument('--offline', action='store_true')
    a = ap.parse_args()
    OFFLINE = a.offline
    if a.cmd in ('refresh', 'all'):
        refresh()
    if a.cmd in ('build', 'all'):
        build()
