import json,re,os,glob,collections
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d=json.load(open(os.path.join(ROOT,'loc_en.json'),encoding='utf-8'))
L={k.lower():v for k,v in d.items()}
LV=os.path.join(ROOT,'raw/Empire/Content/Levels/Game')
def strs(f):
    b=open(f,'rb').read(); return b.decode('latin1')
def clean(s): return re.sub(r'<[^>]*>','',s or '').replace('<n>',' ').strip()

HUB={1:'Bel-o-kan',2:'Ta-yu-kan',3:'Niziu-ni-kan',4:'Chli-pou-kan',5:'Bel-o-kan'}
# map files per mission number
maps={}
for f in sorted(glob.glob(LV+'/HUB[1-5]/H[1-5]M*.umap')):
    n=os.path.basename(f)[:-5]; m=re.match(r'H(\d)M(\d+)',n); maps.setdefault((int(m[1]),int(m[2])),[]).append(n)
ids=set(maps)
for k in L:
    m=re.match(r'missionprovider_h(\d)m(\d+)',k)
    if m: ids.add((int(m[1]),int(m[2])))

FACTIONS=[('Termites',r'termites?'),('Rebels (Ta-yu-ni & allies)',r"rebels?|Ta-yu-ni's and her allies|Ta-yu-ni's (?:forces|army|troops|allies)"),('Black ants',r'black ants?'),('Traitor ants',r'traitors?'),('Wood ants',r'wood ants?'),('Yellow ants',r'yellow ants?'),('Hornets',r'hornets?'),('Wasps',r'wasps?'),('Spiders',r'spiders?'),('Mantis',r'mantis(?:es)?'),('Scorpions',r'scorpions?')]
CREATURES=[('Diadem spider',r'Diadem_?Spider|SpiderBig'),('Jumping spider',r'JumpingSpider'),('Spider (spline/web)',r'SplineSpider|Spider_Web'),('Mantis',r'Mantis(?!06)'),('Wasps',r'Wasp'),('Hornets',r'Hornet'),('Dragonflies',r'DragonFly'),('Ladybugs',r'Ladybug'),('Golden beetle',r'GoldenBeetle'),('Rhino beetle',r'Rhino'),('Firebugs',r'Firebug'),('Aphids',r'Aphid'),('Snail',r'Snail'),('Butterflies',r'Butterfl'),('Fireflies',r'Firefl'),('Termite patrols',r'Termite\w*Patrol|TermitePatrol|Termite_'),('Dor beetle',r'DorBeetle'),('Paussus',r'Paussus|Paussy')]

def sublevels(name, hub):
    f=os.path.join(LV,f'HUB{hub}',name+'.umap'); s=strs(f)
    subs=set(re.findall(r'/Game/Levels/Game/(HUB\w+/Environments/[\w/]+?)(?=/Game|/Script|[^\w/]|$)',s))
    out=[f]
    for p in subs:
        q=os.path.join(LV,p+'.umap')
        if os.path.exists(q): out.append(q)
    return out

