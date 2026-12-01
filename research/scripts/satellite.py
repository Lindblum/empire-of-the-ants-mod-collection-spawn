"""Satellite view of a level: a top-down colour render from the game's own geometry and textures.

- Ground: each Landscape component's weightmaps blend the base colour of its material's paint layers (each layer's
  albedo texture, averaged, times its Albedo Tint), shaded by the heightmap.
- Everything placed on top (StaticMeshComponents and (Foliage)InstancedStaticMeshComponent instances of the level
  and its sublevels) is rasterized from above with its material's base-colour texture at the triangle's UV,
  alpha-tested for masked foliage and lit by a simple sun; per pixel the highest surface wins.
- Ceiling: surfaces more than 1 m above the highest non-flying marker are left out (tree canopies, cave roofs).
- Small meshes are decimated to ~DENSITY triangles per covered pixel (moss and grass are 10k+ triangle LOD0s).

Game assets are exported on demand with tools/exporter into research/satellite/ (cached):
material JSON (whole parent chain), base-colour / opacity textures (png), meshes (--geo glb + JSON), weightmaps.
"""
import glob
import json
import os
import re
import struct
import subprocess
import time

import numpy as np
from PIL import Image

import meshrelief
import terrain

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # research/
PROJ = os.path.dirname(ROOT)
OUT = os.path.join(ROOT, 'satellite')
EXE = os.path.join(PROJ, 'tools', 'exporter', 'bin', 'Release', 'net8.0', 'Exporter.exe')
USMAP = os.path.join(PROJ, 'tools', 'mappings', 'Empire_v3.usmap')
PAKS = os.environ.get('EOTA_PAKS', r'C:/Program Files (x86)/Steam/steamapps/common/Empire of the Ants/Empire/Content/Paks')

SUN = np.array([-0.45, -0.35, 0.82])
SUN /= np.linalg.norm(SUN)
TEXN = 256          # textures are sampled at this resolution
DENSITY = 4         # triangles kept per covered pixel for small meshes
EXPOSURE = 1.7
CEIL_CM = 100       # ceiling above the highest non-flying marker
FLYING = {'Wasp', 'Bumblebee', 'Dragonfly', 'Butterfly', 'Firefly', 'Hornet'}
SKIP = re.compile(r'WorldGridMaterial|EmptyFoliage|Invisible|Collision|Shadow|LightShaft|plane_BG|Background|Sky', re.I)


# ---------- exporter ----------
def game_to_pkg(objpath):
    """/Game/A/B.0 -> Empire/Content/A/B ; /Engine/A/B.0 -> Engine/Content/A/B"""
    p = objpath.split('.')[0]
    return ('Engine/Content/' + p[len('/Engine/'):]) if p.startswith('/Engine/') else ('Empire/Content/' + p[len('/Game/'):])


def out_file(pkg, ext):
    return os.path.join(OUT, *pkg.split('/')) + ext


def json_file(pkg):
    return os.path.join(OUT, 'json', *pkg.split('/')) + '.json'


def export(pkgs, *flags):
    pkgs = sorted(set(pkgs))
    for i in range(0, len(pkgs), 40):
        subprocess.run([EXE, PAKS, OUT, '--usmap', USMAP, *flags, *pkgs[i:i + 40]], capture_output=True)


# ---------- materials ----------
def _load_json(pkg):
    f = json_file(pkg)
    return json.load(open(f, encoding='utf-8')) if os.path.exists(f) else None


def prefetch_materials(objpaths):
    """Export the JSON of these materials and their whole parent chains (batched)."""
    todo, seen = {game_to_pkg(p) for p in objpaths if p}, set()
    while todo:
        export([p for p in todo if not os.path.exists(json_file(p))], '--json-only')
        seen |= todo
        nxt = set()
        for p in todo:
            d = _load_json(p)
            if d:
                par = d[0]['Properties'].get('Parent')
                if par and d[0]['Type'] != 'Material':
                    nxt.add(game_to_pkg(par['ObjectPath']))
        todo = nxt - seen


