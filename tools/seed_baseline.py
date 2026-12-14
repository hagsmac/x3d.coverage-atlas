#!/usr/bin/env python3
"""One-off: seed baseline/ from the 'X3D Ontology Constellation v2' bundle (snapshot of 2026-12-04..06).

Kept in the repo so the seed is reproducible:

    node tools/extract_bundle.mjs "constellation-v2.html" /tmp/cv2      # writes the JSON blobs
    python3 tools/seed_baseline.py /tmp/cv2

The bundle supplies three things the live sources do not:
  * the class list with the v1 constellation layout (x, y) and parents,
  * lanes that have no machine-readable live source yet (Castle, Unity, x3d_mcp validator),
  * the first history point (every lane as the bundle graded it), so trends start at the snapshot.
"""
import json
import pathlib
import sys

FAMILY_OF_COMP = {
    'Core': 'Structure', 'Grouping': 'Structure', 'Networking': 'Structure', 'Layering': 'Structure',
    'Layout': 'Structure', 'Navigation': 'Structure', 'Rendering': 'Geometry', 'Geometry3D': 'Geometry',
    'Geometry2D': 'Geometry', 'Text': 'Geometry', 'CADGeometry': 'Geometry', 'NURBS': 'Geometry',
    'GaussianSplats': 'Geometry', 'Shape': 'Appearance', 'Texturing': 'Appearance', 'Texturing3D': 'Appearance',
    'CubeMapTexturing': 'Appearance', 'TextureProjection': 'Appearance', 'Shaders': 'Appearance',
    'Lighting': 'Environment', 'EnvironmentalEffects': 'Environment', 'PointingDeviceSensor': 'Interaction',
    'KeyDeviceSensor': 'Interaction', 'EnvironmentalSensor': 'Interaction', 'Picking': 'Interaction',
    'Time': 'Animation', 'Interpolation': 'Animation', 'Followers': 'Animation', 'EventUtilities': 'Animation',
    'Sound': 'Media', 'ParticleSystems': 'Simulation', 'RigidBodyPhysics': 'Simulation',
    'VolumeRendering': 'Simulation', 'DIS': 'Simulation', 'Geospatial': 'Geospatial & Humanoid',
    'HAnim': 'Geospatial & Humanoid', 'Scripting': 'Logic & Syntax',
}


def main(src):
    src = pathlib.Path(src)
    root = pathlib.Path(__file__).resolve().parent.parent
    out = root / 'baseline'
    classes = json.load(open(src / 'cv2_blob1.json'))
    nodes = json.load(open(src / 'cv2_nodes.json'))

    rows = []
    snap = {k: {} for k in ('blender', 'blender_write', 'babylon', 'three', 'wgpu', 'usd', 'khr',
                            'castle', 'unity', 'mcp')}
    for c in classes:
        kind = {'concrete': 'node', 'abstract-node': 'abstract', 'abstract-object': 'interface'}.get(c['kind'], c['kind'])
        rows.append({
            'id': c['id'], 'kind': kind, 'comp': c['comp'], 'fam': FAMILY_OF_COMP.get(c['comp'], 'Logic & Syntax'),
            'lvl': c.get('lvl'), 'new41': bool(c.get('new41')), 'par': c.get('par', []),
            'cf': c.get('cf', ''), 'x': c.get('x'), 'y': c.get('y'),
        })
        cov = c.get('cov') or {}
        if kind != 'node':
            continue
        n = c['id']
        for lane, key in (('blender', 'blRead'), ('blender_write', 'blWrite'), ('babylon', 'babylon'),
                          ('three', 'three'), ('wgpu', 'wgpu'), ('usd', 'usd'), ('khr', 'khr'),
                          ('castle', 'castle'), ('unity', 'unity'), ('mcp', 'mcp')):
            v = cov.get(key)
            if v is not None:
                snap[lane][n] = v
        u = (nodes.get(n) or {}).get('mcp')
        if u:
            snap['mcp_detail'] = snap.get('mcp_detail', {})
            snap['mcp_detail'][n] = {'val': u.get('valModules', []), 'tools': u.get('toolModules', [])}
    json.dump(rows, open(out / 'classes.json', 'w'), indent=0, separators=(',', ':'))
    json.dump({'about': 'Lane states as graded by the X3D Ontology Constellation v2 bundle '
                        '(sources dated 2026-12-01..06). Frozen: refreshes never rewrite this file.',
               'date': '2026-12-06', 'lanes': snap},
              open(out / 'snapshot-2026-12-06.json', 'w'), indent=0, separators=(',', ':'))
    for name in ('cv2_insights.json', 'cv2_repos.json', 'cv2_compnotes.json'):
        (out / name.replace('cv2_', '')).write_text((src / name).read_text())
    print(len(rows), 'classes;', {k: len(v) for k, v in snap.items()})


if __name__ == '__main__':
    main(sys.argv[1])
