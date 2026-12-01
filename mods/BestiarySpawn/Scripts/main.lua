-- BestiarySpawn
-- While the Collections menu is open (Bestiary, Scans, Butterflies or Golden Beetles tab), a
-- "Spawn" button appears under the selected entry's description. Pressing A (gamepad) or
-- F (keyboard) spawns that entry, passive, just in front of the player. F9 removes all spawns.
-- Ctrl+F11 (research) dumps live agents' vertex-animation data to agent_dump.txt.
--
-- How things are spawned, best first (see "Spawn tiers"; the status text says which one worked):
--   unit   = a real RTS unit, through the game's AUnitsSpawner (levels with the RTS simulation)
--   bw     = breathing-world agents, through a group spawner (levels that already have them)
--   model  = the creature's own model, read from its AgentMeshData. Vertex-animated creatures
--            play their idle clip, driven by this mod (see "Vertex animation"); if that fails,
--            they copy a live agent with the same body, else stay static. Skeletal ones play
--            their idle animation.
--   actor  = the creature's or object's own blueprint (BP_BW_* creatures, scans), spawned
--            deferred so settings apply before BeginPlay
--   flyer  = an actor that also gets a ring of waypoints to fly between
-- Models and actors are dropped onto the ground in front of you: the spawn's centre is
-- SPAWN_GAP_LENGTHS ant-lengths beyond the front of your ant, plus the spawn's circumradius.

local UEHelpers = require("UEHelpers")

local SPAWN_GAP_LENGTHS = 2.0 -- free space between the front of the player's ant and a spawn
local DEFAULT_BODY_LENGTH = 100.0 -- used if the player's model can't be measured
local FLYER_RING_RADIUS = 400.0   -- flyers wander between waypoints this far from the ring's centre
local FLYER_HEIGHT = 150.0
local MODEL_SCALE = 1.0   -- extra scale for "model" creatures, if they turn out too big/small
local SCAN_SINK = 0.15    -- sink scans by this fraction of their height
local POLL_MS = 50
local RELEASE_SECONDS = 0.15 -- A must be released this long before the next press counts
local COOLDOWN_SECONDS = 0.4 -- minimum time between spawns (A or F)
local MENU_SETTLE_SECONDS = 0.3 -- the menu must be on screen this long before we touch it
local PROMPT_TEXT = "Spawn"
local STATUS_MS = 2000 -- how long "Spawned as ..." stays beside the button
local UNIT_WAIT_SECONDS = 3.0 -- how long to wait for a unit to appear before trying the next way
local BW_WAIT_SECONDS = 2.0   -- same for breathing-world agents
-- The unit and breathing-world tiers are off: tested in H2_ShaeChuKan (hub) and
-- H2M2E2_TacticIntervention, neither produced anything (the debug create-units RPC is compiled
-- out, and runtime-placed AUnitsSpawner / group spawners are ignored), and each cost a few
-- seconds of waiting. Set to true to try them again.
local TRY_LIVE_TIERS = false
local NEUTRAL_CLAN = 8        -- ClanType::Neutral, so spawned units belong to nobody
local GAMEPAD_KEY = "Gamepad_FaceButton_Bottom"
local BUTTON_PADDING = { Left = 0, Top = 28, Right = 0, Bottom = 0 } -- space below the description
local BUTTON_COLOR = { R = 0.45, G = 0.17, B = 0.004, A = 1.0 } -- linear for sRGB 178,115,12

local BW = "/Game/Blueprints/BreathingWorld/"
local ANIMALIA = "/Game/Assets/Animalia/"
local SCAN = "/Game/Blueprints/Level/Scan/"
local RES = "/Game/Blueprints/Level/Resources/"
local WAYPOINT = BW .. "BP_BreathingWorldWaypoint"
local PROMPT_WIDGET = "/Game/Blueprints/UI/Helpers/Buttons/Game/ButtonActionMenuWBP"
local MENU_CLASS = "CollectibleMenuWBP_C"

-- Models, read offline from each creature's AgentMeshData (highest-quality LOD0, and the
-- mesh data's InitialScale x ScaleFactor).
local A = ANIMALIA
local MODELS = {
    WorkerAnt      = { mesh = A .. "WorkerAnt/Meshes/SM_WorkerAnt_VertexAnimation", materials = { A .. "WorkerAnt/Materials/MI_WorkerAnt_LOD0" }, scale = 0.450 },
    WarriorAnt     = { mesh = A .. "WarriorAnt/Meshes/SM_WarriorAnt_VertexAnimation", materials = { A .. "WarriorAnt/Materials/MI_WarriorAnt_LOD0" }, scale = 0.150 },
    AcidAnt        = { mesh = A .. "WorkerAnt/Meshes/SM_WorkerAnt_VertexAnimation", materials = { A .. "AcidAnt/Materials/MI_AcidAnt_LOD0" }, scale = 0.525 },
    NestGuard      = { mesh = A .. "WarriorAnt/Meshes/SM_WarriorAnt_VertexAnimation", materials = { A .. "NestGuard/Materials/MI_NestGuardAnt_LOD0" }, scale = 1.000 },
    NestGunner     = { mesh = A .. "WorkerAnt/Meshes/SM_WorkerAnt_VertexAnimation", materials = { A .. "AcidAnt/Materials/MI_AcidAnt_LOD0" }, scale = 0.525 },
    WorkerRock     = { mesh = A .. "WorkerAnt/Meshes/SM_WorkerAnt_VertexAnimation", materials = { A .. "WorkerAnt/Materials/WorkerRock/MI_WorkerRock_LOD0" }, scale = 1.000 },
    TermiteWorker  = { mesh = A .. "TermiteWorker/Meshes/SM_TermiteWorker_VertexAnimation", materials = { A .. "TermiteWorker/Materials/MI_WorkerTermite_LOD0" }, scale = 0.560 },
    TermiteWarrior = { mesh = A .. "TermiteWarrior/Meshes/SM_TermiteWarrior_VertexAnimation", materials = { A .. "TermiteWarrior/Materials/MI_WarriorTermite_LOD0" }, scale = 0.140 },
    TermiteGunner  = { mesh = A .. "TermiteGunner/Meshes/SM_TermiteGunner_VertexAnimation", materials = { A .. "TermiteGunner/Materials/Mi_GunnerTermite_LOD0" }, scale = 0.100 },
    BlackWorker    = { mesh = A .. "WorkerAnt/Meshes/SM_WorkerAnt_VertexAnimation", materials = { A .. "BlackAnt_Worker/Materials/MI_Ant_Black_Worker_LOD0" }, scale = 0.600 },
    BlackWarrior   = { mesh = A .. "WarriorAnt/Meshes/SM_WarriorAnt_VertexAnimation", materials = { A .. "BlackAnt_Warrior/Materials/MI_Ant_Black_Warrior_LOD0" }, scale = 0.300 },
    BlackGunner    = { mesh = A .. "WorkerAnt/Meshes/SM_WorkerAnt_VertexAnimation", materials = { A .. "BlackAnt_Acid/Materials/MI_Ant_Black_Acid_LOD0" }, scale = 0.600 },
    RoseChafer     = { mesh = A .. "GreenRoseChafer/Meshes/SM_GreenRoseChafer_VertexAnimation", materials = { A .. "GreenRoseChafer/Materials/MI_GreenRoseChafer_LOD0" }, scale = 1.200 },
    DorBeetle      = { mesh = A .. "DorBeetle/Meshes/SM_DorBeetle_VertexAnimation", materials = { A .. "DorBeetle/Materials/MI_DorBeetle_LOD0" }, scale = 1.200 },
    Ladybug        = { mesh = A .. "Ladybug/Meshes/SM_Ladybug_VertexAnimation", materials = { A .. "Ladybug/Materials/MI_Ladybug_LOD0" }, scale = 0.600,
                       -- its material picks one of three albedos at random (red, orange, yellow): keep it red
                       albedo = A .. "Ladybug/Textures/Color_Variations/T_Ladybug_basecolor_var1" },
    Firebug        = { mesh = A .. "FireBug/Meshes/SM_Firebug_VertexAnimation", materials = { A .. "FireBug/Materials/MI_Firebug_LOD0" }, scale = 0.700 },
    Pillbug        = { mesh = A .. "Pillbug/Meshes/SM_Pillbug_VertexAnimation", materials = { A .. "Pillbug/Material/MI_Pillbug_LOD0" }, scale = 1.000 },
    Aphid          = { mesh = A .. "Aphid/Meshes/SM_Aphid_VertexAnimation", materials = { A .. "Aphid/Materials/MI_Aphid_LOD0" }, scale = 0.200, count = 3 },
    Hornet         = { mesh = A .. "BaldFacedHornet/Meshes/SM_BaldFacedHornet_VertexAnimation", materials = { A .. "BaldFacedHornet/Materials/MI_Hornet_LOD0", A .. "BaldFacedHornet/Materials/MI_HornetWings_LOD0" }, scale = 1.000 },
    BabySpider     = { mesh = A .. "BabyDiademSpider/Meshes/SM_BabyDiademSpider_VertexAnimation", materials = { A .. "BabyDiademSpider/Materials/MI_BabyDiademSpider_LOD0" }, scale = 2.000, count = 5 },
    GoldenTortoise = { mesh = A .. "GoldenTortoise/Meshes/SM_GoldenTortoise_VertexAnimation", materials = { A .. "GoldenTortoise/Materials/MI_GoldenTortoise_ClearCoat_LOD0", A .. "GoldenTortoise/Materials/MI_GoldenTortoise_LOD0" }, scale = 1.000 },
    Paussus        = { skeletal = A .. "Paussus/Meshes/SK_Paussus", materials = { A .. "Paussus/Material/MI_Paussi" }, idle = A .. "Paussus/Animation/Skeletal_Animations/AS_Paussus_Dialogue_TalkLoop", scale = 1.062 },
    Snail          = { skeletal = A .. "Snail/Meshes/SK_Snail", materials = {}, idle = A .. "Snail/Animation/Skeletal_Animations/AS_Snail_Idle_Basic_Clean", scale = 1.250 },
    -- Nest guards of the other colonies: recoloured workers (TermiteNest_T1 / BlackNest_T1 mesh data).
    TermiteNestGuard = { mesh = A .. "TermiteWorker/Meshes/SM_TermiteWorker_VertexAnimation", materials = { A .. "TermiteWorker/Materials/NestTermite/MI_NestTermite_Worker_LOD0" }, scale = 0.560 },
    BlackNestGuard   = { mesh = A .. "WorkerAnt/Meshes/SM_WorkerAnt_VertexAnimation", materials = { A .. "BlackAnt_Worker/Materials/NestAnt_Black/MI_NestAnt_BlackWorker_LOD0" }, scale = 0.600 },
    -- Queens. All three meshes share SK_AntQueen_Skeleton, so they share the idle animation.
    -- Materials are left empty so each mesh keeps its own (red Formica rufa / black ant).
    RedQueen       = { skeletal = A .. "Ant_Queen/Meshes/SK_AntQueen", materials = {}, idle = A .. "Ant_Queen/Animation/Skeletal_Animations/AS_AntQueen_Idle_Basic", scale = 1.0 },
    RedQueenNest   = { skeletal = A .. "Ant_Queen/Meshes/SK_AntQueenNest_C2", materials = {}, idle = A .. "Ant_Queen/Animation/Skeletal_Animations/AS_AntQueen_Idle_Basic", scale = 1.0 },
    BlackQueen     = { skeletal = A .. "Ant_Queen/Meshes/SK_BlackAntQueen_C4b", materials = {}, idle = A .. "Ant_Queen/Animation/Skeletal_Animations/AS_AntQueen_Idle_Basic", scale = 1.0 },
}