def resolve(pkg):
    """Effective texture and vector parameters of a material instance (child values override parents)."""
    tex, vec, chain = {}, {}, []
    while pkg:
        d = _load_json(pkg)
        if not d:
            break
        e = d[0]
        p = e['Properties']
        chain.append(pkg)
        for t in p.get('TextureParameterValues', []):
            tex.setdefault(t['ParameterInfo']['Name'], (t.get('ParameterValue') or {}).get('ObjectPath'))
        for t in p.get('VectorParameterValues', []):
            vec.setdefault(t['ParameterInfo']['Name'], t['ParameterValue'])
        par = p.get('Parent')
        pkg = game_to_pkg(par['ObjectPath']) if par and e['Type'] != 'Material' else None
    return tex, vec, chain


def srgb2lin(c):
    c = c / 255
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def lin2srgb(c):
    c = np.clip(c, 0, 1)
    return 255 * np.where(c <= .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055)


def rgb(v):
    return np.array([v[k] for k in 'RGB']) if v else np.ones(3)


_tex = {}


def texture(objpath):
    """(TEXN, TEXN, 4): linear RGB + alpha 0..1, or None."""
    if not objpath:
        return None
    if objpath not in _tex:
        f = out_file(game_to_pkg(objpath), '.png')
        a = None
        if os.path.exists(f):
            a = np.asarray(Image.open(f).convert('RGBA').resize((TEXN, TEXN), Image.BILINEAR), float)
            a = np.dstack([srgb2lin(a[..., :3]), a[..., 3:] / 255])
        _tex[objpath] = a
    return _tex[objpath]


ALBEDO_KEYS = ('Albedo', 'albedo', 'Basecolor', 'BaseColor', 'Base Color', 'D', 'Diffuse', 'Texture')
OPACITY_KEYS = ('Opacity', 'opacity', 'OpacityMap', 'Mask')
_mat = {}


def material(objpath):
    if objpath not in _mat:
        tex, vec, chain = resolve(game_to_pkg(objpath)) if objpath else ({}, {}, [])
        base = chain[-1].split('/')[-1] if chain else ''
        opa = next((tex[k] for k in OPACITY_KEYS if tex.get(k)), None)
        _mat[objpath] = dict(
            alb=next((tex[k] for k in ALBEDO_KEYS if tex.get(k)), None), opa=opa, tint=rgb(vec.get('Albedo Tint')), base=base,
            masked=bool(opa) or bool(re.search(r'foliage|grass|leaf|leaves|moss|alpha|fern', base + (objpath or ''), re.I)))
    return _mat[objpath]


def export_textures(objpaths):
    need = set()
    for m in objpaths:
        mm = material(m)
        for k in ('alb', 'opa'):
            if mm[k] and not os.path.exists(out_file(game_to_pkg(mm[k]), '.png')):
                need.add(game_to_pkg(mm[k]))
    export(need)


# ---------- ground ----------
def layer_colours(mat_objpath):
    """Linear base colour per paint layer (LAYER_0n) of a landscape material."""
    tex, vec, _ = resolve(game_to_pkg(mat_objpath))
    alb = {k: v for k, v in tex.items() if v and k.startswith('Albedo')}
    export_textures_paths = [v for v in alb.values() if not os.path.exists(out_file(game_to_pkg(v), '.png'))]
    export([game_to_pkg(v) for v in export_textures_paths])

    def mean(p):
        t = texture(p)
        return t[..., :3].reshape(-1, 3).mean(0) if t is not None else np.array([.1, .08, .06])
    out = {}
    for n in range(1, 10):
        t = tex.get(f'Albedo LAYER 0{n}')
        if t:
            out[f'LAYER_0{n}'] = mean(t) * rgb(vec.get(f'LAYER 0{n} Albedo Tint'))
    if not out and 'AlbedoBottom' in tex:  # 3-layer material: LAYER_01..03 = bottom / middle / top
        for i, (k, tk) in enumerate((('AlbedoBottom', 'Albedo Tint Bottom'), ('AlbedoMiddle', 'Albedo Tint middle'), ('AlbedoTop', 'Albedo Tint'))):
            if tex.get(k):
                out[f'LAYER_0{i + 1}'] = mean(tex[k]) * rgb(vec.get(tk))
    return out


