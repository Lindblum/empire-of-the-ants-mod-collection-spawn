"""Build EotA_Missions.xlsx from missions.json (text) + levels.json (level data) + BP_MissionDatabase."""
import json
import os
import re
from collections import Counter

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
j = json.load(open(os.path.join(ROOT, 'missions.json'), encoding='utf-8'))
LEVELS = json.load(open(os.path.join(ROOT, 'levels.json'), encoding='utf-8'))
DB = json.load(open(os.path.join(ROOT, 'props', 'json', 'Empire', 'Content', 'Blueprints', 'Level', 'BP_MissionDatabase.json'), encoding='utf-8'))[1]['Properties']['Missions']
DBL = {m['MissionLevel']: m for m in DB}
SITE = os.path.join(os.path.dirname(os.path.dirname(ROOT)), 'empire-of-the-ants-maps')
OUT = os.path.join(SITE, 'data', 'EotA_Missions.xlsx')
MAPS_DIR = os.path.join(SITE, 'maps')

F = Font(name='Arial', size=10)
H = Font(name='Arial', size=10, bold=True, color='FFFFFF')
LINK = Font(name='Arial', size=10, color='1F5FBF', underline='single')
HF = PatternFill('solid', fgColor='3B4A2F')
B = Border(bottom=Side(style='thin', color='BFBFBF'))
CH_FILL = ['E8F0DC', 'DCE8F0', 'F0E8DC', 'EDE0F0', 'F0DCDC']
CIV = {'CarpenterAnts': 'Red wood ants', 'Termites': 'Termites', 'BlackAnts': 'Black ants', 'Other': 'Other'}
CREATURE_NAMES = [(r'DiademSpider|Diadem_Spider', 'Diadem spider'), (r'JumpingSpider', 'Jumping spider'), (r'SplineSpider', 'Web spider (ambient)'),
                  (r'Mantis', 'Mantis'), (r'Hornet', 'Hornet'), (r'Wasp', 'Wasps'), (r'DragonFly', 'Dragonflies'), (r'Ladybug', 'Ladybugs'),
                  (r'Bumblebee', 'Bumblebees'), (r'Butterfly', 'Butterflies'), (r'Firefl', 'Fireflies'), (r'WaterStrider', 'Water striders'),
                  (r'GlowWorm', 'Glow worms'), (r'Rhino', 'Rhinoceros beetle'), (r'DorBeetle', 'Dor beetle'), (r'Paussus', 'Paussus'),
                  (r'Firebug', 'Firebugs'), (r'Aphid', 'Aphids'), (r'Snail', 'Snail'), (r'Slug', 'Slug'), (r'Pillbug', 'Pillbugs'),
                  (r'PotatoBeetle', 'Colorado beetle'), (r'BP_Car', 'Car ("Guardian of the edge of the world")')]


def short(v):
    return v.split('::')[-1] if isinstance(v, str) else v


def level_summary(level_names):
    """Aggregate level data for the given level files."""
    s = {'player': [], 'enemies': [], 'allies': [], 'nests': Counter(), 'forage': Counter(), 'guards': Counter(), 'creatures': set(),
         'golden': 0, 'poi': 0, 'collect': 0, 'weather': '', 'reward': '', 'maps': [], 'enemy_civs': []}
    for ln in level_names:
        lv = LEVELS.get(ln)
        if not lv:
            continue
        if os.path.exists(os.path.join(MAPS_DIR, ln + '.html')):
            s['maps'].append(ln + '.html')
        clans = lv.get('clans', [])
        human = [c for c in clans if short(c.get('PlayerType')) == 'Human']
        palliance = human[0]['Alliance'] if human else None
        for c in clans:
            civ = CIV.get(short(c.get('Civilization')), short(c.get('Civilization')))
            late = '' if c.get('StartEnabled', True) else '; joins during the mission'
            lo = re.sub(r'_C$', '', str(c.get('ClanLoadoutClass') or '')).replace('BlueprintGeneratedClass', '')
            if short(c.get('PlayerType')) == 'Human':
                s['player'].append(f"{civ}; loadout {lo or '-'}; start tier {c.get('StartTier')}; {c.get('StartFoodAmount')} food / {c.get('StartWoodAmount')} wood")
            elif c.get('Clan') == 'ClanType::Neutral' or short(c.get('PlayerType')) == 'None':
                continue
            else:
                kind = 'scripted' if short(c.get('PlayerType')) == 'Scripted' else f"AI {short(c.get('Personality'))}, wisdom {short(c.get('Wisdom'))}, think {short(c.get('ThinkSpeed'))}"
                desc = (f"{civ} (clan {short(c['Clan'])}; {kind}; start tier {c.get('StartTier')}; {c.get('ArmyCount')} armies; loadout {lo or '-'}{late})")
                if palliance and c.get('Alliance') == palliance:
                    s['allies'].append(desc)
                else:
                    s['enemies'].append(desc)
                    s['enemy_civs'].append(civ)
                    s.setdefault('enemy_default_civ', []).append(short(c.get('Civilization')) == 'CarpenterAnts')
        owner_kind = {}
        for c in clans:
            k = 'player' if short(c.get('PlayerType')) == 'Human' else ('ally' if palliance and c.get('Alliance') == palliance else 'enemy')
            owner_kind[c['Clan']] = k
        blob_types = []
        for a in lv['actors']:
            t, p = a['type'], a['props']
            if t == 'BP_Nest_C':
                s['nests'][owner_kind.get(p.get('Clan', 'ClanType::Alpha'), 'neutral')] += 1  # omitted Clan = default Alpha (player)
            elif t == 'ForagingFoodProvider_C':
                s['forage'][short(p.get('ForagingType', 'EResourceType::Food'))] += 1
                if p.get('CreepsToSpawn'):
                    s['guards'][short(p['CreepsToSpawn'])] += 1
            elif t == 'BP_GoldenBeetle_C':
                s['golden'] += 1
            elif re.match(r'BP_(Scan_|Football|DeerHorn)', t):
                s['poi'] += 1
            elif t.startswith('BP_Collect'):
                s['collect'] += 1
            blob_types.append(t + ' ' + json.dumps(p))
        blob = ' '.join(blob_types)
        for pat, nm in CREATURE_NAMES:
            if re.search(pat, blob):
                s['creatures'].add(nm)
        m = DBL.get(lv.get('level'))
        if m:
            w = m['WeatherConditions']
            s['weather'] = ', '.join(short(w[k]) for k in ('Temperature', 'Humidity', 'Luminosity'))
            s['reward'] = m.get('rewardPoint') or ''
    for k in ('player', 'enemies', 'allies'):
        s[k] = list(dict.fromkeys(s[k]))
    return s


