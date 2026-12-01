"""Interactive Leaflet map (HTML) for a level, with game icons and info popups.

Usage: python build_leaflet.py [--out SITE_DIR] [--satellite] (--all | LEVEL ...)
Output: SITE_DIR/maps/<level>.html (+ SITE_DIR/maps/assets/{icons,screens,minimap,edges,terrain,satellite,thumbs}/); with --all also
SITE_DIR/index.html and SITE_DIR/data/markers.csv.
Default SITE_DIR: ../../extraction/empire-of-the-ants-maps (relative to this project).
"""
import glob
import html
import json
import os
import re
import sys

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(__file__))
import map_common as bm  # noqa: E402  (level data, minimap fitting, categories)
import meshrelief  # noqa: E402  (relief from placed meshes for levels without a Landscape)
import terrain  # noqa: E402  (heightmap relief for levels without a minimap)
import satellite  # noqa: E402  (satellite view from level geometry + textures)

ROOT = bm.ROOT
PROJ = bm.PROJ
SITE = os.path.join(os.path.dirname(os.path.dirname(PROJ)), 'extraction', 'empire-of-the-ants-maps')
OUT = os.path.join(SITE, 'maps')
ASSETS = os.path.join(OUT, 'assets')


def set_site(path):
    global SITE, OUT, ASSETS
    SITE = os.path.abspath(path)
    OUT = os.path.join(SITE, 'maps')
    ASSETS = os.path.join(OUT, 'assets')
SPR = os.path.join(PROJ, 'exports', 'raw', 'Empire', 'Content', 'Assets', 'UI', 'Sprites')
LOC = bm.LOC
SIZE = 1024  # map units (image pixels)
SATELLITE = False  # --satellite: render the satellite view (slow); otherwise an existing one is reused


def loc(key, default=''):
    return bm.clean(LOC.get(key.lower(), default)).replace('\\n', '\n')


# ---------- assets ----------
def asset_path(sub, name):
    """Output file for an asset in its subfolder of assets/ (icons, screens, minimap, edges, terrain, thumbs).
    Returns (absolute path, url relative to maps/)."""
    os.makedirs(os.path.join(ASSETS, sub), exist_ok=True)
    return os.path.join(ASSETS, sub, name), f'assets/{sub}/{name}'


def unpack_mask(im):
    """HUD minimap sprites are channel-packed masks (R = fill, G = inner detail, B = outline) that the game's UI
    material tints at runtime. Raw they look red/green/blue; render them as white fill with black detail/outline."""
    a = np.array(im).astype(float)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    v = 255 * r / np.maximum(r + g + b, 1)
    out = np.dstack([v, v, v, a[..., 3]]).clip(0, 255).astype(np.uint8)
    return Image.fromarray(out, 'RGBA')


def asset(src_rel, kind='icon'):
    """Copy a sprite into assets/icons/ (96px png) or, for kind='shot', assets/screens/ (640px jpg).
    Returns relative URL or None."""
    src = os.path.join(SPR, *src_rel.split('/'))
    if not os.path.exists(src):
        return None
    name = os.path.splitext(os.path.basename(src))[0]
    if kind == 'shot':
        dst, url = asset_path('screens', name + '.jpg')
        if not os.path.exists(dst):
            im = Image.open(src).convert('RGB')
            im.thumbnail((640, 640), Image.LANCZOS)
            im.save(dst, 'JPEG', quality=85)
        return url
    dst, url = asset_path('icons', name + '.png')
    if not os.path.exists(dst):
        im = Image.open(src).convert('RGBA')
        if src_rel.startswith(('HUD/Minimap/', 'Marker/NPC_')):  # channel-packed masks
            im = unpack_mask(im)
        im.thumbnail((96, 96), Image.LANCZOS)
        im.save(dst, 'PNG', optimize=True)
    return url


# bestiary key -> (icon sprite, screenshot sprite, loc key)
BESTIARY = {
    'Worker': ('Worker', 'Ant_Worker', 'worker'), 'Warrior': ('Warrior', 'Ant_Warrior', 'warrior'), 'Gunner': ('Gunner', 'Ant_Gunner', 'gunner'),
    'DorBeetle': ('Geotrupe', 'DorBeetle', 'dorbeetle'), 'JumpingSpider': ('JumpingSpider', 'Spider_Jumping', 'jumpingspider'),
    'WaterStrider': ('WaterStrider', None, 'waterstrider'), 'Bumblebee': ('Bumblebee', 'Bumblebee', 'bumblebee'),
    'Dragonfly': ('Dragonfly', 'Dragonfly', 'dragonfly'), 'Wasp': ('Wasp', 'Wasp', 'wasp'), 'Slug': ('Slug', 'Slug', 'slug'),
    'Aphid': ('Aphids', 'Aphid', 'aphids'), 'Firebug': ('Firebug', 'Firebug', 'firebug'), 'Pillbug': ('Pillbug', 'Pillbug', 'pillbug'),
    'GlowWorm': ('Glowworms', 'GlowWorm', 'glowworm'), 'Snail': ('Snail', 'Snail', 'snail'), 'Ladybug': ('Ladybug', 'Ladybug', 'ladybug'),
    'Firefly': ('Firefly', 'Firefly', 'firefly'), 'SpiderBig': ('SpiderBig', 'Spider_Big', 'spiderbig'), 'SpiderSmall': ('SpiderSmall', 'Spider_Small', 'spidersmall'),
    'Mantis': ('Mantis', 'Mantis', 'mantis'), 'Hornet': ('Hornet', 'Hornet', 'hornet'), 'Rhino': ('Rhino', 'RhinoBeetle', 'rhino'),
    'Paussus': ('Paussus', 'Paussus', 'paussus'), 'Queen': ('Belokiukiuni', 'BelOKiukiuni', 'belokiukiuni'), 'RoseChafer': ('RoseChafer', 'RoseChafer', 'rosechafer'),
    'Car': ('Car', 'Car', 'car'), 'Butterfly': (None, 'Butterfly', 'butterfly'), 'RockScentedAnt': ('RockScentedAnt', 'RockScentedAnt', 'rockscentedant'),
}
SCANS = {  # actor suffix -> (scan icon, scan screenshot, loc key)
    'OldTire': ('OldTIre', 'OldTire', 'oldtire'), 'Football': ('Football', 'SoccerBall', 'football'), 'DeerHorn': ('DeerHorn', 'DeerHorn', 'deerhorn'),
    'Acorns': ('PileOfAcorns', 'AcornPack', 'pileofacorns'), 'Boar_Skull': ('BoarSkull', 'BoarSkull', 'boarskull'), 'Bottle': ('Bottle', 'Bottle', 'bottle'),
    'Can': ('Can', 'Can', 'can'), 'Coin': ('Coin', 'Coin', 'coin'), 'GranitRock': ('GranitRock', 'Granite', 'granitrock'), 'Horseshoe': ('HorseShoe', 'Horseshoe', 'horseshoe'),
    'Knife': ('Knife', 'Knife', 'knife'), 'ManurePIle': ('ManurePile', 'DeerManure', 'manurepile'), 'MatchBox': ('Matchbox', 'MatchBox', 'matchbox'),
    'Mouse_Skull': ('MouseSkull', 'MouseSkull', 'mouseskull'), 'OldMetalWheel': ('OldMetalWheel', 'MetalDisk', 'oldmetalwheel'),
    'PileOfCorpes': ('PileOfCorpes', 'DeadTermites', 'pileofacorpes'), 'Walnut': ('Walnut', 'Nut', 'walnut'),
    'WoodenGiraffeToy': ('WoodenGiraffeToy', 'ToyGiraffe', 'woodengiraffetoy'), 'WoodenZebraToy': ('WoodenZebraToy', 'ToyZebra', 'woodenzebratoy'),
}