def ground_colours(sublevel):
    """{landscape name: linear RGB grid aligned with terrain.load()'s height grid}."""
    path = terrain._find_json(sublevel)
    if not path:
        return {}
    rel = os.path.relpath(os.path.dirname(path), os.path.join(terrain.TERRAIN, 'json'))
    wdir = os.path.join(OUT, rel)
    if not glob.glob(os.path.join(wdir, '*.Weightmap_*.png')):
        export([rel.replace('\\', '/') + '/' + sublevel], '--tex-only', 'Weightmap')
    d = json.load(open(path, encoding='utf-8'))
    mats = {e['Name']: (e['Properties'].get('LandscapeMaterial') or {}).get('ObjectPath') for e in d
            if e['Type'] in ('Landscape', 'LandscapeStreamingProxy')}
    prefetch_materials([m for m in mats.values() if m])
    comps = {}
    for e in d:
        if e['Type'] == 'LandscapeComponent':
            comps.setdefault(e['Outer'], []).append(e['Properties'])
    out = {}
    for owner, cs in comps.items():
        cols = layer_colours(mats[owner]) if mats.get(owner) else {}
        fallback = np.mean(list(cols.values()), 0) if cols else np.array([.1, .08, .06])
        q = [(int(c.get('RelativeLocation', {}).get('X', 0)), int(c.get('RelativeLocation', {}).get('Y', 0))) for c in cs]
        csq = cs[0]['ComponentSizeQuads']
        mx, my = min(x for x, _ in q), min(y for _, y in q)
        q = [(x - mx, y - my) for x, y in q]
        grid = np.full((max(y for _, y in q) + csq + 1, max(x for x, _ in q) + csq + 1, 3), np.nan, np.float32)
        for c, (qx, qy) in zip(cs, q):
            texs = []
            for t in c.get('WeightmapTextures', []):
                f = os.path.join(wdir, f"{owner}.{t['ObjectName'].split(chr(39))[1].split('.')[-1]}.png")
                texs.append(np.asarray(Image.open(f).convert('RGBA'), float) / 255 if os.path.exists(f) else None)
            sb, n = c['WeightmapScaleBias'], csq + 1
            acc, wsum = np.zeros((n, n, 3)), np.zeros((n, n, 1))
            for a in c.get('WeightmapLayerAllocations', []):
                li = (a.get('LayerInfo') or {}).get('ObjectName', '')
                key = li.split("'")[1].replace('_LayerInfo', '') if "'" in li else ''
                i = a['WeightmapTextureIndex']
                t = texs[i] if i < len(texs) else None
                if t is None or key not in cols:
                    continue
                ox, oy = int(sb['Z'] * t.shape[1]), int(sb['W'] * t.shape[0])
                w = t[oy:oy + n, ox:ox + n, a['WeightmapTextureChannel']][..., None]
                if w.shape[:2] == (n, n):
                    acc += w * cols[key]
                    wsum += w
            grid[qy:qy + n, qx:qx + n] = np.where(wsum > 0.05, acc / np.maximum(wsum, 1e-6), fallback)
        out[owner] = grid
    return out


def pixel_world(frame, size):
    A, b = terrain.affine(frame)
    u = (np.arange(size) + 0.5) / size
    U, V = np.meshgrid(u, u)
    W = (np.column_stack([U.ravel(), V.ravel()]) - b) @ np.linalg.inv(A).T
    return W[:, 0].reshape(size, size), W[:, 1].reshape(size, size)


def sample_colours(landscapes, grids, frame, size):
    X, Y = pixel_world(frame, size)
    out = np.full((size, size, 3), np.nan, np.float32)
    for ls in sorted(landscapes, key=lambda l: -(l['h'].shape[0] * l['sy'] * l['h'].shape[1] * l['sx'])):
        g = grids.get(ls['name'])
        if g is None:
            continue
        L = (np.stack([X, Y, np.full_like(X, ls['loc'][2])], -1) - ls['loc']) @ ls['R'].T
        ix = np.round((L[..., 0] - ls['x0']) / ls['sx']).astype(int)
        iy = np.round((L[..., 1] - ls['y0']) / ls['sy']).astype(int)
        ok = (ix >= 0) & (iy >= 0) & (ix < g.shape[1]) & (iy < g.shape[0]) & ~np.isnan(terrain._sample(ls, X, Y))
        v = g[np.clip(iy, 0, g.shape[0] - 1), np.clip(ix, 0, g.shape[1] - 1)]
        out = np.where(ok[..., None] & ~np.isnan(v), v, out)
    return out


