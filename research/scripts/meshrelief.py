"""Top-down height raster from placed static meshes, for levels whose ground is meshes instead of a Landscape
(the cave levels). Meshes come from tools/exporter --geo (glTF .glb) in research/cavemesh/out/.

Every StaticMeshComponent in the level and its sublevels is placed with its (attachment-chained) transform; only
upward-facing triangles are rasterized (cave ceilings face down from inside), meshes named like roofs are skipped,
and each pixel keeps the highest floor surface.
"""
import glob
import json
import os
import re
import struct

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MESHDIR = os.path.join(ROOT, 'cavemesh', 'out')
SKIP = re.compile(r'roof|ceiling|Sphere$|sky|root|plant|grass|leaf|leaves|twig|flower|mushroom|moss|fern', re.I)  # roofs + thin clutter
_cache = {}


def load_glb(objpath):
    """Triangles (n, 3, 3) in Unreal local space (cm) for a /Game/... or /Engine/... mesh path, or None."""
    pkg = objpath.rsplit('.', 1)[0]
    if pkg in _cache:
        return _cache[pkg]
    rel = ('Empire/Content/' + pkg[6:]) if pkg.startswith('/Game/') else ('Engine/Content/' + pkg[8:])
    f = os.path.join(MESHDIR, *rel.split('/')) + '.glb'
    tris = None
    if os.path.exists(f):
        b = open(f, 'rb').read()
        jl = struct.unpack_from('<I', b, 12)[0]
        g = json.loads(b[20:20 + jl])
        bin_off = 20 + jl + 8
        def acc(i, dt, n):
            a = g['accessors'][i]
            v = g['bufferViews'][a['bufferView']]
            off = bin_off + v.get('byteOffset', 0) + a.get('byteOffset', 0)
            ct = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[a['componentType']]
            stride = v.get('byteStride', 0)
            arr = np.frombuffer(b, ct, a['count'] * n if not stride else None, off) if not stride else None
            if stride:
                raw = np.frombuffer(b, np.uint8, a['count'] * stride, off).reshape(-1, stride)
                arr = raw[:, :n * np.dtype(ct).itemsize].copy().view(ct)
            return arr.reshape(-1, n).astype(dt) if n > 1 else arr.astype(dt)
        out = []
        mesh = g['meshes'][0]  # FirstLod export: one mesh, one primitive per section
        for p in mesh['primitives']:
            pos = acc(p['attributes']['POSITION'], np.float32, 3)
            idx = acc(p['indices'], np.int64, 1) if 'indices' in p else np.arange(len(pos))
            out.append(pos[idx.reshape(-1, 3)])
        tris = np.concatenate(out) if out else None
        if tris is not None:
            tris = gltf_to_ue(tris)
    _cache[pkg] = tris
    return tris


def gltf_to_ue(v):
    """CUE4Parse glTF export (Y-up, metres) -> Unreal (Z-up, cm). Checked against marker heights on the cave levels."""
    return v[..., list(AXIS[0])] * np.array(AXIS[1], np.float32)


AXIS = ((0, 2, 1), (100, 100, 100))  # CUE4Parse glTF writes (X, Z, Y) in metres


def rot_matrix(r):
    """Unreal FRotator (degrees) -> 3x3 matrix whose rows are the rotated X, Y, Z axes."""
    p, y, ro = (np.radians(r.get(k, 0.0)) for k in ('Pitch', 'Yaw', 'Roll'))
    SP, CP, SY, CY, SR, CR = np.sin(p), np.cos(p), np.sin(y), np.cos(y), np.sin(ro), np.cos(ro)
    return np.array([[CP * CY, CP * SY, SP],
                     [SR * SP * CY - CR * SY, SR * SP * SY + CR * CY, -SR * CP],
                     [-(CR * SP * CY + SR * SY), CY * SR - CR * SP * SY, CR * CP]])


def local_matrix(p):
    """4x4 (row-vector convention: v' = v @ M) from a component's Relative* properties."""
    s = p.get('RelativeScale3D', {})
    S = np.diag([s.get('X', 1.0), s.get('Y', 1.0), s.get('Z', 1.0)])
    M = np.eye(4)
    M[:3, :3] = S @ rot_matrix(p.get('RelativeRotation', {}))
    t = p.get('RelativeLocation', {})
    M[3, :3] = [t.get('X', 0.0), t.get('Y', 0.0), t.get('Z', 0.0)]
    return M