def fmt_counter(c, order=None):
    keys = order or sorted(c)
    return ', '.join(f'{c[k]} {k}' for k in keys if c.get(k))


def sheet(wb, title, headers, rows, widths, fills=None, link_col=None, freeze='C2'):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for c in ws[1]:
        c.font, c.fill, c.alignment = H, HF, Alignment(wrap_text=True, vertical='center')
    for i, r in enumerate(rows):
        ws.append(r)
        for c in ws[ws.max_row]:
            c.font, c.border = F, B
            c.alignment = Alignment(wrap_text=True, vertical='top')
            if fills:
                c.fill = PatternFill('solid', fgColor=fills[i])
        if link_col is not None:
            cell = ws.cell(row=ws.max_row, column=link_col)
            if cell.value:
                first = str(cell.value).split('\n')[0]
                cell.hyperlink = f'../maps/{first}'
                cell.font = LINK
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = freeze
    ws.auto_filter.ref = ws.dimensions
    ws.row_dimensions[1].height = 42
    return ws


def text_enemy(r):
    c = {}
    for e in r['enemies_in_text']:
        m = re.match(r'(.*) \((\d+)\)$', e)
        c[m[1]] = int(m[2])
    best = [(c[k], k) for k in ('Termites', 'Black ants', 'Traitor ants', 'Rebels (Ta-yu-ni & allies)', 'Hornets') if k in c]
    return (max(best)[1] + ' (from dialogue)') if best else ''


