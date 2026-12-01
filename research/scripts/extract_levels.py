"""Extract gameplay entities (clans, nests, resources, creatures, collectibles, spawners) with world positions
from the CUE4Parse JSON dumps of mission levels.

Usage: python extract_levels.py   -> writes research/levels.json
"""
import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(ROOT, 'props', 'json', 'Empire', 'Content', 'Levels', 'Game')

SKIP_TYPES = re.compile(r'Component$|^(Model|Level|World|WorldSettings|NavigationSystemModuleConfig|InstancedFoliageActor|'
                        r'StaticMeshActor|LevelStreamingDynamic|LevelStreamingAlwaysLoaded|Brush|Polys|BodySetup|'
                        r'GraphDisablerBox|ScanObjectBubble|PlayerBlocker_C|BP_GraphDisablerBox_C|BlockingVolume|'
                        r'PostProcessVolume|NavMeshBoundsVolume|RecastNavMesh.*|AbstractNavData|Note|ExponentialHeightFog|'
                        r'SkyLight|DirectionalLight|.*Light|SkyAtmosphere|VolumetricCloud|AudioVolume|AmbientSound|'
                        r'BP_Sky.*|WorldDataLayers|WorldPartition.*|LevelBounds|NiagaraActor|DecalActor|.*Sequence.*|'
                        r'MovieScene.*|Default__.*|BP_Water_C|WaterBody.*|LandscapeStreamingProxy|Landscape.*|'
                        r'HLOD.*|Function|SceneCaptureComponent2D|TextRenderActor|CameraActor|BP_MiniMapCamera_C)$')


def is_ref(v):
    return isinstance(v, dict) and 'ObjectName' in v and 'ObjectPath' in v


def simple_props(p):
    out = {}
    for k, v in p.items():
        if k.endswith(']') or k in ('BlueprintCreatedComponents', 'RootComponent', 'DefaultSceneRoot', 'InstanceComponents'):
            continue
        if is_ref(v) and re.search(r'Component|Bubble|Arrow|Capsule|Box|Sphere', v['ObjectName']):
            continue
        if isinstance(v, list) and v and all(is_ref(x) and 'Component' in x['ObjectName'] for x in v):
            continue
        out[k] = v
    return out


def load(path):
    try:
        return json.load(open(path, encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        print('  skip', path, e)
        return []


def root_location(exports, by_outer_name, actor):
    rc = actor.get('Properties', {}).get('RootComponent')
    if not rc:
        return None
    cname = rc['ObjectName'].split('.')[-1].rstrip("'")
    comp = by_outer_name.get((actor['Name'], cname))
    if not comp:
        return None
    loc = comp.get('Properties', {}).get('RelativeLocation')
    if loc is None:
        loc = {'X': 0.0, 'Y': 0.0, 'Z': 0.0}
    rot = comp.get('Properties', {}).get('RelativeRotation', {})
    return [round(loc['X'], 1), round(loc['Y'], 1), round(loc['Z'], 1)], round(rot.get('Yaw', 0.0), 1)


def actors_in(path):
    exports = load(path)
    by_outer_name = {(e.get('Outer'), e['Name']): e for e in exports}
    out = []
    for e in exports:
        t = e['Type']
        if SKIP_TYPES.match(t):
            continue
        p = e.get('Properties') or {}
        if 'RootComponent' not in p and t not in ('BookMark',):
            continue
        rl = root_location(exports, by_outer_name, e)
        out.append({'type': t, 'name': e['Name'], 'loc': rl[0] if rl else None, 'yaw': rl[1] if rl else None, 'props': simple_props(p)})
    return out, exports


def mission_info(exports):
    ml = next((e for e in exports if e['Type'] == 'BP_MissionLevel_C'), None)
    cam = next((e for e in exports if e['Type'] == 'BP_MiniMapCamera_C'), None)
    info = {}
    if ml:
        p = ml['Properties']
        info['level'] = p.get('Level')
        info['minimap_width'] = p.get('MinimapOrthographicWidth')
        info['graph'] = {'loc': p.get('GraphLocation'), 'size': p.get('GraphSize')}
        info['clans'] = [{k: (v['ObjectName'].split("'")[1] if is_ref(v) else v) for k, v in c.items() if k not in ('ShowDebug',)} for c in p.get('ClansSetup', [])]
        info['other'] = {k: v for k, v in simple_props(p).items() if k not in ('ClansSetup', 'GraphLocation', 'GraphSize', 'MinimapOrthographicWidth', 'Level', 'DirectorLayout')}
    if cam:
        by = {(e.get('Outer'), e['Name']): e for e in exports}
        rl = root_location(exports, by, cam)
        cp = cam.get('Properties', {})
        info['minimap_camera'] = {'loc': rl[0] if rl else None, 'yaw': rl[1] if rl else None,
                                  'props': {k: v for k, v in simple_props(cp).items()}}
    return info


def main():
    levels = {}
    mains = sorted(f for f in glob.glob(os.path.join(JS, '*', '*.json')) if os.sep + 'Environments' + os.sep not in f)
    for f in mains:
        name = os.path.basename(f)[:-5]
        actors, exports = actors_in(f)
        info = mission_info(exports)
        # sublevels referenced by this map
        subs = []
        for e in exports:
            if e['Type'] in ('LevelStreamingDynamic', 'LevelStreamingAlwaysLoaded'):
                w = e.get('Properties', {}).get('WorldAsset', {})
                ap = w.get('AssetPathName', '') if isinstance(w, dict) else ''
                if ap:
                    subs.append(ap.split('.')[0])
        for sp in subs:
            rel = sp.replace('/Game/Levels/Game/', '')
            jf = os.path.join(JS, *rel.split('/')) + '.json'
            if os.path.exists(jf):
                a, sub_exports = actors_in(jf)
                for x in a:
                    x['sublevel'] = os.path.basename(sp)
                actors += a
                # the minimap camera / mission actor sometimes lives in a sublevel
                sub_info = mission_info(sub_exports)
                for k, v in sub_info.items():
                    if v and not info.get(k):
                        info[k] = v
        levels[name] = {'file': os.path.relpath(f, JS).replace(os.sep, '/'), 'sublevels': [os.path.basename(s) for s in subs], **info, 'actors': actors}
        print(f'{name}: {len(actors)} actors, {len(subs)} sublevels, clans={len(info.get("clans", []))}')
    json.dump(levels, open(os.path.join(ROOT, 'levels.json'), 'w', encoding='utf-8'), ensure_ascii=False)


if __name__ == '__main__':
    main()