def instances(json_files):
    """(object path, 4x4 world matrix) for every StaticMeshComponent in the given level JSON files."""
    out = []
    for f in json_files:
        d = json.load(open(f, encoding='utf-8'))
        by_name = {}
        for e in d:
            by_name[(e.get('Outer'), e['Name'])] = e
        def world(e, depth=0):
            M = local_matrix(e.get('Properties', {}))
            ap = e.get('Properties', {}).get('AttachParent')
            if ap and depth < 8:
                m = re.search(r"\.([^.:']+)\.([^.:']+)'$", ap['ObjectName'])
                if m and (m.group(1), m.group(2)) in by_name:
                    M = M @ world(by_name[(m.group(1), m.group(2))], depth + 1)
            return M
        for e in d:
            if e['Type'] != 'StaticMeshComponent':
                continue
            sm = e.get('Properties', {}).get('StaticMesh')
            if not sm or SKIP.search(sm['ObjectName'].split("'")[1]):
                continue
            out.append((sm['ObjectPath'], world(e)))
    return out


def heights(json_files, frame, size, up=0.3, ceiling=None):
    """Height raster (size x size, cm; NaN = nothing) of the highest upward-facing surface over uv [0,1]^2 of
    frame (world XY -> uv, affine; as terrain.heights).
    ceiling: optional f(x, y) -> z (cm); surfaces above it are ignored (cave roofs above the play level)."""
    import terrain
    A, b0 = terrain.affine(frame)
    A, b0 = A * size, b0 * size  # world XY -> pixel
    zbuf = np.full(size * size, -np.inf)
    for path, M in instances(json_files):
        tris = load_glb(path)
        if tris is None:
            continue
        w = tris.reshape(-1, 3) @ M[:3, :3] + M[3, :3]
        w = w.reshape(-1, 3, 3)
        n = np.cross(w[:, 1] - w[:, 0], w[:, 2] - w[:, 0])
        nz = n[:, 2] / np.maximum(np.linalg.norm(n, axis=1), 1e-9)
        if np.linalg.det(M[:3, :3]) < 0:  # mirrored instance flips winding
            nz = -nz
        w = w[nz * FACING > up]
        if not len(w):
            continue
        # cull to frame (in pixel space)
        q = w[:, :, :2] @ A.T + b0
        lo, hi = q.min(1), q.max(1)
        keep = (hi[:, 0] >= 0) & (lo[:, 0] <= size) & (hi[:, 1] >= 0) & (lo[:, 1] <= size)
        w, q = w[keep], q[keep]
        if not len(w):
            continue
        # sample each triangle on a barycentric grid dense enough for the pixel size
        ext = (q.max(1) - q.min(1)).max(1)
        k = np.clip(np.ceil(ext * 1.5), 1, 64).astype(int)
        for kk in np.unique(k):
            t = w[k == kk]
            i, j = np.meshgrid(np.arange(kk + 1), np.arange(kk + 1))
            m = (i + j) <= kk
            a, b = (i[m] / kk)[:, None], (j[m] / kk)[:, None]
            pts = t[:, None, 0] * (1 - a - b) + t[:, None, 1] * a + t[:, None, 2] * b  # (n, s, 3)
            pts = pts.reshape(-1, 3)
            pq = pts[:, :2] @ A.T + b0
            cx, cy = np.floor(pq[:, 0]).astype(int), np.floor(pq[:, 1]).astype(int)
            ok = (cx >= 0) & (cy >= 0) & (cx < size) & (cy < size)
            if ceiling is not None:
                ok &= pts[:, 2] <= ceiling(pts[:, 0], pts[:, 1])
            np.maximum.at(zbuf, cy[ok] * size + cx[ok], pts[ok, 2])
    z = zbuf.reshape(size, size)
    return np.where(np.isfinite(z), z, np.nan).astype(np.float32)


FACING = -1  # glTF front faces are CCW in a right-handed frame; mapping back to Unreal (left-handed) flips them


def marker_ceiling(P, margin=300.0):
    """Ceiling f(x, y) = height of the nearest marker + margin (cm). P: (n, 3) marker world positions."""
    from scipy.spatial import cKDTree
    tree = cKDTree(P[:, :2])
    def f(x, y):
        _, i = tree.query(np.column_stack([x, y]))
        return P[i, 2] + margin
    return f