def creature_from(a):
    t, p = a['type'], a['props']
    mdc = p.get('MeshDataClass')
    if isinstance(mdc, dict):
        mdc = mdc.get('ObjectName', '')
    if isinstance(mdc, str):
        m = re.search(r"'(\w+?)_(Vertex|Skeletal)MeshData", mdc)
        if m:
            base = m[1]
            for k in ('Aphid', 'Firebug', 'Pillbug', 'Slug', 'GlowWorm', 'Snail', 'Ladybug'):
                if base.startswith(k):
                    return k
            if base.startswith('WorkerAnt'):
                return 'Worker'
            if base.startswith('WarriorAnt'):
                return 'Warrior'
    for pat, key in ((r'JumpingSpider', 'JumpingSpider'), (r'WaterStrider', 'WaterStrider'), (r'Bumblebee', 'Bumblebee'), (r'DragonFly', 'Dragonfly'),
                     (r'Wasp', 'Wasp'), (r'GlowWorm', 'GlowWorm'), (r'Firefly', 'Firefly'), (r'DiademSpider', 'SpiderBig'), (r'Mantis', 'Mantis'),
                     (r'Hornet', 'Hornet'), (r'Rhino', 'Rhino'), (r'Ladybug', 'Ladybug'), (r'Butterfly', 'Butterfly'), (r'SplineSpider', 'SpiderBig'),
                     (r'CarSpawner', 'Car')):
        if re.search(pat, t):
            return key
    return None


def bestiary_bits(key):
    icon, shot, lk = BESTIARY[key]
    # No bestiary icon (Butterfly): use the collection-menu icon, same white line-art style.
    ic = asset(f'Collection/Bestiary/UI_Bestiary_{icon}.png') if icon else asset(f'Collection/UI_Collection_{key}.png')
    sh = asset(f'Collection/Screenshots/Bestiary/UI_Screen_{shot}.png', kind='shot') if shot else None
    return ic, sh, loc(f'collectionitem_{lk}', key), loc(f'collectionitem_{lk}_description')


# ---------- marker building ----------
CATEGORIES = [  # id, label, colour
    ('start', 'Start position', '#4aa3ff'), ('checkpoint', 'Checkpoints', '#7fd1ff'), ('quest', 'Quest givers', '#2ecc71'),
    ('npc', 'NPCs (dialogue)', '#48c9b0'), ('legions', 'Legion loadout', '#e59866'), ('powers', 'Power loadout (pheromones)', '#c39bd3'),
    ('golden', 'Golden beetles', '#ffd700'), ('butterfly', 'Collectible butterflies', '#ff8fd1'), ('collect', 'Lost sisters / aphids', '#ff6fb5'),
    ('poi', 'Points of interest (scans)', '#b07cff'), ('nest', 'Nests', '#9a9a9a'), ('forage', 'Foraging spots', '#3aa655'),
    ('resource', 'Large resources', '#f2c230'), ('predator', 'Predators & beasts', '#e74c3c'), ('wildlife', 'Wildlife', '#e67e22'),
]


def dialogue_html(dkey):
    """DialogueKey::H2M0M0_Traversal_part5 -> title + intro lines + Q&A."""
    m = re.match(r'DialogueKey::H(\d)M(\d+)M\d+_(\w+)', dkey or '')
    if not m:  # hub-style keys (H2M3E4_Strategic, H3_Loadout, ...): lines are stored under the key itself
        prefix = (dkey or '').split('::')[-1].lower()
        title = loc('missionprovider_' + prefix) if prefix else ''  # e.g. missionprovider_h1m1_tutorialexploration_part1
        return title, (_dialogue_lines(prefix) if prefix and any(k.startswith(prefix + '_') for k in LOC) else '')
    rest = m[3]
    cands = [f'h{m[1]}m{m[2]}e{m[2]}_{rest}', f'h{m[1]}m{m[2]}e0_{rest}', f'h{m[1]}m{m[2]}_{rest}']
    prefix = next((c for c in cands if any(k.startswith(c.lower() + '_') for k in LOC)), None)
    part = re.search(r'part(\d+)', rest)
    title = loc(f'missionprovider_h{m[1]}m{m[2]}e0_part{part[1]}') if part else ''
    if not prefix:
        return title, ''
    title = title or loc('missionprovider_' + prefix.lower())  # e.g. missionprovider_h1m1_tutorialexploration_part1
    return title, _dialogue_lines(prefix)


def _dialogue_lines(prefix):
    keys = sorted((k for k in LOC if k.startswith(prefix.lower() + '_')), key=lambda k: [int(x) if x.isdigit() else x for x in re.split(r'(\d+)', k)])
    lines = []
    for k in keys:
        txt = html.escape(loc(k))
        if '_intro_' in k:
            lines.append(f'<p class="npc">“{txt}”</p>')
        elif '_player_choice_' in k:
            lines.append(f'<p class="you">▸ {txt}</p>')
        elif '_npc_choice_' in k:
            lines.append(f'<p class="npc ans">“{txt}”</p>')
    return ''.join(lines)