-- Live versions of the model creatures, tried before the model:
--   unit  = UnitType for AUnitsSpawner (only in levels running the RTS simulation)
--   md    = AgentMeshData class for a breathing-world group spawner (only in levels that already
--           run breathing-world agents; creating one elsewhere crashed the game)
--   morph = the vertex-animation texture, used to find a live agent of the same body to copy
--           the animation from (animated model)
local MD = A .. "Blueprints/"
local LIVE = {
    WorkerAnt        = { unit = 4,  md = "WorkerAnt_VertexMeshData",            morph = "T_WorkerAnt_MorphTexture" },
    WarriorAnt       = { unit = 1,  md = "WarriorAnt_VertexMeshData",           morph = "T_WarriorAnt_MorphTexture" },
    AcidAnt          = { unit = 7,  md = "AcidAnt_VertexMeshData_Child",        morph = "T_WorkerAnt_MorphTexture" },
    NestGuard        = { unit = 21, md = "NestGuardsAnt_VertexMeshData_Child",  morph = "T_WarriorAnt_MorphTexture" },
    NestGunner       = { unit = 32, md = "NestGunnerAnt_VertexMeshData_Child",  morph = "T_WorkerAnt_MorphTexture" },
    WorkerRock       = {            md = "WorkerAntRock_VertexMeshData_Child",  morph = "T_WorkerAnt_MorphTexture" },
    TermiteWorker    = { unit = 13, md = "TermiteWorker_VertexMeshData",        morph = "T_TermiteWorker_MorphTexture" },
    TermiteWarrior   = { unit = 10, md = "TermiteWarrior_VertexMeshData",       morph = "T_TermiteWarrior_MorphTexture" },
    TermiteGunner    = { unit = 16, md = "TermiteGunner_VertexMeshData",        morph = "T_TermiteGunner_MorphTexture" },
    BlackWorker      = { unit = 39, md = "BlackAntWorker_VertexMeshData",       morph = "T_WorkerAnt_MorphTexture" },
    BlackWarrior     = { unit = 36, md = "BlackAntWarrior_VertexMeshData",      morph = "T_WarriorAnt_MorphTexture" },
    BlackGunner      = { unit = 42, md = "BlackAntAcid_VertexMeshData",         morph = "T_WorkerAnt_MorphTexture" },
    RoseChafer       = { unit = 27, md = "GreenRoseChafer_VertexMeshData",      morph = "T_GreenRoseChafer_MorphTexture" },
    DorBeetle        = { unit = 28, md = "DorBeetle_VertexMeshData",            morph = "T_DorBeetle_MorphTexture" },
    Ladybug          = { unit = 19, md = "Ladybug_VertexMeshData",              morph = "T_Ladybug_MorphTexture" },
    Firebug          = { unit = 35, md = "Firebug_VertexMeshData",              morph = "T_Firebug_MorphTexture" },
    Pillbug          = { unit = 49, md = "Pillbug_VertexMeshData",              morph = "T_Pillbug_MorphTexture" },
    Aphid            = { unit = 20, md = "Aphid_VertexMeshData",                morph = "T_Aphid_MorphTexture" },
    Hornet           = { unit = 29, md = "BaldFacedHornet_VertexMeshData",      morph = "T_BaldFacedHornet_MorphTexture" },
    BabySpider       = { unit = 47, md = "BabyDiademSpider_VertexMeshData",     morph = "T_BabyDiademSpider_MorphTexture" },
    GoldenTortoise   = {            md = "GoldenTortoise_VertexMeshData",       morph = "T_GoldenTortoise_MorphTexture" },
    Paussus          = { unit = 50, md = "Paussus_SkeletalMeshData" },
    Snail            = { unit = 25, md = "Snail_SkeletalMeshData" },
    TermiteNestGuard = {            md = "TermiteNest_T1_VertexMeshData_Child", morph = "T_TermiteWorker_MorphTexture" },
    BlackNestGuard   = {            md = "BlackNest_T1_VertexMeshData_Child",   morph = "T_WorkerAnt_MorphTexture" },
}
for name, live in pairs(LIVE) do
    local m = MODELS[name]
    m.unit, m.morph = live.unit, live.morph
    m.meshData = live.md and (MD .. live.md) or nil
end

local function model(name) local m = MODELS[name]; return { kind = "model", model = m, count = m.count or 1, unit = m.unit } end
local function actor(path, opts)
    local d = { kind = "actor", asset = path }
    for k, v in pairs(opts or {}) do d[k] = v end
    return d
end
local function flyer(path, props) return { kind = "actor", asset = path, flyer = true, props = props } end

-- Bestiary tab. Key = texture name after "UI_Screen_".
local CREATURES = {
    Ant_Worker          = model("WorkerAnt"),
    Ant_Warrior         = model("WarriorAnt"),
    Ant_Gunner          = model("AcidAnt"),
    Nest_Guard          = model("NestGuard"),
    Nest_Gunner         = model("NestGunner"),
    RockScentedAnt      = model("WorkerRock"),
    Termite_Worker      = model("TermiteWorker"),
    Termite_Warrior     = model("TermiteWarrior"),
    Termite_Gunner      = model("TermiteGunner"),
    BlackAnt_Worker     = model("BlackWorker"),
    BlackAnt_Warrior    = model("BlackWarrior"),
    BlackAnt_Gunner     = model("BlackGunner"),
    RoseChafer          = model("RoseChafer"),
    DorBeetle           = model("DorBeetle"),
    Ladybug             = model("Ladybug"),
    Firebug             = model("Firebug"),
    Pillbug             = model("Pillbug"),
    Aphid               = model("Aphid"),
    Hornet              = model("Hornet"),
    Spider_Small        = model("BabySpider"),
    Paussus             = model("Paussus"),
    Snail               = model("Snail"),
    Termite_Nest_Guard  = model("TermiteNestGuard"),
    BlackAnt_Nest_Guard = model("BlackNestGuard"),
    -- Named queens. Belo-kiu-kiuni (Bel-o-kan) and Chli-pou-ni use the red queen model the game's
    -- queen quest-giver uses; Ta-yu-ni (chapter 2) gets the chapter-2 in-nest queen model.
    BelOKiukiuni        = model("RedQueen"),
    ChliPouNi           = model("RedQueen"),
    TaYuNi              = model("RedQueenNest"),
    BlackAnt_Queen      = model("BlackQueen"),
    -- Creatures with their own standalone animated blueprint:
    Spider_Big          = actor(ANIMALIA .. "Diadem_Spider/BP_BW_DiademSpider", { unit = 48 }),
    Mantis              = actor(ANIMALIA .. "Mantis/BP_BW_Mantis", { unit = 30 }),
    RhinoBeetle         = actor(ANIMALIA .. "RhinocerosBeetle/BP_BW_RhinoBeetle", { unit = 45 }),
    Slug                = actor(ANIMALIA .. "Diadem_Spider/BP_BW_Slug", { unit = 26 }),
    GlowWorm            = actor(BW .. "BP_GlowWorm"),
    -- Spawned standing on the first of its own loop of waypoints (see jumpRing), to hop between.
    Spider_Jumping      = actor(BW .. "BP_JumpingSpider", { jumpRing = true, props = { BaseJumpHeight = 100.0 } }),
    WaterStrider        = actor(BW .. "BP_WaterStrider"),
    Car                 = actor(BW .. "BP_Car"),
    Firefly             = flyer(BW .. "BP_BreathingWorldFirefly"),
    Dragonfly           = flyer(BW .. "BP_BreathingWorldDragonFly"),
    Butterfly           = flyer(BW .. "BP_BreathingWorldButterfly"),
    Bumblebee           = flyer(BW .. "BP_BreathingWorldBumblebee"),
    Wasp                = flyer(BW .. "BP_BreathingWorldWasp"),
    -- No source found yet (no button): BlackAnt_Nest_Gunner, Termite_Nest_Gunner, Termite_Queen,
    -- Caterpillar, Fly.
}

-- Scans tab. Each entry lists every name its pictures use.
local SCANS = {
    { names = { "BoarSkull" },                      asset = SCAN .. "BP_Scan_Boar_Skull" },
    { names = { "Bottle" },                         asset = SCAN .. "BP_Scan_Bottle" },
    { names = { "Can" },                            asset = SCAN .. "BP_Scan_Can" },
    { names = { "Coin" },                           asset = SCAN .. "BP_Scan_Coin" },
    { names = { "DeerHorn" },                       asset = SCAN .. "BP_DeerHorn" },
    { names = { "Football", "SoccerBall" },         asset = SCAN .. "BP_Football" },
    { names = { "GranitRock", "Granite" },          asset = SCAN .. "BP_Scan_GranitRock" },
    { names = { "HorseShoe" },                      asset = SCAN .. "BP_Scan_Horseshoe" },
    { names = { "Knife" },                          asset = SCAN .. "BP_Scan_Knife" },
    { names = { "ManurePile", "DeerManure" },       asset = SCAN .. "BP_Scan_ManurePIle" },
    { names = { "Matchbox" },                       asset = SCAN .. "BP_Scan_MatchBox" },
    { names = { "MouseSkull" },                     asset = SCAN .. "BP_Scan_Mouse_Skull" },
    { names = { "OldMetalWheel", "MetalDisk" },     asset = SCAN .. "BP_Scan_OldMetalWheel" },
    { names = { "OldTire" },                        asset = SCAN .. "BP_Scan_OldTire" },
    { names = { "Pear" },                           asset = RES .. "BP_ResourcePear" },
    { names = { "PileOfAcorns", "AcornPack" },      asset = SCAN .. "BP_Scan_Acorns" },
    { names = { "PileOfCorpes", "DeadTermites" },   asset = SCAN .. "BP_Scan_PileOfCorpes" },
    { names = { "Pinecone" },                       asset = RES .. "BP_ResourcePineCone" },
    { names = { "Walnut", "Nut" },                  asset = SCAN .. "BP_Scan_Walnut" },
    { names = { "WoodenGiraffeToy", "ToyGiraffe" }, asset = SCAN .. "BP_Scan_WoodenGiraffeToy" },
    { names = { "WoodenZebraToy", "ToyZebra" },     asset = SCAN .. "BP_Scan_WoodenZebraToy" },
}
local SCAN_BY_NAME = {}
for _, s in ipairs(SCANS) do
    for _, n in ipairs(s.names) do
        SCAN_BY_NAME[n:lower()] = actor(s.asset, { sink = SCAN_SINK, label = s.names[1] })
    end