def hillshade(z, px_cm):
    zf = np.where(np.isnan(z), np.nanmedian(z) if (~np.isnan(z)).any() else 0, z)
    gy, gx = np.gradient(zf, px_cm)
    slope, aspect = np.arctan(np.hypot(gx, gy)), np.arctan2(-gx, gy)
    a, alt = np.radians(315), np.radians(50)
    s = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(a - aspect)
    return np.clip(s / np.sin(alt), 0, 1.6)


# ---------- placed meshes ----------
def _quat(q):
    x, y, z, w = q['X'], q['Y'], q['Z'], q['W']
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]).T


def placed(files):
    """{(mesh objpath, override materials): [4x4 world matrices]} for every static mesh instance in the files."""
    out = {}
    for f in files:
        d = json.load(open(f, encoding='utf-8'))
        by_name = {(e.get('Outer'), e['Name']): e for e in d}

        def world(e, depth=0):
            M = meshrelief.local_matrix(e.get('Properties', {}))
            ap = e.get('Properties', {}).get('AttachParent')
            if ap and depth < 8:
                m = re.search(r"\.([^.:']+)\.([^.:']+)'$", ap['ObjectName'])
                if m and (m.group(1), m.group(2)) in by_name:
                    M = M @ world(by_name[(m.group(1), m.group(2))], depth + 1)
            return M
        for e in d:
            if 'StaticMeshComponent' not in e['Type']:
                continue
            p = e.get('Properties', {})
            sm = p.get('StaticMesh')
            if not sm or p.get('bHiddenInGame') or p.get('bVisible') is False:
                continue
            key = (sm['ObjectPath'], tuple((o or {}).get('ObjectPath') for o in p.get('OverrideMaterials', [])))
            Mc = world(e)
            per = e.get('PerInstanceSMData') or p.get('PerInstanceSMData')
            if per:
                for it in per:
                    td = it['TransformData']
                    s, t = td['Scale3D'], td['Translation']
                    M = np.eye(4)
                    M[:3, :3] = np.diag([s['X'], s['Y'], s['Z']]) @ _quat(td['Rotation'])
                    M[3, :3] = [t['X'], t['Y'], t['Z']]
                    out.setdefault(key, []).append(M @ Mc)
            else:
                out.setdefault(key, []).append(Mc)
    return out


def mesh_slots(mesh_objpath):
    d = _load_json(game_to_pkg(mesh_objpath))
    for e in d or []:
        if e['Type'] == 'StaticMesh':
            return [(m.get('MaterialInterface') or {}).get('ObjectPath') for m in e['Properties'].get('StaticMaterials', [])]
    return []


def load_glb(mesh_objpath):
    """[(tris (n,3,3) UE cm, uv (n,3,2), material name)], one per primitive (section)."""
    f = out_file(game_to_pkg(mesh_objpath), '.glb')
    if not os.path.exists(f):
        return []
    b = open(f, 'rb').read()
    jl = struct.unpack_from('<I', b, 12)[0]
    g = json.loads(b[20:20 + jl])
    bin_off = 20 + jl + 8

    def acc(i, n):
        a = g['accessors'][i]
        v = g['bufferViews'][a['bufferView']]
        off = bin_off + v.get('byteOffset', 0) + a.get('byteOffset', 0)
        ct = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[a['componentType']]
        stride = v.get('byteStride', 0)
        if stride:
            chunk = b[off:off + a['count'] * stride]
            chunk += bytes(a['count'] * stride - len(chunk))  # the last element may be shorter than the stride
            arr = np.frombuffer(chunk, np.uint8).reshape(-1, stride)[:, :n * np.dtype(ct).itemsize].copy().view(ct)
        else:
            arr = np.frombuffer(b, ct, a['count'] * n, off)
        return arr.reshape(-1, n) if n > 1 else arr
    out = []
    for p in g['meshes'][0]['primitives']:
        pos = acc(p['attributes']['POSITION'], 3).astype(np.float32)
        uv = acc(p['attributes']['TEXCOORD_0'], 2).astype(np.float32) if 'TEXCOORD_0' in p['attributes'] else np.zeros((len(pos), 2), np.float32)
        idx = acc(p['indices'], 1).astype(np.int64).reshape(-1, 3) if 'indices' in p else np.arange(len(pos)).reshape(-1, 3)
        name = g['materials'][p['material']]['name'] if 'material' in p and g.get('materials') else None
        out.append((meshrelief.gltf_to_ue(pos[idx]), uv[idx], name))
    return out