# quest givers without a mission: (DialogueKey pattern, label)
QUEST_ROLES = [
    (r'Lore_(\d+)$', lambda m: f'Story {m[1]}'),
    (r'CanStart$', lambda m: 'Chapter start'),
    (r'CanLeave$', lambda m: 'Leave the hub (end of chapter)'),
    (r'Queen', lambda m: 'Queen'),
    (r'Loadout', lambda m: 'Loadout setup'),
    (r'army_composition', lambda m: 'Army composition tutorial'),
    (r'Paussy$', lambda m: 'Paussus'),
]


def build_marker(a, cat):
    t, p = a['type'], a['props']
    m = {'title': t.removesuffix('_C'), 'cat': None, 'icon': None, 'img': None, 'text': '', 'details': [], 'extra': ''}
    if cat[0] == 'spawn':
        m.update(cat='start', title='Start position', icon=asset('HUD/Minimap/Player/UI_minimap_Player.png'))
    elif cat[0] == 'checkpoint':
        m.update(cat='checkpoint', title='Checkpoint', icon=asset('Marker/UI_Objective.png'), text='Respawn point along the route.')
    elif cat[0] == 'quest':
        who = re.sub(r'BP_QuestProvider_|_C$', '', t)
        key = {'Worker': 'Worker', 'Warrior': 'Warrior', 'DorBeetle': 'DorBeetle', 'Queen': 'Queen', 'Paussus': 'Paussus'}.get(who, 'Worker')
        ic, sh, name, _ = bestiary_bits(key)
        title, dlg = dialogue_html(p.get('DialogueKey'))
        target = BY_LEVELTYPE.get(p.get('MissionLevel', '').split('::')[-1])
        if target:  # hub quest giver that starts a mission
            mname, msub = level_meta(target)[:2]
            title = mname
            m['link'] = target + '.html'
            m['details'].append(('Starts mission', mname))
            m['details'].append(('Mission type', msub.split(' · ')[-1].split(' (')[0]))
        elif not title:  # hub NPCs that don't start a mission: name them by what their dialogue key says
            dk = p.get('DialogueKey', '').split('::')[-1]
            role = next((r(re.search(pat, dk, re.I)) for pat, r in QUEST_ROLES if re.search(pat, dk, re.I)), None)
            if role:
                title = f'{role} ({name})'
                m['details'].append(('Role', role))
        # Starts a mission: quest giver (the game's "!" marker). Otherwise a talking NPC (speech bubble).
        m.update(cat='quest' if target else 'npc', title=title or f'{name} (quest giver)', img=sh, extra=dlg,
                 icon=asset('Marker/NPC_Exclamation.png') if target else asset('Marker/UI_NPC_Information.png'), portrait=ic)
        m['details'].append(('Character', name))
    elif cat[0] == 'loadout':
        units = 'Units' in t
        m.update(cat='legions' if units else 'powers', title=loc('loadout_marker_unit' if units else 'loadout_marker_power'),
                 icon=asset('Marker/UI_LoadoutUnits.png' if units else 'Marker/UI_LoadoutPowers.png'),
                 text='Choose which legions (army units) you bring to strategic missions.' if units
                 else 'Choose the powers (pheromones) you want to play with in strategic missions.')
    elif cat[0] == 'golden':
        n = int(re.search(r'(\d+)$', p.get('CollectionItem', 'x0'))[1] or 0)
        shot = f'Collection/Screenshots/GoldenTortoise/UI_Screen_GoldenTortoise_{max(n - 1, 0)}.png'
        m.update(cat='golden', title=f'Golden beetle #{n}', icon=asset('Collection/UI_Collection_GoldenTortoise.png'), img=asset(shot, kind='shot'),
                 text=loc(f'collectionitem_goldenbeetle{n}_description') or 'Golden tortoise beetle collectible.')
        m['details'].append(('Collection', loc(f'collectionitem_goldenbeetle{n}')))
    elif t == 'BP_CollectionButterfly_C':
        n = int(re.search(r'(\d+)$', p.get('CollectionItem', 'x0'))[1] or 0)
        shot = f'Collection/Screenshots/Butterfly/UI_Screen_Butterfly_{max(n - 1, 0)}.png'
        m.update(cat='butterfly', title=f'Butterfly #{n}', icon=asset('Collection/UI_Collection_Butterfly.png'),
                 img=asset(shot, kind='shot'), text='Collectible butterfly.')
        m['details'].append(('Collection', loc(f'collectionitem_butterfly{n}')))
    elif cat[0] == 'collect':
        ic, sh, name, desc = bestiary_bits('Aphid' if 'Aphid' in t else ('RockScentedAnt' if 'RockScented' in t else 'Worker'))
        m.update(cat='collect', title='Lost ' + ('aphid' if 'Aphid' in t else 'sister'), icon=ic, img=sh, text='Collect to add to your forces.')
    elif cat[0] == 'poi':
        suf = re.sub(r'^BP_(Scan_)?|_C$', '', t)
        sc = SCANS.get(suf)
        if sc:
            m.update(cat='poi', title=loc(f'collectionitem_{sc[2]}', suf), icon=asset(f'Collection/Scans/UI_Scans_{sc[0]}.png'),
                     img=asset(f'Collection/Screenshots/Scan/UI_Screen_Scan_{sc[1]}.png', kind='shot'), text=loc(f'collectionitem_{sc[2]}_description'))
            words = [loc(f'collectionitem_{sc[2]}_word{i}') for i in (1, 2, 3)]
            if any(words):
                m['details'].append(('Scan keywords', ', '.join(w for w in words if w)))
        else:
            m.update(cat='poi', title=suf, icon=asset('Marker/UI_Interrogation.png'))
    elif cat[0] == 'nest':
        clan = p.get('Clan', 'ClanType::Alpha').split('::')[-1]
        nt = p.get('NestType', '').split('::')[-1]
        m.update(cat='nest', title=loc('nesttype_' + nt.lower()) or p.get('MarkerName') or 'Nest', icon=asset(f'HUD/Minimap/Nest/UI_minimap_Faction{clan}.png'))
        m['details'] += [('Owner clan', clan), ('Upgrade slots', p.get('MaxUpgradesCount', '?'))]
        m['ring'] = bm.CLAN_COLORS.get(clan, '#9a9a9a')
    elif cat[0] == 'forage':
        wood = 'Wood' in p.get('ForagingType', '')
        m.update(cat='forage', title=f"{'Wood' if wood else 'Food'} foraging spot", icon=asset(f"HUD/Minimap/Resource/UI_Minimap_{'wood' if wood else 'food'}.png"))
        m['details'] += [('Tier', p.get('ForagingTier', '').split('::')[-1]), ('Amount', p.get('CustomForagingAmount', '?')), ('Gatherers', p.get('AgentsCount', 100))]
        if p.get('CreepsToSpawn'):
            m['details'].append(('Guarded by', p['CreepsToSpawn'].split('::')[-1]))
    elif cat[0] == 'resource':
        kind = re.sub(r'^BP_Resource|_C$|_\d+$', '', t)
        m.update(cat='resource', title=kind, icon=asset(f'Collection/Scans/UI_Scans_{kind}.png') or asset('HUD/Minimap/Resource/UI_Minimap_food.png'))
    else:
        key = creature_from(a)
        if not key:
            return None
        ic, sh, name, desc = bestiary_bits(key)
        is_pred = key in ('SpiderBig', 'SpiderSmall', 'Mantis', 'Hornet', 'Rhino', 'Car') or cat[0] == 'predator'
        what = 'swarm' if 'Swarm' in t else ('spawner' if 'Spawner' in t else ('flight lane' if 'Lane' in t else ''))
        m.update(cat='predator' if is_pred else 'wildlife', title=name + (f' ({what})' if what else ''), icon=ic, img=sh, text=desc)
        if 'SplineSpider' in t:
            m.update(cat='wildlife', title='Spider on a web thread (ambient)', text='Ambient spider dangling on its thread. Species not specified in the level data; shown with the Diadem spider art.')
        if p.get('AmountToSpawn'):
            m['details'].append(('Count', p['AmountToSpawn']))
    if not m['cat']:
        return None
    if a.get('sublevel'):
        m['details'].append(('Sublevel', a['sublevel']))
    m['details'].append(('World X / Y / Z', ' / '.join(f'{v:.0f}' for v in a['loc'])))
    return m


