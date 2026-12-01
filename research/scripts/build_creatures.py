"""Build the creature table (EotA_Creatures.xlsx) from bestiary text, unit stats, upgrade costs and level data."""
import json
import os
import re
from collections import defaultdict

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM = os.path.join(ROOT, 'props', 'json', 'Empire', 'Content', 'Data', 'Simulation')
L = json.load(open(os.path.join(ROOT, 'loc_en.json'), encoding='utf-8'))
LK = {k.lower(): v for k, v in L.items()}
units = json.load(open(os.path.join(SIM, 'PVE', 'PVEUnitStats.json')))[0]['Rows']
upgrades = json.load(open(os.path.join(SIM, 'PVE', 'PVEUpgradeStats.json')))[0]['Rows']
powers_loc = {k[len('unitpower_'):-len('_name')]: v for k, v in LK.items() if k.startswith('unitpower_') and k.endswith('_name')}
levels_path = os.path.join(ROOT, 'levels.json')
LEVELS = json.load(open(levels_path, encoding='utf-8')) if os.path.exists(levels_path) else {}


def clean(s):
    return re.sub(r'<[^>]*>', '', (s or '')).replace('\\n', '\n').replace('<n>', '\n').strip()


# (bestiary order, loc key, group, unit types, actor-name patterns that place it in a level, asset folder)
C = [
    (1, 'worker', 'Red wood ants (Bel-o-kan)', ['T1WorkerAnt', 'T2WorkerAnt', 'T3WorkerAnt'], [], 'WorkerAnt'),
    (2, 'warrior', 'Red wood ants (Bel-o-kan)', ['T1WarriorAnt', 'T2WarriorAnt', 'T3WarriorAnt'], [], 'WarriorAnt'),
    (3, 'gunner', 'Red wood ants (Bel-o-kan)', ['T1GunnerAnt', 'T2GunnerAnt', 'T3GunnerAnt'], [], 'AcidAnt'),
    (4, 'nestguard', 'Red wood ants (Bel-o-kan)', ['T1NestGuard', 'T2NestGuard', 'T3NestGuard', 'T1NestGunner', 'T2NestGunner', 'T3NestGunner'], [], 'NestGuard'),
    (5, 'workertermite', 'Termites', ['T1WorkerTermite', 'T2WorkerTermite', 'T3WorkerTermite'], [], 'TermiteWorker'),
    (6, 'warriortermite', 'Termites', ['T1WarriorTermite', 'T2WarriorTermite', 'T3WarriorTermite'], [], 'TermiteWarrior'),
    (7, 'gunnertermite', 'Termites', ['T1GunnerTermite', 'T2GunnerTermite', 'T3GunnerTermite'], [], 'TermiteGunner'),
    (8, 'nestguardtermite', 'Termites', [], [], ''),
    (9, 'workerblackant', 'Black ants', ['T1WorkerBlackAnt', 'T2WorkerBlackAnt', 'T3WorkerBlackAnt'], [], 'BlackAnt_Worker'),
    (10, 'warriorblackant', 'Black ants', ['T1WarriorBlackAnt', 'T2WarriorBlackAnt', 'T3WarriorBlackAnt'], [], 'BlackAnt_Warrior'),
    (11, 'gunnerblackant', 'Black ants', ['T1GunnerBlackAnt', 'T2GunnerBlackAnt', 'T3GunnerBlackAnt'], [], 'BlackAnt_Acid'),
    (12, 'nestguardblackant', 'Black ants', [], [], ''),
    (13, 'rockscentedant', 'Characters & queens', [], [r'RockScented'], ''),
    (14, 'belokiukiuni', 'Characters & queens', [], [r'QuestProvider_Queen'], 'Ant_Queen'),
    (15, 'tayuni', 'Characters & queens', [], [], 'Ant_Queen'),
    (16, 'blackantqueen', 'Characters & queens', [], [], 'Ant_Queen'),
    (17, 'chlipouni', 'Characters & queens', [], [], 'Ant_Queen'),
    (18, 'paussus', 'Beetles & allies', ['Paussus'], [r'Paussus'], 'Paussus'),
    (19, 'rosechafer', 'Beetles & allies', ['RoseChafer'], [], 'GreenRoseChafer'),
    (20, 'dorbeetle', 'Beetles & allies', ['DorBeetle'], [r'DorBeetle'], 'DorBeetle'),
    (21, 'rhino', 'Beetles & allies', ['Rhino'], [r'Rhino'], 'RhinocerosBeetle'),
    (22, 'goldentortoise', 'Collectibles', [], [r'GoldenBeetle'], 'GoldenTortoise'),
    (23, 'ladybug', 'Pests & prey', ['Ladybug'], [r'Ladybug'], 'Ladybug'),
    (24, 'firebug', 'Pests & prey', ['Firebug'], [r'Firebug'], 'FireBug'),
    (25, 'pillbug', 'Pests & prey', ['Pillbug'], [r'Pillbug'], 'Pillbug'),
    (26, 'waterstrider', 'Ambient wildlife', [], [r'WaterStrider'], 'WaterStrider'),
    (27, 'aphids', 'Support creatures', ['Aphid'], [r'Aphid'], 'Aphid'),
    (28, 'snail', 'Support creatures', ['Snail'], [r'Snail'], 'Snail'),
    (29, 'slug', 'Pests & prey', ['Slug'], [r'Slug'], 'EuropeanSlug'),
    (30, 'glowworm', 'Ambient wildlife', [], [r'GlowWorm'], 'GlowWorm'),
    (31, 'firefly', 'Ambient wildlife', [], [r'Firefl'], ''),
    (32, 'dragonfly', 'Ambient wildlife', [], [r'DragonFly'], 'Dragonfly'),
    (33, 'butterfly', 'Ambient wildlife', [], [r'Butterfly'], ''),
    (34, 'bumblebee', 'Ambient wildlife', [], [r'Bumblebee'], 'Bumblebee'),
    (35, 'hornet', 'Super predators & beasts', ['Hornet'], [r'Hornet'], 'BaldFacedHornet'),
    (36, 'wasp', 'Ambient wildlife', [], [r'Wasp'], 'Wasp'),
    (37, 'mantis', 'Super predators & beasts', ['MantisBig', 'MantisSmall', 'PlayerMantis'], [r'Mantis'], 'Mantis'),
    (38, 'spiderbig', 'Super predators & beasts', ['SpiderBig'], [r'DiademSpider|Diadem_Spider'], 'Diadem_Spider'),
    (39, 'spidersmall', 'Super predators & beasts', ['SpiderSmall'], [r'BabyDiadem'], 'BabyDiademSpider'),
    (40, 'jumpingspider', 'Ambient wildlife', [], [r'JumpingSpider'], 'JumpingSpider'),
    (41, 'car', 'Other', [], [r'BP_Car'], ''),
    (None, 'coloradobeetle', 'Beetles & allies', ['PotatoBeetle'], [r'PotatoBeetle'], ''),
    (None, 'termitequeen', 'Characters & queens', [], [], ''),
    (None, 'fly', 'Ambient wildlife', [], [], ''),
    (None, 'caterpillar', 'Ambient wildlife', [], [], ''),
    (None, None, 'Structures', ['Wall'], [], ''),
]
CIV_UNITS = {'Civilization::CarpenterAnts': 'Ant', 'Civilization::Termites': 'Termite', 'Civilization::BlackAnts': 'BlackAnt'}