# ---------- raster ----------
class Canvas:
    """Top-down z-buffer (cm) + linear RGB, size x size pixels over uv [0,1]^2 of frame."""

    def __init__(self, frame, size, rgb0, z0, ceiling):
        A, b = terrain.affine(frame)
        self.A, self.b, self.size = A * size, b * size, size
        self.z = np.where(np.isnan(z0), -np.inf, z0).ravel().astype(np.float64)
        self.rgb = rgb0.reshape(-1, 3).astype(np.float64).copy()
        self.ceil = ceiling

    def splat(self, w, uv, mat):
        size, A, b0 = self.size, self.A, self.b
        q = w[:, :, :2] @ A.T + b0
        lo, hi = q.min(1), q.max(1)
        keep = (hi[:, 0] >= 0) & (lo[:, 0] < size) & (hi[:, 1] >= 0) & (lo[:, 1] < size) & (w[:, :, 2].min(1) <= self.ceil)
        if not keep.any():
            return
        w, uv, q = w[keep], uv[keep], q[keep]
        n = np.cross(w[:, 1] - w[:, 0], w[:, 2] - w[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        n = np.where(n[:, 2:3] < 0, -n, n)  # two-sided
        shade = 0.42 + 0.9 * np.clip(n @ SUN, 0, 1)
        k = np.clip(np.ceil((q.max(1) - q.min(1)).max(1) * 1.5), 1, 48).astype(int)
        tex, opa = texture(mat['alb']), texture(mat['opa'])
        for kk in np.unique(k):
            sel = k == kk
            t, tu, sh = w[sel], uv[sel], shade[sel]
            if kk == 1:  # sub-pixel triangles: centroid only
                a = bb = np.full((1, 1, 1), 1 / 3)
            else:
                i, j = np.meshgrid(np.arange(kk + 1), np.arange(kk + 1))
                m = (i + j) <= kk
                a, bb = (i[m] / kk)[None, :, None], (j[m] / kk)[None, :, None]
            pts = (t[:, None, 0] * (1 - a - bb) + t[:, None, 1] * a + t[:, None, 2] * bb).reshape(-1, 3)
            puv = (tu[:, None, 0] * (1 - a - bb) + tu[:, None, 1] * a + tu[:, None, 2] * bb).reshape(-1, 2)
            psh = np.repeat(sh, a.shape[1])
            pq = pts[:, :2] @ A.T + b0
            cx, cy = np.floor(pq[:, 0]).astype(int), np.floor(pq[:, 1]).astype(int)
            ok = (cx >= 0) & (cy >= 0) & (cx < size) & (cy < size)
            pix = np.where(ok, cy * size + cx, 0)
            ok &= (pts[:, 2] > self.z[pix]) & (pts[:, 2] <= self.ceil)
            if not ok.any():
                continue
            pix, z, puv, psh = pix[ok], pts[ok, 2], puv[ok], psh[ok]
            if tex is not None:
                tx = (np.mod(puv[:, 0], 1) * TEXN).astype(int) % TEXN
                ty = (np.mod(puv[:, 1], 1) * TEXN).astype(int) % TEXN
                c = tex[ty, tx]
                alpha = (opa[ty, tx, 0] if opa is not None else c[:, 3]) if mat['masked'] else 1
                col = c[:, :3]
            else:
                col, alpha = np.tile([0.12, 0.1, 0.08], (len(pix), 1)), 1
            vis = np.broadcast_to(np.asarray(alpha) > 0.4, (len(pix),))
            pix, z, col = pix[vis], z[vis], col[vis] * mat['tint'] * psh[vis, None]
            o = np.argsort(z)  # the highest sample of a pixel is written last
            self.z[pix[o]] = z[o]
            self.rgb[pix[o]] = col[o]


def level_files(lv, lname):
    """Level JSON of the level and its sublevels (props + terrain dumps)."""
    names = {lname, *lv.get('sublevels', [])}
    fs = glob.glob(os.path.join(ROOT, 'props', 'json', '**', '*.json'), recursive=True) + \
        glob.glob(os.path.join(ROOT, 'terrain', 'json', '**', '*.json'), recursive=True)
    return [f for f in fs if os.path.splitext(os.path.basename(f))[0] in names]


def ceiling_height(lv, categorize, creature_from):
    """1 m above the highest marker that is not a flying creature."""
    zs = []
    for a in lv['actors']:
        c = a.get('loc') and categorize(a)
        if not c:
            continue
        if 'Lane' in a['type'] or creature_from(a) in FLYING:
            continue
        zs.append(a['loc'][2])
    return max(zs) + CEIL_CM if zs else np.inf


def render(lv, lname, frame, size, categorize, creature_from, log=print):
    """RGBA satellite image (size x size) of the level in the page frame, or None if there is nothing to draw."""
    t0 = time.time()
    subs = [s for s in lv.get('sublevels', []) if re.search(r'_terrain\d*$', s, re.I)]
    lss = [ls for s in subs for ls in terrain.load(s)]
    px_cm = terrain.cm_per_px(frame, size)
    rgb0, z0 = np.full((size, size, 3), 0.0), np.full((size, size), np.nan)
    if lss:
        z0, _ = terrain.heights(lss, frame, size)
        grids = {}
        for s in subs:
            grids.update(ground_colours(s))
        c = sample_colours(lss, grids, frame, size)
        rgb0 = np.nan_to_num(c * hillshade(z0, px_cm)[..., None])
    ceil = ceiling_height(lv, categorize, creature_from)
    cv = Canvas(frame, size, rgb0, z0, ceil)
    inst = placed(level_files(lv, lname))
    export([game_to_pkg(m) for m, _ in inst if not os.path.exists(json_file(game_to_pkg(m)))], '--json', '--geo')
    slots = {k: [k[1][i] if i < len(k[1]) and k[1][i] else m for i, m in enumerate(mesh_slots(k[0]))] for k in inst}
    allm = {m for s in slots.values() for m in s if m}
    prefetch_materials(allm)
    export_textures(allm)
    rng = np.random.default_rng(0)
    for (mesh, ov), Ms in inst.items():
        prims = load_glb(mesh)
        if not prims:
            continue
        sl = slots[(mesh, ov)]
        names = [s.split('.')[-1] if s else None for s in sl]
        Ms = np.array(Ms)
        allv = np.concatenate([p[0].reshape(-1, 3) for p in prims])
        ext_px = np.ptp(allv, 0).max() * np.median(np.linalg.norm(Ms[:, :3, :3], axis=2).max(1)) / px_cm
        total = sum(len(p[0]) for p in prims)
        keep = 1.0 if ext_px > 24 else min(1.0, max(48, DENSITY * ext_px ** 2) / total)  # big meshes: random drops leave holes
        for pi, (tris, uv, mname) in enumerate(prims):
            mp = sl[names.index(mname)] if mname in names else (sl[pi] if pi < len(sl) else None)
            mat = material(mp)
            if SKIP.search((mp or '') + mat['base'] + mesh):
                continue
            if keep < 1:
                n = max(8, int(len(tris) * keep))
                if n < len(tris):
                    area = np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]), axis=1) + 1e-6
                    pick = rng.choice(len(tris), n, replace=False, p=area / area.sum())
                    tris, uv = tris[pick], uv[pick]
            per = max(1, 4_000_000 // max(len(tris), 1))
            for s in range(0, len(Ms), per):
                M = Ms[s:s + per]
                w = np.einsum('tvj,njk->ntvk', tris, M[:, :3, :3]) + M[:, None, None, 3, :3]
                cv.splat(w.reshape(-1, 3, 3), np.broadcast_to(uv, (len(M),) + uv.shape).reshape(-1, 3, 2), mat)
    drawn = np.isfinite(cv.z)
    if not drawn.any():
        return None
    log(f'  [satellite] {sum(len(v) for v in inst.values())} mesh instances, ceiling {ceil / 100:.0f} m, {time.time() - t0:.0f}s')
    out = lin2srgb(cv.rgb.reshape(size, size, 3) * EXPOSURE)
    return Image.fromarray(np.dstack([out, np.where(drawn.reshape(size, size), 255, 0)]).astype(np.uint8), 'RGBA')