# ---------- page ----------
PAGE = r'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ – Empire of the Ants map</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
 html,body{margin:0;height:100%;background:#15130f;color:#e8e2d6;font-family:Arial,Helvetica,sans-serif}
 #wrap{display:flex;height:100%}
 #side{width:290px;overflow-y:auto;background:#1f1b15;border-right:1px solid #3a3226;padding:14px;box-sizing:border-box}
 #side h1{font-size:19px;margin:6px 0 2px}
 .nav{display:flex;gap:6px} .nav a,.nav span{flex:1;text-align:center;background:#2c261d;color:#e8e2d6;border:1px solid #4a4030;border-radius:4px;padding:4px;font-size:12px;text-decoration:none}
 .nav a:hover{border-color:#7fd1ff;color:#7fd1ff} .nav span{opacity:.35} #side .sub{color:#b9ad97;font-size:12px;margin-bottom:10px}
 #side .desc{font-size:12px;color:#cfc6b4;line-height:1.4;margin:8px 0 12px}
 #side h2{font-size:11px;color:#9d927c;text-transform:uppercase;letter-spacing:.06em;margin:12px 0 6px;font-weight:normal}
 #layers{margin-bottom:6px} .lay{display:flex;align-items:center;gap:8px;padding:4px 6px;border-radius:6px;cursor:pointer;user-select:none;font-size:13px}
 .lay:hover{background:#2c261d} .lay input{accent-color:#7fd1ff;width:15px;height:15px;margin:0 7px 0 6px;cursor:pointer}
 .filters{display:flex;gap:6px;margin-bottom:8px} .filters button{flex:1;background:#2c261d;color:#e8e2d6;border:1px solid #4a4030;border-radius:4px;padding:4px;cursor:pointer;font-size:12px}
 .cat{display:flex;align-items:center;gap:8px;padding:5px 6px;border-radius:6px;cursor:pointer;user-select:none;font-size:13px}
 .cat:hover{background:#2c261d} .cat.off{opacity:.35}
 .cat img{width:26px;height:26px;border-radius:50%;background:#000;border:2px solid var(--c);object-fit:cover}
 .cat .n{margin-left:auto;color:#9d927c;font-size:12px}
 #map{flex:1;background:#2a241b}
 .gi{border-radius:50%;border:2px solid var(--c);background:#111 center/cover no-repeat;box-shadow:0 1px 4px rgba(0,0,0,.7)}
 .leaflet-popup-content-wrapper{background:#1f1b15;color:#e8e2d6;border-radius:8px} .leaflet-popup-tip{background:#1f1b15}
 .leaflet-popup-content{margin:12px 14px;width:300px!important;font-size:13px;line-height:1.4}
 .pp h3{margin:0 0 2px;font-size:16px;display:flex;align-items:center;gap:8px} .pp h3 img{width:32px;height:32px;border-radius:50%;border:2px solid var(--c);background:#000}
 .pp .k{color:#9d927c;font-size:11px;text-transform:uppercase;letter-spacing:.05em}
 .pp .shot{width:100%;border-radius:6px;margin:8px 0}
 .pp .go{display:block;margin:8px 0 2px;padding:6px 8px;border-radius:5px;background:#2c261d;border:1px solid var(--c);color:#e8e2d6;text-decoration:none;font-weight:bold;text-align:center} .pp .go:hover{background:#3a3226}
 .pp .txt{white-space:pre-line;font-style:italic;color:#d8cfbd}
 .pp table{width:100%;border-collapse:collapse;margin-top:8px;font-size:12px} .pp td{padding:2px 0;vertical-align:top} .pp td:first-child{color:#9d927c;width:42%}
 .pp .dlg{max-height:170px;overflow-y:auto;margin-top:8px;border-top:1px solid #3a3226;padding-top:6px}
 .pp .dlg p{margin:3px 0} .pp .npc{color:#e8e2d6} .pp .ans{padding-left:10px;color:#cfc6b4} .pp .you{color:#7fd1ff}
 .leaflet-container a.leaflet-popup-close-button{color:#b9ad97}
 .note{font-size:11px;color:#7d735f;margin-top:14px;line-height:1.4}
</style></head><body><div id="wrap">
<div id="side"><div class="nav">__NAV__</div><h1>__TITLE__</h1><div class="sub">__SUB__</div><div class="desc">__DESC__</div>
<h2>Map layers</h2><div id="layers"></div><h2>Markers</h2>
<div class="filters"><button id="all">Show all</button><button id="none">Hide all</button></div><div id="cats"></div>
<div class="note">__NOTE__</div></div><div id="map"></div></div>
<script>
const DATA = __DATA__;
const CATS = __CATS__;
const map = L.map('map', {crs: L.CRS.Simple, minZoom: -2, maxZoom: 4, zoomSnap: 0.25, attributionControl: false});
const B = [[-__SIZE__, 0], [0, __SIZE__]];
// Map layers (sidebar checkboxes): relief at the bottom, the game's map over it, grid on top.
map.createPane('relief').style.zIndex = 250;
map.createPane('sat').style.zIndex = 255;
map.createPane('mm').style.zIndex = 260;
map.createPane('edges').style.zIndex = 265;
const g = L.layerGroup();
for (let i = 0; i <= __SIZE__; i += 64) {
  L.polyline([[-i, 0], [-i, __SIZE__]], {color: '#3a3226', weight: 1, interactive: false}).addTo(g);
  L.polyline([[0, i], [-__SIZE__, i]], {color: '#3a3226', weight: 1, interactive: false}).addTo(g);
}
const mm = DATA.bg && L.imageOverlay(DATA.bg, B, {pane: 'mm'});
const relief = DATA.terrain && L.imageOverlay(DATA.terrain, B, {pane: 'relief'});
const sat = DATA.sat && L.imageOverlay(DATA.sat, B, {pane: 'sat'});
const edges = DATA.edges && L.imageOverlay(DATA.edges, B, {pane: 'edges', interactive: false});
const LAYERS = [
  sat && {id: 'sat', label: 'Satellite', layer: sat, on: true},
  mm && {id: 'map', label: DATA.regions ? 'Map (territory regions)' : 'Map', layer: mm, on: !sat},
  relief && {id: 'relief', label: 'Relief', layer: relief, on: !sat},
  {id: 'grid', label: 'Grid', layer: g, on: !DATA.bg && !sat},
].filter(Boolean);
// Map + Relief both on: overlay-blend the map onto the relief (map colours, relief shading).
// The blend washes out the map's dark borders, so they are redrawn on top, unblended.
const syncMap = () => {
  const under = (relief && map.hasLayer(relief)) || (sat && map.hasLayer(sat));
  const blend = !DATA.regions && under && mm && map.hasLayer(mm);
  if (!DATA.regions) map.getPane('mm').style.mixBlendMode = blend ? 'overlay' : 'normal';
  if (edges) blend ? edges.addTo(map) : map.removeLayer(edges);
};
const lbox = document.getElementById('layers');
for (const l of LAYERS) {
  if (l.on) l.layer.addTo(map);
  const el = document.createElement('label');
  el.className = 'lay';
  el.innerHTML = `<input type="checkbox"${l.on ? ' checked' : ''}><span>${l.label}</span>`;
  el.querySelector('input').onchange = e => { e.target.checked ? l.layer.addTo(map) : map.removeLayer(l.layer); syncMap(); };
  lbox.appendChild(el);
}
syncMap();
const layers = {};
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
for (const c of CATS) layers[c.id] = L.layerGroup().addTo(map);
for (const m of DATA.markers) {
  const c = CATS.find(x => x.id === m.cat);
  const sz = m.cat === 'wildlife' ? 26 : 34;
  const icon = L.divIcon({className: '', iconSize: [sz, sz], iconAnchor: [sz/2, sz/2], popupAnchor: [0, -sz/2],
    html: `<div class="gi" style="--c:${m.ring || c.color};width:${sz-4}px;height:${sz-4}px;background-image:url('${m.icon || ''}')"></div>`});
  const rows = m.details.map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`).join('');
  const html = `<div class="pp" style="--c:${c.color}"><div class="k">${esc(c.label)}</div>
    <h3>${m.portrait || m.icon ? `<img src="${m.portrait || m.icon}">` : ''}${esc(m.title)}</h3>
    ${m.img ? `<img class="shot" src="${m.img}">` : ''}${m.text ? `<div class="txt">${esc(m.text)}</div>` : ''}
    ${m.link ? `<a class="go" href="${m.link}">Open mission map &rarr;</a>` : ''}
    ${m.extra ? `<div class="dlg">${m.extra}</div>` : ''}<table>${rows}</table></div>`;
  L.marker([m.y, m.x], {icon, title: m.title, riseOnHover: true}).bindPopup(html, {maxWidth: 330}).bindTooltip(esc(m.title), {direction: 'top', offset: [0, -sz/2]}).addTo(layers[m.cat]);
}
const box = document.getElementById('cats');
for (const c of CATS) {
  const n = DATA.markers.filter(m => m.cat === c.id).length;
  if (!n) continue;
  const ic = (DATA.markers.find(m => m.cat === c.id && m.icon) || {}).icon || '';
  const el = document.createElement('div');
  el.className = 'cat'; el.style.setProperty('--c', c.color);
  el.innerHTML = `<img src="${ic}"><span>${esc(c.label)}</span><span class="n">${n}</span>`;
  el.onclick = () => { const on = map.hasLayer(layers[c.id]); on ? map.removeLayer(layers[c.id]) : map.addLayer(layers[c.id]); el.classList.toggle('off', on); };
  box.appendChild(el);
}
document.getElementById('all').onclick = () => { for (const c of CATS) map.addLayer(layers[c.id]); document.querySelectorAll('.cat').forEach(e => e.classList.remove('off')); };
document.getElementById('none').onclick = () => { for (const c of CATS) map.removeLayer(layers[c.id]); document.querySelectorAll('.cat').forEach(e => e.classList.add('off')); };
const pts = DATA.markers.map(m => [m.y, m.x]);
map.fitBounds(DATA.bg ? B : L.latLngBounds(pts).pad(0.08));
</script></body></html>'''


HUBS = {'H1_BelOKan': ('Bel-o-kan', 'Chapter 1 hub'), 'H2_ShaeChuKan': ('Ta-yu-kan', 'Chapter 2 hub'), 'H3_Niziunikan': ('Niziu-ni-kan', 'Chapter 3 hub'),
        'H4_Chlipoukan': ('Chli-pou-kan', 'Chapter 4 hub'), 'H5_Belokan': ('Bel-o-kan', 'Chapter 5 hub'), 'HMP_Belokan': ('Bel-o-kan', 'Multiplayer hub')}
# level file for each LevelType enum (quest givers name missions by LevelType, which can differ from the file name)
BY_LEVELTYPE = {lv['level'].split('::')[-1]: ln for ln, lv in bm.LEVELS.items() if lv.get('level')}
# mission level file -> hub level file whose quest giver launches it. The file prefix is not always the chapter:
# H4M1E1 ("Second hunt") is launched from the Chapter 2 hub and H2M9E6 ("Fourth hunt") from the Chapter 4 hub.
LAUNCHED_FROM = {BY_LEVELTYPE[a['props']['MissionLevel'].split('::')[-1]]: hub
                 for hub in HUBS for a in bm.LEVELS.get(hub, {}).get('actors', [])
                 if a['type'].startswith('BP_QuestProvider') and a['props'].get('MissionLevel', '').split('::')[-1] in BY_LEVELTYPE}


def level_meta(lname):
    """-> (name, subtitle, group, sort key, description html)"""
    if lname in HUBS:
        n, sub = HUBS[lname]
        ch = int(lname[1]) if lname[1].isdigit() else 9
        return n, sub, (f'Chapter {ch}' if ch < 9 else 'Skirmish & multiplayer'), (ch, -1, lname), 'Hub city: explore, talk to quest givers and find collectibles.'
    m = re.match(r'H(\d)M(\d+)', lname)
    if m:
        r = next((r for r in bm.MISSIONS['campaign'] if r['id'] == f'H{m[1]}M{m[2]}'), None)
        if r:
            hub = LAUNCHED_FROM.get(lname)
            if hub and hub[1].isdigit() and int(hub[1]) != r['chapter']:  # chapter = hub that launches it
                ch = int(hub[1])
                r = dict(r, chapter=ch, chapter_name=next(x['chapter_name'] for x in bm.MISSIONS['campaign'] if x['chapter'] == ch))
            extra = ' (Challenge mode)' if 'Challenge' in lname else (' (Hard)' if lname.endswith('_Hard') else '')
            desc = f"<b>{html.escape(r['region'])}</b><br>{html.escape(r['description'])}<br><br>Objective: {html.escape(r['objective'])}"
            grp = 'Challenge mode' if 'Challenge' in lname else f"Chapter {r['chapter']}"
            return r['name'] + extra, f"Chapter {r['chapter']} · {r['chapter_name']} · {r['type']}", grp, (r['chapter'], r['mission'], lname), desc
    for r in bm.MISSIONS['skirmish']:
        if lname.lower().startswith(r['id'].lower() + '_') and r['variant'] == 'Standard':
            return (re.sub(r' I$', '', r['name']), 'Skirmish / multiplayer (standard, fast and slow variants)', 'Skirmish & multiplayer',
                    (9, int(r['id'][3:]), lname), html.escape(f"{r['description']}. {r['objective']}"))
    for r in bm.MISSIONS['coop']:
        if lname.lower() == r['id'].lower():
            return r['name'], r['mode'], 'Co-op & horde', (10, 0, lname), html.escape(r['description'])
    return lname, '', 'Other', (11, 0, lname), ''


def terrain_relief(lv, frame, uv, meshes=True):
    """Shaded heightmap of the level's *_Terrain sublevel in the page frame (frame: world XY -> uv).
    meshes: fall back to the placed ground meshes when there is no Landscape (cave levels).
    Returns (asset url, note) or None."""
    subs = [s for s in lv.get('sublevels', []) if re.search(r'_terrain\d*$', s, re.I)]
    lss = [ls for s in subs for ls in terrain.load(s)]
    n = 1024
    source = 'level heightmap'
    P = np.array([a['loc'] for a in lv['actors'] if a.get('loc') and bm.categorize(a)], float)
    on_landscape = bool(lss)
    if lss and not meshes:  # minimap levels: is the Landscape the ground the markers stand on? (not in H3M3E2 / H3M4E2: mesh ground ~30 m above it)
        dz = np.nanmin([np.abs(terrain._sample(ls, P[:, 0], P[:, 1]) - P[:, 2]) for ls in lss], axis=0)
        if np.isnan(dz).all() or np.nanmedian(dz) > 1200:
            on_landscape = False
            print(f'  [terrain] {lv_name(lv)}: landscape is not the play surface (median marker offset '
                  f'{np.nanmedian(dz) / 100 if not np.isnan(dz).all() else float("nan"):.0f} m), using placed meshes')
    if on_landscape:
        z, detail = terrain.heights(lss, frame, n)
    elif meshes or lss:  # render the placed ground meshes from above (caves; mesh-built ground over a Landscape)
        names = [lv_name(lv)] + lv.get('sublevels', [])
        files = [f for nm in names for f in glob.glob(os.path.join(ROOT, 'props', 'json', '**', nm + '.json'), recursive=True)
                 + glob.glob(os.path.join(ROOT, 'terrain', 'json', '**', nm + '.json'), recursive=True)]
        n = 768
        z = meshrelief.heights(files, frame, n, ceiling=meshrelief.marker_ceiling(P, 300))
        if np.isnan(z).all():
            return None
        detail = ~np.isnan(z)
        if lss:  # Landscape below as the dimmed backdrop where there are no meshes
            zl, _ = terrain.heights(lss, frame, n)
            z = np.where(detail, z, zl)
            source = 'placed ground meshes over the level heightmap (surfaces >3 m above the nearest marker left out)'
        else:
            source = 'placed ground meshes (cave floor; ceilings and surfaces >3 m above the nearest marker left out)'
    else:
        return None
    ij = np.clip((np.asarray(uv) * n).astype(int), 0, n - 1)
    focus = np.zeros((n, n), bool)
    pad = n // 16
    focus[max(ij[:, 1].min() - pad, 0):ij[:, 1].max() + pad, max(ij[:, 0].min() - pad, 0):ij[:, 0].max() + pad] = True
    im = terrain.relief(z, terrain.cm_per_px(frame, n), focus & detail if detail.any() else focus, detail)
    if im is None:
        return None
    dst, url = asset_path('terrain', f'terrain_{lv_name(lv)}.png')
    im.resize((SIZE, SIZE), Image.LANCZOS).save(dst, optimize=True)
    zr = z[focus & ~np.isnan(z)]
    rng = (np.percentile(zr, 98) - np.percentile(zr, 2)) / 100 if zr.size else 0
    return url, f'Terrain relief from the {source} (light = high, dark = low, ≈{rng:.0f} m range).'


def lv_name(lv):
    return os.path.splitext(os.path.basename(lv.get('file', 'level')))[0]


_ORDER = None


def nav_html(lname):
    """Home / Back / Next buttons; Back and Next follow the index order (group, then mission order)."""
    global _ORDER
    if _ORDER is None:
        lvls = [ln for ln, lv in bm.LEVELS.items() if any(a.get('loc') and bm.categorize(a) for a in lv['actors'])]
        meta = {ln: level_meta(ln) for ln in lvls}
        _ORDER = [(ln, meta[ln][0]) for ln in sorted(lvls, key=lambda ln: (GROUPS.index(meta[ln][2]), meta[ln][3]))]
    names = [ln for ln, _ in _ORDER]
    i = names.index(lname) if lname in names else -1
    def btn(j, label):
        if i < 0 or not 0 <= j < len(_ORDER):
            return f'<span>{label}</span>'
        return f'<a href="{html.escape(_ORDER[j][0])}.html" title="{html.escape(_ORDER[j][1])}">{label}</a>'
    return '<a href="../index.html">Home</a>' + btn(i - 1, '&lsaquo; Back') + btn(i + 1, 'Next &rsaquo;')


def build(lname):
    lv = bm.LEVELS[lname]
    acts = [(a, bm.categorize(a)) for a in lv['actors'] if a.get('loc')]
    acts = [(a, c) for a, c in acts if c]
    if not acts:
        return None
    P = np.array([a['loc'][:2] for a, _ in acts], float)
    tex, reg = bm.texture_for(lv['level']) if lv.get('level') else (None, None)
    bg, note, terrain_bg, regions_only, edges_bg = None, '', None, False, None
    width = lv.get('minimap_width')
    if tex and lv.get('minimap_camera') and not width and lv.get('graph', {}).get('size'):
        width = max(lv['graph']['size']['X'], lv['graph']['size']['Y'])  # no ortho width stored: estimate from the nav graph
    if tex and lv.get('minimap_camera') and width:
        key = np.array([a['loc'][:2] for a, c in acts if c[0] in ('nest', 'forage', 'spawn')], float)
        nests = np.array([a['loc'][:2] for a, c in acts if c[0] == 'nest'], float)
        mask = bm.land_mask(tex)
        tf, sc, method, ok = bm.fit(key if len(key) >= 6 else P, mask, lv['minimap_camera']['loc'][:2], width, bm.region_labels(reg, mask.shape[0]), nests)
        if not lv.get('minimap_width'):
            method += '; scale estimated (level stores no minimap width)'
        uv = tf(P)
        im = Image.open(tex).convert('RGBA')
        if reg and os.path.samefile(tex, reg):
            # No rendered minimap: the game points minimapTexture at the territory map (flat colours on opaque white).
            # Key out the white and draw the regions as a translucent overlay so the page background shows through.
            a = np.array(im)
            white = a[..., :3].min(-1) > 225
            a[..., 3] = np.where(white, 0, 90)
            im, reg, regions_only = Image.fromarray(a, 'RGBA'), None, True
            method += '; no rendered minimap in game, territory regions shown'
        if reg:
            r = Image.open(reg).convert('RGBA').resize(im.size)
            r.putalpha(r.split()[3].point(lambda v: int(v * 0.25)))
            im = Image.alpha_composite(im, r)
        im = im.resize((SIZE, SIZE), Image.LANCZOS)
        dst, bg = asset_path('minimap', f'minimap_{lname}.png')
        im.save(dst)
        if not regions_only:
            edges = minimap_edges(im)
            if edges:
                dst, edges_bg = asset_path('edges', f'edges_{lname}.png')
                edges.save(dst, optimize=True)
        note = f'Background: in-game minimap. Alignment: {method} ({sc:.0%}).' + ('' if ok else ' Low confidence, positions approximate.')
        relief = terrain_relief(lv, tf, uv, meshes=False)
    else:
        lo, hi = P.min(0), P.max(0)
        span = max(hi - lo) * 1.1 or 1000
        tf = terrain.square_frame((lo + hi) / 2, span)
        uv = tf(P)
        note = 'The game has no minimap image for this level, so markers are shown on a grid (1 square ≈ {:.0f} m).'.format(span / 16 / 100)
        relief = terrain_relief(lv, tf, uv)
    if relief:
        terrain_bg, tnote = relief
        note += ' ' + tnote
    sat_bg = None
    sdst, surl = asset_path('satellite', f'satellite_{lname}.jpg')
    if SATELLITE:
        im = satellite.render(lv, lname, tf, SIZE, bm.categorize, creature_from)
        if im:
            bgc = Image.new('RGB', im.size, (21, 19, 15))
            bgc.paste(im, mask=im.split()[3])
            bgc.save(sdst, quality=88, optimize=True)
    if os.path.exists(sdst):
        sat_bg = surl
        note += ' Satellite view rendered from the level geometry and textures (canopy above the highest walkable marker removed).'
    markers = []
    for (a, c), (u, v) in zip(acts, uv):
        m = build_marker(a, c)
        if m:
            m['x'], m['y'] = round(float(u) * SIZE, 1), round(-float(v) * SIZE, 1)
            markers.append(m)
    name, sub, group, order, desc = level_meta(lname)
    page = (PAGE.replace('__NAV__', nav_html(lname)).replace('__TITLE__', html.escape(name)).replace('__SUB__', html.escape(f'{sub} · {lname}')).replace('__DESC__', desc)
            .replace('__NOTE__', html.escape(note) + '<br>Icons, screenshots and text from the game files.').replace('__SIZE__', str(SIZE))
            .replace('__CATS__', json.dumps([{'id': i, 'label': l, 'color': c} for i, l, c in CATEGORIES]))
            .replace('__DATA__', json.dumps({'bg': bg, 'edges': edges_bg, 'regions': regions_only, 'terrain': terrain_bg, 'sat': sat_bg, 'markers': markers}, ensure_ascii=False)))
    thumb = make_thumb(lname, bg, terrain_bg, regions_only, edges_bg)
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, lname + '.html')
    open(out, 'w', encoding='utf-8').write(page)
    from collections import Counter
    counts = Counter(m['cat'] for m in markers)
    print(os.path.basename(out), dict(counts))
    return {'note': note, 'level': lname, 'name': name, 'sub': sub, 'group': group, 'order': order, 'bg': bg, 'edges': edges_bg, 'regions': regions_only, 'terrain': terrain_bg, 'thumb': thumb, 'markers': markers, 'counts': counts}


def minimap_edges(im):
    """The minimap's dark region borders (neutral grey-brown lines) as a separate dark, opaque-line layer.
    Overlay-blending the map onto a bright relief washes them out, so the page draws this on top unblended."""
    a = np.asarray(im).astype(int)
    rgb = a[..., :3]
    v = rgb.max(-1)
    line = (rgb.max(-1) - rgb.min(-1) < 25) & (v > 45) & (v < 110) & (a[..., 3] > 200)
    if line.mean() < 0.005:
        return None
    alpha = Image.fromarray((line * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
    out = Image.new('RGBA', im.size, (40, 34, 30, 0))
    out.putalpha(alpha.point(lambda x: int(x * 0.85)))
    return out


def blend_layers(bg, terrain_bg, regions, size, edges=None):
    """The page's default view as an RGB image: relief, with the map overlay-blended onto it (CSS mix-blend-mode:
    overlay) or, for territory regions, drawn translucent over it. bg / terrain_bg: asset urls relative to maps/."""
    base = Image.new('RGBA', (size, size), (42, 36, 27, 255))
    ld = lambda u: Image.open(os.path.join(OUT, u)).convert('RGBA').resize((size, size), Image.LANCZOS)
    if terrain_bg:
        base = Image.alpha_composite(base, ld(terrain_bg))
    if bg:
        top = Image.alpha_composite(Image.new('RGBA', (size, size), (42, 36, 27, 255)), ld(bg)) if not regions else ld(bg)
        if terrain_bg and not regions:
            b = np.asarray(base, float)[..., :3] / 255
            a = np.asarray(top, float)[..., :3] / 255
            ov = np.where(b < .5, 2 * a * b, 1 - 2 * (1 - a) * (1 - b))
            base = Image.fromarray((ov * 255).round().astype(np.uint8), 'RGB').convert('RGBA')
        else:
            base = Image.alpha_composite(base, top)
        if edges and terrain_bg:
            base = Image.alpha_composite(base, ld(edges))
    return base.convert('RGB')


def make_thumb(lname, bg, terrain_bg, regions, edges=None, size=144):
    """Index-card thumbnail (shown at 72 px; 2x for sharp screens). Returns asset url relative to maps/, or None."""
    if not (bg or terrain_bg):
        return None
    dst, url = asset_path('thumbs', f'thumb_{lname}.jpg')
    blend_layers(bg, terrain_bg, regions, size, edges).save(dst, quality=85, optimize=True)
    return url


GROUPS = ['Chapter 1', 'Chapter 2', 'Chapter 3', 'Chapter 4', 'Chapter 5', 'Challenge mode', 'Skirmish & multiplayer', 'Co-op & horde', 'Other']
INDEX_CSS = (
    'body{margin:0;background:#15130f;color:#e8e2d6;font-family:Arial,Helvetica,sans-serif;padding:24px 32px}h1{margin:0 0 4px}p.sub{color:#b9ad97;margin:0 0 18px}'
    'h2{border-bottom:1px solid #3a3226;padding-bottom:6px;margin-top:28px;font-size:18px}'
    '.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:12px}'
    '.card{display:flex;gap:10px;background:#1f1b15;border:1px solid #3a3226;border-radius:8px;padding:8px;text-decoration:none;color:inherit}'
    '.card:hover{border-color:#7fd1ff}.th{width:72px;height:72px;flex:none;border-radius:6px;background:#2a241b center/cover no-repeat}'
    '.tx{display:flex;flex-direction:column;gap:3px;font-size:13px}.tx span{color:#b9ad97;font-size:12px}.tx small{color:#8a7f69;font-size:11px}'
    'a.data{color:#7fd1ff}')


def write_index(entries):
    labels = {i: l for i, l, _ in CATEGORIES}
    body = []
    for g in GROUPS:
        es = sorted((e for e in entries if e['group'] == g), key=lambda e: e['order'])
        if not es:
            continue
        cards = []
        for e in es:
            thumb = f"maps/{e['thumb']}" if e['thumb'] else ''
            stats = ', '.join(f"{n} {labels[c].lower()}" for c, n in e['counts'].most_common()
                              if c in ('golden', 'butterfly', 'poi', 'nest', 'quest', 'predator', 'collect'))
            cards.append(f'<a class="card" href="maps/{html.escape(e["level"])}.html"><div class="th" style="background-image:url(&quot;{thumb}&quot;)"></div>'
                         f'<div class="tx"><b>{html.escape(e["name"])}</b><span>{html.escape(e["sub"])}</span><small>{html.escape(stats)}</small></div></a>')
        body.append(f'<h2>{g}</h2><div class="grid">{"".join(cards)}</div>')
    page = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>Empire of the Ants – interactive maps</title><style>{INDEX_CSS}</style></head><body>'
            '<h1>Empire of the Ants – interactive maps</h1><p class="sub">Nests, resources, creatures, collectibles, quest givers and points of interest '
            'for every level, extracted from the game files. Open a map, then click a marker for details.</p>' + ''.join(body) + '</body></html>')
    open(os.path.join(SITE, 'index.html'), 'w', encoding='utf-8').write(page)


def write_markers_csv(entries):
    import csv
    os.makedirs(os.path.join(SITE, 'data'), exist_ok=True)
    labels = {i: l for i, l, _ in CATEGORIES}
    with open(os.path.join(SITE, 'data', 'markers.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['level', 'map_name', 'category', 'title', 'world_x', 'world_y', 'world_z', 'map_x', 'map_y', 'details', 'description'])
        for e in sorted(entries, key=lambda e: (GROUPS.index(e['group']), e['order'])):
            for m in e['markers']:
                d = dict(m['details'])
                xyz = (d.pop('World X / Y / Z', '') or '').split(' / ') + ['', '', '']
                w.writerow([e['level'], e['name'], labels[m['cat']], m['title'], *xyz[:3], m['x'], -m['y'],
                            '; '.join(f'{k}: {v}' for k, v in d.items()), m['text']])
    with open(os.path.join(SITE, 'data', 'levels.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        cats = [i for i, _, _ in CATEGORIES]
        w.writerow(['level', 'map_name', 'group', 'subtitle', 'background', 'alignment'] + [labels[c] for c in cats])
        for e in sorted(entries, key=lambda e: (GROUPS.index(e['group']), e['order'])):
            kind = ('territory regions' if e['regions'] else 'minimap') if e['bg'] else 'grid'
            w.writerow([e['level'], e['name'], e['group'], e['sub'], kind + (' + terrain relief' if e['terrain'] else ''), e.get('note', '')]
                       + [e['counts'].get(c, 0) for c in cats])


if __name__ == '__main__':
    args = sys.argv[1:]
    if '--out' in args:
        i = args.index('--out')
        set_site(args[i + 1])
        del args[i:i + 2]
    if '--satellite' in args:
        SATELLITE = True
        args.remove('--satellite')
    every = args == ['--all']
    levels = sorted(bm.LEVELS) if every else args
    entries = [e for e in (build(ln) for ln in levels) if e]
    if every:
        write_index(entries)
        write_markers_csv(entries)
        print(len(entries), 'maps ->', SITE)