def mission_id(level_name):
    m = re.match(r'(H\d)M(\d+)', level_name)
    if m:
        return f'{m[1]}M{m[2]}' + (' (challenge)' if 'Challenge' in level_name else '')
    return level_name


def presence():
    """creature key -> set of mission IDs where it is placed, spawned or fielded by a clan."""
    pres = defaultdict(set)
    for lname, lv in LEVELS.items():
        mid = mission_id(lname)
        blob = ' '.join(a['type'] + ' ' + a['name'] + ' ' + json.dumps(a['props']) for a in lv['actors'])
        for (_, key, _, uts, pats, _) in C:
            k = key or 'wall'
            if any(re.search(p, blob) for p in pats):
                pres[k].add(mid)
            if any(re.search(r'UnitType::' + u + r'\b', blob) for u in uts):
                pres[k].add(mid)
        for clan in lv.get('clans', []):
            suffix = CIV_UNITS.get(clan.get('Civilization'))
            if suffix:
                for (_, key, _, uts, _, _) in C:
                    if any(u.endswith(suffix) and u[2:-len(suffix)] in ('Worker', 'Warrior', 'Gunner') for u in uts):
                        pres[key].add(mid)
    return pres


def upgrade_for(ut):
    for name, r in upgrades.items():
        if r.get('TypeUnit') == f'UnitType::{ut}':
            return name, r
    return None, None