end

local BUTTERFLY0 = 112 -- CollectionItem::Butterfly0

-- Turn the description picture's texture name into (label, definition), or nil.
local function resolve(tex)
    local k = tex:match("^UI_Scans_(.+)$") or tex:match("^UI_Screen_Scan_(.+)$")
    if k then local d = SCAN_BY_NAME[k:lower()]; if d then return "Scan " .. d.label, d end return nil end

    local n = tex:match("^UI_Screen_Butterfly_(%d+)$")
    if n or tex == "UI_Collection_Butterfly" then
        local props = { KillOnPlayerTouch = false }
        if n then props.CollectionItem = BUTTERFLY0 + tonumber(n) end
        return "Butterfly " .. (n or "?"), flyer(BW .. "BP_CollectionButterfly", props)
    end

    n = tex:match("^UI_Screen_GoldenTortoise_(%d+)$")
    if n or tex == "UI_Collection_GoldenTortoise" then return "Golden beetle " .. (n or "?"), model("GoldenTortoise") end

    k = tex:match("^UI_Screen_(.+)$") or tex:match("^UI_Bestiary_(.+)$")
    if k and CREATURES[k] then return k, CREATURES[k] end
    return nil
end

local ESlateVisibility = { Collapsed = 1, SelfHitTestInvisible = 4 }

local state = {
    button = nil, buttonMenu = nil,
    textFormat = "%s",  -- the Back button's label markup, with %s for the text
    armed = false,      -- the key must be seen released before a press counts (ignores the
    wasDown = false,    -- A press that opened the menu)
    spawned = {},      -- spawned actors (spawns and their waypoints), for F9
    lastTex = nil,
    def = nil, label = nil, pawn = nil,
    statusUntil = nil,  -- os.clock() time at which the status text is cleared
    keyRequest = nil,   -- "spawn" / "clear", set by the F / F9 key binds, handled by tick()
    ticking = false,    -- re-entrancy guard for tick()
    job = nil,          -- the spawn in progress (see advance / pollJob)
    animated = {},      -- animated models and the live agents they copy
}

local function log(msg) print("[BestiarySpawn] " .. msg .. "\n") end
local function valid(o) return o ~= nil and o.IsValid ~= nil and o:IsValid() end

---------------------------------------------------------------------------------------------
-- Loading

local cache = {}
local assetRegistryHelpers = nil

-- Load an asset by package path (e.g. /Game/X/Y), through the asset registry as BPModLoaderMod
-- does, with LoadAsset as a fallback. `suffix` is "_C" for blueprint classes, "" for assets.
local function loadAsset(pkg, suffix)
    local key = pkg .. suffix
    if valid(cache[key]) then return cache[key] end
    local name = pkg:match("([^/]+)$")
    local full = pkg .. "." .. name .. suffix
    local obj = StaticFindObject(full)
    if not valid(obj) then
        pcall(function()
            if not valid(assetRegistryHelpers) then
                assetRegistryHelpers = StaticFindObject("/Script/AssetRegistry.Default__AssetRegistryHelpers")
            end
            obj = assetRegistryHelpers:GetAsset({
                PackageName = UEHelpers.FindOrAddFName(pkg),
                AssetName = UEHelpers.FindOrAddFName(name .. suffix),
            })
        end)
    end
    if not valid(obj) then
        for _, p in ipairs({ pkg, pkg .. "." .. name, full }) do
            pcall(LoadAsset, p)
            obj = StaticFindObject(full)
            if valid(obj) then break end
        end
    end
    if not valid(obj) then log("could not load " .. full) return nil end
    cache[key] = obj
    return obj
end
local function loadClass(pkg) return loadAsset(pkg, "_C") end
local function loadObject(pkg) return loadAsset(pkg, "") end

local function isDown(pc, keyName)
    local ok, down = pcall(function()
        return pc:IsInputKeyDown({ KeyName = UEHelpers.FindOrAddFName(keyName) })
    end)
    return ok and down
end

-- Which entry is the Collections menu showing? Returns (texture name, label, def).
local SPAWN_TABS = { "m_gridBestiary", "m_gridScans", "m_gridButterflies", "m_gridTortoise" }
local function currentEntry(menu)
    if not (menu:IsVisible() and menu:IsInViewport()) then return nil end
    local grid = menu.m_currentGrid
    if not valid(grid) then return nil end
    local onTab = false
    for _, field in ipairs(SPAWN_TABS) do
        local g = menu[field]
        if valid(g) and g:GetAddress() == grid:GetAddress() then onTab = true break end
    end
    if not onTab then return nil end
    local sprite = menu.m_collectibleSprite
    if not valid(sprite) then return nil end
    local tex = sprite.Brush.ResourceObject
    if not valid(tex) then return nil end
    local name = tex:GetFName():ToString()
    return name, resolve(name)
end

---------------------------------------------------------------------------------------------
-- Button

-- Make the Spawn button look like the menu's Back button: same text style, style set and tint.
local styleLogged = false
local function copyBackStyle()
    local b, back = state.button, state.backButton
    if not (valid(b) and valid(back)) then return end
    local mine, theirs = b.m_richText, back.m_richText
    if not (valid(mine) and valid(theirs)) then return end
    pcall(function() mine:SetTextStyleSet(theirs.TextStyleSet) end)
    pcall(function() mine:SetDefaultTextStyle(theirs.DefaultTextStyle) end)
    pcall(function() b:SetColorAndOpacity(back.ColorAndOpacity) end)
    pcall(function() mine:SetRenderOpacity(theirs.RenderOpacity) end)
    pcall(function() b:SetRenderOpacity(back.RenderOpacity) end)
    -- The button's box is light grey by default; tint it the menu's highlight orange (the colour
    -- of the selected tab and tile, sampled from a screenshot as sRGB 178,115,12).
    pcall(function() if valid(b.m_button) then b.m_button:SetBackgroundColor(BUTTON_COLOR) end end)
    if not styleLogged then
        styleLogged = true
        local function color(w)
            local ok, s = pcall(function()
                local c = w.DefaultTextStyle.ColorAndOpacity.SpecifiedColor
                return string.format("rgba(%.2f, %.2f, %.2f, %.2f)", c.R, c.G, c.B, c.A)
            end)
            return ok and s or "?"
        end
        local function text(w)
            local ok, s = pcall(function() return w:GetText():ToString() end)
            return ok and s or "?"
        end
        log("Back label '" .. text(theirs) .. "' color " .. color(theirs)
            .. " | Spawn label '" .. text(mine) .. "' color " .. color(mine))
    end
end

local function setButtonText(text)
    local b = state.button
    if not valid(b) then return end
    b.TextToWrite = text
    copyBackStyle()
    if valid(b.m_richText) then
        pcall(function() b.m_richText:SetText(FText(string.format(state.textFormat, text))) end)
    end
end

-- The status text next to the button ("Spawned!" / "Spawn failed"), shown for a moment.
local function setStatus(text)
    local s = state.status
    if not valid(s) then return end
    pcall(function() s:SetText(FText(text)) end)
    s:SetVisibility(text ~= "" and ESlateVisibility.SelfHitTestInvisible or ESlateVisibility.Collapsed)
end

-- Shown for STATUS_MS, then cleared by tick() (no delayed callbacks: see the main loop).
local function flashStatus(text)
    setStatus(text)
    state.statusUntil = os.clock() + STATUS_MS / 1000
end

local function newWidget(className, menu)
    local cls = StaticFindObject("/Script/UMG." .. className)
    local outer = valid(menu.WidgetTree) and menu.WidgetTree or menu
    local w = StaticConstructObject(cls, outer)
    return valid(w) and w or nil
end

-- Create a game-style button prompt, left-aligned under the description text, with a borderless
-- status text to its right. Both sit in a HorizontalBox added to the description's VerticalBox.
local function bindButton(menu, pc)
    local cls = loadClass(PROMPT_WIDGET)
    if not cls then return end
    local wbl = StaticFindObject("/Script/UMG.Default__WidgetBlueprintLibrary")
    local b = wbl:Create(menu, cls, pc)
    if not valid(b) then log("could not create a Spawn button") return end
    b.ButtonActionType = 4 -- ActionType::UIAccept (A)
    b.ShowLongInput = false
    b.TextToWrite = PROMPT_TEXT
    pcall(function() if valid(b.Icon) then b.Icon.ControllerActionType = 4 end end)

    -- Status text, styled like the description text.
    local status = newWidget("RichTextBlock", menu)
    local desc = menu.m_settingsDescription
    if status and valid(desc) then
        pcall(function() status:SetTextStyleSet(desc.TextStyleSet) end)
        pcall(function() status:SetDefaultTextStyle(desc.DefaultTextStyle) end)
    end

    local anchor = menu.m_sizeBoxText
    local parent = valid(anchor) and anchor:GetParent() or nil
    local row = newWidget("HorizontalBox", menu)
    local placed = nil
    if valid(parent) and row then
        local ok = pcall(function()
            local rowSlot = parent:AddChild(row)
            rowSlot:SetHorizontalAlignment(1) -- HAlign_Left
            rowSlot:SetPadding(BUTTON_PADDING)
            local bSlot = row:AddChild(b)
            bSlot:SetVerticalAlignment(2) -- VAlign_Center
            if status then
                local sSlot = row:AddChild(status)
                sSlot:SetVerticalAlignment(2)
                sSlot:SetPadding({ Left = 20, Top = 0, Right = 0, Bottom = 0 })
            end
        end)
        if ok then placed = "under the description, with status text beside it" end
    end
    if not placed and valid(parent) then -- no row: button alone under the description
        local ok = pcall(function()
            local slot = parent:AddChild(b)
            slot:SetHorizontalAlignment(1)
            slot:SetPadding(BUTTON_PADDING)
        end)
        if ok then placed = "under the description (no status text)" end
        status = nil
    end
    if not placed then
        b:AddToViewport(100)
        placed = "on screen (no description container found)"
        status = nil
    end
    log("Spawn button placed " .. placed)
    state.button = b
    state.status = status
    state.backButton = menu.m_backButton
    state.buttonMenu = menu:GetAddress()
    setButtonText(PROMPT_TEXT)
    setStatus("")
