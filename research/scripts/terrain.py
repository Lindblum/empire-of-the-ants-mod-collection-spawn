"""Terrain relief backgrounds (a toggleable map layer; the only background where the game has no minimap).

Input (made with tools/exporter --json --tex-only Heightmap on a level's *_Terrain sublevel):
  research/terrain/json/<pkg dir>/<Terrain>.json        landscape actors + components
  research/terrain/<pkg dir>/<Landscape_N>.Heightmap_M.png  embedded heightmaps (R = high byte, G = low byte)

Each LandscapeComponent covers ComponentSizeQuads quads at RelativeLocation (in quads, landscape-local) and reads
its vertices from HeightmapTexture at texel offset HeightmapScaleBias.ZW * texture size, one block of
SubsectionSizeQuads+1 texels per subsection. World = landscape location + quad * scale;
height (cm) = (value - 32768) / 128 * scale Z + location Z.
"""
import glob
import json
import os

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TERRAIN = os.path.join(ROOT, 'terrain')


def _find_json(sublevel):
    f = glob.glob(os.path.join(TERRAIN, 'json', '**', sublevel + '.json'), recursive=True)
    return f[0] if f else None


def load(sublevel):
    """List of landscapes: dict(h = height grid in cm (NaN = no data), x0, y0, sx, sy). Grid rows = Y, cols = X."""
    path = _find_json(sublevel)
    if not path:
        return []
    texdir = os.path.join(TERRAIN, os.path.relpath(os.path.dirname(path), os.path.join(TERRAIN, 'json')))
    d = json.load(open(path, encoding='utf-8'))
    roots = {e['Outer']: e.get('Properties', {}) for e in d if e['Name'].startswith('RootComponent') and e['Outer'].startswith(('Landscape', 'LandscapeStreamingProxy'))}
    comps = {}
    for e in d:
        if e['Type'] == 'LandscapeComponent':
            comps.setdefault(e['Outer'], []).append(e['Properties'])
    tex_cache, out = {}, []
    for owner, cs in comps.items():
        rp = roots.get(owner, {})
        loc = rp.get('RelativeLocation', {})
        sc = rp.get('RelativeScale3D', {})
        lx, ly, lz = loc.get('X', 0.0), loc.get('Y', 0.0), loc.get('Z', 0.0)
        sx, sy, sz = sc.get('X', 1.0), sc.get('Y', 1.0), sc.get('Z', 1.0)
        R = _rot(rp.get('RelativeRotation', {}))
        q = [(int(c.get('RelativeLocation', {}).get('X', 0)), int(c.get('RelativeLocation', {}).get('Y', 0))) for c in cs]
        csq = cs[0]['ComponentSizeQuads']
        mx, my = min(x for x, _ in q), min(y for _, y in q)  # components may sit at negative quad offsets
        q = [(x - mx, y - my) for x, y in q]
        W = max(x for x, _ in q) + csq + 1
        H = max(y for _, y in q) + csq + 1
        grid = np.full((H, W), np.nan, np.float32)
        for c, (qx, qy) in zip(cs, q):
            tname = c['HeightmapTexture']['ObjectName'].split("'")[1].split('.')[-1]  # Heightmap_N
            tpath = os.path.join(texdir, f'{owner}.{tname}.png')
            if tpath not in tex_cache:
                if not os.path.exists(tpath):
                    tex_cache[tpath] = None
                else:
                    a = np.array(Image.open(tpath).convert('RGBA')).astype(np.float32)
                    tex_cache[tpath] = a[..., 0] * 256 + a[..., 1]
            t = tex_cache[tpath]
            if t is None:
                continue
            ssq, ns = c.get('SubsectionSizeQuads', csq), c.get('NumSubsections', 1)
            sb = c['HeightmapScaleBias']
            ox, oy = int(round(sb['Z'] * t.shape[1])), int(round(sb['W'] * t.shape[0]))
            for sj in range(ns):
                for si in range(ns):
                    blk = t[oy + sj * (ssq + 1): oy + (sj + 1) * (ssq + 1), ox + si * (ssq + 1): ox + (si + 1) * (ssq + 1)]
                    gy, gx = qy + sj * ssq, qx + si * ssq
                    grid[gy:gy + blk.shape[0], gx:gx + blk.shape[1]] = blk
        grid = (grid - 32768) / 128 * sz  # local height; world = loc + (local x, y, h) @ R
        out.append(dict(h=grid, loc=np.array([lx, ly, lz]), R=R, x0=mx * sx, y0=my * sy, sx=sx, sy=sy, name=owner))
    return out


def _rot(r):
    """Unreal FRotator (degrees) -> 3x3 matrix whose rows are the rotated X, Y, Z axes (as meshrelief.rot_matrix)."""
    p, y, ro = (np.radians(r.get(k, 0.0)) for k in ('Pitch', 'Yaw', 'Roll'))
    SP, CP, SY, CY, SR, CR = np.sin(p), np.cos(p), np.sin(y), np.cos(y), np.sin(ro), np.cos(ro)
    return np.array([[CP * CY, CP * SY, SP],
                     [SR * SP * CY - CR * SY, SR * SP * SY + CR * CY, -SR * CP],
                     [-(CR * SP * CY + SR * SY), CY * SR - CR * SP * SY, CR * CP]])