def main():
    wb = Workbook()
    wb.remove(wb.active)
    J = lambda x: ', '.join(x) if x else ''  # noqa: E731
    camp = j['campaign']
    rows = []
    for r in camp:
        s = level_summary(r['map_files'])
        said = text_enemy(r).replace(' (from dialogue)', '')
        if s['enemy_civs']:
            civs = list(dict.fromkeys(s['enemy_civs']))
            all_default = all(s.get('enemy_default_civ', [False]))
            if r['chapter'] == 5:
                civs = [c.replace('Red wood ants', 'Red wood ants (Ta-yu-ni rebels)') for c in civs]
            elif all_default and civs == ['Red wood ants'] and said:
                civs = [f'{said} (per dialogue; level data only has the default civilization)']
            main_enemy = ' + '.join(civs)
        else:
            main_enemy = text_enemy(r) or ('None (no enemy clan)' if r['map_files'] else '')
        guards = fmt_counter(s['guards'])
        rows.append([r['chapter'], r['chapter_name'], r['mission'], r['id'], r['name'], r['type'], r['region'], r['description'], r['objective'],
                     '\n'.join(dict.fromkeys(r['objectives'])), r['briefing'], main_enemy, '\n'.join(s['enemies']), '\n'.join(s['allies']),
                     '\n'.join(s['player']), fmt_counter(s['nests'], ['player', 'enemy', 'ally', 'neutral']), fmt_counter(s['forage']),
                     guards, ', '.join(sorted(s['creatures'])), s['golden'] or '', s['poi'] or '', s['weather'],
                     'Yes' if r['challenge_mode'] else '', J(r['map_files']) or '(no map in game files - cut?)', '\n'.join(s['maps'])])
    headers = ['Chapter', 'Chapter (hub city)', 'Mission #', 'Mission ID', 'Mission name', 'Type', 'Region', 'Description', 'Starting objective',
               'All objectives', 'Briefing (intro dialogue)', 'Main enemy', 'Enemy clans (AI setup)', 'Allied AI clans', 'Player setup',
               'Nests at start (by owner)', 'Foraging spots', 'Foraging spots guarded by', 'Creatures in level', 'Golden beetles',
               'Points of interest', 'Weather (temp, humidity, light)', 'Challenge mode', 'Level file(s)', 'Interactive map']
    sheet(wb, 'Campaign', headers, rows, [8, 14, 8, 9, 24, 12, 22, 36, 32, 40, 60, 22, 48, 40, 40, 22, 16, 22, 34, 9, 9, 22, 10, 26, 26],
          [CH_FILL[r['chapter'] - 1] for r in camp], link_col=len(headers), freeze='F2')

    sk_rows = []
    for r in j['skirmish']:
        s = level_summary(r['map_files'])
        sk_rows.append([r['id'], r['name'], r['variant'], r['description'], r['objective'], fmt_counter(s['nests'], ['player', 'enemy', 'ally', 'neutral']),
                        fmt_counter(s['forage']), fmt_counter(s['guards']), ', '.join(sorted(s['creatures'])), J(r['map_files']), '\n'.join(s['maps'])])
    sheet(wb, 'Skirmish & Multiplayer', ['Map ID', 'Map name', 'Variant', 'Description', 'Objective', 'Nests', 'Foraging spots', 'Foraging spots guarded by',
                                         'Creatures in level', 'Level file(s)', 'Interactive map'], sk_rows, [14, 26, 10, 30, 34, 22, 16, 22, 34, 26, 26], link_col=11)
    co_rows = []
    for r in j['coop']:
        s = level_summary(r['map_files'])
        co_rows.append([r['id'], r['name'], r['mode'], r['description'], fmt_counter(s['nests'], ['player', 'enemy', 'ally', 'neutral']),
                        fmt_counter(s['forage']), ', '.join(sorted(s['creatures'])), J(r['map_files']), '\n'.join(s['maps'])])
    sheet(wb, 'Co-op & Horde', ['Map ID', 'Map name', 'Mode', 'Description', 'Nests', 'Foraging spots', 'Creatures in level', 'Level file(s)', 'Interactive map'],
          co_rows, [16, 24, 20, 44, 22, 16, 34, 20, 26], link_col=9)

    ws = wb.create_sheet('Notes')
    notes = ['Source: extracted from the installed game (Empire/Content/Paks), 2026-11-09.',
             'Names, regions, descriptions, objectives, briefings: Empire/Content/TextData/Empire_Localization.txt (English column).',
             'Chapters = campaign hubs: 1 Bel-o-kan, 2 Ta-yu-kan, 3 Niziu-ni-kan, 4 Chli-pou-kan, 5 Bel-o-kan (return).',
             "Main enemy / enemy clans / allies / player setup: the level's BP_MissionLevel ClansSetup (civilization, AI personality, wisdom, think speed, start tier, army count, loadout). "
             "'(from dialogue)' = the level has no enemy clan configured, so the faction named most in the mission's dialogue is shown instead.",
             "Clans marked 'joins during the mission' are configured but switched on later by the mission script (e.g. reinforcements). "
             "'Red wood ants' is also the default civilization value, so outside chapter 5 an enemy clan left at that default is shown with the faction named in the dialogue instead.",
             "Chapter 5 'Red wood ants' enemies are the rebel colonies (Ta-yu-ni and her allies) - same civilization as the player.",
             'Nests: nests placed in the level at start, by owner (player / enemy / allied AI / neutral = capturable). A nest with no owner stored in the level file uses the class default, clan Alpha = the player.',
             'Levels with two files (e.g. H5M5 normal + Hard) are combined; nest counts add up both files.',
             'Foraging spots: food and wood gathering sites; "guarded by" = the creature that spawns to defend them.',
             'Creatures in level: creatures placed or spawned in the level and its sublevels, including ambient wildlife.',
             'Weather and reward points: BP_MissionDatabase. Interactive map: link to the HTML map in ../maps (open with a browser).',
             "Some internal IDs differ between files (e.g. H5M2E1 vs H5M2E2; 'Second hunt'/'Fourth hunt' are swapped between H2M9 and H4M1 in mission-provider strings). The mission-name strings are used here.",
             "H4M2 'Spotting spiders' has text but no map file in the game, so it is probably cut content."]
    for n in notes:
        ws.append([n])
    for c in ws['A']:
        c.font, c.alignment = F, Alignment(wrap_text=True, vertical='top')
    ws.column_dimensions['A'].width = 140
    wb.save(OUT)
    print(OUT, len(rows), len(sk_rows), len(co_rows))


if __name__ == '__main__':
    main()
