# X3D Coverage Atlas

A field survey of how much of X3D 4.0/4.1 (267 concrete nodes) each engine and format in the X3D stack carries,
rebuilt from the source repositories whenever you run it. One self-contained page: `docs/index.html`.

| Lane | What | Source (read live unless noted) |
|---|---|---|
| **A** Blender | x3d-blender-io import (Node Board) + export round trip | [hagopjay/x3d-blender-io](https://github.com/hagopjay/x3d-blender-io) `tools/node_board_measured.json`, loom `x3d.export/receipts/compare.json` |
| **C** Babylon.js | x3d.loom Babylon bridge | [hagopjay/x3d.loom](https://github.com/hagopjay/x3d.loom) `x3d.threejs/bridge/NODES.json` + `x3d.webgpu/bridge/receipts/` |
| **D** three.js | x3d.loom three.js bridge | same `NODES.json`, `x3d.threejs/bridge/receipts/` |
| **E** x3d.wgpu | Rust/WebGPU renderer, the loader's own `static_support()` (static claim, not render-verified) | [hagopjay/x3d.wgpu](https://github.com/hagopjay/x3d.wgpu) `crates/x3d-scene/src/support.rs` + module lists |
| **F** OpenUSD | X3D→USD mapping + usdconf receipts | [hagopjay/x3d.nVidia](https://github.com/hagopjay/x3d.nVidia) `spec/mapping.json`, `receipts/usdconf-*.json` |
| **G** glTF 2.0 core | static map, **authored** | `authored/gltf_core.json` |
| **H** KHR extensions | KHR_interactivity map (loom) + **authored** extension map | loom `x3d.export/cases/khr-interactivity-map.json` |
| **I** IFC | producer lane: X3D nodes the ifc2x3d v2 converter emits | local `~/Projects/x3d/loom/projects/ifc-x3d-studio/ifc2x3d_v2.py` (not under git; last read kept in `data/ifc_emitted.json`), [x3d.onto IFC bridge](https://github.com/hagopjay/x3d.onto/tree/claude/project-thread-3mgt8g/tools/loom_ifc_bridge_v1) |
| J Castle · K Unity · L x3d_mcp | extra lanes | **snapshot** from the 2026-12-06 Constellation v2 bundle |

B (X_ITE) and X3DOM are left out on purpose.

## Refresh (manual)

```bash
python3 tools/atlas.py all          # fetch every source at its branch head, regrade, rebuild docs/index.html
git diff --stat data/ CHANGES.md    # see what moved
git add -A && git commit -m "Atlas refresh $(date +%F)"
```

`refresh` pins every file it reads to the commit it read it at, so every evidence link in the page points at that
commit and never drifts. It appends one point to `data/history.jsonl` and one section to `CHANGES.md` (which nodes
changed grade in which lane). If one source fails, that lane keeps its previous data and the page shows a warning.
`python3 tools/atlas.py refresh --offline` re-runs from `.cache/` without the network. Standard library only; `gh`
is used when present (higher GitHub rate limit).

## Grades

4 full · 3 partial / approximate · 2 carried or parsed only · 1 known gap or stated lost · 0 none · blank = not surveyed.
Each lane's status → grade table is in `atlas.config.json` (and shown on the Sources tab). Change it there, re-run.

## Derived heuristics (computed on every refresh, `tools/atlas.py derive()` / `insights()`)

- **Use-weighted score**: each node weighted by its element count in the 1,451-scene corpus
  (`tools/node_board_frequency.json` in x3d-blender-io). Predicts "will a real scene load" better than the raw score.
- **Consensus**: how many core lanes carry a node at grade 3+. **Orphans**: at most one. **Contested**: the four
  engines (A, C, D, E) span 3+ grade steps.
- **Priority / quick wins**: `log10(1 + uses) × (lanes already carrying it / core lanes)` for each lane where the node
  is at grade ≤ 1: popular nodes that another lane already proves can be done.
- **Profile completion**: share of each ISO profile (Interchange, Interactive, Immersive, CAD, Medical, Full) a lane
  carries at 3+, with the missing nodes.
- **Agreement**: Jaccard index between lanes' covered sets. **Round trip**: X3D → engine → X3D survival in three.js,
  Babylon and Blender.
- Every finding is computed, not written by a model; the bundle's authored field notes are shown separately.

## Layout

```
atlas.config.json        repos, lanes, grade maps
tools/atlas.py           refresh + build (one adapter function per lane)
tools/extract_bundle.mjs one-off: pull data out of the Constellation v2 bundle
tools/seed_baseline.py   one-off: write baseline/ from that data
baseline/                frozen 2026-12-06 classes, layout, snapshot lanes, authored insight cards, repo cards
authored/                hand-written maps (glTF core + extensions, IFC entities, watchlist), labelled as authored
data/atlas.json          the generated atlas (committed, so git diff shows what changed)
data/history.jsonl       one line per refresh
CHANGES.md               human-readable change log, newest first
web/                     page source (index.html, style.css, app.js); no build tools
docs/index.html          the built page (GitHub Pages ready)
```

## Adding a lane

Add the repo to `repos` and the lane to `lanes` in `atlas.config.json`, write `lane_<id>(ctx)` in `tools/atlas.py`
returning `{node: cell(...)}` plus its sources, and register it in `ADAPTERS`. The watchlist on the Sources tab lists
candidates (PhysX `mapping.ts` and the MuJoCo bridge are the closest to ready).

## x3d.wgpu port check

Lane E re-evaluates `static_support()` in Python. The function body's hash is pinned in `atlas.config.json`
(`logic_sha`); if upstream changes the function, the page shows a warning until the port is checked and the hash updated.
