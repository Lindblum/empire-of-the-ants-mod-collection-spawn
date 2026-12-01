"""Shared map helpers: level data loading, actor categories, minimap lookup and world->minimap alignment.
Used by build_leaflet.py.

World -> minimap mapping (verified on H2M8E5 etc.): centred on the BP_MiniMapCamera location, square of side
MinimapOrthographicWidth, image x = world X, image y = world Y (camera yaw is not applied).
Levels where that fit is poor get an automatic rotation/scale fit, flagged in the SVG title and index.
"""
import glob
import json
import math
import os
import re

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.dirname(ROOT)
MM = os.path.join(PROJ, 'exports', 'raw', 'Empire', 'Content', 'Assets', 'UI', 'Sprites', 'HUD', 'Minimap')
LEVELS = json.load(open(os.path.join(ROOT, 'levels.json'), encoding='utf-8'))
DB = json.load(open(os.path.join(ROOT, 'props', 'json', 'Empire', 'Content', 'Blueprints', 'Level', 'BP_MissionDatabase.json'), encoding='utf-8'))[1]['Properties']['Missions']
LOC = {k.lower(): v for k, v in json.load(open(os.path.join(ROOT, 'loc_en.json'), encoding='utf-8')).items()}
MISSIONS = json.load(open(os.path.join(ROOT, 'missions.json'), encoding='utf-8'))
SIZE = 1024  # output canvas

CLAN_COLORS = {'Alpha': '#2f7de1', 'Beta': '#d93a32', 'Gamma': '#e07b1a', 'Delta': '#8e44ad', 'Omega': '#16a085', 'Sigma': '#c0392b', 'Tau': '#7f8c8d', 'Zeta': '#d35400', 'Neutral': '#9a9a9a'}

# category, regex on actor type, shape, colour, legend label
CATS = [
    ('spawn', r'^(BP_)?CustomPlayerSpawner(_C)?$', 'star', None, 'Clan start / HQ spawn'),
    ('nest', r'^BP_Nest_C$', 'hex', None, 'Nest (colour = owner clan)'),
    ('forage', r'^ForagingFoodProvider_C$', 'diamond', '#3aa655', 'Foraging spot (green food / brown wood)'),
    ('resource', r'^BP_Resource', 'circle', '#f2c230', 'Large resource (fruit, pinecone, cookies...)'),
    ('golden', r'^BP_GoldenBeetle_C$', 'star', '#ffd700', 'Golden beetle (collectible)'),
    ('collect', r'^BP_Collect', 'circle', '#ff6fb5', 'Collectible (lost workers, aphids, butterfly)'),
    ('poi', r'^BP_(Scan_|Football|DeerHorn)', 'square', '#9b59b6', 'Point of interest (scannable object)'),
    ('quest', r'^BP_QuestProvider', 'circle', '#1abc9c', 'Quest giver'),
    ('loadout', r'^LoadoutSelector(Units|Powers)_C$', 'square', '#e59866', 'Loadout point (legions / powers)'),
    ('enemyspawn', r'^BP_(Custom)?Enemy\d?Spawner', 'triangle', '#c0392b', 'Enemy spawner'),
    ('predator', r'DiademSpider|Mantis|Hornet|Rhino|Paussus|DorBeetle|CarSpawner', 'triangle', '#e74c3c', 'Beast / predator'),
    ('wildlife', r'^BP_(BreathingWorld|JumpingSpider|SplineSpider|WaterStrider|GlowWorm|Wasp_Lane|BW_|Bumblebee_Swarm)', 'dot', '#e67e22', 'Ambient creatures & wildlife'),
    ('checkpoint', r'^BP_(Explo)?CheckPoint', 'square', '#34495e', 'Checkpoint'),
    ('entrance', r'^BP_ChamberEntrance', 'square', '#795548', 'Chamber entrance'),
]
SKIP = re.compile(r'Waypoint|DirectorMarker|DirectorBox|DirectorAudio|Embankment|ivy|branch_spline|GraphDisabler|PlayerBlocker|'
                  r'StriderConstrain|BlackAlder|SkeletalMeshActor|CineCamera|PheromoneCinematic|BP_MissionLevel|BP_HubLevel|^Actor$|BookMark')


def clean(s):
    return re.sub(r'<[^>]*>', '', s or '').strip()


def categorize(a):
    if SKIP.search(a['type']):
        return None
    for c in CATS:
        if re.search(c[1], a['type']):
            return c
    return None