end

local function showButton(show)
    local b = state.button
    if not valid(b) then return end
    local want = show and ESlateVisibility.SelfHitTestInvisible or ESlateVisibility.Collapsed
    if b:GetVisibility() ~= want then b:SetVisibility(want) end
    if not show and valid(state.status) then setStatus("") end
    -- No hold ring: this is a press, not a hold. (The widget may re-show it, so keep hiding it.)
    pcall(function()
        if valid(b.Circle) and b.Circle:GetVisibility() ~= ESlateVisibility.Collapsed then
            b.Circle:SetVisibility(ESlateVisibility.Collapsed)
        end
    end)
end

---------------------------------------------------------------------------------------------
-- Placement

-- Earlier spawns are deliberately NOT ignored: spawning on top of one stacks them.
-- The first surface at most GROUND_RISE above `z` (the player's height): anything higher (a leaf,
-- a branch, a cave roof) is skipped by tracing again from just under it.
local GROUND_RISE = 250
local function traceDown(x, y, top, bottom, ignore)
    local hit = {}
    local ok, wasHit = pcall(function()
        return UEHelpers.GetKismetSystemLibrary():LineTraceSingle(
            ignore[1], { X = x, Y = y, Z = top }, { X = x, Y = y, Z = bottom },
            0, false, ignore, 0, hit, true,
            { R = 0, G = 0, B = 0, A = 0 }, { R = 0, G = 0, B = 0, A = 0 }, 0.0)
    end)
    if ok and wasHit and hit.ImpactPoint then return hit.ImpactPoint.Z end
    return nil
end
local function groundZ(x, y, z, ignore)
    local top = z + 3000
    for _ = 1, 8 do
        local g = traceDown(x, y, top, z - 6000, ignore)
        if not g then break end
        if g <= z + GROUND_RISE then return g end
        top = g - 1
    end
    -- Nothing below the rise limit (e.g. a steep slope up ahead): take the first surface.
    return traceDown(x, y, z + 3000, z - 6000, ignore)
end

local function bounds(a)
    local origin, extent = {}, {}
    local ok = pcall(function() a:GetActorBounds(true, origin, extent, false) end)
    if not (ok and extent.Z and extent.Z > 0) then
        ok = pcall(function() a:GetActorBounds(false, origin, extent, false) end)
    end
    if ok and extent.Z and extent.Z > 0 then return origin, extent end
    return nil
end

-- Length of the player's ant: the longest horizontal side of its biggest mesh, measured in the
-- mesh's own (unrotated) space, so it doesn't depend on which way the ant faces.
local lengthCache = { addr = nil, len = nil }
local function bodyLength(pawn)
    if lengthCache.addr == pawn:GetAddress() then return lengthCache.len end
    local best, how = nil, nil
    pcall(function()
        local comps = pawn:K2_GetComponentsByClass(StaticFindObject("/Script/Engine.MeshComponent"))
        for i = 1, #comps do
            local c = comps[i]
            local mn, mx = {}, {}
            local ok = pcall(function() c:GetLocalBounds(mn, mx) end)
            if ok and mn.X and mx.X then
                local sc = c:K2_GetComponentScale()
                local len = math.max((mx.X - mn.X) * math.abs(sc.X), (mx.Y - mn.Y) * math.abs(sc.Y))
                if len > 1 and (not best or len > best) then best, how = len, c:GetFName():ToString() end
            end
        end
    end)
    if not best then
        local origin, extent = bounds(pawn)
        if origin then best, how = 2 * math.max(extent.X, extent.Y), "world bounds" end
    end
    if not best then best, how = DEFAULT_BODY_LENGTH, "default" end
    lengthCache.addr, lengthCache.len = pawn:GetAddress(), best
    log(string.format("player ant is %.0f long (%s)", best, how))
    return best
end

-- How far in front of the player's centre to put the centre of something with this circumradius.
local function spawnDistance(pawn, radius)
    local len = bodyLength(pawn)
    return len / 2 + SPAWN_GAP_LENGTHS * len + radius
end

-- Half the diagonal of an actor's footprint: the radius of the circle around it.
local function circumradius(extent) return math.sqrt(extent.X ^ 2 + extent.Y ^ 2) end

-- Put the actor in front of the player (see spawnDistance), bottom on the ground (sunk by
-- `sink` x its height). Flyers hover in the middle of their waypoint ring.
local function place(a, pawn, def)
    local p = pawn:K2_GetActorLocation()
    local fwd = pawn:GetActorForwardVector()
    -- Some blueprints (the jumping spider) have a Static root, which ignores moves after spawning.
    pcall(function() a:K2_GetRootComponent():SetMobility(2) end)
    local loc = a:K2_GetActorLocation()
    if def.flyer then
        local d = spawnDistance(pawn, FLYER_RING_RADIUS)
        local z = (groundZ(p.X + fwd.X * d, p.Y + fwd.Y * d, p.Z, { pawn, a }) or p.Z) + FLYER_HEIGHT
        a:K2_SetActorLocation({ X = p.X + fwd.X * d, Y = p.Y + fwd.Y * d, Z = z }, false, {}, true)
        return
    end
    local origin, extent = bounds(a)
    local radius = origin and circumradius(extent) or 50.0
    local dist = spawnDistance(pawn, radius)
    local x, y = p.X + fwd.X * dist, p.Y + fwd.Y * dist
    local ground = groundZ(x, y, p.Z, { pawn, a }) or p.Z
    local dz = 0
    if def.kind == "model" or def.pivotOnGround then
        -- Creature meshes have their pivot at the feet, but their bounds are padded below by the
        -- mesh's NegativeBoundsExtension (worker ant 147, termite warrior 62, ...), so putting the
        -- bounds' bottom on the ground left them floating. Stand the pivot on the ground instead.
        dz = ground - loc.Z
    elseif origin then
        local bottom = origin.Z - extent.Z
        dz = (ground - bottom) - extent.Z * 2 * (def.sink or 0)
    end
    -- origin offset from the actor's pivot, so the bounds centre ends up at (x, y)
    local ox, oy = origin and (origin.X - loc.X) or 0, origin and (origin.Y - loc.Y) or 0
    a:K2_SetActorLocation({ X = x - ox, Y = y - oy, Z = loc.Z + dz }, false, {}, true)
    local now = a:K2_GetActorLocation()
    if math.abs(now.Z - (loc.Z + dz)) > 1 then log(string.format("  move did not stick: actor is at z %.0f", now.Z)) end
    log(string.format("  placed: player z %.0f, ground z %.0f, pivot z %.0f, bounds bottom %s",
        p.Z, ground, loc.Z + dz, origin and string.format("%.0f", origin.Z - extent.Z + dz) or "?"))
end

---------------------------------------------------------------------------------------------
-- Spawning

local function makeTransform(loc, rot)
    local half = math.rad(rot.Yaw) / 2 -- yaw-only rotation as a quaternion
    return {
        Rotation = { X = 0.0, Y = 0.0, Z = math.sin(half), W = math.cos(half) },
        Translation = loc,
        Scale3D = { X = 1.0, Y = 1.0, Z = 1.0 },
    }
end

-- Spawn with properties (and an optional configure function) applied before BeginPlay.
-- Falls back to a plain SpawnActor.
local function spawnDeferred(cls, loc, rot, props, configure)
    local gs = UEHelpers.GetGameplayStatics()
    local world = UEHelpers.GetWorld()
    local t = makeTransform(loc, rot)
    local a = nil
    pcall(function() a = gs:BeginDeferredActorSpawnFromClass(world, cls, t, 1, nil, 1) end)
    if not valid(a) then
        pcall(function() a = gs:BeginDeferredActorSpawnFromClass(world, cls, t, 1, nil) end)
    end
    if valid(a) then
        for prop, value in pairs(props or {}) do
            local ok, err = pcall(function() a[prop] = value end)
            if not ok then log("could not set " .. prop .. ": " .. tostring(err)) end
        end
        if configure then
            local ok, err = pcall(configure, a)
            if not ok then log("configure failed: " .. tostring(err)) end
        end
        local ok = pcall(function() gs:FinishSpawningActor(a, t, 1) end)
        if not ok then pcall(function() gs:FinishSpawningActor(a, t) end) end
        return a
    end
    log("deferred spawn unavailable, using SpawnActor")
    a = world:SpawnActor(cls, loc, rot)
    if valid(a) then
        for prop, value in pairs(props or {}) do pcall(function() a[prop] = value end) end
        if configure then pcall(configure, a) end
    end
    return a
end

-- Materials with UseRandomAlbedo pick Albedo / Albedo2 / Albedo3 per instance; a model with
-- `albedo` gets that texture in all three, so it always shows that colour.
local ALBEDO_SLOTS = { "Albedo", "Albedo2", "Albedo3" }
local function pinAlbedo(m, mid)
    if not (m.albedo and valid(mid)) then return end
    local tex = loadObject(m.albedo)
    if not tex then return end
    for _, slot in ipairs(ALBEDO_SLOTS) do
        pcall(function() mid:SetTextureParameterValue(FName(slot), tex) end)
    end
end

-- One creature model: a StaticMeshActor (vertex-animated creatures) or a SkeletalMeshActor
-- playing its idle (skeletal creatures).
local function spawnModel(m, loc, rot)
    local world = UEHelpers.GetWorld()
    local s = m.scale * MODEL_SCALE
    local a
    if m.skeletal then
        local mesh, idle = loadObject(m.skeletal), m.idle and loadObject(m.idle)
        if not mesh then return nil end
        a = world:SpawnActor(StaticFindObject("/Script/Engine.SkeletalMeshActor"), loc, rot)
        if not valid(a) then return nil end
        local c = a.SkeletalMeshComponent
        local ok = pcall(function() c:SetSkeletalMeshAsset(mesh) end)
        if not ok then pcall(function() c:SetSkeletalMesh(mesh, true) end) end
        for i, path in ipairs(m.materials) do
            local mat = loadObject(path)
            if mat then pcall(function() c:SetMaterial(i - 1, mat) end) end
        end
        if idle then pcall(function() c:PlayAnimation(idle, true) end) end
    else
        local mesh = loadObject(m.mesh)
        if not mesh then return nil end
        a = world:SpawnActor(StaticFindObject("/Script/Engine.StaticMeshActor"), loc, rot)
        if not valid(a) then return nil end
        local c = a.StaticMeshComponent
        pcall(function() c:SetMobility(2) end) -- Movable
        c:SetStaticMesh(mesh)
        for i, path in ipairs(m.materials) do
            local mat = loadObject(path)
            if mat then
                pcall(function() c:SetMaterial(i - 1, mat) end)
                if m.albedo then pcall(function() pinAlbedo(m, c:CreateDynamicMaterialInstance(i - 1, mat, FName("None"))) end) end
            end
        end
    end
    a:SetActorScale3D({ X = s, Y = s, Z = s })
    return a