def _grid(ls, lx, ly):
    """Bilinear sample of the local height grid at landscape-local x, y (cm). NaN outside."""
    h = ls['h']
    fx, fy = (lx - ls['x0']) / ls['sx'], (ly - ls['y0']) / ls['sy']
    ix, iy = np.floor(fx).astype(int), np.floor(fy).astype(int)
    ok = (ix >= 0) & (iy >= 0) & (ix < h.shape[1] - 1) & (iy < h.shape[0] - 1)
    ix, iy = np.where(ok, ix, 0), np.where(ok, iy, 0)
    tx, ty = fx - ix, fy - iy
    v = (h[iy, ix] * (1 - tx) * (1 - ty) + h[iy, ix + 1] * tx * (1 - ty) + h[iy + 1, ix] * (1 - tx) * ty + h[iy + 1, ix + 1] * tx * ty)
    return np.where(ok, v, np.nan)


def _sample(ls, X, Y):
    """World height of one landscape at world X, Y (arrays). NaN outside. Handles rotated landscapes: the surface
    point above (X, Y) is found by fixed-point iteration (exact for yaw-only, converges fast for small tilts)."""
    R, loc = ls['R'], ls['loc']
    W = np.stack([X, Y, np.full_like(X, loc[2])], -1)
    z = None
    for _ in range(1 if np.allclose(R[:2, 2], 0) and np.allclose(R[2, :2], 0) else 4):
        if z is not None:
            W[..., 2] = np.where(np.isnan(z), loc[2], z)
        L = (W - loc) @ R.T  # world -> local (R orthonormal)
        h = _grid(ls, L[..., 0], L[..., 1])
        z = loc[2] + L[..., 0] * R[0, 2] + L[..., 1] * R[1, 2] + h * R[2, 2]  # world z of the surface point
    return z


def affine(frame):
    """frame: world XY (n, 2) -> uv (n, 2), affine (the map page's frame). Returns (A, b) with uv = xy @ A.T + b."""
    p = np.asarray(frame(np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])), float)
    return np.column_stack([p[1] - p[0], p[2] - p[0]]), p[0]


def square_frame(center, span):
    """Axis-aligned frame centre +- span/2, image y = world Y."""
    c = np.asarray(center, float)
    return lambda P: 0.5 + (np.asarray(P, float) - c) / span


def cm_per_px(frame, size):
    A, _ = affine(frame)
    return 1 / (np.sqrt(abs(np.linalg.det(A))) * size)


def heights(landscapes, frame, size):
    """Height raster (size x size, cm) over uv [0,1]^2 of frame (world XY -> uv; may rotate / mirror)."""
    A, b = affine(frame)
    u = (np.arange(size) + 0.5) / size
    U, V = np.meshgrid(u, u)
    W = (np.column_stack([U.ravel(), V.ravel()]) - b) @ np.linalg.inv(A).T
    X, Y = W[:, 0].reshape(size, size), W[:, 1].reshape(size, size)
    out = np.full((size, size), np.nan, np.float32)
    detail = np.zeros((size, size), bool)  # True where the smallest landscape (the playable terrain) has data
    # Largest landscapes first, smallest on top. Ordering by world area rather than scale matters when a
    # surrounding landscape shares the hub's resolution (H2_ShaeChuKan: it is flat and sunken under the hub).
    order = sorted(landscapes, key=lambda l: -(l['h'].shape[0] * l['sy'] * l['h'].shape[1] * l['sx']))
    for ls in order:
        v = _sample(ls, X, Y)
        has = ~np.isnan(v)
        out = np.where(has, v, out)
        detail = np.where(has, ls is order[-1], detail)
    return out, detail


def relief(z, px_cm, focus=None, detail=None):
    """RGBA relief image: elevation tint (dark low ground -> pale high ground) with multi-directional hillshade.
    focus: boolean mask of the area whose height range sets the tint (defaults to all data).
    detail: boolean mask of the playable terrain; low-res backdrop terrain elsewhere is drawn dimmed."""
    valid = ~np.isnan(z)
    if not valid.any():
        return None
    zf = np.where(valid, z, np.nanmedian(z))
    sel = zf[focus & valid] if focus is not None and (focus & valid).sum() > 100 else zf[valid]
    lo, hi = np.percentile(sel, 2), np.percentile(sel, 98)
    t = np.clip((zf - lo) / max(hi - lo, 1), 0, 1)
    gy, gx = np.gradient(zf, px_cm)
    slope = np.arctan(np.hypot(gx, gy) * 1.5)
    aspect = np.arctan2(-gx, gy)
    shade = np.zeros_like(zf)
    for az, w in ((315, .5), (270, .2), (0, .2), (225, .1)):
        a, alt = np.radians(az), np.radians(45)
        shade += w * (np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(a - aspect))
    shade = np.clip(shade, 0, 1)
    stops = np.array([[38, 44, 40], [74, 78, 58], [120, 108, 76], [168, 150, 112], [214, 200, 168]], float)
    pos = t * (len(stops) - 1)
    i = np.minimum(pos.astype(int), len(stops) - 2)
    f = (pos - i)[..., None]
    col = stops[i] * (1 - f) + stops[i + 1] * f
    col = col * (0.35 + 0.85 * shade[..., None])
    alpha = np.where(valid, 255 if detail is None else np.where(detail, 255, 120), 0)
    rgba = np.dstack([np.clip(col, 0, 255), alpha]).astype(np.uint8)
    return Image.fromarray(rgba, 'RGBA')