rows=[]
for hub,mn in sorted(ids):
    pre=f'h{hub}m{mn}'
    keys={k:v for k,v in L.items() if re.match(pre+r'(?!\d)',k)}
    def first(pat):
        for k,v in L.items():
            if re.fullmatch(pat,k): return clean(v)
        return ''
    name=first(rf'missionname_{pre}(e\d+)?_\w+') or first(rf'missionprovider_{pre}(e\d+)?(_tutorial\w+)?')
    if hub==1:
        name={1:L.get('missionname_spring_tutorial_exploration'),2:L.get('missionname_spring_tutorial_tactic'),3:L.get('missionname_spring_tutorial_information'),4:L.get('missionname_spring_tutorial_economy')}.get(mn,name)
    mapnames=maps.get((hub,mn),[])
    mtype=''
    for t in ['Traversal','Exploration','Tactic','Strategic','Combat']:
        if any(t.lower() in m.lower() for m in mapnames) or re.search(t.lower(),' '.join(k for k in L if k.startswith('missionname_'+pre))): mtype=t; break
    if not mtype and mapnames and re.search(r'E1$',mapnames[0]): mtype='Exploration'
    region=first(rf'{pre}(e\d+)?_initial_sequence_map_name')
    desc=first(rf'{pre}(e\d+)?_initial_sequence_map_description')
    obj=first(rf'{pre}(e\d+)?_initial_sequence_objective')
    objs=[clean(v) for k,v in keys.items() if re.fullmatch(pre+r'(e\d+)?_objective\d+(_\d+)?',k)]
    text=' '.join(clean(v) for v in keys.values())
    fac=[(n,len(re.findall(r'\b'+p+r'\b',text,re.I))) for n,p in FACTIONS]
    fac=[f'{n} ({c})' for n,c in sorted(fac,key=lambda x:-x[1]) if c]
    # nests
    nk=[k for k in L if k.startswith('nesttype_'+pre) and not re.match(r'nesttype_'+pre+r'\d',k)]
    enemy_nests=sorted({clean(L[k]) for k in nk if re.search(r'enem|_e\d+_',k)})
    neutral=sum(1 for k in nk if 'neutral' in k)
    # creatures in map files
    crit=collections.Counter()
    for m in mapnames:
        for f in sublevels(m,hub):
            s=strs(f)
            for n,p in CREATURES:
                if re.search(p,s): crit[n]+=1
    loadouts=[os.path.basename(f)[:-7] for f in glob.glob(os.path.join(ROOT,'raw/Empire/Content/Blueprints/Level/Loadout/ClanLoadouts/*.uasset')) if re.search(rf'_H{hub}M{mn}(?!\d)',os.path.basename(f),re.I)]
    intro=[clean(v) for k,v in sorted(((k,v) for k,v in keys.items() if re.fullmatch(pre+r'(e\d+)?(_[a-z]+)?_intro_\d+',k)),key=lambda kv:int(re.search(r'(\d+)$',kv[0])[1]))]
    chal=any(re.fullmatch(pre+r'(e\d+)?_challengemode',k) for k in L)
    rows.append(dict(briefing=' '.join(x for x in intro if 'restart' not in x.lower()),challenge_mode=chal,chapter=hub,chapter_name=HUB[hub],mission=mn,id=f'H{hub}M{mn}',name=name,type=mtype,region=region,description=desc,objective=obj,objectives=objs,enemies_in_text=fac,enemy_nests=enemy_nests,neutral_nests=neutral,creatures_in_map=sorted(crit),map_files=mapnames,loadouts=loadouts))

# multiplayer / skirmish
mp=[]
for i in range(1,8):
    for var,suf in [('','I'),('_fast','II'),('_slow','III')]:
        nm=clean(L.get(f'missionname_hmm{i}_strategic{var}',''))
        mapn=[os.path.basename(f)[:-5] for f in glob.glob(LV+f'/HUBMP/HMM{i}_*.umap')]
        crit=collections.Counter()
        for m in mapn:
            for f in sublevels(m,'MP'):
                s=strs(f)
                for n,p in CREATURES:
                    if re.search(p,s): crit[n]+=1
        mp.append(dict(id=f'HMM{i}{var}',name=nm,variant={'':'Standard','_fast':'Fast','_slow':'Slow'}[var],region=clean(L.get(f'hmm{i}{var}_initial_sequence_map_name','')),description=clean(L.get(f'hmm{i}{var}_initial_sequence_map_description','') or L.get(f'hmm{i}_initial_sequence_map_description','')),objective=clean(L.get(f'hmm{i}{var}_initial_sequence_objective','') or L.get(f'hmm{i}_initial_sequence_objective','')),creatures_in_map=sorted(crit),map_files=mapn))
coop=[]
for key,mode,desc_key in [('hcoopm1','Co-op battle','hcoop_initial_sequence_map_description'),('hcoopm2','Co-op battle','hcoop_initial_sequence_map_description'),('hcoop_horde1','Horde (co-op / solo)','h_horde_initial_sequence_map_description'),('hcoop_horde2','Horde (co-op / solo)','h_horde_initial_sequence_map_description')]:
    mapn={'hcoopm1':'HCoopM1','hcoopm2':'HCoopM2','hcoop_horde1':'HCoop_Horde1','hcoop_horde2':'HCoop_Horde2'}[key]
    crit=collections.Counter()
    for f in sublevels(mapn,'COOP'):
        s2=strs(f)
        for n,p in CREATURES:
            if re.search(p,s2): crit[n]+=1
    coop.append(dict(id=mapn,name=clean(L.get(key,'')),mode=mode,description=clean(L.get(desc_key,'')),creatures_in_map=sorted(crit),map_files=[mapn]))
json.dump(dict(campaign=rows,skirmish=mp,coop=coop),open(os.path.join(ROOT,'missions.json'),'w',encoding='utf-8'),ensure_ascii=False,indent=1)
for r in rows: print(r['id'],'|',r['name'],'|',r['type'],'|',r['region'],'|',r['enemies_in_text'][:3],'|',r['creatures_in_map'],'|',r['map_files'],'|',len(r['objectives']),r['loadouts'])
print(len(mp),'skirmish'); print(mp[0])