end

-- A ring of waypoints for a flyer to wander between.
local function waypointRing(center)
    local cls = loadClass(WAYPOINT)
    if not cls then return {} end
    local world = UEHelpers.GetWorld()
    local points = {}
    for i = 0, 4 do
        local ang = i * (2 * math.pi / 5)
        local p = { X = center.X + math.cos(ang) * 400, Y = center.Y + math.sin(ang) * 400, Z = center.Z + (i % 2) * 120 }
        local w = world:SpawnActor(cls, p, { Pitch = 0, Yaw = 0, Roll = 0 })
        if valid(w) then table.insert(points, w) table.insert(state.spawned, w) end
    end
    return points
end

-- A loop of jumping-spider waypoints on the ground, the first one at `first`. A jumping spider
-- finds the level's waypoints itself; without any near it, it went on alert (a held wind-up
-- pose) as soon as the player came near and stayed that way. Level waypoints use flee 200 /
-- alert 600; ours are smaller, so the spider idles while watched and hops off when approached.
local JUMP_RING_POINTS, JUMP_RING_RADIUS = 6, 300.0
local JUMP_FLEE_RANGE, JUMP_ALERT_RANGE = 150.0, 300.0
local function jumpRing(first, fwd, ignore)
    local cls = StaticFindObject("/Script/Empire.JumpingSpiderWaypoint")
    if not valid(cls) then log("no JumpingSpiderWaypoint class") return {} end
    local gs, world = UEHelpers.GetGameplayStatics(), UEHelpers.GetWorld()
    local c = { X = first.X + fwd.X * JUMP_RING_RADIUS, Y = first.Y + fwd.Y * JUMP_RING_RADIUS }
    local a0 = math.atan(-fwd.Y, -fwd.X) -- angle of `first` seen from the centre
    local points, transforms = {}, {}
    for i = 0, JUMP_RING_POINTS - 1 do
        local ang = a0 + i * (2 * math.pi / JUMP_RING_POINTS)
        local x, y = c.X + math.cos(ang) * JUMP_RING_RADIUS, c.Y + math.sin(ang) * JUMP_RING_RADIUS
        if i == 0 then x, y = first.X, first.Y end
        local z = (i == 0) and first.Z or (groundZ(x, y, first.Z, ignore) or first.Z)
        local t = makeTransform({ X = x, Y = y, Z = z }, { Yaw = 0 })
        local w = nil
        pcall(function() w = gs:BeginDeferredActorSpawnFromClass(world, cls, t, 1, nil, 1) end)
        if valid(w) then table.insert(points, w) table.insert(transforms, t) end
    end
    for i, w in ipairs(points) do
        pcall(function()
            w.PlayerFleeRange, w.PlayerAlertRange = JUMP_FLEE_RANGE, JUMP_ALERT_RANGE
            w.Targets[1] = points[i % #points + 1]          -- the next one round the loop
        end)
    end
    for i, w in ipairs(points) do
        pcall(function() gs:FinishSpawningActor(w, transforms[i], 1) end)
        table.insert(state.spawned, w)
    end
    log(string.format("jumping spider: %d waypoints, %.0f apart", #points,
        2 * JUMP_RING_RADIUS * math.sin(math.pi / JUMP_RING_POINTS)))
    return points
end

---------------------------------------------------------------------------------------------
-- Spawn tiers. Each spawn tries, in order:
--   unit   - a real RTS unit from the game's AUnitsSpawner (needs the RTS simulation)
--   bw     - breathing-world agents from a group spawner (needs a level that already runs them)
--   direct - an animated model (vertex animation copied from a live agent of the same body),
--            else a static model; or, for blueprint creatures and scans, their own actor
-- The unit and breathing-world tiers take a moment, so a spawn is a job: start the tier, watch
-- for the result in the main loop, and move on to the next tier if nothing appears.

local function allOf(className)
    local ok, list = pcall(FindAllOf, className)
    return (ok and list) or {}
end

local function isOurs(a)
    local addr = a:GetAddress()
    for _, s in ipairs(state.spawned) do
        if valid(s) and s:GetAddress() == addr then return true end
    end
    return false
end

local function unitsAvailable() return #allOf("UnitView") > 0 end

local function breathingWorldAvailable()
    for _, s in ipairs(allOf("BreathingWorldGroupSpawner")) do
        if valid(s) and not isOurs(s) and not s.Disabled then return true end
    end
    return false
end

local function textureParam(mat, name)
    local found = nil
    for _ = 1, 4 do -- the material, then up its parents
        if not valid(mat) then break end
        pcall(function()
            local params = mat.TextureParameterValues
            for i = 1, #params do
                local p = params[i]
                if p.ParameterInfo.Name:ToString() == name and valid(p.ParameterValue) then
                    found = p.ParameterValue
                    break
                end
            end
        end)
        if found then return found end
        local ok, parent = pcall(function() return mat.Parent end)
        mat = ok and parent or nil
    end
    return nil
end

-- Instanced meshes drawing vertex-animated agents (their material has a MorphTexture), with the
-- name of that texture. The morph lookup is cached per component.
local morphOf = {}
local function agentInstancers()
    local list, seen = {}, {}
    for _, className in ipairs({ "CustomMeshInstancer", "InstancedStaticMeshComponent" }) do
        for _, c in ipairs(allOf(className)) do
            if valid(c) then
                local addr = c:GetAddress()
                if not seen[addr] then
                    seen[addr] = true
                    if morphOf[addr] == nil then
                        local ok, tex = pcall(function() return textureParam(c:GetMaterial(0), "MorphTexture") end)
                        morphOf[addr] = (ok and tex) and tex:GetFName():ToString() or false
                    end
                    if morphOf[addr] then table.insert(list, { comp = c, morph = morphOf[addr] }) end
                end
            end
        end
    end
    return list
end

local function instanceCount(c)
    local ok, k = pcall(function() return c:GetInstanceCount() end)
    return (ok and k) or 0
end

-- Total agent instances, and per body (morph texture name).
local function agentCounts()
    local total, byMorph = 0, {}
    for _, e in ipairs(agentInstancers()) do
        local k = instanceCount(e.comp)
        total = total + k
        byMorph[e.morph] = (byMorph[e.morph] or 0) + k
    end
    return total, byMorph
end

local function describeCounts(byMorph)
    local parts = {}
    for morph, k in pairs(byMorph) do
        table.insert(parts, morph:gsub("^T_", ""):gsub("_MorphTexture$", "") .. "=" .. k)
    end
    table.sort(parts)
    return #parts > 0 and table.concat(parts, ", ") or "none"
end

local loggedWorld = nil
local function logInstancers()
    local world = UEHelpers.GetWorld()
    local addr = valid(world) and world:GetAddress() or 0
    if loggedWorld == addr then return end
    loggedWorld = addr
    local list = agentInstancers()
    log(string.format("level %s: %d unit views, %d agent instancers",
        valid(world) and world:GetFName():ToString() or "?", #allOf("UnitView"), #list))
    for i, e in ipairs(list) do
        if i > 30 then break end
        pcall(function()
            local c = e.comp
            log(string.format("  %s (%s): %d instances, %d custom floats, morph %s",
                valid(c.StaticMesh) and c.StaticMesh:GetFName():ToString() or "?",
                c:GetClass():GetFName():ToString(), c:GetInstanceCount(), c.NumCustomDataFloats, e.morph))
        end)
    end
end

-- For a body (vertex-animation texture): the instancer whose mesh to draw (the full-detail
-- "*_VertexAnimation" mesh if there is one) and the live instancers to copy animation from.
-- Returns nil if no agent of that body is alive in the level.
local function findInstancer(morph)
    if not morph then return nil end
    logInstancers()
    local mesh, live = nil, {}
    for _, e in ipairs(agentInstancers()) do
        if e.morph == morph and valid(e.comp.StaticMesh) then
            local name = e.comp.StaticMesh:GetFName():ToString()
            if not mesh or name:find("VertexAnimation", 1, true) then
                if not (mesh and mesh.StaticMesh:GetFName():ToString():find("VertexAnimation", 1, true)) then
                    mesh = e.comp
                end
            end
            if instanceCount(e.comp) > 0 then table.insert(live, e.comp) end
        end
    end
    if not mesh or #live == 0 then return nil end
    return mesh, live
end

-- World location of one agent instance, or nil.
local function instanceLocation(c, index)
    local t = {}
    local ok, got = pcall(function() return c:GetInstanceTransform(index, t, true) end)
    if ok and got ~= false and t.Translation and t.Translation.X then
        return { X = t.Translation.X, Y = t.Translation.Y, Z = t.Translation.Z }
    end
    return nil
end

local PICK_SECONDS = 0.5  -- watch candidate agents this long, then copy the stillest one
local CANDIDATES = 24

-- A few random agents of the body, with where they stand now. Also measures how high an
-- agent's pivot sits above the ground under it (the median), so our copy can stand the same way.
local function sampleAgents(live)
    local list, lifts = {}, {}
    for k = 1, CANDIDATES do
        local c = live[(k - 1) % #live + 1]
        local n = instanceCount(c)
        if n > 0 then
            local index = math.random(0, n - 1)
            local at = instanceLocation(c, index)
            if at then
                table.insert(list, { comp = c, index = index, at = at })
                if #lifts < 8 then
                    local g = groundZ(at.X, at.Y, at.Z, { UEHelpers.GetPlayerController().Pawn })
                    if g and math.abs(at.Z - g) < 200 then table.insert(lifts, at.Z - g) end
                end
            end
        end
    end
    table.sort(lifts)
    local lift = #lifts > 0 and lifts[math.floor((#lifts + 1) / 2)] or nil
    return list, lift
end

-- An instanced copy of the creature, with its own materials, whose per-instance animation data
-- is copied every frame from one agent of a live instancer (see animate()).
local function spawnAnimated(m, loc, rot)
    local src, live = findInstancer(m.morph)
    if not src then return nil end
    local candidates, lift = sampleAgents(live)
    if #candidates == 0 then return nil end
    local world = UEHelpers.GetWorld()
    local a = world:SpawnActor(StaticFindObject("/Script/Engine.StaticMeshActor"), loc, rot)
    if not valid(a) then return nil end
    local ok, err = pcall(function()
        a.StaticMeshComponent:SetMobility(2)
        local here = makeTransform({ X = 0, Y = 0, Z = 0 }, { Yaw = 0 })
        local ism = a:AddComponentByClass(StaticFindObject("/Script/Engine.InstancedStaticMeshComponent"),
            false, here, false)
        if not valid(ism) then error("no instanced mesh component") end
        ism:SetStaticMesh(src.StaticMesh)
        for i = 0, src:GetNumMaterials() - 1 do
            local srcMat = src:GetMaterial(i)
            local mine = m.materials[i + 1] and loadObject(m.materials[i + 1])
            local mid = mine and ism:CreateDynamicMaterialInstance(i, mine, FName("None"))
            if valid(mid) then
                for _, pname in ipairs({ "MorphTexture", "MorphNormal" }) do
                    local t = textureParam(srcMat, pname)
                    if t then mid:SetTextureParameterValue(FName(pname), t) end
                end
                pinAlbedo(m, mid)
            else
                ism:SetMaterial(i, srcMat)
            end
        end
        local n = src.NumCustomDataFloats
        ism:SetNumCustomDataFloats(n)
        ism:AddInstance(here, false)
        local first = candidates[1]
        table.insert(state.animated, { ism = ism, src = first.comp, n = n, index = first.index,
                                       candidates = candidates, pickAt = os.clock() + PICK_SECONDS })
    end)
    if not ok then
        log("animated model failed: " .. tostring(err))
        pcall(function() a:K2_DestroyActor() end)
        return nil
    end
    local s = m.scale * MODEL_SCALE
    a:SetActorScale3D({ X = s, Y = s, Z = s })
    return a, (lift or 0) * s
end

---------------------------------------------------------------------------------------------
-- Vertex animation, driven by the mod (no live agent needed)
--
-- A body's morph texture holds one row per frame: every clip of its AgentMeshData's Animations
-- list, back to back in list order (the clip lengths add up to the texture's height). Each agent
-- instance has 11 custom data floats, decoded from live agents (Ctrl+F11 dump):
--   [0] current frame (absolute row, fractional)   [1] frame blended from (previous clip)
--   [2] blend weight 0..1 (0 = all [1], ramps up over ~0.2 s when a clip starts)
--   [5] per-agent random 0..1 (variation)          [7] unknown, varies slowly per agent
--   [8] [0] of the previous update                 [9] [1] of the previous update
--   [3] [4] [6] [10] always 0
-- Clips play at 30 frames/s times a per-agent random speed (MinRandSpeed..MaxRandSpeed).
-- Idle clips (start row, frames, speed range), from each body's mesh data; bodies share clip
-- tables with the mesh data they inherit from (acid / nest / black ants use the worker's, ...).
local VAT_FPS = 30
local VAT_FLOATS = 11
local VAT = {
    T_WorkerAnt_MorphTexture        = { folder = "WorkerAnt",        start = 1228, len = 121 },
    T_WarriorAnt_MorphTexture       = { folder = "WarriorAnt",       start = 736,  len = 131 },
    T_TermiteWorker_MorphTexture    = { folder = "TermiteWorker",    start = 1191, len = 120 },
    T_TermiteWarrior_MorphTexture   = { folder = "TermiteWarrior",   start = 837,  len = 120 },
    T_TermiteGunner_MorphTexture    = { folder = "TermiteGunner",    start = 747,  len = 120 },
    T_GreenRoseChafer_MorphTexture  = { folder = "GreenRoseChafer",  start = 729,  len = 121 },
    T_DorBeetle_MorphTexture        = { folder = "DorBeetle",        start = 729,  len = 121 },
    T_Ladybug_MorphTexture          = { folder = "Ladybug",          start = 657,  len = 201 },
    T_Firebug_MorphTexture          = { folder = "FireBug",          start = 415,  len = 157 },
    T_Pillbug_MorphTexture          = { folder = "Pillbug",          start = 21,   len = 201 },
    T_Aphid_MorphTexture            = { folder = "Aphid",            start = 296,  len = 200, minSpeed = 0.5 },
    T_BaldFacedHornet_MorphTexture  = { folder = "BaldFacedHornet",  start = 282,  len = 121 },
    T_BabyDiademSpider_MorphTexture = { folder = "BabyDiademSpider", start = 651,  len = 221 },
    T_GoldenTortoise_MorphTexture   = { folder = "GoldenTortoise",   start = 0,    len = 121 },
}

-- An instanced copy of the creature (one instance) with its own materials and its body's
-- animation textures, playing its idle clip (see animate()).
local function spawnIdle(m, loc, rot)
    local v = m.morph and VAT[m.morph]
    if not v then return nil end
    local dir = ANIMALIA .. v.folder .. "/Animation/"
    local mesh = loadObject(m.mesh)
    local morphTex = loadObject(dir .. m.morph)
    local normalTex = loadObject(dir .. m.morph:gsub("MorphTexture", "NormalsTexture"))
    if not (mesh and morphTex) then return nil end
    local world = UEHelpers.GetWorld()
    local a = world:SpawnActor(StaticFindObject("/Script/Engine.StaticMeshActor"), loc, rot)
    if not valid(a) then return nil end
    local ok, err = pcall(function()
        a.StaticMeshComponent:SetMobility(2)
        local here = makeTransform({ X = 0, Y = 0, Z = 0 }, { Yaw = 0 })
        local ism = a:AddComponentByClass(StaticFindObject("/Script/Engine.InstancedStaticMeshComponent"),
            false, here, false)
        if not valid(ism) then error("no instanced mesh component") end
        ism:SetStaticMesh(mesh)
        for i = 0, ism:GetNumMaterials() - 1 do
            local base = (m.materials[i + 1] and loadObject(m.materials[i + 1])) or ism:GetMaterial(i)
            local mid = valid(base) and ism:CreateDynamicMaterialInstance(i, base, FName("None"))
            if valid(mid) then
                mid:SetTextureParameterValue(FName("MorphTexture"), morphTex)
                if normalTex then mid:SetTextureParameterValue(FName("MorphNormal"), normalTex) end
                pinAlbedo(m, mid)
            end
        end
        ism:SetNumCustomDataFloats(VAT_FLOATS)
        ism:AddInstance(here, false)
        local minSpeed = v.minSpeed or 0.8
        table.insert(state.animated, { ism = ism, n = VAT_FLOATS, idle = {
            start = v.start, len = v.len,
            speed = minSpeed + math.random() * (1.2 - minSpeed),
            t0 = os.clock() - math.random() * v.len / VAT_FPS,   -- start somewhere in the clip
            variation = math.random(),
        } })
    end)
    if not ok then
        log("idle model failed: " .. tostring(err))
        pcall(function() a:K2_DestroyActor() end)
        return nil
    end
    local s = m.scale * MODEL_SCALE
    a:SetActorScale3D({ X = s, Y = s, Z = s })
    return a
end

-- One update of a self-driven idle: frame = start + elapsed * 30 * speed, looping within the
-- clip (up to its last frame, so the shader never blends into the next clip's first row).
-- Like the game, each loop blends in from the clip's last frame over VAT_BLEND_SECONDS.
local VAT_BLEND_SECONDS = 0.2
local function playIdle(e)
    local I = e.idle
    local now = os.clock()
    local f = I.start + ((now - I.t0) * VAT_FPS * I.speed) % (I.len - 1)
    local prev = I.prev or f
    if f < prev then                                  -- looped: blend in from where it was
        I.from, I.blendAt = prev, now
        prev = f - (I.lastStep or 0)                  -- keep the "previous frame" continuous
    end
    I.lastStep = f - prev
    I.prev = f
    local from, w = f, 1.0
    if I.blendAt then
        w = math.min(1.0, (now - I.blendAt) / VAT_BLEND_SECONDS)
        if w >= 1.0 then I.blendAt, I.from = nil, nil else from = I.from end
    end
    local values = { f, from, w, 0, 0, I.variation, 0, 0, prev, from, 0 }
    for j = 0, VAT_FLOATS - 1 do
        e.ism:SetCustomDataValue(0, j, values[j + 1], j == VAT_FLOATS - 1)
    end
end

-- Update each animated model: self-driven idles, or a copy of a live agent's per-instance data.
local function animate()
    for i = #state.animated, 1, -1 do
        local e = state.animated[i]
        if e.idle then
            if not (valid(e.ism) and pcall(playIdle, e)) then table.remove(state.animated, i) end
            goto continue
        end
        if e.candidates and os.clock() >= e.pickAt then
            local best, bestMove = nil, math.huge
            for _, c in ipairs(e.candidates) do
                local now = valid(c.comp) and instanceLocation(c.comp, c.index)
                if now then
                    local d = math.sqrt((now.X - c.at.X) ^ 2 + (now.Y - c.at.Y) ^ 2 + (now.Z - c.at.Z) ^ 2)
                    if d < bestMove then best, bestMove = c, d end
                end
            end
            if best then
                e.src, e.index = best.comp, best.index
                log(string.format("animated model copies an agent that moved %.0f in %.1fs (of %d watched)",
                    bestMove, PICK_SECONDS, #e.candidates))
            end
            e.candidates = nil
        end
        if not (valid(e.ism) and valid(e.src)) then
            table.remove(state.animated, i)
        elseif e.n > 0 then
            local ok = pcall(function()
                local data = e.src.PerInstanceSMCustomData
                local base = e.index * e.n
                if #data < base + e.n then e.index, base = 0, 0 end
                if #data < e.n then return end
                for j = 0, e.n - 1 do
                    e.ism:SetCustomDataValue(0, j, data[base + j + 1], j == e.n - 1)
                end
            end)
            if not ok then table.remove(state.animated, i) end
        end
        ::continue::
    end
end

local function playerClan()
    local ok, clan = pcall(function()
        local pc = UEHelpers.GetPlayerController()
        return pc.PlayerState.m_clanType
    end)
    if ok and type(clan) == "number" and clan < NEUTRAL_CLAN then return clan end
    return nil
end

-- Remember what exists now, and return a check for something new.
local function watchForUnits(job)
    job.beforeViews = {}
    local n = 0
    for _, u in ipairs(allOf("UnitView")) do
        if valid(u) then job.beforeViews[u:GetAddress()] = true n = n + 1 end
    end
    local total, byMorph = agentCounts()
    -- Only this creature's own body counts: other agents come and go on their own.
    local morph = job.def.model and job.def.model.morph
    job.beforeAgents = total
    job.beforeBody = morph and (byMorph[morph] or 0) or nil
    log(string.format("  before: %d unit views, %d agents (%s)", n, total, describeCounts(byMorph)))
    return function()
        for _, u in ipairs(allOf("UnitView")) do
            if valid(u) and not job.beforeViews[u:GetAddress()] then return true end
        end
        if not morph then return false end
        local _, now = agentCounts()
        return (now[morph] or 0) > job.beforeBody
    end
end

local function logAfter(job)
    local n = #allOf("UnitView")
    local total, byMorph = agentCounts()
    log(string.format("  after: %d unit views, %d agents (%s)", n, total, describeCounts(byMorph)))
end

-- The game's own debug command (may be compiled out of the release build).
local function startDebugUnit(job)
    local clan = playerClan()
    if not clan then log("debug units: could not read the player's clan") return false end
    local ps = UEHelpers.GetPlayerController().PlayerState
    job.check = watchForUnits(job)
    ps:ServerRPC_DebugCreateUnits(1, job.def.unit, clan, makeTransform(job.spot, job.rot))
    log("debug units: requested unit type " .. job.def.unit .. " for clan " .. clan)
    return true
end

local function startUnit(job)
    local cls = StaticFindObject("/Script/Empire.UnitsSpawner")
    if not valid(cls) then return false end
    local clan = playerClan() or NEUTRAL_CLAN
    job.check = watchForUnits(job)
    local a = spawnDeferred(cls, job.spot, job.rot, {
        SpawnDurationSeconds = 0.5, IntervalSecondsBetweenSpawns = 0.1,
        OwnerClan = clan, SpawnMode = 0, UseDebug = true,
    }, function(s) s.UnitsToSpawn[1] = job.def.unit end)
    if not valid(a) then return false end
    job.helper = a
    local okCount, n = pcall(function() return #a.UnitsToSpawn end)
    if not (okCount and n and n > 0) then log("unit: could not set the unit type") return false end
    log("unit: spawner placed for unit type " .. job.def.unit .. ", clan " .. clan)
    return true
end

local function startBreathingWorld(job)
    local m = job.def.model
    local md = loadClass(m.meshData)
    local cls = loadClass(BW .. "BP_BreathingWorldGroupSpawner")
    if not cls then cls = StaticFindObject("/Script/Empire.BreathingWorldGroupSpawner") end
    if not (md and valid(cls)) then return false end
    logInstancers()
    local total, byMorph = agentCounts()
    job.beforeAgents = total
    log(string.format("  before: %d agents (%s)", total, describeCounts(byMorph)))
    local a = spawnDeferred(cls, job.spot, job.rot, {
        MeshDataClass = md, AmountToSpawn = job.def.count, Radius = 40.0 * job.def.count,
        SpawnOnStart = true, AnimToPlay = 1, UseActorDirection = true, DirectionWindowDeg = 30.0,
    })
    if not valid(a) then return false end
    job.helper = a
    local morph = m.morph
    job.beforeBody = morph and (byMorph[morph] or 0) or nil
    job.check = function()
        local now, nowBy = agentCounts()
        if morph then return (nowBy[morph] or 0) > job.beforeBody end
        return now > job.beforeAgents
    end
    return true
end

local function removeHelper(job)
    local a = job.helper
    job.helper = nil
    if not valid(a) then return end
    pcall(function() a:DestroyAgents() end)
    pcall(function() a:K2_DestroyActor() end)
end

-- Keep a spawn's textures at full resolution. The game streams texture detail by what it
-- expects to be on screen; in a level with none of this creature (e.g. a ladybug in the hub) it
-- kept only the blurry low mips, so the ladybug looked brown with no spots.
local sharpened = {}
local function keepSharp(a)
    pcall(function()
        local comps = a:K2_GetComponentsByClass(StaticFindObject("/Script/Engine.MeshComponent"))
        for k = 1, #comps do
            local c = comps[k]
            pcall(function() c:PrestreamTextures(30.0, true, 0) end)
            for i = 0, c:GetNumMaterials() - 1 do
                local mat = c:GetMaterial(i)
                for _ = 1, 5 do -- the material, then up its parents
                    if not valid(mat) then break end
                    pcall(function()
                        local params = mat.TextureParameterValues
                        for j = 1, #params do
                            local t = params[j].ParameterValue
                            if valid(t) and not sharpened[t:GetAddress()] then
                                sharpened[t:GetAddress()] = true
                                pcall(function() t.bForceMiplevelsToBeResident = true end)
                                pcall(function() t:SetForceMipLevelsToBeResident(3600.0, 0) end)
                            end
                        end
                    end)
                    local ok, parent = pcall(function() return mat.Parent end)
                    mat = ok and parent or nil
                end
            end
        end
    end)
end

-- The last tier: the creature's model or blueprint, spawned now. Returns what it was spawned as.
local function spawnDirect(job)
    local def, pawn, p, fwd, yaw = job.def, job.pawn, job.p, job.fwd, job.yaw
    local d0 = spawnDistance(pawn, 0)
    local start = { X = p.X + fwd.X * d0, Y = p.Y + fwd.Y * d0, Z = p.Z }
    -- Spawn at ground height already, in case the actor can't be moved afterwards.
    if not def.flyer then start.Z = groundZ(start.X, start.Y, p.Z, { pawn }) or p.Z end
    local spawned, what, lifts = {}, nil, {}

    if def.kind == "model" then
        local m = def.model
        for i = 1, def.count do
            local r = { Pitch = 0, Yaw = yaw + (i - 1) * 47, Roll = 0 }
            local a, lift = nil, nil
            -- Best: play the idle ourselves. Then: copy a live agent of the same body. Last: static.
            if m.morph then a = spawnIdle(m, start, r) end
            if m.morph and not valid(a) then a, lift = spawnAnimated(m, start, r) end
            if valid(a) then
                what = "animated model"
                lifts[a:GetAddress()] = lift
            else
                a = spawnModel(m, start, r)
                what = what or ((m.skeletal and m.idle) and "animated model" or "model")
            end
            if valid(a) then table.insert(spawned, a) end
        end
    else
        local cls = loadClass(def.asset)
        if not cls then return nil end
        local configure = nil
        if def.flyer then
            local d = spawnDistance(pawn, FLYER_RING_RADIUS)
            local c = { X = p.X + fwd.X * d, Y = p.Y + fwd.Y * d, Z = p.Z + FLYER_HEIGHT }
            local points = waypointRing(c)
            configure = function(fly)
                fly.WayPoints:Empty()
                for i, w in ipairs(points) do fly.WayPoints[i] = w end
                fly.PickRandomWayPoint = true
            end
        end
        if def.jumpRing then jumpRing(start, fwd, { pawn }) end
        local a = spawnDeferred(cls, start, job.rot, def.props, configure)
        if valid(a) then table.insert(spawned, a) end
        what = def.sink and "object" or "creature"
    end
    if #spawned == 0 then log("did not spawn") return nil end

    for i, a in ipairs(spawned) do
        if not def.jumpRing then place(a, pawn, def) end -- (a jumper stays on its first waypoint)
        if i > 1 then -- spread a group out sideways
            local l = a:K2_GetActorLocation()
            local side = ((i % 2 == 0) and 1 or -1) * math.ceil((i - 1) / 2) * 45
            a:K2_SetActorLocation({ X = l.X - fwd.Y * side, Y = l.Y + fwd.X * side, Z = l.Z }, false, {}, true)
        end
        local lift = lifts[a:GetAddress()]
        if lift then
            local l = a:K2_GetActorLocation()
            local g = groundZ(l.X, l.Y, p.Z, { pawn, a })
            if g then a:K2_SetActorLocation({ X = l.X, Y = l.Y, Z = g + lift }, false, {}, true) end
        end
        keepSharp(a)
        table.insert(state.spawned, a)
    end
    local l = spawned[1]:K2_GetActorLocation()
    local _, e = bounds(spawned[1])
    log(string.format("spawned %s x%d as %s at (%.0f, %.0f, %.0f), %.0f away, size %s",
        job.label, #spawned, what, l.X, l.Y, l.Z,
        math.sqrt((l.X - p.X) ^ 2 + (l.Y - p.Y) ^ 2),
        e and string.format("%.0fx%.0fx%.0f", e.X * 2, e.Y * 2, e.Z * 2) or "?"))
    return what
end

local function finishJob(job, what)
    state.job = nil
    flashStatus(what and ("Spawned as " .. what) or "Spawn failed")
end

local TIERS = {
    debugunit = { name = "unit", wait = UNIT_WAIT_SECONDS, available = unitsAvailable, start = startDebugUnit,
                  unavailable = "no RTS simulation in this level" },
    unit = { name = "unit", wait = UNIT_WAIT_SECONDS, available = unitsAvailable, start = startUnit,
             unavailable = "no RTS simulation in this level" },
    bw   = { name = "breathing-world creature", wait = BW_WAIT_SECONDS, available = breathingWorldAvailable,
             start = startBreathingWorld, unavailable = "no breathing-world spawners in this level" },
}

-- Start the job's next tier.
local function advance(job)
    while true do
        job.stage = job.stage + 1
        local key = job.tiers[job.stage]
        if not key then finishJob(job, nil) return end
        local tier = TIERS[key]
        job.beforeAgents, job.beforeViews, job.check, job.helper = nil, nil, nil, nil
        if not tier then
            local ok, what = pcall(spawnDirect, job)
            if not ok then log("spawn error: " .. tostring(what)) what = nil end
            finishJob(job, what)
            return
        end
        if not tier.available() then
            log(key .. ": " .. tier.unavailable)
        else
            local ok, started = pcall(tier.start, job)
            if ok and started then
                log(key .. ": started, waiting for " .. job.label .. " to appear")
                job.tier, job.deadline = tier, os.clock() + tier.wait
                state.job = job
                setStatus("Spawning...")
                state.statusUntil = nil
                return
            end
            log(key .. ": " .. (ok and "could not be set up" or tostring(started)))
            removeHelper(job)
        end
    end
end

-- Called every loop: has the pending tier produced something yet?
local function pollJob()
    local job = state.job
    if not job then return end
    local ok, done = pcall(job.check)
    if ok and done then
        pcall(logAfter, job)
        log(job.label .. " spawned as " .. job.tier.name .. " (" .. job.tiers[job.stage] .. ")")
        table.insert(state.spawned, job.helper)
        finishJob(job, job.tier.name)
    elseif not ok or os.clock() >= job.deadline then
        if job.beforeAgents then pcall(logAfter, job) end
        log(job.tiers[job.stage] .. ": nothing appeared" .. (ok and "" or (" (" .. tostring(done) .. ")"))
            .. ", trying the next way")
        removeHelper(job)
        state.job = nil
        advance(job)
    end
end

local function tiersFor(def)
    local t = {}
    if TRY_LIVE_TIERS and def.unit then table.insert(t, "debugunit") table.insert(t, "unit") end
    if TRY_LIVE_TIERS and def.kind == "model" and def.model.meshData then table.insert(t, "bw") end
    table.insert(t, "direct")
    return t
end

local function trySpawn(source)
    if not (state.def and valid(state.pawn)) or state.job then return end
    if os.clock() - (state.lastSpawn or -10) < COOLDOWN_SECONDS then return end
    state.lastSpawn = os.clock()
    log("spawn triggered by " .. source)
    local ok, err = pcall(function()
        local pawn = state.pawn
        local p = pawn:K2_GetActorLocation()
        local fwd = pawn:GetActorForwardVector()
        local yaw = pawn:K2_GetActorRotation().Yaw + 180 -- face the player
        local d = spawnDistance(pawn, 80) -- for the unit tiers; the real size isn't known yet
        local x, y = p.X + fwd.X * d, p.Y + fwd.Y * d
        advance({
            label = state.label, def = state.def, pawn = pawn, p = p, fwd = fwd, yaw = yaw,
            rot = { Pitch = 0, Yaw = yaw, Roll = 0 },
            spot = { X = x, Y = y, Z = groundZ(x, y, p.Z, { pawn }) or p.Z },
            tiers = tiersFor(state.def), stage = 0,
        })
    end)
    if not ok then
        log("spawn error: " .. tostring(err))
        state.job = nil
        flashStatus("Spawn failed")
    end
end

---------------------------------------------------------------------------------------------
-- Main loop

-- Drop every reference to the current menu's widgets without touching them (they may belong to
-- a menu that is being destroyed, e.g. during a level load).
local function forgetMenu()
    state.button, state.status, state.backButton, state.buttonMenu = nil, nil, nil, nil
    state.def, state.armed, state.lastTex, state.visibleSince = nil, false, nil, nil
    state.statusUntil = nil
end

local function removeSpawns()
    local n = 0
    for _, a in ipairs(state.spawned) do
        if valid(a) then
            pcall(function() a:DestroyAgents() end) -- breathing-world spawners
            pcall(function() a:K2_DestroyActor() end)
            n = n + 1
        end
    end
    state.spawned = {}
    state.animated = {}
    log("removed " .. n .. " spawned actors")
end

-- FindFirstOf and UEHelpers.GetPlayerController scan every object in the game, so don't do that
-- on every tick: keep what was found, look for a replacement menu every MENU_REFIND_SECONDS,
-- and look for a missing one every MENU_SEARCH_SECONDS.
local MENU_REFIND_SECONDS, MENU_SEARCH_SECONDS = 2.0, 0.5
local found = { menu = nil, at = -100, pc = nil }
local function findMenu()
    local now = os.clock()
    local wait = valid(found.menu) and MENU_REFIND_SECONDS or MENU_SEARCH_SECONDS
    if now - found.at >= wait then
        found.menu, found.at = FindFirstOf(MENU_CLASS), now
    end
    return valid(found.menu) and found.menu or nil
end
local function playerController()
    if not valid(found.pc) then found.pc = UEHelpers.GetPlayerController() end
    return found.pc
end

local function tick()
    local request = state.keyRequest
    state.keyRequest = nil
    if request == "clear" then removeSpawns() end
    pollJob()

    local menu = findMenu()
    if not valid(menu) then
        if state.buttonMenu then forgetMenu() end
        return
    end
    -- A different menu object (new level, menu rebuilt): forget the old one's widgets.
    if state.buttonMenu and state.buttonMenu ~= menu:GetAddress() then forgetMenu() end

    -- Only work with the menu while it is actually on screen, and only after it has been on screen
    -- for MENU_SETTLE_SECONDS. While a level loads the game builds this menu in the background;
    -- adding our widgets to it then crashed the game (UE4SS "Ref was not function", then an access
    -- violation inside UE4SS on the game thread).
    if not (menu:IsVisible() and menu:IsInViewport()) then
        state.visibleSince, state.def, state.armed = nil, nil, false
        if valid(state.button) then showButton(false) end
        return
    end
    local now = os.clock()
    state.visibleSince = state.visibleSince or now
    if now - state.visibleSince < MENU_SETTLE_SECONDS then return end

    local pc = playerController()
    local pawn = valid(pc) and pc.Pawn or nil
    local tex, label, def = currentEntry(menu)
    local available = def ~= nil and valid(pawn)

    if not valid(state.button) then bindButton(menu, pc) end
    if tex ~= state.lastTex then
        state.lastTex = tex
        state.statusUntil = nil
        setStatus("")
        setButtonText(PROMPT_TEXT)
        if tex then
            log("collection entry: " .. tex .. " -> " .. (label or "no spawn source")
                .. ((label and not valid(pawn)) and " (no player in this level, button hidden)" or ""))
        end
    end
    showButton(available)
    state.def, state.label, state.pawn = available and def or nil, label, pawn
    if state.statusUntil and os.clock() >= state.statusUntil then
        state.statusUntil = nil
        setStatus("")
    end
    if request == "spawn" and state.def then trySpawn("F key") end

    -- One spawn per press: the key state flickers while A is held in menus, so A only re-arms
    -- after it has been released for RELEASE_SECONDS.
    local down = isDown(pc, GAMEPAD_KEY)
    local t = os.clock()
    if down then
        state.lastDown = t
        if state.armed and available then
            state.armed = false
            trySpawn("A press")
        end
    elseif t - (state.lastDown or 0) >= RELEASE_SECONDS then
        state.armed = true
    end
end

-- Everything runs from one loop on the game thread. Earlier versions queued ExecuteInGameThread
-- callbacks from a background loop (every poll, every status reset, every key press); when a tick
-- ran long (binding the button, spawning) those callbacks overlapped and re-entered Lua, which
-- crashed the game inside UE4SS. Key binds now only set a flag that the loop picks up.
local function guardedTick()
    if state.ticking then return end
    state.ticking = true
    local ok, err = pcall(tick)
    state.ticking = false
    if not ok then log("tick error: " .. tostring(err)) end
end

if LoopInGameThreadWithDelay then
    LoopInGameThreadWithDelay(POLL_MS, guardedTick)
else
    local queued = false -- never more than one callback waiting for the game thread
    LoopAsync(POLL_MS, function()
        if not queued then
            queued = true
            ExecuteInGameThread(function() queued = false guardedTick() end)
        end
        return false
    end)
end

-- Animated models copy their live agent's animation data at ~60 Hz.
local animating = false
local function guardedAnimate()
    if animating or #state.animated == 0 then return end
    animating = true
    local ok, err = pcall(animate)
    animating = false
    if not ok then log("animate error: " .. tostring(err)) end
end
if LoopInGameThreadWithDelay then LoopInGameThreadWithDelay(16, guardedAnimate) end

-- Research: Ctrl+F11 records the per-instance custom data (the vertex-animation numbers) of a few
-- live agents of every body in the level, 11 samples 0.1 s apart, with where each agent stands,
-- into agent_dump.txt next to this mod. Used to decode what the 11 floats mean.
local DUMP_AGENTS_PER_BODY = 6
local DUMP_SAMPLES = 11
local DUMP_STEP_SECONDS = 0.1
local dump = nil
local dumpRequest = false

local function dumpPath()
    local src = debug.getinfo(1, "S").source:gsub("^@", "")
    local dir = src:match("^(.*)[/\\]Scripts[/\\][^/\\]+$") or "."
    return dir .. "\\agent_dump.txt"
end

local function dumpStart()
    local picks = {}
    local perBody = {}
    for _, e in ipairs(agentInstancers()) do
        local c = e.comp
        local n = instanceCount(c)
        local k = perBody[e.morph] or 0
        for index = 0, n - 1 do
            if k >= DUMP_AGENTS_PER_BODY then break end
            table.insert(picks, { comp = c, index = index, morph = e.morph,
                mesh = valid(c.StaticMesh) and c.StaticMesh:GetFName():ToString() or "?",
                floats = c.NumCustomDataFloats, rows = {} })
            k = k + 1
        end
        perBody[e.morph] = k
    end
    -- and our own animated models, to check what they play
    for _, e in ipairs(state.animated) do
        if valid(e.ism) then
            table.insert(picks, { comp = e.ism, index = 0, morph = e.idle and "spawned (idle)" or "spawned (copy)",
                mesh = valid(e.ism.StaticMesh) and e.ism.StaticMesh:GetFName():ToString() or "?",
                floats = e.n, rows = {} })
        end
    end
    dump = { picks = picks, samples = 0, nextAt = os.clock(), t0 = os.clock() }
    log(string.format("agent dump: %d agents, recording %d samples", #picks, DUMP_SAMPLES))
end

local function dumpStep()
    if not dump or os.clock() < dump.nextAt then return end
    dump.nextAt = dump.nextAt + DUMP_STEP_SECONDS
    local t = os.clock() - dump.t0
    for _, p in ipairs(dump.picks) do
        pcall(function()
            if not valid(p.comp) then return end
            local data = p.comp.PerInstanceSMCustomData
            local base = p.index * p.floats
            local vals = {}
            for j = 1, p.floats do
                local v = data[base + j]
                vals[j] = v and string.format("%.4f", v) or "nil"
            end
            local at = instanceLocation(p.comp, p.index)
            table.insert(p.rows, string.format("t=%.2f pos=%s  %s", t,
                at and string.format("(%.0f,%.0f,%.0f)", at.X, at.Y, at.Z) or "?", table.concat(vals, " ")))
        end)
    end
    dump.samples = dump.samples + 1
    if dump.samples < DUMP_SAMPLES then return end
    local out = { "time: " .. os.date() }
    for _, p in ipairs(dump.picks) do
        table.insert(out, string.format("\n%s  %s  instance %d  (%d floats)", p.morph, p.mesh, p.index, p.floats))
        for _, r in ipairs(p.rows) do table.insert(out, "  " .. r) end
    end
    local f = io.open(dumpPath(), "w")
    if f then f:write(table.concat(out, "\n")) f:close() end
    log("agent dump written to " .. dumpPath())
    dump = nil
end

local dumping = false
if LoopInGameThreadWithDelay then
    LoopInGameThreadWithDelay(20, function()
        if dumping then return end
        dumping = true
        local ok, err = pcall(function()
            if dumpRequest then dumpRequest = false; if not dump then dumpStart() end end
            dumpStep()
        end)
        dumping = false
        if not ok then log("agent dump error: " .. tostring(err)) dump = nil end
    end)
end

-- Keyboard: UE4SS key binds are read below the game's input system, so the menu can't block them.
RegisterKeyBind(Key.F, function() state.keyRequest = "spawn" end)
RegisterKeyBind(Key.F9, function() state.keyRequest = "clear" end)
RegisterKeyBind(Key.F11, { ModifierKey.CONTROL }, function() dumpRequest = true end)

log("loaded: open Collections, press A or F on an entry to spawn it; F9 removes spawns")