def texture_for(level_enum):
    for m in DB:
        if m['MissionLevel'] == level_enum:
            def find(n):
                if not n:
                    return None
                f = glob.glob(os.path.join(MM, '**', n.split('.')[-1] + '.png'), recursive=True)
                return f[0] if f else None
            return find(m['minimapTexture']['AssetPathName']), find(m['territoryTexture']['AssetPathName'])
    return None, None


def land_mask(path):
    a = np.array(Image.open(path).convert('RGBA'))
    return (a[..., 3] > 10) & (a[..., :3].max(-1) > 30)


def region_labels(path, n):
    """Label image of territory regions (one id per distinct colour covering >1% of the image), resized to n."""
    if not path:
        return None, 0
    a = np.array(Image.open(path).convert('RGBA').resize((n, n), Image.NEAREST))
    rgb = (a[..., 0].astype(int) // 32) * 64 + (a[..., 1].astype(int) // 32) * 8 + a[..., 2].astype(int) // 32
    rgb[(a[..., 3] < 128) | (a[..., :3].max(-1) < 60) | (a[..., :3].min(-1) > 225)] = -1
    ids, counts = np.unique(rgb[rgb >= 0], return_counts=True)
    keep = ids[counts > 0.01 * n * n]
    lab = np.full(rgb.shape, -1)
    for i, v in enumerate(keep):
        lab[rgb == v] = i
    return lab, len(keep)


def fit(points, mask, cam, W, regions=None, nests=None):
    """Return (transform world->uv in [0,1], score, method, confident).
    Score = share of points on land (+ share of territory regions holding a nest, when the game has a region map).
    Ties prefer no rotation, then small rotations and scale close to 1."""
    N = mask.shape[0]
    lab, nreg = regions if regions else (None, 0)

    def pix(uv):
        x = (uv[:, 0] * N).astype(int)
        y = (uv[:, 1] * N).astype(int)
        ok = (x >= 0) & (x < N) & (y >= 0) & (y < N)
        return x, y, ok

    def score(f):
        x, y, ok = pix(f(points))
        inside = np.zeros(len(x), bool)
        inside[ok] = mask[y[ok], x[ok]]
        s = inside.mean()
        if lab is not None and nreg >= 3 and nests is not None and len(nests):
            x, y, ok = pix(f(nests))
            hit = set(lab[y[ok], x[ok]].tolist()) - {-1}
            s = 0.5 * s + 0.5 * len(hit) / nreg
        return s

    def make(c, w, rot, flip):
        cr, sr = math.cos(rot), math.sin(rot)
        def f(P):
            d = (np.asarray(P, float) - c) / w
            u = d[:, 0] * cr - d[:, 1] * sr
            v = d[:, 0] * sr + d[:, 1] * cr
            if flip:
                u = -u
            return np.stack([0.5 + u, 0.5 + v], 1)
        return f

    base = make(np.array(cam), W, 0.0, False)
    s0 = score(base)
    if s0 >= 0.9:
        return base, s0, 'camera', True
    cands = [(s0, 0, base, 'camera')]
    for c in (np.array(cam), points.mean(0)):
        for flip in (False, True):
            for deg in range(0, 360, 2):
                for k in (0.8, 0.9, 1.0, 1.1, 1.25):
                    f = make(c, W * k, math.radians(deg), flip)
                    pen = min(deg, 360 - deg) / 360 + abs(k - 1) + (0.5 if flip else 0)
                    cands.append((score(f), pen, f, f'auto-fit (rot {deg} deg, scale {k}{", mirrored" if flip else ""})'))
    best_s = max(c[0] for c in cands)
    top = [c for c in cands if c[0] >= best_s - 0.02]
    s, pen, f, method = min(top, key=lambda c: c[1])
    # confident only if clearly better than alternatives far from it
    return f, s, method, s >= 0.9


def mission_meta(lname):
    m = re.match(r'(H\d)M(\d+)', lname)
    for r in MISSIONS['campaign']:
        if m and r['id'] == f'{m[1]}M{m[2]}':
            return r['name'], f"Chapter {r['chapter']} · {r['chapter_name']} · {r['type']}"
    for r in MISSIONS['skirmish'] + MISSIONS['coop']:
        if lname.lower().startswith(r['id'].lower()):
            return r['name'], r.get('variant', r.get('mode', ''))
    return lname, ''