def main():
    pres = presence()
    rows = []
    for (num, key, group, uts, _, asset) in C:
        name = clean(LK.get(f'collectionitem_{key}', '')) if key else 'Wall'
        desc = clean(LK.get(f'collectionitem_{key}_description', '')) if key else 'Defensive barrier built at nests.'
        stats = [units[u] for u in uts if u in units]
        tiers = sorted({s['Tier'] for s in stats})
        cat = sorted({s['Category'].split('::')[1] for s in stats})
        pw = sorted({p.split('::')[1] for s in stats for p in s['Powers'] if p != 'UnitPowerType::None'})
        def rng(field):
            vals = sorted({s[field] for s in stats})
            return '' if not vals else (str(vals[0]) if len(vals) == 1 else f'{vals[0]}–{vals[-1]}')
        recruit = []
        for u in uts:
            un, ur = upgrade_for(u)
            if ur:
                cost = ' + '.join(x for x in (f"{ur['FoodCost']} food" if ur['FoodCost'] else '', f"{ur['WoodCost']} wood" if ur['WoodCost'] else '') if x) or 'free'
                recruit.append(f"{u}: T{ur['Tier']}, {cost}, {ur['BuildTime']:g}s, {ur['NumberOfChambers']} chamber(s)")
        rows.append([num, name, group, desc, ', '.join(uts), ', '.join(cat), ', '.join(f'T{t}' for t in tiers),
                     rng('Movement'), rng('MaxAgents'), rng('Moral'), rng('Cohesion'), rng('MeleeSlotsNumber'), rng('RegenCost'), rng('RegenTimer'),
                     ', '.join(pw), '\n'.join(recruit), ', '.join(sorted(pres.get(key or 'wall', []))), asset])
    write(rows)


def write(rows):
    F = Font(name='Arial', size=10)
    H = Font(name='Arial', size=10, bold=True, color='FFFFFF')
    HF = PatternFill('solid', fgColor='3B4A2F')
    B = Border(bottom=Side(style='thin', color='BFBFBF'))
    groups = ['Red wood ants (Bel-o-kan)', 'Termites', 'Black ants', 'Characters & queens', 'Super predators & beasts', 'Beetles & allies', 'Support creatures', 'Pests & prey', 'Ambient wildlife', 'Collectibles', 'Structures', 'Other']
    fills = ['F3E4E0', 'EFE6D8', 'E3E3E3', 'EDE0F0', 'F0DCDC', 'E8F0DC', 'DCE8F0', 'F5F0D8', 'E0F0EC', 'FFF6CC', 'EEEEEE', 'F7F7F7']
    gfill = dict(zip(groups, fills))
    headers = ['Bestiary #', 'Creature', 'Group', 'Bestiary description', 'Internal unit types', 'Unit category', 'Tiers', 'Movement speed',
               'Max agents (legion size)', 'Morale', 'Cohesion', 'Melee slots', 'Regen cost (food)', 'Regen time (s)', 'Powers',
               'Recruitment (upgrade tier, cost, build time, chambers)', 'Appears in levels', 'Art asset folder (Assets/Animalia)']
    wb = Workbook()
    ws = wb.active
    ws.title = 'Creatures'
    ws.append(headers)
    for c in ws[1]:
        c.font, c.fill, c.alignment = H, HF, Alignment(wrap_text=True, vertical='center')
    rows.sort(key=lambda r: (groups.index(r[2]), r[0] if r[0] is not None else 99))
    for r in rows:
        ws.append(r)
        for c in ws[ws.max_row]:
            c.font, c.border = F, B
            c.alignment = Alignment(wrap_text=True, vertical='top')
            c.fill = PatternFill('solid', fgColor=gfill[r[2]])
    for i, w in enumerate([9, 22, 22, 50, 30, 12, 9, 10, 11, 8, 9, 8, 10, 9, 26, 44, 40, 20], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = 'C2'
    ws.auto_filter.ref = ws.dimensions
    ws.row_dimensions[1].height = 42
    n = wb.create_sheet('Notes')
    for t in ['Source: extracted from the installed game files (Empire/Content/Paks), 2026-11-09.',
              'Creatures: the in-game bestiary list (CollectionItem enum, entries 1-41) plus units/creatures that exist in data but not in the bestiary (Colorado beetle, termite queen, fly, caterpillar, wall).',
              'Names and descriptions: Empire_Localization.txt (English). Stats: Data/Simulation/PVE/PVEUnitStats (PVP values are identical).',
              'Ranges (e.g. 100–150) span the unit tiers or variants listed in "Internal unit types".',
              'Recruitment: the upgrade that unlocks the unit for the player (Data/Simulation/PVE/PVEUpgradeStats). Blank = cannot be recruited.',
              'Appears in levels: the creature is placed or spawned in the level, guards a foraging spot, or is fielded by a clan of that civilization. Hub levels (e.g. H1_BelOKan) are the walkable home cities.',
              'Ambient wildlife (butterflies, wasps, dragonflies...) are scenery driven by the "BreathingWorld" system and cannot be fought as units.']:
        n.append([t])
    for c in n['A']:
        c.font, c.alignment = F, Alignment(wrap_text=True)
    n.column_dimensions['A'].width = 140
    out = os.path.join(os.path.dirname(os.path.dirname(ROOT)), 'empire-of-the-ants-maps', 'data', 'EotA_Creatures.xlsx')
    wb.save(out)
    print(out, len(rows), 'creatures')


if __name__ == '__main__':
    main()
